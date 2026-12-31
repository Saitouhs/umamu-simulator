"""Read the same [size, mtime_ns, ctime_ns, inode] as catalog.signature.

DirEntry.stat() on Windows omits the file ID. Query the directory in batches
instead of opening every zipmod to recover it. Fall back per directory on
filesystems which don't implement extended directory enumeration.
"""
import json
import os
import secrets
import struct
import sys
import time

from .card import Invalid, digest, require
from .catalog import signature


if os.name == "nt":
    import ctypes as ct

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.restype = ct.c_void_p
    create.argtypes = (ct.c_wchar_p, ct.c_uint32, ct.c_uint32, ct.c_void_p,
                       ct.c_uint32, ct.c_uint32, ct.c_void_p)
    listing = kernel.GetFileInformationByHandleEx
    listing.restype = ct.c_int
    listing.argtypes = (ct.c_void_p, ct.c_int, ct.c_void_p, ct.c_uint32)
    close = kernel.CloseHandle
    close.restype = ct.c_int
    close.argtypes = (ct.c_void_p,)
    # FILE_ID_EXTD_DIR_INFO up to the variable-length UTF-16 FileName.
    header = struct.Struct("<I4xq8xq8xq8xII8x16s")
    epoch = 116444736000000000
    restart, more = 20, 19


def _batch(folder):
    # List only, share read/write/delete, do not traverse a reparse point.
    handle = create(str(folder), 1, 7, None, 3, 0x02000000 | 0x00200000, None)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    dirs, files = [], []
    try:
        buf = ct.create_string_buffer(65536)
        mode = restart
        while listing(handle, mode, buf, len(buf)):
            mode = more
            offset = 0
            while True:
                if offset + header.size > len(buf):
                    raise OSError("Truncated directory record")
                advance, born, written, size, attr, length, identity = header.unpack_from(buf, offset)
                pos = offset + header.size
                if not length or length % 2 or pos + length > len(buf) or (advance and advance < header.size + length):
                    raise OSError("Invalid directory record")
                if not attr & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
                    name = buf[pos:pos+length].decode("utf-16-le", "surrogatepass")
                    if attr & 0x10:
                        if name not in (".", ".."):
                            dirs.append(name)
                    elif name.lower().endswith(".zipmod"):
                        ino = int.from_bytes(identity, "little")
                        if not ino:
                            raise OSError("No file ID")
                        files.append((name, [size, (written-epoch)*100, (born-epoch)*100, ino]))
                if not advance:
                    break
                offset += advance
        err = ct.get_last_error()
        if err != 18:  # ERROR_NO_MORE_FILES
            raise ct.WinError(err)
    finally:
        close(handle)
    return dirs, files


def _portable(folder):
    dirs, files = [], []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.is_symlink() or (os.name == "nt" and os.path.isjunction(entry.path)):
                continue
            if entry.is_dir(follow_symlinks=False):
                dirs.append(entry.name)
            elif entry.name.lower().endswith(".zipmod") and entry.is_file(follow_symlinks=False):
                try:
                    files.append((entry.name, signature(folder/entry.name)))
                except OSError:
                    continue  # A removed or unreadable file is not a candidate.
    return dirs, files


def candidates(root, *, with_keys=False):
    if not root.is_dir():
        return
    pending = [root]
    # In CPython 3.12/3.13 st_ctime on Windows is the creation time.
    fast = os.name == "nt" and sys.version_info[:2] in ((3, 12), (3, 13))
    while pending:
        folder = pending.pop()
        try:
            if fast:
                try:
                    dirs, files = _batch(folder)
                except OSError:
                    dirs, files = _portable(folder)
            else:
                dirs, files = _portable(folder)
        except OSError as exc:
            raise Invalid("所选 MOD 子目录无法读取 " + str(folder)) from exc
        pending.extend(folder/name for name in sorted(dirs, reverse=True))
        if with_keys:
            prefix = folder.relative_to(root).as_posix() + "/" if folder != root else ""
            for name, stat in sorted(files):
                yield folder/name, stat, prefix + name
        else:
            for name, stat in sorted(files):
                yield folder/name, stat


class IndexJournal:
    """Durable batches for one MOD root. Never use these as a file list.

    The caller holds this index's writer lock. Only current directory entries
    with matching signatures may reuse a hint. A short or corrupt record is
    ignored, and selected providers are still opened and hashed in full.
    """
    BATCH = 128
    INTERVAL = 2.0
    TAG = b"KK-INDEX-1 "

    def __init__(self, index, previous, *, reset=False):
        self.path = index.with_suffix(".resume")
        require(self.path.resolve() == self.path, "MOD 索引进度不能使用外部链接")
        self.pending = {}
        self.restored = set()
        self.stats = dict(found=0, resumed=0, scanned=0, lists=0, readers=0, manifest_seconds=0.)
        self.last = time.monotonic()
        self.dirty = self.path.exists()
        if reset:
            previous.clear()
            # A forced reindex must never resurrect pre-reset hints on restart.
            self._start(True)
        elif self.dirty:
            self._recover(previous)
            if not self.dirty:
                self._start(True)

    def _start(self, reset):
        tmp = self.path.with_name("." + secrets.token_hex(12) + ".tmp")
        with tmp.open("xb") as stream:
            stream.write(self.TAG + (b"reset" if reset else b"merge") + b"\n")
        os.replace(tmp, self.path)
        self.dirty = True

    def _recover(self, previous):
        with self.path.open("rb") as stream:
            header = stream.readline(64)
            if header == self.TAG + b"reset\n":
                previous.clear()
            elif header != self.TAG + b"merge\n":
                # A damaged header cannot establish whether old hints are safe.
                previous.clear()
                self.dirty = False
                return
            for line in stream:
                expected, _, raw = line.rstrip(b"\n").partition(b" ")
                if len(expected) != 64 or digest(raw).encode("ascii") != expected:
                    continue
                try:
                    rows = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                if isinstance(rows, dict):
                    previous.update(rows)
                    self.restored.update(rows)

    def record(self, key, meta):
        self.pending[key] = meta
        if len(self.pending) >= self.BATCH or time.monotonic() - self.last >= self.INTERVAL:
            self.flush()

    def flush(self):
        if not self.pending:
            return
        if not self.dirty:
            self._start(False)
        raw = json.dumps(self.pending, ensure_ascii=False, separators=(",", ":")).encode("utf8")
        require(self.path.resolve() == self.path and self.path.stat().st_nlink <= 1,
                "MOD 索引进度不能使用外部链接")
        with self.path.open("ab") as stream:
            # Separate from even a torn final line left by a terminated process.
            stream.write(b"\n" + digest(raw).encode("ascii") + b" " + raw + b"\n")
        self.pending.clear()
        self.last = time.monotonic()

    def published(self):
        # The complete index has already been replaced atomically.
        self.pending.clear()
        if self.dirty:
            self.path.unlink(missing_ok=True)
            self.dirty = False

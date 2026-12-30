"""Read the same [size, mtime_ns, ctime_ns, inode] as catalog.signature.

DirEntry.stat() on Windows omits the file ID. Query the directory in batches
instead of opening every zipmod to recover it. Fall back per directory on
filesystems which don't implement extended directory enumeration.
"""
import os
import struct
import sys

from .card import Invalid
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


def candidates(root):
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
        for name, stat in sorted(files):
            yield folder/name, stat

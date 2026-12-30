"""Reproducible, offline distribution from a local CPython x64 installation.

There is no installer, pip invocation, network operation or runtime setup.
The converter builds its private library under Data from each selected installation.
"""
import argparse
from hashlib import sha256
from importlib import metadata, util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import os
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
# In a Windows venv, Scripts/python.exe is a redirector. Bundle the full
# interpreter and DLLs from its base install, but wheels from this environment.
PY = Path(sys.base_prefix).resolve()
PACKAGES = {
    "msgpack":("1.1.2", ("__init__.py","ext.py","exceptions.py","_cmsgpack.*.pyd")),
    "lz4":("4.4.5", ("__init__.py","version.py","_version.*.pyd","block/__init__.py","block/_block.*.pyd")),
}
MODULES = """__future__ _colorize _collections_abc _compat_pickle _compression _markupbase _opcode_metadata _py_abc
    _sitebuiltins _strptime _threading_local _weakrefset abc argparse ast base64 bisect bz2 calendar codecs
    contextlib contextvars copy copyreg csv dataclasses datetime _pydatetime difflib dis enum fnmatch functools genericpath
    getpass gettext glob gzip hashlib heapq hmac inspect io keyword linecache locale lzma ntpath numbers opcode
    operator os pickle pickletools platform posixpath pprint queue random reprlib secrets shutil signal stat string
    stringprep struct subprocess tempfile textwrap threading token tokenize traceback types typing warnings
    weakref zipimport _py_warnings _pyrepl""".split()
TREES = ("collections","encodings","importlib","json","pathlib","re","sysconfig","xml/etree","xml/parsers","zipfile")


def copy(src,dst):
    if not src.is_file() or src.is_symlink():
        raise FileNotFoundError(str(src))
    dst.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(src,dst)


def archive(path,entries):
    with ZipFile(path,"w") as out:
        for name,content in sorted(entries.items()):
            entry = ZipInfo(name,(2026,1,1,0,0,0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            out.writestr(entry,content,compresslevel=9)


def python_bundle(dest):
    if sys.version_info[:2] != (3,13) or sys.platform!="win32" or sys.maxsize < 2**32:
        raise RuntimeError("Build from CPython 3.13 Windows x64")
    runtime = dest/"Runtime"
    for name in ("python.exe","pythonw.exe","python3.dll","python313.dll","vcruntime140.dll","vcruntime140_1.dll"):
        copy(PY/name,runtime/name)
    copy(PY/"LICENSE.txt",dest/"Licenses/Python.txt")
    for name in ("_elementtree","pyexpat","_bz2","_lzma","select","_queue"):
        copy(PY/"DLLs"/(name+".pyd"),runtime/(name+".pyd"))
    copy(PY/"DLLs/_ctypes.pyd",runtime/"_ctypes.pyd")
    copy(PY/"DLLs/libffi-8.dll",runtime/"libffi-8.dll")
    stdlib = PY/"Lib"
    sources = [stdlib/(n+".py") for n in MODULES] + [stdlib/"xml/__init__.py",
        stdlib/"logging/__init__.py",stdlib/"concurrent/__init__.py",
        stdlib/"concurrent/futures/__init__.py",stdlib/"concurrent/futures/_base.py",
        stdlib/"concurrent/futures/thread.py"]
    sources.extend(stdlib/"ctypes"/name for name in ("__init__.py","_endian.py"))
    for name in TREES:
        sources.extend((stdlib/name).rglob("*.py"))
    entries = {p.relative_to(stdlib).as_posix():p.read_bytes() for p in sources if p.is_file()}
    archive(runtime/"python313.zip",entries)
    (runtime/"python313._pth").write_text("python313.zip\n.\nLib\n",encoding="ascii")
    for name,(expected,globs) in PACKAGES.items():
        dist = metadata.distribution(name)
        if dist.version!=expected:
            raise RuntimeError(f"Need {name} {expected}, got {dist.version}")
        folder = Path(util.find_spec(name).origin).parent
        for pattern in globs:
            file, = folder.glob(pattern)
            copy(file,runtime/"Lib"/name/file.relative_to(folder))
        notices = [f for f in dist.files if f.name.lower().startswith(("license","copying","notice"))]
        if not notices:
            raise RuntimeError("Missing notice for "+name)
        for i,file in enumerate(notices):
            copy(Path(dist.locate_file(file)),dest/"Licenses"/f"{name}-{i+1}.txt")
    for name in ("anatomy","attire","materials","resources","__init__","__main__","assets","cache","card","catalog","checksums","convert","fit","glb",
                 "demand","extensions","eye_depth","identities","mod_index","layout","library","paint","pixels","png_image","prefab","remap","rig","schema","shape","sources"):
        copy(TOOLS/"portable"/(name+".py"),runtime/"Lib/portable"/(name+".py"))
    (runtime/"Lib/portable"/"__init__.py").read_text("utf8")
    (dest/"Licenses"/"versions.txt").write_text("CPython "+sys.version.split()[0]+"\n"+
        "\n".join(name+" "+version for name,(version,_) in PACKAGES.items())+"\n",encoding="utf8")


def check_runtime(dest):
    # Patch releases change transitive imports (e.g. ctypes needs sysconfig).
    # Exercise the actual isolated interpreter before sealing either build.
    cmd = [dest/"Runtime/python.exe", "-I", "-B", "-X", "utf8", "-m", "portable", "--help"]
    proc = subprocess.run(cmd, cwd=dest, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    if proc.returncode or b"--kk-root" not in proc.stdout:
        raise RuntimeError("Embedded converter failed to start\n" +
                           (proc.stderr + proc.stdout).decode("utf8", errors="replace"))


def launcher(dest):
    csc = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = dest/"KK衣柜.exe"
    subprocess.run([csc,"/nologo","/target:winexe","/platform:x64","/optimize+","/codepage:65001",
                    "/r:System.Windows.Forms.dll","/r:System.Drawing.dll","/r:System.Web.Extensions.dll",
                    "/out:"+str(exe),str(HERE/"Launcher.cs")],check=True)
    copy(HERE/"使用说明.txt",dest/"使用说明.txt")


def seal(dest):
    files = {p.relative_to(dest).as_posix():sha256(p.read_bytes()).hexdigest()
             for p in dest.rglob("*") if p.is_file() and p.name!="SHA256SUMS.txt"}
    (dest/"SHA256SUMS.txt").write_text("".join(f"{files[k]}  {k}\n" for k in sorted(files)),encoding="utf8")
    print("files",len(files)+1,"bytes",sum(p.stat().st_size for p in dest.rglob("*") if p.is_file()))


def package(dest,cli_only=False,viewer=None,notices=None):
    if dest.exists():
        raise FileExistsError("Choose a new empty destination")
    dest.mkdir(parents=True)
    python_bundle(dest)
    check_runtime(dest)
    if not cli_only:
        launcher(dest)
    if viewer:
        from studio import make_studio
        if not notices:
            raise RuntimeError("Include notices extracted from the same Godot build")
        copy(viewer,dest/"Viewer/Godot.exe")
        (dest/"Viewer/_sc_").write_bytes(b"")
        notice = json.loads(notices.read_text("utf8"))
        (dest/"Licenses/Godot.txt").write_text(notice["license"],encoding="utf8")
        copy(notices,dest/"Licenses/Godot-third-party.json")
        make_studio(dest/"Studio")
    seal(dest)


def zip_release(dest, output):
    if output.exists():
        raise FileExistsError(str(output))
    assert not (dest/"Data").exists() and not (dest/"Viewer/editor_data").exists()
    entries = {}
    for p in dest.rglob("*"):
        if not p.is_file():
            continue
        if p.resolve()!=p or p.suffix.lower() in (".png",".glb",".fbx",".zipmod",".pdb",".unity3d",".blend",".kkd",".kkdb"):
            raise ValueError("Unexpected source " + str(p))
        entries[p.relative_to(dest.parent).as_posix()] = p.read_bytes()
    archive(output,entries)
    print("archive",output.name,output.stat().st_size,sha256(output.read_bytes()).hexdigest())


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--dest",type=Path,required=True)
    cli.add_argument("--cli-only",action="store_true")
    cli.add_argument("--viewer",type=Path)
    cli.add_argument("--notices",type=Path)
    cli.add_argument("--zip",type=Path)
    opts=cli.parse_args()
    package(opts.dest.resolve(),opts.cli_only,opts.viewer,opts.notices)
    if opts.zip:
        zip_release(opts.dest.resolve(),opts.zip.resolve())

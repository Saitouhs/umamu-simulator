"""Publish a validated package atomically and keep earlier successful runs intact."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import time

from .card import Invalid, decode, digest, require
from .convert import build, json_bytes
from .identities import resolve
from .remap import unqualified
from .catalog import local_asset, signature
from .library import ensure, installation
from .schema import FORMAT, stamp
from .sources import MissingMods, actual, mods_folder, read_card


def load(path):
    try:
        data = json.loads(path.read_text("utf8"))
        return data if isinstance(data,dict) else {}
    except (ValueError,OSError):
        return {}


def save(path, data):
    tmp = path.with_name("."+secrets.token_hex(12)+".tmp")
    with tmp.open("xb") as f:
        f.write(json_bytes(data))
    for attempt in range(15):
        try:
            os.replace(tmp,path)
            return
        except PermissionError:
            if attempt==14:
                raise
            time.sleep(.025)


def safe_directory(root, child=""):
    path = (root/child).absolute()
    require(path.resolve()==path and path.is_relative_to(root), "工具的输出目录不能是目录联接或符号链接")
    path.mkdir(parents=True,exist_ok=True)
    return path


@contextmanager
def exclusive(cache):
    import msvcrt
    lock = cache/"convert.lock"
    require(lock.resolve()==lock, "缓存锁位置异常")
    with lock.open("a+b") as fp:
        fp.seek(0)
        try:
            msvcrt.locking(fp.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:
            raise Invalid("另一个本地转换正在进行，请稍后再试") from exc
        yield


def inventory(folder):
    result = {}
    for file in sorted(folder.rglob("*")):
        require(file.resolve()==file, "缓存包含外部链接")
        if file.is_file() and file.name!="receipt.json":
            require(file.stat().st_size <= (96<<20), "缓存文件大小异常")
            result[file.relative_to(folder).as_posix()] = digest(file.read_bytes())
    return result


def verify(path, revision, stamp_id):
    try:
        if (not path.is_dir() or path.resolve()!=path or (path/"receipt.json").resolve()!=path/"receipt.json"
                or (path/"receipt.json").stat().st_size>8<<20):
            return None
        raw = (path/"receipt.json").read_bytes()
        if digest(raw)!=stamp_id:
            return None
        doc = json.loads(raw)
        require(doc["schema"]==1 and doc["key"]==revision and doc["files"]==inventory(path),
                "缓存文件不一致")
        return doc
    except (Invalid,ValueError,KeyError,TypeError,OSError):
        return None


def convert(kk_root,card,output,report,*,mods=None,rebuild=False,reindex=False,software=False):
    start = time.perf_counter()
    kk = installation(kk_root)
    output = Path(output).absolute()
    require(not output.is_relative_to(kk),"请选择 KK 安装目录以外的缓存位置")
    cache = safe_directory(output)
    source = {f.name:digest(f.read_bytes().replace(b"\r\n",b"\n"))
              for f in Path(__file__).parent.glob("*.py")}
    with exclusive(cache):
        libraries = safe_directory(cache,"Libraries")
        db,library = ensure(kk,libraries,stamp(source),report,reindex=reindex,software=software)
    if card is None:
        return dict(library=library,cache=library["cache"],seconds=round(time.perf_counter()-start,3))
    report(15,"正在读取原始 KK 卡与 KKEx 数据")
    info,body,clothes = decode(read_card(card))
    root = mods_folder(mods) if mods else kk/"mods"
    if not mods and root.exists():
        root = actual(root)
        require(root.is_dir(),"所选 KK 下的 mods 不是目录")
    report(16,"查找本机 MOD · "+info["label"])
    pointers = safe_directory(cache,"Index")
    packages = safe_directory(cache,"Packages")
    index = pointers/("mods-"+stamp(os.path.normcase(str(root)))[:20]+".json")
    try:
        slots = unqualified(info,clothes,db["rows"])
        wanted,sources,hints,opened = resolve(root,info,{} if reindex else load(index),report,
                                              abdata=kk/"abdata",untagged=slots)
    except MissingMods as exc:
        if hasattr(exc,"hints"):
            with exclusive(cache):
                save(index,exc.hints)
        exc.library = library
        exc.actor = info["actor"]
        raise
    fingerprint = stamp(dict(format=FORMAT,installation=library["id"],library=library["sha256"],
                             code=source,card=info["card_sha256"],mods=wanted,
                             inferred=info.get("inferred",{}),references=info["references"]))
    marker = pointers/("package-"+fingerprint+".json")
    report(18,"正在复核本机缓存")
    with exclusive(cache):
        if hints is not None and (opened or reindex or len(hints)!=len(load(index))):
            save(index,hints)
        pointer = load(marker)
        package = pointer.get("id","")
        result = None
        if (not rebuild and isinstance(package,str) and len(package)==16 and
                all(c in "0123456789abcdef" for c in package)):
            result = verify(packages/package,fingerprint,pointer.get("receipt"))
        if result:
            try:
                previous=result["info"]["stock_inputs"]
                if any(signature(local_asset(kk/"abdata",n))!=v for n,v in previous.items()):
                    result=None
            except (Invalid,KeyError,TypeError,OSError):
                result=None
        cached = result is not None
        if not cached:
            package = fingerprint[:16]
            while (packages/package).exists() or (packages/package).is_symlink():
                package = secrets.token_hex(8)
            pending = packages/(".partial-"+secrets.token_hex(12))
            pending.mkdir()
            try:
                info.update(mods=wanted)
                assets = build(pending,db,info,body,clothes,sources,report,root=kk/"abdata",software=library["driver"]=="WARP")
                result = dict(schema=1,key=fingerprint,library_sha256=library["sha256"],info=info,
                              assets=assets,files=inventory(pending))
                raw = json_bytes(result)
                (pending/"receipt.json").write_bytes(raw)
                report(96,"正在验证全部部件与缓存清单")
                require(verify(pending,fingerprint,digest(raw))==result, "输出未通过完整性检查")
                pending.rename(packages/package)
                save(marker,dict(id=package,receipt=digest(raw)))
            finally:
                if pending.is_dir() and pending.parent==packages and pending.resolve()==pending:
                    # Only delete the private staging directory made by this call.
                    shutil.rmtree(pending)
    assets = result["assets"]
    return dict(library=library,id=package, path=str(packages/package), cache="hit" if cached else "built",
                actor=info["actor"],label=info["label"],accessories=assets.get("accessories",0),card=info["card_sha256"],head=assets["head"]["sha256"],
                revision=assets["revision"],items=assets["items"],presets=assets["presets"],
                coordinates=assets["coordinates"],body=info["body_guid"],scanned=opened,
                vertices=assets["body"]["vertices"],mods=len(sources),
                notes=result["info"].get("approximations",[]),extensions=result["info"].get("extensions",{}),
                seconds=round(time.perf_counter()-start,3))

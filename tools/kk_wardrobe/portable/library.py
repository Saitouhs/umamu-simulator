"""Per-installation, rebuildable local index. Nothing here is distributed."""
import json
import os
import secrets
import zlib

import msgpack

from .card import Invalid, digest, require
from .catalog import compile_library, lists, local_asset, signature
from .schema import FORMAT, stamp
from .sources import actual

MAX_PACKED = 32 << 20
MAX_DATA = 96 << 20


def installation(value):
    root = actual(value)
    if root.name.lower() in ("mods","abdata") and not (root/"abdata").is_dir():
        root = actual(root.parent)
    require(root.is_dir() and (root/"abdata").is_dir(),
            "请选择 Koikatu 根目录，里面应有 abdata。单独的 MOD 文件夹不能提供原版数据。")
    assets = actual(root/"abdata")
    require((assets/"chara/oo_base.unity3d").is_file(),"所选 KK 缺少 abdata/chara/oo_base.unity3d")
    return root


def snapshot(root,names):
    inputs = {}
    for name in names:
        f = local_asset(root,name)
        inputs[name] = signature(f)
    return inputs


def encode(data):
    payload = msgpack.packb(data,use_bin_type=True)
    require(len(payload)<=MAX_DATA, "KK 原版库超过本机支持范围")
    packed = zlib.compress(payload,3)
    require(len(packed)<=MAX_PACKED,"KK 原版库过大")
    return packed


def decode(raw,sha):
    require(len(raw)<=MAX_PACKED and digest(raw)==sha, "KK 本地库校验失败")
    inflater = zlib.decompressobj()
    data = inflater.decompress(raw,MAX_DATA)
    require(inflater.eof and not inflater.unused_data,"KK 本地库不完整")
    db = msgpack.unpackb(data,raw=False,max_bin_len=32<<20,max_array_len=200000,
                         max_map_len=40000,max_str_len=1<<20)
    require(isinstance(db,dict) and db["format"]==FORMAT,"KK 本地库版本不匹配")
    require({"inputs","rig","entries","garments","stock","skin","driver"}<=db.keys(),"KK 本地库字段缺失")
    return db


def current(header,archive,root,code):
    if not header.is_file() or not archive.is_file():
        return None
    try:
        if header.stat().st_size>2<<20 or archive.stat().st_size>MAX_PACKED:
            return None
        note = json.loads(header.read_text("utf8"))
        if (note["code"]!=code or note["version"]!=FORMAT or note["lists"]!=lists(root)
                or snapshot(root,note["files"])!=note["files"]):
            return None
        data = decode(archive.read_bytes(),note["sha256"])
        if data["inputs"].keys()!=note["files"].keys() or note["inputs"]!=data["inputs"]:
            return None
        return data,note["sha256"]
    except (KeyError,IndexError,ValueError,TypeError,AttributeError,OverflowError, RecursionError,
            OSError,zlib.error,msgpack.exceptions.UnpackException):
        # Corruption or an older build is a cache miss. Do not reuse a stale
        # package when the source is no longer present.
        return None


def atomic(path, payload):
    tmp = path.with_name("."+secrets.token_hex(12)+".tmp")
    try:
        with tmp.open("xb") as out:
            out.write(payload)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def ensure(kk, cache, code, report, *, reindex=False, software=False):
    # Caller holds the cache writer lock. Never read another install's library.
    root = kk/"abdata"
    key = stamp([os.path.normcase(str(kk)),software])[:24]
    folder = cache/("kk-"+key)
    require(folder.resolve()==folder,"KK 库目录不能使用外部链接")
    folder.mkdir(exist_ok=True)
    header = folder/"index.json"
    archive = folder/"wardrobe.kkdb"
    require(header.resolve()==header and archive.resolve()==archive,"本地库不能使用外部链接")
    hit = None if reindex else current(header,archive,root,code)
    if hit:
        db,sha = hit
        report(14,"已复用本机 KK 原版库 · %d 条记录"%len(db["entries"]))
    else:
        db = compile_library(root,report,software=software)
        files = snapshot(root,db["inputs"])
        require(files==db.pop("snapshot"),"建库时安装目录发生变化，请重试")
        payload = encode(db)
        sha = digest(payload)
        note = dict(version=FORMAT,code=code,sha256=sha,driver=db["driver"],lists=lists(root),
                    files=files,inputs=db["inputs"],
                    entries=len(db["entries"]),garments=len(db["garments"]))
        # Round-trip before publication. A failed rebuild cannot overwrite an
        # earlier user package. A partial library pair rebuilds next launch.
        db = decode(payload,sha)
        atomic(archive,payload)
        atomic(header,json.dumps(note,indent=2,ensure_ascii=False).encode("utf8"))
        report(14,"本地 KK 库已生成 · %d 条记录，%d 件已适配原版衣物"%(
            len(db["entries"]),len(db["garments"])))
    return db,dict(id=key,sha256=sha,cache="hit" if hit else "built",entries=len(db["entries"]),
                   garments=len(db["garments"]),files=len(db["inputs"]),driver=db["driver"])

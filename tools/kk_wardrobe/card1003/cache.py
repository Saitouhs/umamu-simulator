"""Two independent verified caches, for native captures and playable assemblies."""
from pathlib import Path
import re
import secrets
import time

import bake
import convert
from card1003 import reader, capture

WORK = capture.WORK
CODE = Path(__file__).resolve().parent


def key_for(paths):
    return reader.signature([(p.name,reader.hashed(p.read_bytes().replace(b"\r\n",b"\n"))) for p in paths])


def stock_stamp(root):
    # KK's original tables and manifests determine the native asset selection.
    # Bound the rescan to the actual categories, never hashing all 37+ GB of mods.
    base = root/"abdata"
    sources = [base/"abdata",base/"action/animator/00.unity3d",base/"list/customshape.unity3d",
               *(base/"list/shapecorrect").rglob("*.unity3d"),
               *base.glob("abdata_*"),*(base/"chara").glob("*.unity3d"),
               *(base/"list/characustom").glob("*.unity3d")]
    stamp = []
    for p in sorted(sources):
        if not p.is_file():
            if p.name in ("00.unity3d","abdata","customshape.unity3d"):
                raise FileNotFoundError("缺少恋活原版文件 " + str(p))
            continue
        s = p.stat()
        entry = [p.relative_to(base).as_posix(),s.st_size,s.st_mtime_ns]
        if p.name=="customshape.unity3d":
            entry.append(bake.sha(p))
        stamp.append(entry)
    if not (base/"list/characustom").is_dir() or not (base/"chara").is_dir():
        raise ValueError("所选目录的原版服装数据不完整")
    return reader.signature(stamp)


def record(kind, key):
    return WORK/"Records"/(kind+"-"+key+".json")


def inventory(folder):
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise ValueError("不允许链接到缓存外")
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = bake.sha(path)
    return files


def lookup(kind, key):
    # Treat malformed or partially-written files as misses. The caller always
    # builds in a new directory; existing live games keep their pinned path.
    try:
        row = convert.load(record(kind,key))
        if row.get("key")!=key or row.get("schema")!=1 or not re.fullmatch("[a-f0-9]{16}",row["id"]):
            return None
        folder = reader.inside(WORK,WORK/kind/row["id"])
        files = row["files"]
        required = ("receipt.json","slots/active.json","head.json","heads/1003_09_h00.glb") if kind=="Packages" else (
            "request.json","head/actor.json","coord0/binding.json","coord6/binding.json","capture.log")
        if not all(f in files for f in required) or inventory(folder)!=files:
            return None
        if kind=="Packages":
            receipt = convert.load(folder/"receipt.json")
            if receipt["cache_key"]!=key or receipt["info"]["card_sha256"]!=bake.CARD_ID:
                return None
        return folder
    except (OSError,KeyError,ValueError,AttributeError,TypeError):
        return None


def store(kind,key,folder):
    if folder.parent!=WORK/kind or not re.fullmatch("[a-f0-9]{16}",folder.name):
        raise ValueError("缓存条目路径无效")
    entry = dict(schema=1,key=key,id=folder.name,files=inventory(folder))
    convert.write(record(kind,key),entry)


def fingerprint(root, info):
    return dict(schema=1,root=str(root),card=info["card_sha256"],
                mods={g:list(reader.PACKAGES[g]) for g in sorted({r["guid"] for r in info["references"].values()})},
                original=stock_stamp(root),adapter=key_for([*capture.CAPTURE_VERSION,CODE/"capture.py",CODE/"reader.py"]))


def package_key(snapshot, extra):
    code = key_for([CODE/"pack.py",bake.HERE/"converter/assemble.py",bake.HERE/"package.py",
                    bake.HERE/"converter/listing.py"])
    return reader.signature(dict(schema=1,inputs=snapshot,code=code,extra=extra["revision"] if extra else None))


def last_wardrobe(enabled):
    if not enabled or not convert.INDEX.is_file():
        return None
    data = convert.load(convert.INDEX)
    if not re.fullmatch("[a-f0-9]{16}",data["revision"]) or data["revision"]!=convert.load(convert.DEST/"active.json")["revision"]:
        raise ValueError("本地扩展衣柜正在更新，请稍后重试或取消附加衣柜")
    return data


def convert_card(path, report, *, extra=True, rebuild=False, reindex=False):
    started = time.monotonic()
    report(3, "正在读取 1003 角色卡和七组搭配")
    root = reader.local_root(path)
    info,body,blocks = reader.decode(root)
    capture.safe_directory(WORK)
    for group in ("Records","Packages","Index","Runs"):
        capture.safe_directory(WORK/group)
    report(9,"正在核对卡内 MOD 版本")
    idx = WORK/"Index"/(reader.signature(str(root))[:16]+".json")
    paths, scan = reader.find_mods(root,idx,info["references"],report,reindex)
    source = fingerprint(root,info)
    selected = last_wardrobe(extra)
    rawkey = reader.signature(source)
    key = package_key(source,selected)
    report(17, "头部 v0.48.0   ·   V028 32 身体 v1.0.0   ·   校内服 v1.0")
    active = None if rebuild else lookup("Packages",key)
    hit = "ready"
    if not active:
        # A cold capture owns both the shared Unity lock and its own input
        # folder. Cache hits never wait for an unrelated clothes conversion.
        with convert.exclusive():
            selected = last_wardrobe(extra)
            key = package_key(source,selected)
            active = None if rebuild else lookup("Packages",key)
            if not active:
                from card1003 import pack
                resolved = reader.parts(paths, info["references"])
                raw = None if rebuild else lookup("Runs",rawkey)
                hit = "parts"
                if not raw:
                    hit = "converted"
                    capture.prepare(root/reader.CARD,report)
                    raw = capture.export(root,info,body,blocks,paths,resolved,report)
                    if (source!=fingerprint(root,info) or bake.sha(root/reader.CARD)!=info["card_sha256"] or
                            any(bake.sha(p)!=reader.PACKAGES[g][1] for g,p in paths.items())):
                        raise RuntimeError("转换期间原件已改变，没有切换缓存，请重新读取")
                    store("Runs",rawkey,raw)
                report(84,"正在绑定共用骨架和九个独立服装槽")
                pending = capture.safe_directory(WORK/"Packages"/secrets.token_hex(8))
                summary = pack.build(raw,pending,info,selected)
                report(93,"正在校验头部、衣物和身体遮罩")
                receipt = dict(schema=1,cache_key=key,raw=raw.name,source=source,info=info,
                               dependencies={guid:p.relative_to(root).as_posix() for guid,p in paths.items()},
                               resources=resolved,assets=summary,extra=selected["revision"] if selected else "")
                convert.write(pending/"receipt.json",receipt)
                store("Packages",key,pending)
                active = pending
    detail = convert.load(active/"receipt.json")
    stats = detail["assets"]
    return dict(id=active.name,revision=stats["revision"],raw=detail["raw"],head=stats["head"]["sha256"],
                items=stats["items"],presets=stats["presets"],cache=hit,root=str(root),scan=scan,
                card=info["card_sha256"],extra=bool(selected),seconds=round(time.monotonic()-started,3))

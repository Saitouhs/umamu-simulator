"""Resolve an actual KK card against a single selected installation. No plugin code is run."""
from __future__ import annotations
from pathlib import Path
import csv
import hashlib
import io
import json
import os
import secrets
import xml.etree.ElementTree as ET
import zipfile

from converter.listing import digest, read

FILENAME = "LOCAL_Koikatu_F_20261219141207208_UMA 1003_09_h00.png"
CARD = Path("UserData/chara/female") / FILENAME
ACTOR = "1003_09_h00"
HEAD = "saitou.umapair.collection.1003.28bd5b95513e.native0_48_0"
SCHOOL = "uma_school_s_modpack_kai"
BODY_MOD = "saitou.v028neck.32_df4267729a"
BODY_GUID = BODY_MOD + ".body"
BODY_PLUGIN = "com.deathweasel.bepinex.uncensorselector"
BODY_ENTRY = "abdata/chara/oo_base_v028graft_32_df4267729a.unity3d"
BODY_MEMBER = "dc9cc4b4a737c40bb80a2d50aeeb2b2936525e95d7ec3e61323afff2d982655e"
BODY_VERTICES = 9161
# This card encodes a version in the head GUID. The school reference only
# supplies GUID + item. Pin the validated distribution explicitly in that case.
PACKAGES = {
    HEAD: ("0.48.0", "5651df9717ad947f73f624269fddd53c0f721302d2c233068441c8f8079c6b26"),
    SCHOOL: ("1.0", "0ef06617f437586a9b058571314a8fe40e652cb6c67f52e4ae1a604ca3642537"),
    BODY_MOD: ("1.0.0", "bb76ef1dc644106cfe80588ed8fded2b6d4268f6a4d8cb9bea3cfecc872f900b"),
}
BODY = "abdata/chara/oo_base_saitou_uma_generic_neck_tongue_v028.unity3d"
BASE_HASH = "034a1400d1c68d63e5310f82e9cd093872ae3a6f0cf9c9f246536bd802268ae7"
LABELS = ("学生服（校内）", "学生服（校外）", "体育服", "泳装", "社团服", "便服", "睡衣")
FIELDS = {
    "ChaFileFace.headId": ("face", 100, HEAD),
    "ChaFileHair.HairBack": ("hair", 101, HEAD),
    "ChaFileFace.Pupil1": ("left", 408, HEAD),
    "ChaFileFace.Pupil2": ("right", 408, HEAD),
    "outfit0.ChaFileClothes.ClothesTop": ("top", 105, SCHOOL),
}


def hashed(blob):
    return hashlib.sha256(blob).hexdigest()


def signature(data):
    return hashed(json.dumps(data, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode())


def inside(root, path):
    actual = path.resolve(strict=True)
    if not actual.is_relative_to(root) or actual != path.absolute():
        raise ValueError("需要所选 KK 目录内的实际文件，发现链接或越界路径 " + str(path))
    return actual


def local_root(value):
    # Reject network paths up front. Only the selected local installation is needed.
    s = str(value).strip().strip('"')
    if not s or s.replace("\\", "/").startswith("//"):
        raise ValueError("请选择本机 Koikatu 游戏根目录")
    folder = Path(s).expanduser().resolve(strict=True)
    if not (folder/"abdata/abdata").is_file() or not (folder/"mods").is_dir():
        raise ValueError("根目录应同时包含 abdata、mods 和 UserData")
    for rel in ["abdata", "abdata/abdata", "mods"]:
        inside(folder, folder/rel)
    return folder


def decode(root, relative=CARD):
    import msgpack
    import bake

    path = root / relative
    if not path.is_file():
        raise FileNotFoundError("所选目录找不到 1003 角色卡 " + str(relative))
    path = inside(root, path)
    if not path.is_relative_to(root/"UserData/chara") or path.suffix.lower() != ".png":
        raise ValueError("请选择 UserData/chara 内的角色卡")
    if not 1000 < path.stat().st_size <= 16 << 20:
        raise ValueError("角色卡文件大小无效")
    raw = path.read_bytes()
    if hashed(raw) != bake.CARD_ID:
        raise ValueError("这不是本次指定的 1003_09_h00 原卡，文件内容已变化")
    # Only the optional legacy reader for a verified original needs kkloader.
    from kkloader import KoikatuCharaData
    parsed = KoikatuCharaData.load(raw)
    custom = parsed.Custom.data
    coords = parsed.Coordinate.data
    if len(coords) != 7 or any(any(a["type"] != 120 for a in c["accessory"]["parts"]) for c in coords):
        raise ValueError("1003 搭配数量或饰品配置不符")
    status = parsed.Status.data
    states = list(status["clothesState"])
    if status["coordinateType"] != 0 or status["shoesType"] != 1 or len(states) != 9 or any(states):
        raise ValueError("1003 初始服装状态不符")
    refs = {}
    face = custom["face"]
    expected = dict(face=face["headId"], hair=custom["hair"]["parts"][0]["id"],
                    left=face["pupil"][0]["id"], right=face["pupil"][1]["id"],
                    top=coords[0]["clothes"]["parts"][0]["id"])
    data = parsed.KKEx.data["com.bepis.sideloader.universalautoresolver"][1]["info"]
    for blob in data:
        link = msgpack.unpackb(blob, raw=False, strict_map_key=False)
        prop = link["Property"]
        if prop not in FIELDS:
            raise ValueError("未适配的卡内引用 " + prop)
        role, category, guid = FIELDS[prop]
        if (role in refs or link["ModID"] != guid or link["CategoryNo"] != category
                or link["Slot"] != expected[role]):
            raise ValueError("卡内清单与原始资源编号不一致 " + prop)
        refs[role] = dict(guid=link["ModID"], category=category, id=link["Slot"], field=prop)
    if set(refs) != set(expected):
        raise ValueError("卡内 MOD 引用不完整")
    # This is an extended save field, not a numeric Sideloader row. The
    # generic rig bundled with the head is not the selected body.
    body_id = parsed.KKEx.data[BODY_PLUGIN][1]["BodyGUID"]
    if body_id != BODY_GUID:
        raise ValueError("未适配的卡内身体标识 " + str(body_id))
    refs["body"] = dict(guid=BODY_MOD,field="BodyGUID",plugin=BODY_PLUGIN,id=body_id)

    def block(section):
        blob = msgpack.packb(section, use_single_float=True, use_bin_type=True)
        if len(blob).to_bytes(4, "little")+blob not in raw:
            raise ValueError("不能在原卡中验证对应的 MessagePack 块")
        return blob

    body = custom["body"]
    parts = [c["clothes"] for c in coords]
    if len(body["shapeValueBody"]) != 44 or any(len(c["parts"]) != 9 for c in parts):
        raise ValueError("角色体型或衣物槽位不符")
    blocks = [block(v) for v in parts]
    info = dict(actor=ACTOR, card_sha256=hashed(raw), references=refs, selected=status["coordinateType"],
                shoe=status["shoesType"] + 7, states=states, body_sha256=hashed(block(body)),
                sliders=body["shapeValueBody"], skin=body["skinMainColor"],
                coordinates=[dict(index=i, name=LABELS[i], ids=[p["id"] for p in c["parts"]],
                                  split=c["subPartsId"], sha256=hashed(blocks[i])) for i,c in enumerate(parts)])
    return info, block(body), blocks


def manifest(z):
    entries = [e for e in z.infolist() if e.filename.casefold() == "manifest.xml"]
    if len(entries) != 1:
        raise ValueError("清单缺失或重复")
    blob = read(z, entries[0].filename, 1 << 20)
    if b"<!DOCTYPE" in blob.upper():
        raise ValueError("不支持带 DTD 的 manifest")
    fields = {e.tag.split("}")[-1].lower(): (e.text or "").strip() for e in ET.fromstring(blob)}
    return fields.get("guid", ""), fields.get("version", "")


def find_mods(root, index, refs, report, refresh=False):
    """Keep lightweight per-install metadata. Rehash actual matches on every load."""
    old = {}
    if not refresh and index.is_file():
        try:
            doc = json.loads(index.read_text("utf8"))
            if doc.get("schema") == 1 and doc.get("root") == str(root) and isinstance(doc.get("files"), dict):
                old = doc["files"]
        except (ValueError, OSError, AttributeError):
            pass
    want = {r["guid"] for r in refs.values()}
    files, selected, versions = {}, {}, {g:set() for g in want}
    opened = 0
    # There is exactly one accepted content digest per reference on this card.
    # If all cached paths still resolve to those bytes, additions elsewhere
    # cannot change the selection. Re-index when a dependency moves or changes.
    if old:
        for key, row in old.items():
            if (not isinstance(row,list) or len(row)!=5 or not isinstance(row[3],str)
                    or row[3] not in want or Path(key).is_absolute() or ".." in Path(key).parts
                    or Path(key).parts[:1] != ("mods",) or not key.lower().endswith(".zipmod")):
                continue
            guid = row[3]
            try:
                path = inside(root,root/key)
                if (row[4]==PACKAGES[guid][0] and path.stat().st_size<=256<<20
                        and digest(path)==PACKAGES[guid][1]):
                    selected[guid] = path
            except (OSError,ValueError):
                pass
        if set(selected)==want:
            return selected,dict(zipmods=len(old),manifests_read=0,matched=len(selected))
        selected.clear()

    def on_error(error):
        raise error

    for folder, dirs, names in os.walk(root/"mods", onerror=on_error, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not (Path(folder)/d).is_junction() and not (Path(folder)/d).is_symlink())
        for name in sorted(names):
            if not name.lower().endswith(".zipmod"):
                continue
            path = Path(folder) / name
            if path.is_symlink():
                continue
            key = path.relative_to(root).as_posix()
            stat = path.stat()
            stamp = [stat.st_size, stat.st_mtime_ns, stat.st_ino]
            row = old.get(key)
            if not isinstance(row,list) or len(row)!=5 or row[:3]!=stamp or not all(isinstance(v,str) for v in row[3:]):
                opened += 1
                if opened % 500 == 1:
                    report(12, "正在索引本机 MOD，已读取 %d 个清单" % (opened-1))
                try:
                    with zipfile.ZipFile(path) as z:
                        guid, version = manifest(z)
                except (OSError,ValueError,KeyError,zipfile.BadZipFile,zipfile.LargeZipFile,ET.ParseError,
                        RuntimeError,LookupError,UnicodeError,NotImplementedError):
                    guid, version = "", ""
                row = [*stamp,guid,version]
            files[key] = row
            guid, version = row[3:]
            if guid not in want:
                continue
            versions[guid].add(version or "无版本")
            expected, check = PACKAGES[guid]
            if version != expected or stat.st_size > 256<<20 or digest(inside(root,path)) != check:
                continue
            with zipfile.ZipFile(path) as z:
                if manifest(z) == (guid,expected):
                    selected.setdefault(guid,path)

    if files != old:
        # Multiple Godot windows may be reading the same installation.
        tmp = index.with_name(index.name+"."+secrets.token_hex(8)+".new")
        with tmp.open("x",encoding="utf8") as fp:
            json.dump(dict(schema=1,root=str(root),files=files),fp,ensure_ascii=False)
        os.replace(tmp,index)
    missing = want - selected.keys()
    if missing:
        if not refresh and old:
            return find_mods(root,index,refs,report,True)
        problems = []
        for guid in sorted(missing):
            version = PACKAGES[guid][0]
            suffix = "未安装" if not versions[guid] else "目录中发现 " + ", ".join(sorted(versions[guid])) + "，版本或文件哈希不符"
            problems.append(guid + "  v" + version + "（" + suffix + "）")
        raise ValueError("缺少原卡指定的 MOD，未替换成其他版本\n" + "\n".join(problems))
    return selected, dict(zipmods=len(files),manifests_read=opened,matched=len(selected))


def parts(paths, refs):
    """Resolve five original rows and one independent BodyGUID."""
    matches = {}
    for guid, path in paths.items():
        with zipfile.ZipFile(path) as z:
            if guid == BODY_MOD:
                tag, = ET.fromstring(read(z,"manifest.xml",1<<20)).findall("./KK_UncensorSelector/body")
                member = "abdata/"+tag.findtext("oo_base/file")
                if (tag.findtext("guid") != refs["body"]["id"] or tag.findtext("sex")!="Female"
                        or tag.findtext("oo_base/asset")!="p_cf_body_00" or member!=BODY_ENTRY
                        or hashed(read(z,member,64<<20))!=BODY_MEMBER):
                    raise ValueError("角色卡身体与已安装 MOD 的身体清单不符")
                matches["body"] = dict(entry=member,asset=tag.findtext("oo_base/asset"),sha256=BODY_MEMBER,
                                       body_guid=refs["body"]["id"],vertices=BODY_VERTICES)
                continue
            found = {}
            for name in z.namelist():
                if not (name.lower().startswith("abdata/list/characustom/") and name.lower().endswith(".csv")):
                    continue
                rows = [r for r in csv.reader(io.StringIO(read(z,name,2<<20).decode("utf-8-sig"))) if any(r)]
                category = int(rows[0][0])
                for row in rows[4:]:
                    data = dict(zip(rows[3],row,strict=True))
                    for role, ref in refs.items():
                        if role=="body":
                            continue
                        if (guid,category,int(data["ID"])) != (ref["guid"],ref["category"],ref["id"]):
                            continue
                        if role in matches:
                            raise ValueError("MOD 清单存在重复行 " + role)
                        entry = "abdata/"+data["MainAB"]
                        if entry not in found:
                            found[entry] = hashed(read(z,entry,128<<20))
                        matches[role] = dict(entry=entry,asset=data["EyeTex" if category==408 else "MainData"],
                                             sha256=found[entry],listId=int(data["ID"]))
            if guid == HEAD:
                if hashed(read(z,BODY,128<<20)) != BASE_HASH:
                    raise ValueError("1003 头部骨架与 V028 参照不匹配")
    if set(matches) != set(refs) or matches["top"]["asset"]!="uma_school_s_top_kai":
        raise ValueError("未找到完整的头、发、双眼及校内服资源")
    return matches

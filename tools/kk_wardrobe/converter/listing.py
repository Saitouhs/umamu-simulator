"""Read KK clothing lists as data. Do not extract arbitrary archive paths."""
import csv
import hashlib
import io
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

SLOTS = ("上衣", "下装", "内搭上装", "内搭下装", "手套", "连裤袜", "袜子", "室内鞋", "室外鞋")
CATEGORIES = tuple(range(105,113)) + (200,201,202,210,211,212)
SPLIT = {200:1, 210:2}
LIMIT = 256 << 20


def digest(path):
    with Path(path).open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def clean_bundle(text):
    v = text.strip().replace("\\","/")
    if (not v.startswith("chara/") or not v.endswith(".unity3d") or
            any(k in ("", ".", "..") for k in v.split("/")) or ":" in v or "\0" in v):
        raise ValueError("不支持的服装资源路径 " + v[:140])
    return v


def read(z, entry, cap):
    info = z.getinfo(entry)
    if info.file_size > cap or info.flag_bits & 1:
        raise ValueError("资源过大或加密 " + entry)
    with z.open(info) as f:
        data = f.read(cap+1)
    if len(data) != info.file_size:
        raise ValueError("包内文件长度不符 " + entry)
    return data


def table(blob):
    try:
        text = blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = blob.decode("cp932")
    rows = [r for r in csv.reader(io.StringIO(text)) if any(k.strip() for k in r)]
    if len(rows) < 5:
        return []
    category = int(rows[0][0])
    if category not in CATEGORIES:
        return []
    keys = [x.strip() for x in rows[3]]
    while keys and not keys[-1]:
        keys.pop()
    if not {"ID","MainData","MainAB","Name"} <= set(keys) or len(set(keys)) != len(keys):
        raise ValueError("无效的服装 CSV 表头")
    out = []
    for values in rows[4:]:
        if not values[0].strip() or values[0].strip().startswith("#"):
            continue
        if len(values) < len(keys) or any(x.strip() for x in values[len(keys):]):
            raise ValueError("服装 CSV 列数不一致")
        fields = dict(zip(keys,values))
        ident = int(fields["ID"])
        if not (0 < ident < 2**31):
            raise ValueError("无效原始服装编号")
        if fields["MainData"] in ("0","p_dummy",""):
            continue
        out.append(dict(category=category,distribution=int(rows[1][0] or 0),
                        id=ident,name=fields["Name"],fields=fields))
    return out


def inspect(path):
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() != ".zipmod":
        raise ValueError("只接受本地 .zipmod 文件")
    with ZipFile(path) as z:
        members = z.namelist()
        if len(members)>15000 or len({p.casefold() for p in members})!=len(members):
            raise ValueError("重复或过多的包内文件")
        lookup = {p.lower():p for p in members}
        xml = read(z,lookup["manifest.xml"],256<<10)
        if b"<!DOCTYPE" in xml.upper():
            raise ValueError("不支持带 DTD 的清单")
        manifest = ET.fromstring(xml)
        guid = (manifest.findtext("guid") or "").strip()
        if not guid or len(guid)>256:
            raise ValueError("缺少 zipmod GUID")
        rows = {}
        for name in sorted(members):
            key = name.lower()
            if key.startswith("abdata/list/characustom/") and key.endswith(".csv"):
                for row in table(read(z,name,2<<20)):
                    k = (row["category"],row["id"])
                    if k in rows:
                        raise ValueError(f"槽位冲突 {guid} {k}")
                    rows[k] = row
        return dict(guid=guid,path=str(path),sha256=digest(path),version=manifest.findtext("version",""),
                    rows=rows,files=lookup)


def choices(mod):
    """A regular KK row is an item. A/B/C lists form the existing KK top type."""
    rows = mod['rows']
    for (category,ident), row in rows.items():
        if category >= 200:
            continue
        yield category,ident,[row],row["name"]
    for start,top in SPLIT.items():
        groups = [[r for k,r in rows.items() if k[0]==cat] for cat in range(start,start+3)]
        if not all(groups):
            continue
        for first in groups[0]:
            ident = first["id"]
            parts = [first]
            for options in groups[1:]:
                hit = next((x for x in options if x["id"]==ident),None)
                if hit is None and len(options)!=1:
                    raise ValueError(f"分件对应不唯一，请明确指定 {start}:{ident} 的三件编号")
                parts.append(hit or options[0])
            yield start,ident,parts,first["name"]


def spec(text):
    sections = text.split(":")
    if len(sections) != 2 or not all(s.isdigit() for s in sections):
        raise ValueError("请用类别:编号，例如 106:5")
    category,ident = map(int,sections)
    if category not in CATEGORIES or not 0 <= ident < 2**31:
        raise ValueError("不是有效的 KK 衣物清单编号")
    return category,ident


def item(category,ident,name,source,split=None,original=None):
    slot = 0 if category in SPLIT else category-105
    if not 0 <= slot <= 7:
        raise ValueError("分件须组成完整上衣")
    # Both shoe lists reference the same 112 inventory. Capture its outdoor geometry once.
    if slot==7:
        slot = 8
    subparts = list(split or [0,0,0])
    if len(subparts)!=3:
        raise ValueError("上衣必须给出三个分件")
    ident0 = ident if original is None else original
    token = hashlib.sha256(f"{source['guid']}|{category}|{ident0}|{subparts if source['guid']=='stock' else ''}".encode()).hexdigest()
    return dict(key="item-"+token[:16], name=name, slot=slot, category=category,
                id=SPLIT.get(category,ident), original=ident0, set=-1, split=subparts,
                shoe=1,coordinate=0,extras=0,summer=False,source=source)


def stock_item(text,records):
    labels,_,extra = text.partition("/")
    category,ident = spec(labels)
    split = [int(x) for x in extra.split(",")] if extra else None
    if category >= 200:
        raise ValueError("原版分件用 105:1/a,b,c 或 105:2/a,b,c")
    if category==105 and ident in (1,2) and split is None:
        raise ValueError("水手服或外套须指定三个分件编号")
    if (category,ident) not in records:
        raise ValueError(f"原版衣物不存在 {labels}")
    rec=records[category,ident]
    # KK uses p_dummy as the container for the A/B/C jacket and sailor
    # families. Their geometry lives in 200-202 and 210-212, including ID 0.
    if not ident or (rec["asset"]=="p_dummy" and split is None):
        raise ValueError("空槽通过隐藏表示")
    if split is not None:
        if category!=105 or ident not in (1,2) or len(split)!=3:
            raise ValueError("仅支持水手服或外套的三个分件")
        for i,value in enumerate(split):
            if ((200 if ident==1 else 210)+i,value) not in records:
                raise ValueError("分件不存在")
    name = rec["name"]
    if split is not None:
        name = ("水手上衣" if ident==1 else "组合外套") + " · " + "/".join(map(str,split))
    return item(category,ident,name,dict(guid="stock",asset=rec["asset"],bundle=rec["bundle"]),split)

def include(plan,mod,folder,only=()):
    """Copy just referenced bundles, keyed by digest. No plugin or script files."""
    selected = set(map(spec,only))
    source = {k:mod[k] for k in ("guid","sha256","version")}
    entries = list(choices(mod))
    available = {(c,n) for c,n,_,_ in entries}
    if selected - available:
        raise ValueError(f"包内没有完整的所选服装 {selected-available}")
    if not available:
        raise ValueError(f"{source['guid']} 没有完整的原版服装类别或 A/B/C 三件组")
    occupied = {(r['category'],int(r['values'][r['keys'].index('ID')])) for r in plan["rows"]}
    existing = {f["name"]:f["sha256"] for f in plan["files"]}
    assigned = {}
    folder.mkdir(parents=True,exist_ok=True)
    total = 0
    with ZipFile(mod["path"]) as z:
        def install(row):
            nonlocal total
            category = row['category']
            key = (category,row["id"])
            if key in assigned:
                return assigned[key]
            fields = dict(row["fields"])
            # Deterministic temporary IDs avoid overwriting stock and avoid
            # collisions when two unrelated GUIDs use the same numeric ID.
            ident = 81000000 + int(hashlib.sha256(f"{source['guid']}:{key}".encode()).hexdigest()[:9],16)%9000000
            if source["guid"]=="uma_school_s_modpack_kai" and key==(105,77302102):
                ident=77302102
                if plan["school"]:
                    return ident
            if (category,ident) in occupied:
                raise ValueError("重复的衣物记录或临时 ID 冲突")
            occupied.add((category,ident))
            assigned[key]=ident
            fields["ID"]=str(ident)
            for k,value in list(fields.items()):
                if not k.endswith("AB") or value in ("","0","-1"):
                    continue
                name=clean_bundle(value)
                fields[k]=name
                member=mod["files"].get(("abdata/"+name).lower())
                if member is None:
                    if k=="MainAB":
                        raise ValueError(f"缺少主资源 {name}")
                    continue  # Shared native mask or texture in the KK install.
                entry=read(z,member,LIMIT)
                h=hashlib.sha256(entry).hexdigest()
                if not entry.startswith((b"UnityFS",b"UnityRaw",b"UnityWeb")):
                    raise ValueError("不是有效的 Unity 资源包")
                if name in existing:
                    if existing[name]!=h:
                        raise ValueError(f"同名资源内容冲突 {name}")
                    continue
                total+=len(entry)
                if total>512<<20:
                    raise ValueError("单次读取超过 512 MiB，请分开导入")
                target=folder/(h+".bundle")
                if not target.exists():
                    target.write_bytes(entry)
                if digest(target)!=h:
                    raise ValueError("资源缓存不一致")
                existing[name]=h
                plan["files"].append(dict(name=name,file=target.name,sha256=h))
            fields["MainManifest"]="abdata"
            plan["rows"].append(dict(category=category,distribution=row['distribution'],
                                     keys=list(fields),values=list(fields.values())))
            return ident
        for cat,ident,parts,name in entries:
            if selected and (cat,ident) not in selected:
                continue
            ids=[install(p) for p in parts]
            src=dict(source,assets=[p["fields"]["MainData"] for p in parts],
                     parts=[p["id"] for p in parts])
            task=item(cat,ids[0],name,src,ids if cat in SPLIT else None,ident)
            plan["tasks"].append(task)
    return plan

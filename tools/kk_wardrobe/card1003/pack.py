"""Build the card's own slotted wardrobe, then merge compatible local garments only."""
import os

from card1003 import reader
from converter import assemble
from converter.listing import SLOTS
from package import Package, rig, save_json
import convert

ASSET = "heads/1003_09_h00.glb"
BASE_KEYS = ["jacket","pleats","inner","liner","glove","tights","socks","indoor","loafer"]
TITLES = {
    (0,0):"学生服（校内）· 1003 卡", (1,0):"学生服（校外）", (1,1):"校外裙",
    (2,0):"运动上衣", (2,1):"运动短裤", (2,8):"运动鞋", (3,2):"学校泳装",
    (4,0):"社团上衣", (4,1):"社团短裤", (5,0):"连衣裙", (5,8):"凉鞋", (6,0):"睡衣",
}


def head(path, dest):
    record = assemble.read(path/"actor.json")
    pivot = rig(record)[2][record["mount"]]
    pack = Package(path)
    meshes = [pack.mesh(m,record,pivot) for m in record["meshes"] if m["head"]]
    if sorted(m["name"] for m in meshes) != sorted(
            ["M_Hair","cf_O_face","cf_O_mayuge","cf_Ohitomi_L02","cf_Ohitomi_R02"]):
        raise ValueError("头部、头发或眼睛不完整")
    (dest/"heads").mkdir()
    stats = pack.write(dest/ASSET)
    save_json(dest/"head.json",dict(asset=ASSET,offset_m=[0,0,0],rotation_degrees=[0,0,0],scale=1,
                                    sha256=stats["sha256"],version=reader.PACKAGES[reader.HEAD][0]))
    return dict(**stats,parts=meshes,attachment="cf_s_head")


def rules(origin, slot, key, b):
    if key=="school01":
        return dict(guid=reader.SCHOOL,category=105,id=b["ids"][slot],coordinate=origin,
                    version=reader.PACKAGES[reader.SCHOOL][0],sha256=reader.PACKAGES[reader.SCHOOL][1])
    return dict(guid="stock",category=105+min(slot,7),id=b["ids"][slot],coordinate=origin)


def build(run, dest, info, extra):
    shared = assemble.SharedRig(run/"base",body_vertices=reader.BODY_VERTICES)
    bases = {k:(run/("spares" if k in ("glove","tights","indoor") else "base"),slot,title)
             for k,_,slot,title in assemble.BASE if k in BASE_KEYS}
    for folder in ["base","spares",*[f"coord{i}" for i in range(7)],"indoor"]:
        shared.add(run/folder)
    supplemental = {}
    if extra:
        # Only read dressable pieces from the previous wardrobe. Never bring
        # its body, head, school dress, alternate card or saved state forward.
        path = convert.DEST/extra["revision"]
        if assemble.check_revision(path)!=extra["revision"]:
            raise ValueError("扩展衣柜校验失败，可先取消附加衣柜")
        registered = assemble.read(path/"catalog.json")["items"]
        rows = assemble.source_rows(convert.WORK,extra["runs"])
        donor = assemble.SharedRig(convert.WORK/"Runs"/extra["runs"][0]/"default")
        for key,row in rows.items():
            if key in bases or key=="school01" or key not in registered:
                continue
            source = row[0]
            if not source.resolve().is_relative_to((convert.WORK/"Runs").resolve()):
                raise ValueError("无效的扩展衣物目录")
            shared.add(source,donor=donor)
            supplemental[key] = row

    slots = dest/"slots"
    ready = slots/"ready"
    ready.mkdir(parents=True)
    head_stats = head(run/"head",dest)
    catalog = dict(schema=1,actor=reader.ACTOR,slots=list(SLOTS),bones=len(shared.names),
                   body=shared.emit(ready,"body",run/"base",-1),items={},presets=[],
                   card=dict(sha256=info["card_sha256"],head_sha256=head_stats["sha256"],
                             body_guid=info["references"]["body"]["id"],body_version=reader.PACKAGES[reader.BODY_MOD][0],
                             sliders=info["sliders"],body_sha256=info["body_sha256"],
                             head_version=reader.PACKAGES[reader.HEAD][0],school_version=reader.PACKAGES[reader.SCHOOL][0],
                             selected=info["selected"],library=extra["revision"] if extra else ""))
    items = catalog["items"]

    def add(key, folder, slot, label, source, card_index=-1):
        item = shared.emit(ready,key,folder,slot,source)
        if "alias" in item:
            key = item["alias"]
            item = items[key]
        else:
            item.update(label=label,source=source)
            items[key] = item
        if card_index>=0 and card_index not in item.setdefault("from_card",[]):
            item["from_card"].append(card_index)
        return key

    for key,(path,slot,title) in bases.items():
        origin = rules(-1,slot,key,shared.entries[path][1])
        add(key,path,slot,title,origin)
    catalog["presets"].append(dict(label="KK 默认校服",items=BASE_KEYS,shoe=8,hidden=48))
    for entry in info["coordinates"]:
        index = entry["index"]
        folder = run/f"coord{index}"
        _,bind,_ = shared.entries[folder]
        ids = entry["ids"]
        if ids!=bind["ids"] or (ids[0] in (1,2) and entry["split"]!=bind["subparts"]):
            raise ValueError("原卡服装编号不一致 "+entry["name"])
        picks = BASE_KEYS.copy()
        hidden = 0
        for i in range(9):
            if not ids[i]:
                # A whole dress suppresses the lower slot. Preserve an
                # available separate skirt for the next non-dress top.
                if not (i==1 and bind["onePiece"]):
                    hidden |= 1<<i
                continue
            blocked = (i==3 and bind["noShorts"]) or (i==2 and bind["noInner"])
            if blocked and not (bind["active"] & (1<<i)):
                if ids[i] != items[picks[i]]["native"]:
                    raise ValueError("被连体衣物覆盖的槽位未保留")
                continue
            src = run/"indoor" if i==7 else folder
            b = shared.entries[src][1]
            if ids[i]!=b["ids"][i] or not (b["active"] & (1<<i)):
                raise ValueError(f"{entry['name']} 缺少资源 {SLOTS[i]}")
            key = "school01" if (index,i)==(0,0) else f"card-{index}-{i}"
            label = TITLES.get((index,i), SLOTS[i]+" · "+entry["name"])
            origin = rules(index,i,key,b)
            picks[i] = add(key,src,i,label,origin,index)
            if i==0 and index==5:
                items[picks[i]]["fit"]="kk-casual"
        profile = dict(label=entry["name"]+"  ·  原卡",items=picks,hidden=hidden,
                       shoe=info["shoe"],coordinate=index,ids=ids,block=entry["sha256"],
                       native_visible=bind["active"])
        catalog["presets"].append(profile)

    aliases = {}
    for key,(path,slot,title,source) in supplemental.items():
        record, binding, _ = shared.entries[path]
        origin = source or assemble.seed_source(key,record,binding,slot)
        aliases[key] = add(key,path,slot,title,origin)
    if extra:
        for label,top,bottom,shoe in assemble.PRESETS[2:]:
            keys = [top,bottom,"inner","liner","glove","tights","socks","indoor",shoe]
            picks = [aliases.get(k,k) for k in keys]
            if not all(k in items for k in picks):
                raise ValueError("本地扩展预设缺件 " + label)
            catalog["presets"].append(dict(label=label,items=picks,shoe=8,hidden=112 if top=="dress" else 48))
    for row in catalog["presets"]:
        if not all(i in items[k]["options"] for i,k in enumerate(row["items"])):
            raise ValueError("错误的衣物槽映射 "+row["label"])
    save_json(ready/"catalog.json",catalog)
    rev = assemble.check_revision(ready)
    os.rename(ready, slots/rev)
    save_json(slots/"active.json",dict(schema=1,revision=rev))
    return dict(head=head_stats,body=catalog["body"],bones=catalog["bones"],revision=rev,
                presets=len(catalog["presets"]),items=len(items),coordinates=7)

"""Assemble seven coordinates on one rig, using IDs and dye data from the card."""
import json
from pathlib import Path

from .card import digest, require, unpack
from .schema import DEFAULT, SCHOOL, SLOTS, dye_signature, garment_id
from .glb import GLB
from .fit import attach
from .paint import Painter
from .pixels import Images
from .rig import Rig
from .sources import Sources


def json_bytes(data):
    return (json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf8")


def plan(db, info, blocks):
    templates = db["garments"]
    by_key = {r["key"]:r for r in templates.values()}
    chosen = {k:[] for k in DEFAULT}
    presets = [dict(label="KK 默认校服",items=list(DEFAULT),shoe=8,hidden=48)]
    for coord, raw in zip(info["coordinates"], blocks, strict=True):
        i = coord["index"]
        parts = unpack(raw)
        keys = list(DEFAULT)
        hidden = 0
        for j, row in enumerate(parts["parts"]):
            native = row["id"]
            if not native:
                if not (j==1 and not hidden&1 and by_key[keys[0]]["meta"]["whole"]):
                    hidden |= 1<<j
                continue
            key = garment_id(j,native,coord["split"])
            desc = templates.get(key)
            require(desc is not None, f"{coord['name']} 的{SLOTS[j]}编号 {native} 还没有对应的衣物模板")
            if j==0:
                require((desc["key"]=="school01")==("top"+str(i) in info["references"]),
                        "原卡缺少校服 MOD 的准确引用")
            # A suppressed lower layer is never displayed by KK, but its slot
            # must be retained for the next separate top.
            suppressed = j==3 and not hidden&4 and by_key[keys[2]]["meta"]["no_shorts"]
            if desc.get("dyes") and not suppressed:
                require(dye_signature(row) in desc["dyes"], f"{coord['name']} 的{SLOTS[j]}配色或图案尚未适配")
            keys[j] = desc["key"]
            chosen.setdefault(keys[j],[]).append(i)
        visible = (511 & ~hidden) & ~(1 << (15-info["shoe"]))
        top,lower,inside = (by_key[k]["meta"] for k in keys[:3])
        if visible&1:
            if top["whole"]:
                visible &= ~2
            if top["no_inner"]:
                visible &= ~4
        if (visible&2 and lower["covers_shorts"]) or (visible&4 and inside["no_shorts"]):
            visible &= ~8
        require(all(not visible&(1<<j) or by_key[k]["meta"]["native"]==coord["ids"][j]
                    for j,k in enumerate(keys)), "原卡显隐和资源编号不匹配")
        presets.append(dict(label=coord["name"]+"  ·  原卡",items=keys,hidden=hidden,shoe=info["shoe"],
                            coordinate=i,ids=coord["ids"],block=coord["sha256"],native_visible=visible))
    return [(k,by_key[k],origins) for k,origins in chosen.items()],presets


def build(dest, db, info, raw_body, blocks, files, report, *, software=False):
    report(20,"正在验证头、发、双眼、身体及衣物清单")
    sources = Sources(files,info,db)
    attach(db,info,sources)
    with Painter(software=software) as painter:
        return render(dest,db,info,raw_body,blocks,files,report,sources,painter)


def render(dest, db, info, raw_body, blocks, files, report, sources, painter):
    pieces,presets = plan(db,info,blocks)
    head_guid = info["references"]["face"]["guid"]
    head = db["profiles"][head_guid]
    body = db["bodies"][info["body_guid"]]
    releases = db["releases"]
    images = Images(db,info,sources,unpack(raw_body),painter)
    rig = Rig(db["rig"],info["sliders"],SCHOOL in files)
    folder = dest/"slots"/"building"
    folder.mkdir(parents=True)
    (dest/"heads").mkdir()
    report(29,"正在转换 "+info["actor"]+" 的头部和双眼")
    builder = GLB(rig,images,head=True)
    for p in head["parts"]:
        builder.append(p,-1)
    head_path = "heads/"+info["actor"]+".glb"
    head_row = builder.write(dest/head_path)
    head_row.update(attachment="cf_s_head",parts=builder.stats)
    version = releases[head_guid]["version"]
    (dest/"head.json").write_bytes(json_bytes(dict(asset=head_path,offset_m=[0,0,0],
        rotation_degrees=[0,0,0],scale=1,sha256=head_row["sha256"],version=version)))
    report(40,"正在应用 44 项 KK 体型和肤色")
    builder = GLB(rig,images)
    builder.append(body["piece"],-1)
    body_row = builder.write(folder/"body.glb")
    body_row["lift"] = -builder.stats[0]["minimum"][1]
    metadata = dict(sha256=info["card_sha256"],head_sha256=head_row["sha256"],body_guid=info["body_guid"],
                    body_version=releases[info["references"]["body"]["guid"]]["version"],
                    sliders=info["sliders"],body_sha256=info["body_sha256"],head_version=version,
                    head_guid=head_guid,school_version=releases[SCHOOL]["version"] if SCHOOL in files else "",
                    selected=info["selected"],shoe=info["shoe"],library="local-kk",portable=3)
    catalog = dict(schema=1,actor=info["actor"],slots=list(SLOTS),bones=len(rig.names),body=body_row,
                   items={},presets=presets,card=metadata)
    for i,(key,spec,origins) in enumerate(pieces):
        row = dict(spec["meta"])
        slot = row["slot"]
        report(47+i*45//len(pieces),f"正在转换 {row['label']}   {i+1} / {len(pieces)}")
        builder = GLB(rig,images)
        for part in spec["parts"]:
            builder.append(part,slot)
        row.update(builder.write(folder/(key+".glb")))
        row["source"] = dict(guid=SCHOOL if key=="school01" else "stock",category=105+min(slot,7),
                             id=row["native"],coordinate=origins[0] if origins else -1)
        if key=="school01":
            row["source"].update(releases[SCHOOL])
        if origins:
            row["from_card"] = origins
        if slot>=7:
            row["lift"] = -min(m["minimum"][1] for m in builder.stats)
        if slot==0:
            row["cuffs"] = builder.cuffs()
        for mask in ("body_mask","inner_mask"):
            if mask in row:
                desc = row[mask]
                image = images.get(desc)
                code = digest(image)
                filename = "mask-"+code[:20]+".png"
                if not (folder/filename).exists():
                    (folder/filename).write_bytes(image)
                row[mask] = dict(file=filename,sha256=code,red=desc["red"],green=desc["green"])
        catalog["items"][key] = row
    raw = json_bytes(catalog)
    rev = digest(raw)[:16]
    (folder/"catalog.json").write_bytes(raw)
    folder.rename(folder.with_name(rev))
    (dest/"slots/active.json").write_bytes(json_bytes(dict(schema=1,revision=rev)))
    info.update(members=sources.provenance,
                shape=dict(method="kk-local-curves",
                           controls=44,head_to_ankle_m=rig.span))
    return dict(head=head_row,body=body_row,bones=len(rig.names),revision=rev,
                presets=len(presets),items=len(pieces),coordinates=7)

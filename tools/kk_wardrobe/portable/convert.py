"""Build a self-contained Godot wardrobe from a card and this install's assets."""
from contextlib import closing
import json
from zipfile import BadZipFile
import struct

from .anatomy import body,portrait
from .attire import plan, preflight
from .demand import continuation
from .card import Invalid, digest, require, unpack
from .schema import SLOTS
from .glb import GLB
from .extensions import finish as finish_extensions
from .materials import Palette
from .paint import Painter
from .resources import Resources
from .rig import Rig


def json_bytes(data):
    return (json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf8")


def build(dest,db,info,raw_body,blocks,files,report,*,root,software=False,previous=None):
    report(20,"正在预检所选搭配的服装、饰品与模型资源")
    try:
        resources=Resources(root,db,info,files)
        preflight(resources,previous.catalog if previous else None)
        with closing(resources), Painter(software=software) as painter:
            resources.painter=painter
            palette=Palette(resources,unpack(raw_body),painter)
            result=render(dest,db,info,blocks,report,resources,palette,previous)
            resources.finish()
            del info["_parts"]
            return result
    except Invalid:
        raise
    except (BadZipFile,ValueError,KeyError,IndexError,TypeError,struct.error,OverflowError,ZeroDivisionError) as e:
        raise Invalid("卡内资源数据或格式不支持 · "+str(e)[:180]) from e


def render(dest,db,info,blocks,report,resources,images,previous=None):
    skeleton=db["rig"]
    base=len(skeleton["kk_names"])
    skeleton["full"]={k:v.copy() for k,v in skeleton["standard"].items()}
    if previous:
        report(25,"正在复用已校验的身体、头部与服装")
        anchors=previous.restore(resources)
    else:
        main=body(resources,images)
        skeleton["body_joints"]=len(skeleton["kk_names"])
        report(25,"正在读取头部、发型和双眼 · "+info["label"])
        parts,anchors=portrait(resources,images)
    pieces,presets,extras=plan(resources,images,blocks,anchors.copy(),report,
                               previous.catalog if previous else None)
    if "loaded" in info:
        # Capture before solve(): the new rig still needs its own ABMX pass.
        # Only adjustments already baked into the head/props are consumed.
        resume=continuation(info,skeleton,base,anchors)
    rig=Rig(skeleton,info["sliders"],True,info)
    folder=dest/"slots"/"building"
    folder.mkdir(parents=True)
    (dest/"heads").mkdir()
    def version(guid):
        return "base" if guid=="stock" else info["mods"][guid]["version"]
    head_guid=info["head_guid"]
    if previous:
        head_row=previous.assets["head"]
        previous.copy_head(dest,info["actor"])
        same_rig=previous.assets["bones"]==len(rig.names)
        previous.copy_slots(folder,same_rig)
    else:
        report(44,"正在转换头部 · "+info["label"])
        builder=GLB(rig,images,head=True)
        for part in parts:
            builder.append(part,-1)
        builder.align_eyes(info)
        head_path="heads/"+info["actor"]+".glb"
        head_row=builder.write(dest/head_path)
        head_row.update(attachment="cf_s_head",parts=builder.stats)
        (dest/"head.json").write_bytes(json_bytes(dict(asset=head_path,offset_m=[0,0,0],
            rotation_degrees=[0,0,0],scale=1,sha256=head_row["sha256"],version=version(head_guid))))
    if previous and same_rig:
        body_row=previous.assets["body"]
    else:
        report(46,"正在应用 44 项 KK 体型和肤色")
        if previous:
            # A new skirt or accessory can append joints. Only the carrier
            # needs the enlarged skeleton. Old named binds stay valid.
            main=body(resources,images)
            require(len(skeleton["full"]["names"])==len(rig.at),"身体骨骼与缓存不一致")
        builder=GLB(rig,images)
        builder.append(main,-1)
        body_row=builder.write(folder/"body.glb")
        body_row["lift"]=-builder.stats[0]["minimum"][1]
    finish_extensions(info)
    metadata=dict(sha256=info["card_sha256"],head_sha256=head_row["sha256"],body_guid=info["body_guid"],
                  body_version=version(info["references"]["body"]["guid"]),label=info["label"],sex=info["sex"],
                  sliders=info["sliders"],body_sha256=info["body_sha256"],head_version=version(head_guid),
                  head_guid=head_guid,selected=info["selected"],shoe=info["shoe"],library="local-kk",portable=5 if "loaded" in info else 4,
                  notes=info.get("approximations",[]),extensions=info["extensions"],mods=len(info["mods"]))
    catalog=dict(schema=1,actor=info["actor"],slots=list(SLOTS),bones=len(rig.names),body=body_row,
                 items={},presets=presets,card=metadata,accessories={})
    for key,entry in extras.items():
        if entry is None:
            catalog["accessories"][key]=previous.catalog["accessories"][key]
            continue
        name,parts=entry
        builder=GLB(rig,images)
        for part in parts:
            builder.append(part,9)
        catalog["accessories"][key]=dict(label=name,**builder.write(folder/(key+".glb")))
    for i,(key,spec,origins) in enumerate(pieces):
        row = dict(spec["meta"])
        if spec.get("reused"):
            if origins:
                row["from_card"]=sorted(origins)
            catalog["items"][key]=row
            continue
        slot = row["slot"]
        report(47+i*45//len(pieces),f"正在转换 {row['label']}   {i+1} / {len(pieces)}")
        builder = GLB(rig,images)
        for part in spec["parts"]:
            builder.append(part,slot)
        row.update(builder.write(folder/(key+".glb")))
        origin=row.setdefault("source",dict(guid="stock",category=105+min(slot,7),id=row["native"],
                                           coordinate=origins[0] if origins else -1))
        if origin["guid"]!="stock":
            origin.update(info["mods"][origin["guid"]])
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
    info.update(
                shape=dict(method="kk-local-curves",
                           controls=44,head_to_ankle_m=rig.span))
    assets=dict(head=head_row,body=body_row,bones=len(rig.names),revision=rev,
                presets=len(presets),items=len(pieces),coordinates=len(blocks),accessories=len(extras))
    if "loaded" in info:
        assets["continuation"]=resume
        assets["generated"]=dict(items=sum(not s.get("reused") for _,s,_ in pieces),
                                 accessories=sum(v is not None for v in extras.values()),
                                 head=not previous,body=not previous or not same_rig)
    return assets

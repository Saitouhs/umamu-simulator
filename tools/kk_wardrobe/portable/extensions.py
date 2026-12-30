"""Data-only readers for common KKEx appearance records. Never load a plug-in."""
import math
import struct

import lz4.block
import msgpack

from .card import Invalid, digest, require, unpack

ABMX = "KKABMPlugin.ABMData"
HAIR = "com.deathweasel.bepinex.hairaccessorycustomizer"
MATERIAL = "com.deathweasel.bepinex.materialeditor"
SOX = {"BodyOver":1,"FaceOver":2,"BodyUnder":3,"FaceUnder":4,
       "EyeUnder":5,"EyeOver":6,"EyeUnderL":7,"EyeOverL":8,
       "EyeUnderR":9,"EyeOverR":10,"EyebrowUnder":20,"EyelineUnder":30}
CLOTH = ("ct_clothesTop","ct_clothesBot","ct_bra","ct_shorts","ct_gloves",
         "ct_panst","ct_socks","ct_shoes_inner","ct_shoes_outer")
TOP = ("ct_top_parts_A","ct_top_parts_B","ct_top_parts_C","BodyMask","BraMask","InnerMask")
PNG = b"\x89PNG\r\n\x1a\n"


def note(info,text):
    notes = info.setdefault("approximations",[])
    if text not in notes:
        notes.append(text)


def unpack_blob(raw):
    v = unpack(raw)
    if isinstance(v,msgpack.ExtType):
        # MessagePack-CSharp Lz4Block stores a big-endian length and a raw block.
        require(v.code==99 and len(v.data)>5 and v.data[0]==0xd2,"不支持的 KKEx 压缩块")
        size = struct.unpack_from(">I",v.data,1)[0]
        require(0<size<=32<<20,"KKEx 扩展数据过大")
        try:
            out = lz4.block.decompress(v.data[5:],uncompressed_size=size)
        except lz4.block.LZ4BlockError as e:
            raise Invalid("KKEx 扩展压缩块损坏") from e
        require(len(out)==size,"KKEx 数据长度错误")
        v = unpack(out)
    return v


def _bone_data(info,version,values):
    raw = values.get("boneData")
    if not raw:
        return
    if version==1 and isinstance(raw,str):
        rows = []
        for line in raw.splitlines():
            entry = line.split(",")
            if len(entry)==7:
                rows.append([entry[1],[[list(map(float,entry[3:6])),float(entry[6])]]])
    elif version==2 and isinstance(raw,bytes):
        rows = unpack_blob(raw)
    else:
        note(info,"未识别的 ABMX 体型格式，使用原卡内的标准形变参数")
        return
    require(isinstance(rows,list) and len(rows)<=4096,"ABMX 骨骼列表无效")
    selected = info["selected"]
    active = {}
    for row in rows:
        name,entries = row[:2]
        require(isinstance(name,str) and 0<len(name)<=256 and isinstance(entries,list)
                and 0<len(entries)<=64,"ABMX 骨骼定义无效")
        if len(entries)>1 and any(x!=entries[0] for x in entries[1:]):
            note(info,"ABMX 为不同搭配指定了不同骨骼参数，共用骨架采用原卡当前搭配")
        data = entries[selected if selected<len(entries) else 0]
        require(isinstance(data,list) and len(data) in (2,4),"ABMX 数据条目不完整")
        scale,length = data[:2]
        shift,angles = data[2:] if len(data)>2 else ([0.,0.,0.],[0.,0.,0.])
        require(all(isinstance(x,list) and len(x)==3 for x in (scale,shift,angles)) and
                all(type(v) in (int,float) and math.isfinite(v)
                    for v in (*scale,length,*shift,*angles)),"ABMX 数值无效")
        if scale==[1,1,1] and length==1 and shift==[0,0,0] and angles==[0,0,0]:
            continue
        if max(abs(v) for v in (*scale,length,*shift))>12 or max(map(abs,angles))>3600:
            note(info,"个别 ABMX 参数超出可用范围，已保留对应骨骼的标准形变")
            continue
        location = row[2] if len(row)>2 else 0
        require(type(location)==int and 0<=location<=265,"ABMX 骨骼区域无效")
        active.setdefault(location,{})[name] = (scale,length,shift,angles)
    info["_parts"]["bones"] = active


def modify(trs,mod):
    """Apply ABMX local offsets after the native KK curve pass."""
    from .shape import rotation
    scale,length,shift,angles = mod
    out = list(trs)
    for k in range(3):
        out[k] = trs[k]*length+shift[k]
        out[7+k] = trs[7+k]*scale[k]
    if any(angles):
        x,y,z,w = trs[3:7]
        a,b,c,d = rotation(*angles)
        out[3:7] = (w*a+x*d+y*c-z*b, w*b-x*c+y*d+z*a, w*c+x*b-y*a+z*d, w*d-x*a-y*b-z*c)
    return out


def adjust(info,nodes,changes,location=1,aliases=None):
    """Apply only exact bone names, with separate namespaces for accessories."""
    parts = info["_parts"]
    mods = parts.get("bones",{})
    used = parts.setdefault("applied_bones",set())
    # A fresh garment variant inherits the source channel, while head
    # adjustments already baked before the body pass cannot be applied twice.
    consumed = used.copy() if aliases else used
    for name,base in nodes:
        source = aliases.get(name,name) if aliases else name
        region = location if source in mods.get(location,{}) else 0
        key = (region,source)
        if (key in consumed and location==1) or source not in mods.get(region,{}):
            continue
        if region==0 and location!=1:
            continue
        changes[name] = modify(changes.get(name,base),mods[region][source])
        used.add(key)
    return changes


def _clothes(info,version,values):
    data = values.get("Overlays")
    if not data:
        return
    layers = {}
    overlays = unpack_blob(data)
    for coord,group in overlays.items():
        if type(coord)!=int or not 0<=coord<len(info["coordinates"]) or not group:
            continue
        for key,entry in group.items():
            if not entry or not entry[0]:
                continue
            if key not in CLOTH+TOP or not isinstance(entry[0],bytes) or not entry[0].startswith(PNG):
                note(info,"部分 KCOX 图层类型或编码未支持，已保留基础衣物")
                continue
            image = entry[0]
            override = bool(entry[1]) if len(entry)>1 else False
            layers[coord,key] = (image,override,digest(image))
    info["_parts"]["cloth_overlays"] = layers


def _skin(info,version,values):
    if values.get("Lookup"):
        lookup = unpack_blob(values["Lookup"])
        chosen = lookup.get(info["selected"],lookup.get(0,{}))
        if any(v!=chosen for v in lookup.values()):
            note(info,"不同搭配有独立贴图，身体和头部使用当前搭配的覆盖层")
        layers = {k:values.get(f"_TextureID_{v}") for k,v in chosen.items() if type(k)==int}
    else:
        layers = {SOX[k]:v for k,v in values.items() if k in SOX}
    info["_parts"]["overlays"] = {k:v for k,v in layers.items() if isinstance(v,bytes) and v}


def _hair(info,version,values):
    raw = values.get("HairAccessories")
    if not raw:
        return
    choices = {}
    for coord,group in unpack_blob(raw).items():
        if type(coord)!=int or not group:
            continue
        for slot,data in group.items():
            if type(slot)!=int or not isinstance(data,dict):
                continue
            length = data.get("HairLength",0.)
            if type(length) in (int,float) and math.isfinite(length):
                choices[coord,slot] = (bool(data.get("ColorMatch")),length)
    info["_parts"]["hair_options"] = choices


def _textures(info,version,values):
    blob = values.get("MaterialTexturePropertyList")
    textures = values.get("TextureDictionary")
    if not blob or not textures:
        return
    records = unpack_blob(blob)
    textures = unpack_blob(textures)
    result = {}
    hashes = {}
    for ref in records:
        if ref.get("Property","").lstrip("_")!="MainTex" or ref.get("TexID") is None:
            continue
        key = ref["TexID"]
        raw = textures.get(key)
        name = ref.get("MaterialName","").removesuffix(" (Instance)").strip()
        if not isinstance(raw,bytes) or not raw.startswith(PNG) or not name:
            note(info,"部分 MaterialEditor 自定义主贴图不可用，已保留原始材质")
            continue
        kind,coord,slot = (ref[k] for k in ("ObjectType","CoordinateIndex","Slot"))
        if kind not in (1,2,3,4) or not all(type(v)==int for v in (kind,coord,slot)):
            continue
        if key not in hashes:
            hashes[key] = digest(raw)
        result.setdefault((kind,coord,slot),{})[name] = (raw,hashes[key])
    info["_parts"]["replacements"] = result


def hydrate(info,ex):
    # Optional extensions cannot execute code. One malformed extension must not
    # invalidate the native shape or independently readable plug-in records.
    for name,reader in ((ABMX,_bone_data),("KSOX",_skin),("KCOX",_clothes),
                        (HAIR,_hair),(MATERIAL,_textures)):
        plugin = ex.get(name)
        if not plugin:
            continue
        try:
            if plugin[1]:
                reader(info,plugin[0],plugin[1])
        except (Invalid,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,struct.error):
            note(info,f"无法读取 {name} 的附加数据，保留基础资源")


def variant(info,kind,coord,slot):
    parts = info["_parts"]
    result = {}
    if kind==1:
        keys = (CLOTH[slot],)+ (TOP if slot==0 else ())
        for k in keys:
            source = parts.get("cloth_overlays",{}).get((coord,k))
            if source:
                result[k] = source[1:]
    if kind==2:
        hair = parts.get("hair_options",{}).get((coord,slot))
        if hair and any(hair):
            result["hair"] = hair
        bone = parts.get("bones",{}).get(10+slot)
        if bone:
            result["bone"] = bone
    textures = parts.get("replacements",{}).get((kind,coord,slot))
    if textures:
        result["materials"] = {k:v[1] for k,v in textures.items()}
    return result


def finish(info):
    parts = info["_parts"]
    applied = parts.get("applied_bones",set())
    names = {(location,key) for location,entries in parts.get("bones",{}).items() for key in entries}
    missing = sorted(names-applied)
    if missing:
        note(info,f"ABMX 有 {len(missing)} 项未匹配到对应骨骼，详见转换记录")
    info["extensions"] = dict(abmx=len(applied),abmx_total=len(names),
        abmx_unmatched=[[location,key] for location,key in missing],
        clothing_overlays=len(parts.get("used_layers",set())),
        skin_overlays=len(parts.get("used_skin",set())),
        material_textures=len(parts.get("used_textures",set())),
        hair_accessories=len(parts.get("used_hair",set())))

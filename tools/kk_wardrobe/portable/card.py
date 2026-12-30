"""Read the original KK blocks without normalizing MessagePack container widths."""
import hashlib
import math
import re
import struct
import zlib
import xml.etree.ElementTree as ET

import msgpack


class Invalid(ValueError):
    """A user-actionable conversion error."""


def require(value, why):
    if not value:
        raise Invalid(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack(data):
    return msgpack.unpackb(data, raw=False, strict_map_key=False, max_array_len=100000,
                           max_map_len=10000, max_bin_len=64 << 20, max_str_len=2097152)


class Cursor:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, length):
        end = self.pos + length
        require(0 <= length and end <= len(self.data), "角色卡截断或数据长度有误")
        value = self.data[self.pos:end]
        self.pos = end
        return value

    def length(self, size=4):
        return int.from_bytes(self.take(size), "little")

    def block(self, size=4):
        return self.take(self.length(size))


def sections(raw, *, preset=False):
    require(128 <= len(raw) <= 64 << 20, "请选择 64 MB 以内的原始 KK 角色卡 PNG")
    data = Cursor(raw)
    require(data.take(8) == b"\x89PNG\r\n\x1a\n", "文件不是 PNG")
    for index in range(16384):
        size = int.from_bytes(data.take(4), "big")
        kind = data.take(4)
        if not index:
            require(kind == b"IHDR" and size == 13, "PNG 头有误")
        payload = data.take(size)
        require(zlib.crc32(payload, zlib.crc32(kind)) == int.from_bytes(data.take(4), "big"),
                "PNG 校验失败，请选择未损坏的原卡")
        if kind == b"IEND":
            break
    else:
        raise Invalid("未找到 PNG 尾部")
    require(len(raw) - data.pos >= 32, "这是普通 PNG，未找到角色卡数据。请用原文件，勿用截图或压缩预览。")
    require(data.length() == 100 and data.block(1).decode("utf8") == "【KoiKatuChara】",
            "请选择 Koikatu 原版角色卡，不支持 KKS、服装卡或普通 PNG")
    require(data.block(1) == b"0.0.0", "未适配的 KK 文件版本")
    data.block()  # secondary portrait
    entries = unpack(data.block())["lstInfo"]
    payload = data.block(8)
    require(isinstance(entries, list) and len(entries) <= 64, "数据块数量有误")
    result = {}
    end = 0
    for entry in sorted(entries, key=lambda r: r["pos"]):
        pos, size, key = entry["pos"], entry["size"], entry["name"]
        require(isinstance(key, str) and type(pos) == type(size) == int and size >= 0 and
                key not in result and end <= pos <= pos + size <= len(payload), "角色卡数据块越界或重复")
        end = pos + size
        result[key] = payload[pos:end]
    require(({"Coordinate"} if preset else {"Custom", "Coordinate", "Parameter", "Status"}) <= result.keys(),
            "卡中缺少原始角色、服装或状态数据")
    return result


BODY_PLUGIN = "com.deathweasel.bepinex.uncensorselector"
RESOLVER = "com.bepis.sideloader.universalautoresolver"
COORDINATES = ("学生服（校内）", "学生服（校外）", "体育服", "泳装", "社团服", "便服", "睡衣")
# Sideloader records use the original slot ID and a field such as
# outfit0.ChaFileClothes.ClothesTop. The temporary LocalSlot is install-specific.
HAIR = ("HairBack","HairFront","HairSide","HairOption")
CLOTH = ("Top","Bot","Bra","Shorts","Gloves","Pants","Socks","ShoesInner","ShoesOuter")
ROLES = {"ChaFileFace.headId":"face", "ChaFileFace.Pupil1":"left", "ChaFileFace.Pupil2":"right",
         **{"ChaFileHair."+s:"hair"+(str(i) if i else "") for i,s in enumerate(HAIR)}}


def clean(value):
    if isinstance(value,dict):
        return {k:clean(v) for k,v in value.items() if k!="ExtendedSaveData"}
    if isinstance(value,list):
        return [clean(v) for v in value]
    return value


# Older resolver versions recorded a property and slot, but no CategoryNo.
# These are KK catalogue categories, independent of installation and card IDs.
CATEGORIES = {
    "ChaFileFace.headId":100,"ChaFileFace.detailId":400,"ChaFileFace.lipLineId":404,
    "ChaFileFace.moleId":415,"ChaFileFace.eyebrowId":406,"ChaFileFace.whiteId":407,
    "ChaFileFace.Pupil1":408,"ChaFileFace.Pupil2":408,
    "ChaFileFace.hlUpId":410,"ChaFileFace.hlDownId":411,"ChaFileFace.eyelineUpId":412,
    "ChaFileFace.eyelineDownId":413,"ChaFileFace.noseId":414,"ChaFileHair.glossId":433,
    "ChaFileBody.detailId":420,"ChaFileBody.PaintID1":421,"ChaFileBody.PaintID2":421,
    "ChaFileBody.sunburnId":422,"ChaFileBody.nipId":423,"ChaFileBody.underhairId":424,
    "ChaFileMakeup.lipId":403,"ChaFileMakeup.cheekId":402,"ChaFileMakeup.eyeshadowId":401,
    "ChaFileClothes.ClothesPanst":110,
    "ChaFileFace.PupilGradient1":409,"ChaFileFace.PupilGradient2":409,
    "ChaFileMakeup.PaintID1":405,"ChaFileMakeup.PaintID2":405,
    "ChaFileBody.PaintLayoutID1":3,"ChaFileBody.PaintLayoutID2":3,
    **{"ChaFileClothes.Clothes"+s+"Pattern"+str(i):430 for s in CLOTH for i in range(4)},
    **{"ChaFileClothes.Clothes"+s+"Emblem":431 for s in CLOTH},
    **{"ChaFileHair."+s:101+i for i,s in enumerate(HAIR)},
    **{"ChaFileClothes.Clothes"+s:105+min(i,7) for i,s in enumerate(CLOTH)},
    **{"ChaFileClothes.Clothes"+prefix+"Sub"+part:base+i for prefix,base in
       (("Sailor",200),("Jacket",210)) for i,part in enumerate("ABC")},
}


def _more_accessories(ex,sets):
    plugin=ex.get("moreAccessories")
    xml=(plugin[1] or {}).get("additionalAccessories") if plugin else None
    if not xml:
        return
    require(isinstance(xml,str) and len(xml)<=2<<20 and "<!" not in xml,
            "附加饰品数据无效")
    try:
        root=ET.fromstring(xml)
    except ET.ParseError as exc:
        raise Invalid("附加饰品 XML 损坏") from exc
    for group in root.findall("accessorySet"):
        index=int(group.attrib["type"])
        if not 0<=index<len(sets):
            continue
        require(len(group)+len(sets[index])<=256,"单套搭配饰品数量过多")
        for item in group.findall("accessory"):
            a=item.attrib
            kind=int(a["type"])
            if kind in (-1,120):
                sets[index].append({"type":120,"id":0})
                continue
            rows=[[float(a.get(f"addMove{i}{j}"+axis,int(j==2))) for axis in "xyz"]
                  for i in range(2) for j in range(3)]
            colors=[[float(a.get(f"color{i}"+axis,1)) for axis in "rgba"] for i in range(4)]
            require(all(math.isfinite(v) for group in rows+colors for v in group),
                    "附加饰品参数无效")
            sets[index].append(dict(type=kind,id=int(a["id"]),parentKey=a.get("parentKey",""),
                                    addMove=[2,3,rows],color=colors))


def _references(ex,accessories=None):
    refs = {}
    resolver = ex.get(RESOLVER)
    if not resolver:
        return refs
    records = resolver[1].get("info",[]) if resolver[1] else []
    require(len(records)<=4096,"MOD 引用过多")
    for packed in records:
        r = unpack(packed) if isinstance(packed,bytes) else packed
        field = r["Property"]
        guid = r["ModID"]
        if not guid:
            continue
        require(isinstance(field,str) and 0<len(field)<512 and isinstance(guid,str) and
                len(guid)<256 and type(r["Slot"])==int and 0<=r["Slot"]<2**31,
                "卡内 MOD 引用无效")
        field=re.sub(r"^outfit\.(\d+)accessory",r"outfit\1.accessory",field)
        field=field.replace(".ClothesPanst",".ClothesPants")
        category=r.get("CategoryNo")
        match=re.fullmatch(r"outfit(\d+)\.accessory(\d+)\.ChaFileAccessory\.PartsInfo\.id",field)
        if match and accessories is not None:
            coord,index=map(int,match.groups())
            if coord<len(accessories) and index<len(accessories[coord]):
                acc=accessories[coord][index]
                if category is None:
                    category=acc["type"]
                if acc.get("id")==r.get("LocalSlot") and acc["type"]==category:
                    # MoreAccessories sometimes stores a temporary runtime ID.
                    acc["id"]=r["Slot"]
        if category is None:
            category=CATEGORIES.get(re.sub(r"^outfit\d+\.","",field))
        require(type(category)==int and 0<=category<2**31,"无法辨认旧卡中的 MOD 类型 "+field)
        key = ROLES.get(field,field)
        match = re.fullmatch(r"outfit(\d+)\.ChaFileClothes\.ClothesTop",field)
        if match:
            key = "top"+match[1]
        record = dict(guid=guid.strip(),category=category,id=r["Slot"],field=field,
                      label=str(r.get("Name") or guid)[:160],version=str(r.get("ModVersion") or r.get("Version") or "")[:64])
        require(key not in refs or refs[key]==record,"卡内 MOD 引用冲突 "+field)
        refs[key]=record
    return refs


def reference(info, category, native, *, coordinate=None, role=None, part=None, prop=None):
    refs = info["references"]
    # Slot numbers are local to a MOD and category. The eyes, both pairs of
    # shoes and each of the pattern channels may all have overlapping numbers.
    if role is not None or prop is not None:
        ref = (refs.get(role) if role is not None else
               refs.get(ROLES.get(prop,prop)))
        if prop is not None and prop.endswith(".ChaFileClothes.ClothesTop"):
            ref=refs.get("top"+str(coordinate))
        if ref:
            require((ref["category"],ref["id"])==(category,native),"卡内 MOD 引用与原始编号不符 "+ref["field"])
        return ref
    matches = []
    for ref in refs.values():
        if (ref["category"],ref["id"])!=(category,native):
            continue
        field = ref["field"]
        if coordinate is not None and not field.startswith(f"outfit{coordinate}."):
            continue
        if part is not None and f".accessory{part}." not in field:
            continue
        matches.append(ref)
    require(len({r["guid"] for r in matches})<=1,f"卡内 {category}/{native} 对应多个 MOD")
    return matches[0] if matches else None


def _decode(raw):
    blocks = sections(raw)
    param = unpack(blocks["Parameter"])
    sex = param["sex"]
    require(sex in (0,1),"角色卡性别字段无效")
    custom = Cursor(blocks["Custom"])
    face, body, hair = (custom.block() for _ in range(3))
    face, hair = unpack(face), unpack(hair)
    require(custom.pos == len(custom.data), "卡中包含未识别的自定义数据")
    shape = unpack(body)
    sliders, skin = shape["shapeValueBody"], shape["skinMainColor"]
    require(len(sliders)==44 and len(face["shapeValueFace"])==52 and len(skin)==4 and len(hair["parts"])==4 and
            all(type(x) in (float,int) and math.isfinite(x) and -3<=x<=4 for x in
                [*sliders,*skin,*face["shapeValueFace"]]),"体型或脸部数值无效，超出可解析范围")
    coords = unpack(blocks["Coordinate"])
    require(1<=len(coords)<=32,"角色卡没有可用搭配或搭配过多")
    wardrobe, raw_clothes, accessories = [], [], []
    for i,value in enumerate(coords):
        pair = Cursor(value)
        cloth = pair.block()
        parts = unpack(cloth)
        ids = [x["id"] for x in parts["parts"]]
        require(len(ids)==9 and all(type(k)==int and 0<=k<2**31 for k in ids),"服装槽位数据无效")
        acc = clean(unpack(pair.block())["parts"])
        for part in acc:
            if part.get("type")==0 and part.get("id")==0:
                part["type"]=120  # Uninitialized slot in early KK cards.
        require(len(acc)<=256,"单套搭配饰品数量过多")
        accessories.append(acc)
        raw_clothes.append(cloth)
        wardrobe.append(dict(index=i,name=COORDINATES[i] if i<len(COORDINATES) else f"搭配 {i+1}",
                             ids=ids,split=parts.get("subPartsId",[0]*3),sha256=digest(cloth),
                             accessories=sum(1 for t in acc if t["type"] not in (-1,120))))
    status = unpack(blocks["Status"])
    states = list(status.get("clothesState",bytes(9)))
    selected = status.get("coordinateType",0)
    require(selected in range(len(coords)) and status.get("shoesType",0) in (0,1)
            and len(states)==9 and all(v in (0,1,2,3) for v in states),"搭配的穿着状态无效")
    ex = unpack(blocks["KKEx"]) if blocks.get("KKEx") else {}
    _more_accessories(ex,accessories)
    refs = _references(ex,accessories)
    for descriptor,parts in zip(wardrobe,accessories):
        descriptor["accessories"]=sum(a["type"] not in (-1,120) for a in parts)
    body_spec = ex.get(BODY_PLUGIN)
    owner = (body_spec[1] or {}).get("BodyGUID") if body_spec else None
    require(not owner or isinstance(owner,str) and len(owner)<=256,"无效的身体标识")
    if owner in ("Default.Body.Male","Default.Body.Female"):
        owner="stock-m" if owner.endswith("Male") else "stock-f"
    sha = digest(raw)
    label = " ".join(str(param.get(k) or "").strip() for k in ("lastname","firstname")).strip()
    label = " ".join(label.split())[:90] or "KK "+sha[:8]
    # Preserve exported author identifiers when available. Never use arbitrary
    # card text in a path. Card content, not the display name, keys each cache.
    name = re.fullmatch(r"UMA (\d{3,8}_\d{2}_h\w{1,16})",label,re.ASCII)
    actor = name[1] if name else "kk_"+sha[:20]
    info = dict(actor=actor,label=label,sex=sex,card_sha256=sha,body_sha256=digest(body),
                sliders=sliders,skin=skin,references=refs,body_guid=owner or ("stock-f" if sex else "stock-m"),
                coordinates=wardrobe,selected=selected,shoe=status.get("shoesType",0)+7,states=states)
    if any(v<0 or v>1 for v in [*sliders,*face["shapeValueFace"]]):
        info.setdefault("approximations",[]).append("超出原版范围的滑块使用最接近端点的曲线段外推")
    info["_parts"] = dict(face=clean(face),hair=clean(hair),accessories=accessories)
    from .extensions import hydrate
    hydrate(info,ex)
    return info,body,raw_clothes


def decode(raw):
    try:
        return _decode(raw)
    except Invalid:
        raise
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError,struct.error) as exc:
        raise Invalid("无法读出 KK 角色卡，请使用原始 PNG 文件并检查 MOD 引用") from exc

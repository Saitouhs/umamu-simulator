"""Read the original KK blocks without normalizing MessagePack container widths."""
import hashlib
import math
import struct
import zlib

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
                           max_map_len=10000, max_bin_len=16777216, max_str_len=2097152)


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
    require(128 <= len(raw) <= 16 << 20, "请选择 16 MB 以内的原始 KK 角色卡 PNG")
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
    require(({"Coordinate"} if preset else {"Custom", "Coordinate", "Parameter", "Status", "KKEx"}) <= result.keys(),
            "卡中缺少原始角色、服装或 KKEx 的 MOD 引用")
    return result


BODY_PLUGIN = "com.deathweasel.bepinex.uncensorselector"
RESOLVER = "com.bepis.sideloader.universalautoresolver"
COORDINATES = ("学生服（校内）", "学生服（校外）", "体育服", "泳装", "社团服", "便服", "睡衣")
ROLES = {
    "ChaFileFace.headId": ("face", 100),
    "ChaFileHair.HairBack": ("hair", 101),
    "ChaFileFace.Pupil1": ("left", 408),
    "ChaFileFace.Pupil2": ("right", 408),
}


def _decode(raw):
    blocks = sections(raw)
    require(unpack(blocks["Parameter"])["sex"] == 1, "当前支持 KK 女角色卡")
    custom = Cursor(blocks["Custom"])
    face, body, hair = (custom.block() for _ in range(3))
    face, hair = unpack(face), unpack(hair)
    require(custom.pos == len(custom.data), "卡中包含未识别的自定义数据")
    shape = unpack(body)
    sliders, skin = shape["shapeValueBody"], shape["skinMainColor"]
    require(len(sliders) == 44 and len(skin) == 4 and all(
        type(x) in (float, int) and math.isfinite(x) and 0 <= x <= 1 for x in [*sliders, *skin]),
        "需要完整的 44 项 KK 体型和肤色参数，暂不支持超限值")
    coords = unpack(blocks["Coordinate"])
    require(len(coords) == 7, "当前需要 7 套 KK 原生搭配")
    wardrobe = []
    raw_clothes = []
    for i, value in enumerate(coords):
        pair = Cursor(value)
        cloth = pair.block()
        parts = unpack(cloth)
        ids = [x["id"] for x in parts["parts"]]
        require(len(ids) == 9 and all(type(k) == int and 0 <= k < 2**31 for k in ids),
                "服装槽位数据无效")
        require(all(x["type"] == 120 for x in unpack(pair.block())["parts"]),
                COORDINATES[i] + " 含未支持的饰品，请先在 KK 另存无饰品副本")
        raw_clothes.append(cloth)
        wardrobe.append(dict(index=i, name=COORDINATES[i], ids=ids, split=parts["subPartsId"],
                             sha256=digest(cloth)))
    status = unpack(blocks["Status"])
    states = list(status["clothesState"])
    require(status["coordinateType"] in range(7) and status["shoesType"] in (0,1)
            and len(states) == 9 and not any(states), "请使用保存了完整穿着状态的角色卡")
    ex = unpack(blocks["KKEx"])
    require(RESOLVER in ex and BODY_PLUGIN in ex, "角色卡没有完整的头部 MOD 和 BodyGUID 记录")
    roles = dict(ROLES)
    expected = dict(face=face["headId"], hair=hair["parts"][0]["id"],
                    left=face["pupil"][0]["id"], right=face["pupil"][1]["id"])
    for i, row in enumerate(wardrobe):
        roles[f"outfit{i}.ChaFileClothes.ClothesTop"] = (f"top{i}", 105)
        expected[f"top{i}"] = row["ids"][0]
    refs = {}
    for packed in ex[RESOLVER][1]["info"]:
        item = unpack(packed)
        field = item["Property"]
        require(field in roles, "尚未支持这张卡的 MOD 槽位 " + str(field)[:128])
        role, category = roles[field]
        require(role not in refs and item["CategoryNo"] == category and item["Slot"] == expected[role]
                and isinstance(item["ModID"], str) and 0 < len(item["ModID"]) < 256,
                "角色卡 MOD 引用与原始编号不符 " + field)
        refs[role] = dict(guid=item["ModID"], category=category, id=item["Slot"], field=field)
    require({"face","hair","left","right"} <= refs.keys(), "缺少头、头发或双眼的 MOD 引用")
    return dict(card_sha256=digest(raw), body_sha256=digest(body), sliders=sliders, skin=skin,
                references=refs, body_guid=ex[BODY_PLUGIN][1]["BodyGUID"], coordinates=wardrobe,
                selected=status["coordinateType"], shoe=status["shoesType"]+7, states=states), body, raw_clothes


def decode(raw):
    try:
        return _decode(raw)
    except Invalid:
        raise
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, struct.error) as exc:
        raise Invalid("无法读出 KK 角色卡，请使用原始 PNG 文件并检查 MOD 引用") from exc

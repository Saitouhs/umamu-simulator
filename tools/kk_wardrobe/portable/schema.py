"""Versioned format shared by the runtime and the offline stock library builder."""
import json
import zlib
from pathlib import Path

import msgpack

from .card import digest, require

FORMAT = 2
SCHOOL = "uma_school_s_modpack_kai"
GRAFT = "saitou.v028neck.32_df4267729a"
GENERIC = "saitou_uma_generic_neck_tongue_v028"
SLOTS = ("上衣","下装","内搭上装","内搭下装","手套","连裤袜","袜子","室内鞋","室外鞋")
DEFAULT = ("jacket","pleats","inner","liner","glove","tights","socks","indoor","loafer")


def stamp(value):
    return digest(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",",":"),
                             sort_keys=True).encode("utf8"))


def garment_id(slot, code, split):
    key = f"{slot}/{code}"
    if slot == 0 and code in (1,2):
        key += "/" + "-".join(map(str, split))
    return key


def dye_signature(part):
    return stamp({k:v for k,v in part.items() if k != "ExtendedSaveData"})


def body_style(body):
    return stamp({k:v for k,v in body.items() if k not in
                  ("skinMainColor", "shapeValueBody", "ExtendedSaveData")})


def read_stock(path):
    raw = Path(path).read_bytes()
    prefix = b"KKD2"
    require(raw.startswith(prefix) and bytes.fromhex(digest(raw[36:])) == raw[4:36],
            "共用服装库校验失败，请完整解压工具")
    d = zlib.decompressobj()
    data = d.decompress(raw[36:], 64 << 20)
    require(d.eof and not d.unused_data, "共用服装库数据不完整")
    library = msgpack.unpackb(data, raw=False, strict_map_key=False)
    require(library["format"] == FORMAT, "转换程序与共用服装库版本不一致")
    return library, digest(raw)

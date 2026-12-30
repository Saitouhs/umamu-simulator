"""Shared identifiers for local KK indexing and conversion."""
import json

from .card import digest

FORMAT = 3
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
    # Current KKEx includes optional null extension fields, vanilla presets omit them.
    channels = [{k:value for k,value in ch.items() if k != "ExtendedSaveData"}
                for ch in part["colorInfo"]]
    return stamp([part["id"],channels,part.get("emblemeId",0),part.get("emblemeId2",0),
                  part.get("hideOpt",[False,False]),part.get("sleevesType",0)])

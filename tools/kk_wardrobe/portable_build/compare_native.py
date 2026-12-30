"""Compare the final, serialized GLBs against independent native measurements.

Run on the author's Windows machine only. No texture or mesh data is written to
the report. The test covers every visible/hidden slot, every original triangle
and material, all coverage masks, and the separate head attachment.
"""
from pathlib import Path
import argparse
import io
import json
import struct

import numpy as np
from PIL import Image

OUTER = {
    "jacket": ("base",0,"KK 校服外套",""),
    "pleats": ("base",1,"红格校裙","kk-school-0"),
    "inner": ("base",2,"标准内搭",""),
    "liner": ("base",3,"标准打底",""),
    "glove": ("spares",4,"弓道手套",""),
    "tights": ("spares",5,"薄连裤袜",""),
    "socks": ("base",6,"白色高筒袜",""),
    "indoor": ("spares",7,"室内鞋",""),
    "loafer": ("base",8,"棕色乐福鞋",""),
    "school01": ("coord0",0,"特雷森校服 · 校内","kk-school01"),
    "card-2-0": ("coord2",0,"运动上衣",""),
    "card-2-1": ("coord2",1,"运动短裤",""),
    "card-2-8": ("coord2",8,"运动鞋",""),
    "card-3-2": ("coord3",2,"学校泳装",""),
    "card-5-0": ("coord5",0,"连衣裙","kk-casual"),
    "card-5-8": ("coord5",8,"凉鞋",""),
    "card-6-0": ("coord6",0,"睡衣",""),
}


def document(file):
    return json.loads(file.read_text("utf-8-sig"))


class Model:
    def __init__(self, path):
        raw = path.read_bytes()
        magic,version,size,n,kind = struct.unpack_from("<4sIII4s",raw)
        assert (magic,version,size,kind)==(b"glTF",2,len(raw),b"JSON")
        self.info = json.loads(raw[20:20+n])
        self.data = memoryview(raw)[28+n:]

    def view(self, index):
        item = self.info["bufferViews"][index]
        offset = item["byteOffset"]
        return self.data[offset:offset+item["byteLength"]]

    def attr(self, index):
        desc = self.info["accessors"][index]
        result = np.frombuffer(self.view(desc["bufferView"]),{5126:"<f4",5123:"<u2"}[desc["componentType"]])
        return result.reshape(desc["count"],-1)

    def image(self, index):
        material = self.info["materials"][index]
        tex = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        image = self.info["textures"][tex]["source"]
        return io.BytesIO(self.view(self.info["images"][image]["bufferView"]))


def validate(package, native, *, adjusted=False):
    receipt = document(package/"receipt.json")
    request = document(native/"request.json")
    actor = request["variant"]
    assert receipt["info"]["actor"]==actor
    if not adjusted:
        assert request["source"]==receipt["info"]["card_sha256"]
    folder = package/"slots"/receipt["assets"]["revision"]
    catalog = document(folder/"catalog.json")
    metrics = dict(actor=actor,meshes=0,vertices=0,triangles=0,materials=0,pixels=0,
                   max_position_mm=0.,max_normal_error=0.,max_uv_error=0.,max_color_error=0,
                   verified_masks=0, max_weight_error=0.)
    def image_compare(a,b):
        x = np.asarray(Image.open(a).convert("RGBA"),dtype=np.int16)
        y = np.asarray(Image.open(b).convert("RGBA"),dtype=np.int16)
        assert x.shape==y.shape
        metrics["pixels"] += int(np.prod(x.shape[:2]))
        metrics["max_color_error"] = max(metrics["max_color_error"],int(abs(x-y).max()))
        assert np.array_equal(x,y), (a,b,metrics["max_color_error"])

    def compare(model_path, ref, slot):
        src = native/ref
        scene = document(src/"actor.json")
        mapping = document(src/"binding.json") if slot is not None else None
        original = [m for i,m in enumerate(scene["meshes"]) if
                    (m["head"] if mapping is None else mapping["slots"][i]==slot)]
        model = Model(model_path)
        assert len(original)==len(model.info["meshes"])
        if slot is not None:
            assert len(model.info["skins"][0]["joints"])==catalog["bones"]
        for j, (mesh,part) in enumerate(zip(model.info["meshes"],original,strict=True)):
            assert mesh["name"]==part["name"]
            n = part["vertices"]
            buf = (src/part["file"]).read_bytes()
            attr = mesh["primitives"][0]["attributes"]
            native_xyz = np.frombuffer(buf,"<f4",n*3).reshape(n,3)*[-1.,1.,1.]
            native_normal = np.frombuffer(buf,"<f4",n*3,n*12).reshape(n,3)*[-1.,1.,1.]
            native_uv = np.frombuffer(buf,"<f4",n*2,n*24).reshape(n,2)
            if slot is None:
                origin = scene["joints"][scene["mount"]]["point"]
                native_xyz -= [-origin["x"],origin["y"],origin["z"]]
                faces_start = n*32
            else:
                faces_start = n*64
                weights = np.frombuffer(buf,"<f4",n*4,n*48).reshape(n,4)
                weights = np.maximum(0.,weights)
                weights /= weights.sum(axis=1,keepdims=True)
                error = abs(model.attr(attr["WEIGHTS_0"])-weights)
                metrics["max_weight_error"] = max(metrics["max_weight_error"],float(error.max()))
                assert error.max()<2.e-6
            faces = np.frombuffer(buf,"<i4",offset=faces_start).reshape(-1,3)
            pos = np.linalg.norm(model.attr(attr["POSITION"])-native_xyz,axis=1)*1000.
            normal = np.linalg.norm(model.attr(attr["NORMAL"])-native_normal,axis=1)
            uv = abs(model.attr(attr["TEXCOORD_0"])-(native_uv*[1,-1]+[0,1]))
            metrics["max_position_mm"] = max(metrics["max_position_mm"],float(pos.max()))
            metrics["max_normal_error"] = max(metrics["max_normal_error"],float(normal.max()))
            metrics["max_uv_error"] = max(metrics["max_uv_error"],float(uv.max()))
            assert pos.max() < (.10 if adjusted else .002), (part["name"],pos.max())
            assert normal.max() < (.01 if adjusted else .00001), (part["name"],normal.max())
            assert uv.max() < .000001
            metrics["vertices"] += n
            metrics["meshes"] += 1
            metrics["triangles"] += len(faces)
            for i,(primitive,surface,count) in enumerate(zip(mesh["primitives"],part["surfaces"],part["triangles"],strict=True)):
                assert np.array_equal(model.attr(primitive["indices"]).reshape(-1,3),faces[:count,[0,2,1]])
                faces = faces[count:]
                native_file = scene["materials"][surface]["colorMap"]
                if slot in (-1,2) and not i and not j:
                    native_file = mapping["bodyOpen" if slot==-1 else "innerOpen"]
                image_compare(model.image(primitive["material"]),src/native_file)
                metrics["materials"] += 1
            assert not len(faces)

    compare(package/document(package/"head.json")["asset"],"head",None)
    compare(folder/catalog["body"]["file"],"base",-1)
    for key,item in catalog["items"].items():
        ref,slot,_,_ = OUTER[key]
        compare(folder/item["file"],ref,slot)
        for name,k in (("body_mask",-1),("inner_mask",2)):
            if name in item:
                binding = document(native/ref/"binding.json")
                record = document(native/ref/"actor.json")
                part = record["meshes"][binding["slots"].index(k)]
                material = record["materials"][part["surfaces"][0]]
                image_compare(folder/item[name]["file"],native/ref/material["alphaMask"])
                metrics["verified_masks"] += 1
    native_bits = [document(native/f"coord{i}"/"binding.json")["active"] for i in range(7)]
    assert [r["native_visible"] for r in catalog["presets"][1:]]==native_bits
    metrics["coordinates"] = native_bits
    metrics["adjusted_controls"] = adjusted
    return metrics


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--package",type=Path,required=True)
    cli.add_argument("--native",type=Path,required=True)
    cli.add_argument("--output",type=Path,required=True)
    cli.add_argument("--adjusted",action="store_true")
    args = cli.parse_args()
    if not __debug__:
        raise SystemExit("Run validation with assertions enabled")
    result = validate(args.package,args.native,adjusted=args.adjusted)
    args.output.write_text(json.dumps(result,indent=2),encoding="utf8")
    print(json.dumps(result))

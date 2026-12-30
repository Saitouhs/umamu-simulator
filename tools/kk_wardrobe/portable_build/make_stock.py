"""Build the optional local stock library from the author's native rig measurements.

Requires author-only measurement records. No card image, zipmod, GLB, preposed
player, map, movement or Unity assembly is included in the result.
"""
import argparse
import json
from pathlib import Path
import sys
import zlib

import msgpack
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from layout import gltf_layout
from portable.card import decode, digest, unpack
from portable.schema import FORMAT, DEFAULT, GENERIC, GRAFT, SCHOOL, body_style, dye_signature, garment_id
from measure import parse, sample
from calibrate import calibrate

GRAFT_ENTRY = "abdata/chara/oo_base_v028graft_32_df4267729a.unity3d"
SCHOOL_ENTRY = "abdata/chara/uma_school_s_modpack_kai.unity3d"
SCHOOL_MASKS = "abdata/chara/uma_school_s_bodymask_kai.unity3d"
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


def build_rig(source, calibration):
    names, parents, world, local, samples, values, steps = sample(calibration)
    assert len(names) == len(set(names)) and len(values) == 44
    curves = []
    for series in samples:
        delta = series[:-1] - series[-1]
        curves.append([[int(b),int(k),delta[:,b,k].tolist()] for b,k in
                       zip(*np.nonzero(np.max(abs(delta),axis=0)>1.e-7))])
    assert all(curves)
    def layout(full):
        base = document(source/"base/actor.json")
        labels, relations, aliases = gltf_layout(base)
        numeric = [names.index(j["name"]) for j in base["joints"]]
        if full:
            extra = document(source/"coord0/actor.json")
            more, links, _ = gltf_layout(extra)
            ids = []
            for i,n in enumerate(more):
                if n.startswith("Sp_Hi_MSkirt0_") and n in labels:
                    n = n.replace("Sp_Hi_", "Sp_Slot_", 1)
                if n.startswith("cf_j_sk_"):
                    n = aliases[n]
                if n not in labels:
                    labels.append(n)
                    numeric.append(names.index(extra["joints"][i]["name"]))
                    relations.append(None)
                ids.append(labels.index(n))
            for i,j in enumerate(ids):
                parent = -1 if links[i]<0 else ids[links[i]]
                if relations[j] is None:
                    relations[j] = parent
                assert relations[j] == parent, (i,j,labels[j])
        # Hand helper nodes have no native vertex weights. They stay between the
        # standard and extra joints in the host layout, so explicitly map positions.
        pairs = []
        joint_ids = iter(numeric)
        for key in labels:
            if key.startswith("Hand_Attach_"):
                pairs.append(-1)
            else:
                pairs.append(next(joint_ids))
        return dict(names=labels,parents=relations,ids=pairs)
    result = dict(parents=parents,world=world.tolist(),local=local.tolist(),curves=curves,
                  defaults=values,steps=steps,head=names.index("cf_s_head"),
                  standard=layout(False), full=layout(True))
    assert len(result["full"]["names"]) == 300
    return result, names


def affine(mat):
    return np.vstack([mat.reshape(3,4),[0.,0.,0.,1.]])


class Builder:
    def __init__(self, source, calibration):
        self.rig, self.bones = build_rig(source, calibration)
        self.world = np.asarray(self.rig["world"])
        self.inverse = np.linalg.inv(affine(self.world[self.rig["head"]]))
        self.images = {}
        self.profiles = {}
        self.bodies = {}
        self.releases = {}
        self.templates = {}
        self.swatches = []
        self.dyes = {}

    def image(self, f):
        data = f.read_bytes()
        key = digest(data)[:24]
        self.images.setdefault(key,data)
        return key

    def part(self, folder, m, owner):
        record = document(folder/"actor.json")
        binary = folder/m["file"]
        nm,names,world,bind,shapes,xyz,norm,uv,index,weights = parse(
            binary.with_suffix(".bin.rig").read_bytes())
        assert not any(weight for _,weight in shapes)
        piece = dict(name=m["name"],mesh=nm,count=m["vertices"],materials=[])
        head = m["head"]
        if head:
            # Both supported host profiles move the hair root by a fixed
            # world-space adjustment AFTER evaluating head scale. Store this
            # separately so height and head-size controls cannot scale it.
            mount = (0.,.039,.010) if nm=="M_Hair" else (0.,0.,0.)
            undo = np.eye(4)
            undo[:3,3] = -np.asarray(mount)
            piece["offset"] = list(mount)
            piece["relative"] = [(self.inverse@undo@affine(mat))[:3].reshape(-1).tolist() for mat in world]
        else:
            keys = [self.bones.index(n) for n in names]
            assert np.max(abs(self.world[keys] - world.reshape(-1,12))) < .000002
            piece["bones"] = keys
        if owner=="stock":
            # Only raw, unposed common KK garment data. Never admit a body,
            # head, school zipmod mesh or any output GLB to the offline atlas.
            assert not head and m["name"] not in ("uma_school_s_top","o_body_a")
            n = len(xyz)
            stream = np.empty(n, dtype=[("attr","<f4",8),("id","<u2",4),("weight","<f4",4)])
            stream["attr"] = np.column_stack((xyz,norm,uv))
            stream["id"] = index
            stream["weight"] = weights
            assert np.min(index)>=0 and np.max(index)<len(bind)<=len(names)
            # Some stock renderers expose additional unused garment mounts.
            piece["bones"] = piece["bones"][:len(bind)]
            piece.update(stream=stream.tobytes(), bind=bind.reshape(-1,12).tolist(),faces=[])
            faces = np.frombuffer(binary.read_bytes(),"<i4",offset=n*64)
            for size in m["triangles"]:
                assert len(faces)>=size*3
                piece["faces"].append(faces[:size*3].astype("<u2").tobytes())
                faces = faces[size*3:]
            assert not len(faces)
        for i,mid in enumerate(m["surfaces"]):
            mat = record["materials"][mid]
            eye = mat["eye"]>.5
            name = "eye" if eye else "face" if m["name"] in ("cf_O_face","cf_O_mayuge") else m["name"]
            material = dict(name=name,double=mat["cull"]<.5)
            if eye or mat["clip"]>.5 or (mat["shader"].startswith("Tracen/LocalWardrobe") and mat["mainAlpha"]>.5):
                material["cutoff"] = .38 if eye else mat["cutoff"]
            if owner=="stock":
                binding = document(folder/"binding.json")
                opened = binding["innerOpen"]
                if binding["slots"][record["meshes"].index(m)] == 2 and opened and m == record["meshes"][binding["slots"].index(2)] and i == 0:
                    path = opened
                else:
                    path = mat["colorMap"]
                material["stock"] = self.image(folder/path)
            elif owner=="head":
                material.update(input="iris" if eye else "hair" if nm=="M_Hair" else "face",
                                texture=mat["name"],curve="eye" if eye else "rgb")
            elif owner=="school":
                material.update(input="school",texture="school_s_body",curve="fabric")
            else:
                assert owner=="body"
                material.update(input="skin")
            piece["materials"].append(material)
        return piece

    def reference(self, folder, card):
        info, body, clothes = decode(card.read_bytes())
        req = document(folder/"request.json")
        assert info["card_sha256"]==req["source"] and info["body_sha256"]==req["bodyHash"]
        assert info["sliders"] == self.rig["defaults"]
        assert [c["sha256"] for c in info["coordinates"]] == req["coordinates"]
        parts = []
        for m in document(folder/"head/actor.json")["meshes"]:
            if m["head"]:
                part = self.part(folder/"head",m,"head")
                part["source"] = "hair" if m["name"] == "M_Hair" else "face"
                parts.append(part)
        assert len(parts)==5 and req["irises"][0]["entry"]==req["irises"][1]["entry"]
        self.profiles[req["guid"]] = dict(actor=req["variant"],parts=parts,
            rows=dict(face=req["face"],hair=req["hair"],left=req["irises"][0],right=req["irises"][1]))
        self.releases[req["guid"]] = dict(version=req["version"],sha256=req["archive"])
        generic = req["bodyGuid"] == GENERIC
        owner = req["guid"] if generic else GRAFT
        m = document(folder/"base/actor.json")["meshes"][0]
        self.bodies[req["bodyGuid"]] = dict(owner="head" if generic else owner,
            entry=req["rig"]["entry"] if generic else GRAFT_ENTRY,
            sha256=req["bodyBundle"],piece=self.part(folder/"base",m,"body"))
        # A palette-indexed common KK skin ramp, independent of MOD geometry.
        # The palette is selected using the actual card RGB, never the actor ID.
        tex = np.asarray(Image.open(folder/"base"/document(folder/"base/binding.json")["bodyOpen"]).convert("RGBA"))
        colors, indices = np.unique(tex.view("<u4").reshape(-1), return_inverse=True)
        assert len(colors)<=256 and np.all(tex[:,:,3]==255)
        self.swatches.append(dict(skin=info["skin"],style=body_style(unpack(body)),
            width=int(tex.shape[1]),height=int(tex.shape[0]),palette=colors.view(np.uint8).reshape(-1,4)[:,:3].tobytes(),
            grain=indices.astype(np.uint8).tobytes()))
        for block in clothes:
            co = unpack(block)
            for i,row in enumerate(co["parts"]):
                if row["id"]:
                    lookup = garment_id(i,row["id"],co["subPartsId"])
                    self.dyes.setdefault(lookup,set()).add(dye_signature(row))

    def garments(self, source):
        for key,(kind,slot,label,fit) in OUTER.items():
            folder = source/kind
            record = document(folder/"actor.json")
            binding = document(folder/"binding.json")
            owner = "school" if key == "school01" else "stock"
            pieces = [self.part(folder,m,owner) for m,s in zip(record["meshes"],binding["slots"]) if s==slot]
            row = dict(slot=slot,native=binding["ids"][slot],label=label,fit=fit,
                       options=[7,8] if slot>=7 else [slot])
            if slot==0:
                row.update(whole=binding["onePiece"],no_inner=binding["noInner"],split=binding["subparts"])
                for channel,n in (("body_mask",-1),("inner_mask",2)):
                    if n not in binding["slots"]:
                        continue
                    m = record["meshes"][binding["slots"].index(n)]
                    sheet = record["materials"][m["surfaces"][0]]
                    if not sheet["alphaMask"] or sheet["alphaMode"]<=.5:
                        continue
                    desc = dict(red=sheet["red"]>.5 or sheet["alphaMode"]<1.5,
                                green=sheet["green"]>.5 and sheet["alphaMode"]>=1.5)
                    if owner == "school":
                        desc["texture"] = "uma_school_s_bodymask_kai" if n<0 else "uma_school_s_bramask_kai"
                    else:
                        desc["stock"] = self.image(folder/sheet["alphaMask"])
                    row[channel] = desc
            if slot==1:
                row["covers_shorts"] = binding["coversShorts"]
            if slot==2:
                row["no_shorts"] = binding["noShorts"]
            lookup = garment_id(slot,row["native"],binding["subparts"])
            assert lookup not in self.templates and pieces
            self.templates[lookup] = dict(key=key,meta=row,parts=pieces,dyes=sorted(self.dyes.get(lookup,())))
        assert set(self.dyes)<=self.templates.keys() and set(DEFAULT)<={v["key"] for v in self.templates.values()}

    def write(self, dest, source, uniform):
        self.releases.update({
            SCHOOL: dict(version="1.0",sha256="0ef06617f437586a9b058571314a8fe40e652cb6c67f52e4ae1a604ca3642537"),
            GRAFT: dict(version="1.0.0",sha256="bb76ef1dc644106cfe80588ed8fded2b6d4268f6a4d8cb9bea3cfecc872f900b")})
        # Size is only an index hint. Runtime validity always requires the
        # version, SHA-256, original list entries and the actual resource blocks.
        sizes = {"5651df97":9211262,"91ad9157":24706326,"0ef06617":1957118,"bb76ef1d":4477233}
        for spec in self.releases.values():
            spec["bytes"] = sizes[spec["sha256"][:8]]
        data = dict(format=FORMAT,rig=self.rig,stock=self.images,profiles=self.profiles,
                    bodies=self.bodies,releases=self.releases,garments=self.templates,swatches=self.swatches,
                    school=dict(entry=SCHOOL_ENTRY,masks=SCHOOL_MASKS,id=77302102,asset="uma_school_s_top_kai"))
        data["rgb565"] = calibrate(uniform,source/"coord0",data["school"],self.releases[SCHOOL])
        payload = msgpack.packb(data, use_single_float=True, use_bin_type=True)
        assert b"UnityFS\0" not in payload and b"glTF\x02\0\0\0" not in payload
        packed = zlib.compress(payload,9)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(b"KKD2"+bytes.fromhex(digest(packed))+packed)
        print("stock",len(payload),len(packed),len(self.images),len(self.templates),
              sum(len(x) for x in self.rig["curves"]),digest(dest.read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for key in ("native-a","native-b","card-a","card-b","calibration","uniform","output"):
        cli.add_argument("--"+key,required=True,type=Path)
    args = cli.parse_args()
    builder = Builder(args.native_a,args.calibration)
    builder.reference(args.native_a,args.card_a)
    builder.reference(args.native_b,args.card_b)
    builder.garments(args.native_a)
    builder.write(args.output,args.native_a,args.uniform)

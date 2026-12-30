"""Convert frozen Unity rest vertices to a Godot skin and a separate rigid head.
Run after the private capture. Only the two GLBs and head.json are needed at runtime.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import struct

import numpy as np

from bake import CARD_ID, STANDARD, ROOT, sha

CAP = ROOT / "Capture"
DEST = ROOT / "Package"
MIRROR = np.array([-1., 1., 1.], dtype="<f4")
PANELS = ("F", "FR", "R", "BR", "B", "BL", "L", "FL")


def save(path: Path, data: bytes):
    tmp = path.with_suffix(path.suffix+".new")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save_json(path, data):
    save(path, (json.dumps(data, ensure_ascii=False, indent=2)+"\n").encode())


def rig(record):
    joints = record["joints"]
    names = [j["name"] for j in joints]
    assert len(names) == len(set(names))
    parent = [j["parent"] for j in joints]
    world = np.array([[j["point"][k] for k in "xyz"] for j in joints], dtype="<f4") * MIRROR
    assert names[record["mount"]] == "cf_s_head"
    # KK has two branches off cf_j_hips. The campus solver expects the pelvis
    # below the waist, with the leg roots independent of all spine channels.
    # Reparent in model space. Keep each deformer's original rest point.
    hip = names.index("cf_j_waist02")
    waist = names.index("cf_j_waist01")
    center = names.index("cf_j_hips")
    assert parent[hip] == waist and parent[waist] == center
    parent[hip], parent[waist], parent[center] = parent[center], hip, waist
    parent[names.index("cf_d_sk_top")] = hip
    # School01 supplies its own ten authored panel chains. Keep the unused KK
    # controls under their original names so they never shadow an active chain.
    custom_skirt = "sp_skirt" in names
    if custom_skirt:
        parent[names.index("sp_skirt")] = hip
    aliases = {"cf_j_waist02": "Hip", "cf_j_waist01": "Waist",
               "cf_j_spine01": "Spine", "cf_j_spine03": "Chest",
               "cf_j_neck": "Neck", "cf_j_head": "Head",
               names[0]: "KKRoot", names[1]: "KKCoordinates"}
    limbs = {"shoulder": "Shoulder", "arm00": "Arm", "forearm01": "Elbow", "hand": "Wrist",
             "thigh00": "Thigh", "leg01": "Knee", "leg03": "Ankle", "toes": "Toe"}
    for side in ("L", "R"):
        for src, dest in limbs.items():
            aliases[f"cf_j_{src}_{side}"] = dest+"_"+side
        for finger in ("thumb", "index", "middle", "ring", "little"):
            dest = "Pinky" if finger == "little" else finger.title()
            for i in range(1, 4):
                aliases[f"cf_j_{finger}{i:02d}_{side}"] = f"{dest}_{i:02d}_{side}"
        wrist = names.index("cf_j_hand_"+side)
        knuckle = names.index("cf_j_middle01_"+side)
        parent.append(wrist)
        names.append("Hand_Attach_"+side)
        world = np.vstack((world, world[wrist] + .86*(world[knuckle]-world[wrist])))
    for name in names:
        match = re.fullmatch(r"cf_j_sk_(\d\d)_(\d\d)", name)
        if match and not custom_skirt:
            panel, depth = match.groups()
            aliases[name] = f"Sp_Hi_MSkirt0_{PANELS[int(panel)]}_{depth}"
    assert aliases.keys() <= set(names)
    names = [aliases.get(n, n) for n in names]
    assert len(set(names)) == len(names) and parent.count(-1) == 1
    assert world[names.index("Wrist_L"), 0] > .45
    for i in range(len(names)):
        path = set()
        while i >= 0:
            assert i not in path
            path.add(i)
            i = parent[i]
    return names, parent, world, aliases


class Package:
    def __init__(self, capture=CAP, lift=0.):
        self.capture = capture
        self.lift = lift
        self.bin = bytearray()
        self.materials = {}
        self.images = {}
        self.doc = dict(asset={"version":"2.0", "generator":"Local KK wardrobe"},
                        scene=0, scenes=[dict(nodes=[])], nodes=[], meshes=[], materials=[],
                        accessors=[], bufferViews=[], textures=[], images=[])

    def view(self, data):
        self.bin.extend(b"\0"*(-len(self.bin) % 4))
        views = self.doc["bufferViews"]
        views.append(dict(buffer=0, byteOffset=len(self.bin), byteLength=len(data)))
        self.bin.extend(data)
        return len(views)-1

    def accessor(self, values, kind, dtype="<f4", bounds=False):
        values = np.ascontiguousarray(values, dtype)
        attr = dict(bufferView=self.view(values.tobytes()), type=kind, count=len(values),
                    componentType={"<f4":5126, "<u2":5123, "<u4":5125}[dtype])
        if bounds:
            attr.update(min=values.min(0).tolist(), max=values.max(0).tolist())
        self.doc["accessors"].append(attr)
        return len(self.doc["accessors"])-1

    def material(self, key, sheet, node):
        if key in self.materials:
            return self.materials[key]
        data = (self.capture/sheet["colorMap"]).read_bytes()
        token = hashlib.sha256(data).digest()
        if token not in self.images:
            index = len(self.images)
            self.images[token] = index
            self.doc["images"].append(dict(bufferView=self.view(data), mimeType="image/png"))
            self.doc["textures"].append(dict(source=index))
        eye = sheet["eye"] > .5
        label = "eye" if eye else "face" if node in ("cf_O_face", "cf_O_mayuge") else node
        desc = dict(name=f"kk_{label}_{key:02d}", doubleSided=sheet["cull"] < .5,
                    pbrMetallicRoughness=dict(metallicFactor=0, roughnessFactor=1,
                                             baseColorTexture=dict(index=self.images[token])))
        local_cutout = sheet["shader"].startswith("Tracen/LocalWardrobe") and sheet["mainAlpha"] > .5
        if sheet["clip"] > .5 or eye or local_cutout:
            desc.update(alphaMode="MASK", alphaCutoff=.38 if eye else sheet["cutoff"])
        self.materials[key] = len(self.doc["materials"])
        self.doc["materials"].append(desc)
        return self.materials[key]

    def skin(self, names, parents, world):
        nodes = self.doc["nodes"]
        assert not nodes
        ibm = np.tile(np.eye(4, dtype="<f4"), (len(names), 1, 1))
        ibm[:, 3, :3] = -world  # glTF matrices are column-major
        for i, (name, parent) in enumerate(zip(names, parents)):
            d = world[i] if parent < 0 else world[i]-world[parent]
            nodes.append(dict(name=name, translation=d.tolist()))
        for i, parent in enumerate(parents):
            if parent < 0:
                self.doc["scenes"][0]["nodes"].append(i)
            else:
                nodes[parent].setdefault("children", []).append(i)
        self.doc["skins"] = [dict(name="KKBody", joints=list(range(len(names))),
                                  skeleton=parents.index(-1), inverseBindMatrices=self.accessor(ibm, "MAT4"))]

    def mesh(self, m, record, pivot, *, remap=None, base_layer=False, glove=False, scale=1.):
        n = m["vertices"]
        with (self.capture/m["file"]).open("rb") as f:
            def get(k, dtype="<f4"):
                data = np.fromfile(f, dtype, n*k).reshape(n, k)
                assert np.isfinite(data).all()
                return data

            xyz = get(3)*MIRROR
            if scale!=1.:
                xyz *= scale
            xyz[:, 1] += self.lift
            if m["head"]:
                xyz -= pivot
            normals = get(3)*MIRROR
            uv = get(2)
            uv[:, 1] = 1-uv[:, 1]
            attrs = dict(POSITION=self.accessor(xyz, "VEC3", bounds=True),
                         NORMAL=self.accessor(normals, "VEC3"), TEXCOORD_0=self.accessor(uv, "VEC2"))
            if base_layer:
                # Rest-space coverage stays attached to the animated body, even
                # while both outer slots are hidden in the local fitting room.
                x, y, z = xyz.T
                upper = (y > .838) & (y < 1.282) & (np.abs(x) < .185)
                lower = (y > .681) & (y < .923)
                channels = np.column_stack((upper, lower, np.zeros(n), np.ones(n)))
                attrs["COLOR_0"] = self.accessor(channels, "VEC4")
            elif glove:
                # Rest-space arm coordinate survives skinning. The renderer
                # clips only the portion inside the equipped sleeve.
                coord = np.clip(.5 + .5*xyz[:,0],0.,1.)
                channels = np.column_stack((np.zeros(n),np.zeros(n),coord,np.ones(n)))
                attrs["COLOR_0"] = self.accessor(channels, "VEC4")
            if not m["head"]:
                bones, weights = get(4, "<i4"), get(4)
                assert bones.min() >= 0 and bones.max() < record["count"]
                if remap is not None:
                    bones = remap[bones]
                    if weights.min() < -.001 or not np.allclose(weights.sum(1), 1., atol=.0001):
                        raise ValueError(f"Invalid skin weights in {m['name']}")
                    weights = np.maximum(weights, 0.)
                    weights /= weights.sum(1)[:, None]
                elif record.get("key") == "kk-school01" and m["name"] == "uma_school_s_top":
                    # Two source vertices carry a small negative residual on
                    # their last influence. glTF requires nonnegative weights.
                    negative = weights < 0
                    assert negative.sum() == 2 and weights.min() > -.0008
                    assert np.allclose(weights.sum(1), 1., atol=.0001)
                    weights[negative] = 0.
                    weights /= weights.sum(1)[:, None]
                assert weights.min() >= 0 and np.allclose(weights.sum(1), 1., atol=.0001)
                attrs.update(JOINTS_0=self.accessor(bones, "VEC4", "<u2"),
                             WEIGHTS_0=self.accessor(weights/weights.sum(1)[:, None], "VEC4"))
            primitives = []
            for key, count in zip(m["surfaces"], m["triangles"], strict=True):
                if not count:
                    continue
                faces = np.fromfile(f, "<i4", 3*count).reshape(count, 3)
                assert faces.min() >= 0 and faces.max() < n <= 65535
                # Reflection changes winding. Preserve the source split normals.
                index = self.accessor(faces[:, [0, 2, 1]].ravel(), "SCALAR", "<u2")
                mat = self.material(key, record["materials"][key], m["name"])
                primitives.append(dict(attributes=attrs, indices=index, material=mat))
            assert not f.read(1)
        node = dict(name=m["name"], mesh=len(self.doc["meshes"]))
        if not m["head"]:
            node["skin"] = 0
        self.doc["meshes"].append(dict(name=m["name"], primitives=primitives))
        self.doc["scenes"][0]["nodes"].append(len(self.doc["nodes"]))
        self.doc["nodes"].append(node)
        return dict(name=m["name"], vertices=n, triangles=sum(m["triangles"]), head=m["head"],
                    minimum=xyz.min(0).tolist(), maximum=xyz.max(0).tolist())

    def write(self, path):
        self.bin.extend(b"\0"*(-len(self.bin) % 4))
        self.doc["buffers"] = [dict(byteLength=len(self.bin))]
        data = json.dumps(self.doc, separators=(",", ":"), allow_nan=False).encode()
        data += b" "*(-len(data) % 4)
        header = struct.pack("<4sIII4s", b"glTF", 2, 28+len(data)+len(self.bin), len(data), b"JSON")
        save(path, header+data+struct.pack("<I4s", len(self.bin), b"BIN\0")+self.bin)
        return dict(size=path.stat().st_size, sha256=sha(path), meshes=len(self.doc["meshes"]))


def main():
    record = json.loads((CAP/"actor.json").read_text("utf-8-sig"))
    info = json.loads((ROOT/"Input/body.json").read_text())
    assert info["source"] == CARD_ID and info["default_card"] == STANDARD
    assert info["variant"] == record["variant"] == "1003_09_h00"
    assert (record["top"], record["bottom"]) == (2, 4)
    assert (record["meshes"][0]["name"], record["meshes"][0]["vertices"]) == ("o_body_a", 8302)
    names, parents, world, aliases = rig(record)
    body, head = Package(), Package()
    body.skin(names, parents, world)
    pivot = world[record["mount"]]
    stats = [(head if mesh["head"] else body).mesh(mesh, record, pivot) for mesh in record["meshes"]]
    assert sum(m["head"] for m in stats) == 5 and len(stats) == 15
    assert abs(min(m["minimum"][1] for m in stats if not m["head"])) < .001
    (DEST/"heads").mkdir(parents=True, exist_ok=True)
    asset = "heads/1003_09_h00.glb"
    files = {"body.glb":body.write(DEST/"body.glb"), asset:head.write(DEST/asset)}
    config = DEST/"head.json"
    if not config.exists():
        save_json(config, dict(asset=asset, offset_m=[0, 0, 0], rotation_degrees=[0, 0, 0], scale=1))
    receipt = dict(variant=info["variant"], body_card=info["source"], coordinate_card=info["default_card"],
                   coordinate=info["coordinate"], top=record["top"], bottom=record["bottom"],
                   native_slots=record["clothes"].split(","), native_joints=record["count"], joints=len(names),
                   pivot=pivot.tolist(), mount=names[record["mount"]], files=files, meshes=stats, aliases=aliases)
    save_json(ROOT/"manifest.json", receipt)
    print(json.dumps(files, indent=2))
    print(sum(m["triangles"] for m in stats), "triangles", len(names), "bones. Head pivot", pivot.round(5))


if __name__ == "__main__":
    main()

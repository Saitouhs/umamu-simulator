"""A partial wardrobe is a complete, immutable package for its ready outfits.

The receipt also stores the small amount of rig and attachment data needed
to add another outfit without repainting the head or rebuilding old items.
No source paths or executable instructions come from the receipt.
"""
import json
import math
import re

from .card import digest, require


def package_id(value):
    return isinstance(value,str) and re.fullmatch("[0-9a-f]{16}",value) is not None


def select(info, coordinates):
    """Scope by the original field, including aliases such as top0."""
    require(coordinates and coordinates[0]==info["selected"] and
            all(type(i)==int and 0<=i<len(info["coordinates"]) for i in coordinates)
            and len(set(coordinates))==len(coordinates), "搭配编号无效")
    info["loaded"] = list(coordinates)
    for role,ref in list(info["references"].items()):
        match = re.match(r"outfit(\d+)\.",ref["field"])
        if match and int(match[1]) not in coordinates:
            del info["references"][role]


def compatible(old, info):
    # Re-resolve the original references too. A changed shared provider,
    # migration or inferred ID must not be mixed with old baked meshes.
    if any(old.get(k)!=info.get(k) for k in ("actor","card_sha256","body_guid","selected")):
        return False
    for key in ("mods","references","inferred"):
        if any(info.get(key,{}).get(name)!=row for name,row in old.get(key,{}).items()):
            return False
    return True


TRACKED = ("applied_bones","used_hair","used_textures","used_layers","used_skin")
HEAD = ("head_guid","face_method","body_asset","skin_method","iris_depth_m")


def continuation(info, rig, base, anchors):
    raw = info["_parts"]
    joints = []
    full = rig["full"]
    first = len(rig["standard"]["names"])
    for i in range(base,len(rig["kk_names"])):
        j = i-base+first
        joints.append([rig["kk_names"][i],rig["parents"][i],list(rig["local"][i]),
                       full["names"][j],full["parents"][j]])
    stats = {key:[list(v) if isinstance(v,tuple) else v for v in sorted(raw.get(key,()))]
             for key in TRACKED}
    return dict(native_hair=raw["native_hair"],joints=joints,stats=stats,
                body_joints=rig["body_joints"],aliases=rig.get("joint_aliases",{}),
                anchors={k:[n,list(m)] for k,(n,m) in anchors.items()})


def _vector(values, size):
    return (isinstance(values,list) and len(values)==size and
            all(type(x) in (int,float) and math.isfinite(x) for x in values))


class Snapshot:
    def __init__(self, folder, receipt, receipt_hash):
        self.folder = folder
        self.receipt_hash = receipt_hash
        self.receipt = receipt
        self.info = receipt["info"]
        self.assets = receipt["assets"]
        revision = self.assets["revision"]
        require(package_id(revision), "缓存搭配目录无效")
        self.prefix = "slots/"+revision+"/"
        raw = self.read(self.prefix+"catalog.json")
        require(digest(raw)[:16]==revision, "缓存衣柜清单无效")
        self.catalog = json.loads(raw)
        require(self.catalog["card"]["sha256"]==self.info["card_sha256"] and
                self.catalog["card"].get("portable")==5 and
                len(self.catalog["presets"])==len(self.info["coordinates"])+1 and
                [i for i,r in enumerate(self.catalog["presets"][1:]) if not r.get("deferred")]
                ==sorted(self.info["loaded"]), "缓存角色或搭配不一致")

    def read(self, name):
        path = self.folder/name
        require(name in self.receipt["files"] and path.is_relative_to(self.folder)
                and path.resolve()==path and path.is_file() and path.stat().st_size<=96<<20,
                "缓存文件路径异常")
        data = path.read_bytes()
        require(digest(data)==self.receipt["files"][name], "缓存文件发生变化")
        return data

    def copy_head(self, dest, actor):
        # Keep independent files. Corrupting one snapshot must not corrupt a
        # different package, a bookmark or an already bound NPC.
        require(re.fullmatch(r"[A-Za-z0-9_]+",actor), "角色标识无效")
        for name in ("head.json","heads/"+actor+".glb"):
            (dest/name).write_bytes(self.read(name))

    def copy_slots(self, folder, body):
        for name in self.receipt["files"]:
            if not name.startswith(self.prefix):
                continue
            leaf = name[len(self.prefix):]
            if leaf=="catalog.json" or (leaf=="body.glb" and not body):
                continue
            require(re.fullmatch(r"[a-zA-Z0-9_-]+\.(glb|png)",leaf),"无效的衣柜资源名")
            (folder/leaf).write_bytes(self.read(name))

    def restore(self, resources):
        info = resources.info
        raw = info["_parts"]
        saved = self.assets["continuation"]
        for key in HEAD:
            if key in self.info:
                info[key] = self.info[key]
        for label in self.info.get("approximations",()):
            if not label.startswith(("ABMX 有 ","已按本机 MOD 迁移清单")):
                if label not in info.setdefault("approximations",[]):
                    info["approximations"].append(label)
        for key in TRACKED:
            raw[key] = {tuple(v) if isinstance(v,list) else v for v in saved["stats"][key]}
        raw["native_hair"] = saved["native_hair"]
        resources.used.update(self.info["stock_inputs"])
        for guid,members in self.info["members"].items():
            resources.provenance[guid] = members.copy()
        rig = resources.db["rig"]
        full = rig["full"]
        rig["body_joints"]=saved["body_joints"]
        rig["joint_aliases"]=saved["aliases"].copy()
        require(len(rig["kk_names"])<=rig["body_joints"]<=len(rig["kk_names"])+len(saved["joints"]),
                "缓存身体关节数量无效")
        for name,parent,local,export,link in saved["joints"]:
            require(len(full["names"])<4096 and type(parent)==type(link)==int and
                    0<=parent<len(rig["kk_names"]) and 0<=link<len(full["names"]) and
                    isinstance(name,str) and isinstance(export,str) and name not in rig["kk_names"] and
                    export not in full["names"] and _vector(local,10), "缓存骨骼数据无效")
            full["ids"].append(len(rig["kk_names"]))
            full["names"].append(export)
            full["parents"].append(link)
            rig["kk_names"].append(name)
            rig["local"].append(local)
            rig["parents"].append(parent)
        require(len(full["names"])==self.assets["bones"],"缓存骨骼数不匹配")
        anchors = saved["anchors"]
        require(all(n==rig["head"] and _vector(m,12) for n,m in anchors.values()),"缓存头部挂点无效")
        return anchors

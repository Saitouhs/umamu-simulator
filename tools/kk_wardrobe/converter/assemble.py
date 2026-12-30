"""Build one rest rig, one body, and independent mesh-only clothes with named skin bindings."""
from pathlib import Path
import copy
import json
import hashlib
import os
import re
import tempfile
import numpy as np

from package import Package, rig, save_json, save
from converter.listing import SLOTS, digest

# These descriptors seed only the first local wardrobe. New items come from
# the original KK table or an archive GUID + row, never from this lookup.
BASE = [
    ("jacket","default",0,"KK 校服外套"),("pleats","default",1,"红格校裙"),
    ("inner","default",2,"标准内搭"),("liner","default",3,"标准打底"),
    ("glove","indoor",4,"弓道手套"),("tights","indoor",5,"薄连裤袜"),
    ("socks","default",6,"白色高筒袜"),("indoor","indoor",7,"室内鞋"),
    ("loafer","default",8,"棕色乐福鞋"),("gym","gym",0,"蓝边运动上衣"),
    ("gym-bottom","gym",1,"运动下装"),("runner","gym",8,"跑鞋"),
    ("dress","casual",0,"蓝色连衣裙"),("sandals","casual",8,"凉鞋"),
    ("winter-top","winter",0,"特雷森冬季上衣"),("winter-skirt","winter",1,"特雷森冬裙"),
    ("summer-top","summer",0,"特雷森夏季上衣"),("summer-skirt","summer",1,"特雷森夏裙"),
    ("school01","school01",0,"学生服（校内）· 1003 卡")]
PRESETS = [
    ("KK 默认校服","jacket","pleats","loafer"),
    ("学生服（校内）· 1003 卡 MOD","school01","pleats","loafer"),
    ("特雷森冬季制服","winter-top","winter-skirt","loafer"),
    ("特雷森夏季制服","summer-top","summer-skirt","loafer"),
    ("KK 运动服","gym","gym-bottom","runner"),
    ("KK 便服 · 蓝色连衣裙","dress","pleats","sandals"),
    ("校服上衣 · 运动下装","jacket","gym-bottom","loafer"),
    ("运动上衣 · 校裙","gym","pleats","runner")]
FIT = {"pleats":"kk-school-0","school01":"kk-school01","winter-skirt":"kk-winter",
       "summer-skirt":"kk-summer","dress":"kk-casual"}
LABELS = {(105,3):"图案 T 恤",(106,2):"短运动裤",(106,3):"运动长裤",(106,5):"箱褶裙 A",
          (107,7):"运动内搭",(108,6):"运动打底",(109,8):"制服手套",(110,7):"厚连裤袜 A",
          (111,2):"泡泡袜",(111,3):"过膝袜",(112,4):"网球鞋"}


def read(file):
    return json.loads(file.read_text("utf-8-sig"))


def check_body(path, expected, vertices=8302):
    binary = (path/"surface00.bin").read_bytes()
    if len(binary) != len(expected) or binary[vertices*24:] != expected[vertices*24:]:
        raise ValueError(f"1003 体型拓扑、UV 或权重有变化 {path.name}")
    a, b = (np.frombuffer(t,"<f4",vertices*6) for t in (binary,expected))
    if not np.allclose(a,b,atol=2.e-5,rtol=0):
        raise ValueError(f"1003 身体顶点或法线有变化 {path.name}")


def canonical_rig(data):
    # KK instantiates each A/B/C part separately. Their additional emblem
    # and cloth links can be identical transforms under the same ancestor.
    # Merge *only* proven equivalent rest transforms, preserving the map
    # from each original bone index in the baked vertex weights.
    unique = {}
    remap = []
    joints = []
    for i,current in enumerate(data["joints"]):
        name = current["name"]
        parent = current["parent"]
        if parent >= i or parent < -1:
            raise ValueError("父骨顺序无效 " + name)
        parent = -1 if parent == -1 else remap[parent]
        if name in unique:
            prev = joints[unique[name]]
            if prev["parent"] != parent or any(
                    not np.allclose([prev[op][a] for a in axes], [current[op][a] for a in axes],
                                    rtol=0, atol=2.e-6)
                    for op,axes in (("point","xyz"),("orientation","xyzw"))):
                raise ValueError("衣物内重名骨骼不等价 " + name)
        else:
            unique[name] = len(joints)
            joints.append(dict(current,parent=parent))
        remap.append(unique[name])
    compact = dict(data,joints=joints,count=len(joints),mount=remap[data["mount"]])
    return (*rig(compact)[:3], np.asarray(remap,dtype=np.int32))


class SharedRig:
    def __init__(self, path, *, body_vertices=8302):
        self.path = path
        self.body_vertices = body_vertices
        self.scale = read(path/"actor.json")["scale"]
        self.garment_scale = {}
        self.reference = (path/"surface00.bin").read_bytes()
        self.names, self.parents, self.points, _ = rig(read(path/"actor.json"))
        self.base_count = len(self.names)
        self.aliases = rig(read(path/"actor.json"))[3]
        self.entries = {}
        self.exported = {}
        self.coordinated = {}

    def add(self, path, *, donor=None):
        if path in self.entries:
            return self.entries[path]
        data, bind = read(path/"actor.json"), read(path/"binding.json")
        reference = self if donor is None else donor
        if (data["variant"] != "1003_09_h00" or data["meshes"][0]["vertices"] != reference.body_vertices or
                data["meshes"][0]["name"] != "o_body_a" or any(p["head"] for p in data["meshes"]) or
                len(bind["slots"])!=len(data["meshes"]) or bind["slots"].count(-1)!=1):
            raise ValueError("Unverified capture " + str(path))
        check_body(path, reference.reference, reference.body_vertices)
        names, parents, points, original = canonical_rig(data)
        if donor is not None:
            # Undo only the older exporter's uniform cast-height adjustment.
            # Every shared rest joint must then agree, including both arms
            # and legs. The donor body is never eligible for export.
            if not .8 < data["scale"] < 1.2 or data["scale"]!=donor.scale or self.scale!=1.:
                raise ValueError("无法核对扩展衣柜的身高比例")
            self.garment_scale[path] = self.scale / donor.scale
            points *= self.garment_scale[path]
        # Unity numbers the same native container by spawn order. Only the
        # exact root under KKCoordinates may change names between probes.
        # Parent and rest-space checks below still cover every joint.
        if (donor is not None and self.names[2]=="chaF_000" and names[2]=="chaF_001"
                and names[1]=="KKCoordinates" and parents[2]==1 and names[3]=="BodyTop"):
            names[2]=self.names[2]
        # Standard KK panels and independent implanted pleats must coexist.
        # Give the second branch distinct names and mirror solved turns in Godot.
        if "sp_skirt" in names:
            for i,n in enumerate(names):
                if n.startswith("Sp_Hi_MSkirt0_") and n in self.names[:self.base_count]:
                    names[i]=n.replace("Sp_Hi_", "Sp_Slot_",1)
                if n.startswith("cf_j_sk_"):
                    names[i]=self.aliases[n]
        if len(set(names)) != len(names):
            raise ValueError("Overlapping imported skirt chain")
        remap = []
        for i, name in enumerate(names):
            if name not in self.names:
                self.names.append(name)
                self.parents.append(None)
                self.points=np.vstack((self.points,points[i]))
            remap.append(self.names.index(name))
        for i,j in enumerate(remap):
            parent = -1 if parents[i]<0 else remap[parents[i]]
            if self.parents[j] is None:
                self.parents[j]=parent
            if self.parents[j]!=parent or np.linalg.norm(self.points[j]-points[i])>2.e-5:
                raise ValueError(f"同名骨骼的父节点或静止位置不同 {names[i]}")
        self.entries[path]=(data,bind,np.asarray(remap,dtype=np.int32)[original])
        return self.entries[path]

    def geometry_match(self, identity, package, key):
        # Two exports of the same KK outfit can differ by a few float ULPs
        # after removing the older actor's uniform scale. Permit that only
        # for positions and normals. Compare the UVs, topology, weights, dyes,
        # textures and every other attribute exactly.
        doc = copy.deepcopy(package.doc)
        buf = bytearray(package.bin)
        geometry = []
        visited = set()
        for mesh in doc["meshes"]:
            for primitive in mesh["primitives"]:
                for attr in ("POSITION","NORMAL"):
                    index = primitive["attributes"][attr]
                    if index in visited:
                        continue
                    visited.add(index)
                    acc = doc["accessors"][index]
                    acc.pop("min",None)
                    acc.pop("max",None)
                    view = doc["bufferViews"][acc["bufferView"]]
                    start = view.get("byteOffset",0)
                    end = start + view["byteLength"]
                    geometry.append(np.frombuffer(buf[start:end],"<f4"))
                    buf[start:end] = bytes(end-start)
        signature = (*identity,hashlib.sha256(buf).digest(),json.dumps(doc,sort_keys=True))
        group = self.coordinated.setdefault(signature,[])
        for other, previous in group:
            if all(np.allclose(a,b,atol=1.e-6,rtol=0) for a,b in zip(previous,geometry,strict=True)):
                return other
        group.append((key,geometry))
        return None

    def emit(self, directory, key, path, slot, origin=None):
        if slot<0 and path in self.garment_scale:
            raise ValueError("不能用衣物来源替换角色卡身体")
        factor = self.garment_scale.get(path,1.)
        record, binding, remap = self.entries[path]
        parts = [m for m,k in zip(record["meshes"],binding["slots"],strict=True) if k==slot]
        if not parts or (slot>=0 and not binding["active"] & (1<<slot)):
            raise ValueError(f"没有活动组件 {path.name} {slot}")
        item=copy.deepcopy(record)
        if slot in (-1,2):
            opened = binding["bodyOpen" if slot==-1 else "innerOpen"]
            if not opened:
                raise ValueError("缺少未遮罩贴图")
            item["materials"][parts[0]["surfaces"][0]]["colorMap"]=opened
        package = Package(path)
        package.skin(self.names,self.parents,self.points)
        stats = [package.mesh(m,item,None,remap=remap,base_layer=slot==-1,glove=slot==4,scale=factor) for m in parts]
        # Material keys in Unity change with the other garments on the donor.
        # Stabilize them for equality checks across a card and a loose archive.
        for index,material in enumerate(package.doc["materials"]):
            material["name"] = material["name"].rsplit("_",1)[0]+f"_{index:02d}"
        if origin:
            # A card coordinate can carry stricter coverage flags than the
            # generic CSV. Keep those flags when the same exact garment is
            # imported a second time from its archive.
            signature = (slot,origin["guid"],origin["category"],origin["id"],
                         hashlib.sha256(package.bin).digest(),
                         json.dumps(package.doc,sort_keys=True))
            if signature in self.exported:
                return {"alias": self.exported[signature]}
            if self.garment_scale:
                other = self.geometry_match(signature[:4],package,key)
                if other:
                    return {"alias": other}
            self.exported[signature] = key
        file = key + ".glb"
        receipt=package.write(directory/file)
        result=dict(file=file,sha256=receipt["sha256"],bytes=receipt["size"],
                    meshes=[m["name"] for m in stats],vertices=sum(m["vertices"] for m in stats),
                    triangles=sum(m["triangles"] for m in stats))
        if slot==-1:
            if self.body_vertices!=8302:
                result["lift"]=-min(m["minimum"][1] for m in stats)
            return result
        result.update(slot=slot, native=int(binding["ids"][slot]),
                      options=[7,8] if slot>=7 else [slot],fit=FIT.get(key,""))
        if slot in (0,1):
            if not result["fit"] and any(re.search(r"(skirt|pleat|hem|スカート)",m["name"],re.I) for m in stats):
                length=1.0-min(m["minimum"][1] for m in stats)
                result["fit"]="kk-school-0" if length<.34 else ("kk-winter" if length<.436 else "kk-casual")
        if slot>=7:
            lift=-min(m["minimum"][1] for m in stats)
            if abs(lift)>.11:
                raise ValueError(f"鞋底标高异常 {key} {lift}")
            result["lift"]=lift
        if slot==0:
            result.update(whole=binding["onePiece"],no_inner=binding["noInner"],split=binding["subparts"])
            result["cuffs"] = cuff_limits(parts,path,factor)
            if "uma_school_s_top" in result["meshes"] and any(j["name"]=="sp_skirt" for j in record["joints"]):
                result.update(whole=True,fit="kk-school01")
            for channel,k in (("body", -1),("inner",2)):
                if k not in binding["slots"]:
                    continue
                part=record["meshes"][binding["slots"].index(k)]
                material=record["materials"][part["surfaces"][0]]
                name=material["alphaMask"]
                if not name or material["alphaMode"]<=.5:
                    continue
                if material["maskST"] != dict(x=1.0,y=1.0,z=0.0,w=0.0):
                    raise ValueError("非标准遮罩 UV，需单独适配")
                src=path/name
                sha=digest(src)
                dest=directory/("mask-"+sha[:20]+".png")
                if not dest.exists():
                    save(dest,src.read_bytes())
                result[channel+"_mask"]=dict(file=dest.name,sha256=sha,
                    red=material["red"]>.5 or material["alphaMode"]<1.5,
                    green=material["green"]>.5 and material["alphaMode"]>=1.5)
        elif slot==1:
            result["covers_shorts"]=binding["coversShorts"]
        elif slot==2:
            result["no_shorts"]=binding["noShorts"]
        return result


def cuff_limits(parts,path,factor=1.):
    # Both sides are independent. Check the arm band, excluding the hem,
    # torso and single outlying points. Leave an overlap inside each cuff.
    offsets = []
    for m in parts:
        xyz = np.fromfile(path/m["file"],"<f4",count=m["vertices"]*3).reshape(-1,3)
        x,y,z = xyz.T * factor
        offsets.append((-x)[(y>1.165)&(y<1.34)&(abs(z)<.135)])
    points=np.concatenate(offsets)
    ends = []
    for sign in (-1,1):
        candidates = (sign*points)[sign*points>.30]
        length = 0. if len(candidates)<24 else float(np.percentile(candidates,98))
        ends.append(round(min(.53,max(0.,length-.022)),5))
    return ends


def seed_source(key, record, binding, slot):
    if key.startswith(("winter-","summer-")):
        return dict(guid="tracen-"+key.split("-")[0],library="wardrobe071",
                    category=200 if slot==0 else 106,id=92811001 if key.startswith("winter-") else 92511001)
    if key=="school01":
        return dict(guid="uma_school_s_modpack_kai",category=105,id=77302102,
                    coordinate="School01",author="JohnDoe")
    return dict(guid="stock",category=105+min(slot,7),id=binding["ids"][slot],
                coordinate=record["set"])


def check_revision(directory):
    catalog=read(directory/"catalog.json")
    if catalog.get("schema") != 1 or catalog.get("actor") != "1003_09_h00":
        raise ValueError("不是 1003 的分槽包")
    for row in [catalog["body"], *catalog["items"].values()]:
        for asset in [row]+[row[k] for k in ("body_mask","inner_mask") if k in row]:
            path=directory/asset["file"]
            if path.resolve().parent!=directory.resolve() or digest(path)!=asset["sha256"]:
                raise ValueError("本地部件损坏 " + path.name)
    return digest(directory/"catalog.json")[:16]


def build(work,dest,runs):
    dest.mkdir(parents=True,exist_ok=True)
    if dest.resolve()!=dest.absolute():
        raise ValueError("衣柜目录不得指向其他位置")
    # A complete revision only becomes visible after its files are verified.
    # Rebuilding an unchanged library reuses its content-addressed directory.
    with tempfile.TemporaryDirectory(dir=dest,prefix=".build-") as stage:
        directory=Path(stage)/"ready"
        directory.mkdir()
        assemble(work,directory,runs)
        revision=check_revision(directory)
        final=dest/revision
        if final.exists():
            if final.resolve()!=final or check_revision(final)!=revision or (
                    (directory/"catalog.json").read_bytes() != (final/"catalog.json").read_bytes()):
                raise ValueError("已有版本与本次输出不一致 " + revision)
        else:
            os.rename(directory,final)
        return revision


def source_rows(work,runs):
    if not runs or not all(re.fullmatch("[0-9a-f]{16}",v) for v in runs):
        raise ValueError("错误的采集批次")
    base=work/"Runs"/runs[0]
    sources={k:(base/n,slot,title,None) for k,n,slot,title in BASE}
    for run in runs[1:]:
        source=work/"Runs"/run
        request=read(source/"request.json")
        if request["batch"]!=run:
            raise ValueError("批次标识不符")
        for task in request["tasks"]:
            k=task["key"]
            if not re.fullmatch("item-[0-9a-f]{16}",k):
                raise ValueError("非标准衣物标识")
            origin=dict(task["source"],category=task["category"],id=task["original"])
            binding=read(source/k/"binding.json")
            lo=4*task["slot"]
            if "patterns" in binding:
                if binding["patterns"][lo:lo+4]!=[0]*4:
                    raise ValueError("单品保留了试穿坐标花纹 " + k)
                origin["colours"]="KK-default"
            title=task["name"].strip()
            if origin["guid"]=="stock":
                title=LABELS.get((task["category"],task["original"]),title)
            sources[k]=(source/k,task["slot"],title,origin)
    return sources


def assemble(work,directory,runs):
    sources=source_rows(work,runs)
    base=work/"Runs"/runs[0]
    rig_library=SharedRig(base/"default")
    for path,slot,_,_ in sources.values():
        rig_library.add(path)
    library={"schema":1,"actor":"1003_09_h00","slots":list(SLOTS),"bones":len(rig_library.names),
             "body":rig_library.emit(directory,"body",base/"default",-1),
             "items":{},"presets":[]}
    for key,(path,slot,title,source) in sources.items():
        record,binding,_=rig_library.entries[path]
        if source is None:
            source=seed_source(key,record,binding,slot)
        row=rig_library.emit(directory,key,path,slot,source)
        if "alias" in row:
            library["items"][row["alias"]].setdefault("sources",[]).append(source)
            print("相同来源与部件，保留原有穿搭规则",key,"->",row["alias"])
            continue
        row.update(label=title,source=source)
        library["items"][key]=row
    for label,top,bottom,shoes in PRESETS:
        picks=[top,bottom,"inner","liner","glove","tights","socks","indoor",shoes]
        hidden=(1<<4)|(1<<5)|((1<<6) if top=="dress" else 0)
        library["presets"].append(dict(label=label,items=picks,hidden=hidden,shoe=8))
    for i in range(9):
        if i not in {j for row in library["items"].values() for j in row["options"]}:
            raise ValueError("空插槽 " + SLOTS[i])
    save_json(directory/"catalog.json",library)
    print("1003:",len(library["items"]),"items,",len(library["slots"]),"slots,",
          library["bones"],"joints,",library["body"]["vertices"],"body vertices")

"""Produce independent Godot GLBs with one consistent named glTF skin."""
from array import array
import json
import math
import struct
import sys

from .card import digest, require
from .rig import StockMesh
from .eye_depth import iris_correction


class GLB:
    def __init__(self, rig, images, head=False):
        require(sys.byteorder=="little", "当前构建只支持小端序")
        self.rig,self.images,self.head = rig,images,head
        self.bin = bytearray()
        self.textures = {}
        self.stats = []
        self.arms = []
        self.eyes = {}
        self.doc = dict(asset=dict(version="2.0",generator="KK Wardrobe portable"),
                        scene=0,scenes=[dict(nodes=[])],nodes=[],meshes=[],materials=[],
                        accessors=[],bufferViews=[],textures=[],images=[])
        if not head:
            self.skeleton()

    def view(self, raw):
        self.bin.extend(b"\0"*(-len(self.bin)%4))
        index = len(self.doc["bufferViews"])
        self.doc["bufferViews"].append(dict(buffer=0,byteOffset=len(self.bin),byteLength=len(raw)))
        self.bin.extend(raw)
        return index

    def attr(self, data, kind, bounds=None):
        n = {"VEC3":3,"VEC2":2,"VEC4":4,"MAT4":16,"SCALAR":1}[kind]
        require(len(data)%n==0, "顶点数据不完整")
        desc = dict(bufferView=self.view(data.tobytes()),count=len(data)//n,type=kind,
                    componentType={"H":5123,"f":5126}[data.typecode])
        if bounds:
            desc.update(min=bounds[0],max=bounds[1])
        index = len(self.doc["accessors"])
        self.doc["accessors"].append(desc)
        return index

    def skeleton(self):
        rig = self.rig
        nodes = self.doc["nodes"]
        matrices = array("f")
        for i, (name, p, pos) in enumerate(zip(rig.names, rig.parents, rig.at, strict=True)):
            offset = pos if p<0 else [a-b for a,b in zip(pos,rig.at[p])]
            nodes.append(dict(name=name,translation=offset))
            x,y,z = pos
            matrices.extend((1,0,0,0, 0,1,0,0, 0,0,1,0, -x,-y,-z,1))
        for i,p in enumerate(rig.parents):
            if p<0:
                self.doc["scenes"][0]["nodes"].append(i)
            else:
                nodes[p].setdefault("children",[]).append(i)
        self.doc["skins"] = [dict(name="KKBody",joints=list(range(len(nodes))),skeleton=rig.parents.index(-1),
                                  inverseBindMatrices=self.attr(matrices,"MAT4"))]

    def texture_index(self,spec):
        image = self.images.get(spec)
        sha = digest(image)
        if sha not in self.textures:
            idx = len(self.textures)
            self.textures[sha] = idx
            self.doc["images"].append(dict(bufferView=self.view(image),mimeType="image/png"))
            self.doc["textures"].append(dict(source=idx))
        return self.textures[sha]

    def material(self, spec):
        ix = len(self.doc["materials"])
        material = dict(name="kk_%s_%02d"%(spec["name"],ix), doubleSided=spec["double"],
                        pbrMetallicRoughness=dict(metallicFactor=0.,roughnessFactor=1.,
                                                 baseColorTexture=dict(index=self.texture_index(spec))))
        if "gloss" in spec:
            material.update(emissiveTexture=dict(index=self.texture_index(spec["gloss"]),texCoord=1),
                            emissiveFactor=[1.,1.,1.])
        if "opacity" in spec:
            material["alphaMode"]="BLEND"
            material["pbrMetallicRoughness"]["baseColorFactor"]=[1.,1.,1.,spec["opacity"]]
        elif "cutoff" in spec:
            material.update(alphaMode="MASK",alphaCutoff=spec["cutoff"])
        self.doc["materials"].append(material)
        return ix

    def append(self, spec, slot):
        name = spec["name"]
        if "_mesh" in spec:
            mesh = spec["_mesh"]
        elif "stream" in spec:
            mesh = StockMesh(spec)
        else:
            src = spec.get("source","body" if slot<0 else "school")
            mesh = self.images.sources[src].mesh(spec["mesh"],spec["count"])
        xyz,normal,tex,joint,weight,colors = [array(k) for k in "fffHff"]
        for p,n,uv,bones,w in self.rig.skin(mesh,spec,self.head):
            xyz.extend(p)
            normal.extend(n)
            tex.extend(uv)
            if not self.head:
                joint.extend(bones)
                weight.extend(w)
                x,y,z = p
                if slot==-1:
                    upper = .838<y<1.282 and abs(x)<.185
                    lower = .681<y<.923
                    colors.extend((upper,lower,0.,1.))
                elif slot==4:
                    colors.extend((0.,0.,min(1.,max(0.,.5+.5*x)),1.))
                if slot==0 and 1.165<y<1.34 and abs(z)<.135:
                    self.arms.append(x)
        if self.head and name in ("cf_Ohitomi_L","cf_Ohitomi_R","cf_Ohitomi_L02","cf_Ohitomi_R02"):
            self.eyes[name]=(list(struct.iter_unpack("<3f",xyz)),mesh.faces)
        low = [min(xyz[k::3]) for k in range(3)]
        high = [max(xyz[k::3]) for k in range(3)]
        require(all(math.isfinite(x) and abs(x)<5. for x in [*low,*high]), "网格范围异常 " + name)
        attributes = dict(POSITION=self.attr(xyz,"VEC3",(low,high)),NORMAL=self.attr(normal,"VEC3"),
                          TEXCOORD_0=self.attr(tex,"VEC2"))
        if self.head and any("gloss" in mat for mat in spec["materials"]):
            extra=array("f",(v for xy in mesh.gloss_uvs() for v in xy))
            attributes["TEXCOORD_1"]=self.attr(extra,"VEC2")
        if not self.head:
            attributes.update(JOINTS_0=self.attr(joint,"VEC4"),WEIGHTS_0=self.attr(weight,"VEC4"))
            if colors:
                attributes["COLOR_0"] = self.attr(colors,"VEC4")
        prim = []
        used = set()
        triangles = 0
        for indices, mat in zip(mesh.faces,spec["materials"],strict=True):
            if not len(indices):
                continue
            require(max(indices)<mesh.count, "三角面索引越界 " + name)
            used.update(indices)
            triangles += len(indices)//3
            data = array("H",indices)
            data[1::3],data[2::3] = data[2::3],data[1::3]  # handedness
            prim.append(dict(attributes=attributes,indices=self.attr(data,"SCALAR"),
                             material=self.material(mat)))
        require(prim, "没有可用的网格 " + name)
        node = dict(name=name,mesh=len(self.doc["meshes"]))
        if not self.head:
            node["skin"] = 0
        self.doc["scenes"][0]["nodes"].append(len(self.doc["nodes"]))
        self.doc["meshes"].append(dict(name=name,primitives=prim))
        self.doc["nodes"].append(node)
        self.stats.append(dict(name=name,vertices=mesh.count,referenced=len(used),triangles=triangles,
                               minimum=low,maximum=high))

    def align_eyes(self, info):
        """Use posed vertex positions, including ABMX, before sealing the head."""
        for side in ("L","R"):
            white="cf_Ohitomi_"+side
            pupil=white+"02"
            distance=iris_correction(self.eyes.get(white),self.eyes.get(pupil))
            if not distance:
                continue
            index=next(i for i,m in enumerate(self.stats) if m["name"]==pupil)
            attributes=self.doc["meshes"][index]["primitives"][0]["attributes"]
            accessor=self.doc["accessors"][attributes["POSITION"]]
            start=self.doc["bufferViews"][accessor["bufferView"]]["byteOffset"]
            z=array("f",(p[2]+distance for p in self.eyes[pupil][0]))
            for i,value in enumerate(z):
                struct.pack_into("<f",self.bin,start+12*i+8,value)
            for key,bound,limit in (("min","minimum",min),("max","maximum",max)):
                accessor[key][2]=self.stats[index][bound][2]=limit(z)
            info.setdefault("iris_depth_m",{})[side]=distance
        if info.get("iris_depth_m"):
            info.setdefault("approximations",[]).append("已按眼白表面校正被遮挡的虹膜深度")

    def cuffs(self):
        lengths = []
        for sign in (-1,1):
            values = sorted(x*sign for x in self.arms if x*sign>.30)
            limit = 0.
            if len(values)>=24:
                t = .98*(len(values)-1)
                j = int(t)
                limit = values[j]+(values[j+1]-values[j])*(t-j)
            lengths.append(round(min(.53,max(0.,limit-.022)),5))
        return lengths

    def write(self, path):
        self.bin.extend(b"\0"*(-len(self.bin)%4))
        self.doc["buffers"] = [dict(byteLength=len(self.bin))]
        info = json.dumps(self.doc,separators=(",",":"),allow_nan=False).encode()
        info += b" "*(-len(info)%4)
        raw = (struct.pack("<4sIII4s",b"glTF",2,28+len(info)+len(self.bin),len(info),b"JSON")+info+
               struct.pack("<I4s",len(self.bin),b"BIN\0")+self.bin)
        path.write_bytes(raw)
        return dict(file=path.name,bytes=len(raw),sha256=digest(raw),
                    meshes=[m["name"] for m in self.stats],vertices=sum(m["vertices"] for m in self.stats),
                    referenced=sum(m["referenced"] for m in self.stats),
                    triangles=sum(m["triangles"] for m in self.stats))

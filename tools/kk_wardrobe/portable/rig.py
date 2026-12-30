"""Apply local KK body curves, then skin the user's actual assets."""
import math
import struct

from .card import require

IDENTITY = (1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.,0.)


def multiply(a, b):
    result = []
    for i in range(0,12,4):
        x, y, z, w = a[i:i+4]
        result.extend((x*b[0]+y*b[4]+z*b[8], x*b[1]+y*b[5]+z*b[9],
                       x*b[2]+y*b[6]+z*b[10], x*b[3]+y*b[7]+z*b[11]+w))
    return tuple(result)


def matrix(local):
    px,py,pz,x,y,z,w,sx,sy,sz = local
    q = 2.0/(x*x+y*y+z*z+w*w)
    return ((1-q*(y*y+z*z))*sx, q*(x*y-z*w)*sy, q*(x*z+y*w)*sz, px,
            q*(x*y+z*w)*sx, (1-q*(x*x+z*z))*sy, q*(y*z-x*w)*sz, py,
            q*(x*z-y*w)*sx, q*(y*z+x*w)*sy, (1-q*(x*x+y*y))*sz, pz)


class Rig:
    def __init__(self, skeleton, values, school, info=None):
        from .shape import solve
        self.normal_world = []
        self.world = solve(skeleton, values, info, self.normal_world)
        self.mount = self.world[skeleton["head"]]
        self.normal_mount = self.normal_world[skeleton["head"]] if self.normal_world else None
        layout = skeleton["full" if school else "standard"]
        self.names = layout["names"]
        self.parents = layout["parents"]
        self.remap = {j: i for i, j in enumerate(layout["ids"]) if j>=0}
        self.at = []
        for index in layout["ids"]:
            x,y,z = self.world[index][3::4]
            self.at.append((-x,y,z))
        for side in ("L", "R"):
            w = self.at[self.names.index("Wrist_"+side)]
            k = self.at[self.names.index("Middle_01_"+side)]
            self.at[self.names.index("Hand_Attach_"+side)] = tuple(u+.86*(v-u) for u,v in zip(w,k))
        self.pivot = self.at[self.names.index("cf_s_head")]
        self.span = self.at[self.names.index("Head")][1]-self.at[self.names.index("Ankle_L")][1]

    def prepare(self, mesh, spec, head, directions=False):
        skeleton = self.normal_world if directions else self.world
        if "attach" in spec:
            index = spec["attach"]
            parent = skeleton[index]
            world = [multiply(parent,m) for m in spec["relative"]]
            ids = [self.remap[index]]*len(world)
        elif head:
            mount = list(self.normal_mount if directions else self.mount)
            for i,distance in zip((3,7,11),spec.get("offset",(0.,0.,0.))):
                mount[i] += distance
            world = [multiply(mount, row) for row in spec["relative"]]
            ids = [0]*len(world)
        else:
            world = [skeleton[i] for i in spec["bones"]]
            ids = [self.remap[i] for i in spec["bones"]]
        require(len(mesh.bind) == len(world), "网格骨骼数与配置不符")
        skin=[multiply(w, b) for w,b in zip(world, mesh.bind)]
        if "rigid_pose" in spec:
            # A rigid section of an accessory can share a Mesh with a
            # weighted one. Its unweighted vertices stay in renderer space.
            skin.append(multiply(parent if "attach" in spec else mount,spec["rigid_pose"]))
            ids.append(ids[0])
        return skin,ids

    def skin(self, mesh, spec, head):
        mats, mapping = self.prepare(mesh,spec,head)
        normals=mats
        if "normal_pose" in spec or self.normal_world:
            axes={**spec,"relative":spec["normal_pose"]} if "normal_pose" in spec else spec
            normals,_=self.prepare(mesh,axes,head,bool(self.normal_world))
        dx,dy,dz = self.pivot if head else (0.,0.,0.)
        repaired=None
        for vertex,(point, normal, uv, indices, weights) in enumerate(mesh.points()):
            x,y,z = point
            nx,ny,nz = normal
            px=py=pz=mx=my=mz=0.
            joints = [0,0,0,0]
            if "rigid_pose" in spec and not any(weights):
                indices=(len(mesh.bind),0,0,0)
                weights=(1.,0.,0.,0.)
            elif "rigid_pose" in spec:
                require(all(0<=j<len(mesh.bind) for j,v in zip(indices,weights) if v),
                        "骨骼编号越界 "+spec["name"])
            # Some KK exporters retain signed residuals on seam vertices.
            # Apply the signed source skin at rest, then project the runtime
            # influences onto nonnegative, unit-sum glTF weights.
            require(all(math.isfinite(v) for v in weights) and
                    sum(-x for x in weights if x<0)<=.10 and abs(sum(weights)-1.)<.005 and
                    all(0<=idx<len(mats) for idx,v in zip(indices,weights) if v),
                    "MOD 中的骨骼权重不合法 "+spec["name"])
            for j, (index, factor) in enumerate(zip(indices,weights)):
                if not factor:
                    continue
                a,b,c,d,e,f,g,h,i,k,l,m = mats[index]
                if factor > 0:
                    joints[j] = mapping[index]
                px += factor*(a*x+b*y+c*z+d)
                py += factor*(e*x+f*y+g*z+h)
                pz += factor*(i*x+k*y+l*z+m)
                if normals is not mats:
                    a,b,c,_,e,f,g,_,i,k,l,_=normals[index]
                mx += factor*(a*nx+b*ny+c*nz)
                my += factor*(e*nx+f*ny+g*nz)
                mz += factor*(i*nx+k*ny+l*nz)
            length = math.sqrt(mx*mx+my*my+mz*mz)
            if length<=1.e-8:
                if repaired is None:
                    repaired=surface_normals(mesh)
                nx,ny,nz=repaired[vertex]
                mx=my=mz=0.
                for index,factor in zip(indices,weights):
                    if factor:
                        a,b,c,_,e,f,g,_,i,k,l,_=normals[index]
                        mx+=factor*(a*nx+b*ny+c*nz)
                        my+=factor*(e*nx+f*ny+g*nz)
                        mz+=factor*(i*nx+k*ny+l*nz)
                length=math.sqrt(mx*mx+my*my+mz*mz)
            require(length > 1.e-8 and math.isfinite(length), "无效顶点法线 "+spec["name"])
            norm = sum(max(0.,w) for w in weights)
            yield ((-px-dx,py-dy,pz-dz), (-mx/length,my/length,mz/length),
                   (uv[0],1.-uv[1]), joints, tuple(max(0.,w)/norm for w in weights))


def surface_normals(mesh):
    """Recover zero normals from the original triangles, before posing."""
    vertices=[(p,n) for p,n,*_ in mesh.points()]
    total=[[0.,0.,0.] for _ in vertices]
    first={}
    for part in mesh.faces:
        for idx in range(0,len(part),3):
            i,j,k=part[idx:idx+3]
            a,b,c=(vertices[x][0] for x in (i,j,k))
            u,v,w=(h-g for h,g in zip(b,a))
            x,y,z=(h-g for h,g in zip(c,a))
            face=(v*z-w*y,w*x-u*z,u*y-v*x)
            if sum(q*q for q in face)<1e-26:
                continue
            orientation=sum(sum(t*d for t,d in zip(face,vertices[key][1])) for key in (i,j,k))
            if orientation<0:
                face=tuple(-q for q in face)
            for key in (i,j,k):
                first.setdefault(key,face)
                for axis in range(3):
                    total[key][axis]+=face[axis]
    output=[]
    for idx,row in enumerate(total):
        if math.hypot(*row)<1e-12:
            # Unreferenced or degenerate points cannot affect rasterization.
            row=first.get(idx,(0.,1.,0.))
        size=math.hypot(*row)
        output.append(tuple(x/size for x in row))
    return output


class StockMesh:
    """Unposed stock garments use the same skinning code as a zipmod."""
    def __init__(self, spec):
        self.count = spec["count"]
        self.bind = spec["bind"]
        self.faces = [memoryview(chunk).cast("H") for chunk in spec["faces"]]
        self.packed = spec["stream"]
        require(len(self.packed) == self.count*56, "共用服装顶点流损坏")

    def points(self):
        for row in struct.iter_unpack("<8f4H4f", self.packed):
            yield row[:3],row[3:6],row[6:8],row[8:12],row[12:]

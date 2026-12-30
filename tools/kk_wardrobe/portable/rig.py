"""Apply measured KK local shape curves, then skin the user's actual assets."""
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


def evaluate(skeleton, values):
    reference = skeleton["defaults"]
    require(len(reference) == len(values) == 44, "需要 44 项原卡体型")
    if reference == values:
        return skeleton["world"]
    local = [row.copy() for row in skeleton["local"]]
    steps = skeleton["steps"]
    for i, (value, base) in enumerate(zip(values, reference)):
        if value == base:
            continue
        t = value*steps
        j = min(steps-1, int(t))
        alpha = t-j
        for bone, col, samples in skeleton["curves"][i]:
            diff = samples[j]*(1.-alpha) + samples[j+1]*alpha
            if col >= 7:
                local[bone][col] *= 1. + diff/skeleton["local"][bone][col]
            else:
                local[bone][col] += diff
    world = []
    for transform, parent in zip(local, skeleton["parents"]):
        world.append(multiply(IDENTITY if parent < 0 else world[parent], matrix(transform)))
    return world


class Rig:
    def __init__(self, skeleton, values, school):
        self.world = evaluate(skeleton, values)
        self.adjusted = skeleton["defaults"] != values
        self.mount = self.world[skeleton["head"]]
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

    def prepare(self, mesh, spec, head):
        if head:
            mount = list(self.mount)
            for i,distance in zip((3,7,11),spec.get("offset",(0.,0.,0.))):
                mount[i] += distance
            world = [multiply(mount, row) for row in spec["relative"]]
            ids = [0]*len(world)
        else:
            world = [self.world[i] for i in spec["bones"]]
            ids = [self.remap[i] for i in spec["bones"]]
        require(len(mesh.bind) == len(world), "网格骨骼数与配置不符")
        return [multiply(w, b) for w,b in zip(world, mesh.bind)], ids

    def skin(self, mesh, spec, head):
        mats, mapping = self.prepare(mesh,spec,head)
        dx,dy,dz = self.pivot if head else (0.,0.,0.)
        for point, normal, uv, indices, weights in mesh.points():
            x,y,z = point
            nx,ny,nz = normal
            px=py=pz=mx=my=mz=0.
            joints = [0,0,0,0]
            # The school mod has two tiny negative residual influences. Match
            # native rest geometry first, then normalize nonnegative glTF weights.
            require(min(weights)>=-.001 and abs(sum(weights)-1.)<.0002,
                    "MOD 中的骨骼权重不合法")
            for j, (index, factor) in enumerate(zip(indices,weights)):
                if not factor:
                    continue
                a,b,c,d,e,f,g,h,i,k,l,m = mats[index]
                if factor > 0:
                    joints[j] = mapping[index]
                px += factor*(a*x+b*y+c*z+d)
                py += factor*(e*x+f*y+g*z+h)
                pz += factor*(i*x+k*y+l*z+m)
                mx += factor*(a*nx+b*ny+c*nz)
                my += factor*(e*nx+f*ny+g*nz)
                mz += factor*(i*nx+k*ny+l*nz)
            length = math.sqrt(mx*mx+my*my+mz*mz)
            require(length > 1.e-8 and math.isfinite(length), "无效顶点法线")
            norm = sum(max(0.,w) for w in weights)
            yield ((-px-dx,py-dy,pz-dz), (-mx/length,my/length,mz/length),
                   (uv[0],1.-uv[1]), joints, tuple(max(0.,w)/norm for w in weights))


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

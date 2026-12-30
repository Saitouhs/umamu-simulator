"""Read the author's little-endian skeleton and renderer measurements."""
import io
import struct

import numpy as np


class Record:
    def __init__(self, raw):
        self.f = io.BytesIO(raw)

    def integer(self):
        return struct.unpack("<i",self.f.read(4))[0]

    def word(self):
        # BinaryWriter strings carry a 7-bit byte count.
        n = self.f.read(1)[0]
        if n&128:
            n = (n&127)+(self.f.read(1)[0]<<7)
        if n>16384:
            raise ValueError("Bone name too long")
        return self.f.read(n).decode("utf8")

    def floats(self, count):
        return np.frombuffer(self.f.read(count*4),"<f4",count=count)

    def finish(self):
        if self.f.read(1):
            raise ValueError("Unexpected trailing measurements")


def sample(path):
    data = Record(path.read_bytes())
    size = data.integer()
    bones,parents,world,local = [],[],[],[]
    for _ in range(size):
        bones.append(data.word())
        parents.append(data.integer())
        world.append(data.floats(12))
        local.append(data.floats(10))
    steps = data.integer()
    default,driven = [],[]
    for _ in range(44):
        default.append(float(data.floats(1)[0]))
        driven.append(data.floats((steps+2)*size*10).reshape(steps+2,size,10))
    data.finish()
    return bones,parents,np.array(world),np.array(local),np.array(driven),default,steps


def parse(raw):
    data = Record(raw)
    name = data.word()
    bones = [(data.word(),data.floats(12).reshape(3,4)) for _ in range(data.integer())]
    bind = [data.floats(12).reshape(3,4) for _ in range(data.integer())]
    shapes = [(data.word(),data.floats(1)[0]) for _ in range(data.integer())]
    n = data.integer()
    xyz = data.floats(n*3).reshape(n,3)
    normals = data.floats(n*3).reshape(n,3)
    uv = data.floats(n*2).reshape(n,2)
    skin = data.floats(n*8).reshape(n,8)
    data.finish()
    return (name, [k for k,_ in bones], np.array([v for _,v in bones]), np.array(bind),
            shapes,xyz,normals,uv,skin[:,:4].view("<i4"),skin[:,4:])

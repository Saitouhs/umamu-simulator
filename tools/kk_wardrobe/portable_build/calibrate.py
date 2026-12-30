"""Measure the device's RGB565 interpolation and material transfer functions.

The tables contain endpoint-pair and selector -> channel values. They have no
UVs, locations, block order, indices or texture pixels. The portable reader
must still decode every block in the corresponding source zipmod.
"""
from zipfile import ZipFile

import numpy as np
from PIL import Image

from portable.assets import Archive
from portable.card import digest


def table(archive, name, mapped):
    w,h,fmt,data = archive.image(name)
    assert fmt in (10,12)
    stride = 16 if fmt==12 else 8
    blocks = np.frombuffer(data, np.uint8, w*h//16*stride).reshape(h//4,w//4,stride)
    rgb = blocks[:,:,-8:].copy()
    a,b = rgb[:,:,:4].view("<u2").transpose(2,0,1)
    selectors = (rgb[:,:,4:].view("<u4") >> (np.arange(16,dtype=np.uint32)*2)) & 3
    expected = np.asarray(Image.open(mapped).convert("RGBA"))[::-1]
    assert expected.shape==(h,w,4) and np.all(expected[:,:,3]==255)
    reference = expected.reshape(h//4,4,w//4,4,4).transpose(0,2,1,3,4).reshape(h//4,w//4,16,4)
    output = []
    for j,bits,shift in ((0,5,11),(1,6,5),(2,5,0)):
        n = 1<<bits
        left,right = (a>>shift)&(n-1),(b>>shift)&(n-1)
        code = ((left*n+right)*4)[:,:,None]+selectors
        values = np.zeros(4*n*n,dtype=np.uint8)
        np.maximum.at(values,code,reference[:,:,:,j])
        assert np.array_equal(values[code],reference[:,:,:,j]), (j,name)
        output.append(values.tobytes())
    return output


def calibrate(path, source, school, release):
    assert digest(path.read_bytes())==release["sha256"]
    with ZipFile(path) as z:
        outer = Archive(z.read(school["entry"]))
        masks = Archive(z.read(school["masks"]))
    return {
        "school_s_body":table(outer,"school_s_body",source/"base05.png"),
        "uma_school_s_bodymask_kai":table(masks,"uma_school_s_bodymask_kai",source/"tex001.png"),
        "uma_school_s_bramask_kai":table(masks,"uma_school_s_bramask_kai",source/"tex003.png"),
    }

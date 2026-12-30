"""Decode bounded PNGs in memory with the Windows system PNG decoder.

Use this for loose Sideloader textures and embedded overlays. Never execute a
plugin, instantiate third-party image filters, or expand files to disk.
"""
import ctypes as ct
from contextlib import ExitStack
import struct
import sys
import zlib

from .card import Invalid, require
from .paint import P, U, I, _call, fit_texture, valid_source


def header(data,label="PNG"):
    require(len(data)>=45 and data[:8]==b"\x89PNG\r\n\x1a\n","贴图不是 PNG")
    require(data[8:16]==b"\x00\x00\x00\rIHDR","PNG 贴图头部无效")
    w,h=struct.unpack_from(">II",data,16)
    require(valid_source(w,h) and len(data)<=96<<20,f"PNG 贴图过大 · {label} · {w}×{h}")
    pos=8
    for _ in range(16384):
        require(pos+12<=len(data),"PNG 贴图不完整")
        n=struct.unpack_from(">I",data,pos)[0]
        end=pos+n+8
        require(end+4<=len(data) and
                zlib.crc32(memoryview(data)[pos+4:end])==struct.unpack_from(">I",data,end)[0],
                "PNG 贴图校验错误")
        if data[pos+4:pos+8]==b"IEND":
            require(n==0,"PNG 结束标记有误")
            return w,h
        pos=end+4
    raise Invalid("PNG 分块过多")


def _ok(hr):
    if hr<0:
        raise Invalid("Windows 不能解码此 PNG (0x%08X)"%(hr & 0xffffffff))


def decode(data,*,painter=None,label="PNG",notes=None):
    w,h=header(data,label)
    require(sys.platform=="win32","PNG 贴图需要 Windows 图像组件")
    ole=ct.WinDLL("ole32")
    sh=ct.WinDLL("shlwapi")
    wic=ct.WinDLL("windowscodecs")
    png_decoder=struct.pack("<IHH8s",0x389ea17b,0x5078,0x4cde,bytes.fromhex("b6ef25c15175c751"))
    decoder_iid=struct.pack("<IHH8s",0x9edde9e7,0x8dee,0x47ea,bytes.fromhex("99dfe6faf2ed44bf"))
    rgba=struct.pack("<IHH8s",0xf5c7ad2d,0x6a8d,0x43dd,bytes.fromhex("a7a8a29935261ae9"))
    with ExitStack() as scope:
        hr=ole.CoInitializeEx(None,0)
        if hr>=0:
            scope.callback(ole.CoUninitialize)
        elif hr & 0xffffffff!=0x80010106:  # COM may already be initialized in STA.
            _ok(hr)
        def own(obj):
            require(obj.value,"PNG 解码器未返回图像")
            scope.callback(_call,obj,2,U,())
            return obj
        memory=sh.SHCreateMemStream
        memory.argtypes=[ct.c_char_p,U]
        memory.restype=P
        stream=own(P(memory(data,len(data))))
        decoder=P()
        _ok(ole.CoCreateInstance(png_decoder,None,1,decoder_iid,ct.byref(decoder)))
        _ok(_call(own(decoder),4,I,(P,U),stream,0))
        frame=P()
        _ok(_call(decoder,13,I,(U,P),0,ct.byref(frame)))
        source=P()
        _ok(wic.WICConvertBitmapSource(rgba,own(frame),ct.byref(source)))
        width,height=U(),U()
        _ok(_call(own(source),3,I,(P,P),ct.byref(width),ct.byref(height)))
        require((width.value,height.value)==(w,h),"PNG 贴图尺寸不匹配")
        stride=4*w
        arr=(ct.c_ubyte*(stride*h))()
        _ok(_call(source,7,I,(P,U,U,P),None,stride,len(arr),arr))
        data=memoryview(arr).cast("B")
        bottom_up=b"".join(data[y*stride:(y+1)*stride] for y in range(h-1,-1,-1))
        return fit_texture((w,h,4,True,bottom_up),painter,f"{label} · {w}×{h} PNG",notes)

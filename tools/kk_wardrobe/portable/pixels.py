"""Decode the selected zipmod's sRGB maps, linear coverage maps and KK eye curve."""
import struct
import zlib

from .card import require


def chunk(tag, data):
    return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(data,zlib.crc32(tag)))


def png(width, height, data, channels, *, bottom_up=True, palette=None):
    stride = width*channels
    require(len(data)==stride*height, "贴图像素长度无效")
    rows = range(height-1,-1,-1) if bottom_up else range(height)
    raw = memoryview(data)
    buf = bytearray()
    # Keep exact scanlines. Large maps are quicker to encode with a short search.
    encoder = zlib.compressobj(1 if len(raw) >= 128*1024 else 6)
    for y in rows:
        buf.extend(encoder.compress(b"\0"+raw[y*stride:(y+1)*stride]))
    buf.extend(encoder.flush())
    hdr = struct.pack(">IIBBBBB",width,height,8,{1:3,3:2,4:6}[channels],0,0,0)
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",hdr)+(chunk(b"PLTE",palette) if palette else b"")
            +chunk(b"IDAT",buf)+chunk(b"IEND",b""))


def linear(x):
    return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4


def gamma(x):
    return 12.92*x if x<=.0031308 else 1.055*x**(1/2.4)-.055


def lookup(name):
    table = bytearray()
    for i in range(256):
        v = linear(i/255.)
        if name=="eye":
            v = v**1.52
        elif name in ("skin","fabric"):
            v += (linear(v)-v)*(.36 if name=="skin" else .88)
        table.append(round(255*gamma(v)))
    return bytes(table)


def surface(w,h,pixels,mode):
    if mode in ("eye","fabric","skin"):
        table = lookup(mode)
        for i in range(3):
            pixels[i::4] = pixels[i::4].translate(table)
    elif mode=="rgb":
        pixels[3::4] = b"\xff"*(w*h)
    else:
        require(mode=="mask","无效的纹理转换模式")
    return png(w,h,pixels,4)


def texture(book, texture_name, mode, painter):
    image = book.image(texture_name,with_space=True)
    w,h,fmt,srgb,data = image
    n = w*h
    if fmt==3:
        require(mode=="rgb" and len(data)>=n*3, "发色贴图格式有误")
        return png(w,h,data[:n*3],3)
    if fmt==4:
        pixels = bytearray(data[:n*4])
    elif fmt in (10,12,25):
        pixels = painter.render(image,output_srgb=srgb if mode=="mask" else True)
    else:
        raise ValueError("不支持的纹理格式 " + str(fmt))
    require(len(pixels)==n*4, "纹理解码不完整")
    return surface(w,h,pixels,mode)


def color(value):
    require(len(value)==4 and all(0<=v<=1 for v in value), "不支持超限材质颜色")
    return [linear(x) for x in value[:3]]+[value[3]]


def skin_image(db,info,body,painter):
    # The adapter supplies its main body tint in linear space. Additional
    # tints, like clothing dyes, are Unity color properties in sRGB.
    require(body["skinId"]==0 and not body["sunburnId"] and not any(body["paintId"]),
            "暂不支持该皮肤样式、晒痕或身体彩绘")
    main,mask = db["skin"]
    colors = [info["skin"],color(body["skinSubColor"]),color(body["nailColor"])]
    pixels = painter.render(main,mask=mask,operation=2,colors=colors)
    info["skin_method"] = "local-kk-material"
    return surface(*main[:2],pixels,"skin")


class Images:
    def __init__(self, db, info, sources, body, painter):
        self.db, self.info, self.sources = db, info, sources
        self.body, self.painter = body,painter
        self.cache = {}

    def get(self, desc):
        if "stock" in desc:
            return self.db["stock"][desc["stock"]]
        name, field = desc.get("input","mask"), desc.get("texture","")
        key = (name,field,desc.get("curve","mask"))
        if key not in self.cache:
            self.cache[key] = (skin_image(self.db,self.info,self.body,self.painter) if name=="skin" else
                               texture(self.sources[name],field,key[2],self.painter))
        return self.cache[key]

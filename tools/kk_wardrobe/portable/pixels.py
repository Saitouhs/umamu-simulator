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
    encoder = zlib.compressobj(6)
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
        table.append(round(255*gamma(v)))
    return bytes(table)


def blocks(w,h,fmt,data,tables):
    # Both calibrated School01 coverage masks use R/G. All three mapped
    # surfaces are opaque in the alpha channel. DXT5 alpha is not used.
    stride = 8 if fmt==10 else 16
    require(w%4==h%4==0 and len(data)>=w*h//16*stride, "校服压缩贴图数据不完整")
    red, green, blue = tables
    cache = {}
    colors = {}
    pixels = bytearray()
    read = struct.Struct("<HHI").unpack
    offset = stride-8
    for line in range(0,h,4):
        rows = (bytearray(),bytearray(),bytearray(),bytearray())
        for col in range(0,w,4):
            code = bytes(data[offset:offset+8])
            offset += stride
            block = cache.get(code)
            if block is None:
                a,b,selectors = read(code)
                key = a*65536+b
                palette = colors.get(key)
                if palette is None:
                    r = ((a>>11)*32+(b>>11))*4
                    g = (((a>>5)&63)*64+((b>>5)&63))*4
                    u = ((a&31)*32+(b&31))*4
                    palette = tuple(bytes((red[r+j],green[g+j],blue[u+j],255)) for j in range(4))
                    colors[key] = palette
                raw = b"".join(palette[(selectors>>n)&3] for n in range(0,32,2))
                block = raw[:16],raw[16:32],raw[32:48],raw[48:64]
                cache[code] = block
            rows[0].extend(block[0])
            rows[1].extend(block[1])
            rows[2].extend(block[2])
            rows[3].extend(block[3])
        pixels.extend(b"".join(rows))
    return pixels


def texture(book, texture_name, mode, tables):
    w,h,fmt,data = book.image(texture_name)
    n = w*h
    if fmt==3:
        require(mode=="rgb" and len(data)>=n*3, "发色贴图格式有误")
        return png(w,h,data[:n*3],3)
    if fmt==4:
        pixels = bytearray(data[:n*4])
    elif fmt in (10,12):
        require(texture_name in tables and mode in ("mask","fabric"), "缺少该 MOD 的颜色校准")
        return png(w,h,blocks(w,h,fmt,data,tables[texture_name]),4)
    else:
        raise ValueError("不支持的纹理格式 " + str(fmt))
    require(len(pixels)==n*4, "纹理解码不完整")
    if mode=="eye":
        table = lookup(mode)
        for i in range(3):
            pixels[i::4] = pixels[i::4].translate(table)
    elif mode=="rgb":
        pixels[3::4] = b"\xff"*n
    else:
        require(mode=="mask", "无效的纹理转换模式")
    return png(w,h,pixels,4)


def skin_image(db,info):
    # Both native ramps share KK's default skin style. Match calibrated swatches
    # exactly and apply the card's RGB delta in linear space for nearby colors.
    color = info["skin"]
    swatch = min(db["swatches"], key=lambda r:sum((x-y)**2 for x,y in zip(color,r["skin"])))
    palette = swatch["palette"]
    if swatch["skin"] != color:
        shifted = bytearray()
        for i, value in enumerate(palette):
            component = i%3
            ratio = color[component]/max(1.e-6,swatch["skin"][component])
            shifted.append(round(255*gamma(min(1., linear(value/255.)*ratio))))
        palette = bytes(shifted)
    info["skin_calibrated"] = swatch["skin"]==color
    return png(swatch["width"],swatch["height"],swatch["grain"],1,bottom_up=False,palette=palette)


class Images:
    def __init__(self, db, info, sources):
        self.db, self.info, self.sources = db, info, sources
        self.cache = {}

    def get(self, desc):
        if "stock" in desc:
            return self.db["stock"][desc["stock"]]
        name, field = desc.get("input","mask"), desc.get("texture","")
        key = (name,field,desc.get("curve","mask"))
        if key not in self.cache:
            self.cache[key] = (skin_image(self.db,self.info) if name=="skin" else
                               texture(self.sources[name],field,key[2],self.db["rgb565"]))
        return self.cache[key]

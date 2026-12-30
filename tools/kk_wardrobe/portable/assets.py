"""Small read-only UnityFS reader for KK's 5.6 files (serialized version 17).

Read resource tables, mesh, texture and prefab records without loading Unity. We never instantiate scripts, run a
game, resolve a path from a bundle or extract a zip member to the filesystem.
"""
import struct

from lz4.block import decompress

from .card import Invalid, require


class Stream:
    def __init__(self, data):
        self.buf = memoryview(data)
        self.p = 0

    def take(self, n):
        start = self.p
        self.p += n
        require(0 <= n and self.p <= len(self.buf), "MOD 数据块被截断")
        return self.buf[start:self.p]

    def read(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))

    def u(self):
        return self.read("<I")[0]

    def align(self):
        self.take(-self.p % 4)

    def string(self):
        n = self.u()
        require(n <= 16384, "MOD 字符串过长")
        value = bytes(self.take(n)).decode("utf8")
        self.align()
        return value

    def terminated(self):
        end = bytes(self.buf[self.p:self.p+256]).find(b"\0")
        require(end >= 0, "UnityFS 标识损坏")
        return bytes(self.take(end + 1))[:-1]

    def array(self, width, limit=4000000):
        count = self.u()
        require(count <= limit, "MOD 数组超出范围")
        return self.take(count * width)


def _expand(src, size, flags, limit=128 << 20):
    method = flags & 63
    require(method in (0, 2, 3) and 0 < size <= limit, "仅支持 KK 原始或 LZ4 资源")
    if not method:
        require(len(src) == size, "UnityFS 数据长度不符")
        return src
    result = decompress(src, uncompressed_size=size)
    require(len(result) == size, "UnityFS 解压长度不符")
    return result


def unpack_bundle(raw, limit=128 << 20):
    file = Stream(raw)
    require(file.terminated() == b"UnityFS" and file.read(">I")[0] == 6, "需要 KK UnityFS 6 资源")
    file.terminated()
    require(file.terminated().startswith(b"5.6."), "目前支持 KK Unity 5.6 格式")
    length, packed, size, flags = file.read(">QIII")
    require(length == len(raw) and flags & 0x40 and not flags & 0x80 and size <= 1 << 20,
            "不支持的 UnityFS 资源布局")
    table = Stream(_expand(file.take(packed), size, flags))
    table.take(16)
    count = table.read(">I")[0]
    require(1 <= count <= 4096, "UnityFS 数据段数量有误")
    blocks = [table.read(">IIH") for _ in range(count)]
    total = sum(row[0] for row in blocks)
    require(total <= limit and table.read(">I")[0] == 1, "需要单个符合大小限制的 KK 资源")
    offset, size, _ = table.read(">QQI")
    require(table.terminated().startswith(b"CAB-") and offset == 0 and size == total,
            "不支持的外部资源引用")
    if all(not (code & 63) and n == length for length,n,code in blocks):
        chunks = [file.take(total)]
    else:
        chunks = [_expand(file.take(n), length, code, limit) for length, n, code in blocks]
    require(file.p == len(raw), "UnityFS 尾部长度不符")
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


class Archive:
    MESH = 43
    IMAGE = 28

    def __init__(self, raw, *, local=False):
        self.data = unpack_bundle(raw, (768 if local else 128) << 20)
        f = Stream(self.data)
        _, length, version, base = f.read(">IIII")
        require(version == 17 and length == len(self.data) and f.take(4)[0] == 0,
                "资源不是 KK 使用的小端序 Unity 5.6 文件")
        f.terminated()
        _, tree = f.read("<iB")
        types = []
        count = f.u()
        require(count <= 2048, "无效资源类型数量")
        for _ in range(count):
            cls, _, _ = f.read("<iBh")
            types.append(cls)
            f.take(32 if cls == 114 else 16)
            if tree:
                nodes, names = f.read("<II")
                f.take(nodes*24 + names)
        objects = f.u()
        require(objects <= 200000, "资源对象过多")
        self.index = {}
        self.records = {}
        self.groups = {}
        for _ in range(objects):
            f.align()
            path_id, pos, n, kind = f.read("<qIII")
            require(kind < len(types) and base + pos + n <= length, "Unity 对象越界")
            cls = types[kind]
            if cls in (1,4,21,28,43,49,114,137):
                self.records[path_id] = (cls,base+pos,n)
                self.groups.setdefault(cls,[]).append(path_id)
            if cls in (self.MESH, self.IMAGE):
                view = f.buf[base+pos:base+pos+n]
                name = Stream(view).string()
                self.index.setdefault((cls, name), []).append(view)
        require(f.p <= base, "Unity 目录损坏")

    def entry(self, path_id, kind):
        record = self.records.get(path_id)
        require(record and record[0] == kind, "缺少对应的 KK 本地资源对象")
        _, start, size = record
        return Stream(memoryview(self.data)[start:start+size])

    def text_assets(self):
        for path_id in self.groups.get(49,()):
            stream = self.entry(path_id,49)
            yield stream.string(), bytes(stream.array(1,16 << 20))

    def image(self, name, *, with_space=False):
        matches = self.index.get((self.IMAGE, name), ())
        require(len(matches) == 1, "贴图缺失或同名 " + name)
        f = Stream(matches[0])
        f.string()
        width, height, _, fmt = f.read("<IIII")
        require(0 < width <= 4096 and 0 < height <= 4096, "纹理尺寸超限")
        f.take(36)
        space = f.u()
        texels = f.array(1, 96 << 20)
        require(bool(texels), "未包含纹理像素 " + name)
        if with_space:
            require(space in (0,1), "不识别的纹理色彩空间 "+name)
            return width,height,fmt,bool(space),texels
        return width, height, fmt, texels

    def mesh(self, name, count):
        matches = []
        for raw in self.index.get((self.MESH, name), ()):
            m = Mesh(raw)
            if m.count == count:
                matches.append(m)
        require(len(matches) == 1, "缺少对应的高精度网格或存在冲突 " + name)
        return matches[0]


class Mesh:
    """Decode actual submeshes, rest matrices, skin, UV0 and normal/position streams."""
    def __init__(self, raw):
        f = Stream(raw)
        self.name = f.string()
        slices = list(struct.iter_unpack("<III32x", f.array(44, 128)))
        f.array(40)  # neutral pose, blend shape deltas are inactive
        f.array(12, 65536)
        n = f.u()
        require(n <= 65536, "表情通道数量过大")
        for _ in range(n):
            f.string()
            f.take(12)
        f.array(4)
        self.bind = [row[:12]
                     for row in struct.iter_unpack("<16f", f.array(64, 4096))]
        self.hashes = f.array(4, 4096).cast("I")
        f.take(4)
        require(f.take(4)[0] == 0, "暂不支持压缩顶点流")
        index = f.array(1, 8000000)
        f.align()
        self.faces = []
        for start, count, kind in slices:
            require(not kind and count % 3 == 0 and start+2*count <= len(index), "只支持三角形网格")
            self.faces.append(index[start:start+2*count].cast("H"))
        self.weights = f.array(32, 65535)
        _, self.count = f.read("<II")
        require(1 <= self.count <= 65535 and len(self.weights) == 32*self.count, "缺少骨骼权重")
        channels = list(struct.iter_unpack("<4B", f.array(4, 32)))
        self.data = f.array(1, 32 << 20)
        require(len(channels) >= 4, "缺少顶点通道")
        widths = {}
        for stream, offset, fmt, dim in channels:
            if not dim:
                continue
            require(fmt in (0, 1, 2, 3, 4), "未知顶点通道格式")
            stride = offset + dim*(4, 2, 1, 1, 4)[fmt]
            widths[stream] = max(stride, widths.get(stream,0))
        starts = {}
        end = 0
        for stream, width in sorted(widths.items()):
            end = (end+15) & ~15
            starts[stream] = end
            end += width*self.count
        require(end <= len(self.data), "顶点流被截断")
        self.layout = []
        for i, components in ((0,3),(1,3),(3,2)):
            stream, offset, fmt, dim = channels[i]
            require(fmt == 0 and dim == components, "缺少浮点位置、法线或贴图坐标")
            self.layout.append((starts[stream]+offset, widths[stream]))

    def points(self):
        vec3 = struct.Struct("<3f").unpack_from
        vec2 = struct.Struct("<2f").unpack_from
        (pos, a), (normal, b), (uv, c) = self.layout
        for i, weights in enumerate(struct.iter_unpack("<4f4I", self.weights)):
            yield (vec3(self.data,pos+i*a), vec3(self.data,normal+i*b),
                   vec2(self.data,uv+i*c), weights[4:], weights[:4])

"""Small read-only UnityFS reader for KK's 5.6 files (serialized version 17).

Read resource tables, mesh, texture and prefab records without loading Unity. We never instantiate scripts, run a
game, resolve a path from a bundle or extract a zip member to the filesystem.
"""
import struct
from bisect import bisect_right
from collections import OrderedDict

from lz4.block import decompress

from .card import Invalid, require
from .paint import fit_texture, valid_source


class TextureNotFound(Invalid):
    """The selected bundle is readable but has no texture with this name."""


class _Pages:
    """Random access to large, block-compressed UnityFS data, in bounded RAM."""
    def __init__(self, src, blocks, limit):
        self.blocks=[]
        self.offsets=[]
        self.cache=OrderedDict()
        self.resident=0
        self.expanded=0
        start=0
        for size,packed,code in blocks:
            require(0<size<=limit and 0<packed<=limit and (code&63) in (0,1,2,3),
                    "UnityFS 压缩分块无效")
            self.offsets.append(start)
            self.blocks.append((src.take(packed),size,code))
            start+=size
        self.size=start
        self.limit=limit

    def page(self,i):
        if i in self.cache:
            self.cache.move_to_end(i)
            return self.cache[i]
        blob,size,flags=self.blocks[i]
        self.expanded+=size
        require(self.expanded<=max(4*self.size,512<<20),"UnityFS 分块读取量异常")
        data=memoryview(_expand(blob,size,flags,self.limit))
        while self.cache and self.resident+size>24<<20:
            self.resident-=len(self.cache.popitem(last=False)[1])
        self.cache[i]=data
        self.resident+=size
        return data

    def read(self,start,end):
        require(0<=start<=end<=self.size and end-start<=self.limit,"UnityFS 读取范围过大")
        if start==end:
            return memoryview(b"")
        i=bisect_right(self.offsets,start)-1
        first=self.page(i)
        index=start-self.offsets[i]
        length=end-start
        if index+length<=len(first):
            return first[index:index+length]
        target=bytearray(length)
        filled=0
        while filled<length:
            page=self.page(i)
            n=min(len(page)-index,length-filled)
            target[filled:filled+n]=page[index:index+n]
            index=0
            i+=1
            filled+=n
        return memoryview(target)


class _Window:
    def __init__(self,pages,start,length):
        self.pages,self.start,self.length=pages,start,length

    def __len__(self):
        return self.length

    def __getitem__(self,key):
        if isinstance(key,int):
            require(0<=key<self.length,"UnityFS 偏移量越界")
            return self.pages.read(self.start+key,self.start+key+1)[0]
        a,b,step=key.indices(self.length)
        require(step==1,"不支持的 UnityFS 分块步长")
        return self.pages.read(self.start+a,self.start+max(a,b))


def _window(data,offset,n):
    if isinstance(data,_Window):
        require(0<=offset<=offset+n<=len(data),"UnityFS 分区越界")
        return _Window(data.pages,data.start+offset,n)
    return data[offset:offset+n]


class Stream:
    def __init__(self, data):
        self.buf = data if isinstance(data,_Window) else memoryview(data)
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
    require(method in (0, 1, 2, 3) and 0 < size <= limit, "不支持此 KK 压缩方式或分块大小")
    if not method:
        require(len(src) == size, "UnityFS 数据长度不符")
        return src
    if method==1:
        import lzma
        require(len(src)>5,"LZMA 资源不完整")
        prop = src[0]
        props = dict(id=lzma.FILTER_LZMA1,dict_size=int.from_bytes(src[1:5],"little"),
                     lc=prop%9,lp=prop//9%5,pb=prop//45)
        require(4096<=props["dict_size"]<=64<<20,"LZMA 字典大小异常")
        try:
            result = lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[props]).decompress(src[5:],max_length=size+1)
        except lzma.LZMAError as e:
            raise Invalid("LZMA 资源无效") from e
    else:
        result = decompress(src,uncompressed_size=size)
    require(len(result) == size, "UnityFS 解压长度不符")
    return result


def unpack_bundle(raw, limit=128 << 20, resources=None):
    file = Stream(raw)
    require(file.terminated() == b"UnityFS" and file.read(">I")[0] == 6, "需要 KK UnityFS 6 资源")
    file.terminated()
    require(file.terminated().startswith((b"5.6.",b"2017.4.")),
            "目前支持 KK Unity 5.6 和 2017.4 贴图资源包")
    length, packed, size, flags = file.read(">QIII")
    require(length == len(raw) and flags & 0x40 and size <= 1 << 20,
            "不支持的 UnityFS 资源布局")
    require(0<packed<=len(raw)-file.p, "UnityFS 目录大小错误")
    table = Stream(_expand(file.buf[-packed:] if flags&128 else file.take(packed),size,flags))
    if flags&512:
        file.take(-file.p % 16)
    table.take(16)
    count = table.read(">I")[0]
    require(1 <= count <= 32768, "UnityFS 数据段数量有误")
    blocks = [table.read(">IIH") for _ in range(count)]
    total = sum(row[0] for row in blocks)
    count = table.read(">I")[0]
    # The logical size may be much larger than any single mesh or image.
    paged=resources is not None and total>min(limit,12<<20) and not all(not c&63 for _,_,c in blocks)
    require(total<=(2<<30 if paged else limit) and 1<=count<=64, "KK 资源过大或包含过多分区")
    parts = []
    for _ in range(count):
        offset,length,kind = table.read(">QQI")
        name = table.terminated().decode("utf8")
        require(offset+length<=total,"KK 资源分区越界")
        parts.append((name,offset,length))
    if paged:
        content=_Window(_Pages(file,blocks,limit),0,total)
    elif all(not code&63 and n==length for length,n,code in blocks):
        content = file.take(total)
    else:
        content = memoryview(b"".join(_expand(file.take(n),length,code,limit) for length,n,code in blocks))
    require(file.p+(packed if flags&128 else 0)==len(raw),"UnityFS 尾部长度不符")
    payloads = []
    for name,pos,length in parts:
        value = _window(content,pos,length)
        if name.lower().endswith((".ress",".resource")):
            if resources is not None:
                resources[name.casefold()]=value
        else:
            payloads.append(value)
    require(len(payloads)==1,"需要单个 KK 预制体资源")
    return payloads[0]


class ArchiveCache:
    """Bounded per-job cache of immutable archives, never poses or materials.

    Discard regenerable UnityFS pages before dropping an entire directory.
    The preflight counts the uses of each bundle on requested coordinates.
    Remove one-off bundles first, breaking equal-use ties by recency.
    """
    def __init__(self, budget=384<<20):
        self.budget = budget
        self.requests = {}
        self.clear()

    def expect(self, key):
        self.requests[key] = self.requests.get(key,0) + 1

    def clear(self):
        self.books = OrderedDict()
        self.cold = set()
        self.reserved = 0
        self.requests.clear()

    def get(self, key):
        book = self.books.get(key)
        if book is not None:
            self.books.move_to_end(key)
            if key in self.cold:
                self.cold.remove(key)
                self.reserved += book.page_budget
                self._trim(key)
        return book

    def put(self, key, book):
        self.books[key] = book
        self.reserved += book.cache_cost
        self._trim(key)
        return book

    def _trim(self, active):
        # One oversized book may be needed to finish the current operation.
        while len(self.books)>1 and (self.reserved>self.budget or len(self.books)>48):
            if len(self.books)<=48:
                target = next((k for k,v in self.books.items()
                               if k!=active and v.page_budget and k not in self.cold),None)
                if target is not None:
                    book = self.books[target]
                    book.release_pages()
                    self.cold.add(target)
                    self.reserved -= book.page_budget
                    continue
            target = min((k for k in self.books if k!=active), key=lambda k:self.requests.get(k,0))
            removed = self.books.pop(target)
            self.reserved -= removed.cache_cost
            if target in self.cold:
                self.cold.remove(target)
                self.reserved += removed.page_budget


class Archive:
    MESH = 43
    IMAGE = 28

    def __init__(self, raw, *, local=False, identity=(), painter=None, notes=None):
        self.identity,self.painter,self.notes=identity,painter,notes
        self.resources = {}
        self.data = unpack_bundle(raw,(768 if local else 384)<<20,self.resources)
        self._names = None
        f = Stream(self.data)
        _, length, version, base = f.read(">IIII")
        require(version == 17 and length == len(self.data) and f.take(4)[0] == 0,
                "资源不是 KK 使用的小端序 Unity v17 文件")
        editor=f.terminated()
        self.later_textures=editor.startswith(b"2017.4.")
        require(self.later_textures or editor.startswith(b"5.6."),"未知的 Unity 序列化版本")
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
        self.small = OrderedDict()
        self.small_bytes = 0
        self.groups = {}
        for _ in range(objects):
            f.align()
            path_id, pos, n, kind = f.read("<qIII")
            require(kind < len(types) and base + pos + n <= length, "Unity 对象越界")
            cls = types[kind]
            if cls in (1,4,21,23,28,33,43,49,114,137):
                self.records[path_id] = (cls,base+pos,n)
                self.groups.setdefault(cls,[]).append(path_id)
            if cls in (self.MESH, self.IMAGE):
                view = _window(f.buf,base+pos,n)
                name = Stream(view).string()
                self.index.setdefault((cls, name), []).append(view)
        require(f.p <= base, "Unity 目录损坏")
        require(not self.later_textures or not ({1,4,23,33,43,137} & self.groups.keys()),
                "Unity 2017.4 目前仅支持贴图包")

        # Estimate retained storage for the per-conversion LRU. Count the
        # backing buffer once, including .resS data, plus room for object
        # lookups. Stock maps are demand-paged by the OS.
        self.page_budget = 0
        if isinstance(self.data,_Window):
            largest = max(n for _,n,_ in self.data.pages.blocks)
            self.page_budget = min(self.data.pages.size,max(24<<20,largest)) + (16<<20)
            payload = (0 if local else len(raw)) + self.page_budget
        else:
            payload = 0 if local and self.data.obj is raw else len(self.data.obj)
        self.cache_cost = payload + len(self.records)*512 + 4096

    def release_pages(self):
        pages = self.data.pages
        pages.cache.clear()
        pages.resident = 0
        self.small.clear()
        self.small_bytes = 0
        # Keep the cumulative decompression limit and the name index intact.

    def transforms(self, name):
        # An archive may contain thousands of GameObjects and dozens of
        # hairstyles. Index names and first components once. Parent tests
        # still run on actual matches and collisions are never discarded.
        if self._names is None:
            names = {}
            for game in self.groups.get(1, ()):
                row = self.entry(game,1)
                components = row.array(12,10000)
                row.u()
                label = row.string()
                if components:
                    group,transform = struct.unpack_from("<iq",components)
                    names.setdefault(label,[]).append(0 if group else transform)
            self._names = names
        return self._names.get(name,())

    def entry(self, path_id, kind):
        record = self.records.get(path_id)
        require(record and record[0] == kind, "缺少对应的 KK 本地资源对象")
        _, start, size = record
        if (isinstance(self.data,_Window) and size<=32<<10 and
                kind in (1,4,21,23,33,137)):
            # Transform and renderer records are scattered amongst the textures
            # in large packs. Keep compact copies, never pin entire pages.
            if path_id in self.small:
                self.small.move_to_end(path_id)
            else:
                entry=bytes(self.data[start:start+size])
                while self.small and (self.small_bytes+size>16<<20 or len(self.small)>=50000):
                    self.small_bytes-=len(self.small.popitem(last=False)[1])
                self.small[path_id]=entry
                self.small_bytes+=size
            return Stream(self.small[path_id])
        return Stream(_window(self.data,start,size))

    def text_assets(self):
        for path_id in self.groups.get(49,()):
            stream = self.entry(path_id,49)
            yield stream.string(), bytes(stream.array(1,16 << 20))

    def image(self, name, *, with_space=False):
        matches = self.index.get((self.IMAGE, name), ())
        if not matches:
            raise TextureNotFound("贴图缺失 "+name)
        require(len(matches) == 1, "贴图同名 " + name)
        return self.pixels(Stream(matches[0]),with_space)

    def pixels(self, f, with_space=True):
        name = f.string()
        if self.later_textures:
            f.take(8)  # ForcedFallbackFormat, DownscaleFallback, alignment
        width, height, _, fmt = f.read("<IIII")
        label=" · ".join((*self.identity, name[:180], f"{width}×{height} fmt={fmt}"))
        require(valid_source(width,height),"纹理尺寸超限（最长边 8192，最多 4096² 像素） · "+label)
        # 2017.4 stores three wrap modes rather than one.
        f.take(44 if self.later_textures else 36)
        space = f.u()
        count=f.u()
        require(count<=96<<20,"纹理数据超过 96 MiB · "+label)
        texels=f.take(count)
        if not texels:
            offset,size = f.read("<II")
            path = f.string().replace("\\","/").split("/")[-1].casefold()
            data = self.resources.get(path)
            require(data is not None and 0<size<=96<<20 and offset+size<=len(data),"未包含纹理像素或超过 96 MiB · "+label)
            texels=data[offset:offset+size]
        if with_space:
            require(space in (0,1), "不识别的纹理色彩空间 · "+label)
        image=fit_texture((width,height,fmt,bool(space),texels),self.painter,label,self.notes)
        return image if with_space else (*image[:3],image[4])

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
        require(1 <= self.count <= 65535 and len(self.weights) in (0,32*self.count), "缺少骨骼权重")
        # Rigid Unity MeshFilters sometimes serialize an all-zero weight
        # buffer instead of omitting it. A real skin always needs bind poses.
        if not self.weights or (not self.bind and not any(self.weights)):
            self.bind=[(1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.,0.)]
            self.weights=struct.pack("<4f4I",1.,0.,0.,0.,0,0,0,0)*self.count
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
        self.secondary=None
        if len(channels)>4:
            stream,offset,fmt,dim=channels[4]
            if fmt==0 and dim==2:
                self.secondary=(starts[stream]+offset,widths[stream])
        self.layout = []
        for i, components in ((0,3),(1,3),(3,2)):
            stream, offset, fmt, dim = channels[i]
            require(fmt == 0 and dim == components, "缺少浮点位置、法线或贴图坐标")
            self.layout.append((starts[stream]+offset, widths[stream]))

    def gloss_uvs(self):
        pos,step=self.secondary
        for i in range(self.count):
            u,v=struct.unpack_from("<2f",self.data,pos+i*step)
            yield u,1.-v

    def points(self):
        vec3 = struct.Struct("<3f").unpack_from
        vec2 = struct.Struct("<2f").unpack_from
        (pos, a), (normal, b), (uv, c) = self.layout
        for i, weights in enumerate(struct.iter_unpack("<4f4I", self.weights)):
            yield (vec3(self.data,pos+i*a), vec3(self.data,normal+i*b),
                   vec2(self.data,uv+i*c), weights[4:], weights[:4])

"""Build a private local library from a selected Koikatu installation.

Recipes below identify the supported high-detail renderers. They contain no
payloads. Resolve the bundle, prefab, material maps, dyes and fit rules from
the installation's own ChaListData and default female preset.
"""
from pathlib import Path
import mmap
import struct

import msgpack

from .assets import Archive, ArchiveCache
from .checksums import file_digest
from .card import Cursor, Invalid, digest, require, sections, unpack
from .fit import base_rig, indices
from .paint import Painter
from .pixels import color, surface, texture
from .prefab import Prefab
from .schema import FORMAT, dye_signature, garment_id

LIST_DIR = "list/characustom"
CATEGORIES = {*range(105,113),200,201,202,210,211,212}
# (slot/item[/jacket components], stable host key, caption, fit, renderers)
RECIPES = (
    ("0/2/0-7-1","jacket","KK 校服外套","",
     ("o_emblem_06_a","o_inner_a","o_top_deco01","o_top_jacket06_a")),
    ("1/4","pleats","红格校裙","kk-school-0",("o_bot_skirt01_a",)),
    ("2/1","inner","标准内搭","",("o_bra_a",)),
    ("3/1","liner","标准打底","",("o_shorts_a",)),
    ("4/1","glove","弓道手套","",("cf_o_glove_yumikake",)),
    ("5/1","tights","薄连裤袜","",("o_panst_00_a",)),
    ("6/1","socks","白色高筒袜","",("o_socks_high01",)),
    ("7/2","indoor","室内鞋","",("o_shoes_uwabaki01",)),
    ("8/1","loafer","棕色乐福鞋","",("o_shoes_roafer01",)),
    ("0/2/5-0-0","card-2-0","运动上衣","",("o_inner_a",)),
    ("1/1","card-2-1","运动短裤","",("o_bot_pants01_a",)),
    ("8/3","card-2-8","运动鞋","",("o_shoes_run01",)),
    ("2/2","card-3-2","学校泳装","",("o_bra_a","o_shorts_a")),
    ("0/18","card-5-0","连衣裙","kk-casual",("cf_o_bot_teacher_d_00","cf_o_top_teacher_d_00")),
    ("8/9","card-5-8","凉鞋","",("cf_o_shoes_rina",)),
    ("0/20","card-6-0","睡衣","",("o_bot_neglige01_a","o_top_neglige01_a")),
)


def local_asset(root, relative):
    # A list file may only refer to UnityFS files inside this installation.
    value = Path(relative)
    require(not value.drive and not value.root and ".." not in value.parts
            and ":" not in str(value) and value.suffix.lower()==".unity3d",
            "KK 资源清单含非法路径")
    path = root/value
    require(path.resolve()==path and path.is_relative_to(root) and path.is_file(),
            "所选 KK 缺少原版资源 abdata/"+value.as_posix())
    require(0 < path.stat().st_size <= 768 << 20,"KK 资源大小异常 "+value.as_posix())
    return path


def signature(path):
    st = path.stat()
    return [st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino]


def lists(root):
    path = root/LIST_DIR
    require(path.resolve()==path and path.is_dir(),"所选 KK 缺少 abdata/"+LIST_DIR)
    files = sorted(p.relative_to(root).as_posix() for p in path.glob("*.unity3d"))
    require(0<len(files)<=4096, "没有找到原版 KK 服装清单，请选择含 abdata 的 Koikatu 根目录")
    return files


def presets(book):
    source = dict(book.text_assets())["ill_Default_Female"]
    coordinates = unpack(sections(source,preset=True)["Coordinate"])
    wardrobe = {}
    for raw in coordinates:
        outfit = unpack(Cursor(raw).block())
        for i,part in enumerate(outfit["parts"]):
            if part["id"]:
                key = garment_id(i,part["id"],outfit["subPartsId"])
                wardrobe.setdefault(key,part)
    return wardrobe


class Compiler:
    def __init__(self, root, report, painter):
        self.root = root
        self.report = report
        self.painter = painter
        self.input_hashes = {}
        self.signatures = {}
        self.books = ArchiveCache(192<<20)
        self.images = {}
        self.items = {}
        self.list_files = lists(root)

    def book(self, name):
        book = self.books.get(name)
        if book is None:
            path = local_asset(self.root,name)
            self.signatures.setdefault(name,signature(path))
            # Main garment bundles can be hundreds of MiB. Uncompressed
            # UnityFS slices can reference read-only mapped pages directly.
            with path.open("rb") as stream:
                data = mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ)
                # The embedded runtime's native SHA-256 provider accepts a
                # file stream without copying a whole read-only mapping.
                sha = file_digest(stream)
            require(self.input_hashes.setdefault(name,sha)==sha, "建库时原版文件发生变化，请重试")
            try:
                book = Archive(data,local=True,identity=("stock",name),painter=self.painter)
            except (Invalid,ValueError,struct.error) as e:
                raise Invalid("无法读取 KK 原版包 abdata/"+name+"，请检查版本和文件完整性。"+str(e)) from e
            self.books.put(name,book)
        return book

    def scan(self):
        for name in self.list_files:
            for _,raw in self.book(name).text_assets():
                try:
                    block = msgpack.unpackb(raw,raw=False,strict_map_key=False)
                except (ValueError,TypeError,UnicodeError):
                    continue
                if not isinstance(block,dict) or block.get("mark")!="【ChaListData】":
                    continue
                category = block["categoryNo"]
                if category<100 or category>999:
                    continue
                for i,fields in block["dictList"].items():
                    row = dict(zip(block["lstKey"],fields,strict=True))
                    require((category,i) not in self.items and str(i)==row["ID"],
                            f"本机原版清单编号冲突 {category}/{i}")
                    self.items[category,i] = row

    def row(self, category, number):
        item = self.items.get((category,number))
        require(item is not None,f"本机 KK 原版清单缺少分类 {category} 的编号 {number}")
        return item

    def image(self, pixels):
        code = digest(pixels)
        self.images.setdefault(code,pixels)
        return code

    def tex(self,row,field):
        key = "ColorMaskAB" if field=="ColorMaskTex" else field+"AB"
        ref = row.get(key)
        book = self.book(row["MainAB"] if ref in ("0","",None) else ref)
        return book.image(row[field],with_space=True)

    def draw(self, row, name, part, cover):
        if name.startswith("o_emblem_"):
            im = self.tex(self.row(431,part["emblemeId"]),"MainTex")
            pixels = self.painter.render(im)
        else:
            im = self.tex(row,"MainTex")
            mask = self.tex(row,"ColorMaskTex")
            dyes = part["colorInfo"] if part else None
            if dyes and name=="o_top_deco01":
                dyes = [dyes[3],dyes[1],dyes[2]]
            colors = [color(c["baseColor"]) for c in dyes[:3]] if dyes else None
            options = {}
            if dyes and dyes[0]["pattern"]:
                dye = dyes[0]
                options["pattern"] = self.tex(self.row(430,dye["pattern"]),"MainTex")
                options["repeat"] = [20.-19.*v for v in dye["tiling"]]
                options["accent"] = color(dye["patternColor"])
            require(not dyes or not any(c["pattern"] for c in dyes[1:3]), "本机预设使用了未适配的多层图案")
            pixels = self.painter.render(im,mask=mask,colors=colors,operation=1,**options)
        if cover and name=="o_inner_a":
            # Resample in linear UNORM first. KK compares quantized channels.
            rgba = self.painter.render(self.tex(cover,"OverInnerMask"),output_size=im[:2],output_srgb=False)
            pixels[3::4] = bytes(map(min,pixels[3::4],rgba[::4],rgba[1::4]))
        return self.image(surface(*im[:2],pixels,"fabric"))

    def garment(self, rig, recipe, dyes):
        lookup,key,label,fit,renderers = recipe
        slot,number,*rest = lookup.split("/")
        slot,number = int(slot),int(number)
        source = self.row(105+min(slot,7),number)
        meta = dict(slot=slot,native=number,label=label,fit=fit,options=[7,8] if slot>=7 else [slot])
        layers = [source]
        if slot==0:
            parts = list(map(int,rest[0].split("-"))) if rest else [0,0,0]
            if rest:
                layers = [self.row(210+i,v) for i,v in enumerate(parts)]
            meta.update(whole=source["Coordinate"]=="2",no_inner=source["NotBra"]=="1",split=parts)
            for field,dest in (("OverBodyMask","body_mask"),("OverBraMask","inner_mask")):
                row = layers[0]
                if row.get(field) not in (None,"","0") and (dest!="inner_mask" or not meta["no_inner"]):
                    atlas = self.book(row[field+"AB"])
                    asset = texture(atlas,row[field],"mask",self.painter)
                    meta[dest] = dict(red=True,green=True,stock=self.image(asset))
        elif slot==1:
            meta["covers_shorts"] = source["Coordinate"]=="2"
        elif slot==2:
            meta["no_shorts"] = source["Coordinate"]=="2"
        part = dyes.get(lookup)
        require(part is not None or slot in (4,5),"本机默认预设缺少 "+label+" 的配色")
        cover = next((l for l in layers if l.get("OverInnerMask") not in ("",None,"0")),None)
        pieces = []
        for name in renderers:
            index = (1 if name in ("o_emblem_06_a","o_top_jacket06_a") else
                     2 if name=="o_top_deco01" else 0)
            row = layers[index]
            lib = Prefab(self.book(row["MainAB"]))
            mesh,bones,_ = lib.renderer(name,root=row["MainData"])
            require(len(mesh.faces)==1,"本机衣物的材质通道与已适配版本不符 "+name)
            pack = struct.Struct("<8f4H4f").pack
            vertices = b"".join(pack(*p,*n,*uv,*ids,*weights) for p,n,uv,ids,weights in mesh.points())
            mat = dict(name=name,double=not name.startswith("o_emblem_"),cutoff=.5,
                       stock=self.draw(row,name,part,cover))
            pieces.append(dict(name=name,mesh=mesh.name,count=mesh.count,
                               bones=indices(rig,lib,bones),bind=mesh.bind,materials=[mat],
                               stream=vertices,faces=[f.tobytes() for f in mesh.faces]))
        return dict(key=key,meta=meta,parts=pieces,dyes=[dye_signature(part)] if part else [])

    def build(self):
        self.report(3,"本地建库 · 正在读取 KK 原版服装清单和默认搭配")
        self.scan()
        dyes = presets(self.book("custom/presets_f_00.unity3d"))
        main = self.book("chara/oo_base.unity3d")
        cats = dict(self.book("list/customshape.unity3d").text_assets())["cf_custombody"]
        self.report(5,"本地建库 · 正在提取 KK 骨架和 44 项体型曲线")
        rig = base_rig(main,cats)
        skin = []
        for name in ("cf_body_00_t","cf_body_00_mc"):
            w,h,kind,srgb,image = main.image(name,with_space=True)
            require(kind in (3,4),"不支持的 KK 身体贴图格式")
            skin.append((w,h,kind,srgb,bytes(image[:w*h*kind])))
        del main
        templates = {}
        for i,recipe in enumerate(RECIPES):
            self.report(6+(i*8)//len(RECIPES),f"本地建库 · {recipe[2]}  {i+1}/{len(RECIPES)}")
            templates[recipe[0]] = self.garment(rig,recipe,dyes)
        catalog = {f"{c}/{i}":[row["Name"],row["MainAB"],row["MainData"]]
                   for (c,i),row in sorted(self.items.items()) if c in CATEGORIES}
        require(lists(self.root)==self.list_files and
                all(signature(local_asset(self.root,n))==v for n,v in self.signatures.items()),
                "建库时原版资源发生变化，请重试")
        return dict(format=FORMAT,rig=rig,garments=templates,stock=self.images,skin=skin,
                    entries=catalog,rows={f"{c}/{i}":r for (c,i),r in self.items.items()},
                    inputs=self.input_hashes,driver=self.painter.driver,
                    snapshot=self.signatures)


def compile_library(root, report, *, software=False):
    try:
        with Painter(software=software) as painter:
            return Compiler(root,report,painter).build()
    except Invalid:
        raise
    except (KeyError,IndexError,TypeError,ValueError,AssertionError,struct.error,OverflowError) as e:
        raise Invalid("无法解析本机 KK 数据，请确认这是 Koikatu 原版，且包含默认服装和体型资源。"+str(e)) from e

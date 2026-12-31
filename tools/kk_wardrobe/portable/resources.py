"""Read only the prefab/list members selected by this card. Never unpack a mod to disk."""
from collections import OrderedDict
import mmap
from zipfile import ZipFile, BadZipFile

from .assets import Archive, ArchiveCache, TextureNotFound
from .checksums import file_digest
from .card import Invalid, digest, reference, require
from .catalog import local_asset, signature
from .identities import _rows, member, relative, thumbnail_alias


def present(value):
    return value not in (None,"","0","-1")


class UnqualifiedResource(Invalid):
    def __init__(self,category,number,candidates=None,*,location=""):
        self.location=location
        self.category,self.number = category,number
        self.candidates = list(candidates or ())
        tag = f"{category}/{number}"
        if self.candidates:
            message = f"原卡未保存 {tag} 的 MOD 标识，本机有多个候选包 · "+"、".join(self.candidates)
        else:
            message = f"缺少资源 {tag}，原卡未写入 MOD 标识"
        if location:
            message="资源预检 · "+location+" · "+message
        super().__init__(message+"。请在 KK 中核对后另存带有 MOD 信息的原卡")


class Resources:
    def __init__(self,root,db,info,files,*,painter=None):
        self.painter=painter
        self.root,self.db,self.info,self.files = root,db,info,files
        self.members,self.rows,self.used,self.provenance = {},{},{},{}
        self.books=ArchiveCache()
        self.archives=OrderedDict()
        self.sizes={}
        self.serial=0
        for guid,path in files.items():
            names={}
            self.sizes[guid]={}
            with ZipFile(path) as z:
                for entry in z.infolist():
                    n=entry.filename
                    if n.lower().endswith((".unity3d",".png")):
                        key=relative(n)
                        require(key not in names,"MOD 包内同名文件 "+n)
                        names[key]=n
                        self.sizes[guid][key]=entry.file_size
                for (cat,num),row in _rows(z):
                    self.rows[guid,cat,num] = row
            self.members[guid]=names

    def orphan(self,cat,i,label,**where):
        """Legacy saves sometimes lack a GUID for an optional temporary ID."""
        if (i<99_999_999 or f"{cat}/{i}" in self.db["rows"] or
                reference(self.info,cat,i,**where) is not None):
            return False
        note=f"原卡只保存了{label}的临时编号 {i}，未写入 MOD 标识，已略过此项"
        notes=self.info.setdefault("approximations",[])
        if note not in notes:
            notes.append(note)
        return True

    def row(self,cat,i,**where):
        ref=reference(self.info,cat,i,**where)
        tag=f"{cat}/{i}"
        if ref:
            actual=ref.get("migration",ref)
            guid=actual["guid"]
            row=self.rows.get((guid,cat,actual["id"]))
        elif tag in self.db["rows"]:
            guid,row="stock",self.db["rows"][tag]
        else:
            guid=self.info.get("inferred",{}).get(tag)
            conflicts=self.info.get("conflicts",{}).get(tag)
            if not guid:
                raise UnqualifiedResource(cat,i,conflicts)
            row=self.rows.get((guid,cat,i))
            notes=self.info.setdefault("approximations",[])
            note=f"旧卡未保存 {tag} 的 MOD 标识，采用本机唯一相同类别和编号 · {guid}"
            if note not in notes:
                notes.append(note)
        require(row is not None,f"资源清单缺少 {cat}/{i}  ·  {guid}")
        return dict(row,_guid=guid,_category=cat)

    def provider(self,filename,guid):
        filename=relative(filename)
        key="abdata/"+filename
        if key not in self.members.get(guid,{}):
            # Packs may reference the base game's textures. A listed mod item
            # must never quietly fall back to an unrelated item with the same ID.
            owners = [owner for owner,names in self.members.items() if key in names]
            if guid!="stock" and owners:
                require(len(owners)==1,"多个已用 MOD 提供同名共享资源 "+filename)
                guid=owners[0]
            else:
                require(guid=="stock" or (self.root/filename).is_file(),
                        "MOD "+guid+" 引用的共享文件未找到 · abdata/"+filename)
                guid="stock"
        return guid,filename

    def check_bundle(self,filename,guid):
        guid,filename=self.provider(filename,guid)
        self.books.expect((guid,filename))
        if guid=="stock":
            local_asset(self.root,filename)
        else:
            key="abdata/"+filename
            require(0<self.sizes[guid][key]<=384<<20,
                    "MOD 资源缺失或大小异常 "+guid+" · "+filename)

    @staticmethod
    def prefab_name(row):
        require(present(row.get("MainAB")) and present(row.get("MainData")),
                "预制体缺失 "+row.get("Name",""))
        return row["MainAB"],row["_guid"]

    def check_asset(self,row):
        self.check_bundle(*self.prefab_name(row))

    def _member(self,guid,name,limit):
        # Reuse central directories, never keep a source handle past this job.
        if guid not in self.archives:
            if len(self.archives)>=12:
                self.archives.popitem(last=False)[1].close()
            self.archives[guid]=ZipFile(self.files[guid])
        self.archives.move_to_end(guid)
        raw=member(self.archives[guid],name,limit)
        self.provenance.setdefault(guid,{})[name]=digest(raw)
        return raw

    def close(self):
        while self.archives:
            self.archives.popitem()[1].close()
        self.books.clear()

    def book(self,filename,guid="stock"):
        guid,filename=self.provider(filename,guid)
        identity=guid,filename
        book=self.books.get(identity)
        if book is not None:
            return book
        if guid=="stock":
            path=local_asset(self.root,filename)
            stat=signature(path)
            require(self.used.setdefault(filename,stat)==stat,"读取中原版资源发生变化 "+filename)
            with path.open("rb") as stream:
                raw=mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ)
        else:
            raw=self._member(guid,self.members[guid]["abdata/"+filename],384<<20)
        try:
            book=Archive(raw,local=guid=="stock",identity=identity,painter=self.painter,
                         notes=self.info.setdefault("approximations",[]))
        except (Invalid,ValueError,IndexError,OverflowError,KeyError) as exc:
            raise Invalid("无法解析 "+guid+" / "+filename+" · "+str(exc)) from exc
        self.serial+=1
        return self.books.put(identity,book)

    def asset(self,row):
        return self.book(*self.prefab_name(row))

    def image(self,row,field):
        field_ab={"ColorMaskTex":"ColorMaskAB","ColorMask02Tex":"ColorMask02AB"}.get(field,field+"AB")
        source=row.get(field_ab)
        source=source if present(source) else row.get("MainAB")
        guid=row["_guid"]
        if not present(source) and not present(row.get(field)):
            # KK's explicit "none" entries have both the file and image set to 0.
            return (1,1,4,True,bytes(4))
        require(present(source) and present(row.get(field)),
                f"贴图清单缺少 {field} 或资源包 · {guid} · {row.get('Name','')}")
        if guid!="stock":
            # Sideloader can virtualize foo.unity3d/bar as foo/bar.png. The
            # requesting GUID owns this path, even if a stock bundle also exists.
            stem=relative(source).removesuffix(".unity3d")
            key="abdata/"+stem+"/"+relative(row[field])+".png"
            name=self.members.get(guid,{}).get(key)
            if name:
                from .png_image import decode
                raw=self._member(guid,name,96<<20)
                return decode(raw,painter=self.painter,label=guid+" · "+name,
                              notes=self.info.setdefault("approximations",[]))
            # Preserve an explicitly supplied local PNG or bundle. Never pick
            # another mod's preview image to paint this material. Look for
            # the named texture in its own prefab, then let the caller handle
            # TextureNotFound via that renderer's embedded material.
            if (present(row.get(field_ab)) and thumbnail_alias(field_ab,source) and
                    "abdata/"+relative(source) not in self.members.get(guid,{})):
                primary=row.get("MainAB")
                if not present(primary) or relative(primary)==relative(source):
                    raise TextureNotFound(f"{guid} · 缩略图路径未提供材质贴图 "+row[field])
                source=primary
        book=self.book(source,guid)
        return book.image(row[field],with_space=True)

    def finish(self):
        self.close()
        for name,st in self.used.items():
            require(signature(local_asset(self.root,name))==st,"转换期间原版资源发生变化 "+name)
        for guid,path in self.files.items():
            with path.open("rb") as f:
                require(file_digest(f)==self.info["mods"][guid]["sha256"],
                        "转换期间 MOD 发生变化 "+guid)
        self.info["members"]=self.provenance
        self.info["stock_inputs"]=self.used

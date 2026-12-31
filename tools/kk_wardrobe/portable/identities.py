"""Resolve Sideloader IDs and body selectors against this installation, never a release list."""
import csv
import io
import os
from pathlib import PurePosixPath
import re
import time
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

from .card import Invalid, require
from .checksums import file_digest
from .sources import actual, manifest, member, MissingMods
from .mod_index import candidates
from .catalog import signature
from .remap import apply as remap, rules


def relative(value):
    raw = value.replace("\\","/")
    path = PurePosixPath(raw)
    require(not path.is_absolute() and ".." not in path.parts and ":" not in raw and "\0" not in raw,
            "MOD 资源路径越界")
    return path.as_posix().casefold()


def _bodydefs(xml):
    for body in xml.findall(".//body"):
        tag = (body.findtext("guid") or "").strip()
        source = body.find("oo_base")
        if not tag or source is None:
            continue
        fields = {x.tag:(x.text or "").strip() for x in source}
        if fields.get("file") and fields.get("asset"):
            yield tag,fields


def _scan(path,stat):
    source=path
    if stat[0]<=8192:
        # On tiny packs, one bounded read serves the ZIP footer, directory
        # and manifest. Still let ZipFile check the member and CRC.
        with path.open("rb") as stream:
            raw=stream.read(8193)
        if len(raw)!=stat[0]:
            raise OSError("zipmod changed during indexing")
        source=io.BytesIO(raw)
    with ZipFile(source) as z:
        require(len(z.filelist)<=60000,"MOD 文件数量异常")
        xml,guid,version = manifest(z)
        require(0<len(guid)<=256 and len(version)<128,"MOD GUID 或版本无效")
        games = {(v.text or "").casefold().strip() for v in xml.findall("game")}
        require(not games or bool(games & {"","kk","koikatsu","koikatu","koikatsu party","koikatsu!"}),
                "非 KK 资源")
        return dict(stat=stat,guid=guid,version=version,label=(xml.findtext("name") or guid)[:180],
                    bodies=dict(_bodydefs(xml)),bundles=_bundles(z),moves=rules(xml,guid))


def _bundles(z):
    """Index paths, never asset data, for packs that borrow other packs' textures."""
    result=[]
    for entry in z.infolist():
        name=entry.filename.replace("\\","/").casefold()
        if name.startswith("abdata/") and name.endswith(".unity3d"):
            result.append(relative(name[7:]))
    return result


def _rows(z):
    size = 0
    for entry in z.infolist():
        file = entry.filename.replace("\\","/").casefold()
        if not file.endswith(".csv") or not file.startswith("abdata/list/characustom/"):
            continue
        size += entry.file_size
        require(size<=64<<20,"MOD 清单过大")
        raw = member(z,entry.filename,16<<20)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            text = raw.decode("cp932")
        rows = (line for line in csv.reader(io.StringIO(text,newline="")) if line)
        first = next(rows,[])
        if not first or not first[0].strip().isdigit():
            continue
        cat = int(first[0])
        header = next((row for row in rows if row[0].strip()=="ID"),None)
        if not header:
            continue
        for fields in rows:
            if fields and fields[0].strip().isdigit():
                yield (cat,int(fields[0])),dict(zip((x.strip() for x in header),(x.strip() for x in fields)))


def _version(value):
    return tuple((int(t) if t.isdigit() and len(t)<12 else -1,t.casefold())
                 for t in re.findall(r"\d+|\D+",value))


def thumbnail_alias(field, source):
    # Repacked lists sometimes copy ThumbAB into texture columns. This
    # conventional path is not a shared material library. A prefab's MainAB
    # is still a real dependency, even if it happens to have the same name.
    return field != "MainAB" and relative(source) == "chara/thumb.unity3d"


def _candidate(path,meta,required,dependencies=None):
    """A cached XML header is a search hint. Verify the selected file again."""
    actual(path)
    with ZipFile(path) as z:
        xml,guid,version = manifest(z)
        require((guid,version)==(meta["guid"],meta["version"]) and dict(_bodydefs(xml))==meta["bodies"]
                and rules(xml,guid)==meta["moves"],
                "MOD 清单已变化，请重新建库")
        chosen = {}
        for key,row in _rows(z):
            if key in required:
                require(key not in chosen or row==chosen[key],f"MOD {guid} 清单编号重复 {key}")
                chosen[key]=row
        missing=sorted(required-chosen.keys())
        if missing:
            examples="、".join(f"{cat}/{num}" for cat,num in missing[:5])
            raise Invalid(f"缺少 {len(missing)} 项卡内编号（类别/编号 {examples}）")
        if "bundles" in meta:
            require(_bundles(z)==meta["bundles"],"MOD 内容清单已变化，请重新建库")
        if dependencies is not None:
            for row in chosen.values():
                for field,value in row.items():
                    if (field.endswith("AB") and field!="ThumbAB" and
                            value.casefold().endswith(".unity3d") and not thumbnail_alias(field,value)):
                        dependencies.add(relative(value))
    with path.open("rb") as f:
        sha = file_digest(f)
    require(signature(path)==meta["stat"],"读取期间 MOD 文件发生变化 "+guid)
    return dict(label=meta["label"],version=version,bytes=meta["stat"][0],sha256=sha)


def _shared_bundles(deps,abdata,by_guid,selected,paths):
    """Include an unambiguous shared asset supplier in cache and receipt checks."""
    available=set()
    for guid,path in paths.items():
        available.update(next(meta["bundles"] for file,meta in by_guid[guid] if file==path))
    waiting={name for name in deps-available if not (abdata/name).is_file()}
    if not waiting:
        return {}
    owners={}
    for guid,candidates in by_guid.items():
        if guid in selected:
            continue
        for path,meta in candidates:
            for name in waiting.intersection(meta["bundles"]):
                owners.setdefault(name,{}).setdefault(guid,[]).append((path,meta))
    needed={}
    for name,candidates in owners.items():
        require(len(candidates)==1,"多个 MOD 提供同名共享资源 "+name+" · "+"、".join(sorted(candidates)[:4]))
        guid=next(iter(candidates))
        needed.setdefault(guid,set()).add(name)
    require(len(needed)<=128,"共享资源依赖过多")
    for guid,names in needed.items():
        versions=sorted(by_guid[guid],key=lambda pair:_version(pair[1]["version"]),reverse=True)
        choice=next(((p,m) for p,m in versions if names.issubset(m["bundles"])),None)
        require(choice is not None,"共享资源分别位于不兼容的 MOD 版本 "+guid)
        path,meta=choice
        selected[guid]=_candidate(path,meta,set())
        paths[guid]=path
    return {guid:sorted(names) for guid,names in needed.items()}


def _header(job):
    path,stat=job
    try:
        return _scan(path,stat)
    except (Invalid,BadZipFile,UnicodeError,ET.ParseError,NotImplementedError):
        # Unsupported manifests need not be reopened on every card. Never
        # cache transient file access errors or files changed mid-read.
        try:
            if signature(path)==stat:
                return dict(stat=stat,excluded=True)
        except OSError:
            pass
    except (OSError,RuntimeError):
        pass
    return None


def _read_group(batch):
    return [(key, _header(job)) for key, job in batch]


def _batches(changes, collect):
    """Probe the disk with real work once. Keep two readers on fast/serial disks."""
    if len(changes)<64:
        collect(changes,map,8)
        return 1

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pair:
        if len(changes)<512:
            collect(changes,pair.map,8)
            return 2
        # Old USB devices and on-access scanners can stall each open for
        # tens of milliseconds. A seek-bound disk may get *slower* with extra
        # workers. Only keep them if a like-sized batch actually speeds up.
        elapsed = collect(changes[:128],pair.map,8)
        if elapsed<.25:
            collect(changes[128:],pair.map,8)
            return 2
        with ThreadPoolExecutor(max_workers=4) as trial:
            if collect(changes[128:256],trial.map,1) < elapsed*.85:
                collect(changes[256:],trial.map,1)
                return 4
        collect(changes[256:],pair.map,1)
        return 2


def _headers(root,hints,report,checkpoint=None):
    started = time.perf_counter()
    files,paths,changes = {},{},[]
    for i,(path,stat,key) in enumerate(candidates(root, with_keys=True)):
        if i and i%800==0:
            report(17,f"正在核对本机 MOD 文件 · 已检查 {i} 个")
        if not 0<stat[0]<=2<<30:
            continue
        paths[key]=path
        meta=hints.get(key)
        if isinstance(meta,dict) and meta.get("stat")==stat:
            if meta.get("excluded") is True:
                files[key]=meta
                continue
            if (isinstance(meta.get("guid"),str) and isinstance(meta.get("version"),str)
                    and isinstance(meta.get("bodies"),dict) and isinstance(meta.get("label"),str)
                    and isinstance(meta.get("bundles"),list) and isinstance(meta.get("moves"),list)
                    and ("ids" not in meta or isinstance(meta["ids"],list))):
                # The optional reverse lookup can add 'ids' to this record.
                files[key]=meta if "ids" in meta else meta.copy()
                continue
        changes.append((key,(path,stat)))

    resumed = 0
    if checkpoint:
        resumed = len(checkpoint.restored.intersection(files))
        checkpoint.stats.update(found=len(paths), resumed=resumed)
        checkpoint.stats["scanned"]+=len(changes)
    count = len(changes)
    if resumed:
        report(17,f"正在续建 MOD 索引 · 已恢复 {resumed} 个 · 还需读取 {count} 个")

    done = 0
    last = 0.
    def collect(jobs,worker,width):
        nonlocal done,last
        then=time.perf_counter()
        for offset in range(0,len(jobs),256):
            batch=jobs[offset:offset+256]
            groups=(batch[n:n+width] for n in range(0,len(batch),width))
            for rows in worker(_read_group,groups):
                for key,meta in rows:
                    if meta is not None:
                        files[key]=meta
                        if checkpoint:
                            checkpoint.record(key,meta)
                done+=len(rows)
                now=time.monotonic()
                if count>=64 and (done==count or now-last>=.45):
                    report(17,f"正在读取新增或变动的 MOD 清单 · {done} / {count} · 已复用 {len(paths)-count} 个")
                    last=now
        return time.perf_counter()-then

    readers = _batches(changes,collect) if count else 0
    if checkpoint:
        checkpoint.stats["readers"]=readers
        checkpoint.flush()
        elapsed = time.perf_counter()-started
        checkpoint.stats["manifest_seconds"]=round(checkpoint.stats["manifest_seconds"]+elapsed,4)
    return files,paths,count


def resolve(root,info,hints,report,*,abdata=None,untagged=(),checkpoint=None):
    """Index manifest headers once per root, re-hash all used zipmods every run."""
    refs = info["references"]
    body = info["body_guid"]
    stock = body in ("stock-f","stock-m")
    if not refs and stock and not untagged:
        refs["body"]=dict(guid="stock",field="BodyGUID",id=body,category=-1)
        return {},{},None,0
    files,entries,loaded = _headers(root,hints,report,checkpoint)
    by_guid,owners = {},[]
    for key,path in entries.items():
        meta=files.get(key)
        if not meta or meta.get("excluded"):
            continue
        by_guid.setdefault(meta["guid"],[]).append((path,meta))
        if not stock and body in meta["bodies"]:
            owners.append(meta)
    # Most KK cards never need a reverse lookup. Index list IDs only for
    # unqualified legacy fields and packs with an actual incoming migration.
    catalogs = {}
    def catalogue(path,meta):
        nonlocal loaded
        if path not in catalogs:
            if "ids" not in meta:
                try:
                    with ZipFile(path) as z:
                        keys = {f"{cat}/{index}" for (cat,index),_ in _rows(z)}
                    require(signature(path)==meta["stat"],"读取期间 MOD 清单发生变化")
                    meta["ids"] = sorted(keys)
                    loaded += 1
                except (ValueError,OSError,BadZipFile,UnicodeError,csv.Error,RuntimeError):
                    return set()
                if checkpoint:
                    checkpoint.stats["lists"]+=1
                    checkpoint.record(path.relative_to(root).as_posix(),meta)
                    done=checkpoint.stats["lists"]
                    if done%128==0:
                        report(18,f"正在补查旧卡的 MOD 物品编号 · 本次已读 {done} 个包")
            catalogs[path] = set(meta["ids"])
        return catalogs[path]

    declarations = remap(info,untagged,by_guid,catalogue,report)
    requested = {guid:dict(label=guid,version="") for guid in declarations}
    ids = {}
    for tag,guid in info.get("inferred",{}).items():
        ids.setdefault(guid,set()).add(tuple(map(int,tag.split("/"))))
        requested.setdefault(guid,dict(label=guid,version=""))
    for ref in refs.values():
        source = ref.get("migration",ref)
        guid = source["guid"]
        require(bool(guid),"遇到空的 MOD 标识")
        ids.setdefault(guid,set()).add((ref["category"],source["id"]))
        label = guid if "migration" in ref else ref["label"]
        d = requested.setdefault(guid,dict(version=ref["version"],label=label))
        if ref["version"]:
            require(not d["version"] or ref["version"]==d["version"],"同一 MOD 的版本引用不一致 "+guid)
            d["version"]=ref["version"]
    body_owner = ""
    if not stock:
        # An author may include the same body in several face packs.
        head_ref = refs.get("face",{})
        head = head_ref.get("migration",head_ref).get("guid")
        owners.sort(key=lambda m:(m["guid"]==head,m["guid"] in requested,
                                   _version(m["version"]),m["guid"]),reverse=True)
        if owners:
            body_owner = owners[0]["guid"]
            requested.setdefault(body_owner,dict(label=owners[0]["label"],version=""))
        else:
            requested["BodyGUID="+body]=dict(label="自定义身体",version="")
    selected,paths,bad,issues = {},{},{},[]
    dependencies=set()
    def choose(item):
        # Candidates of the same GUID compete in their original order. Nothing
        # is shared between workers except immutable inputs and the read-only
        # index. Merge their results on the caller thread, in sorted GUID order.
        guid,wish=item
        wrong=set()
        errors=[]
        versions = sorted(by_guid.get(guid,[]),key=lambda x:_version(x[1]["version"]),reverse=True)
        for path,meta in versions:
            if wish["version"] and wish["version"]!=meta["version"]:
                wrong.add(meta["version"])
                continue
            if body_owner==guid and body not in meta["bodies"]:
                continue
            try:
                local=set()
                hit = _candidate(path,meta,ids.get(guid,set()),local)
            except (ValueError,KeyError,OSError,BadZipFile,ET.ParseError,csv.Error,RuntimeError) as exc:
                errors.append((guid,str(exc)[:160]))
                continue
            return guid,wrong,errors,(path,meta,hit,local)
        return guid,wrong,errors,None

    ordered=sorted(requested.items())
    if len(ordered)>=3:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(choose,ordered))
    else:
        results=map(choose,ordered)
    for guid,wrong,errors,match in results:
        if wrong:
            bad[guid]=wrong
        issues.extend(errors)
        if match:
            path,meta,hit,local=match
            dependencies.update(local)
            selected[guid]=hit
            paths[guid]=path
            if body_owner==guid:
                info["_parts"]["body_source"]=meta["bodies"][body]
    if requested.keys()!=selected.keys():
        details={guid:message for guid,message in reversed(issues)}
        error = MissingMods(root,requested,selected,bad,details)
        error.hints=files
        raise error
    if abdata is not None:
        shared=_shared_bundles(dependencies,abdata,by_guid,selected,paths)
        if shared:
            info["shared_bundles"]=shared
    refs["body"]=dict(guid=body_owner or "stock",field="BodyGUID",id=body,category=-1)
    return selected,paths,files,loaded

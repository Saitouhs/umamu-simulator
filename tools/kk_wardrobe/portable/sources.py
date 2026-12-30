"""Offline lookup by manifest GUID, exact release, CSV category/item and body GUID."""
import csv
import io
import os
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

from .assets import Archive
from .card import Invalid, digest, require
from .schema import SCHOOL


def actual(path):
    value = str(path).strip().strip('"')
    require(value and not value.replace("\\","/").startswith("//"), "请选择本机文件或目录")
    try:
        p = Path(value).absolute()
        resolved = p.resolve(strict=True)
    except OSError as exc:
        raise Invalid("找不到所选目录或文件，请重新选择") from exc
    require(resolved == p and not str(resolved).startswith("\\\\"), "请直接选择本机路径，不要使用链接或网络共享")
    return resolved


def mods_folder(value):
    folder = actual(value)
    require(folder.is_dir(), "请选择含 zipmod 的文件夹或 KK 根目录")
    # A folder may be called anything. Only enter the mods child at a KK root.
    nested = folder/"mods"
    if nested.is_dir() and ((folder/"abdata").is_dir() or (folder/"UserData").is_dir()
                           or not any(folder.glob("*.zipmod"))):
        return actual(nested)
    return folder


def read_card(path):
    p = actual(path)
    require(p.is_file() and p.suffix.lower()==".png" and p.stat().st_size <= 16<<20,
            "请选择 16 MB 以内的原始 KK 卡 PNG")
    return p.read_bytes()


def member(z, name, limit):
    matches = [x for x in z.infolist() if x.filename == name]
    require(len(matches)==1 and 0 < matches[0].file_size <= limit, "MOD 缺少资源、大小异常或存在重复 " + name)
    with z.open(matches[0]) as stream:
        data = stream.read(limit+1)
    require(len(data) == matches[0].file_size, "MOD 资源不完整 " + name)
    return data


def manifest(z):
    names = [e.filename for e in z.infolist() if e.filename.lower()=="manifest.xml"]
    require(len(names)==1, "MOD 清单缺失或重复")
    raw = member(z, names[0], 1<<20)
    # Only the text manifest is parsed. No script or binary extension is loaded.
    require(b"<!DOCTYPE" not in raw.upper() and b"\0" not in raw, "MOD 清单格式不支持")
    root = ET.fromstring(raw)
    return root, (root.findtext("guid") or "").strip(), (root.findtext("version") or "").strip()


def profile(db, info):
    refs = info["references"]
    guid = refs["face"]["guid"]
    head = db["profiles"].get(guid)
    require(head is not None, "未适配这套头部 MOD。当前已验证 1003 0.48.0 和 1019 0.50.0。\n卡内引用 " + guid)
    wanted = {guid}
    for role, row in head["rows"].items():
        r = refs[role]
        require(r["guid"]==guid and row["listId"]==r["id"],
                "本版本尚未适配该头部变体 " + r["field"] + " / " + str(r["id"]))
    body = db["bodies"].get(info["body_guid"])
    require(body is not None, "本版本不支持该身体 BodyGUID " + str(info["body_guid"])[:140])
    if body["owner"]!="head":
        wanted.add(body["owner"])
    for role, ref in refs.items():
        if role.startswith("top"):
            require(ref["guid"] == SCHOOL and ref["id"] == db["school"]["id"],
                    "未支持的上衣 MOD " + ref["guid"])
            wanted.add(SCHOOL)
    info["actor"] = head["actor"]
    info["references"]["body"] = dict(guid=guid if body["owner"]=="head" else body["owner"],
                                      field="BodyGUID",id=info["body_guid"])
    return {g:db["releases"][g] for g in sorted(wanted)}


def _candidates(root):
    def error(exc):
        raise Invalid("所选 MOD 子目录无法读取 " + str(exc.filename)) from exc
    if not root.is_dir():
        return
    for path, dirs, files in os.walk(root, followlinks=False,onerror=error):
        p = Path(path)
        dirs[:] = sorted(d for d in dirs if not (p/d).is_junction() and not (p/d).is_symlink())
        for name in sorted(files):
            if name.lower().endswith(".zipmod") and not (p/name).is_symlink():
                yield p/name


class MissingMods(Invalid):
    def __init__(self, folder, wanted, found, bad):
        self.missing = []
        lines = []
        for g in sorted(wanted.keys()-found.keys()):
            item = wanted[g]
            detected = sorted(bad.get(g,()))
            status = ("missing" if not detected else
                      "checksum" if item["version"] in detected else "version")
            label = item.get("label","MOD")
            version = item["version"]
            self.missing.append(dict(guid=g,label=label,version=version,sha256=item["sha256"],
                                     status=status,detected=detected))
            reason = {"missing":"未安装","checksum":"同版本文件内容不匹配",
                      "version":"版本不符，找到 "+"、".join(detected)[:80]}[status]
            lines.append(f"{label}  v{version}（{reason}）\n{g}")
        place = str(folder) if folder.is_dir() else str(folder)+"（目录不存在）"
        super().__init__(f"缺少 {len(lines)} 个匹配的 MOD（zipmod）。请补齐后重试。\n"
                         +"检查目录 "+place+"\n"+"\n".join(lines))


def discover(folder, wanted, report, hints):
    # This is a hint list, never a trust decision. Re-read and hash each selected
    # file even on cache hits. Ignore stale paths and continue with a fresh scan.
    found, seen, bad = {}, set(), {}
    expected = {d["sha256"]:g for g,d in wanted.items()}
    def visit(p):
        if p in seen or not p.is_file() or p.is_symlink():
            return
        seen.add(p)
        try:
            size = p.stat().st_size
            if not 0 < size <= 256<<20:
                return
            if len(seen)%800 == 0:
                report(17, "正在查找卡内 MOD，已检查 %d 个文件" % len(seen))
            with ZipFile(p) as z:
                _,guid,version = manifest(z)
            if guid not in wanted or guid in found:
                return
            bad.setdefault(guid,set()).add(version or "无版本")
            if version != wanted[guid]["version"]:
                return
            require(actual(p).is_relative_to(folder), "所选 MOD 超出本机目录")
            data = p.read_bytes()
            if expected.get(digest(data))==guid:
                found[guid] = (p,data)
        except (BadZipFile, ET.ParseError, OSError, KeyError, ValueError, RuntimeError, NotImplementedError):
            return
    for g in wanted:
        relative = Path(hints.get(g, "") if isinstance(hints.get(g),str) else "")
        if relative.drive or relative.root or ".." in relative.parts or relative.suffix.lower()!=".zipmod":
            continue
        p = folder/relative
        if p.resolve().is_relative_to(folder) and p.resolve()==p.absolute():
            visit(p)
    if found.keys()!=wanted.keys():
        # Large KK installations can contain thousands of unrelated archives.
        # Match the known sizes first, including for arbitrarily renamed files.
        # The slow pass exists to report installed but incompatible releases.
        lengths = {v["bytes"] for v in wanted.values() if "bytes" in v}
        for path in _candidates(folder):
            try:
                if path.stat().st_size not in lengths:
                    continue
            except OSError:
                continue
            visit(path)
            if found.keys()==wanted.keys():
                break
        if found.keys()!=wanted.keys():
            for path in _candidates(folder):
                visit(path)
                if found.keys()==wanted.keys():
                    break
    if found.keys()!=wanted.keys():
        raise MissingMods(folder,wanted,found,bad)
    return ({g:v[1] for g,v in found.items()},
            {g:v[0].relative_to(folder).as_posix() for g,v in found.items()},len(seen))


def _rows(z):
    for entry in z.namelist():
        if not (entry.lower().startswith("abdata/list/characustom/") and entry.lower().endswith(".csv")):
            continue
        raw = member(z,entry,2<<20).decode("utf-8-sig")
        rows = [r for r in csv.reader(io.StringIO(raw)) if any(r)]
        for row in rows[4:]:
            data = dict(zip(rows[3],row,strict=True))
            yield int(rows[0][0]),int(data["ID"]),data


class Sources:
    """Materialize data only from the selected release bytes. No paths from the archive escape."""
    def __init__(self, blobs, info, db):
        refs = info["references"]
        head = db["profiles"][refs["face"]["guid"]]
        body = db["bodies"][info["body_guid"]]
        self.books = {}
        self.provenance = {}
        self.archives = {}
        for guid, blob in blobs.items():
            with ZipFile(io.BytesIO(blob)) as z:
                m,g,v = manifest(z)
                require(g==guid and v==db["releases"][g]["version"], "MOD 清单与版本不一致")
                rows = list(_rows(z))
                if refs["body"]["guid"]==g:
                    tags = [tag for tag in m.findall("./KK_UncensorSelector/body")
                            if tag.findtext("guid")==info["body_guid"]]
                    require(len(tags)==1 and tags[0].findtext("sex")=="Female" and
                            tags[0].findtext("oo_base/asset")=="p_cf_body_00", "身体清单不匹配")
                    self.add(z,"body","abdata/"+tags[0].findtext("oo_base/file"),None,g)
                for role,r in refs.items():
                    if role=="body" or r["guid"]!=g:
                        continue
                    match = [d for cat,num,d in rows if cat==r["category"] and num==r["id"]]
                    require(len(match)==1, "MOD 缺少对应的服装或头部清单行 " + r["field"])
                    row = match[0]
                    path = "abdata/"+row["MainAB"]
                    asset = row["EyeTex" if r["category"]==408 else "MainData"]
                    school = role.startswith("top")
                    spec = db["school"] if school else head["rows"][role]
                    spec.update(entry=path,asset=asset)
                    key = "school" if school else "iris" if role in ("left","right") else role
                    self.add(z,key,path,spec.get("sha256"),g)
                    if school:
                        spec["masks"] = "abdata/"+row["OverBodyMaskAB"]
                        require(row["OverBraMaskAB"]==row["OverBodyMaskAB"], "校服遮罩清单不一致")
                        self.add(z,"mask",spec["masks"],None,g)

    def add(self,z,kind,name,expected,guid):
        if kind in self.books:
            require(self.provenance[kind]["entry"]==name, "MOD 重复引用发生冲突")
            return
        raw = member(z,name,128<<20)
        sha = digest(raw)
        require(not expected or sha==expected,"资源校验失败 " + name)
        self.provenance[kind] = dict(entry=name,sha256=sha,guid=guid)
        self.books[kind] = raw

    def __getitem__(self, name):
        if name not in self.archives:
            self.archives[name] = Archive(self.books.pop(name))
        return self.archives[name]

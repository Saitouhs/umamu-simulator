"""Read explicit Sideloader migrations and recover stable, unqualified legacy slots.

Never reinterpret a pinned version, a session-local ID, or an ambiguous match.
The caller still validates and hashes the selected packages before loading assets.
"""
from .card import unpack, require

# KK ChaListDefine.CategoryNo. Manifests accept both names and numbers.
CATEGORY = {name:start+i for start,group in (
    (100,"bo_head bo_hair_b bo_hair_f bo_hair_s bo_hair_o co_top co_bot co_bra co_shorts co_gloves co_panst co_socks co_shoes"),
    (120,"ao_none ao_hair ao_head ao_face ao_neck ao_body ao_waist ao_leg ao_arm ao_hand ao_kokan"),
    (200,"cpo_sailor_a cpo_sailor_b cpo_sailor_c"), (210,"cpo_jacket_a cpo_jacket_b cpo_jacket_c"),
    (400,"mt_face_detail mt_eyeshadow mt_cheek mt_lip mt_lipline mt_face_paint mt_eyebrow mt_eye_white mt_eye mt_eye_gradation mt_eye_hi_up mt_eye_hi_down mt_eyeline_up mt_eyeline_down mt_nose mt_mole face_preset"),
    (420,"mt_body_detail mt_body_paint mt_sunburn mt_nip mt_underhair"),
    (430,"mt_pattern mt_emblem mt_ramp mt_hairgloss"),
) for i,name in enumerate(group.split())}


def rules(xml, owner):
    result = []
    for entry in xml.findall("migrationInfo/info"):
        old = entry.get("guidOld","").strip()
        new = entry.get("guidNew",owner).strip()
        kind = entry.get("migrationType","").strip().casefold()
        if not (0<len(old)<=256 and 0<len(new)<=256) or old=="<not set>":
            continue
        if kind=="migrateall":
            if old!=new:
                result.append([old,-1,-1,new,-1])
        elif not kind:
            key = entry.get("category","").strip().casefold()
            a,b = (entry.get(k,"").strip() for k in ("idOld","idNew"))
            cat = int(key) if key.isdecimal() and len(key)<10 else CATEGORY.get(key)
            if cat is not None and all(s.isdecimal() and len(s)<=10 for s in (a,b)):
                if old!=new or int(a)!=int(b):
                    result.append([old,cat,int(a),new,int(b)])
        # StripAll removes references. It cannot supply a replacement asset.
    require(len(result)<=10000,"MOD 迁移清单过大")
    return result


def recover_accessories(info, index, stock):
    """Some MoreAccessories saves tag only one slot of a repeated prop.

    Keep the other slot's own transform, colour and overrides. Only a matching
    live slot in the same coordinate can supply its missing source. A stock
    ID, a different outfit or two conflicting GUIDs are not such evidence.
    """
    parts = info["_parts"]["accessories"][index]
    refs = info["references"]
    prefix = f"outfit{index}.accessory"
    sources = {}
    missing = []
    for slot, part in enumerate(parts):
        pair = part["type"],part["id"]
        field = f"{prefix}{slot}.ChaFileAccessory.PartsInfo.id"
        ref = refs.get(field)
        if ref and (ref["category"],ref["id"]) == pair:
            sources.setdefault(pair, {})[ref["guid"],ref["version"]] = ref
        elif (not ref and pair[0] not in (-1,120) and type(pair[1]) is int
              and 0 < pair[1] < 99_999_999 and f"{pair[0]}/{pair[1]}" not in stock):
            missing.append((field,pair))
    for field,pair in missing:
        known = sources.get(pair,{})
        if len(known)==1:
            source = next(iter(known.values()))
            refs[field] = dict(source,field=field,borrowed_from=source["field"])
        else:
            # A reference on another coordinate must not suppress this lookup.
            yield pair


def unqualified(info, clothes, stock):
    """Find non-transient numbers absent from both the KK and card catalogues."""
    tagged = {(r["category"],r["id"]) for r in info["references"].values()}
    slots = set()

    def add(cat, n):
        if (type(n)==int and 0<n<99_999_999 and (cat,n) not in tagged
                and f"{cat}/{n}" not in stock):
            slots.add((cat,n))

    raw = info["_parts"]
    f = raw["face"]
    add(100,f["headId"])
    for i,part in enumerate(raw["hair"]["parts"]):
        add(101+i,part["id"])
    add(433,raw["hair"].get("glossId"))
    for i,name in enumerate(("eyeshadow","cheek","lip")):
        add(401+i,f.get("baseMakeup",{}).get(name+"Id"))
    for i,name in ((404,"lipLine"),(406,"eyebrow"),(407,"white"),(410,"hlUp"),
                   (411,"hlDown"),(412,"eyelineUp"),(413,"eyelineDown"),(414,"nose")):
        add(i,f.get(name+"Id"))
    for pupil in f.get("pupil",()):
        add(408,pupil.get("id"))
        add(409,pupil.get("gradMaskId"))
    for i,coord in enumerate(info["coordinates"]):
        if "loaded" in info and i not in info["loaded"]:
            continue
        for j,number in enumerate(coord["ids"]):
            add(105+min(j,7), number)
        if coord["ids"][0] in (1,2):
            start = 200 if coord["ids"][0]==1 else 210
            for j,number in enumerate(coord["split"]):
                add(start+j,number)
        slots.update(recover_accessories(info,i,stock))
        for part in unpack(clothes[i])["parts"]:
            if part["id"]:
                for dye in part.get("colorInfo",()):
                    add(430,dye.get("pattern"))
                for k in ("emblemeId","emblemeId2"):
                    add(431,part.get(k))
    return slots


def apply(info, untagged, by_guid, catalogue, report):
    """Return providers of used migration rules, keeping original card IDs intact."""
    moves = {}
    for owner,versions in by_guid.items():
        for _,meta in versions:
            for old,cat,n,new,m in meta["moves"]:
                moves.setdefault((old,cat,n),{}).setdefault((new,m),set()).add(owner)

    use = {}
    remapped = {}
    refs = info["references"]
    for ref in refs.values():
        if ref["version"]:
            continue
        cat,n,old = ref["category"],ref["id"],ref["guid"]
        src = (old,cat,n)
        if src not in moves and (old,-1,-1) not in moves:
            continue
        if src not in remapped:
            guid,number = old,n
            seen = set()
            while True:
                choices = moves.get((guid,cat,number)) or moves.get((guid,-1,-1))
                if not choices:
                    break
                if any(f"{cat}/{number}" in catalogue(path,meta) for path,meta in by_guid.get(guid,())):
                    break
                require(len(choices)==1,f"MOD 迁移规则冲突 {guid} · {cat}/{number}")
                require((guid,number) not in seen and len(seen)<12,"MOD 迁移清单循环引用 "+guid)
                seen.add((guid,number))
                (guid,to),providers = next(iter(choices.items()))
                owner = guid if guid in providers else min(providers)
                use[owner] = True
                if to!=-1:
                    number = to
            remapped[src] = (guid,number)
        target,m = remapped[src]
        if (old,n)!=(target,m):
            ref["migration"] = dict(guid=target,id=m)
    moved = sum((key[0],key[2])!=value for key,value in remapped.items())
    if moved:
        info["migration_sources"] = sorted(use)
        info.setdefault("approximations",[]).append(f"已按本机 MOD 迁移清单更新 {moved} 个旧编号，原始引用保留在转换记录中")

    if untagged:
        report(18,"旧卡未写入部分 MOD 标识，正在核对本机物品编号")
        owners = {f"{cat}/{n}":set() for cat,n in untagged}
        for guid,versions in by_guid.items():
            for path,meta in versions:
                for key in owners.keys() & catalogue(path,meta):
                    owners[key].add(guid)
        for key,candidates in sorted(owners.items()):
            if len(candidates)==1:
                guid = next(iter(candidates))
                info.setdefault("inferred",{})[key] = guid
            elif candidates:
                info.setdefault("conflicts",{})[key] = sorted(candidates)[:6]
    return use

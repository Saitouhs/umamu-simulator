"""Resolve the card's own coordinates and bake each distinct item/colour only once."""
import re
import struct

from .anatomy import accessory, body_anchors, materials, mesh_part, world_map
from .rig import IDENTITY, matrix, multiply
from .card import clean, require, unpack, reference, CLOTH, Invalid
from .extensions import variant
from .fit import indices
from .prefab import Prefab
from .resources import present, UnqualifiedResource
from .schema import DEFAULT,SLOTS,dye_signature,garment_id,stamp


def active_meshes(lib,root,part):
    # KK keeps multiple wearing states under one root. The active state uses
    # the A renderers and common parts. A bare suffix alone can be a colour name.
    records=list(lib.renderers(root,hide_unassigned=True))
    names={r[0].casefold() for r in records}
    for record in records:
        name=record[0].casefold()
        if name.endswith(("_b","_c","_d")) and (name[:-1]+"a" in names or name[:-2] in names):
            continue
        if name.endswith(("_low","_half","_shadow","_shadowcaster")):
            continue
        if "_emblem" in name and not part.get("emblemeId2" if name.endswith("_02") else "emblemeId",0):
            continue
        optional=re.search(r"_op(?:tion)?_?([12])?(?:_[a-d])?$",name)
        if optional and part.get("hideOpt",[False,False])[int(optional[1] or 1)-1]:
            continue
        yield record


def layers(r,source,parts,coord):
    slot=source["_category"]
    number=int(source["ID"])
    if slot==105 and source["_guid"]=="stock" and number in (1,2):
        start=200 if number==1 else 210
        return [r.row(start+i,n,coordinate=coord) for i,n in enumerate(parts)]
    return [source]


def clothing_row(r,coord,slot,number):
    return r.row(105+min(slot,7),number,coordinate=coord,
                 prop=f"outfit{coord}.ChaFileClothes.Clothes"+CLOTH[slot])


def preflight(r,previous=None):
    """Check only required rows and prefab files, before creating a painter.

    Image columns may refer to virtual PNGs, embedded materials or unused
    colour channels. They are not unconditional UnityFS dependencies.
    """
    info=r.info
    raw=info["_parts"]
    where="身体"
    try:
        if not previous:
            owner=raw.get("body_source")
            if owner:
                r.check_bundle(owner["file"],info["references"]["body"]["guid"])
            else:
                r.check_bundle("chara/oo_base.unity3d","stock")
            where="头部"
            r.check_asset(r.row(100,raw["face"]["headId"],role="face"))
            for i,part in enumerate(raw["hair"]["parts"]):
                where=f"发型槽 {i+1}"
                row=r.row(101+i,part["id"],role="hair"+(str(i) if i else ""))
                if row.get("MainData") not in ("0","","p_dummy"):
                    r.check_asset(row)

        for coord in info["coordinates"]:
            i=coord["index"]
            if ("loaded" in info and i not in info["loaded"] or
                    previous and not previous["presets"][i+1].get("deferred")):
                continue
            label=f"第 {i+1} 套「{coord['name']}」"
            for j,number in enumerate(coord["ids"]):
                if number:
                    where=label+" · "+SLOTS[j]
                    source=clothing_row(r,i,j,number)
                    for row in layers(r,source,coord["split"],i):
                        if row.get("MainData") not in ("0","","p_dummy"):
                            r.check_asset(row)
            for slot,part in enumerate(raw["accessories"][i]):
                cat,number=part["type"],part["id"]
                if cat in (-1,120):
                    continue
                where=label+f" · 饰品槽 {slot+1}"
                if r.orphan(cat,number,"饰品",coordinate=i,part=slot):
                    continue
                row=r.row(cat,number,coordinate=i,part=slot)
                if row.get("MainData")!="p_dummy":
                    r.check_asset(row)
    except UnqualifiedResource as exc:
        raise UnqualifiedResource(exc.category,exc.number,exc.candidates,location=where) from exc
    except Invalid as exc:
        raise Invalid(f"资源预检 · {where} · {exc}") from exc


def bind_center(a):
    # Rest position of a rigid joint from the inverse bind matrix.
    return tuple(-sum(a[k+axis]*a[k+3] for k in (0,4,8)) for axis in range(3))


def hang_joint(rig,driver):
    # Give a hanging panel a translation anchor on its driver. At bind time
    # the matrices coincide, at runtime the cloth keeps its vertical axis.
    name="KKDrape_"+rig["kk_names"][driver]
    if name in rig["kk_names"]:
        return rig["kk_names"].index(name)
    index=len(rig["kk_names"])
    rig["kk_names"].append(name)
    rig["parents"].append(driver)
    rig["local"].append((0.,0.,0.,0.,0.,0.,1.,1.,1.,1.))
    full=rig["full"]
    full["names"].append(name)
    full["parents"].append(full["ids"].index(driver))
    full["ids"].append(index)
    return index


def fill_weight_gaps(mesh):
    """Interpolate completely unweighted seams using their own triangle neighbours."""
    missing={i for i,wt in enumerate(struct.iter_unpack("<4f16x",mesh.weights)) if not any(wt)}
    if not missing:
        return 0
    weights=bytearray(mesh.weights)
    neighbours={j:set() for j in missing}
    for surface in mesh.faces:
        for offset in range(0,len(surface),3):
            tri=surface[offset:offset+3]
            for j in tri:
                if j in missing:
                    neighbours[j].update(tri)
    count=len(missing)
    front={j for j in missing if neighbours[j]-missing}
    while front:
        for j in front:
            summed={}
            for k in sorted(neighbours[j]-missing):
                require(k<mesh.count,"衣物三角形编号越界")
                row=struct.unpack_from("<4f4I",weights,32*k)
                for index,value in zip(row[4:],row[:4]):
                    if value>0:
                        summed[index]=summed.get(index,0.)+value
            chosen=sorted(summed,key=lambda k:(-summed[k],k))[:4]
            total=sum(summed[k] for k in chosen)
            require(total>0,"衣物邻接点没有有效权重")
            pad=[0]*(4-len(chosen))
            struct.pack_into("<4f4I",weights,32*j,*[summed[k]/total for k in chosen],
                             *pad,*chosen,*pad)
        missing-=front
        front={k for j in front for k in neighbours[j] if k in missing}
    require(not missing,"服装存在没有任何权重的独立网格")
    mesh.weights=weights
    return count


def bind_garment(r,lib,root,mesh,bones,label):
    # Some zipmods attach dynamic chains at runtime instead of parenting them
    # to body joints. Recover those groups from the authored hierarchy/binds.
    filled=fill_weight_gaps(mesh)
    if filled:
        r.info.setdefault("approximations",[]).append(
            f"{label} 的 {filled} 个顶点缺少蒙皮权重，已按相邻三角面插值")
    rig=r.db["rig"]
    names=rig["kk_names"][:rig.get("body_joints")]
    tree=lib.branch(root)
    chains={}
    for i,t in enumerate(bones):
        branch=t
        while t and tree[t][0] not in names:
            if re.search(r"(?:^|_)attach_[lr]$",tree[t][0],re.I):
                branch=t
            t=tree[t][1]
        if not t:
            chains.setdefault(branch,[]).append(i)
    drapes={}
    if chains:
        centers=[bind_center(row) for row in mesh.bind]
        drivers=[(i,t) for i,t in enumerate(bones) if tree[t][0] in names and
                 tree[t][0].startswith(("cf_s_","cf_j_","cf_d_"))]
        require(drivers, "衣物没有可用的身体绑定点 "+label)
        def nearest(point):
            return min(drivers,key=lambda pair:sum((x-y)**2 for x,y in zip(centers[pair[0]],point)))
        for chain in chains.values():
            top=max(chain,key=lambda i:centers[i][1])
            k,t=nearest(centers[top])
            drop=centers[top][1]-min(centers[i][1] for i in chain)
            hanging=len(chain)>=3 and drop>.08 and "arm" in tree[t][0]
            for i in chain:
                if hanging:
                    drapes[i]=tree[t][0]
                else:
                    k,t=nearest(centers[i])
                bones[i]=t
                mesh.bind[i]=mesh.bind[k]
        count=sum(map(len,chains.values()))
        note=f"{label} 的 {count} 个动态挂点采用服装绑定姿势"
        if drapes:
            note+=f"，其中 {len(drapes)} 个使用下垂近似"
        r.info.setdefault("approximations",[]).append(note)
    ids=indices(rig,lib,bones,graft=True)
    for i in drapes:
        ids[i]=hang_joint(rig,ids[i])
    return ids


def paired_bottom(info,coord,source):
    """A coat can have skirt bones while its matching bottom is separate."""
    native=info["coordinates"][coord]["ids"][1]
    if not native or source["_guid"]=="stock" or source.get("Coordinate")=="2":
        return False
    ref=reference(info,106,native,coordinate=coord,prop=f"outfit{coord}.ChaFileClothes.ClothesBot")
    return bool(ref and ref.get("migration",ref)["guid"]==source["_guid"])


def garment(r,palette,row,slot,part,split,coord,key,*,paired=False):
    options=[7,8] if slot>=7 else [slot]
    meta=dict(slot=slot,native=part["id"],label=row["Name"],fit="",options=options)
    rows=layers(r,row,split,coord)
    if slot==0:
        meta.update(whole=row.get("Coordinate")=="2",no_inner=row.get("NotBra")=="1",split=split)
        for field,dest in (("OverBodyMask","body_mask"),("OverBraMask","inner_mask")):
            mask=next((layer for layer in rows if present(layer.get(field))),None)
            if dest!="inner_mask" or not meta["no_inner"]:
                coverage=palette.mask(mask,field,coord)
                if coverage:
                    meta[dest]=coverage
    elif slot==1:
        meta["covers_shorts"]=row.get("Coordinate")=="2"
    elif slot==2:
        meta["no_shorts"]=row.get("Coordinate")=="2"
    cover=next((layer for layer in rows if present(layer.get("OverInnerMask"))),None)
    pieces=[]
    names=set()
    for layer in rows:
        if layer["MainData"] in ("0","","p_dummy"):
            continue
        lib=Prefab(r.asset(layer))
        root=lib.root(layer["MainData"])
        for record in active_meshes(lib,root,part):
            n=record[0]
            desc,bones=mesh_part(lib,record)
            mesh=desc["_mesh"]
            if n=="o_body_a":
                # Some boots reuse the manufacturer's default renderer name.
                # Do not import another body under the wardrobe body slot.
                require(slot>=7 and mesh.count>0 and
                        max(v[0][1] for v in mesh.points())<1.05,
                        "衣物预制体包含完整身体 "+row["Name"])
                n=desc["name"]="kk_footwear_"+str(slot)
            if not record[3]:
                # A rigid renderer in a garment follows its prefab parent joint.
                tree=lib.branch(root)
                t=record[1]
                m=IDENTITY
                while t and tree[t][0] not in r.db["rig"]["kk_names"]:
                    m=multiply(matrix(tree[t][2]),m)
                    t=tree[t][1]
                require(t,"无骨骼的衣物网格没有可识别的挂点 "+n)
                desc.update(attach=r.db["rig"]["kk_names"].index(tree[t][0]),relative=[m])
            else:
                desc["bones"]=bind_garment(r,lib,root,mesh,bones,n)
            # A long coat can use the same movement chain as a one-piece
            # dress. Respect an explicit separate pair in its own MOD.
            custom=slot==0 and any(lib.node(t)[0].startswith("Sp_Hi_MSkirt0_") for t in bones)
            if custom:
                meta.update(whole=not paired,fit="kk-school01")
            if n in names:
                desc["name"]=n+"_"+str(len(pieces))
            names.add(desc["name"])
            for i,mat in materials(lib,record,mesh):
                pixels=palette.cloth(layer,lib.book,mat,n,part,cover,coord,slot)
                desc["materials"].append(palette.material(n,pixels))
            pieces.append(desc)
    require(pieces,"服装没有可显示的网格 "+row["Name"])
    return dict(key=key,meta=meta,parts=pieces)


def display_bits(hidden,shoe,top,lower,inside):
    visible=(511 & ~hidden) & ~(1<<(15-shoe))
    if visible&1:
        if top.get("whole"):
            visible &= ~2
        if top.get("no_inner"):
            visible &= ~4
    if (visible&2 and lower.get("covers_shorts")) or (visible&4 and inside.get("no_shorts")):
        visible &= ~8
    return visible


def uniform_hair(entries, native):
    """Choose a single coordinate's hair, including multipart accessory wigs."""
    # Dummy head items may deliberately suppress a full set of base hair.
    bald=any(hide and not key for key,_,_,hide,_ in entries)
    keep=[]
    suppress=False
    for key,part,row,hide,customized in entries:
        if not key:
            continue
        socket=part.get("parentKey") or row.get("Parent","")
        if not socket.startswith(("a_n_hair","a_n_head")):
            continue
        # Trust the actual mount over the listed category: KK accessories
        # can be moved to arbitrary bones. Never bring along a wrist prop,
        # glasses, tail or a bag just because it shares a mod with the hair.
        hair=socket.startswith("a_n_hair") or part["type"]==121 or customized
        if not hair and row["_guid"]!="stock":
            # Full wigs may have opaque names and no HairAccessoryCustomizer
            # record. When the head has no base hair retain its head assembly.
            description=" ".join(row.get(f,"") for f in ("Name","MainData","MainAB")).casefold()
            hair=not native or bald or any(s in description for s in ("hair","髪","付け毛","ヘア","发型","髮"))
        if hair and key not in keep:
            keep.append(key)
            suppress |= hide
    return keep, bool(keep) and (bald or suppress)


def _possible_hair(info, i):
    raw=info["_parts"]
    for slot,part in enumerate(raw["accessories"][i]):
        if part["type"] in (-1,120):
            continue
        socket=part.get("parentKey") or ""
        if (part["type"]==121 or socket.startswith(("a_n_hair","a_n_head")) or
                (i,slot) in raw.get("hair_options",{})):
            return True
    return False


def plan(r,palette,blocks,anchors,report,previous=None):
    info=r.info
    templates=r.db["garments"]
    stock={v["key"]:v for v in templates.values()}
    requirements={k:(stock[k],[]) for k in DEFAULT}
    presets=[dict(label="KK 默认校服",items=list(DEFAULT),shoe=8,hidden=48,extras=[])]
    extras={}
    hair_sets={}
    variant_keys={}
    if previous:
        presets[0]=previous["presets"][0].copy()
        presets[0].pop("pending_hair",None)
        for key,row in previous["items"].items():
            requirements[key]=(dict(meta=row,reused=True),list(row.get("from_card",[])))
            if row.get("variant"):
                variant_keys[row["variant"]]=key
        extras=dict.fromkeys(previous["accessories"])
        if "hair_coordinate" in presets[0]:
            hair_sets[presets[0]["hair_coordinate"]]=(presets[0]["extras"],presets[0]["hide_hair"])
    body_mounts=False
    for coord,raw in zip(info["coordinates"],blocks,strict=True):
        i=coord["index"]
        if previous and not previous["presets"][i+1].get("deferred"):
            presets.append(previous["presets"][i+1])
            continue
        if "loaded" in info and i not in info["loaded"]:
            presets.append(dict(label=coord["name"]+"  ·  原卡",coordinate=i,ids=coord["ids"],
                                block=coord["sha256"],deferred=True))
            continue
        report(31+i*13//len(blocks),"正在装配 "+coord["name"])
        part_list=clean(unpack(raw))["parts"]
        split=coord["split"]
        keys=list(DEFAULT)
        hidden=0
        for j,part in enumerate(part_list):
            native=part["id"]
            if not native:
                if not (j==1 and not hidden&1 and requirements[keys[0]][0]["meta"]["whole"]):
                    hidden |= 1<<j
                continue
            if i==info["selected"] and info["states"][j]>=2:
                hidden |= 1<<j
            cat=105+min(j,7)
            source=clothing_row(r,i,j,native)
            if all(layer.get("MainData") in ("0","","p_dummy")
                   for layer in layers(r,source,split,i)):
                # A composite sailor/jacket slot can have all three subparts
                # explicitly set to None. Keep a selectable, hidden slot.
                hidden |= 1<<j
                continue
            lookup=garment_id(j,native,split)
            extras_for_slot=variant(info,1,i,j)
            alternate=bool(extras_for_slot) or any(ref.get("field","").startswith(f"outfit{i}.") and
                          ref["category"] in (200,201,202,210,211,212,430,431)
                          for ref in info["references"].values())
            item=templates.get(lookup) if source["_guid"]=="stock" and not alternate else None
            sig=dye_signature(part)
            suppressed=(j==3 and not hidden&4 and requirements[keys[2]][0]["meta"]["no_shorts"])
            if item and (sig in item["dyes"] or suppressed):
                key=item["key"]
            else:
                origins={ref["field"].split(".",1)[-1]:ref["guid"] for ref in info["references"].values()
                         if ref.get("field","").startswith(f"outfit{i}.") and ref["category"] in (cat,200,201,202,210,211,212,430,431)}
                paired=j==0 and paired_bottom(info,i,source)
                identity=[lookup,sig,source["_guid"],source["ID"],origins,extras_for_slot]
                token=stamp(identity+["paired"] if paired else identity)
                if token not in variant_keys:
                    key=f"slot-{j}-"+token[:16]
                    item=garment(r,palette,source,j,part,split,i,key,paired=paired)
                    # Reserve the old indoor-school alias for coordinate 0 so
                    # opening another outfit first cannot steal its bookmark.
                    if (item["meta"]["fit"]=="kk-school01" and "school01" not in requirements
                            and ("loaded" not in info or i==0)):
                        key=item["key"]="school01"
                    variant_keys[token]=key
                    item["meta"]["source"]=dict(guid=source["_guid"],category=cat,id=native,coordinate=i)
                    item["meta"]["dye"]=sig
                    if "loaded" in info:
                        item["meta"]["variant"]=token
                else:
                    key=variant_keys[token]
                    item=requirements[key][0]
            keys[j]=key
            requirements.setdefault(key,(item,[]))[1].append(i)
        visible=display_bits(hidden,info["shoe"],*(requirements[k][0]["meta"] for k in keys[:3]))
        require(all(not visible&(1<<j) or requirements[k][0]["meta"]["native"]==coord["ids"][j]
                    for j,k in enumerate(keys)),"原卡显隐和资源编号不匹配")
        adornments=[]
        mounted=[]
        hide_hair=False
        for slot,part in enumerate(info["_parts"]["accessories"][i]):
            if part["type"] in (-1,120):
                continue
            if r.orphan(part["type"],part["id"],"饰品",coordinate=i,part=slot):
                continue
            row=r.row(part["type"],part["id"],coordinate=i,part=slot)
            hide=row.get("HideHair")=="1" and part["type"]==122
            hide_hair|=hide
            if row.get("MainData")=="p_dummy":
                mounted.append((None,part,row,hide,False))
                continue
            token="acc-"+stamp([part,row["_guid"],row["ID"],variant(info,2,i,slot)])[:16]
            if token not in extras:
                if not body_mounts:
                    anchors.update(body_anchors(r))
                    body_mounts=True
                label,pieces=accessory(r,palette,anchors,part,slot,i)
                if not pieces:
                    continue
                extras[token]=(label,pieces)
            if token not in adornments:
                adornments.append(token)
            customized=(i,slot) in info["_parts"].get("hair_options",{})
            mounted.append((token,part,row,hide,customized))
        hair,hidden_base=uniform_hair(mounted,info["_parts"]["native_hair"])
        if hair:
            hair_sets[i]=(hair,hidden_base)
        presets.append(dict(label=coord["name"]+"  ·  原卡",items=keys,hidden=hidden,shoe=info["shoe"],
                            coordinate=i,ids=coord["ids"],block=coord["sha256"],native_visible=visible,extras=adornments,hide_hair=hide_hair))
    source=info["selected"]
    if source not in hair_sets and not info["_parts"]["native_hair"] and hair_sets:
        # Some cards only put a wig on the first everyday coordinate.
        source=min(hair_sets)
    if source in hair_sets:
        hair,hidden_base=hair_sets[source]
        presets[0].update(extras=hair,hide_hair=hidden_base,hair_coordinate=source)
    elif not info["_parts"]["native_hair"] and "loaded" in info:
        # A wig on another outfit should only cost a conversion when the
        # user actually asks for the fallback school uniform.
        for i,row in enumerate(presets[1:]):
            if row.get("deferred") and _possible_hair(info,i):
                presets[0]["pending_hair"]=i
                break
    return [(k,*v) for k,v in requirements.items()],presets,extras

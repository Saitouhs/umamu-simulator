"""Bind the selected Koikatu body, face, hair and coordinate accessories."""
import math

from .assets import Mesh, Stream
from .card import require, Invalid
from .fit import indices
from .extensions import adjust
from .prefab import Prefab, pointer, pointers
from .rig import IDENTITY,matrix,multiply
from .shape import rotation,signed


def world_map(tree,overrides=None,base=IDENTITY):
    values={0:base}
    overrides=overrides or {}
    def visit(t,depth=0):
        if t not in values:
            require(t in tree and depth<200,"预制体节点的父级无效")
            name,parent,trs,_=tree[t]
            values[t]=multiply(visit(parent,depth+1),matrix(overrides.get(name,trs)))
        return values[t]
    for t in tree:
        visit(t)
    return values


def facial_pose(tree, animation, table, controls):
    """Sample only the TRS components enabled by KK's cf_customhead mapping."""
    require(len(controls)==52,"角色卡头部参数数量有误")
    f=Stream(animation)
    count=f.u()
    require(1<=count<=2048,"头部曲线数量无效")
    curves={}
    for i in range(count):
        label=bytes(f.take(f.take(1)[0])).decode("utf8")
        size=f.u()
        require(2<=size<=512,"头部轨道长度无效")
        curves[label]=[f.read("<i9f")[1:] for _ in range(size)]
    targets={name:list(trs) for name,_,trs,_ in tree.values()}
    angles={}
    for line in table.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        key,name,*mask=line.split("\t")
        if name not in curves or name not in targets:
            continue
        v=controls[int(key)]
        keys=curves[name]
        step=v*(len(keys)-1)
        i=max(0,min(len(keys)-2,int(step)))
        tr=targets[name]
        for axis,flag in enumerate(mask[:9]):
            if flag=="0":
                continue
            start=keys[i][axis]
            delta=keys[i+1][axis]-start
            if 3<=axis<6:
                angles.setdefault(name,list(keys[len(keys)//2][3:6]))[axis-3]=start+signed(delta)*(step-i)
            else:
                tr[axis if axis<3 else axis+1]=start+delta*(step-i)
    for name,euler in angles.items():
        targets[name][3:7]=rotation(*euler)
    return targets


def mesh_part(lib,record):
    name,node,key,bones,materials=record
    mesh=Mesh(lib.book.entry(key,43).buf)
    bones=bones[:len(mesh.bind)] if bones else [node]
    require(len(mesh.bind)==len(bones) and all(bones),"缺少网格骨骼绑定 "+name)
    return dict(name=name,mesh=mesh.name,count=mesh.count,_mesh=mesh,materials=[]),bones


def materials(lib,record,mesh):
    keys=record[4]
    for i in range(len(mesh.faces)):
        yield i,lib.material(keys[min(i,len(keys)-1)])


def body(r,palette):
    owner=r.info["_parts"].get("body_source")
    if owner:
        book=r.book(owner["file"],r.info["references"]["body"]["guid"])
        prefab=owner["asset"]
    else:
        book=r.book("chara/oo_base.unity3d")
        prefab="p_cf_body_00" if r.info["body_guid"]=="stock-f" else "p_cm_body_00"
    lib=Prefab(book)
    root=lib.root(prefab)
    candidates=[rec for rec in lib.renderers(root) if rec[0]=="o_body_a"]
    require(len(candidates)==1,"所选身体不包含唯一的主网格 "+prefab)
    spec,bones=mesh_part(lib,candidates[0])
    spec["bones"]=indices(r.db["rig"],lib,bones,graft=True)
    skin=palette.skin()
    spec["materials"]=[skin]*len(spec["_mesh"].faces)
    r.info["body_asset"]=prefab
    return spec


def hair_length(lib,root,tree,length):
    # Serialized ChaCustomHairComponent. Match the schema and local transforms,
    # not a MonoScript ID. Ignore any other MonoBehaviours (including physics).
    game=pointer(lib.book.entry(root,4))
    for key in lib.obj(game)[1][1:]:
        if lib.book.records.get(key,(0,))[0]!=114:
            continue
        raw=lib.book.entry(key,114)
        try:
            raw.take(28)
            raw.string()
            renderers=pointers(raw)
            if not renderers or any(lib.book.records.get(k,(0,))[0] not in (23,137) for k in renderers):
                continue
            pointers(raw)
            nodes=pointers(raw)
            if not nodes or not all(k in tree for k in nodes) or raw.u()!=len(nodes):
                continue
            base=raw.read("<%df"%len(nodes))
            add,rate=raw.read("<ff")
            raw.array(16,256)
            if len(raw.buf)-raw.p!=8 or not all(math.isfinite(v) and abs(v)<2 for v in (*base,add)):
                continue
            overrides={}
            for k,y in zip(nodes,base):
                name,_,trs,_=tree[k]
                updated=list(trs)
                updated[1]=y+add*max(0.,min(1.,length))
                overrides[name]=updated
            return overrides
        except (Invalid,UnicodeError):
            continue
    return {}


def portrait(r,palette):
    raw=r.info["_parts"]
    face=raw["face"]
    head=r.row(100,face["headId"],role="face")
    r.info["head_guid"]=head["_guid"]
    book=r.asset(head)
    lib=Prefab(book)
    t=lib.root(head["MainData"])
    tree=lib.branch(t)
    anim=dict(book.text_assets()).get(head.get("ShapeAnime"))
    # Some authored meshes bake the face in model space and retain the stock
    # control rig for attachment points only.
    primary=next((rec for rec in lib.renderers(t) if rec[0]=="cf_O_face"),None)
    require(primary is not None,"卡片头部预制体缺少 cf_O_face")
    authored=len(primary[4])>1 and bool(lib.material(primary[4][0])["textures"].get("_MainTex"))
    if anim and not authored:
        table=dict(r.book("list/customshape.unity3d").text_assets())["cf_customhead"]
        changes=facial_pose(tree,anim,table,face["shapeValueFace"])
        r.info["face_method"]="kk-head-curves"
    else:
        changes={}
        r.info["face_method"]="prefab"
    adjust(r.info,((n,trs) for n,_,trs,_ in tree.values()),changes)
    poses=world_map(tree,changes)
    normals=None
    if any(0. in trs[-3:] for trs in changes.values()):
        # Some ABMX face scales intentionally collapse an ear or a small
        # surface. Use its undeformed axis for the normal, not the vertex.
        nonzero={n:[*trs[:-3],*(v or 1. for v in trs[-3:])] for n,trs in changes.items()}
        normals=world_map(tree,nonzero)
    anchors={name:(r.db["rig"]["head"],poses[x]) for x,(name,*_) in tree.items() if name.startswith("a_n_")}
    parts=[]
    for rec in lib.renderers(t):
        n=rec[0]
        if n not in ("cf_O_face","cf_O_mayuge","cf_Ohitomi_L02","cf_Ohitomi_R02"):
            if authored or n not in ("cf_O_eyeline","cf_O_eyeline_low","cf_Ohitomi_L","cf_Ohitomi_R","cf_O_noseline"):
                continue
        spec,bones=mesh_part(lib,rec)
        spec["relative"]=[poses[b] for b in bones]
        if normals:
            spec["normal_pose"]=[normals[b] for b in bones]
        for i,mat in materials(lib,rec,spec["_mesh"]):
            pixels=palette.face_part(head,book,mat,n,i)
            spec["materials"].append(palette.material(n,pixels,double=False,cutoff=.34))
        parts.append(spec)
    # The hair follows the shaped upper face, including its scale and origin.
    hair_parent=next((poses[k] for k,(n,*_) in tree.items() if n=="cf_J_FaceUp_ty"),IDENTITY)
    # A nonzero KK hair ID can still be a no-hair placeholder.
    face_parts=len(parts)
    # Each hair slot has its own GUID and authored transform.
    for index,part in enumerate(raw["hair"]["parts"]):
        row=r.row(101+index,part["id"],role="hair"+(str(index) if index else ""))
        if row["MainData"] in ("0","","p_dummy"):
            continue
        book=r.asset(row)
        lib=Prefab(book)
        t=lib.root(row["MainData"])
        tree=lib.branch(t)
        placed=matrix([*part.get("pos",[0.]*3),*rotation(*part.get("rot",[0.]*3)),*part.get("scl",[1.]*3)])
        changes=hair_length(lib,t,tree,part.get("length",0.))
        adjust(r.info,((n,trs) for n,_,trs,_ in tree.values()),changes)
        matrices=world_map(tree,changes,multiply(hair_parent,placed))
        for rec in lib.renderers(t):
            n=rec[0]
            spec,bones=mesh_part(lib,rec)
            spec["relative"]=[matrices[b] for b in bones]
            spec["rigid_pose"]=matrices[rec[1]]
            for i,mat in materials(lib,rec,spec["_mesh"]):
                replacement=palette.replacement(3,r.info["selected"],index,mat)
                pixels=palette.render(replacement) if replacement else palette.hair(book,mat,n,part)
                surface=palette.material(n,pixels,cutoff=.35)
                # Some custom heads bake the frame in the main hair mesh and
                # keep a separate thin transparent lens surface.
                if n.startswith("cf_hair") and spec["_mesh"].secondary:
                    if "gloss" not in palette.cache:
                        gloss=r.row(433,raw["hair"].get("glossId",0))
                        image=palette.render(r.image(gloss,"MainTex"))
                        palette.cache["gloss"]=palette.material("gloss",image)
                    surface["gloss"]=palette.cache["gloss"]
                if "_alpha" in n.casefold() and spec["count"]<256:
                    surface["opacity"]=.09
                spec["materials"].append(surface)
            parts.append(spec)
    raw["native_hair"]=len(parts)>face_parts
    return parts,anchors


def body_anchors(r):
    lib=Prefab(r.book("chara/oo_base.unity3d"))
    tree=lib.branch(lib.root("p_cf_body_bone"))
    by_name={n:i for i,n in enumerate(r.db["rig"]["kk_names"])}
    anchors={}
    for t,(name,*_) in tree.items():
        if name in by_name:
            anchors[name]=(by_name[name],IDENTITY)
            continue
        if not name.startswith(("a_n_","cf_j_","cf_s_","cf_d_")):
            continue
        m=IDENTITY
        while t and tree[t][0] not in by_name:
            _,parent,trs,_=tree[t]
            m=multiply(matrix(trs),m)
            t=parent
        if t:
            anchors[name]=(by_name[tree[t][0]],m)
    return anchors


def accessory(r,palette,anchors,part,slot,coord):
    row=r.row(part["type"],part["id"],coordinate=coord,part=slot)
    if row.get("MainData")=="p_dummy":
        return row["Name"],[]
    point=part.get("parentKey") or row.get("Parent")
    require(point in anchors,"饰品挂点无法定位 "+str(point)+" · "+row.get("Name",""))
    attach,offset=anchors[point]
    book=r.asset(row)
    lib=Prefab(book)
    t=lib.root(row["MainData"])
    tree=lib.branch(t)
    hair=r.info["_parts"].get("hair_options",{}).get((coord,slot))
    if hair:
        r.info["_parts"].setdefault("used_hair",set()).add((coord,slot))
    overrides=hair_length(lib,t,tree,hair[1]) if hair and hair[1]>0 else {}
    offsets=part.get("addMove",[])
    for j,move in enumerate(("N_move","N_move2")):
        if len(offsets)==3 and len(offsets[2])>=3*j+3:
            pos,rot,scale=offsets[2][3*j:3*j+3]
            overrides[move]=[*(p*.01 for p in pos),*rotation(*rot),*scale]
    adjust(r.info,((n,trs) for n,_,trs,_ in tree.values()),overrides,10+slot)
    poses=world_map(tree,overrides,offset)
    rotations=None
    if any(0. in row[-3:] for row in overrides.values()):
        # A paired ornament can collapse just one subpart via N_move2.
        # Preserve the original rotation for normals at its seam.
        uncollapsed={key:[*value[:-3],*(s or 1. for s in value[-3:])]
                     for key,value in overrides.items()}
        rotations=world_map(tree,uncollapsed,offset)
    specs=[]
    collapsed=False
    for rec in lib.renderers(t):
        n=rec[0]
        spec,bones=mesh_part(lib,rec)
        relative=[poses[b] for b in bones]
        # A zero N_move scale hides a prop in this coordinate. It has no
        # drawable surface and no normal transform, just like a hidden slot.
        if all(all(m[j]==0. for j in (0,1,2,4,5,6,8,9,10)) for m in relative):
            collapsed=True
            continue
        spec.update(attach=attach,relative=relative,rigid_pose=poses[rec[1]])
        if rotations:
            spec["normal_pose"]=[rotations[b] for b in bones]
        for i,mat in materials(lib,rec,spec["_mesh"]):
            colors=part["color"]
            if hair and hair[0]:
                origin=r.info["_parts"]["hair"]["parts"][0]
                colors=[origin[k] for k in ("baseColor","startColor","endColor")]+colors[3:]
            replacement=palette.replacement(2,coord,slot,mat)
            if len(colors)>3 and "lens" in (n+" "+mat["name"]).casefold():
                lens=colors[3]
                pixels=palette.tint(replacement or palette.linked(book,mat),[*lens[:3],1.])
                surface=palette.material(n,pixels,double=False)
                surface["opacity"]=max(0.,min(1.,lens[3]))
            else:
                pixels=palette.render(replacement) if replacement else palette.cosmetic(book,mat,colors)
                surface=palette.material(n,pixels)
            spec["materials"].append(surface)
        specs.append(spec)
    require(specs or collapsed,"饰品没有可用网格 "+row["Name"])
    return row["Name"],specs

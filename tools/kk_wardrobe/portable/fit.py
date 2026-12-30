"""Resolve install bones, per-MOD attachments and renderers without a Unity runtime."""
from .card import require
from .layout import gltf_layout
from .prefab import Prefab
from .rig import IDENTITY, matrix, multiply
from .shape import animation, IDENTITY_TRS


def base_rig(archive, categories):
    lib = Prefab(archive)
    tree = lib.branch(lib.root("p_cf_body_bone"))
    transforms = {value[0]:t for t,value in tree.items()}
    require(len(transforms)==len(tree), "KK 本体骨骼重名")
    names = ["KK", "KK | body and coordinates", "chaF_000", "BodyTop"]
    parents = [-1,0,1,2]
    local = [IDENTITY_TRS]*4
    index = {0:3}
    def visit(t):
        if t not in index:
            n,parent,trs,_ = tree[t]
            parents.append(visit(parent))
            index[t] = len(names)
            names.append(n)
            local.append(trs)
        return index[t]
    head = visit(transforms["cf_s_head"])
    for n,t in transforms.items():
        if n.startswith("cf_j_") and not n.startswith("cf_j_tang_"):
            visit(t)
    for n,t in transforms.items():
        if ((n.startswith("cf_s_") and not n.startswith("cf_s_bnipacc"))
                or n in ("cf_d_hand_L","cf_d_hand_R","cf_d_kneeF_L","cf_d_kneeF_R")):
            visit(t)
    require(len(names)==271, "该 KK 版本的女性骨架尚未适配")
    labels, links, _ = gltf_layout(dict(mount=head,joints=[
        dict(name=n,parent=p) for n,p in zip(names,parents,strict=True)]))
    layout = dict(names=labels,parents=links,ids=list(range(len(names)))+[-1,-1])
    tracks = animation(dict(archive.text_assets())["cf_anmShapeBody"],categories)
    return dict(kk_names=names,parents=parents,local=local,tracks=tracks,standard=layout,head=head)


def indices(rig, lib, bones, *, graft=False):
    """Only the installed uniform can introduce extra, garment-local joint chains."""
    names = rig["kk_names"]
    by_name = {n:i for i,n in enumerate(names)}
    def visit(t, depth=0):
        require(t and depth<100, "MOD 引用空骨骼或层次过深")
        n,parent,trs,_ = lib.node(t)
        if n not in by_name:
            require(graft, "该 KK 版本缺少骨骼 "+n)
            p = visit(parent, depth+1)
            by_name[n] = len(names)
            names.append(n)
            rig["parents"].append(p)
            rig["local"].append(trs)
            layout = rig["full"]
            if n.startswith("Sp_Hi_MSkirt0_") and n in layout["names"]:
                n = n.replace("Sp_Hi_", "Sp_Slot_", 1)
            layout["names"].append(n)
            layout["ids"].append(len(names)-1)
            layout["parents"].append(layout["names"].index("Hip") if n=="sp_skirt" else layout["ids"].index(p))
            return len(names)-1
        return by_name[n]
    return [visit(t) for t in bones]


def head_parts(sources, profile):
    face, hair = Prefab(sources["face"]), Prefab(sources["hair"])
    parts = []
    # The hair offset is in world units after scaling the mount.
    for n in ("M_Hair", "cf_O_face", "cf_O_mayuge", "cf_Ohitomi_L02", "cf_Ohitomi_R02"):
        is_hair = n=="M_Hair"
        eye = n.startswith("cf_Ohitomi_")
        source = "hair" if is_hair else "face"
        lib = hair if is_hair else face
        mesh,bones,_ = lib.renderer(n,root=profile["rows"][source]["asset"])
        relative = {0:IDENTITY}
        def world(t,depth=0):
            if t not in relative:
                require(depth<100, "头部 MOD 骨骼层次过深")
                _,parent,trs,_ = lib.node(t)
                relative[t] = multiply(world(parent,depth+1),matrix(trs))
            return relative[t]
        piece = dict(name=n,mesh=mesh.name,count=mesh.count,source=source,
                     offset=(0.,.039,.010) if is_hair else (0.,0.,0.),
                     relative=[world(t) for t in bones],materials=[])
        for i in range(len(mesh.faces)):
            if eye:
                asset = profile["rows"]["left" if n.endswith("_L02") else "right"]["asset"]
                mat = dict(name="eye",double=False,input="iris",curve="eye",texture=asset,cutoff=.38)
            elif is_hair:
                mat = dict(name=n,double=False,input="hair",texture="hair_diff",curve="rgb")
            else:
                texture = "saitou_uma1001_completeface_v5_ps_nojaw_1001_face"
                if n=="cf_O_face" and i==3:
                    texture += "_neutral_jaw"
                mat = dict(name="face",double=False,input="face",texture=texture,curve="rgb")
            piece["materials"].append(mat)
        parts.append(piece)
    return parts


def attach(db, info, sources):
    rig = db["rig"]
    head = db["profiles"][info["references"]["face"]["guid"]]
    head["parts"] = head_parts(sources,head)
    lib = Prefab(sources["body"])
    mesh,bones,_ = lib.renderer("o_body_a",root="p_cf_body_00")
    material = dict(name="o_body_a",double=True,input="skin",cutoff=.5)
    db["bodies"][info["body_guid"]]["piece"] = dict(name="o_body_a",mesh=mesh.name,
        count=mesh.count,bones=indices(rig,lib,bones),materials=[material])
    if "school" not in sources.provenance:
        return
    lib = Prefab(sources["school"])
    mesh,bones,_ = lib.renderer("uma_school_s_top",root=db["school"]["asset"])
    rig["full"] = {k:v.copy() for k,v in rig["standard"].items()}
    mat = dict(name="uma_school_s_top",double=True,input="school",texture="school_s_body",curve="fabric",cutoff=.5)
    piece = dict(name="uma_school_s_top",mesh=mesh.name,count=mesh.count,
                 bones=indices(rig,lib,bones,graft=True),materials=[mat])
    require(len(rig["full"]["ids"])==300, "校服附加骨架与当前版本不匹配")
    row = dict(slot=0,native=db["school"]["id"],label="特雷森校服 · 校内",fit="kk-school01",options=[0],
               whole=True,no_inner=False,split=[0,0,0],
               body_mask=dict(red=True,green=True,texture="uma_school_s_bodymask_kai"),
               inner_mask=dict(red=True,green=True,texture="uma_school_s_bramask_kai"))
    db["garments"]["0/"+str(row["native"])] = dict(key="school01",meta=row,parts=[piece])

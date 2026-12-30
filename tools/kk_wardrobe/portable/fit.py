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
    require(60<=len(names)<=1024, "所选 KK 骨架规模异常")
    labels, links, _ = gltf_layout(dict(mount=head,joints=[
        dict(name=n,parent=p) for n,p in zip(names,parents,strict=True)]))
    layout = dict(names=labels,parents=links,ids=list(range(len(names)))+[-1,-1])
    tracks = animation(dict(archive.text_assets())["cf_anmShapeBody"],categories)
    return dict(kk_names=names,parents=parents,local=local,tracks=tracks,standard=layout,head=head)


def indices(rig, lib, bones, *, graft=False):
    """Append garment-local chains while preserving the body bone remap."""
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

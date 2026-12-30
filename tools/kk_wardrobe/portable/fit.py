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
    """Bind to body joints by name, to garment joints by rest chain.

    Two garments may both call a chain Sp_Hi_MSkirt0_* but parent and
    position it differently. Never move a previous outfit's bind pose.
    """
    names=rig["kk_names"]
    fixed=rig.get("body_joints",len(names))
    by_name={name:i for i,name in enumerate(names)}
    aliases=rig.setdefault("joint_aliases",{})
    variants={(aliases.get(names[i],names[i]),rig["parents"][i],tuple(rig["local"][i])):i
              for i in range(fixed,len(names))}
    mapped={}

    def visit(t, depth=0):
        if t in mapped:
            return mapped[t]
        require(t and depth<100, "MOD 引用空骨骼或层次过深")
        original,parent,trs,_ = lib.node(t)
        if original in by_name and by_name[original]<fixed:
            return by_name[original]
        require(graft,"该 KK 版本缺少骨骼 "+original)
        p=visit(parent,depth+1)
        rest=(original,p,tuple(trs))
        if rest in variants:
            mapped[t]=variants[rest]
            return mapped[t]
        layout=rig["full"]
        require(len(layout["names"])<4096,"衣物骨骼总数超过上限")
        index=len(names)
        tail=""
        if original in by_name:
            tail="_KKVariant"+str(index)
            aliases[original+tail]=original
        name=original+tail
        export=original
        if original.startswith("Sp_Hi_MSkirt0_") and original in rig["standard"]["names"]:
            export=original.replace("Sp_Hi_","Sp_Slot_",1)
        require(name not in by_name and export+tail not in layout["names"],"衣物骨骼重名 "+original)
        by_name[name]=index
        names.append(name)
        rig["parents"].append(p)
        rig["local"].append(trs)
        layout["names"].append(export+tail)
        layout["ids"].append(index)
        layout["parents"].append(layout["names"].index("Hip") if original=="sp_skirt" else layout["ids"].index(p))
        variants[rest]=mapped[t]=index
        return index

    return [visit(t) for t in bones]

"""Evaluate KK's own female body animation tracks in their native bone space.

Only the channel relationships are code. Transform defaults, knots and control
assignments are read from the selected installation. No reference card or
pre-sampled rig file is needed.
"""
from collections import namedtuple
import math
import struct

from .assets import Stream
from .card import Invalid, require
from .rig import IDENTITY, matrix, multiply

Pose = namedtuple("Pose","x y z rx ry rz sx sy sz")
ZERO = (0.,0.,0.,0.,0.,0.,1.,1.,1.)
IDENTITY_TRS = (0.,0.,0.,0.,0.,0.,1.,1.,1.,1.)


def animation(binary, categories):
    source = Stream(binary)
    tracks = {}
    total = source.u()
    require(44 <= total <= 4096, "体型曲线表损坏")
    for _ in range(total):
        length = source.take(1)[0]
        require(0 < length < 128,"不支持的体型曲线名称")
        bone = bytes(source.take(length)).decode("utf8")
        size = source.u()
        require(2 <= size <= 512 and bone not in tracks, "体型采样点无效")
        samples = [source.read("<i9f")[1:] for _ in range(size)]
        require(all(math.isfinite(v) for key in samples for v in key), "体型采样不是有限值")
        tracks[bone] = samples
    require(source.p==len(binary), "体型曲线长度错误")
    mapping = {}
    controls = set()
    for line in categories.decode("utf-8-sig").splitlines():
        if not line.strip():
            continue
        fields = line.split("\t")
        require(len(fields)>=11 and fields[0].isdigit(), "体型类别表格式错误")
        index = int(fields[0])
        bone = fields[1]
        require(index < 44 and bone in tracks and bone.startswith("cf_a_"), "缺少 KK 体型曲线 " + bone)
        controls.add(index)
        label = bone[5:]
        slots = mapping.setdefault(label, {})
        for part,enabled in enumerate(fields[2:11]):
            if enabled == "0":
                continue
            knots = [p[part] for p in tracks[bone]]
            slots.setdefault(str(part), ([], knots))[0].append(index)
    require(controls==set(range(44)), "需要全部 44 项体型曲线")
    return mapping


def signed(angle):
    return (angle+180.)%360.-180.


def read_channels(tracks, sliders, last_changed=None, *, extended=False):
    lo,hi=(-3.,4.) if extended else (0.,1.)
    require(len(sliders)==44 and all(lo<=v<=hi for v in sliders), "需要 44 项有效体型")
    output = {}
    for label,columns in tracks.items():
        row = list(ZERO)
        for col,(owners,keys) in columns.items():
            # A few skirt channels are shared. The last applied control wins.
            control = last_changed if last_changed in owners else owners[-1]
            col = int(col)
            step = sliders[control]*(len(keys)-1)
            j = max(0,min(len(keys)-2,int(step)))
            delta = keys[j+1]-keys[j]
            if 3<=col<=5:
                delta = signed(delta)
            row[col] = keys[j] + delta*(step-j)
        output[label] = Pose(*row)
    return output


def rotation(rx=0., ry=0., rz=0.):
    # Unity eulerAngles are applied Z, X, then Y.
    x,y,z = (math.radians(v)*.5 for v in (rx,ry,rz))
    cx,cy,cz = math.cos(x),math.cos(y),math.cos(z)
    sx,sy,sz = math.sin(x),math.sin(y),math.sin(z)
    return [sx*cy*cz+cx*sy*sz, cx*sy*cz-sx*cy*sz,
            cx*cy*sz-sx*sy*cz, cx*cy*cz+sx*sy*sz]


def deform(transforms, tracks, values, last_changed=None):
    """Map the selected high-resolution fit channels onto the local KK skeleton."""
    a = read_channels(tracks,values,last_changed,extended=any(v<0. or v>1. for v in values))
    local = {k:list(v) for k,v in transforms.items()}

    def set_bone(name, scale=None, angles=None, x=None,y=None,z=None):
        target = local.get("cf_"+name)
        if target is None:
            return
        if scale is not None:
            target[7:10] = scale
        if angles is not None:
            target[3:7] = rotation(*angles)
        if x is not None: target[0]=x
        if y is not None: target[1]=y
        if z is not None: target[2]=z

    h = a["height_aid"]
    set_bone("n_height",a["height"][6:])
    head = a["head"]
    set_bone("s_head",(head.sx*h.sx,head.sy*h.sy,head.sz*h.sz),y=head.y)
    for name in ("neck","spine03","waist02"):
        v = a[name]
        set_bone("s_"+name,(v.sx*h.sx,1.,v.sz*h.sz),() if name!="waist02" else None,
                 y=0. if name=="neck" else None,z=v.z)
    v = a["spine02"]
    support = a["spine02_aid_berry"]
    set_bone("s_spine02",(v.sx*h.sx,1.,v.sz*h.sz*support.sz),z=v.z+support.z)
    middle = a["berry"]
    for name in ("spine01","waist01"):
        v = a[name]
        set_bone("s_"+name,(v.sx*h.sx*middle.sx,middle.sy,v.sz*h.sz*middle.sz),
                 (middle.rx,),y=middle.y+(v.y if name=="spine01" else 0.),z=middle.z+v.z)
    if last_changed is None:  # The frame update follows a complete character load.
        set_bone("d_kokan",z=a["dan"].z)
    for side,sign in (("L",1),("R",-1)):
        suffix = "_"+side
        def both(name, *args, **kw):
            set_bone(name+suffix,*args,**kw)
        both("j_hand",(1.,.9,.9))
        both("s_hand",h[6:])
        shoulder = a["shoulder"]
        for name,out in (("shoulder","s_shoulder02"),("arm","s_arm01")):
            aid = a[name+suffix+"_aid03"]
            base = name=="shoulder"
            both(out,(shoulder.sx if base else 1.,shoulder.sy*h.sy,shoulder.sz*aid.sz*h.sz),
                 x=aid.x+(sign*shoulder.x if base else 0.),y=shoulder.y,z=0. if base else None)
        for name,out in (("arm02","arm02"),("farm01","forearm01"),("farm03","wrist")):
            v=a[name]
            both("s_"+out,(1.,v.sy*h.sy,v.sz*h.sz),
                 y=v.y if name=="arm02" else (0. if name=="farm01" else None),
                 z=v.z if name=="arm02" else None)
        for name,out,last in (("arm03","arm03","02"),("farm02","forearm02","03")):
            first = a[name+"_blend01"]
            end = a[name+"_blend"+last]
            both("s_"+out,(1.,first.sy*end.sy*h.sy,first.sz*end.sz*h.sz),
                 () if name=="farm02" else None,y=0. if name=="arm03" else None)

        v = a["siri"]
        waist = a["waist02"]
        both("s_siri",(v.sx+(waist.sx-1)*.5,v.sy,v.sz+(waist.sz+a["waist01"].sz-2)*.5),
             (v.rx,),x=0.,y=v.y,z=v.z+waist.z*.3)
        for name in ("thigh01","thigh02","thigh03","leg01","leg02"):
            bone = name+suffix
            v = a[bone+"_blend01"] if name=="thigh02" else a[bone]
            extra = a[bone+"_aid"] if name=="thigh01" else (
                a[bone+"_blend03"] if name=="thigh02" else Pose(*ZERO))
            both("s_"+name,(v.sx*extra.sx*h.sx,1.,v.sz*extra.sz*h.sz),
                 (v.rx,0.,v.rz) if name in ("thigh01","thigh03") else None,
                 x=v.x+extra.x if name!="leg02" else None,y=v.y if name=="leg02" else None,
                 z=v.z+(extra.z if name=="thigh02" else 0.))
        both("s_leg03",(a["leg03"].sx,1.,a["leg03"].sz))

        # Preserve the original rest-space alignment of layered upper garments.
        front = a["bust_tz"]
        shift = sum(a[n].z for n in ("bust00_aid03_sz","bust00_aid02_sz","bust_L_ry","bust_ty","bust_rx"))
        both("s_bust00",angles=(a["bust_rx"].rx,),y=a["bust_ty"].y,z=shift)
        for n in (1,2,3):
            joint = "bust0"+str(n)
            size = a[joint+"_size"]
            form = a[joint+"_shape1"]
            angle = a["bust"+suffix+"_ry"].ry+sign*size.ry if n==1 else 0.
            both("d_"+joint,size[6:],(size.rx,angle),x=a["bust"+suffix+"_tx"].x if n==1 else None,
                 y=size.y,z=size.z+(0.,front.z,.5*front.z)[n-1])
            xy = (form.sx,form.sy) if n==1 else (form.sx*front.sx,form.sy*front.sy)
            both("s_"+joint,(*xy,(front.sz,form.sz,1.)[n-1]),(form.rx,sign*form.ry if n<3 else 0.),
                 x=sign*form.x if n<3 else None,y=form.y,z=form.z)
        detail,base = a["bnip01"],a["bnip01_size"]
        tip,size = a["bnip02"],a["bnip02_size"]
        adjust = a["d_bnip01_size"]
        both("d_bnip01",(adjust.sx,adjust.sx,adjust.sz),z=detail.z+base.z)
        both("s_bnip01",tuple(x*y for x,y in zip(detail[6:],base[6:])),z=(.01-detail.z)*1.2)
        both("s_bnip025",(size.sx*1.2/detail.sx,size.sy*1.2/detail.sy,1./detail.sz))
        blend = a["bnip015_size"]
        span = .1+blend.sy*blend.sx
        both("s_bnip015",(span,span,.1+blend.sz*blend.sx),z=.0125+blend.z-detail.z)
        both("s_bnip02",tuple(x*y for x,y in zip(tip[6:],size[6:])),z=.004+tip.z+detail.x+size.z)

    set_bone("d_sk_top",h[6:])
    front,back = a["sk_berry"],a["sk_siri"]
    lift,side = signed(a["sk_thigh01_sz"].rx),signed(a["sk_thigh01_sx"].rx)
    for i in range(8):
        label = f"sk_{i:02d}_"
        v,w = a[label+"00"],a[label+"01"]
        bend = .6*(lift+side) if i%2 else (side if i%4 else lift)
        dx = (0,-.5,-1,0,0,0,1,.5)[i]*front.x + (0,0,.5,1,0,-1,-.5,0)[i]*back.x
        dz = front.z if i in (0,1,7) else (back.z if 3<=i<=5 else 0.)
        rz = v.rx+w.rx+w.rz+bend+(back.rx if 3<=i<=5 else 0.)
        set_bone("d_"+label+"00",angles=(rz,v.ry,v.rz),x=v.x+w.x+dx,z=v.z+w.z+dz)
    return local


def solve(skeleton, values, info=None, normal_world=None):
    try:
        names = skeleton["kk_names"]
        tuned = deform(dict(zip(names,skeleton["local"])),skeleton["tracks"],values)
        if info:
            from .extensions import adjust
            adjust(info,zip(names,skeleton["local"]),tuned,aliases=skeleton.get("joint_aliases"))
        result = []
        collapsed = [n for n in names if 0. in tuned[n][7:]]
        if info and collapsed:
            info["collapsed_bones"] = collapsed
        for name,parent in zip(names,skeleton["parents"],strict=True):
            require(-1<=parent<len(result),"KK 骨架父节点错误")
            trs = tuned[name]
            result.append(multiply(IDENTITY if parent<0 else result[parent],matrix(trs)))
            if collapsed and normal_world is not None:
                # A card can intentionally squash a joint to zero. Its vertices
                # stay collapsed. Restore only the missing direction for shading.
                axes = (*trs[:7],*(v if v else 1. for v in trs[7:]))
                normal_world.append(multiply(IDENTITY if parent<0 else normal_world[parent],matrix(axes)))
        return result
    except (IndexError,KeyError,ZeroDivisionError,ValueError,OverflowError,struct.error) as exc:
        raise Invalid("本机 KK 骨架或体型曲线与已适配版本不一致："+str(exc)) from exc

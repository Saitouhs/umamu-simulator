"""Bake linked KK textures and per-card colours without instantiating game code."""
from .assets import TextureNotFound
from .extensions import CLOTH as LAYER, TOP, note
from .card import CLOTH, Invalid, digest, require
from .paint import fmt_image
from .pixels import color, png, surface
from .resources import present
from .schema import stamp

WHITE = [1.,1.,1.,1.]
PIXEL = (1,1,4,True,b"\xff"*4)


def rgba(values):
    return color([max(0.,min(1.,v)) for v in values])


class Palette:
    def __init__(self,resources,body,painter):
        self.r=resources
        self.info=resources.info
        self.body=body
        self.face=self.info["_parts"]["face"]
        self.painter=painter
        self.cache={}
        self.surfaces={}
        self.stock=resources.db["stock"]

    def get(self,desc):
        return self.stock[desc["stock"]]

    def material(self,name,raw, *, double=True,cutoff=.5):
        sha=digest(raw)
        self.stock.setdefault(sha,raw)
        return dict(name=name,double=double,stock=sha,cutoff=cutoff)

    def _surface(self,w,h,pixels,kind):
        # Shader outputs can repeat across materials and slots. Key before
        # applying the colour curve, which modifies the disposable pixels.
        key=(w,h,kind,digest(pixels))
        if key not in self.surfaces:
            self.surfaces[key]=surface(w,h,pixels,kind)
        return self.surfaces[key]

    def render(self,im,kind="mask",**opts):
        w,h=im[:2]
        # Keep high-resolution bodies/faces, cap individual very large wardrobe maps.
        if max(w,h)>2048:
            ratio=2048/max(w,h)
            w,h=max(1,int(w*ratio)),max(1,int(h*ratio))
        pixels=self.painter.render(fmt_image(im),output_size=(w,h),**opts)
        return self._surface(w,h,pixels,kind)

    def linked(self,book,mat,name="_MainTex"):
        ref=mat["textures"].get(name)
        return book.pixels(book.entry(ref[1],28)) if ref else None

    def tint(self,im,c,kind="mask"):
        return self.render(im or PIXEL,kind,operation=3,colors=[rgba(c),WHITE,WHITE])

    def texture(self,cat,idx,key,**where):
        row=self.r.row(cat,idx,**where)
        return self.r.image(row,key)

    def compose(self,base,layer,dye=WHITE,center=(.5,.5),scale=(1.,1.)):
        pixels=self.painter.render(fmt_image(base),operation=11,mask=fmt_image(layer),
                colors=[rgba(dye),WHITE,WHITE],accent=(*center,0.,0.),repeat=scale)
        return (*base[:2],4,True,pixels)

    def overlay(self,base,*kinds):
        layers=self.info["_parts"].get("overlays",{})
        for kind in kinds:
            if kind not in layers:
                continue
            if kind not in self.cache:
                self.cache[kind]=self._png(layers[kind],"KSOX 图层 "+str(kind))
            if self.cache[kind]:
                base=self.compose(base,self.cache[kind])
                self.info["_parts"].setdefault("used_skin",set()).add(kind)
        return base

    def face_base(self,row):
        main=self.overlay(self.r.image(row,"MainTex"),4)
        if present(row.get("ColorMaskTex")):
            pix=self.painter.render(fmt_image(main),mask=fmt_image(self.r.image(row,"ColorMaskTex")),
                         operation=2,colors=[self.info["skin"],rgba(self.body["skinSubColor"]),WHITE])
            main=(*main[:2],4,True,pix)
        else:
            pix=self.painter.render(fmt_image(main),operation=3,colors=[self.info["skin"],WHITE,WHITE])
            main=(*main[:2],4,True,pix)
        make=self.face.get("baseMakeup",{})
        # KK maps these local cosmetic textures to subregions of the face.
        for cat,key,texture,center,scale in (
                (401,"eyeshadow","EyeshadowTex",(.5,.625),(2.,4.)),
                (402,"cheek","CheekTex",(.5,.375),(1.,4.)),
                (403,"lip","LipTex",(.5,.277),(5.,7.)),
                (404,"lipLine","LiplineTex",(.5,.277),(5.,7.))):
            source=self.face if cat==404 else make
            index=source.get(key+"Id")
            if index:
                # Old cards may retain an ephemeral Sideloader ID without
                # saving a GUID. Never guess the makeup from a different mod.
                if self.r.orphan(cat,index,"妆容 "+key):
                    continue
                main=self.compose(main,self.texture(cat,index,texture),source[key+"Color"],center,scale)
        if row["_guid"]=="stock":
            main=(*main[:2],4,True,self.painter.render(main,operation=12))
        return self.render(self.overlay(main,2),"skin")

    def skin(self):
        main,mask=self.r.db["skin"]
        owner=self.info["_parts"].get("body_source")
        if owner:
            name=owner.get("mainTex")
            maskname=owner.get("colorMask")
            book=self.r.book(owner["file"],self.info["references"]["body"]["guid"])
            if name and (28,name) in book.index:
                main=book.image(name,with_space=True)
            if maskname and (28,maskname) in book.index:
                mask=book.image(maskname,with_space=True)
        elif self.info["body_guid"]=="stock-m":
            book=self.r.book("chara/oo_base.unity3d")
            if (28,"cm_body_00_mc") in book.index:
                mask=book.image("cm_body_00_mc",with_space=True)
        colors=[self.info["skin"],rgba(self.body["skinSubColor"]),rgba(self.body["nailColor"])]
        self.info["skin_method"]="local-kk-material"
        main=self.overlay(main,3)
        base=self.painter.render(fmt_image(main),mask=fmt_image(mask),operation=2,colors=colors)
        return self.material("body",self.render(self.overlay((*main[:2],4,True,base),1),"skin"))

    def iris(self,im,part,side):
        f=self.face
        gradient=self.texture(409,part["gradMaskId"],"ColorMaskTex",prop="ChaFileFace.PupilGradient"+str(1+side))
        upper=self.texture(410,f["hlUpId"],"EyeHiUpTex")
        lower=self.texture(411,f["hlDownId"],"EyeHiDownTex")
        sx,sy=(max(-.2,min(1.8,1.8-2*f[k])) for k in ("pupilWidth","pupilHeight"))
        offset_x=(.2-.8*f["pupilX"])*.1*(1+4*max(0.,min(1.,sx)))
        offset_y=(.5-f["pupilY"])*.1*(1+4*max(0.,min(1.,sy)))
        size=(1+sx,1+sy)
        pigments=[rgba(part["baseColor"]),rgba(part["subColor"]),[part["gradBlend"],0,0,1]]
        w,h=im[:2]
        pixels=self.painter.render(fmt_image(im),mask=fmt_image(gradient),operation=5,colors=pigments,
                    repeat=size,accent=(offset_x,offset_y,part["gradOffsetY"]-.5,part["gradScale"]*2-1))
        pixels=self.painter.render((w,h,4,True,pixels),mask=fmt_image(upper),pattern=fmt_image(lower),
                           operation=9,colors=[rgba(f["hlUpColor"]),rgba(f["hlDownColor"]),WHITE],repeat=size,
                           accent=(offset_x,offset_y,.1-.2*f["hlUpY"],.1-.2*f["hlDownY"]))

        return self.render(self.overlay((w,h,4,True,pixels),6,8+2*side))

    def face_part(self,row,book,mat,n,index):
        f=self.face
        replaced=self.replacement(4,self.info["selected"],0,mat)
        if replaced:
            if n=="cf_O_mayuge":
                return self.tint(replaced,f["eyebrowColor"])
            if n in ("cf_O_eyeline","cf_O_eyeline_low"):
                return self.tint(replaced,f["eyelineColor"])
            return self.render(replaced)
        direct=self.linked(book,mat)
        pupil=n in ("cf_Ohitomi_L02","cf_Ohitomi_R02")
        if pupil:
            side=int(n.endswith("_R02"))
            part=f["pupil"][side]
            role=("left","right")[side]
            if (part["id"]>=99_999_999 and role not in self.info["references"] and
                    f"408/{part['id']}" not in self.r.db["rows"]):
                # Some custom cards store complete irises as KSOX PNGs, with
                # only a session-local placeholder in the base pupil fields.
                overlays=self.info["_parts"].get("overlays",{})
                image=overlays.get(8+2*side,overlays.get(6))
                source=direct if row["_guid"]!="stock" else None
                if image:
                    from .png_image import decode
                    candidate=decode(image,painter=self.painter,label="KSOX · 虹膜",
                                     notes=self.info.setdefault("approximations",[]))
                    alpha=candidate[4][3::4]
                    if sum(p>=128 for p in alpha)>len(alpha)*.05:
                        source=candidate
                        self.info["_parts"].setdefault("used_skin",set()).add(8+2*side if 8+2*side in overlays else 6)
                require(source is not None,
                        f"原卡的虹膜编号 {part['id']} 缺少 MOD 标识和可用贴图，请在 KK 中核对后另存角色卡")
                origin="卡内 KSOX 贴图" if source is not direct else "头部预制体贴图"
                note=f"虹膜只有临时编号，使用{origin}"
                notes=self.info.setdefault("approximations",[])
                if note not in notes:
                    notes.append(note)
                return self.render(source,"eye")
            eye=self.r.row(408,part["id"],role=role)
            im=self.overlay(self.r.image(eye,"EyeTex"),5,7+2*side)
            if eye["_guid"]!="stock":
                # Custom packs may include an already shaded complete iris.
                return self.render(self.overlay(im,6,8+2*side),"eye")
            return self.iris(im,part,side)
        if n=="cf_O_face":
            if direct is not None and row["_guid"]!="stock":
                return self.render(self.overlay(direct,2),"rgb")
            return self.face_base(row)
        if n=="cf_O_mayuge":
            if direct is not None and row["_guid"]!="stock":
                return self.render(direct)
            return self.tint(self.overlay(self.texture(406,f["eyebrowId"],"EyebrowTex"),20),f["eyebrowColor"])
        if n in ("cf_Ohitomi_L","cf_Ohitomi_R"):
            return self.render(self.texture(407,f["whiteId"],"EyeWhiteTex"),operation=10,
                               colors=[rgba(f["whiteBaseColor"]),rgba(f["whiteSubColor"]),WHITE])
        if n=="cf_O_eyeline":
            im=self.texture(412,f["eyelineUpId"],"EyelineShadowTex" if index else "EyelineUpTex")
            if index:
                return self.tint(im,mat["colors"].get("_Color",WHITE))
            return self.tint(self.overlay(im,30),f["eyelineColor"])
        if n=="cf_O_eyeline_low":
            return self.tint(self.texture(413,f["eyelineDownId"],"EyelineDownTex"),f["eyelineColor"])
        if n=="cf_O_noseline":
            return self.render(self.texture(414,f["noseId"],"NoseTex"))
        if direct is not None:
            return self.render(direct)
        return self.tint(None,mat["colors"].get("_Color",WHITE))

    def cosmetic(self,book,mat,colors):
        main=self.linked(book,mat)
        mask=self.linked(book,mat,"_ColorMask")
        shades=[rgba(c) for c in colors[:3]]
        shades=(shades+[shades[0]]*2)[:3]
        if main:
            if mask:
                return self.render(main,operation=1,mask=mask,colors=shades)
            return self.tint(main,colors[0])
        if mask:
            return self.render(mask,operation=4,colors=shades)
        return self.tint(None,colors[0])

    def hair(self,book,mat,name,hair):
        main=self.linked(book,mat)
        if main and ("_ColorMask" not in mat["textures"] or name.startswith("M_Hair")):
            return self.render(main,"mask")
        if "acs" in name.casefold() and hair.get("acsColor"):
            return self.cosmetic(book,mat,hair["acsColor"])
        return self.cosmetic(book,mat,[hair[k] for k in ("baseColor","startColor","endColor")])

    def _png(self,raw,label):
        from .png_image import decode
        try:
            return decode(raw,painter=self.painter,label=label,notes=self.info.setdefault("approximations",[]))
        except Invalid:
            note(self.info,label+" 的 PNG 不可用，已保留原材质")
            return None

    def replacement(self,kind,coord,slot,mat):
        parts=self.info["_parts"]
        entries=parts.get("replacements",{})
        name=mat["name"].removesuffix(" (Instance)").strip()
        # Hair and face are stored once, usually in coordinate 0.
        for i in (coord,0) if kind in (3,4) else (coord,):
            value=entries.get((kind,i,slot),{}).get(name)
            if value:
                result=self._png(value[0],"MaterialEditor · "+name)
                if result:
                    parts.setdefault("used_textures",set()).add((kind,i,slot,name))
                return result
        return None

    def layer(self,coord,key):
        parts=self.info["_parts"]
        value=parts.get("cloth_overlays",{}).get((coord,key))
        if value:
            image=self._png(value[0],"KCOX · "+key)
            if image:
                parts.setdefault("used_layers",set()).add((coord,key))
                return image,value[1]
        return None,False

    def coverage(self,coord,key):
        # KK body and lining masks are data channels, not colour textures.
        layer,_=self.layer(coord,key)
        if layer:
            return (*layer[:3],False,layer[4])
        return None

    def mask(self,row,field,coord):
        im=self.coverage(coord,"BodyMask" if field=="OverBodyMask" else "BraMask")
        if not im and row:
            im=self.r.image(row,field)
        if not im:
            return None
        raw=self.render(im,output_srgb=im[3])
        ref=self.material("coverage",raw)
        return dict(stock=ref["stock"],red=True,green=True)

    def cloth(self,row,book,mat,n,part,cover,coord,slot):
        field=f"outfit{coord}.ChaFileClothes.Clothes"+CLOTH[slot]
        main=self.linked(book,mat)
        if "_emblem" in n.casefold():
            number=part.get("emblemeId2" if n.endswith("_02") else "emblemeId",0)
            if number:
                return self.render(self.texture(431,number,"MainTex",coordinate=coord,prop=field+("Emblem2" if n.endswith("_02") else "Emblem")))
            return png(1,1,b"\0"*4,4)
        category=row["_category"]
        key=LAYER[slot]
        if slot==0 and category in (200,201,202,210,211,212):
            key=TOP[category%10]
        layer,override=self.layer(coord,key)
        replaced=self.replacement(1,coord,slot,mat)
        if replaced:
            layer,override=replaced,True
        key="MainTex"
        embedded=main
        mask=self.linked(book,mat,"_ColorMask")
        # Fixed-colour zipmods often inherit a template's stale texture names.
        # Only the renderer on this exact prefab is an alternative source. No
        # fallback for missing bundles, ambiguous names or malformed textures.
        try:
            if present(row.get(key)):
                main=self.r.image(row,key)
            if present(row.get("ColorMaskTex")):
                if str(row["ColorMaskTex"]).casefold().endswith(".unity3d"):
                    raise TextureNotFound("服装颜色遮罩的清单字段是包名，缺少贴图名")
                mask=self.r.image(row,"ColorMaskTex")
        except TextureNotFound:
            if row["_guid"]=="stock" or embedded is None:
                raise
            main=embedded
            note=f"{row['Name']} 的清单贴图不全，使用该预制体自带的材质"
            notes=self.info.setdefault("approximations",[])
            if note not in notes:
                notes.append(note)
        dyes=part["colorInfo"]
        if n.startswith("o_top_deco") and len(dyes)>3:
            dyes=[dyes[3],dyes[1],dyes[2]]
        if layer and override:
            main,mask=layer,None
        if not main and not mask:
            if not layer:
                return self.tint(None,dyes[0]["baseColor"])
            main=layer
            override=True
        if not main:
            main=(*mask[:2],4,True,b"\xff"*(4*mask[0]*mask[1]))
        opts={}
        if mask and dyes:
            shades=[rgba(c["baseColor"]) for c in dyes[:3]]
            opts.update(operation=1,mask=mask,colors=shades)
            def pattern(dye):
                if not dye["pattern"]:
                    return {}
                channel=next(i for i,c in enumerate(part["colorInfo"]) if c is dye)
                prop=field+"Pattern"+str(channel)
                if self.r.orphan(430,dye["pattern"],"衣物图案",coordinate=coord,prop=prop):
                    return {}
                return dict(pattern=self.texture(430,dye["pattern"],"MainTex",coordinate=coord,prop=prop),
                            repeat=[20.-19.*v for v in dye["tiling"]],accent=rgba(dye["patternColor"]))
            if any(d["pattern"] for d in dyes[1:3]):
                for i,d in enumerate(dyes[:3]):
                    pixels=self.painter.render(fmt_image(main),operation=6+i,mask=mask,
                                               colors=[shades[i],WHITE,WHITE],**pattern(d))
                    main=(*main[:2],4,True,pixels)
                opts={}
            else:
                opts.update(pattern(dyes[0]))
        w,h=main[:2]
        pixels=self.painter.render(fmt_image(main),**opts)
        if layer and not override:
            # Composite after card dyes, keeping the original garment UVs.
            pixels=self.compose((w,h,4,True,pixels),layer)[4]
        if n=="o_inner_a":
            try:
                mask_image=self.coverage(coord,"InnerMask")
                if not mask_image and cover:
                    mask_image=self.r.image(cover,"OverInnerMask")
            except TextureNotFound:
                if cover["_guid"]=="stock":
                    raise
                note=f"{cover['Name']} 缺少内衫遮罩 {cover['OverInnerMask']}，保留完整内衫，可能有穿插"
                notes=self.info.setdefault("approximations",[])
                if note not in notes:
                    notes.append(note)
            else:
                if mask_image:
                    rgba_mask=self.painter.render(mask_image,output_size=(w,h),output_srgb=False)
                    pixels[3::4]=bytes(map(min,pixels[3::4],rgba_mask[::4],rgba_mask[1::4]))
        return self._surface(w,h,pixels,"fabric")

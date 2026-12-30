"""Small off-screen Direct3D 11 material pass. Uses only Windows system DLLs.

Use the hardware decoder for BC1/3/7 and sRGB, or WARP on headless machines.
No windows, game binaries, third-party shaders, MOD code or files are loaded.
"""
import ctypes as ct
from contextlib import ExitStack
import struct
import sys

from .card import Invalid, require

P, U, I, F = ct.c_void_p, ct.c_uint32, ct.c_int32, ct.c_float
SIZE = ct.c_size_t
RGBA, SRGB = 28, 29
# Input rows follow the Unity texture's original bottom-to-top order.
# Keeping the render target in that order also avoids a second resample.
SHADER = b"""
Texture2D src : register(t0);
Texture2D mask : register(t1);
Texture2D clothPattern : register(t2);
SamplerState tiled : register(s0);
SamplerState weave : register(s1);
cbuffer Params : register(b0) {
    float4 cfg; // inverse output dimensions, operation, layer
    float4 colors[3];
    float4 pattern;
    float4 scale;
};
float4 vs(uint id : SV_VertexID) : SV_POSITION {
    return float4(id == 1 ? 3 : -1, id == 2 ? -3 : 1, 0, 1);
}
float4 ps(float4 pos : SV_POSITION) : SV_Target {
    float2 uv = pos.xy * cfg.xy;
    float4 v = src.SampleLevel(tiled,uv,0);
    if (cfg.z == 1) {
        float3 channels = mask.SampleLevel(tiled,uv,0).rgb;
        float3 a = colors[0].rgb;
        if (cfg.w > 0) {
            float weight = max(1.0-pattern.a,clothPattern.Sample(weave,uv*scale.xy).r);
            a = lerp(pattern.rgb, a, weight);
        }
        float3 base = lerp(float3(1,1,1),a,channels.r);
        base = lerp(base,colors[1].rgb,channels.g);
        base = lerp(base,colors[2].rgb,channels.b);
        v.rgb = saturate(v.rgb)*base;
    } else if (cfg.z == 2) {
        float2 mc = mask.SampleLevel(tiled,uv,0).gb;
        float3 shade = lerp(float3(1,1,1),colors[1].rgb,mc.x*colors[1].a);
        v.rgb = v.rgb*shade*colors[0].rgb;
        v.rgb = lerp(v.rgb,v.rgb*colors[2].rgb,mc.y);
        v.a = 1;
    }
    if (cfg.z == 3) {
        // Multiply a single KK colour, retaining the source opacity.
        v *= colors[0];
    } else if (cfg.z == 4) {
        float3 mc = src.SampleLevel(tiled,uv,0).rgb;
        v = float4(lerp(lerp(colors[0].rgb,colors[1].rgb,mc.g), colors[2].rgb,mc.b), 1);
    } else if (cfg.z == 5) {
        // Iris pigment and the selected gradient map in original KK UVs.
        float2 p = saturate((uv-.5)*scale.xy+.5+pattern.xy);
        v = src.SampleLevel(tiled,p,0);
        float2 g = float2(p.x, saturate((p.y-.5)*max(.1,1+pattern.w)+.5+pattern.z));
        float ramp = mask.SampleLevel(tiled,g,0).r;
        float3 tint = lerp(colors[0].rgb,colors[1].rgb,ramp);
        // A non-sRGB iris stores the colour mask, including very low
        // but nonzero values inside the pupil. Retain those midtones.
        float3 base = pow(saturate(v.rgb),lerp(.72,1.4,saturate(colors[2].x)));
        v.rgb = lerp(base*tint, saturate(1.82*base*tint),colors[2].x);
        v.rgb *= lerp(float3(1,.92,1.09),float3(1,1,1),saturate(p.y*2.-.3));
    } else if (cfg.z == 9) {
        float2 p = (uv-.5)*scale.xy+.5+pattern.xy;
        float4 hi = mask.SampleLevel(tiled,saturate(p+float2(0,pattern.z)),0)*colors[0];
        float4 lo = clothPattern.SampleLevel(tiled,saturate(p+float2(0,pattern.w)),0)*colors[1];
        v.rgb = lerp(lerp(v.rgb,lo.rgb,lo.a),hi.rgb,hi.a);
        v.a = max(v.a,max(hi.a,lo.a));
    } else if (cfg.z == 10) {
        v.rgb = lerp(colors[0].rgb,colors[1].rgb,v.r);
    } else if (cfg.z == 11) {
        float2 p = (uv-pattern.xy)*scale.xy+.5;
        float4 decal = mask.SampleLevel(tiled,saturate(p),0)*colors[0];
        if (all(p>=0) && all(p<=1)) {
            v.rgb = lerp(v.rgb,decal.rgb,decal.a);
            v.a = max(v.a,decal.a);
        }
    } else if (cfg.z == 12) {
        // The lip seam in stock face UVs is subpixel at game distance.
        // Keep the original mouth geometry and tint its surface crease.
        float u = abs(uv.x-.5);
        float y = .287 + .001*smoothstep(.006,.04,u);
        float crease = (1-smoothstep(.002,.004,abs(uv.y-y))) * (1-smoothstep(.032,.043,u));
        v.rgb = lerp(v.rgb,float3(.45,.14,.095),.8*crease);
    } else if (cfg.z >= 6 && cfg.z <= 8) {
        float3 mc = mask.SampleLevel(tiled,uv,0).rgb;
        float amount = cfg.z==6 ? mc.r : (cfg.z==7 ? mc.g : mc.b);
        float3 shade = colors[0].rgb;
        if (cfg.w > 0) {
            float w = max(1-pattern.a,clothPattern.Sample(weave,uv*scale.xy).r);
            shade = lerp(pattern.rgb,shade,w);
        }
        v.rgb *= lerp(float3(1,1,1),shade,amount);
    }
    return v;
}
"""


def _call(obj, method, result, types, *values):
    fn = ct.cast(obj,ct.POINTER(ct.POINTER(P)))[0][method]
    return ct.WINFUNCTYPE(result,P,*types)(fn)(obj,*values)


def _check(hr):
    if hr < 0:
        raise Invalid(f"本机 Direct3D 11 材质转换失败 (0x{hr&0xffffffff:08X})")


def _own(stack, handle):
    require(handle.value, "Direct3D 未返回资源")
    stack.callback(_call,handle,2,U,())
    return handle


# A long atlas can fit the old 4096-square pixel budget. Never raise the
# working/output limit or let a large header alone authorize an allocation.
MAX_SIDE = 4096


def valid_source(w,h):
    return 0<w<=2*MAX_SIDE and 0<h<=2*MAX_SIDE and w*h<=MAX_SIDE**2


def fit_texture(image,painter,label,notes=None):
    w,h,kind,srgb,pixels=image
    if max(w,h)<=MAX_SIDE:
        return image
    require(valid_source(w,h) and painter is not None, "无法缩小纹理 · "+label)
    # One mip step. Linear sampling averages the four texels in linear
    # colour space for sRGB sources and preserves data channels for masks.
    size=max(1,w//2),max(1,h//2)
    if kind in (10,12,25):
        # Partial compressed blocks have padding which isn't part of the UVs.
        image=((w+3)&~3,(h+3)&~3,kind,srgb,pixels)
    try:
        data=painter.render(image,output_size=size,output_srgb=srgb,source_size=(w,h))
    except Invalid as exc:
        raise Invalid(str(exc)+" · "+label) from exc
    if notes is not None:
        message=f"长贴图已缩小至 {size[0]}×{size[1]} · {label}"
        if message not in notes:
            notes.append(message)
    return *size,4,srgb,data


def fmt_image(im):
    w,h,kind,srgb,pixels=im
    if kind in (1,5,14,63):
        n=w*h
        require(valid_source(w,h) and len(pixels)>=n*(1 if kind in (1,63) else 4),
                "KK 贴图尺寸或数据长度有误")
        if kind in (1,63):
            raw=bytearray(b"\xff"*4*n)
            if kind==1:
                raw[3::4]=pixels[:n]
            else:
                for j in range(3):
                    raw[j::4]=pixels[:n]
        else:
            raw=bytearray(n*4)
            for i,c in enumerate((1,2,3,0) if kind==5 else (2,1,0,3)):
                raw[i::4]=pixels[c:n*4:4]
        return w,h,4,srgb,raw
    return im


class Painter(ExitStack):
    def __init__(self, *, software=False):
        super().__init__()
        require(sys.platform=="win32" and ct.sizeof(P)==8,"本地建库需要 Windows x64")
        try:
            self.open(software)
        except BaseException:
            self.close()
            raise

    def open(self, software):
        create = ct.WinDLL("d3d11.dll",winmode=0x800).D3D11CreateDevice
        create.argtypes = (P,U,P,U,P,U,U,P,P,P)
        create.restype = I
        self.device, self.ctx = P(), P()
        for driver in ((5,) if software else (1,5)):
            # Request FL 11.0 so BC7, vs_5_0 and ps_5_0 are always available.
            hr = create(None,driver,None,0,ct.byref(U(0xb000)),1,7,ct.byref(self.device),None,ct.byref(self.ctx))
            if hr>=0:
                break
        _check(hr)
        _own(self,self.device)
        _own(self,self.ctx)
        self.driver = "WARP" if driver==5 else "D3D11"
        compile_ = ct.WinDLL("d3dcompiler_47.dll",winmode=0x800).D3DCompile
        compile_.argtypes = (ct.c_char_p,SIZE,P,P,P,ct.c_char_p,ct.c_char_p,U,U,P,P)
        compile_.restype = I
        for entry,method,bind in ((b"vs",12,11),(b"ps",15,9)):
            with ExitStack() as scope:
                code = P()
                _check(compile_(SHADER,len(SHADER),None,None,None,entry,entry+b"_5_0",0,0,ct.byref(code),None))
                _own(scope,code)
                shader = P()
                _check(_call(self.device,method,I,(P,SIZE,P,P),_call(code,3,P,()),
                             _call(code,4,SIZE,()),None,ct.byref(shader)))
                _own(self,shader)
                _call(self.ctx,bind,None,(P,P,U),shader,None,0)
        sampler = P()
        desc = struct.pack("<4IfII6f",0x15,1,1,1,0.,1,1,0.,0.,0.,0.,0.,0.)
        _check(_call(self.device,23,I,(P,P),desc,ct.byref(sampler)))
        _own(self,sampler)
        _call(self.ctx,10,None,(U,U,P),0,1,ct.byref(sampler))
        # KK uses anisotropic filtering for repeated clothing patterns.
        fabric = P()
        desc = struct.pack("<4IfII6f",0x55,1,1,1,0.,2,1,0.,0.,0.,0.,0.,0.)
        _check(_call(self.device,23,I,(P,P),desc,ct.byref(fabric)))
        _own(self,fabric)
        _call(self.ctx,10,None,(U,U,P),1,1,ct.byref(fabric))
        _call(self.ctx,24,None,(U,),4)
        self.blend = P()
        # Match KK's SrcAlpha/OneMinusSrcAlpha for both color and alpha.
        desc = (U*66)(0,0, 1,5,6,1,5,6,1,15)
        _check(_call(self.device,20,I,(P,P),desc,ct.byref(self.blend)))
        _own(self,self.blend)

    def make(self, scope, method, a, b):
        obj = P()
        _check(_call(self.device,method,I,(P,P,P),a,b,ct.byref(obj)))
        return _own(scope,obj)

    def tex(self, scope, w,h,fmt,flags, data=None):
        usage,access = (0,0) if flags else (3,0x20000)
        desc = (U*11)(w,h,1,1,fmt,1,0,usage,flags,access,0)
        return self.make(scope,5,desc,data)

    def upload(self, scope, image):
        w,h,kind,srgb,pixels = image
        if kind in (1,5,14,63):
            # Also normalize masks/patterns supplied as secondary textures.
            w,h,kind,srgb,pixels = fmt_image(image)
        require(kind in (3,4,10,12,25) and valid_source(w,h),
                "不支持的 KK 贴图格式或尺寸 "+str(kind))
        if kind in (10,12,25) and (w%4 or h%4):
            # D3D11 requires a whole number of 4x4 blocks at mip zero.
            # Decode padded edge texels once, then retain exactly the KK area.
            width,height=(w+3)&~3,(h+3)&~3
            expanded=self.render((width,height,kind,srgb,pixels),output_srgb=srgb)
            pixels=b"".join(expanded[y*width*4:(y*width+w)*4] for y in range(h))
            kind=4
        if kind in (3,4):
            count = w*h
            require(len(pixels)>=count*kind, "KK 贴图不完整")
            if kind==3:
                rgba = bytearray(count*4)
                for j in range(3):
                    rgba[j::4] = pixels[j:count*3:3]
                rgba[3::4] = b"\xff"*count
                pixels = rgba
            pitch,fmt,size = w*4,RGBA,count*4
        else:
            pitch = ((w+3)//4)*(8 if kind==10 else 16)
            fmt = {10:71,12:77,25:98}[kind]
            size = pitch*((h+3)//4)
            require(len(pixels)>=size,"KK 压缩纹理不完整")
        buf = ct.c_char_p(bytes(pixels[:size]))
        sub = struct.pack("<QII",ct.cast(buf,P).value,pitch,size)
        tex = self.tex(scope,w,h,fmt+int(srgb),8,sub)
        return self.make(scope,7,tex,None)

    def render(self, image, *, mask=None, pattern=None, output_size=None, output_srgb=True, source_size=None,
               operation=0, colors=None, accent=(1,1,1,1), repeat=(1,1)):
        w,h = output_size or image[:2]
        require(0<w<=MAX_SIDE and 0<h<=MAX_SIDE, "贴图输出尺寸不合法")
        with ExitStack() as scope:
            views = (P*4)(*(self.upload(scope,im) if im else None for im in (image,mask,pattern,None)))
            _call(self.ctx,8,None,(U,U,P),0,4,views)
            sw,sh = source_size or image[:2]
            params = [sw/image[0]/w,sh/image[1]/h,operation,float(pattern is not None)]
            for c in (colors or [(1,1,1,1)]*3):
                params.extend(c)
            params.extend(accent)
            params.extend((*repeat,0.,0.))
            raw = ct.c_char_p(struct.pack("<24f",*params))
            data = struct.pack("<QII",ct.cast(raw,P).value,0,0)
            constants = self.make(scope,3,(U*6)(96,1,4,0,0,0),data)
            _call(self.ctx,16,None,(U,U,P),0,1,ct.byref(constants))
            fmt = SRGB if output_srgb else RGBA
            target = self.tex(scope,w,h,fmt,32)
            view = self.make(scope,9,target,None)
            _call(self.ctx,33,None,(U,P,P),1,ct.byref(view),None)
            _call(self.ctx,44,None,(U,P),1,(F*6)(0,0,w,h,0,1))
            _call(self.ctx,35,None,(P,P,U),self.blend if operation==1 else None,None,0xffffffff)
            if operation==1:
                _call(self.ctx,50,None,(P,P),view,(F*4)())
            _call(self.ctx,13,None,(U,U),3,0)
            _call(self.ctx,33,None,(U,P,P),0,None,None)
            _call(self.ctx,8,None,(U,U,P),0,4,(P*4)())
            stage = self.tex(scope,w,h,fmt,0)
            _call(self.ctx,47,None,(P,P),stage,target)
            mapped = (P*2)()
            _check(_call(self.ctx,14,I,(P,U,U,U,P),stage,0,1,0,mapped))
            try:
                data, pitch = mapped[0],mapped[1]&0xffffffff
                require(data and pitch>=4*w, "无法读回本机渲染结果")
                return bytearray(b"".join(ct.string_at(data+y*pitch,w*4) for y in range(h)))
            finally:
                _call(self.ctx,15,None,(P,U),stage,0)

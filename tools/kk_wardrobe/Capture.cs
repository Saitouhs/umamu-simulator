// Compiled ONLY into a private copy of our Unity probe by bake.py.
// Export the dressed player using the runtime's own body, coordinate, rig and material bindings.
using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using UnityEngine;
using Tracen.Gameplay.Characters;
using Object = UnityEngine.Object;

namespace Tracen.Gameplay.Characters
{
    public sealed partial class KkActor
    {
        internal void CaptureNeutral1003() { RestoreRest(); }
    }
}

namespace Tracen.Gameplay.World
{
    internal sealed partial class StudentCapture1003
    {
#pragma warning disable 0649
        [Serializable] sealed class InputShape { public float[] sliders; }
#pragma warning restore 0649
        [Serializable] sealed class Bone
        {
            public string name;
            public int parent;
            public Vector3 point;
            public Quaternion orientation;
        }
        [Serializable] sealed class Sheet
        {
            public string name, shader, main, colorMask, alphaMask, colorMap;
            public Vector4 mainST, colorST, maskST;
            public Color dye1, dye2, dye3, tint;
            public float mode, alphaMode, red, green, cutoff, clip, mainAlpha, hasColor, eye, cull;
        }
        [Serializable] sealed class Part
        {
            public string name, file;
            public bool head;
            public int vertices, bones;
            public List<int> triangles = new();
            public List<int> surfaces = new();
        }
        [Serializable] sealed class Record
        {
            public string variant, unity, projectColor, clothes;
            public string key, outfit;
            public int set;
            public bool summer;
            public int top, bottom, count, body, mount;
            public float scale;
            public List<Bone> joints=new();
            public List<Part> meshes=new();
            public List<Sheet> materials=new();
        }
        readonly Record record = new();
        readonly Dictionary<Texture,string> textures = new();
        readonly Dictionary<Material,int> materials = new();
        readonly Dictionary<Transform,int> joints = new();
        string folder = Path.GetFullPath(Path.Combine(Application.dataPath,"../../Capture"));
        Transform root;

        internal static float[] ReadSliders(string path)
        {
            var s = JsonUtility.FromJson<InputShape>(File.ReadAllText(Path.Combine(path,"body.json")));
            if(s.sliders.Length!=44 || s.sliders.Any(x=>!float.IsFinite(x)||x<0||x>1))
                throw new InvalidDataException("Invalid KK body values");
            return s.sliders;
        }

        internal static void Run()
        {
            bool multi=Environment.GetCommandLineArgs().Contains("-kkSets");
            if(multi)SchoolCoordinate744.Install();
            var library = new LocalKkLibrary(Resources.Load<TextAsset>("kk_v028_v050").text,
                                             Resources.Load<TextAsset>("kk_1047").text);
            var look = Looks03.Entries.Single(x=>x.actorId=="1003" && x.variantId=="1003_09_h00");
            look.Prepare(library);
            var parent = new GameObject("player").transform;
            var actor = library.Spawn(parent,look.variantId);
            actor.Hair.parent.position+=actor.Root.TransformVector(look.Mount);
            var view = new ActorPreview(actor,true);
            if(multi){ExportOutfits(actor,view,parent);return;}
            var wardrobe = actor.WardrobePort;
            wardrobe.Apply(0,0,1);
            actor.SampleDesk(0,0,0);
            view.UpdatePose();
            if(!wardrobe.Ready || !view.UniformReady || !wardrobe.TemplateHidden ||
               wardrobe.Set!=0 || wardrobe.TopId!=2 || wardrobe.BottomId!=4 ||
               !wardrobe.BaseShape.SequenceEqual(ReadSliders(Path.GetFullPath(Path.Combine(Application.dataPath,"../../Input")))))
                throw new InvalidDataException("Mismatched body, outfit or head: "+wardrobe.Names);
            var export = new StudentCapture1003();
            Directory.CreateDirectory(export.folder);
            export.root = parent;
            export.Reference(actor);
            actor.CaptureNeutral1003();
            export.Write(actor,wardrobe);
            Debug.Log("[KK1003] capture complete");
        }

        static void ExportOutfits(KkActor actor, ActorPreview view, Transform parent)
        {
            var wardrobe=actor.WardrobePort;
            var args=Environment.GetCommandLineArgs();
            var choice=args.FirstOrDefault(v=>v.StartsWith("-kkOnly=",StringComparison.Ordinal));
            var specs=new (string key,int set,bool summer)[]{
                ("kk-gym",1,false), ("kk-casual",2,false),
                ("kk-mix-jacket",3,false), ("kk-mix-skirt",4,false),
                ("kk-winter",5,false), ("kk-summer",5,true), ("kk-school01",6,false)
            };
            var baseShape=ReadSliders(Path.GetFullPath(Path.Combine(Application.dataPath,"../../Input")));
            var original=wardrobe.Body;
            int done=0;
            foreach(var spec in specs)
            {
                if(choice!=null && choice!="-kkOnly="+spec.key)continue;
                try
                {
                    actor.CaptureNeutral1003();
                    wardrobe.SetSummer(spec.summer);
                    wardrobe.Apply(spec.set,0,1);
                    actor.SampleDesk(0,0,0);
                    view.UpdatePose();
                    if(wardrobe.SchoolCard)wardrobe.CheckSchool();
                    if(!wardrobe.Ready || !view.UniformReady || !wardrobe.TemplateHidden ||
                       wardrobe.Set!=spec.set || wardrobe.Summer!=spec.summer ||
                       wardrobe.Body!=original || wardrobe.Hidden!=0 || wardrobe.Extras!=0 ||
                       !wardrobe.BaseShape.SequenceEqual(baseShape))
                        throw new InvalidDataException("Outfit, visibility or body mismatch "+spec.key);
                    var export=new StudentCapture1003{root=parent};
                    export.folder=Path.Combine(Path.GetDirectoryName(export.folder),"Outfits",spec.key);
                    Directory.CreateDirectory(export.folder);
                    export.record.outfit=wardrobe.Outfit;
                    export.record.key=spec.key;
                    export.record.set=spec.set;
                    export.record.summer=spec.summer;
                    export.Reference(actor);
                    actor.CaptureNeutral1003();
                    export.Write(actor,wardrobe,false);
                    Debug.Log("[KK_SET] "+spec.key+" "+wardrobe.Outfit+" "+wardrobe.Names);
                    done++;
                }
                catch(Exception problem)
                {
                    Debug.LogError("[KK_SET_FAIL] "+spec.key+" "+problem);
                }
            }
            if(done!=(choice==null?specs.Length:1))
                throw new InvalidDataException("Incomplete wardrobe export "+done);
            Debug.Log("[KK_SET_COMPLETE] "+done);
        }

        void Reference(KkActor k)
        {
            var go=new GameObject("KK capture reference");
            var cam=go.AddComponent<Camera>();
            cam.enabled=false;
            cam.clearFlags=CameraClearFlags.SolidColor;
            cam.backgroundColor=new Color(.57f,.66f,.72f);
            cam.nearClipPlane=.03f;
            cam.farClipPlane=8;
            cam.fieldOfView=32;
            cam.cullingMask=1<<30;
            foreach(var r in k.Root.GetComponentsInChildren<Renderer>(true))r.gameObject.layer=30;
            var li=new GameObject("Capture daylight").AddComponent<Light>();
            li.type=LightType.Directional;
            li.transform.rotation=Quaternion.Euler(44,170,0);
            li.intensity=1.05f;
            var target=new RenderTexture(640,896,24){antiAliasing=4};
            var prev=RenderTexture.active;
            cam.targetTexture=target;
            foreach(int angle in new[]{0,90,180})
            {
                var dir=Quaternion.Euler(0,angle,0)*Vector3.forward;
                cam.transform.SetPositionAndRotation(Vector3.up*.83f+dir*3.36f,Quaternion.LookRotation(-dir));
                cam.Render();
                RenderTexture.active=target;
                var t=new Texture2D(target.width,target.height,TextureFormat.RGB24,false);
                t.ReadPixels(new Rect(0,0,target.width,target.height),0,0);
                t.Apply();
                File.WriteAllBytes(Path.Combine(folder,"unity-"+angle+".png"),t.EncodeToPNG());
                Object.Destroy(t);
            }
            RenderTexture.active=prev;
            cam.targetTexture=null;
            target.Release();
            Object.Destroy(target);Object.Destroy(go);Object.Destroy(li.gameObject);
        }

        string Image(Texture tex)
        {
            if(!tex || tex.width<2 || tex.height<2)return "";
            if(textures.TryGetValue(tex,out var known))return known;
            string name="tex"+textures.Count.ToString("D3")+".png";
            var prev=RenderTexture.active;
            var tmp=RenderTexture.GetTemporary(tex.width,tex.height,0,RenderTextureFormat.ARGB32,
                              tex.isDataSRGB?RenderTextureReadWrite.sRGB:RenderTextureReadWrite.Linear);
            try
            {
                Graphics.Blit(tex,tmp);
                RenderTexture.active=tmp;
                var img=new Texture2D(tex.width,tex.height,TextureFormat.RGBA32,false,!tex.isDataSRGB);
                img.ReadPixels(new Rect(0,0,tex.width,tex.height),0,0);
                img.Apply(false,false);
                File.WriteAllBytes(Path.Combine(folder,name),img.EncodeToPNG());
                Object.DestroyImmediate(img);
                textures.Add(tex,name);
            }
            finally {RenderTexture.active=prev;RenderTexture.ReleaseTemporary(tmp);}
            return name;
        }

        // Bake the native default coordinate's two independent channel masks in UV0.
        // Read display maps in sRGB and mask values in linear space, just like NativeAlpha.
        string SurfaceImage(Material m, Sheet s, int index)
        {
            var main=m.GetTexture("_MainTex");
            if(!main)throw new InvalidDataException("Missing surface image "+m.name);
            int w=main.width,h=main.height;
            if(s.mainST!=new Vector4(1,1,0,0) || s.maskST!=new Vector4(1,1,0,0) ||
               s.hasColor>.5f || s.tint!=Color.white || s.dye1!=Color.white)
#if KK_SLOTS
                return MappedImage(m,s,index);
#else
                throw new InvalidDataException($"UV or dye conversion required: {m.name} {s.shader} {s.mainST} {s.maskST} hasColor={s.hasColor} tint={s.tint} dye={s.dye1}");
#endif
            Color32[] Read(Texture src, bool color)
            {
                var prev=RenderTexture.active;
                var tmp=RenderTexture.GetTemporary(w,h,0,RenderTextureFormat.ARGB32,
                    color ? RenderTextureReadWrite.sRGB : RenderTextureReadWrite.Linear);
                var copy=new Texture2D(w,h,TextureFormat.RGBA32,false,!color);
                try
                {
                    Graphics.Blit(src,tmp);RenderTexture.active=tmp;
                    copy.ReadPixels(new Rect(0,0,w,h),0,0);copy.Apply(false,false);
                    return copy.GetPixels32();
                }
                finally
                {
                    RenderTexture.active=prev;RenderTexture.ReleaseTemporary(tmp);Object.DestroyImmediate(copy);
                }
            }
            var pixels=Read(main,true);
            var mask=s.alphaMode>.5f && m.GetTexture("_AlphaMask") ? Read(m.GetTexture("_AlphaMask"),false) : null;
            var lookup=new byte[256];
            var native=s.shader.Contains("Koikatsu Native Surface");
            for(int i=0;i<256;i++)
            {
                float v=Mathf.GammaToLinearSpace(i/255f);
                if(native) v=Mathf.Lerp(v,Mathf.GammaToLinearSpace(v),s.mode>4.5f?.36f:.88f);
                if(s.eye>.5f) v=Mathf.Pow(v,1.52f);
                lookup[i]=(byte)Mathf.Clamp(Mathf.RoundToInt(255*Mathf.LinearToGammaSpace(v)),0,255);
            }
            for(int i=0;i<pixels.Length;i++)
            {
                var v=pixels[i];
                int a=s.eye>.5f || s.mainAlpha>.5f ? v.a : 255;
                if(mask!=null)
                {
                    var b=mask[i];
                    if(s.alphaMode>1.5f)
                    {
                        if(s.red>.5f)a=Math.Min(a,b.r);
                        if(s.green>.5f)a=Math.Min(a,b.g);
                    }
                    else a=a*b.r/255;
                }
                pixels[i]=new Color32(lookup[v.r],lookup[v.g],lookup[v.b],(byte)a);
            }
            var image=new Texture2D(w,h,TextureFormat.RGBA32,false);
            image.SetPixels32(pixels);image.Apply(false,false);
            var filename="base"+index.ToString("D2")+".png";
            File.WriteAllBytes(Path.Combine(folder,filename),image.EncodeToPNG());
            Object.DestroyImmediate(image);
            return filename;
        }

        int MaterialId(Material m)
        {
            if(materials.TryGetValue(m,out var known))return known;
            float F(string name,float def=0)=>m.HasProperty(name)?m.GetFloat(name):def;
            Color C(string name)=>m.HasProperty(name)?m.GetColor(name):Color.white;
            string T(string name)=>m.HasProperty(name)?Image(m.GetTexture(name)):"";
            Vector4 ST(string name)
            {
                if(!m.HasProperty(name))return new Vector4(1,1,0,0);
                var s=m.GetTextureScale(name);var o=m.GetTextureOffset(name);
                return new Vector4(s.x,s.y,o.x,o.y);
            }
            var sheet=new Sheet{name=m.name,shader=m.shader.name,
                main=T("_MainTex"),alphaMask=T("_AlphaMask"),colorMask=T("_ColorMask"),
                mainST=ST("_MainTex"),colorST=ST("_ColorMask"),maskST=ST("_AlphaMask"),
                dye1=C("_Color"),dye2=C("_Color2"),dye3=C("_Color3"),tint=C("_Tint"),
                mode=F("_NativeMode"),alphaMode=F("_AlphaMode"),red=F("_alpha_a"),green=F("_alpha_b"),
                cutoff=F("_Cutoff",.5f),clip=F("_ClipEnabled"),mainAlpha=F("_UseMainAlpha"),
                hasColor=F("_HasColorMask"),eye=F("_Eye"),cull=F("_Cull",2)};
            int id=record.materials.Count;
            sheet.colorMap=SurfaceImage(m,sheet,id);
            record.materials.Add(sheet);materials.Add(m,id);
            return id;
        }

        int Joint(Transform t)
        {
            if(t==root)return -1;
            if(!t || !t.IsChildOf(root))throw new InvalidDataException("Bone is outside actor hierarchy");
            if(joints.TryGetValue(t,out int id))return id;
            int parent=Joint(t.parent);
            id=record.joints.Count;
            record.joints.Add(new Bone {name=t.name,parent=parent,point=root.InverseTransformPoint(t.position),
                orientation=Quaternion.Inverse(root.rotation)*t.rotation});
            joints[t]=id;
            return id;
        }

        void MeshData(SkinnedMeshRenderer skin,bool head)
        {
            Mesh src=skin.sharedMesh;
            var part=new Part{name=skin.name,head=head,vertices=src.vertexCount,bones=skin.bones.Length,
                file="surface"+record.meshes.Count.ToString("D2")+".bin"};
            var baked=new Mesh();
            skin.BakeMesh(baked);
            var points=baked.vertices;
            var normals=baked.normals;
            var uv=baked.uv;
            var weights=src.boneWeights;
            var bones=head?null:skin.bones.Select(t=>t?Joint(t):-1).ToArray();
            if(points.Length!=part.vertices || normals.Length!=part.vertices || uv.Length!=part.vertices ||
                (!head && weights.Length!=part.vertices))throw new InvalidDataException("Mesh data mismatch "+skin.name);
            using var stream=File.Create(Path.Combine(folder,part.file));
            using var data=new BinaryWriter(stream);
            void V(Vector3 p){data.Write(p.x);data.Write(p.y);data.Write(p.z);}
            foreach(var v in points)V(root.InverseTransformPoint(Stature05.World(skin.transform,v)));
            foreach(var n in normals)V(root.InverseTransformDirection(skin.transform.rotation*n).normalized);
            foreach(var v in uv){data.Write(v.x);data.Write(v.y);}
            if(!head)
            {
                foreach(var w in weights)
                {
                    void Id(int i,float weight)
                    {
                        if(weight>0 && bones[i]<0)throw new InvalidDataException("Missing weighted bone "+skin.name);
                        data.Write(weight>0?bones[i]:0);
                    }
                    Id(w.boneIndex0,w.weight0);Id(w.boneIndex1,w.weight1);
                    Id(w.boneIndex2,w.weight2);Id(w.boneIndex3,w.weight3);
                }
                foreach(var w in weights)
                {
                    data.Write(w.weight0);data.Write(w.weight1);data.Write(w.weight2);data.Write(w.weight3);
                }
            }
            var shared=skin.sharedMaterials;
            for(int i=0;i<src.subMeshCount;i++)
            {
                var list=src.GetTriangles(i);
                part.triangles.Add(list.Length/3);
                foreach(int index in list)data.Write(index);
                part.surfaces.Add(MaterialId(shared[i]));
            }
            record.meshes.Add(part);
            Debug.Log("[KK1003] "+skin.name+" vertices="+part.vertices+" palette="+part.bones+" head="+head);
            Object.DestroyImmediate(baked);
        }

        void Write(KkActor actor,NativeWardrobe744 wardrobe,bool head=true)
        {
            record.unity=Application.unityVersion;
            record.projectColor=QualitySettings.activeColorSpace.ToString();
            record.variant=actor.VariantId;
            record.clothes=wardrobe.Names;
            record.top=wardrobe.TopId;record.bottom=wardrobe.BottomId;
            record.scale=actor.Root.localScale.y;
            record.mount=Joint(wardrobe.Mount);
            foreach(var pair in wardrobe.Bones)
                if(pair.Key.StartsWith("cf_j_") && pair.Value)Joint(pair.Value);
            record.body=record.meshes.Count;
            MeshData(wardrobe.Body,false);
            foreach(var r in wardrobe.ActiveClothes.OrderBy(v=>v.name,StringComparer.Ordinal))MeshData(r,false);
            if(head)foreach(var r in actor.HeadRig.GetComponentsInChildren<SkinnedMeshRenderer>(true)
                .Where(s=>s.sharedMesh && s.enabled && !s.forceRenderingOff && s.gameObject.activeInHierarchy))MeshData(r,true);
            record.count=record.joints.Count;
            File.WriteAllText(Path.Combine(folder,"actor.json"),JsonUtility.ToJson(record,true));
            Debug.Log("[KK1003] joints="+record.count+" images="+textures.Count+" meshes="+record.meshes.Count);
        }
    }
}

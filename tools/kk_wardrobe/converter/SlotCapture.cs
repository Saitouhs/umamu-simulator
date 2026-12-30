// Only compiled into a private copy of the Unity capture player.
// One independent run per batch. Input rows are data, never plugin assemblies.
using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using UnityEngine;
using Tracen.Gameplay.Characters;
using M1Prototype.KoikatsuNative;
using Object = UnityEngine.Object;

namespace Tracen.Gameplay.World
{
    // KK's standard remapper drops joints it cannot find on cf_j_root.
    // Keep authored extension chains in the temporary export rig. This is
    // data-only transfer, without importing any MonoBehaviours from a mod.
    internal static class SlotBones
    {
        internal static void Assign(GameObject obj, AssignedAnotherWeights weights, Bounds bounds, Transform hips)
        {
            var added = new Dictionary<string, Transform>(StringComparer.Ordinal);
            var table = weights.dictBone;
            Transform Resolve(Transform src, int depth)
            {
                if (!src || depth>60 || added.Count>512 || string.IsNullOrEmpty(src.name))
                    throw new InvalidDataException("Unrooted garment chain on " + obj.name);
                if (added.TryGetValue(src.name,out var old))
                {
                    if (old != src) throw new InvalidDataException("Duplicate extra bone " + src.name);
                    return table[src.name].transform;
                }
                if (table.TryGetValue(src.name,out var target)) return target.transform;
                var parent = Resolve(src.parent,depth+1);
                var bone = new GameObject(src.name).transform;
                bone.SetParent(parent,false);
                bone.SetLocalPositionAndRotation(src.localPosition,src.localRotation);
                bone.localScale=src.localScale;
                added.Add(src.name,src);
                table.Add(src.name,bone.gameObject);
                return bone;
            }
            try
            {
                foreach(var skin in obj.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    foreach(var bone in skin.bones) Resolve(bone,0);
                weights.AssignedWeightsAndSetBounds(obj,"cf_j_root",bounds,hips);
                if(added.Count>0) Debug.Log("[SLOT_BONES] "+obj.name+" "+added.Count+" "+string.Join(",",added.Keys.Take(12)));
            }
            finally { foreach(var name in added.Keys) table.Remove(name); }
        }
    }

    internal sealed partial class NativeWardrobe744
    {
        internal int SlotOf(SkinnedMeshRenderer mesh)
        {
            int slot = Array.FindIndex(groups, group => group != null && group.Contains(mesh));
            if (slot < 0) throw new InvalidDataException("Unowned renderer " + mesh.name);
            return slot;
        }

        internal void OmitEmptyEmblems(int slot)
        {
            var info = Character.nowCoordinate.clothes.parts[slot];
            if (info.emblemeId != 0 || info.emblemeId2 != 0) return;
            // KK clears _MainTex to signify an unselected emblem. These are
            // optional decal renderers, not missing garment textures. Restrict
            // the exception to renderers explicitly registered by KK.
            var decals = new HashSet<Renderer>();
            foreach (var part in Character.gameObject.GetComponentsInChildren<ChaClothesComponent>(true))
            {
                decals.Add(part.rendEmblem01);
                decals.Add(part.rendEmblem02);
            }
            foreach (var skin in ActiveClothes.ToArray())
            {
                if (SlotOf(skin) != slot || !decals.Contains(skin)) continue;
                var materials = skin.sharedMaterials;
                if (materials.Length > 0 && materials.All(m=>m && !m.GetTexture("_MainTex")))
                {
                    skin.forceRenderingOff = true;
                    Debug.Log("[SLOT_EMPTY_EMBLEM] " + skin.name);
                }
            }
        }

        internal void ImportItem(int slot, int id, int[] split, int coordinate)
        {
            if ((uint)slot > 8 || id < 0 || split.Length != 3) throw new InvalidDataException("Bad item");
            var manager = Singleton<Manager.Character>.Instance;
            var c = Character;
            manager.BeginLoadAssetBundle();
            try
            {
                RestoreCampusMasks();
                if (!c.ChangeCoordinateType((ChaFileDefine.CoordinateType)coordinate))
                    throw new InvalidDataException("Missing donor coordinate " + coordinate);
                var clothes = c.nowCoordinate.clothes;
                // A standalone KK selection uses the item's own four colour
                // channels. Do not carry the donor's tartan, badge, sleeve or
                // option state onto a new garment. Card presets use ApplyFull.
                clothes.parts[slot].MemberInit();
                clothes.parts[slot].id = id;
                if (slot == 0) Array.Copy(split, clothes.subPartsId, 3);
                bool useDefault = c.loadWithDefaultColorAndPtn;
                try
                {
                    c.loadWithDefaultColorAndPtn = true;
                    c.ChangeClothes(true);
                }
                finally { c.loadWithDefaultColorAndPtn = useDefault; }
                if (clothes.parts[slot].colorInfo.Any(t => t.pattern != 0))
                    throw new InvalidDataException("Unexpected donor pattern on " + id);
                Shoe = slot == 7 ? 0 : 1;
                Hidden = 0;
                Extras = 0;
                Set = 0;
                ApplyFlags(0, Shoe);
                KoikatsuNativeMaterialBridge.Apply(c.gameObject);
                BindClothing();
                Sample(0);
                SyncUpperMask();
                actor.FinishPose744();
                if (!Active(slot) || !c.objClothes[slot] || c.infoClothes[slot] == null ||
                    c.infoClothes[slot].Id != id || clothes.parts[slot].id != id)
                    throw new InvalidDataException("Missing requested item or native fallback: " + DescribeSlots());
                if (slot == 0 && split.Any(x => x > 0) && !clothes.subPartsId.SequenceEqual(split))
                    throw new InvalidDataException("Missing set part: " + string.Join(",", clothes.subPartsId));
            }
            finally { manager.EndLoadAssetBundle(false); }
        }
    }

    internal sealed partial class StudentCapture1003
    {
#pragma warning disable 0649
        [Serializable] sealed class Plan {
            public string batch;
            public bool school;
            public SlotRow[] rows;
            public SlotFile[] files;
            public Task[] tasks;
        }
        [Serializable] sealed class SlotFile { public string name, file, sha256; }
        [Serializable] sealed class SlotRow {
            public int category, distribution;
            public string[] keys, values;
        }
        [Serializable] sealed class Task {
            public string key;
            public int set, slot, id, shoe, extras, coordinate;
            public bool summer;
            public int[] split;
        }
#pragma warning restore 0649
        [Serializable] sealed class Item {
            public string name, asset, bundle;
            public int id, category, kind, coordinate;
        }
        [Serializable] sealed class Stock { public List<Item> items = new(); }
        [Serializable] sealed class Binding {
            public int[] slots, ids, subparts;
            public int active;
            public bool onePiece, noInner, noShorts, coversShorts;
            public string bodyOpen, innerOpen;
            public int[] patterns;
        }

        internal static void RunSlots()
        {
            string home = Path.GetFullPath(Path.Combine(Application.dataPath, "../.."));
            string input = Path.Combine(home, "Input");
            var plan = JsonUtility.FromJson<Plan>(File.ReadAllText(Path.Combine(input,"plan.json")));
            if (plan.batch.Length != 16 || plan.batch.Any(c => !Uri.IsHexDigit(c)))
                throw new InvalidDataException("Unsafe batch directory");
            string output = Path.Combine(home,"Runs",plan.batch);
            Directory.CreateDirectory(output);
            var table = Singleton<Manager.Character>.Instance.chaListCtrl;
            var stock = new Stock();
            foreach (int category in new[]{105,106,107,108,109,110,111,112,200,201,202,210,211,212})
            {
                foreach (var row in table.GetCategoryInfo((ChaListDefine.CategoryNo)category).Values.OrderBy(v=>v.Id))
                    stock.items.Add(new Item {category=category, id=row.Id, name=row.Name, kind=row.Kind,
                        asset=row.GetInfo(ChaListDefine.KeyType.MainData),
                        bundle=row.GetInfo(ChaListDefine.KeyType.MainAB),
                        coordinate=row.GetInfoInt(ChaListDefine.KeyType.Coordinate)});
            }
            File.WriteAllText(Path.Combine(output,"stock.json"), JsonUtility.ToJson(stock,true));
            Debug.Log("[SLOT_STOCK] " + stock.items.Count);
            if (plan.school) SchoolCoordinate744.Install();
            foreach (var file in plan.files)
            {
                if (file.file != file.sha256+".bundle" || file.file != Path.GetFileName(file.file) ||
                    !file.name.StartsWith("chara/", StringComparison.Ordinal) || file.name.Contains("..") ||
                    !file.name.EndsWith(".unity3d", StringComparison.Ordinal))
                    throw new InvalidDataException("Unsupported mod resource");
                var bytes = File.ReadAllBytes(Path.Combine(input, "Bundles", file.file));
                if (Looks05.Digest(bytes) != file.sha256) throw new InvalidDataException("Modified mod resource");
                SchoolCoordinate744.InstallSlotBundle(file.name,bytes);
            }
            foreach (var row in plan.rows)
            {
                var item = new ListInfoBase();
                if (row.keys.Length != row.values.Length || !item.Set(row.category,row.distribution,
                    row.keys.ToList(),row.values.ToList()) || item.Category != row.category || item.Id <= 0)
                    throw new InvalidDataException("Bad KK list entry");
                table.InstallSlotItem(item);
            }
            if (plan.tasks.Length == 0) { Debug.Log("[SLOT_COMPLETE] 0"); return; }
            var library = new LocalKkLibrary(Resources.Load<TextAsset>("kk_v028_v050").text,
                                            Resources.Load<TextAsset>("kk_1047").text);
            var look = Looks03.Entries.Single(x => x.actorId == "1003" && x.variantId == "1003_09_h00");
            look.Prepare(library);
            var parent = new GameObject("slot base").transform;
            var actor = library.Spawn(parent,look.variantId);
            actor.Hair.parent.position += actor.Root.TransformVector(look.Mount);
            var view = new ActorPreview(actor,true);
            var w = actor.WardrobePort;
            var body = w.Body;
            int done = 0;
            foreach (var task in plan.tasks)
            {
                if (string.IsNullOrWhiteSpace(task.key) || task.key != Path.GetFileName(task.key) ||
                    task.key.Contains("..")) throw new InvalidDataException("Unsafe task key");
                try
                {
                    actor.CaptureNeutral1003();
                    if (task.set >= 0)
                    {
                        w.SetSummer(task.summer);
                        w.ApplyFull(task.set,0,task.shoe,0,task.extras);
                        if (!w.Ready || w.Set != task.set) throw new InvalidDataException("Missing preset");
                        if (w.SchoolCard) w.CheckSchool();
                    }
                    else w.ImportItem(task.slot,task.id,task.split,task.coordinate);
                    actor.SampleDesk(0,0,0);
                    view.UpdatePose();
                    actor.CaptureNeutral1003();
                    if (w.Body != body || !w.BaseShape.SequenceEqual(ReadSliders(input)))
                        throw new InvalidDataException("Changed body");
                    if (task.set < 0) w.OmitEmptyEmblems(task.slot);
                    var capture = new StudentCapture1003 { root = parent, folder = Path.Combine(output,task.key) };
                    Directory.CreateDirectory(capture.folder);
                    capture.record.key = task.key;
                    capture.record.set = task.set;
                    capture.record.summer = task.summer;
                    capture.record.outfit = task.set >= 0 ? w.Outfit : w.Character.infoClothes[task.slot].Name;
                    capture.Write(actor,w,false);
                    capture.Bindings(w);
                    Debug.Log("[SLOT_OK] "+task.key+" "+w.Names);
                    done++;
                }
                catch (Exception ex)
                {
                    Debug.LogError("[SLOT_FAIL] "+task.key+" "+ex);
                }
            }
            if (done != plan.tasks.Length) throw new InvalidDataException($"Incomplete batch {done}/{plan.tasks.Length}");
            Debug.Log("[SLOT_COMPLETE] " + done);
        }

        void Bindings(NativeWardrobe744 w)
        {
            var c = w.Character;
            var ordered = w.ActiveClothes.OrderBy(v=>v.name,StringComparer.Ordinal).ToArray();
            var meta = new Binding {
                slots = new[]{-1}.Concat(ordered.Select(w.SlotOf)).ToArray(),
                ids = c.nowCoordinate.clothes.parts.Select(p=>p.id).ToArray(),
                patterns = c.nowCoordinate.clothes.parts.SelectMany(p=>p.colorInfo.Select(t=>t.pattern)).ToArray(),
                subparts = c.nowCoordinate.clothes.subPartsId,
                active = w.ActiveBits(), onePiece = c.notBot || w.SchoolCard,
                noInner = c.notBra, noShorts = c.notShorts, coversShorts = c.hideShortsBot && w.Active(1)
            };
            if (!ordered.Select(x=>x.name).SequenceEqual(record.meshes.Skip(1).Select(x=>x.name)))
                throw new InvalidDataException("Ambiguous slot mapping");
            for (int i=0;i<meta.slots.Length;i++)
            {
                if (i != 0 && meta.slots[i] != 2) continue;
                int index = record.meshes[i].surfaces[0];
                var sheet = record.materials[index];
                var material = i==0 ? w.Body.sharedMaterial : ordered[i-1].sharedMaterial;
                float red=sheet.red, green=sheet.green;
                sheet.red=sheet.green=0;
                string open = SurfaceImage(material,sheet,100+index);
                sheet.red=red;
                sheet.green=green;
                if (i==0) meta.bodyOpen=open; else meta.innerOpen=open;
            }
            File.WriteAllText(Path.Combine(folder,"binding.json"), JsonUtility.ToJson(meta,true));
        }
        // Evaluate the common KK surface's offset, dye and alpha channels into
        // a single albedo map. No plugin shaders are loaded by the converter.
        string MappedImage(Material m, Sheet s, int index)
        {
            var main = m.GetTexture("_MainTex");
            int w=main.width,h=main.height;
            if ((long)w*h > 16777216) throw new InvalidDataException("Texture larger than 4K");
            Color32[] Read(Texture src, Vector4 st)
            {
                if (!src) return null;
                var prev = RenderTexture.active;
                var target = RenderTexture.GetTemporary(w,h,0,RenderTextureFormat.ARGB32,RenderTextureReadWrite.Linear);
                var copy = new Texture2D(w,h,TextureFormat.RGBA32,false,true);
                try
                {
                    Graphics.Blit(src,target,new Vector2(st.x,st.y),new Vector2(st.z,st.w));
                    RenderTexture.active=target;
                    copy.ReadPixels(new Rect(0,0,w,h),0,0);
                    copy.Apply(false,false);
                    return copy.GetPixels32();
                }
                finally { RenderTexture.active=prev; RenderTexture.ReleaseTemporary(target); Object.DestroyImmediate(copy); }
            }
            var rgb=Read(main,s.mainST);
            var alpha=s.alphaMode>.5f ? Read(m.GetTexture("_AlphaMask"),s.maskST) : null;
            var dye=s.hasColor>.5f ? Read(m.GetTexture("_ColorMask"),s.colorST) : null;
            var a1=s.dye1.linear; var a2=s.dye2.linear; var a3=s.dye3.linear;
            for(int i=0;i<rgb.Length;i++)
            {
                Color c=(Color)rgb[i];
                if(s.eye<.5f && s.mainAlpha<.5f)c.a=1;
                c*=s.tint.linear;
                if(s.mode>.5f && s.mode<2.5f)
                {
                    Color k=a1;
                    if(dye!=null)
                    {
                        Color mix=(Color)dye[i];
                        k=Color.Lerp(Color.white,a1,mix.r);
                        k=Color.Lerp(k,a2,mix.g);
                        k=Color.Lerp(k,a3,mix.b);
                    }
                    k.a=1;
                    c*=k;
                }
                if(alpha!=null)
                {
                    Color mask=(Color)alpha[i];
                    if(s.alphaMode>1.5f)
                    {
                        if(s.red>.5f)c.a=Math.Min(c.a,mask.r);
                        if(s.green>.5f)c.a=Math.Min(c.a,mask.g);
                    }
                    else c.a*=mask.r;
                }
                if(s.shader.Contains("Koikatsu Native Surface"))
                    c=Color.Lerp(c,c.linear,s.mode>4.5f?.36f:.88f);
                rgb[i]=c.gamma;
            }
            var result=new Texture2D(w,h,TextureFormat.RGBA32,false);
            try
            {
                result.SetPixels32(rgb); result.Apply(false,false);
                string file="base"+index.ToString("D2")+".png";
                File.WriteAllBytes(Path.Combine(folder,file),result.EncodeToPNG());
                return file;
            }
            finally { Object.DestroyImmediate(result); }
        }
    }
}

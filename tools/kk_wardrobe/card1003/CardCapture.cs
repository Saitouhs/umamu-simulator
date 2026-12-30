// Compiled only into KKCard1003/ProbePlayer. Load listed assets and numeric card
// sections. No BepInEx, Sideloader or other code from the selected game is run.
using System;
using System.IO;
using System.Linq;
using MessagePack;
using UnityEngine;
using M1Prototype.KoikatsuNative;
using Tracen.Gameplay.Characters;

namespace Tracen.Gameplay.World
{
    internal sealed partial class NativeWardrobe744
    {
        // Some KK coordinates intentionally lack outerwear or shoes. Those are
        // empty slots; the original campus wardrobe requires both for its sets.
        internal void FromCard(int index, int shoe, byte[] blob)
        {
            var manager = Singleton<Manager.Character>.Instance;
            var c = Character;
            var source = MessagePackSerializer.Deserialize<ChaFileClothes>(blob);
            var ids = source.parts.Select(p => p.id).ToArray();
            if (ids.Length != 9 || ids.Any(x=>x<0)) throw new InvalidDataException("Bad clothes block");
            manager.BeginLoadAssetBundle();
            try
            {
                RestoreCampusMasks();
                if (!c.ChangeCoordinateType((ChaFileDefine.CoordinateType)index))
                    throw new InvalidDataException("Missing coordinate " + index);
                c.nowCoordinate.clothes = source;
                bool previous = c.loadWithDefaultColorAndPtn;
                try
                {
                    c.loadWithDefaultColorAndPtn = false;
                    c.ChangeClothes(true);
                }
                finally { c.loadWithDefaultColorAndPtn = previous; }
                ApplyFlags(0,shoe);
                KoikatsuNativeMaterialBridge.Apply(c.gameObject);
                Set = 0;
                Extras = Hidden = 0;
                Shoe = shoe;
                BindClothing();
                Sample(0);
                SyncUpperMask();
                actor.FinishPose744();
                var check = MessagePackSerializer.Deserialize<ChaFileClothes>(blob);
                var live = c.nowCoordinate.clothes;
                // ChaControl releases all three dormant jacket rows when a
                // one-piece replaces it. Preserve the raw IDs in the receipt.
                bool cleared = (ids[0]==18 || ids[0]==20) && live.subPartsId.All(id=>id==0)
                    && check.subPartsId.SequenceEqual(new[]{0,7,1});
                if (cleared) Debug.Log($"[CARD_UNUSED_SPLIT] coordinate={index} top={ids[0]}");
                if (!live.parts.Select(p=>p.id).SequenceEqual(ids) ||
                    (!cleared && !live.subPartsId.SequenceEqual(check.subPartsId)))
                    throw new InvalidDataException("Unexpected KK substitution " + DescribeSlots());
                for (int i=0; i<9; i++)
                {
                    OmitEmptyEmblems(i);
                    // The school swimsuit occupies both inner slots in KK.
                    // Its saved lower ID remains valid but has no renderer.
                    if (i==3 && c.notShorts && !Occupied(3))
                    {
                        Debug.Log($"[CARD_COVER] coordinate={index} slot=3 retained={ids[i]}");
                        continue;
                    }
                    if (ids[i]!=0 && (c.infoClothes[i]==null || c.infoClothes[i].Id!=ids[i]))
                        throw new InvalidDataException("Slot id not loaded " + i + " " + DescribeSlots());
                    if (!Active(i)) continue;
                    for (int j=0; j<4; j++)
                    {
                        var a = check.parts[i].colorInfo[j];
                        var b = live.parts[i].colorInfo[j];
                        if (a.baseColor!=b.baseColor || a.pattern!=b.pattern || a.patternColor!=b.patternColor)
                            throw new InvalidDataException($"Card dye changed {index}/{i}/{j}");
                    }
                }
                if (!TemplateHidden || !Body || !RealHead)
                    throw new InvalidDataException("Lost body or head");
            }
            finally { manager.EndLoadAssetBundle(false); }
        }
    }

    internal sealed partial class StudentCapture1003
    {
#pragma warning disable 0649
        [Serializable] sealed class CardInput
        {
            public string run, source, bodyHash, version, archive, guid;
            public string bodyGuid, bodyBundle;
            public LocalKkLibrary.Part face, hair, rig;
            public LocalKkLibrary.Part[] irises;
            public string[] coordinates;
        }
#pragma warning restore 0649

        static string InputDir => Path.GetFullPath(Path.Combine(Application.dataPath, "../../Input"));
        static CardInput request;
        static CardInput Request => request ??= JsonUtility.FromJson<CardInput>(
            File.ReadAllText(Path.Combine(InputDir, "card.json")));

        static byte[] VerifiedBlock(string name, string expected)
        {
            var bytes = File.ReadAllBytes(Path.Combine(InputDir,name));
            if (Looks05.Digest(bytes)!=expected) throw new InvalidDataException("Bad card section " + name);
            return bytes;
        }

        // Patch only the high-poly body prefab. Shape curves, the animator,
        // hit testing, shaders and character lists still use the KK base.
        public static string CardBodyBundle()
        {
            const string name = "chara/oo_base_v028graft_32_df4267729a.unity3d";
            if (Request.bodyGuid!="saitou.v028neck.32_df4267729a.body" ||
                Request.bodyBundle!="dc9cc4b4a737c40bb80a2d50aeeb2b2936525e95d7ec3e61323afff2d982655e")
                throw new InvalidDataException("Unverified card body");
            if (!SchoolCoordinate744.Has(name))
                SchoolCoordinate744.InstallSlotBundle(name, VerifiedBlock("body.bundle",Request.bodyBundle));
            return name;
        }

        // Only after the last export. Compare a change of just the KK height
        // in memory and restore it. No edits to the card or captured assets.
        static void VerifyShape(NativeWardrobe744 w, Transform parent)
        {
            var c = w.Character;
            var original = ReadSliders(InputDir);
            float Span()
            {
                var head = w.Bones["cf_j_head"];
                var ankle = w.Bones["cf_j_leg03_L"];
                return parent.InverseTransformPoint(head.position).y - parent.InverseTransformPoint(ankle.position).y;
            }
            void Height(float value)
            {
                if (!c.SetShapeBodyValue(0,value)) throw new InvalidDataException("Cannot check height");
                c.UpdateShapeBody();
                c.UpdateShapeBodyCalcForce();
            }
            if (!c.fileBody.shapeValueBody.SequenceEqual(original)) throw new InvalidDataException("Body inputs changed");
            float initial = Span();
            Height(.50f);
            float control = Span();
            Height(original[0]);
            float restored = Span();
            Debug.Log($"[CARD_SHAPE] count={original.Length} height={original[0]:F6} headToAnkle={initial:F7} control50={control:F7} restored={restored:F7}");
            if (!c.fileBody.shapeValueBody.SequenceEqual(original) || Mathf.Abs(restored-initial)>.00002f ||
                !float.IsFinite(control) || control-initial<.005f)
                throw new InvalidDataException("Body height response failed");
        }

        public static ChaFileBody CardBody()
        {
            var body = MessagePackSerializer.Deserialize<ChaFileBody>(VerifiedBlock("body.msgpack",Request.bodyHash));
            if (!body.shapeValueBody.SequenceEqual(ReadSliders(InputDir)) || Request.source!=SchoolCoordinate744.Source)
                throw new InvalidDataException("Different body or card");
            return body;
        }

        internal static void RunCard()
        {
            var r = Request;
            if (r.run.Length!=16 || r.run.Any(c=>!Uri.IsHexDigit(c)) || r.coordinates.Length!=7 ||
                r.coordinates[0]!=SchoolCoordinate744.Block || r.version!="0.48.0" ||
                r.guid!="saitou.umapair.collection.1003.28bd5b95513e.native0_48_0")
                throw new InvalidDataException("Different card profile");
            var output = Path.GetFullPath(Path.Combine(InputDir,"../Runs",r.run));
            if (!Directory.Exists(output)) throw new DirectoryNotFoundException(output);
            SchoolCoordinate744.Install();
            var library = new LocalKkLibrary(Resources.Load<TextAsset>("kk_v028_v050").text);
            var look = Looks03.Entries.Single(x=>x.actorId=="1003" && x.variantId=="1003_09_h00");
            // Keep only the 1003 mount and rig conventions. The profile and
            // both irises come from this card's actual Sideloader references.
            look.version = r.version;
            look.irises = r.irises;
            look.fingerprint = r.archive;
            look.profile = new LocalKkLibrary.Profile {
                schemaVersion = 1, guid = r.guid,
                package = new LocalKkLibrary.FileRef { path=Path.Combine(InputDir,"head.zipmod"), sha256=r.archive },
                movement = library.Data.movement, samples = library.Data.samples, body = r.rig,
                variants = new[]{ new LocalKkLibrary.Variant { id=look.variantId, face=r.face, hair=r.hair } }
            };
            look.Prepare(library);
            var parent = new GameObject("player").transform;
            var actor = library.Spawn(parent,look.variantId);
            actor.Hair.parent.position += actor.Root.TransformVector(look.Mount);
            var view = new ActorPreview(actor,true);
            var w = actor.WardrobePort;
            var body = w.Body;
            if (!w.Ready || !view.UniformReady || !w.IsPlayer || library.ProfileCount != 1 ||
                w.Character.fileBody.skinMainColor!=CardBody().skinMainColor)
                throw new InvalidDataException("Incorrect card skin or profile");
            Debug.Log($"[CARD_HEAD] {r.guid} {r.version} face={r.face.listId} hair={r.hair.listId} " +
                $"iris={r.irises[0].listId},{r.irises[1].listId} archive={r.archive}");
            Debug.Log("[CARD_BODY] "+r.bodyHash+" skin="+w.Character.fileBody.skinMainColor);
            if (body.sharedMesh.vertexCount!=9161 || body.bones.Length!=100 || actor.Root.localScale!=Vector3.one)
                throw new InvalidDataException("Body prefab or measurement scale changed");
            Debug.Log($"[CARD_PREFAB] {r.bodyGuid} vertices={body.sharedMesh.vertexCount} bones={body.bones.Length} rootScale={actor.Root.localScale.y:F7}");
            void Capture(string key, int index, bool withHead=false)
            {
                actor.SampleDesk(0,0,0);
                view.UpdatePose();
                actor.CaptureNeutral1003();
                if (w.Body != body || !w.BaseShape.SequenceEqual(ReadSliders(InputDir)) ||
                    !w.Character.fileBody.shapeValueBody.SequenceEqual(w.BaseShape) || actor.Root.localScale!=Vector3.one)
                    throw new InvalidDataException("Changed card body");
                var capture = new StudentCapture1003 { root=parent, folder=Path.Combine(output,key) };
                Directory.CreateDirectory(capture.folder);
                capture.record.key = key;
                capture.record.set = index;
                capture.record.outfit = key;
                capture.Write(actor,w,withHead);
                if (!withHead) capture.Bindings(w);
                Debug.Log($"[CARD_OK] {key} active={w.ActiveBits()} meshes={w.Names}");
            }
            Capture("base", -1);
            w.ApplyFull(0,0,0,0,48);
            Capture("spares", -1);
            w.ApplyFull(SchoolCoordinate744.Set,0,1,0,0);
            w.CheckSchool();
            Capture("head", 0, true);
            Capture("coord0", 0);
            for (int i=1; i<7; i++)
            {
                actor.CaptureNeutral1003();
                var data = VerifiedBlock("coord"+i+".msgpack",r.coordinates[i]);
                w.FromCard(i,1,data);
                Capture("coord"+i, i);
                if (i==1)
                {
                    w.FromCard(i,0,data);
                    Capture("indoor", i);
                }
            }
            VerifyShape(w,parent);
            Debug.Log("[CARD_DONE] "+r.run+" "+r.source);
        }
    }
}

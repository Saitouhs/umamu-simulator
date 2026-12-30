"""Regression tests for progressive conversion, indexing, textures and mesh fixes."""
import hashlib
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile
import zlib

import msgpack

from portable import checksums
from portable.attire import paired_bottom
from portable.card import Invalid, reference
from portable.catalog import signature
from portable.demand import compatible, package_id, select
from portable.identities import _headers
from portable.materials import Palette
from portable.mod_index import candidates
from portable.pixels import png
from portable.remap import unqualified
from portable.sources import _candidates
from portable.eye_depth import iris_correction
from portable.extensions import adjust
from portable.fit import indices
from portable.shape import IDENTITY_TRS
from portable.remap import recover_accessories


class DuplicateAccessory(TestCase):
    def card(self, tagged):
        parts = [dict(type=120, id=0) for _ in range(25)]
        refs = {}
        for n in (20, 23, 24):
            parts[n] = dict(type=126, id=547, parentKey="a_n_waist_f", offset=n)
            if n in tagged:
                field = f"outfit0.accessory{n}.ChaFileAccessory.PartsInfo.id"
                refs[field] = dict(field=field, guid=tagged[n], category=126, id=547, version="2")
        return {"references": refs, "_parts": {"accessories": [parts, [parts[24]]]}}

    def test_only_missing_reference_is_recovered(self):
        data = self.card({20: "example.pack"})
        self.assertEqual(list(recover_accessories(data, 0, {})), [])
        src = reference(data, 126, 547, coordinate=0, part=20)
        dst = reference(data, 126, 547, coordinate=0, part=24)
        self.assertEqual(dst["borrowed_from"], src["field"])
        self.assertEqual((dst["guid"], dst["version"]), ("example.pack", "2"))
        self.assertNotIn("borrowed_from", src)
        self.assertEqual(data["_parts"]["accessories"][0][24]["offset"], 24)
        self.assertEqual(list(recover_accessories(data, 1, {})), [(126, 547)])
        self.assertIsNone(reference(data, 126, 547, coordinate=1, part=0))

    def test_do_not_copy_ambiguous_or_stock_id(self):
        for refs, stock in (({20: "A", 23: "B"}, {}), ({20: "A"}, {"126/547": {}})):
            data = self.card(refs)
            missing = list(recover_accessories(data, 0, stock))
            self.assertEqual(missing, [] if stock else [(126, 547)])
            self.assertIsNone(reference(data, 126, 547, coordinate=0, part=24))

    def test_do_not_copy_temporary_or_stale_slot(self):
        data = self.card({20: "example.pack"})
        data["_parts"]["accessories"][0][20]["id"] = 100000123
        self.assertEqual(set(recover_accessories(data, 0, {})), {(126, 547)})
        self.assertIsNone(reference(data, 126, 547, coordinate=0, part=24))


class EyeDepth(TestCase):
    @staticmethod
    def mesh(z, offset=0., slope=.12):
        return ([(x+offset,y,z+x*slope) for x,y in
                 [(-.026,-.02),(.026,-.02),(.026,.02),(-.026,.02)]],
                [[0,1,2, 2,3,0]])

    def test_six_mm_occlusion_after_posing(self):
        eye = self.mesh(.08)
        # The two depth intervals overlap, but every matching XY point is buried.
        self.assertAlmostEqual(iris_correction(eye, self.mesh(.074)), .00608, places=6)
        self.assertEqual(iris_correction(eye, self.mesh(.08008)), 0)

    def test_normal_or_unrelated_geometry_is_not_moved(self):
        eye = self.mesh(.08)
        for iris in [None, self.mesh(.08003), self.mesh(.0799), self.mesh(.05),
                     self.mesh(.074, offset=.04), self.mesh(.079, slope=-.30)]:
            self.assertEqual(iris_correction(eye, iris), 0)


class Demand(TestCase):
    @staticmethod
    def sample():
        outfits = [dict(index=i,ids=[0]*9) for i in range(3)]
        outfits[0]["ids"][1] = 73
        outfits[1]["ids"][0] = 333
        return dict(selected=2,coordinates=outfits,references={
            "face":dict(field="ChaFileFace.headId",category=100,id=1,guid="A"),
            "top1":dict(field="outfit1.ChaFileClothes.ClothesTop",category=105,id=333,guid="B"),
            "outfit0.ChaFileClothes.ClothesBot":dict(field="outfit0.ChaFileClothes.ClothesBot",
                                                    category=106,id=73,guid="C"),
            "part":dict(field="outfit2.accessory5.ChaFileAccessory.PartsInfo.id",category=122,id=5,guid="D"),
        },_parts=dict(face=dict(headId=1),hair=dict(parts=[]),accessories=[[],[],[]]))

    def test_filter_alias_and_skip_unrequested_reverse_ids(self):
        info=self.sample()
        select(info,[2])
        self.assertEqual(set(info["references"]),{"face","part"})
        # A deferred outfit must not be unpacked or enter the reverse ID scan.
        blocks=[None,None,msgpack.packb(dict(parts=[]))]
        self.assertEqual(unqualified(info,blocks,{}),set())
        self.assertEqual(len(info["coordinates"]),3)
        self.assertEqual(info["selected"],2)

    def test_bad_request_order_or_package_path(self):
        for order in ([],[1],[2,3],[2,-1],[2,2],[2,True],[2,"0"]):
            with self.assertRaises(Invalid):
                select(self.sample(),order)
        for text in ("../abcdef1234567","00"*9,"0"*15+"g","00"*8+"\n",None):
            self.assertFalse(package_id(text))
        self.assertTrue(package_id("d0"*8))

    def test_reject_changed_baked_sources(self):
        old=self.sample()
        old.update(actor="A",card_sha256="a",body_guid="stock-f",mods={"A":{"sha256":"a"}})
        select(old,[2])
        other=self.sample()
        other.update(actor="A",card_sha256="a",body_guid="stock-f",mods={"A":{"sha256":"a"},"B":{}})
        self.assertTrue(compatible(old,other))
        other["mods"]["A"]["sha256"]="b"
        self.assertFalse(compatible(old,other))
        other["mods"]["A"]["sha256"]="a"
        other["references"]["part"]["migration"]=dict(guid="unknown",id=17)
        self.assertFalse(compatible(old,other))

    def test_pair_requires_explicit_matching_bottom_and_not_one_piece(self):
        info=self.sample()
        self.assertTrue(paired_bottom(info,0,{"_guid":"C","Coordinate":"0"}))
        self.assertFalse(paired_bottom(info,0,{"_guid":"C","Coordinate":"2"}))
        self.assertFalse(paired_bottom(info,0,{"_guid":"D","Coordinate":"0"}))
        self.assertFalse(paired_bottom(info,1,{"_guid":"C","Coordinate":"0"}))


class SnapshotRecovery(TestCase):
    @skipUnless(os.name == "nt", "portable converter uses a Windows directory lock")
    def test_verified_snapshot_can_repair_incomplete_lookup(self):
        from portable import cache

        info = dict(card_sha256="card", actor="demo", label="demo", selected=0,
                    references={}, mods={}, body_guid="stock-f", coordinates=[{}],
                    loaded=[0], stock_inputs={})
        library = dict(id="local", sha256="test", driver="WARP")

        def build(dest, *_args, **_kwargs):
            catalog = dict(card=dict(sha256="card", portable=5), presets=[{}, {}])
            raw = cache.json_bytes(catalog)
            rev = cache.digest(raw)[:16]
            folder = dest/"slots"/rev
            folder.mkdir(parents=True)
            (folder/"catalog.json").write_bytes(raw)
            return dict(revision=rev, body=dict(vertices=1), head=dict(sha256="head"),
                        items=1, coordinates=1, presets=2)

        with (TemporaryDirectory() as tmp,
              patch.object(cache, "installation", return_value=Path(tmp)/"KK"),
              patch.object(cache, "ensure", return_value=({}, library)),
              patch.object(cache, "read_card", return_value=b""),
              patch.object(cache, "decode", return_value=(info, {}, [{}])),
              patch.object(cache, "dependencies", return_value=({}, None, 0)),
              patch.object(cache, "build", side_effect=build) as cook):
            output = Path(tmp)/"Data"

            def convert():
                return cache.convert("KK", "a.png", output, lambda *_: None, current=True)

            first = convert()
            index = output/"Index"
            marker, = index.glob("package-*.json")
            snapshot, = index.glob("snapshot-*.json")
            original = cache.load(marker)
            checked = cache.load(snapshot)
            for bad in ({"id": first["id"]}, {"id": first["id"], "receipt": "bad"}, {}):
                cache.save(marker, bad)
                result = convert()
                self.assertEqual((result["cache"], result["id"]), ("hit", first["id"]))
                self.assertEqual(cache.load(marker), original)
                self.assertEqual(cache.load(snapshot), checked)
            cook.assert_called_once()
            # Damaging the actual payload must still prevent a hit.
            payload, = Path(first["path"]).rglob("catalog.json")
            payload.write_bytes(b"damaged")
            second = convert()
            self.assertEqual(second["cache"], "built")
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(payload.read_bytes(), b"damaged")


class TextureCache(TestCase):
    @staticmethod
    def pixels(image):
        start=image.index(b"IDAT")
        size=int.from_bytes(image[start-4:start],"big")
        return zlib.decompress(image[start+4:start+4+size])

    def test_large_rgba_is_lossless_including_alpha_and_orientation(self):
        width,height=512,128
        raw=b"".join(bytes([y,21,17,255-y])*width for y in range(height))
        for reverse in (True,False):
            image=png(width,height,raw,4,bottom_up=reverse)
            rows=range(height-1,-1,-1) if reverse else range(height)
            self.assertEqual(self.pixels(image),b"".join(b"\x00"+bytes([i,21,17,255-i])*width for i in rows))

    def test_identical_frames_share_only_with_matching_kind_and_shape(self):
        colors=Palette.__new__(Palette)
        colors.surfaces={}
        def frame(w,h,mode):
            return colors._surface(w,h,bytearray([123,81,93,17]*4),mode)
        self.assertIs(frame(2,2,"eye"),frame(2,2,"eye"))
        self.assertNotEqual(frame(2,2,"eye"),frame(2,2,"mask"))
        self.assertNotEqual(frame(2,2,"eye"),frame(1,4,"eye"))
        self.assertEqual(len(colors.surfaces),3)


class ModIndex(TestCase):
    @staticmethod
    def write(path,tag):
        with ZipFile(path,"w") as z:
            z.writestr("manifest.xml","<manifest><guid>"+tag+"</guid><version>1</version></manifest>")

    def test_directory_ids_repack_move_and_invalid_headers(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            sub=root/"子目录"
            sub.mkdir()
            bad=root/"old.zipmod"
            bad.write_bytes(b"invalid")
            for i in range(70):
                self.write(sub/f"服装{i}.ZipMOD",str(i))
            (sub/"skip.txt").write_bytes(b"ignore")
            def scan(hints):
                return _headers(root,hints,lambda *_:None)
            files,paths,count=scan({})
            self.assertEqual((count,len(paths)),(71,71))
            self.assertTrue(files[bad.name]["excluded"])
            self.assertEqual(list(candidates(root)),[(file,signature(file)) for file in _candidates(root)])
            self.assertEqual(scan(files)[2],0)
            self.write(bad,"repaired")
            (sub/"服装0.ZipMOD").rename(root/"renamed.zipmod")
            (sub/"服装1.ZipMOD").unlink()
            self.write(sub/"服装2.ZipMOD","changed")
            after,paths,count=scan(files)
            self.assertEqual((count,len(paths)),(3,70))
            self.assertEqual(after[bad.name]["guid"],"repaired")
            self.assertEqual(after["renamed.zipmod"]["guid"],"0")
            self.assertEqual(after["子目录/服装2.ZipMOD"]["guid"],"changed")
            self.assertEqual(scan(after)[2],0)


class GraftedJoints(TestCase):
    @staticmethod
    def skeleton():
        layout = dict(names=["Hip","Sp_Hi_MSkirt0_F_00"],ids=[0,-1],parents=[-1,0])
        return dict(kk_names=["body"],local=[IDENTITY_TRS],parents=[-1],
                    standard=layout,full={k:v.copy() for k,v in layout.items()},body_joints=1)

    @staticmethod
    def clothes(height):
        rest=list(IDENTITY_TRS)
        rest[1]=height
        table={1:("body",0,IDENTITY_TRS,None), 2:("sp_skirt",1,rest,None),
               3:("Sp_Hi_MSkirt0_F_00",2,IDENTITY_TRS,None)}
        return SimpleNamespace(node=table.__getitem__)

    def test_same_names_different_rest_chain(self):
        for a,b in ((.6,.8),(.8,.6)):
            rig=self.skeleton()
            first=indices(rig,self.clothes(a),[3,1],graft=True)
            second=indices(rig,self.clothes(b),[3,1],graft=True)
            self.assertNotEqual(first[0],second[0])
            self.assertEqual(first[1],second[1])
            self.assertEqual(first,indices(rig,self.clothes(a),[3,1],graft=True))
            self.assertEqual(second,indices(rig,self.clothes(b),[3,1],graft=True))
            for joint,height in ((first[0],a),(second[0],b)):
                self.assertEqual(rig["local"][rig["parents"][joint]][1],height)
            names=rig["full"]["names"]
            self.assertEqual(len(names),len(set(names)))
            self.assertEqual(len([n for n in names if n.startswith("Sp_Slot_MSkirt0_")]),2)

    def test_abmx_adjustments_follow_both_local_chains(self):
        bone="Sp_Hi_MSkirt0_F_00"
        rig=self.skeleton()
        for height in (.46,.52):
            indices(rig,self.clothes(height),[3],graft=True)
        mod=([1.,1.,1.],1.,[0.,.03,0.],[0.,0.,0.])
        info={"_parts":{"bones":{1:{bone:mod}}}}
        local=adjust(info,zip(rig["kk_names"],rig["local"]),{},aliases=rig["joint_aliases"])
        self.assertEqual(len(local),2)
        self.assertTrue(all(abs(v[1]-.03)<1.e-6 for v in local.values()))
        self.assertEqual(info["_parts"]["applied_bones"],{(1,bone)})


class ChecksumCompatibility(TestCase):
    @skipUnless(os.name=="nt","system provider on Windows")
    def test_native_matches_hashlib_including_binary_nuls_and_multi_chunk_files(self):
        native=checksums._system_hasher()
        raw=bytes(range(256))*8261+b"\0\xff"
        with patch.object(checksums,"_native",native):
            for chunk in (b"",raw[:65535],raw[:65536],raw,bytearray(raw),memoryview(raw)):
                expected=hashlib.sha256(chunk).hexdigest()
                self.assertEqual(checksums.digest(chunk),expected)
                self.assertEqual(checksums.file_digest(BytesIO(chunk)),expected)
            self.assertEqual(native([raw[:7],raw[7:]]),hashlib.sha256(raw).hexdigest())

    def test_failed_provider_rewinds_before_using_fallback(self):
        data=b"a\0b"*512000
        def fail(chunks):
            next(iter(chunks))
            raise OSError("provider unavailable")
        with patch.object(checksums,"_native",fail):
            self.assertEqual(checksums.digest(data),hashlib.sha256(data).hexdigest())
            with TemporaryDirectory() as tmp:
                path=Path(tmp)/"binary"
                path.write_bytes(data)
                with path.open("rb") as stream:
                    self.assertEqual(checksums.file_digest(stream),hashlib.sha256(data).hexdigest())

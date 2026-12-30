"""Original synthetic fixtures only. No game, card files or commercial meshes required."""
import hashlib
import lzma
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from zipfile import ZipFile

import lz4.block
import msgpack

from portable.assets import Archive, Stream, _Pages, _expand
from portable.card import BODY_PLUGIN, RESOLVER, Invalid, decode, reference
from portable.identities import relative, resolve, thumbnail_alias
from portable.pixels import png
from portable.png_image import decode as decode_texture, header
from portable.rig import IDENTITY, Rig, surface_normals
from portable.attire import fill_weight_gaps, uniform_hair
from portable.sources import MissingMods
from portable.resources import Resources
from portable.remap import unqualified
from portable.extensions import ABMX, HAIR, MATERIAL, adjust, finish, unpack_blob, variant


def block(value, width=4):
    return len(value).to_bytes(width, "little") + value


def sample(sex=1, *, additions=None, name="Sample", count=2, scale=.5,
           selected=0, custom_head=52, hidden=0):
    """Assemble the native KK PNG tail, including optional legacy extensions."""
    pack = msgpack.packb
    face = dict(shapeValueFace=[.5]*custom_head, headId=0)
    body = dict(shapeValueBody=[scale]*44, skinMainColor=[.76, .75, .74, 1])
    hair = dict(parts=[dict(id=0)]*4)
    clothes = dict(parts=[dict(id=i+2) for i in range(9)])
    wardrobe = [block(pack(clothes)) + block(pack({"parts": []}))]*count
    status = dict(coordinateType=selected, clothesState=bytes([hidden])+bytes(8), shoesType=1)
    blocks = {
        "Parameter": pack(dict(sex=sex, lastname=name, firstname="Test")),
        "Status": pack(status),
        "Custom": b"".join(block(pack(item)) for item in (face, body, hair)),
        "Coordinate": pack(wardrobe),
    }
    if additions is not None:
        blocks["KKEx"] = pack(additions)
    parts, data = [], b""
    for key, value in blocks.items():
        parts.append(dict(name=key, pos=len(data), size=len(value)))
        data += value
    image = png(4, 2, bytes(range(24)), 3)
    return (image + (100).to_bytes(4, "little") + block("【KoiKatuChara】".encode(), 1)
            + block(b"0.0.0", 1) + block(b"") + block(pack({"lstInfo": parts[::-1]}))
            + block(data, 8))


def with_refs(*records):
    return {RESOLVER: [1, {"info": [msgpack.packb(v) for v in records]}]}


def ref(guid="author.hair", number=19, prop="ChaFileHair.HairBack", **metadata):
    return dict(ModID=guid, Property=prop, Slot=number, **metadata)


class GeneralCard(TestCase):
    def test_vanilla_sex_and_original_outfit(self):
        for sex, body in ((0, "stock-m"), (1, "stock-f")):
            info, _, cloth = decode(sample(sex, count=9, selected=8, hidden=2))
            self.assertEqual(info["body_guid"], body)
            self.assertEqual(info["selected"], 8)
            self.assertEqual(info["shoe"], 8)
            self.assertEqual(info["states"][0], 2)
            self.assertEqual(len(cloth), 9)
            self.assertEqual(info["references"], {})
            self.assertEqual(info["coordinates"][8]["ids"], list(range(2, 11)))

    def test_card_identity_is_content_based_and_independent_of_names(self):
        raw = sample(name="../../unsafe")
        a = decode(raw)[0]
        b = decode(sample(name="../../unsafe", scale=.7))[0]
        self.assertEqual(a["label"], b["label"])
        self.assertEqual(a["card_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertNotEqual(a["actor"], b["actor"])
        self.assertRegex(a["actor"], r"^kk_[a-f0-9]{20}$")

    def test_bad_controls_and_coordinates_do_not_silently_default(self):
        for kwargs in (dict(sex=4), dict(count=0), dict(count=33), dict(selected=2),
                       dict(custom_head=51), dict(scale=float("nan")), dict(scale=5)):
            with self.subTest(kwargs), self.assertRaises(Invalid):
                decode(sample(**kwargs))
        self.assertTrue(decode(sample(scale=1.2))[0]["approximations"])

    def test_default_body_alias_and_per_coordinate_overlays(self):
        image = png(1, 1, b"\x80\x90\xa0", 3)
        extra = {
            BODY_PLUGIN: [1, dict(BodyGUID="Default.Body.Male")],
            "KSOX": [1, {"Lookup": msgpack.packb({0: {}, 1: {2: 3}}), "_TextureID_3": image}],
        }
        info = decode(sample(0, additions=extra, selected=1))[0]
        self.assertEqual(info["body_guid"], "stock-m")
        self.assertEqual(info["_parts"]["overlays"][2], image)
        self.assertTrue(info["approximations"])

    def test_legacy_accessory_restores_original_slot_from_local_slot(self):
        extra = with_refs(ref("pkg", 72, "outfit.0accessory0.ChaFileAccessory.PartsInfo.id",
                              LocalSlot=100000012))
        extra["moreAccessories"] = [1, {"additionalAccessories": (
            '<root><accessorySet type="0"><accessory type="122" id="100000012" '
            'parentKey="anchor" addMove00x="2.3"/></accessorySet></root>')}]
        info = decode(sample(additions=extra))[0]
        part = info["_parts"]["accessories"][0][0]
        self.assertEqual(part["id"], 72)
        self.assertEqual(part["addMove"][2][0], [2.3, 0., 0.])
        self.assertEqual(part["addMove"][2][2], [1., 1., 1.])
        self.assertEqual(reference(info, 122, 72, coordinate=0, part=0)["guid"], "pkg")
        self.assertIsNone(reference(info, 122, 72, coordinate=1, part=0))

    def test_same_id_in_two_packs_is_scoped_by_exact_property(self):
        inner, outer = ["outfit0.ChaFileClothes.ClothesShoes"+s for s in ("Inner", "Outer")]
        extra = with_refs(ref("inside", 12, inner), ref("outside", 12, outer),
                          ref("dye", 6, inner+"Pattern1"), ref("iris", 3, "ChaFileFace.Pupil1"))
        info = decode(sample(additions=extra))[0]
        self.assertEqual(reference(info, 112, 12, prop=inner)["guid"], "inside")
        self.assertEqual(reference(info, 112, 12, prop=outer)["guid"], "outside")
        self.assertIsNone(reference(info, 112, 12, prop=outer.replace("outfit0", "outfit1")))
        self.assertIsNone(reference(info, 408, 3, role="right"))
        self.assertEqual(reference(info, 430, 6, prop=inner+"Pattern1")["guid"], "dye")
        with self.assertRaises(Invalid):
            reference(info, 112, 12, coordinate=0)

    def test_conflicting_references_and_unsafe_accessory_text(self):
        with self.assertRaises(Invalid):
            decode(sample(additions=with_refs(ref("one"), ref("two"))))
        with self.assertRaises(Invalid):
            decode(sample(additions={"moreAccessories": [1, {"additionalAccessories": "<!DOCTYPE x>"}]}))


class UniformHair(TestCase):
    @staticmethod
    def part(token, socket="a_n_headtop", kind=122, guid="example", hide=False, custom=False):
        return (token, dict(type=kind,parentKey=socket),
                dict(Name=token or "",Parent="a_n_headside",_guid=guid), hide, custom)

    def test_opaque_multipart_wig_and_unrelated_accessories(self):
        entries = [self.part("piece1"), self.part("piece2",kind=123),
                   self.part("wig_display", "a_n_back", custom=True),
                   self.part("hair_color", "a_n_wrist_L"), self.part("tie", "a_n_neck",124),
                   self.part("props", "a_n_megane",123), self.part("piece2",kind=123)]
        self.assertEqual(uniform_hair(entries,False), (["piece1","piece2"],False))
        self.assertEqual(uniform_hair(entries,True), ([],False))
        self.assertEqual(uniform_hair(entries+[self.part(None,hide=True)],True),
                         (["piece1","piece2"],True))

    def test_base_hair_with_extensions_but_no_swim_cap(self):
        cap = self.part("cap",guid="stock",hide=True)
        entries = [cap, self.part("fringe",custom=True), self.part("pin","a_n_hair_pin",121),
                   self.part("付け毛",kind=123), self.part("custom_hair","",hide=True)]
        self.assertEqual(uniform_hair([cap],True), ([],False))
        self.assertEqual(uniform_hair(entries,True), (["fringe","pin","付け毛","custom_hair"],True))


class LocalMods(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.abdata = self.root/"abdata"
        self.abdata.mkdir()
        self.mods = self.root/"mods"
        self.mods.mkdir()

    def write(self, filename, guid="author.hair", version="1.0", *, ids=(19,), payload=b"v1",
              depends="", bundle="chara/hair.unity3d", body=""):
        path = self.mods/filename
        path.parent.mkdir(exist_ok=True, parents=True)
        with ZipFile(path, "w") as z:
            z.writestr("manifest.xml", f"<manifest><guid>{guid}</guid><version>{version}</version>"
                       f"<name>Card fixture</name>{body}</manifest>")
            z.writestr("abdata/"+bundle, payload)
            lines = ["101", "0", "fixture", "ID,Name,MainAB,MainData,MainTexAB"]
            lines += [f'{id_},"Hair, {i}",{bundle},prefab,{depends}' for i,id_ in enumerate(ids)]
            z.writestr("abdata/list/characustom/任意.csv", "\n".join(lines).encode("utf-8-sig"))
        return path

    def find(self, extra=None, hints=None):
        info = decode(sample(additions=extra or with_refs(ref())))[0]
        result = resolve(self.mods, info, hints or {}, lambda *_: None, abdata=self.abdata)
        return info, *result

    def test_version_rename_repack_and_cached_metadata(self):
        old = self.write("original.zipmod", version="1.2")
        new = self.write("改名/新文件.zipmod", version="1.10")
        _, selected, paths, hints, _ = self.find()
        self.assertEqual(paths["author.hair"], new)
        self.assertEqual(self.find(with_refs(ref(ModVersion="1.2")))[2]["author.hair"], old)
        self.assertEqual(self.find(hints=hints)[4], 0)
        renamed = new.with_name("新位置.zipmod")
        new.rename(renamed)
        self.assertEqual(self.find(hints=hints)[2]["author.hair"], renamed)
        self.write("改名/新位置.zipmod", version="1.10", payload=b"repacked")
        self.assertNotEqual(self.find(hints=hints)[1]["author.hair"]["sha256"],
                            selected["author.hair"]["sha256"])

    def test_explain_missing_version_and_conflicting_ids(self):
        with self.assertRaises(MissingMods) as cm:
            self.find()
        self.assertEqual(cm.exception.missing[0]["status"], "missing")
        self.write("m.zipmod", ids=(73,))
        with self.assertRaises(MissingMods) as cm:
            self.find(with_refs(ref(Version="7")))
        self.assertEqual(cm.exception.missing[0]["status"], "version")
        with self.assertRaisesRegex(MissingMods, "101/19"):
            self.find()
        self.write("m.zipmod", ids=(19,19))
        with self.assertRaisesRegex(MissingMods, "重复"):
            self.find()

    def test_shared_bundle_fingerprint_and_ambiguity(self):
        source = "chara/shared.unity3d"
        self.write("hair.zipmod", depends=source)
        self.write("common.zipmod", "common", ids=(), bundle=source)
        info, selections, *_ = self.find()
        self.assertEqual(info["shared_bundles"], {"common": [source]})
        self.assertEqual(set(selections), {"author.hair", "common"})
        self.write("other.zipmod", "other", ids=(), bundle=source)
        with self.assertRaisesRegex(Invalid, "同名"):
            self.find()
        (self.abdata/"chara").mkdir()
        (self.abdata/source).write_bytes(b"fixture")
        self.assertNotIn("common", self.find()[1])

    def test_only_material_thumbnail_aliases_are_optional(self):
        self.assertTrue(thumbnail_alias("ColorMaskAB", "CHARA/Thumb.unity3d"))
        self.assertFalse(thumbnail_alias("MainAB", "chara/thumb.unity3d"))
        self.assertFalse(thumbnail_alias("MainTexAB", "chara/pack/thumb.unity3d"))
        with self.assertRaises(Invalid):
            thumbnail_alias("MainTexAB", "../chara/thumb.unity3d")

    def test_thumbnail_alias_is_not_a_shared_material_library(self):
        alias = r"Chara\THUMB.unity3d"
        self.write("hair.zipmod", depends=alias)
        for name in ("one", "two"):
            self.write(name+".zipmod", name, ids=(), bundle="chara/thumb.unity3d")
        info, selected, paths, *_ = self.find()
        self.assertEqual(set(selected), {"author.hair"})
        # Both providers could also be selected independently by this card.
        paths.update({g: self.mods/(g+".zipmod") for g in ("one", "two")})
        assets = Resources(self.abdata, {}, info, paths)
        row = dict(assets.rows["author.hair",101,19], _guid="author.hair", MainTex="hair")
        seen = []
        class Bundle:
            def image(self, name, **opts):
                return name
        def lookup(source, guid):
            seen.append((source, guid))
            return Bundle()
        assets.book = lookup
        self.assertEqual(assets.image(row,"MainTex"), "hair")
        self.assertEqual(seen, [("chara/hair.unity3d", "author.hair")])
        assets.members["author.hair"]["abdata/chara/thumb.unity3d"] = "local"
        self.assertEqual(assets.image(row,"MainTex"), "hair")
        self.assertEqual(seen[-1], (alias, "author.hair"))

    def test_body_only_pack_and_no_mod_card(self):
        body = ("<body><guid>example.body</guid><oo_base><file>chara/my.unity3d</file>"
                "<asset>my_body</asset></oo_base></body>")
        self.write("body.zipmod", "body.owner", body=body, ids=(), bundle="chara/my.unity3d")
        info = self.find({BODY_PLUGIN: [1, {"BodyGUID": "example.body"}]})[0]
        self.assertEqual(info["references"]["body"]["guid"], "body.owner")
        self.assertEqual(info["_parts"]["body_source"]["asset"], "my_body")
        native = decode(sample())[0]
        self.assertEqual(resolve(self.mods, native, {}, lambda *_: None), ({}, {}, None, 0))

    def test_manifest_id_migration_and_exact_original_preference(self):
        rules = ('<migrationInfo><info category="bo_hair_b" guidOld="author.hair" '
                 'idOld="019" idNew="027"/></migrationInfo>')
        self.write("moved.zipmod","other.hair",ids=(27,),body=rules)
        info,selected,paths,hints,_ = self.find()
        self.assertEqual(set(selected),{"other.hair"})
        self.assertEqual(info["references"]["hair"]["id"],19)
        self.assertEqual(info["references"]["hair"]["migration"],dict(guid="other.hair",id=27))
        resources = Resources(self.abdata,{"rows":{}},info,paths)
        self.assertEqual(resources.row(101,19,role="hair")["ID"],"27")
        with self.assertRaises(MissingMods):
            self.find(with_refs(ref(ModVersion="1.0")))
        self.write("original.zipmod",ids=(19,))
        exact,selected,_,_,_ = self.find(hints=hints)
        self.assertEqual(set(selected),{"author.hair"})
        self.assertNotIn("migration",exact["references"]["hair"])

    def test_central_redirect_chain_and_missing_new_source(self):
        rules = ('<migrationInfo><info migrationType="MigrateAll" guidOld="author.hair" '
                 'guidNew="v2"/><info guidOld="v2" guidNew="v3" category="101" '
                 'idOld="19" idNew="76"/></migrationInfo>')
        self.write("manifest.zipmod","rules",ids=(),body=rules)
        with self.assertRaises(MissingMods) as error:
            self.find()
        self.assertEqual(error.exception.missing[0]["guid"],"v3")
        self.write("final.zipmod","v3",ids=(76,))
        info,selected,*_ = self.find()
        self.assertEqual(set(selected),{"rules","v3"})
        self.assertEqual(info["references"]["hair"]["migration"],{"guid":"v3","id":76})
        self.assertEqual(info["migration_sources"],["rules"])

    def test_migration_does_not_guess_conflicting_rules_or_loop(self):
        def redirect(a,b):
            return f'<info migrationType="MigrateAll" guidOld="{a}" guidNew="{b}"/>'
        for last,error in [(redirect("v2","author.hair"),"循环"),(redirect("author.hair","v3"),"冲突")]:
            rules = "<migrationInfo>"+redirect("author.hair","v2")+last+"</migrationInfo>"
            self.write("redirect.zipmod","rules",ids=(),body=rules)
            with self.assertRaisesRegex(Invalid,error):
                self.find()

    def test_legacy_row_search_needs_unique_category_and_slot(self):
        self.write("old.zipmod","unique",ids=(91,92))
        def lookup(cache):
            data = decode(sample())[0]
            _,paths,hints,_ = resolve(self.mods,data,cache,lambda *_:None,untagged={(101,91)})
            return Resources(self.abdata,{"rows":{}},data,paths),hints
        resources,hints = lookup({})
        self.assertEqual(resources.row(101,91)["_guid"],"unique")
        self.assertIn("unique",resources.info["approximations"][0])
        with self.assertRaisesRegex(Invalid,"缺少资源"):
            resources.row(102,91)
        self.write("another.zipmod","another",ids=(91,))
        ambiguous,_ = lookup(hints)
        with self.assertRaisesRegex(Invalid,"多个候选"):
            ambiguous.row(101,91)

    def test_scan_ignores_stock_explicit_and_session_ids(self):
        info,_,clothes = decode(sample(additions=with_refs(ref())))
        info["_parts"]["hair"]["parts"] = [{"id":v} for v in (19,90,100001234,123)]
        stock = {"104/123":{},**{f"{105+min(i,7)}/{i+2}":{} for i in range(9)}}
        self.assertEqual(unqualified(info,clothes,stock),{(102,90)})

    def test_no_escaping_asset_paths(self):
        for path in ("../x", "abdata/../../x", r"\\server\asset", "C:/outside", "/absolute"):
            with self.subTest(path), self.assertRaises(Invalid):
                relative(path)


class ExtensionData(TestCase):
    def test_abmx_compressed_local_transform_for_the_selected_coordinate(self):
        import math
        base = [[1,1,1],1]
        edit = [[1,2,.5],1.5,[0,.1,-.25],[0,90,0]]
        rows = [["joint",[base,edit],1],["ornament",[[[2,2,2],1]],13]]
        raw = msgpack.packb(rows)
        blob = b"\xd2"+struct.pack(">I",len(raw))+lz4.block.compress(raw,store_size=False)
        extra = {ABMX:[2,{"boneData":msgpack.packb(msgpack.ExtType(99,blob))}]}
        info,_,_ = decode(sample(additions=extra,selected=1))
        rest = [1,2,3,0,0,0,1,1,1,1]
        data = adjust(info,[("joint",rest),("ornament",rest)],{})
        self.assertEqual(data["joint"][:3],[1.5,3.1,4.25])
        self.assertEqual(data["joint"][7:],[1,2,.5])
        self.assertAlmostEqual(data["joint"][4],math.sqrt(.5))
        self.assertNotIn("ornament",data)
        self.assertEqual(adjust(info,[("ornament",rest)],{},13)["ornament"][7:],[2,2,2])
        finish(info)
        self.assertEqual(info["extensions"]["abmx"],2)
        self.assertEqual(rest,[1,2,3,0,0,0,1,1,1,1])

    def test_bad_or_expanding_optional_blob_does_not_corrupt_other_layers(self):
        legacy = png(2,2,bytes(16),4)
        for chunk in (b"\xd2\xff\xff\xff\xffA", b"\xd2\0\0\0\x32\x81"):
            with self.assertRaises(Invalid):
                unpack_blob(msgpack.packb(msgpack.ExtType(99,chunk)))
            extra = {ABMX:[2,{"boneData":msgpack.packb(msgpack.ExtType(99,chunk))}],
                     "KSOX":[1,{"BodyOver":legacy,"EyeUnderR":legacy}]}
            data,_,_ = decode(sample(additions=extra))
            self.assertTrue(data["approximations"])
            self.assertEqual(data["_parts"]["overlays"],{1:legacy,9:legacy})
            self.assertNotIn("bones",data["_parts"])

    def test_different_outfit_layers_never_alias_a_stock_or_other_coordinate(self):
        red = png(1,1,b"\xff\0\0\xff",4)
        blue = png(1,1,b"\0\0\xff\xff",4)
        entries = {0:{"ct_shoes_inner":[red,True]},1:{"ct_shoes_inner":[blue,False]}}
        extra = {"KCOX":[1,{"Overlays":msgpack.packb(entries)}],
                 HAIR:[0,{"HairAccessories":msgpack.packb({0:{2:{"ColorMatch":True,"HairLength":.5}}})}]}
        data,_,_ = decode(sample(additions=extra))
        self.assertNotEqual(variant(data,1,0,7),variant(data,1,1,7))
        self.assertEqual(variant(data,1,0,8),{})
        self.assertNotEqual(variant(data,2,0,2),variant(data,2,1,2))
        self.assertEqual(variant(data,2,0,3),{})

    @skipUnless(sys.platform=="win32","Windows Imaging Component")
    def test_material_editor_is_scoped_by_object_coordinate_slot_and_name(self):
        from types import SimpleNamespace
        from portable.materials import Palette
        tex = png(1,1,b"\xee\x02\xac\xff",4)
        rows = [{"ObjectType":1,"CoordinateIndex":1,"Slot":3,"MaterialName":"fabric",
                 "Property":"MainTex","TexID":42}]
        extra = {MATERIAL:[0,{"MaterialTexturePropertyList":msgpack.packb(rows),
                              "TextureDictionary":msgpack.packb({42:tex})}]}
        data,_,_ = decode(sample(additions=extra))
        p = Palette(SimpleNamespace(info=data,db={"stock":{}}),{},None)
        self.assertEqual(p.replacement(1,1,3,{"name":"fabric (Instance)"})[-1],b"\xee\x02\xac\xff")
        for args in ((1,0,3,"fabric"),(1,1,2,"fabric"),(2,1,3,"fabric"),(1,1,3,"other")):
            self.assertIsNone(p.replacement(*args[:3],{"name":args[3]}))


class NativeBuffers(TestCase):
    @staticmethod
    def atlas(w,h,painter=None,texels=b"",space=1):
        archive = Archive.__new__(Archive)
        archive.identity=("fixture.mod","chara/test.unity3d")
        archive.later_textures=False
        archive.painter=painter
        archive.notes=[]
        stream = Stream(block(b"body")+struct.pack("<4I",w,h,len(texels),5)+bytes(36)+
                        struct.pack("<I",space)+block(texels))
        return archive,stream

    def test_texture_dimensions_rejected_before_reading_pixel_data(self):
        for size in [(0,2),(8193,1),(2049,8192),(4097,4096)]:
            archive,stream=self.atlas(*size)
            with self.assertRaisesRegex(Invalid,rf"fixture.mod.*test.unity3d.*body.*{size[0]}×{size[1]} fmt=5"):
                archive.pixels(stream)

    @skipUnless(sys.platform=="win32", "Direct3D 11 WARP")
    def test_long_atlas_argb_alpha_and_mask_colour_space(self):
        from portable.paint import Painter, fit_texture
        with Painter(software=True) as painter:
            for srgb in (False,True):
                # Same height and ARGB32 format as a long body atlas.
                data = bytes([66,46,126,218])*(4*3072)+bytes([239,173,70,33])*(4*3072)
                archive,stream=self.atlas(4,6144,painter,data,int(srgb))
                w,h,kind,space,pixels=archive.pixels(stream)
                self.assertEqual((w,h,kind,space), (2,3072,4,srgb))
                self.assertEqual(len(pixels),w*h*4)
                for sample,color in ((pixels[:4],(46,126,218,66)),(pixels[-4:],(173,70,33,239))):
                    self.assertTrue(all(abs(a-b)<=1 for a,b in zip(sample,color)))
                self.assertIn("4×6144 fmt=5",archive.notes[0])
            with self.assertRaisesRegex(Invalid,"fixture.mod.*body"):
                archive,stream=self.atlas(2048,6144,painter,bytes(4))
                archive.pixels(stream)
            red = struct.pack("<HHI",0xf800,0,0)
            green = struct.pack("<HHI",0x07e0,0,0)
            image=fit_texture((5,6144,10,False,(red+green)*1536),painter,"BC1")
            self.assertEqual(image[:4],(2,3072,4,False))
            # Ignore the three padding texels on the right edge.
            self.assertEqual(image[4][0],255)
            self.assertGreater(image[4][4],180)


    def test_unityfs_cross_block_reads_and_bounds(self):
        b = b"bcde"*200
        middle = lz4.block.compress(b, store_size=False)
        pages = _Pages(Stream(b"A"+middle+b"XY"),
                       [(1,1,0),(len(b),len(middle),2),(2,2,0)], 2048)
        self.assertEqual(bytes(pages.read(0, 803)), b"A"+b+b"XY")
        self.assertEqual(bytes(pages.read(800,802)), b"eX")
        self.assertEqual(len(pages.read(803,803)), 0)
        with self.assertRaises(Invalid):
            pages.read(0,804)

    def test_lzma_and_bad_length(self):
        raw = b"repeat "*260
        filters = [dict(id=lzma.FILTER_LZMA1, dict_size=1<<20, lc=3, lp=0, pb=2)]
        packed = b"\x5d"+struct.pack("<I",1<<20)+lzma.compress(raw, format=lzma.FORMAT_RAW, filters=filters)
        self.assertEqual(bytes(_expand(packed,len(raw),1)), raw)
        with self.assertRaises(Invalid):
            _expand(packed,len(raw)-3,1)

    def test_original_faces_recover_missing_normals(self):
        class Mesh:
            faces = [[0,1,2]]
            def points(self):
                return iter([(p,(0.,0.,0.)) for p in ((0,0,0),(1,0,0),(0,1,0),(1,1,1))])
        self.assertEqual(surface_normals(Mesh())[:3], [(0.,0.,1.)]*3)

    @skipUnless(sys.platform=="win32", "Windows Imaging Component")
    def test_loose_texture_rgba_orientation_and_crc(self):
        source = bytes(range(16))
        raw = png(2,2,source,4)
        result = decode_texture(raw)
        self.assertEqual(result[:4], (2,2,4,True))
        self.assertEqual(bytes(result[4]), source)
        broken = bytearray(raw)
        broken[-1] ^= 128
        with self.assertRaisesRegex(Invalid, "校验"):
            header(bytes(broken))

    @skipUnless(sys.platform=="win32", "Windows Imaging Component and Direct3D 11 WARP")
    def test_long_png_preserves_orientation_and_stays_inside_budget(self):
        from portable.paint import Painter
        colors = b"\xff\x00\x00\xff"*(4*4096)+b"\x00\xff\x00\x80"*(4*4096)
        raw = png(4,8192,colors,4)
        notes = []
        with Painter(software=True) as painter:
            image = decode_texture(raw,painter=painter,label="fixture",notes=notes)
            self.assertEqual(image[:4],(2,4096,4,True))
            self.assertEqual(image[4][:4],colors[:4])
            self.assertEqual(image[4][-4:],colors[-4:])
            self.assertEqual(len(notes),1)
            self.assertIn("fixture",notes[0])
            with self.assertRaisesRegex(Invalid,"fixture.*8193×4"):
                decode_texture(png(8193,4,bytes(8193*4*4),4),painter=painter,label="fixture")

    def test_collapsed_body_joint_keeps_position_but_not_zero_normals(self):
        from unittest.mock import patch
        from portable.shape import solve

        skeleton = {"kk_names":["base","toe"],"parents":[-1,0],"tracks":{},
                    "local":[[0,0,0,0,0,0,1,1,1,1],[0,.15,0,0,0,0,1,1,1,1]]}
        info = {"_parts":{"bones":{1:{"toe":([0,0,0],1,[0]*3,[0]*3)}}}}
        rig = Rig.__new__(Rig)
        rig.remap = {1:1}
        rig.normal_world = []
        with patch("portable.shape.deform",side_effect=lambda values,*args:values):
            rig.world = solve(skeleton,[.5]*44,info,rig.normal_world)
        self.assertEqual(info["collapsed_bones"],["toe"])
        self.assertEqual(len(rig.normal_world),2)
        class Single:
            bind = [IDENTITY]
            def points(self):
                yield (1.,0.,0.),(1.,0.,0.),(0.,0.),(0,0,0,0),(1.,0.,0.,0.)
        point,normal,*_ = next(rig.skin(Single(),{"bones":[1],"name":"foot"},False))
        self.assertEqual(point,(0.,.15,0.))
        self.assertEqual(normal,(-1.,0.,0.))

    def test_seam_weights_from_connected_triangles_only(self):
        def single(index):
            return struct.pack("<4f4I",1.,0.,0.,0.,index,0,0,0)
        class Seam:
            count = 5
            faces = [[0,1,2,2,3,4]]
            weights = single(1)+single(3)+bytes(32*3)
        mesh = Seam()
        self.assertEqual(fill_weight_gaps(mesh),3)
        for i in (2,3,4):
            self.assertEqual(struct.unpack_from("<4f4I",mesh.weights,i*32),
                             (.5,.5,0.,0.,1,3,0,0))
        detached = Seam()
        detached.faces = [[0,1,2]]
        with self.assertRaisesRegex(Invalid,"独立网格"):
            fill_weight_gaps(detached)

    def test_head_normals_follow_rotation_without_shape_scale(self):
        class Vertex:
            bind = [IDENTITY]
            def points(self):
                yield (1.,0.,0.),(1.,1.,0.),(0.,0.),(0,0,0,0),(1.,0.,0.,0.)
        rig = Rig.__new__(Rig)
        rig.world = rig.normal_world = []
        rig.pivot = (0.,0.,0.)
        rig.mount = IDENTITY
        scaled = (4.,)+IDENTITY[1:]
        source = dict(name="head",relative=[scaled],normal_pose=[IDENTITY])
        position,normal,*_ = next(rig.skin(Vertex(),source,True))
        self.assertEqual(position,(-4.,0.,0.))
        self.assertAlmostEqual(normal[0],-(.5**.5))
        self.assertAlmostEqual(normal[1],.5**.5)

    @skipUnless(sys.platform=="win32", "Direct3D 11 WARP")
    def test_bc1_partial_blocks_do_not_resize_or_crop_the_wrong_edge(self):
        from portable.paint import Painter
        red = struct.pack("<HHI",0xf800,0,0)
        green = struct.pack("<HHI",0x07e0,0,0)
        line = b"\xff\0\0\xff"*4 + b"\0\xff\0\xff"
        with Painter(software=True) as painter:
            self.assertEqual(painter.render((5,2,10,False,red+green), output_srgb=False),line*2)
            with self.assertRaisesRegex(Invalid, "压缩纹理不完整"):
                painter.render((5,2,10,False,red))

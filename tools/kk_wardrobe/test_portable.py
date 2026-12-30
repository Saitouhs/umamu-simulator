"""Small tests for the converter that do not require KK, Unity, a card or a prebuilt library."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile
from unittest.mock import patch

import msgpack

from portable.cache import inventory, verify
from portable.card import Invalid, digest, sections
from portable.pixels import png
from portable.catalog import lists, local_asset
from portable.library import decode, encode, ensure, installation, snapshot
from portable.shape import read_channels
from portable.schema import FORMAT, stamp
from portable.sources import MissingMods, discover, mods_folder


def block(data, width=4):
    return len(data).to_bytes(width, "little") + data


def sample_image():
    """Use generic RGB data and no actual portrait."""
    return png(12, 8, bytes(range(12 * 8 * 2)) + bytes(96), 3)


def container(entries):
    title = "【KoiKatuChara】".encode()
    return (sample_image() + (100).to_bytes(4, "little") + block(title, 1) + block(b"0.0.0", 1)
            + block(b"") + block(msgpack.packb({"lstInfo": entries})) + block(b"12345", 8))


def mock_mod(version="1", contents=b"file"):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("manifest.xml", f"<manifest><guid>demo</guid><version>{version}</version></manifest>")
        archive.writestr("abdata/part", contents)
    return stream.getvalue()


class CardStructure(TestCase):
    def setUp(self):
        self.entries = [
            dict(name=name, pos=i, size=1)
            for i, name in enumerate(("Custom", "Coordinate", "Parameter", "Status", "KKEx"))
        ]

    def test_use_positions_and_original_bytes(self):
        self.assertEqual(sections(container(self.entries[::-1]))["Coordinate"], b"2")

    def test_reject_image_without_data(self):
        with self.assertRaisesRegex(Invalid, "普通 PNG"):
            sections(sample_image())

    def test_damaged_cover(self):
        data = bytearray(container(self.entries))
        data[17] ^= 1
        with self.assertRaisesRegex(Invalid, "PNG 校验失败"):
            sections(bytes(data))

    def test_reject_overlaps_duplicates_and_truncation(self):
        for change in [dict(pos=3), dict(name="Custom"), dict(size=2)]:
            with self.subTest(change=change), self.assertRaises(Invalid):
                sections(container(self.entries[:-1] + [dict(self.entries[-1], **change)]))


class LocalFiles(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data = mock_mod()
        self.wanted = {"demo": dict(version="1", bytes=len(self.data), sha256=digest(self.data))}

    def find(self, hints=None):
        return discover(self.root, self.wanted, lambda *_: None, hints or {})

    def test_move_and_rename(self):
        folder = self.root / "换一个名字"
        folder.mkdir()
        path = folder / "新 1.zipmod"
        path.write_bytes(self.data)
        found, hints, _ = self.find({"demo": "old.zipmod"})
        self.assertEqual(found, {"demo": self.data})
        self.assertEqual(hints, {"demo": "换一个名字/新 1.zipmod"})
        path.rename(self.root / "another.zipmod")
        self.assertEqual(self.find(hints)[1], {"demo": "another.zipmod"})

    def test_incompatible_and_modified_archives(self):
        path = self.root / "version.zipmod"
        for data, reason in ((mock_mod("2"),"version"),(mock_mod(contents=b"edit"),"checksum"),
                             (b"invalid","missing")):
            path.write_bytes(data)
            with self.subTest(reason=reason), self.assertRaises(MissingMods) as caught:
                self.find({"demo": path.name})
            self.assertEqual(caught.exception.missing[0]["status"],reason)
            self.assertIn("demo",str(caught.exception))
            self.assertIn("v1",str(caught.exception))

    def test_missing_folder_reports_all_releases(self):
        wanted = {n:self.wanted["demo"] for n in ("hat","shoes","jacket")}
        with self.assertRaises(MissingMods) as caught:
            discover(self.root/"mods",wanted,lambda *_: None,{})
        self.assertEqual([m["guid"] for m in caught.exception.missing],sorted(wanted))
        self.assertIn("目录不存在",str(caught.exception))

    def test_folder_and_kk_install(self):
        self.assertEqual(mods_folder(self.root), self.root)
        with self.assertRaisesRegex(Invalid,"abdata"):
            installation(self.root)
        (self.root/"abdata/chara").mkdir(parents=True)
        (self.root/"abdata/chara/oo_base.unity3d").write_bytes(b"x")
        (self.root/"mods").mkdir()
        self.assertEqual(installation(self.root/"mods"),self.root)
        self.assertEqual(installation(self.root/"abdata"),self.root)
        self.assertEqual(mods_folder(self.root), self.root / "mods")
        for value in ("../oo_base.unity3d","C:/foo.unity3d","a/probe.dll","foo:stream.unity3d"):
            with self.subTest(value=value),self.assertRaises(Invalid):
                local_asset(self.root/"abdata",value)

    def test_resource_library_integrity(self):
        db = dict(format=FORMAT,rig={},stock={},skin=[],inputs={},entries={},garments={},driver="D3D11")
        raw = encode(db)
        self.assertEqual(decode(raw,digest(raw)),db)
        with self.assertRaisesRegex(Invalid,"校验"):
            decode(raw[:-1]+bytes([raw[-1]^1]),digest(raw))
        with self.assertRaisesRegex(Invalid,"不完整"):
            decode(raw[:-1],digest(raw[:-1]))

    def test_root_cache_changes_rebuild_and_old_file_is_never_a_dependency(self):
        kk = self.root/"A"
        cache = self.root/"Libraries"
        cache.mkdir()
        (self.root/"stock.kkd").write_bytes(b"not-a-library")
        def fixture(root, *_args, **_kwargs):
            names = lists(root)
            inputs = {n:digest((root/n).read_bytes()) for n in names}
            return dict(format=FORMAT,rig={},stock={},skin=[],inputs=inputs,entries={},garments={},driver="D3D11",
                        snapshot=snapshot(root,inputs))
        def run(folder=kk, **kwargs):
            return ensure(folder,cache,"code",lambda *_:None,**kwargs)[1]
        for folder in (kk,self.root/"B"):
            d = folder/"abdata/list/characustom"
            d.mkdir(parents=True)
            (d/"x.unity3d").write_bytes(b"one")
        with patch("portable.library.compile_library",side_effect=fixture) as compiler:
            first = run()
            self.assertEqual(first["cache"],"built")
            self.assertEqual(run()["cache"],"hit")
            self.assertNotEqual(run(self.root/"B")["id"],first["id"])
            self.assertEqual(run()["cache"],"hit")
            archive = cache/("kk-"+first["id"])/"wardrobe.kkdb"
            archive.write_bytes(b"incomplete")
            self.assertEqual(run()["cache"],"built")
            (kk/"abdata/list/characustom/x.unity3d").write_bytes(b"two!")
            self.assertNotEqual(run()["sha256"],first["sha256"])
            (kk/"abdata/list/characustom/new.unity3d").write_bytes(b"new")
            self.assertEqual(run()["cache"],"built")
            self.assertEqual(run(reindex=True)["cache"],"built")
            self.assertEqual(compiler.call_count,6)

    def test_cache_depends_on_files_and_receipt(self):
        part = self.root / "part"
        part.write_bytes(b"original")
        key = stamp({"card": "a", "mods": "b"})
        self.assertEqual(key, stamp({"mods": "b", "card": "a"}))
        receipt = dict(schema=1, key=key, files=inventory(self.root))
        raw = json.dumps(receipt).encode()
        (self.root / "receipt.json").write_bytes(raw)
        self.assertEqual(verify(self.root, key, digest(raw)), receipt)
        self.assertIsNone(verify(self.root, "different", digest(raw)))
        self.assertIsNone(verify(self.root, key, digest(raw + b" ")))
        part.write_bytes(b"modified")
        self.assertIsNone(verify(self.root, key, digest(raw)))


class Shape(TestCase):
    def test_interpolate_and_keep_reference_intact(self):
        tracks = {"test":{"1":([0],[-.1,0,.1])}}
        for value, y in [(0,-.1),(.25,-.05),(.5,0),(.75,.05),(1,.1)]:
            with self.subTest(value=value):
                self.assertAlmostEqual(read_channels(tracks,[value]+[.5]*43)["test"].y,y)
                self.assertEqual(tracks["test"]["1"][1],[-.1,0,.1])
        for values in ([0]*43, [float("nan")]+[0]*43, [1.1]*44):
            with self.assertRaises(Invalid):
                read_channels(tracks,values)

    def test_shared_channels_and_short_rotation(self):
        tracks = {"skirt":{"0":([22,23],[.1,.9]),"3":([22],[350.,10.])}}
        values = [.5]*44
        values[23] = 1.
        self.assertAlmostEqual(read_channels(tracks,values)["skirt"].x,.9)
        sample = read_channels(tracks,values,last_changed=22)["skirt"]
        self.assertAlmostEqual(sample.x,.5)
        self.assertAlmostEqual(sample.rx % 360,0.)

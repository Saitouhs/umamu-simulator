"""Small tests for the converter that do not require KK, Unity, a card or stock.kkd."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile
import zlib

import msgpack

from portable.cache import inventory, verify
from portable.card import Invalid, digest, sections
from portable.pixels import png
from portable.rig import evaluate, IDENTITY
from portable.schema import FORMAT, read_stock, stamp
from portable.sources import discover, mods_folder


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
        for data in (mock_mod("2"), mock_mod(contents=b"edit"), b"invalid"):
            path.write_bytes(data)
            with self.subTest(length=len(data)), self.assertRaisesRegex(Invalid, "demo  v1"):
                self.find({"demo": path.name})

    def test_folder_and_kk_install(self):
        self.assertEqual(mods_folder(self.root), self.root)
        (self.root / "UserData").mkdir()
        (self.root / "mods").mkdir()
        self.assertEqual(mods_folder(self.root), self.root / "mods")

    def test_resource_library_integrity(self):
        path = self.root / "stock.kkd"
        content = zlib.compress(msgpack.packb({"format": FORMAT}))
        raw = b"KKD2" + bytes.fromhex(digest(content)) + content
        path.write_bytes(raw)
        self.assertEqual(read_stock(path), ({"format": FORMAT}, digest(raw)))
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaises(Invalid):
            read_stock(path)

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
        rig = dict(defaults=[.5] * 44, world=[IDENTITY], steps=2, parents=[-1],
                   local=[[0, 0, 0, 0, 0, 0, 1, 1, 1, 1]],
                   curves=[[[0, 1, [-.1, 0, .1]]]] + [[]] * 43)
        for value, y in [(0, -.1), (.25, -.05), (.5, 0), (.75, .05), (1, .1)]:
            with self.subTest(value=value):
                self.assertAlmostEqual(evaluate(rig, [value] + [.5] * 43)[0][7], y)
                self.assertEqual(rig["local"][0][1], 0)
        with self.assertRaises(Invalid):
            evaluate(rig, [0] * 43)

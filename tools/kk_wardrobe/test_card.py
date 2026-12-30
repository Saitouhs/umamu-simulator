"""Local fixtures only. Never rename or damage the player's real mods or cache."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import bake
from card1003 import cache, reader


def report(_percent,_message):
    pass


class CardSources(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name).resolve()
        self.mods=self.folder/"mods"
        self.mods.mkdir()
        self.index=self.folder/"index.json"
        self.refs={"model":dict(guid="example")}
        self.good=self.make("old-name.zipmod","0.48.0")
        patcher=patch.dict(reader.PACKAGES,{"example":("0.48.0",bake.sha(self.good))})
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, name, version):
        path=self.mods/name
        with ZipFile(path,"w") as z:
            z.writestr("manifest.xml",f"<manifest><guid>example</guid><version>{version}</version></manifest>")
            z.writestr("abdata/example.unity3d",b"verified fixture")
            z.writestr("unused/example.dll",b"never opened")
        return path

    def scan(self):
        return reader.find_mods(self.folder,self.index,self.refs,report)

    def test_pin_coinstalled_versions_then_refresh_after_move(self):
        self.make("a-newer.zipmod","0.49.0")
        (self.mods/"incomplete.zipmod").write_bytes(b"bad")
        files, first=self.scan()
        self.assertEqual(files,{"example":self.good})
        self.assertEqual(first["manifests_read"],3)
        self.assertEqual(self.scan()[1]["manifests_read"],0)
        renamed=self.mods/"sub"/"new-name.zipmod"
        renamed.parent.mkdir()
        self.good.replace(renamed)
        self.assertEqual(self.scan()[0],{"example":renamed})
        self.assertEqual(self.scan()[1]["manifests_read"],0)
        renamed.unlink()
        with self.assertRaisesRegex(ValueError,"0.48.0"):
            self.scan()

    def test_digest_even_on_warm_index_with_identical_timestamp(self):
        self.scan()
        s=self.good.stat()
        self.good.write_bytes(self.good.read_bytes().replace(b"verified fixture",b"modified fixture"))
        self.assertEqual(s.st_size,self.good.stat().st_size)
        os.utime(self.good,ns=(s.st_atime_ns,s.st_mtime_ns))
        with self.assertRaisesRegex(ValueError,"哈希"):
            self.scan()

    def test_index_is_a_hint(self):
        for bad in ("{", "null", '{"schema":1,"files":[]}', "42"):
            self.index.write_text(bad)
            self.assertEqual(self.scan()[0]["example"],self.good)
        data=json.loads(self.index.read_text("utf8"))
        data["files"]={"mods/../../outside.zipmod":list(data["files"].values())[0]}
        self.index.write_text(json.dumps(data))
        self.assertEqual(self.scan()[0]["example"],self.good)

    def test_selected_root_and_exact_card_only(self):
        for path in ("",r"\\example\share",self.mods):
            with self.assertRaises((OSError,ValueError)):
                reader.local_root(path)
        with self.assertRaises(FileNotFoundError):
            reader.decode(self.folder)
        path=self.folder/reader.CARD
        path.parent.mkdir(parents=True)
        path.write_bytes(b"wrong card"*400)
        with self.assertRaisesRegex(ValueError,"1003_09_h00"):
            reader.decode(self.folder)

    def test_native_shape_table_is_part_of_the_key(self):
        base=self.folder/"abdata"
        (base/"list/characustom").mkdir(parents=True)
        (base/"action/animator").mkdir(parents=True)
        (base/"chara").mkdir()
        (base/"abdata").write_bytes(b"bundle index")
        (base/"action/animator/00.unity3d").write_bytes(b"clips")
        shape=base/"list/customshape.unity3d"
        shape.write_bytes(b"old")
        stamp=shape.stat()
        old=cache.stock_stamp(self.folder)
        shape.write_bytes(b"new")
        os.utime(shape,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        self.assertNotEqual(old,cache.stock_stamp(self.folder))


class StoredAssets(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        patcher=patch.object(cache,"WORK",self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.key="a"*64
        self.folder=self.root/"Packages"/"a000000000000001"
        self.pieces={"receipt.json":json.dumps(dict(cache_key=self.key,info=dict(card_sha256=bake.CARD_ID))),
                     "slots/active.json":"{}", "head.json":"{}", "heads/1003_09_h00.glb":"head",
                     "slots/revision/body.glb":"body"}
        for relative,content in self.pieces.items():
            path=self.folder/relative
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(content)
        cache.store("Packages",self.key,self.folder)

    def test_corruption_cannot_publish_an_incomplete_body(self):
        self.assertEqual(cache.lookup("Packages",self.key),self.folder)
        body=self.folder/"slots/revision/body.glb"
        body.write_bytes(b"fail")
        self.assertIsNone(cache.lookup("Packages",self.key))
        body.write_bytes(b"body")
        self.assertEqual(cache.lookup("Packages",self.key),self.folder)
        body.unlink()
        self.assertIsNone(cache.lookup("Packages",self.key))

    def test_invalid_record_or_wrong_source(self):
        index=cache.record("Packages",self.key)
        self.assertIsNone(cache.lookup("Packages","b"*64))
        for data in ("{","null",json.dumps({"id":"../broken","schema":1,"key":self.key})):
            index.write_text(data)
            self.assertIsNone(cache.lookup("Packages",self.key))
        (self.folder/"receipt.json").write_text(json.dumps(dict(cache_key=self.key,info=dict(card_sha256="wrong"))))
        cache.store("Packages",self.key,self.folder)
        self.assertIsNone(cache.lookup("Packages",self.key))

    def test_extra_wardrobe_keeps_distinct_cache(self):
        source=dict(card=bake.CARD_ID,mods=reader.PACKAGES)
        key=cache.package_key(source,None)
        self.assertNotEqual(key,cache.package_key(source,dict(revision="a"*16)))
        self.assertNotEqual(key,cache.package_key(dict(source,card="replaced"),None))


if __name__=="__main__":
    unittest.main()

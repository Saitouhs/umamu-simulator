"""Fast offline parser and guard tests. No KK install, Godot instance or GUI needed."""
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from converter import listing


class TestClothingLists(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def archive(self, name="SAMPLE", categories=(106,), bundle="chara/my-school.unity3d"):
        path = self.root/(name+".zipmod")
        with ZipFile(path,"w") as arc:
            arc.writestr("manifest.xml", f"<manifest><guid>{name}</guid><version>1</version></manifest>")
            for c in categories:
                arc.writestr(f"abdata/list/characustom/test{c}.csv",
                             f'{c}\n0\nSchool\nID,Name,MainAB,MainData\n47,"one, two",{bundle},shirt\n')
            arc.writestr("abdata/chara/my-school.unity3d",b"UnityFS\0test")
            arc.writestr("BepInEx/plugins/example.dll",b"unused")
        return listing.inspect(path)

    @staticmethod
    def plan():
        return dict(tasks=[],rows=[],files=[],school=False)

    def test_parse_and_stage(self):
        meta=self.archive(categories=(106,111,112))
        plan=listing.include(self.plan(),meta,self.root/"input",["111:47","112:47"])
        self.assertEqual([t["slot"] for t in plan["tasks"]],[6,8])
        self.assertEqual(plan["tasks"][0]["name"],"one, two")
        self.assertEqual(len(plan["files"]),1)
        self.assertEqual([p.suffix for p in (self.root/"input").iterdir()],[".bundle"])

    def test_namespace(self):
        plan=self.plan()
        for name in ("alice","bob"):
            listing.include(plan,self.archive(name),self.root/"cache")
        first,second=plan["tasks"]
        self.assertNotEqual(first["key"],second["key"])
        self.assertNotEqual(first["id"],second["id"])
        self.assertEqual(first["original"],second["original"])

    def test_splits(self):
        for c,kind in ((200,1),(210,2)):
            mod=self.archive(str(c),(c,c+1,c+2))
            plan=listing.include(self.plan(),mod,self.root/"cache")
            task,=plan["tasks"]
            self.assertEqual((task["slot"],task["id"]),(0,kind))
            self.assertEqual(len(set(task["split"])),3)
        incomplete=self.archive("incomplete",(200,201))
        with self.assertRaises(ValueError):
            listing.include(self.plan(),incomplete,self.root/"cache")

    def test_invalid_members_and_unknown_selection(self):
        for path in ("chara/../hidden.unity3d","d:/tmp/file.unity3d","/root.unity3d","chara/file.exe"):
            with self.assertRaises(ValueError):
                listing.include(self.plan(),self.archive(bundle=path),self.root/"cache")
        with self.assertRaises(ValueError):
            listing.include(self.plan(),self.archive(),self.root/"cache",["111:47"])

    def test_original_parts(self):
        records = {(105,1):dict(name="sailor",asset="p_dummy",bundle="0"),
                   (105,0):dict(name="empty",asset="p_dummy",bundle="0"),
                   (200,0):{}, (201,1):{}, (202,0):{}}
        shirt=listing.stock_item("105:1/0,1,0",records)
        self.assertEqual(shirt["split"],[0,1,0])
        for bad in ("105:0","105:1","105:1/0,2,0","105:99","201:1"):
            with self.assertRaises(ValueError):
                listing.stock_item(bad,records)


if __name__=="__main__":
    unittest.main()

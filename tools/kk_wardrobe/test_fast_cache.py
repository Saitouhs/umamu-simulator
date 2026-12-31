"""Crash recovery, provisional previews and bounded read-only prefab reuse."""
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

from portable import cache, convert, identities
from portable.assets import Archive, ArchiveCache, Stream
from portable.attire import preflight
from portable.card import Invalid, digest
from portable.identities import _headers, resolve
from portable.mod_index import IndexJournal
from portable.prefab import Prefab
from portable.resources import Resources, UnqualifiedResource
from portable.schema import stamp


def quiet(*_):
    pass


class LocalCase(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.mods = self.root/"mods"
        self.mods.mkdir()
        self.index = self.root/"mods-local.json"

    def write_mod(self, stem, guid):
        path = self.mods/(stem+".zipmod")
        with ZipFile(path,"w") as z:
            z.writestr("manifest.xml", f"<manifest><guid>{guid}</guid><game>KK</game></manifest>")
            z.writestr("abdata/list/characustom/list.csv", "126\nID,Name,MainAB\n547,Test,0\n")
        return path


class Recovery(LocalCase):
    def test_changed_removed_renamed_and_new_files_are_not_trusted(self):
        for name in ("未动", "replace", "remove", "rename"):
            self.write_mod(name, name)
        progress = IndexJournal(self.index, {})
        _headers(self.mods, {}, quiet, progress)
        self.write_mod("replace", "a different guid")
        (self.mods/"remove.zipmod").unlink()
        (self.mods/"rename.zipmod").rename(self.mods/"new.zipmod")
        self.write_mod("add", "last")
        old = {}
        resume = IndexJournal(self.index, old)
        got, paths, opened = _headers(self.mods, old, quiet, resume)
        self.assertEqual(got, _headers(self.mods, {}, quiet)[0])
        self.assertEqual((opened, resume.stats["resumed"]), (3, 1))
        self.assertEqual(list(paths), ["add.zipmod", "new.zipmod", "replace.zipmod", "未动.zipmod"])
        cache.publish_index(self.index, old, got, resume)
        self.assertEqual(cache.load(self.index), got)
        self.assertFalse(resume.path.exists())

    def test_damaged_batch_and_torn_tail_keep_other_batches(self):
        journal = IndexJournal(self.index, {})
        for key in ("a","b","c"):
            journal.record(key, {"guid":key})
            journal.flush()
        payload = journal.path.read_bytes().replace(b'"guid":"b"', b'"guid":"X"')
        journal.path.write_bytes(payload + b'bad partial record {"')
        old = {}
        resumed = IndexJournal(self.index, old)
        self.assertEqual(set(old), {"a","c"})
        resumed.record("d", {"guid":"d"})
        resumed.flush()
        again = {}
        IndexJournal(self.index, again)
        self.assertEqual(set(again), {"a","c","d"})

    def test_force_reset_never_revives_a_pre_reset_record(self):
        previous = {"pre":{}}
        job = IndexJournal(self.index, previous, reset=True)
        self.assertFalse(previous)
        job.record("first", {"stat":[4,3,2,1]})
        job.flush()
        old = {"pre":{}}
        IndexJournal(self.index, old)
        self.assertEqual(list(old), ["first"])
        job.path.write_bytes(b"truncated header")
        IndexJournal(self.index, old)
        self.assertFalse(old)

    def test_slow_drive_flushes_before_batch_is_full(self):
        job = IndexJournal(self.index, {})
        with patch("portable.mod_index.time.monotonic", return_value=job.last+10):
            job.record("one", {"guid":"one"})
        self.assertTrue(job.path.is_file())
        self.assertFalse(job.pending)

    def test_reverse_lookup_resumes_but_selected_mod_is_still_opened(self):
        self.write_mod("a", "pack.example")
        info = lambda: dict(references={}, body_guid="stock-f", _parts={})
        first = IndexJournal(self.index,{})
        expected = resolve(self.mods,info(),{},quiet,untagged={(126,547)},checkpoint=first)
        first.flush()
        old = {}
        second = IndexJournal(self.index,old)
        with patch("portable.identities._candidate", wraps=identities._candidate) as actual:
            got = resolve(self.mods,info(),old,quiet,untagged={(126,547)},checkpoint=second)
            actual.assert_called_once()
        self.assertEqual(got[:3], expected[:3])
        self.assertEqual((expected[3],got[3],second.stats["resumed"]),(2,0,1))

    @skipUnless(os.name=="nt", "Windows lock")
    def test_partial_index_and_exclusive_writer_survive_an_exception(self):
        self.write_mod("a", "a")
        with self.assertRaisesRegex(RuntimeError, "cancel"):
            with cache.indexing(self.index) as (old,journal):
                _headers(self.mods,old,quiet,journal)
                with self.assertRaisesRegex(Invalid,"正在进行"):
                    with cache.indexing(self.index):
                        self.fail("second writer")
                raise RuntimeError("cancel")
        with cache.indexing(self.index) as (old,journal):
            files,_,opened = _headers(self.mods,old,quiet,journal)
            self.assertEqual(opened,0)
            cache.publish_index(self.index,old,files,journal)
            self.assertFalse(journal.path.exists())

    def test_denied_archive_is_retried(self):
        self.write_mod("one","one")
        job = IndexJournal(self.index,{})
        with patch("portable.identities._scan",side_effect=PermissionError):
            self.assertFalse(_headers(self.mods,{},quiet,job)[0])
        self.assertFalse(job.path.exists())
        self.assertEqual(_headers(self.mods,{},quiet,job)[2],1)

    def test_reader_trial_preserves_order_and_backs_off_on_serial_media(self):
        jobs=list(range(1024))
        for elapsed,expected,widths in [
                ([.08,.8],2,[8,8]), ([1.,.51,2.],4,[8,1,1]), ([1.,1.3,7.],2,[8,1,1])]:
            with self.subTest(elapsed=elapsed):
                got,groups=[],[]
                def collect(batch,worker,width):
                    got.extend(worker(int,batch))
                    groups.append(width)
                    return elapsed[len(groups)-1]
                self.assertEqual(identities._batches(jobs,collect),expected)
                self.assertEqual(got,jobs)
                self.assertEqual(groups,widths)

    def test_parallel_verification_keeps_first_valid_provider_and_rechecks_all(self):
        refs={}
        for guid in ("d","a","c","b"):
            self.write_mod(guid,guid)
            refs[guid]=dict(field=guid,guid=guid,category=126,id=547,label=guid,version="")
        # The first candidate in this particular GUID has the wrong CSV ID.
        with ZipFile(self.mods/"0-first.zipmod","w") as z:
            z.writestr("manifest.xml","<manifest><guid>b</guid></manifest>")
            z.writestr("abdata/list/characustom/test.csv","126\nID,Name\n999,Other\n")
        self.write_mod("z-last","b")
        old={}
        for cycle in range(2):
            obj=dict(body_guid="stock-f",_parts={},references=refs.copy())
            with patch.object(identities,"file_digest",wraps=identities.file_digest) as check:
                wanted,paths,old,count=resolve(self.mods,obj,old,quiet)
            self.assertEqual(list(wanted),list("abcd"))
            self.assertEqual(paths["b"],self.mods/"b.zipmod")
            self.assertEqual(check.call_count,4)
            self.assertEqual(count,6 if cycle==0 else 0)
        refs["a"]["version"]="15"
        refs["n"]=dict(refs["d"],field="n",guid="n")
        with self.assertRaises(identities.MissingMods) as error:
            resolve(self.mods,dict(body_guid="stock-f",_parts={},references=refs),old,quiet)
        self.assertEqual([d["guid"] for d in error.exception.missing],["a","n"])


class Preview(LocalCase):
    def setUp(self):
        super().setUp()
        self.kk = self.root/"unmounted"/"kk"
        self.card = self.kk/"female"/"test.png"
        self.link = cache.request_id(self.kk,self.card,None,False)
        self.package = "0123456789abcdef"
        idx = self.root/"Index"
        idx.mkdir()
        self.folder = self.root/"Packages"/self.package
        self.folder.mkdir(parents=True)
        self.asset = self.folder/"test.glb"
        self.asset.write_bytes(b"sample")
        card = "f"*64
        self.doc = dict(key="revision",schema=1,files=cache.inventory(self.folder),
                        info=dict(card_sha256=card,loaded=[0]),
                        assets=dict(revision="a"*16,head=dict(sha256="b"*64)))
        self.receipt = self.folder/"receipt.json"
        cache.save(self.receipt,self.doc)
        receipt = digest(self.receipt.read_bytes())
        family = "e"*64
        self.marker = idx/("preview-"+self.link+".json")
        cache.save(self.marker,dict(request=self.link,code=stamp(cache.source_stamp()),
                                    id=self.package,receipt=receipt,card=card,family=family))
        cache.save(idx/("snapshot-"+self.package+".json"),dict(
            family=family, key=self.doc["key"], receipt=receipt))
        self.latest = idx/("outfits-"+family+".json")
        cache.save(self.latest,dict(id=self.package))

    def test_nested_receipt_and_large_files_are_hashed_and_links_rejected(self):
        nested=self.folder/"other"
        nested.mkdir()
        item=nested/"receipt.json"
        item.write_bytes(b"extra")
        self.asset.write_bytes(b"large"*(1<<18))
        expected={"test.glb":digest(self.asset.read_bytes()),"other/receipt.json":digest(b"extra")}
        self.assertEqual(cache.inventory(self.folder),expected)
        self.assertIsNone(self.lookup())
        # Simulate a junction even on machines which cannot create links.
        fake=SimpleNamespace(name="other",is_symlink=lambda:False,
                             stat=lambda follow_symlinks: SimpleNamespace(st_file_attributes=0x400))
        with patch.object(os,"scandir") as scan:
            scan.return_value.__enter__.return_value=[fake]
            with self.assertRaisesRegex(Invalid,"外部链接"):
                cache.inventory(self.folder)

    def lookup(self):
        return cache.local_preview(self.root,self.kk,self.card)

    def _launch(self, *, failure=False):
        from portable import __main__ as cli
        args = ["portable", "--current", "--kk-root", str(self.kk), "--card", str(self.card),
                "--data", str(self.root), "--ticket", self.package]
        events = []

        def pretend(*args, **kw):
            self.assertEqual(kw["preview_card"], self.doc["info"]["card_sha256"])
            args[3](17, "working")
            if failure:
                raise Invalid("no input")
            return dict(cache="hit", id=self.package)

        def record(path, event):
            self.assertEqual(path, self.root/"Status"/(self.package+".json"))
            events.append((event, self.live.exists()))

        with patch("sys.argv", args), patch("sys.stdout", None), \
                patch.object(cli, "convert", pretend), patch.object(cli, "save", record):
            self.assertEqual(cli.main(), 2 if failure else 0)
        self.assertEqual(events[-1][0]["state"], "error" if failure else "ready")
        self.assertNotIn("preview", events[-1][0])
        return events

    @skipUnless(os.name=="nt", "Windows external-worker lifetime")
    def test_external_viewer_can_watch_until_either_terminal_state(self):
        self.live = self.root/"Status"/f"{self.package}.{os.getpid()}.running"
        for failure in (True, False):
            events = self._launch(failure=failure)
            self.assertGreaterEqual(len(events), 3)
            self.assertTrue(all(alive for event, alive in events))
            self.assertTrue(all(event["preview"]["id"]==self.package for event, _ in events[:-1]))
            self.assertFalse(self.live.exists())

    @skipUnless(os.name=="nt", "Windows exclusive lifetime file")
    def test_cannot_acquire_lifetime_still_completes_without_external_preview(self):
        self.live = self.root/"Status"/f"{self.package}.{os.getpid()}.running"
        self.live.parent.mkdir()
        self.live.write_bytes(b"unrelated")
        events = self._launch()
        self.assertTrue(all("preview" not in event for event, _ in events))
        self.assertEqual(self.live.read_bytes(), b"unrelated")

    def test_preview_does_not_open_the_installation_or_the_card(self):
        with (patch.object(cache, "read_card", side_effect=AssertionError),
              patch.object(cache, "installation", side_effect=AssertionError)):
            self.assertEqual(self.lookup()["id"],self.package)
        self.assertIsNone(cache.local_preview(self.root,self.kk,self.card.with_name("other.png")))
        self.assertIsNone(cache.local_preview(self.root,self.mods,self.card))
        self.assertIsNone(cache.local_preview(self.root,self.kk,self.card,self.mods))
        self.assertIsNone(cache.local_preview(self.root,self.kk,self.card,software=True))

    def test_reject_moved_pointer_code_change_and_foreign_request(self):
        with patch.object(cache, "source_stamp", return_value={"v":"new"}):
            self.assertIsNone(self.lookup())
        for field,value in (("request","unrelated"),("id","../outside"),
                            ("family","../unsafe"),("card","f"),("receipt","a"*64)):
            original=cache.load(self.marker)
            cache.save(self.marker,{**original,field:value})
            self.assertIsNone(self.lookup(),field)
            cache.save(self.marker,original)
        cache.save(self.latest,dict(id="a"*16))
        self.assertIsNone(self.lookup())

    def test_local_inventory_is_verified_before_the_offer(self):
        self.assertIsNotNone(self.lookup())
        self.asset.write_bytes(b"damage")
        self.assertIsNone(self.lookup())
        self.asset.write_bytes(b"sample")
        child=self.folder/"extra"
        child.mkdir()
        (child/"receipt.json").write_text("{}")
        self.assertIsNone(self.lookup())
        (child/"receipt.json").unlink()
        self.assertIsNotNone(self.lookup())
        self.receipt.write_text("{}")
        self.assertIsNone(self.lookup())


class EarlyFailure(LocalCase):
    def setUp(self):
        super().setUp()
        self.base = self.root/"abdata"
        (self.base/"chara").mkdir(parents=True)
        (self.base/"chara/oo_base.unity3d").write_bytes(b"not needed for preflight")
        self.row = dict(ID="1", MainData="head", MainAB="chara/oo_base.unity3d")
        self.db = dict(rows={"100/1":self.row})
        self.info = dict(loaded=[0],references={},coordinates=[
            dict(index=i,name="day",ids=[0]*9,split=[]) for i in (0,1)],
            _parts=dict(face=dict(headId=1),hair=dict(parts=[]),accessories=[
                [dict(type=120,id=0)]*20+[dict(type=126,id=547)],[]]))

    def check(self,previous=None):
        preflight(Resources(self.base,self.db,self.info,{}),previous)

    def test_fail_before_painter_with_coordinate_and_extended_accessory_slot(self):
        with patch.object(convert,"Painter",side_effect=AssertionError) as painter:
            with self.assertRaises(UnqualifiedResource) as error:
                convert.build(self.root,self.db,self.info,None,[],{},quiet,root=self.base)
            painter.assert_not_called()
        e=error.exception
        self.assertEqual((e.category,e.number,e.candidates),(126,547,[]))
        self.assertIn("饰品槽 21",e.location)

    def test_conflicts_preserve_both_providers(self):
        self.info["conflicts"]={"126/547":["one","two"]}
        with self.assertRaises(UnqualifiedResource) as error:
            self.check()
        self.assertEqual(error.exception.candidates,["one","two"])

    def test_deferred_and_already_materialised_outfits_are_not_checked_again(self):
        self.info["loaded"]=[1]
        self.check()
        self.info["loaded"]=[1,0]
        self.check(dict(presets=[{},{},{"deferred":True}]))
        with self.assertRaises(UnqualifiedResource):
            self.check(dict(presets=[{},{"deferred":True},{}]))

    def test_optional_temporary_id_is_not_a_new_dependency(self):
        self.info["_parts"]["accessories"][0][-1]["id"]=123456789
        self.check()
        self.assertIn("临时编号",self.info["approximations"][0])

    def test_split_clothing_and_required_files_are_checked(self):
        self.db["rows"]["105/1"]=self.row
        self.info["coordinates"][0].update(ids=[1]+[0]*8,split=[32,0,0])
        with self.assertRaisesRegex(UnqualifiedResource,"200/32"):
            self.check()
        self.db["rows"]["200/32"]=dict(ID="32",MainAB="chara/missing.unity3d",MainData="shirt")
        for cat in (201,202):
            self.db["rows"][f"{cat}/0"]=dict(ID="0",MainData="p_dummy")
        with self.assertRaisesRegex(Invalid,"上衣.*missing"):
            self.check()


class RetainedBooks(LocalCase):
    def test_same_name_child_and_ambiguous_roots_are_not_deduplicated(self):
        calls=[]
        book=Archive.__new__(Archive)
        book.groups={1:[7,8,9]}
        book._names=None
        def entry(game,kind):
            calls.append(game)
            raw=struct.pack("<IiqII",1,0,game,0,4)+b"hair"
            return Stream(raw)
        book.entry=entry
        for _ in range(2):
            lib=Prefab(book)
            lib.node=lambda t: ("hair",0 if t==7 else 7)
            self.assertEqual(lib.root("hair"),7)
        self.assertEqual(calls,[7,8,9])
        lib.node=lambda t: ("hair",0)
        with self.assertRaisesRegex(Invalid,"唯一"):
            lib.root("hair")
        self.assertEqual(calls,[7,8,9])

    def test_cache_has_both_size_and_count_bounds(self):
        r=ArchiveCache(80)
        for i in range(52):
            r.put(i,SimpleNamespace(cache_cost=1,page_budget=0))
        self.assertLessEqual(len(r.books),48)
        r.put(52,SimpleNamespace(cache_cost=100,page_budget=0))
        self.assertEqual(list(r.books),[52])
        r.put(53,SimpleNamespace(cache_cost=2,page_budget=0))
        self.assertEqual(r.reserved,2)
        r.clear()
        self.assertEqual((r.reserved,len(r.books)),(0,0))

    def test_drop_pages_then_reuse_directory_and_prioritize_expected_assets(self):
        r=ArchiveCache(20)
        dropped=[]
        a=SimpleNamespace(cache_cost=14,page_budget=10,release_pages=lambda:dropped.append("a"))
        b=SimpleNamespace(cache_cost=12,page_budget=0)
        r.expect("a")
        r.put("a",a)
        r.put("b",b)
        self.assertEqual((r.reserved, dropped),(16,["a"]))
        self.assertIs(r.get("a"),a)
        self.assertEqual((r.reserved, list(r.books)),(14,["a"]))
        r.put("b",b)
        r.put("c",SimpleNamespace(cache_cost=6,page_budget=0))
        self.assertEqual(list(r.books),["a","c"])

    def test_archive_handles_are_reused_and_then_closed(self):
        file=self.write_mod("one","one")
        r=Resources(self.root,{}, {},{"one":file})
        self.addCleanup(r.close)
        r._member("one","manifest.xml",1024)
        handle=r.archives["one"]
        r._member("one","abdata/list/characustom/list.csv",1024)
        self.assertIs(handle,r.archives["one"])
        r.close()
        self.assertIsNone(handle.fp)

"""Regression fixtures for the two original pilot exports.

For current cards use verify_cards.py. The hashes below belong to these test
fixtures only. They are never consulted by the converter or its packager.

The host only copies inputs and checks outputs. Conversion runs in a child
with its own CPython, empty profile and no KK or Python installation on PATH.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

EXPECTED = {
    "1003":dict(card="f7910edf73603b151c686ca04043ba46704bf615aab7f94e7922049424318da2",
                mods=("5651df9717ad947f73f624269fddd53c0f721302d2c233068441c8f8079c6b26",
                      "bb76ef1dc644106cfe80588ed8fded2b6d4268f6a4d8cb9bea3cfecc872f900b",
                      "0ef06617f437586a9b058571314a8fe40e652cb6c67f52e4ae1a604ca3642537"),
                items=17,vertices=9161,triangles=15410,referenced=9071,top=77302102,lower=0,
                head="0.48.0",bones=300,visible=[333,335,335,4,335,269,9]),
    "1019":dict(card="4d5cea0c98f033a45f83d808340aae57d556ebdb468c61d0d738fb4ea89fee0c",
                mods=("91ad9157b5fa05d08422363bfa9e9aa78240e9bdac5dde54d47bf1aa53069cc3",),
                items=16,vertices=8431,triangles=14208,referenced=8431,top=2,lower=4,
                head="0.50.0",bones=273,visible=[335,335,335,4,335,269,9]),
}

# Install a guard before importing the conversion application. Fail a test on
# external Python file reads, process creation, directory reads or networking.
AUDIT = r"""
import sys,os
base=os.path.normcase(os.path.abspath(sys.argv[1]))
assets=os.path.normcase(os.path.abspath(sys.argv[2]))
mods=os.path.normcase(os.path.abspath(sys.argv[3]))
def check(event,args):
    if event in ('subprocess.Popen','os.system','os.startfile','socket.connect','socket.getaddrinfo'):
        raise RuntimeError('unexpected external service '+event)
    if event in ('open','os.listdir','os.scandir') and args and isinstance(args[0],(bytes,str)):
        p=os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
        if p.endswith(('.kkd','.cal','.rig')) or 'nativelab' in p:
            raise RuntimeError('unexpected local author data '+p)
        if p==assets or p.startswith(assets+os.sep):
            if event=='open' and (args[2] & (os.O_WRONLY|os.O_RDWR|os.O_TRUNC|os.O_CREAT) or not p.endswith('.unity3d')):
                raise RuntimeError('only read-only KK bundles allowed '+p)
        elif p==mods or p.startswith(mods+os.sep):
            if event=='open' and (args[2] & (os.O_WRONLY|os.O_RDWR|os.O_TRUNC|os.O_CREAT) or not p.endswith('.zipmod')):
                raise RuntimeError('only read-only MOD files allowed '+p)
        elif p!=base and not p.startswith(base+os.sep):
            raise RuntimeError('outside allowed files '+p)
sys.addaudithook(check)
del sys.argv[1:4]
import runpy
runpy.run_module('portable',run_name='__main__')
"""


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text("utf8"))


def clean_environment(root):
    allow = ("SystemRoot","WINDIR","SystemDrive","PROCESSOR_ARCHITECTURE",
             "NUMBER_OF_PROCESSORS","OS","COMSPEC","PATHEXT")
    env = {k:os.environ[k] for k in allow if k in os.environ}
    env["PATH"] = str(Path(env["WINDIR"])/"System32")
    for key in ("TEMP","TMP","APPDATA","LOCALAPPDATA","USERPROFILE"):
        folder = root/"Profile"/key
        folder.mkdir(parents=True,exist_ok=True)
        env[key] = str(folder)
    for key in ("PYTHONHOME","PYTHONPATH","PYTHONUSERBASE","KK_PYTHON","KK_WARDROBE_DATA",
                "KK_WARDROBE_KIT","KK_UNITY_DATA","KK_ROOT","KK_ABDATA","KK_WARDROBE_HOME"):
        env[key] = r"Z:\Unavailable\DoNotUse"
    return env


def extract(archive, root):
    root.mkdir(parents=True,exist_ok=False)
    with ZipFile(archive) as z:
        assert z.testzip() is None
        for f in z.namelist():
            rel = Path(f)
            assert rel.parts and not rel.is_absolute() and not rel.drive and ".." not in rel.parts
            assert rel.suffix.lower() not in (".zipmod",".unity3d",".glb",".fbx",".blend",".png",".pdb",".cs",".kkd",".kkdb",".cal",".rig")
            assert not any(d in rel.parts for d in ("Data","Common","LocalHeads","ProbePlayer","UserData",".godot",".git"))
        z.extractall(root)
    app, = list(root.iterdir())
    sums = (app/"SHA256SUMS.txt").read_text("utf8").splitlines()
    files = {p.relative_to(app).as_posix():sha(p) for p in app.rglob("*") if p.is_file() and p.name!="SHA256SUMS.txt"}
    assert files=={r.split("  ",1)[1]:r.split("  ",1)[0] for r in sums}
    assert not (app/"Data").exists()
    return app


def check_output(row, actor, mod_hashes=None):
    package = Path(row["path"])
    ref = EXPECTED[actor]
    receipt = read(package/"receipt.json")
    meta = receipt["info"]
    assets = receipt["assets"]
    for key in ("vertices","referenced","triangles"):
        assert assets["body"][key]==ref[key]
    assert row["card"]==meta["card_sha256"]==ref["card"]
    assert row["actor"]==meta["actor"]==actor+"_09_h00"
    assert sorted(m["sha256"] for m in meta["mods"].values())==sorted(mod_hashes or ref["mods"])
    assert meta["shape"]["method"]=="kk-local-curves"
    assert row["library"]["sha256"]==receipt["library_sha256"]
    assert len(meta["sliders"])==44 and abs(meta["shape"]["head_to_ankle_m"]-1.271477)<.000002
    assert row["mods"]==len(ref["mods"]) and row["items"]==ref["items"]
    assert assets["bones"]==ref["bones"] and assets["coordinates"]==7
    head = read(package/"head.json")
    assert head["asset"]==f"heads/{actor}_09_h00.glb" and head["version"]==ref["head"]
    assert sha(package/head["asset"])==head["sha256"]==row["head"]
    slots = package/"slots"/assets["revision"]
    assert sha(slots/"catalog.json")[:16]==assets["revision"]==row["revision"]
    catalog = read(slots/"catalog.json")
    assert len(catalog["presets"])==8 and len(catalog["items"])==ref["items"] and len(catalog["slots"])==9
    assert catalog["presets"][1]["ids"][:2]==[ref["top"],ref["lower"]]
    assert [p["native_visible"] for p in catalog["presets"][1:]]==ref["visible"]
    assert all(sha(package/name)==value for name,value in receipt["files"].items())
    for mesh in [catalog["body"],*catalog["items"].values()]:
        path = slots/mesh["file"]
        assert sha(path)==mesh["sha256"] and path.read_bytes()[:8]==b"glTF\x02\0\0\0"


def test(zip_path, root, card, actor, mods, install):
    root.mkdir(parents=True,exist_ok=False)
    app = extract(zip_path, root/"移动路径 portable")
    src = root/"个人素材"
    chosen = src/"改名原图 K.png"
    target = src/"独立 资源"/"深一层"
    target.mkdir(parents=True)
    assert sha(card)==EXPECTED[actor]["card"]
    shutil.copyfile(card,chosen)
    package_map = {sha(f):f for f in mods}
    selected = []
    for i,sha_id in enumerate(EXPECTED[actor]["mods"]):
        path = target/("资源 %02d.zipmod"%i)
        shutil.copyfile(package_map[sha_id],path)
        selected.append(path)
    inputs = {p:sha(p) for p in [chosen,*selected]}
    env = clean_environment(root)
    python = app/"Runtime/python.exe"
    record = []

    def run(title, *, png=chosen, folder=target.parent, success=True, normal=False, flags=(), mod_hashes=None):
        # A fresh process for every check. The second pass uses the shipped
        # invocation verbatim, the first includes the additional audit guard.
        token = ("%016x"%(len(record)+1))
        options = ["-m","portable"] if normal else ["-c",AUDIT,str(root),str(install/"abdata"),str(folder)]
        cmd = [python,"-I","-B","-X","utf8",*options,"--kk-root",install,*flags,"--mods",folder,"--card",png,"--audit","--ticket",token]
        proc = subprocess.run(cmd,cwd=root,env=env,capture_output=True,timeout=90)
        status = app/"Data/Status"/(token+".json")
        if not status.exists():
            raise AssertionError(proc.stderr.decode("utf8","replace")[-1800:])
        data = read(status)
        if success:
            assert proc.returncode==0 and data["state"]=="ready", (proc.returncode,data)
            runtime = data["runtime"]
            assert not runtime["outside"] and all(runtime["flags"].values())
            assert all(Path(p).is_relative_to(app/"Runtime") for p in runtime["paths"])
            assert Path(runtime["executable"])==python
            check_output(data,actor,mod_hashes)
        else:
            assert proc.returncode==2 and data["state"]=="error", (proc.returncode,data)
        record.append(dict(test=title,**data))
        print(actor,title,data["state"],data.get("cache",""),data.get("seconds",""),flush=True)
        return data

    first = run("empty",normal=False)
    assert first["cache"]=="built" and first["scanned"]==len(selected)
    assert first["library"]["cache"]=="built" and first["library"]["garments"]==16
    assert first["library"]["entries"]>=16
    archive = app/"Data/Libraries"/("kk-"+first["library"]["id"])/"wardrobe.kkdb"
    assert archive.resolve().is_relative_to(root.resolve()) and sha(archive)==first["library"]["sha256"]
    second = run("warm",normal=True)
    assert second["library"]["cache"]=="hit"
    assert second["cache"]=="hit" and second["id"]==first["id"]
    missing = root/"缺少组件"
    missing.mkdir()
    for f in selected[:-1]:
        shutil.copyfile(f,missing/f.name)
    failure = run("missing_after_cached",folder=missing,success=False)
    assert "zipmod" in failure["message"] and failure["code"]=="missing_mods"
    receipt = read(Path(first["path"])/"receipt.json")
    missing_guid, = [g for g,m in receipt["info"]["mods"].items()
                     if m["sha256"]==EXPECTED[actor]["mods"][-1]]
    # The same pack may also be the sole supplier of a selected body.
    expected_missing={missing_guid}
    if receipt["info"]["references"]["body"]["guid"]==missing_guid:
        expected_missing.add("BodyGUID="+receipt["info"]["body_guid"])
    assert {item["guid"] for item in failure["missing"]}==expected_missing
    assert all(item["status"]=="missing" for item in failure["missing"])
    changed = root/"内容变化"
    changed.mkdir()
    for f in selected:
        shutil.copyfile(f,changed/f.name)
    with (changed/selected[0].name).open("ab") as f:
        f.write(b"QA")
    # A repack with exactly the same assets and manifest may still be used,
    # but the old cache is never reused after the archive bytes change.
    fresh = run("modified_same_version",folder=changed,
                mod_hashes=[sha(changed/f.name) for f in selected])
    assert fresh["cache"]=="built" and fresh["id"]!=first["id"]
    assert fresh["head"]==first["head"]
    png = root/"普通截图.png"
    original = chosen.read_bytes()
    png.write_bytes(original[:original.index(b"IEND")+8])
    assert "PNG" in run("plain_png",png=png,success=False)["message"]
    assert run("recovered",normal=True)["id"]==first["id"]
    assert all(sha(k)==v for k,v in inputs.items())
    # Only the disposable, generated copy in this test tree is altered.
    archive.write_bytes(b"QA: interrupted library")
    repaired = run("broken_library")
    assert repaired["library"]["cache"]=="built" and repaired["library"]["sha256"]==first["library"]["sha256"]
    assert repaired["revision"]==first["revision"] and repaired["head"]==first["head"]
    assert run("reindex",flags=("--reindex",))["library"]["cache"]=="built"
    item = Path(first["path"])/"slots"/first["revision"]/"jacket.glb"
    assert item.resolve().is_relative_to(root.resolve())
    item.write_bytes(b"QA corrupt")
    rebuilt = run("broken_cache")
    assert rebuilt["cache"]=="built" and rebuilt["id"]!=first["id"]
    assert rebuilt["revision"]==first["revision"] and rebuilt["head"]==first["head"]
    assert run("warm_repair",normal=True)["id"]==rebuilt["id"]
    assert all(sha(k)==v for k,v in inputs.items())
    report = dict(input_unchanged=True,isolated=True,actor=actor,archive_sha256=sha(zip_path),
                  cards=1,mods=len(selected),checks=record)
    (root/"checks.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return report


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--zip",type=Path,required=True)
    cli.add_argument("--work",type=Path,required=True)
    cli.add_argument("--a",type=Path,required=True)
    cli.add_argument("--b",type=Path,required=True)
    cli.add_argument("--mods",type=Path,nargs="+",required=True)
    cli.add_argument("--kk-root",type=Path,required=True)
    args=cli.parse_args()
    if not __debug__:
        raise SystemExit("Run the acceptance suite with assertions enabled")
    for name,source in (("1003",args.a),("1019",args.b)):
        test(args.zip.resolve(),args.work.resolve()/name,source,name,args.mods,args.kk_root.resolve())

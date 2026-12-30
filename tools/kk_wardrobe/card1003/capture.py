"""Isolated Unity export of the local 1003 card. All generated files stay outside Git."""
from pathlib import Path
import os
import secrets
import subprocess
import time
import zipfile

import bake
import convert
from card1003 import reader

WORK = bake.JOB / "KKCard1003"
INPUT = WORK / "Input"
EXE = WORK / "ProbePlayer/CampusTrainer146.exe"
DLL = EXE.parent / "CampusTrainer146_Data/Managed/Assembly-CSharp.dll"
PROBE = Path(__file__).parent
CAPTURE_VERSION = [PROBE/"CardCapture.cs", PROBE/"adapter.py", bake.HERE/"Capture.cs",
                   bake.HERE/"converter/SlotCapture.cs", bake.HERE/"bake.py"]


def safe_directory(path):
    if path.resolve() != path.absolute() or not path.absolute().is_relative_to(WORK):
        raise ValueError("独立缓存目录不能指向其他位置 " + str(path))
    path.mkdir(parents=True, exist_ok=True)
    return path


def prepare(card, report):
    for name in ["Compiler", "Input", "Input/School01", "LocalHeads", "Runs"]:
        safe_directory(WORK/name)
    marker = WORK/"Compiler/ready.json"
    version = reader.signature([bake.sha(f) for f in CAPTURE_VERSION])
    if marker.exists() and EXE.is_file() and DLL.is_file():
        try:
            ready = convert.load(marker)
            if (ready["version"] == version and ready["sha256"] == bake.sha(DLL)
                    and bake.sha(INPUT/"ill_Default_Female.png")==bake.STANDARD):
                return
        except (ValueError,OSError,KeyError,TypeError):
            pass
    report(24,"正在准备独立的本地转换程序")
    previous = bake.ROOT
    try:
        bake.ROOT = WORK
        bake.inputs(card,card_probe=True)
        bake.build(slot_probe=True,card_probe=True)
        convert.write(marker, dict(version=version,sha256=bake.sha(DLL)))
    finally:
        bake.ROOT = previous


def save_blob(path, blob, expected):
    if reader.hashed(blob)!=expected:
        raise ValueError("转换前源文件已变化 " + path.name)
    tmp = path.with_name(path.name+".part")
    if tmp.exists() or tmp.is_symlink():
        tmp = path.with_name(path.name+"."+secrets.token_hex(6)+".part")
    with tmp.open("xb") as f:
        f.write(blob)
    os.replace(tmp,path)


def stage(info, body, blocks, files, resolved, run):
    head_hash = reader.PACKAGES[reader.HEAD][1]
    save_blob(INPUT/"head.zipmod",files[reader.HEAD].read_bytes(),head_hash)
    save_blob(INPUT/"School01/source.zipmod",files[reader.SCHOOL].read_bytes(),reader.PACKAGES[reader.SCHOOL][1])
    save_blob(INPUT/"body.msgpack",body,info["body_sha256"])
    with zipfile.ZipFile(files[reader.BODY_MOD]) as z:
        save_blob(INPUT/"body.bundle",reader.read(z,reader.BODY_ENTRY,64<<20),reader.BODY_MEMBER)
    for i,blob in enumerate(blocks):
        save_blob(INPUT/(f"coord{i}.msgpack" if i else "School01/clothes.msgpack"),blob,info["coordinates"][i]["sha256"])
    g05 = convert.load(WORK/"LocalHeads/looks05.json")
    owner, = [r for r in g05["entries"] if r["actorId"]=="1003"]
    owner.update(sourceSha=head_hash,faceSha=resolved["face"]["sha256"],hairSha=resolved["hair"]["sha256"])
    convert.write(WORK/"LocalHeads/card1003.json",g05)
    convert.write(INPUT/"body.json", dict(variant=reader.ACTOR,source=info["card_sha256"],sliders=info["sliders"]))
    request = dict(run=run, source=info["card_sha256"], bodyHash=info["body_sha256"],
                   version=reader.PACKAGES[reader.HEAD][0], guid=reader.HEAD, archive=head_hash,
                   face=resolved["face"], hair=resolved["hair"], irises=[resolved["left"],resolved["right"]],
                   rig=dict(entry=reader.BODY,asset="p_cf_body_00",sha256=reader.BASE_HASH),
                   bodyGuid=resolved["body"]["body_guid"],bodyBundle=resolved["body"]["sha256"],
                   coordinates=[v["sha256"] for v in info["coordinates"]])
    convert.write(INPUT/"card.json",request)
    convert.write(WORK/"Runs"/run/"request.json",request)


def export(root, info, body, blocks, files, resolved, report):
    run = secrets.token_hex(8)
    folder = safe_directory(WORK/"Runs"/run)
    stage(info,body,blocks,files,resolved,run)
    log = folder/"capture.log"
    report(29, "正在加载 KK 身体与原版资源")
    cmd = [EXE,"-batchmode","-force-d3d11","-screen-width","960","-screen-height","720",
           "-screen-fullscreen","0","-originalPlayer","-kkBody","-logFile",log]
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    start = time.monotonic()
    last = -1
    with subprocess.Popen(cmd, cwd=WORK, startupinfo=startup,
                          env=dict(os.environ,KK_ABDATA=str(root/"abdata"))) as child:
        try:
            while child.poll() is None:
                if time.monotonic() - start > 240:
                    raise TimeoutError("本次 1003 转换超时")
                try:
                    count = log.read_text("utf8",errors="replace").count("[CARD_OK]")
                except OSError:
                    count = 0
                if last!=count and count:
                    report(min(80,33+4*count),"已匹配原卡头部，正在采集服装和遮罩  %d / 11" % count)
                    last = count
                time.sleep(.18)
        except BaseException:
            if child.poll() is None:
                child.terminate()
            raise
    lines = log.read_text("utf8",errors="replace").splitlines()
    for line in lines:
        if line.startswith(("[CARD_","[body-port] System.","[school744]")):
            print(line[:285],flush=True)
    expected = ["base","spares","head","coord0","coord1","indoor",*[f"coord{i}" for i in range(2,7)]]
    if (child.returncode or f"[CARD_DONE] {run} {info['card_sha256']}" not in lines or
            [s.split()[1] for s in lines if s.startswith("[CARD_OK] ")] != expected or
            not any(s.startswith("[CARD_HEAD] "+reader.HEAD+" ") for s in lines) or
            not any(s.startswith("[CARD_PREFAB] "+reader.BODY_GUID+" vertices=9161 bones=100 ") for s in lines) or
            not any(s.startswith("[CARD_SHAPE] count=44 ") for s in lines)):
        raise RuntimeError("不能完成原卡转换，上次成功的缓存未更改。详见 "+str(log))
    return folder

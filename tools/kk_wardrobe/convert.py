"""1003 / local KK clothing conversion. Run from any working directory with Python 3.12+."""
from pathlib import Path
import argparse
import json
import os
import re
import secrets
import subprocess
import sys
from contextlib import contextmanager

import bake
from converter import listing
from card1003.reader import CARD as CARD_RELATIVE

WORK = bake.JOB / "KKSlots"
DEST = bake.ROOT / "Package" / "slots"
INPUT = WORK / "Input"
EXE = WORK / "ProbePlayer/CampusTrainer146.exe"
INDEX = WORK / "sources.json"
STOCK = WORK / "stock.json"
CARD = Path(os.environ.get("KK_ROOT") or ".") / CARD_RELATIVE


def load(path):
    return json.loads(path.read_text("utf-8-sig"))


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_name(path.name+".new")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    os.replace(tmp, path)


def prepare(card):
    # The legacy exporter keeps its own DLL and body package untouched.
    original = bake.ROOT
    try:
        bake.ROOT = WORK
        bake.inputs(card)
        bake.build(slot_probe=True)
    finally:
        bake.ROOT = original


@contextmanager
def exclusive():
    # Keep the local player and shared Unity-heavy work serialized.
    import msvcrt
    from contextlib import ExitStack
    WORK.mkdir(exist_ok=True, parents=True)
    if WORK.is_junction() or WORK.is_symlink():
        raise ValueError("转换工作目录不能是目录联接")
    with ExitStack() as stack:
        shared = bake.KIT/"tracen_gameplay_v005/Evidence/unity-heavy.lock"
        for path in [WORK/"converter.lock"]+([shared] if shared.is_file() else []):
            handle = stack.enter_context(path.open("r+b" if path.is_file() else "w+b"))
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as e:
                raise RuntimeError("另一次本地转换或 Unity 操作正在运行") from e
        yield


def base_plan(seed=False):
    plan = dict(batch=secrets.token_hex(8), school=seed, tasks=[], rows=[], files=[])
    if seed:
        for key,n,summer,shoe,extras in [
                ("default",0,0,1,0),("gym",1,0,1,0),("casual",2,0,1,0),
                ("jacket",3,0,1,0),("skirt",4,0,1,0),("winter",5,0,1,0),
                ("summer",5,1,1,0),("school01",6,0,1,0),("indoor",0,0,0,48)]:
            plan["tasks"].append(dict(key=key,set=n,summer=bool(summer),slot=-1,id=0,
                                      shoe=shoe,extras=extras,split=[0,0,0],coordinate=0))
    return plan


def capture(plan):
    if not EXE.is_file() or not (INPUT/"body.json").is_file():
        raise FileNotFoundError("请先运行 prepare，准备本地转换副本")
    if plan["school"]:
        original = bake.ROOT
        try:
            bake.ROOT = WORK
            bake.stage_school()
        finally:
            bake.ROOT = original
    folder = WORK/"Runs"/plan["batch"]
    folder.mkdir(exist_ok=False, parents=True)
    log = folder/"capture.log"
    write(INPUT/"plan.json", plan)
    write(folder/"request.json", plan)
    flags = [str(EXE),"-batchmode","-force-d3d11","-screen-width","960","-screen-height","720",
             "-screen-fullscreen","0","-originalPlayer","-kkBody","-kkSlots","-logFile",str(log)]
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    print("Unity",folder.name,len(plan["tasks"]),"jobs",flush=True)
    result = subprocess.run(flags, cwd=WORK, startupinfo=startup, timeout=300+25*len(plan["tasks"]))
    lines = log.read_text("utf8", errors="replace").splitlines()
    for line in lines:
        if line.startswith(("[SLOT_","Unrecognized","Exception")):
            print(line[:230])
    tags = [line.split(maxsplit=2)[1] for line in lines if line.startswith("[SLOT_OK] ")]
    if (result.returncode or f"[SLOT_COMPLETE] {len(plan['tasks'])}" not in lines or
            tags != [task["key"] for task in plan["tasks"]]):
        raise RuntimeError(f"导出未全部通过，保留上次有效衣柜。查看 {log}")
    write(STOCK,load(folder/"stock.json"))
    return folder


def stock():
    return {(r["category"],r["id"]):r for r in load(STOCK)["items"]}


def publish(runs):
    from converter.assemble import build
    revision = build(WORK,DEST,runs)
    if INDEX.exists() and load(INDEX)["revision"] != revision:
        write(WORK/"sources.previous.json",load(INDEX))
    write(INDEX,dict(revision=revision,runs=runs))
    write(DEST/"active.json",dict(schema=1,revision=revision))
    print("本地衣柜已生成",DEST/revision)


def read_runs():
    runs=load(INDEX)["runs"] if INDEX.exists() else []
    if not all(re.fullmatch("[0-9a-f]{16}",v) for v in runs):
        raise ValueError("非法采集批次")
    return runs


def main():
    cli=argparse.ArgumentParser(description="KK → Godot 本地分槽转换器 / 1003")
    actions=cli.add_subparsers(dest="command",required=True)
    prep=actions.add_parser("prepare",help="准备或更新隔离的 Unity 导出程序并读取原版衣服清单")
    prep.add_argument("--card",type=Path,default=CARD)
    ls=actions.add_parser("list",help="列出原版或指定 zipmod 中的 KK 衣服编号")
    ls.add_argument("--zipmod",type=Path)
    ls.add_argument("--category",type=int)
    actions.add_parser("seed",help="重新采集八套服装、室内鞋、手套、连裤袜，作为 1003 的基础衣柜")
    actions.add_parser("pack",help="从上次成功采集的中间文件重建衣柜，不启动 Unity")
    actions.add_parser("refresh",help="按已缓存的原版和 zipmod 请求重采单件，全部成功后切换版本")
    actions.add_parser("rollback",help="切换到上次发布的本地衣柜")
    add=actions.add_parser("add",help="添加新的 KK 原版编号和 zipmod")
    add.add_argument("--stock",nargs="+",default=[],metavar="CATEGORY:ID")
    add.add_argument("--zipmod",action="append",type=Path,default=[])
    add.add_argument("--only",nargs="+",default=[],metavar="CATEGORY:ID",help="从单个 zipmod 只选指定清单行")
    a=cli.parse_args()
    if a.command=="list":
        if a.zipmod:
            src=listing.inspect(a.zipmod)
            print(src["guid"],src["version"])
            rows=[(cat,i,txt) for cat,i,_,txt in listing.choices(src)]
        else:
            rows=[(*k,v["name"]) for k,v in stock().items()]
        for cat,i,txt in rows:
            if a.category is None or a.category==cat:
                print(f"{cat}:{i}\t{txt}")
        return
    with exclusive():
        if a.command=="prepare":
            prepare(a.card)
            capture(base_plan())
            return
        if a.command=="rollback":
            from converter.assemble import check_revision
            previous = load(WORK/"sources.previous.json")
            if not re.fullmatch("[0-9a-f]{16}",previous["revision"]):
                raise ValueError("上一版标识不符")
            directory=DEST/previous["revision"]
            if not (directory/"catalog.json").is_file() or directory.resolve()!=directory.absolute():
                raise ValueError("上次衣柜不存在")
            check_revision(directory)
            write(WORK/"sources.previous.json",load(INDEX))
            write(INDEX,previous)
            write(DEST/"active.json",dict(schema=1,revision=previous["revision"]))
            print("已恢复",previous["revision"])
            return
        runs=read_runs()
        if a.command=="seed":
            folder=capture(base_plan(True))
            runs=[folder.name]+runs[1:]
        elif not runs:
            raise ValueError("本地基础衣柜尚未初始化。先运行 seed")
        if a.command=="refresh":
            fresh = [runs[0]]
            for previous in runs[1:]:
                plan=load(WORK/"Runs"/previous/"request.json")
                if plan["batch"] != previous or plan["school"]:
                    raise ValueError("单件采集记录不符")
                plan["batch"]=secrets.token_hex(8)
                fresh.append(capture(plan).name)
            runs=fresh
        if a.command=="add":
            if not (a.stock or a.zipmod) or (a.only and len(a.zipmod)!=1):
                cli.error("add 至少指定一个来源，--only 只用于单个 zipmod")
            plan=base_plan()
            records=stock()
            for value in a.stock:
                plan["tasks"].append(listing.stock_item(value,records))
            for path in a.zipmod:
                listing.include(plan,listing.inspect(path),INPUT/"Bundles",a.only)
            if len(set(t["key"] for t in plan["tasks"]))!=len(plan["tasks"]):
                raise ValueError("批次中有重复部件")
            runs.append(capture(plan).name)
        publish(runs)


if __name__=="__main__":
    main()

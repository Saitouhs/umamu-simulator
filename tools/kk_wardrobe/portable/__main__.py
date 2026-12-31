"""CLI for the embedded Windows runtime and Godot's asynchronous importer."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import time
import traceback

from .resources import UnqualifiedResource
from .cache import convert, local_preview, request_id, safe_directory, save
from .card import Invalid
from .library import installation
from .sources import MissingMods


def audit():
    runtime = Path(sys.executable).resolve().parent
    paths = sorted({str(Path(m.__file__).absolute()) for m in tuple(sys.modules.values())
                    if isinstance(getattr(m,"__file__",None),str)})
    return dict(version=sys.version.split()[0],executable=sys.executable,
                flags=dict(isolated=sys.flags.isolated,ignore_environment=sys.flags.ignore_environment,
                           no_user_site=sys.flags.no_user_site,no_site=sys.flags.no_site),
                paths=list(sys.path),modules=len(paths),
                outside=[p for p in paths if not Path(p).is_relative_to(runtime)])


def main():
    runtime = Path(sys.executable).resolve().parent
    base = (runtime.parent if runtime.name.casefold()=="runtime" else
            Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"KKWardrobe")
    cli = argparse.ArgumentParser(description="KK 角色卡与本地 zipmod → Godot 换装包")
    cli.add_argument("--kk-root",help="Koikatu 安装根目录，包含 abdata")
    cli.add_argument("--mods",help="显式指定独立 zipmod 目录，默认使用所选 KK 的 mods")
    select = cli.add_mutually_exclusive_group(required=True)
    select.add_argument("--card",help="原始角色卡 PNG")
    select.add_argument("--index-only",action="store_true",help="只建立或检查本机原版库")
    cli.add_argument("--data",type=Path,default=base/"Data")
    cli.add_argument("--software",action="store_true",help="强制使用 Windows WARP 软件渲染")
    cli.add_argument("--ticket",default=secrets.token_hex(8))
    cli.add_argument("--rebuild",action="store_true")
    cli.add_argument("--reindex",action="store_true")
    cli.add_argument("--current",action="store_true",help="优先转换原卡当前穿着，其他搭配按需补齐")
    cli.add_argument("--extend",help="已校验的本机按需缓存包编号，搭配 --coordinate 使用")
    cli.add_argument("--coordinate",type=int,help="补充转换原卡搭配，从 0 开始")
    cli.add_argument("--audit",action="store_true")
    args = cli.parse_args()
    if len(args.ticket)!=16 or any(c not in "0123456789abcdef" for c in args.ticket):
        cli.error("invalid ticket")
    kk = args.kk_root or args.mods
    if not kk:
        cli.error("需要 --kk-root Koikatu 安装根目录")
    folder = args.data.absolute()
    # A normal tool folder is outside either possible KK root. Avoid touching
    # the game drive until after announcing a verified, purely local preview.
    requested = Path(str(kk).strip().strip('"')).absolute()
    possible = requested.parent if requested.name.lower() in ("abdata","mods") else requested
    if folder.is_relative_to(possible):
        try:
            if folder.is_relative_to(installation(kk)):
                cli.error("请选择 KK 安装目录以外的缓存位置")
        except Invalid:
            pass  # Return a structured error via the same UI ticket as other failures.
    status = safe_directory(folder,"Status")/(args.ticket+".json")

    mods = args.mods if args.kk_root else None
    request = request_id(kk,args.card,mods,args.software) if args.current and args.card else ""
    preview = None
    lifetime = None
    superseded = False

    def report(percent,message,state="working",**extra):
        nonlocal superseded
        if request:
            extra["request"]=request
        if state=="working" and request:
            # Persist a withdrawal across polls, even during a long MOD scan.
            superseded = superseded or extra.get("superseded",False) or percent>=20
            if superseded:
                extra["superseded"]=True
            elif preview and (os.name!="nt" or lifetime is not None):
                extra["preview"]=preview
        event = dict(ticket=args.ticket,state=state,percent=percent,message=message,**extra)
        save(status,event)
        if sys.stdout:
            print(json.dumps(event,ensure_ascii=False),flush=True)

    try:
        start = time.perf_counter()
        if args.current and args.card and not (args.rebuild or args.reindex or args.extend or args.coordinate is not None):
            preview = local_preview(folder,kk,args.card,mods,args.software)
            if preview:
                # Windows Godot cannot query a process created by the launcher.
                # Publish a preview only after acquiring a delete-on-close file.
                # The OS releases it even on a hard kill. If unavailable, the
                # launcher can still open the final package after verification.
                if os.name=="nt":
                    try:
                        live = status.with_suffix(f".{os.getpid()}.running")
                        lifetime = os.open(live,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_TEMPORARY)
                    except OSError:
                        pass
                preview["seconds"]=round(time.perf_counter()-start,4)
                report(1,"已核对本地缓存，正在后台检查原卡和 MOD")
        result = convert(kk,args.card,folder,report,mods=mods,
                         rebuild=args.rebuild,reindex=args.reindex,software=args.software,
                         current=args.current,extend=args.extend,coordinate=args.coordinate,
                         preview_card=preview["card"] if preview else None)
        result["seconds"] = round(time.perf_counter()-start,3)
        if preview:
            result["preview_seconds"] = preview["seconds"]
        if args.audit:
            result["runtime"] = audit()
        action = "原版库已就绪" if args.index_only else ("已加载缓存" if result["cache"]=="hit" else "转换完成")
        if result.get("notes"):
            result["notice"]="\n".join(result["notes"])
        report(100,action,"ready",**result)
        return 0
    except MissingMods as exc:
        report(0,str(exc),"error",code="missing_mods",missing=exc.missing,actor=exc.actor,library=exc.library)
        return 2
    except UnqualifiedResource as exc:
        report(0,str(exc),"error",code="ambiguous_resource" if exc.candidates else "missing_resource",
               category=exc.category,number=exc.number,candidates=exc.candidates,location=exc.location)
        return 2
    except (Invalid, FileNotFoundError, PermissionError) as exc:
        report(0,str(exc),"error")
        return 2
    except Exception as exc:
        log = status.with_suffix(".log")
        detail = traceback.format_exc()
        log.write_text(detail,encoding="utf8")
        report(0,"转换失败。请查看本机日志 "+log.name+"。 "+str(exc)[:180],"error")
        return 1
    finally:
        if lifetime is not None:
            os.close(lifetime)


if __name__=="__main__":
    sys.exit(main())

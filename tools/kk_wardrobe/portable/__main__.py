"""CLI for the embedded Windows runtime and Godot's asynchronous importer."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import traceback

from .cache import convert, safe_directory, save
from .card import Invalid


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
    base = Path(sys.executable).resolve().parent.parent
    cli = argparse.ArgumentParser(description="KK 角色卡与本地 zipmod → Godot 换装包")
    cli.add_argument("--mods","--kk-root",required=True)
    cli.add_argument("--card",required=True)
    cli.add_argument("--data",type=Path,default=base/"Data")
    cli.add_argument("--stock",type=Path,default=base/"Common/stock.kkd")
    cli.add_argument("--ticket",default=secrets.token_hex(8))
    cli.add_argument("--rebuild",action="store_true")
    cli.add_argument("--reindex",action="store_true")
    cli.add_argument("--audit",action="store_true")
    args = cli.parse_args()
    if len(args.ticket)!=16 or any(c not in "0123456789abcdef" for c in args.ticket):
        cli.error("invalid ticket")
    folder = args.data.absolute()
    status = safe_directory(folder,"Status")/(args.ticket+".json")

    def report(percent,message,state="working",**extra):
        event = dict(ticket=args.ticket,state=state,percent=percent,message=message,**extra)
        save(status,event)
        if sys.stdout:
            print(json.dumps(event,ensure_ascii=False),flush=True)

    try:
        result = convert(args.mods,args.card,folder,args.stock,report,
                         rebuild=args.rebuild,reindex=args.reindex)
        if args.audit:
            result["runtime"] = audit()
        report(100,"已加载缓存" if result["cache"]=="hit" else "转换完成","ready",**result)
        return 0
    except (Invalid, FileNotFoundError, PermissionError) as exc:
        report(0,str(exc),"error")
        return 2
    except Exception as exc:
        log = status.with_suffix(".log")
        detail = traceback.format_exc()
        log.write_text(detail,encoding="utf8")
        report(0,"转换失败。请查看本机日志 "+log.name+"。 "+str(exc)[:180],"error")
        return 1


if __name__=="__main__":
    sys.exit(main())

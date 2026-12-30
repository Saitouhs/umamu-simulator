"""Local PNG -> KK card assets. No network, no installation into KK, no game saves."""
import argparse
import json
import re
import secrets
import sys
import traceback

import convert
from card1003 import cache, capture


def main():
    parser = argparse.ArgumentParser(description="从指定的 KK 安装目录读取原始 1003 卡")
    parser.add_argument("--kk-root",required=True,help="含 abdata、mods 与 UserData 的本机目录")
    parser.add_argument("--ticket",default=secrets.token_hex(8))
    parser.add_argument("--card-only",action="store_true",help="不合并本地已转换的额外衣柜")
    parser.add_argument("--rebuild",action="store_true",help="重新采集并验证，通过后才切换缓存")
    parser.add_argument("--reindex",action="store_true",help="重新扫描 zipmod 清单")
    args = parser.parse_args()
    if not re.fullmatch("[a-f0-9]{16}",args.ticket):
        parser.error("invalid ticket")
    folder = capture.safe_directory(cache.WORK/"Status")
    status = folder/(args.ticket+".json")

    def report(value,message,state="working",**fields):
        row = dict(ticket=args.ticket,state=state,percent=value,message=message,**fields)
        convert.write(status,row)
        print("CARD_STATUS",json.dumps(row,ensure_ascii=False),flush=True)

    try:
        result = cache.convert_card(args.kk_root,report,extra=not args.card_only,
                                    rebuild=args.rebuild,reindex=args.reindex)
        report(100,"1003 已就绪",state="ready",**result)
    except (Exception,SystemExit) as exc:
        trace = folder/(args.ticket+".log")
        trace.write_text(traceback.format_exc(),encoding="utf8")
        message = str(exc).strip() or "本地数据未通过校验"
        if isinstance(exc,ModuleNotFoundError):
            message="Python 缺少 "+str(exc.name)+"，请使用已配置的本地转换环境"
        if isinstance(exc,SystemExit):
            message="独立转换程序编译失败，详见 KKCard1003/Compiler/build.log"
        report(0,message[:450],state="error")
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())

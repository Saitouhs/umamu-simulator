"""Local Windows front end to convert.py. Run directly or through the supplied CMD."""
from pathlib import Path
from queue import Queue, Empty
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import convert
from converter import listing


SLOTS = listing.SLOTS[:7] + ("鞋子",)
ORIGINAL = "KK 原版"
CLI = Path(__file__).with_name("convert.py")


def source_rows(stock, archive=None):
    """Available choices, not all raw CSV records. Use source IDs throughout."""
    if archive is not None:
        for c, i, parts, text in listing.choices(archive):
            row = parts[0]
            yield (c,i), (SLOTS[0 if c in listing.SPLIT else c-105], text,
                           " + ".join(part["fields"]["MainData"] for part in parts))
        return
    for (c,i), row in sorted(stock.items()):
        if c > 112 or i == 0:
            continue
        combo = c==105 and i in (1,2)
        if not combo and row["asset"] in ("","0","p_dummy"):
            continue
        yield (c,i), (SLOTS[c-105],row["name"],"三件组合" if combo else row["asset"])


def installed():
    if not (convert.DEST/"active.json").is_file():
        return "",{}
    revision = convert.load(convert.DEST/"active.json")["revision"]
    root = convert.DEST/revision
    if not (len(revision)==16 and all(c in "0123456789abcdef" for c in revision)):
        raise ValueError("衣柜版本号无效")
    return revision,convert.load(root/"catalog.json")["items"]


class Window:
    def __init__(self,root):
        self.root = root
        root.title("KK → Godot   ·   本地服装转换器")
        root.geometry("1030x725")
        root.minsize(875,660)
        self.archive = None
        self.busy = False
        self.queue = Queue()
        self.records = {}
        self.rows = {}
        self.presence = set()
        self.source = tk.StringVar()
        self.stock_count = tk.StringVar()
        self.status = tk.StringVar(value="选择服装后点击「转换选中项」。支持 Ctrl 或 Shift 多选。")
        self.find = tk.StringVar()
        self.group = tk.StringVar(value="全部槽位")
        self.selection = tk.StringVar()
        self.style()
        head = tk.Frame(root,bg="#183554",padx=24,pady=17)
        head.pack(fill="x")
        tk.Label(head,text="KK   →   Godot    /    服装转换器",font=("Microsoft YaHei UI",16,"bold"),
                 bg="#183554",fg="white").pack(side="left")
        tk.Label(head,textvariable=self.stock_count,bg="#183554",fg="#9ae9d4",
                 font=("Microsoft YaHei UI",11,"bold")).pack(side="right")
        base=ttk.Frame(root,padding=(22,14,22,16))
        base.pack(fill="both",expand=True)
        controls=ttk.Frame(base)
        controls.pack(fill="x")
        self.actions=[]
        self.button(controls,"KK 原版",self.show_native)
        self.button(controls,"打开 zipmod…",self.open_mod)
        self.categories=ttk.Combobox(controls,values=["全部槽位",*SLOTS],textvariable=self.group,
                                     width=11,state="readonly",font=("Microsoft YaHei UI",10))
        self.categories.pack(side="left",padx=(12,8))
        self.categories.bind("<<ComboboxSelected>>",self.redraw)
        ttk.Label(controls,text="搜索").pack(side="left",padx=(7,5))
        self.search=ttk.Entry(controls,textvariable=self.find,font=("Microsoft YaHei UI",11),width=18)
        self.search.pack(side="left",fill="x",expand=True,ipady=3)
        self.find.trace_add("write",self.redraw)
        self.button(controls,"清空",self.clear,side="right")
        ttk.Label(base,textvariable=self.source,style="Caption.TLabel",anchor="w").pack(fill="x",pady=(12,6))
        grid=ttk.Frame(base)
        grid.pack(fill="both",expand=True)
        self.table=ttk.Treeview(grid,show="headings",columns=("slot","id","name","asset","added"),
                                selectmode="extended",height=10)
        for k,title,width in (("slot","槽位",90),("id","KK 编号",128),("name","名称",275),
                              ("asset","模型",251),("added","本地衣柜",96)):
            self.table.heading(k,text=title,anchor="w")
            self.table.column(k,width=width,minwidth=74,stretch=k in ("name","asset"))
        self.table.tag_configure("alt",background="#f2f7fc")
        scroll=ttk.Scrollbar(grid,orient="vertical",command=self.table.yview)
        scroll.pack(side="right",fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both",expand=True)
        self.table.bind("<<TreeviewSelect>>",self.selected)
        self.table.bind("<Control-a>",self.select_all)
        self.split=ttk.Frame(base)
        self.combos={}
        for c,title in ((1,"水手上衣"),(2,"组合外套")):
            r=ttk.Frame(self.split)
            ttk.Label(r,text=title).pack(side="left",padx=(0,10))
            r.boxes=[]
            for i in range(3):
                box=ttk.Combobox(r,width=19,state="readonly",font=("Microsoft YaHei UI",10))
                box.pack(side="left",padx=(0,8),expand=True,fill="x")
                r.boxes.append(box)
            self.combos[c]=r
        self.split.pack(fill="x")
        bar=ttk.Frame(base)
        bar.pack(fill="x",pady=(11,8))
        ttk.Label(bar,textvariable=self.selection,style="Caption.TLabel").pack(side="left")
        self.go=self.button(bar,"转换选中项",self.add,side="right",primary=True)
        self.button(bar,"回到上一版",self.rollback,side="right")
        self.button(bar,"重建索引与资源",self.repack,side="right")
        self.init=self.button(bar,"初始化",self.prepare,side="right")
        self.progress=ttk.Progressbar(base,mode="indeterminate",length=100)
        self.progress.pack(fill="x",pady=(0,4))
        ttk.Label(base,textvariable=self.status,anchor="w").pack(fill="x",pady=(3,6))
        self.log=tk.Text(base,wrap="word",height=4,background="#e8eff6",fg="#344966",borderwidth=0,
                         padx=10,pady=7,font=("Microsoft YaHei UI",9),state="disabled")
        self.log.pack(fill="x")
        self.note("新增服装会生成一个本地版本。重新启动「1003 分槽换装」后生效。\n"
                  "原始 KK 目录和压缩包保持只读。一个批次内有任何失败，当前衣柜就保持不变。")
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.reload()
        self.show_native()
        root.after(120,self.poll)

    def style(self):
        style=ttk.Style(self.root)
        style.theme_use("clam")
        bg="#f8fafc"
        style.configure(".",background=bg,foreground="#193751",font=("Microsoft YaHei UI",10))
        style.configure("Caption.TLabel",foreground="#435b71",font=("Microsoft YaHei UI",10,"bold"))
        style.configure("Treeview",fieldbackground="white",background="white",rowheight=28,borderwidth=0)
        style.configure("Treeview.Heading",background="#dce9f4",font=("Microsoft YaHei UI",10,"bold"),padding=(6,7))
        style.map("Treeview",background=[("selected","#146d74")],foreground=[("selected","white")])
        style.configure("TButton",background="#e3edf7",padding=(9,7),borderwidth=0)
        style.map("TButton",background=[("active","#d0e1f3")])
        style.configure("Go.TButton",background="#09695d",foreground="#ffffff",font=("Microsoft YaHei UI",10,"bold"))
        style.map("Go.TButton",background=[("disabled","#81979e"),("active","#078275")],
                  foreground=[("disabled","#e7eeee")])
        style.configure("Horizontal.TProgressbar",background="#0d9075",troughcolor="#d9e6ef",thickness=4)

    def button(self,parent,text,fn,side="left",primary=False):
        button=ttk.Button(parent,text=text,command=fn,style="Go.TButton" if primary else "TButton")
        button.pack(side=side,padx=(7,0) if side=="right" else (0,7))
        self.actions.append(button)
        return button

    def reload(self):
        self.records=convert.stock() if convert.STOCK.exists() else {}
        rev, current=installed()
        self.presence={(s["guid"],s["category"],s["id"]) for row in current.values()
                       for s in [row["source"],*row.get("sources",[])]}
        self.stock_count.set("1003    /    %d 件    ·    9 个槽位" % len(current))
        self.ready=bool(rev and convert.EXE.exists() and convert.INDEX.exists() and self.records)
        if not self.ready:
            self.status.set("尚未准备本地转换副本或衣柜。请先初始化。")
        self.init.configure(state="disabled" if self.ready else "normal")
        for t in (1,2):
            for offset,box in enumerate(self.combos[t].boxes):
                category=(200 if t==1 else 210)+offset
                options=[f"{i}  ·  {r['name']}" for (c,i),r in self.records.items() if c==category]
                box.configure(values=options)
                if options:
                    box.current(min(len(options)-1,([1,2,3] if t==1 else [0,1,2])[offset]))

    def select_all(self,event=None):
        self.table.selection_set(self.table.get_children())
        return "break"

    def clear(self):
        self.group.set("全部槽位")
        self.find.set("")
        self.redraw()

    def show_native(self):
        self.archive=None
        self.rows=dict(source_rows(self.records))
        self.clear()

    def open_mod(self):
        chosen=filedialog.askopenfilename(title="选择 KK 服装包",filetypes=[("KK 服装包","*.zipmod")])
        if chosen:
            try:
                self.load_mod(Path(chosen))
            except Exception as e:
                messagebox.showerror("无法读取服装包",str(e),parent=self.root)

    def load_mod(self,path):
        archive=listing.inspect(path)
        rows=dict(source_rows(self.records,archive))
        if not rows:
            raise ValueError("未找到支持的服装。需要 KK 服装清单和模型，组合上衣需要 A、B、C 三个部件。")
        self.archive,self.rows=archive,rows
        self.clear()

    def redraw(self,*_):
        self.table.delete(*self.table.get_children())
        query=self.find.get().strip().casefold()
        name=ORIGINAL if not self.archive else Path(self.archive["path"]).name
        guid=self.archive["guid"] if self.archive else "stock"
        count=0
        for (c,i),(slot,label,asset) in self.rows.items():
            if self.group.get() not in ("全部槽位",slot):
                continue
            ref=f"{c}:{i}"
            if query and query not in f"{ref} {label} {asset}".casefold():
                continue
            present="已导入" if (guid,c,i) in self.presence else "—"
            if not self.archive and c==105 and i in (1,2):
                present="可组合"
            self.table.insert("","end",iid=ref,values=(slot,ref,label,asset,present),
                              tags=("alt",) if count%2 else ())
            count+=1
        self.source.set(f"{name}   /   {count} 个可选项")
        self.selected()

    def selected(self,*_):
        picks=self.table.selection()
        self.selection.set(f"已选择 {len(picks)} 项")
        self.go.configure(state="normal" if not self.busy and self.ready and picks else "disabled")
        for t,row in self.combos.items():
            if self.archive is None and f"105:{t}" in picks:
                row.pack(fill="x",pady=(7,0))
            else:
                row.pack_forget()

    def command(self):
        picks=self.table.selection()
        if not picks:
            raise ValueError("请至少选择一件服装")
        if self.archive:
            return ["add","--zipmod",self.archive["path"],"--only",*picks]
        result=["add","--stock"]
        for ref in picks:
            c,i=listing.spec(ref)
            if c==105 and i in self.combos:
                ref+="/"+",".join(box.get().split()[0] for box in self.combos[i].boxes)
            listing.stock_item(ref,self.records)
            result.append(ref)
        return result

    def note(self,line):
        self.log.configure(state="normal")
        self.log.insert("end",line+"\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def add(self):
        try:
            cmd=self.command()
        except Exception as e:
            messagebox.showerror("无法转换",str(e),parent=self.root)
            return
        if len(self.table.selection())>30 and not messagebox.askyesno(
                "批量转换","本次选择超过 30 件，可能需要较长时间和较多磁盘空间。要开始转换吗？",parent=self.root):
            return
        self.run([cmd])

    def rollback(self):
        if not (convert.WORK/"sources.previous.json").exists():
            self.status.set("没有可切换的上一个版本。")
            return
        if messagebox.askyesno("切换本地衣柜","要恢复上次生成的衣柜吗？当前版本将保留，可再次切换回来。",parent=self.root):
            self.run([["rollback"]])

    def prepare(self):
        self.run([["prepare"],["seed"]])

    def repack(self):
        if not self.ready:
            self.status.set("请先初始化本地衣柜。")
            return
        self.run([["pack"]])

    def run(self,commands):
        if self.busy:
            return
        self.busy=True
        self.status.set("正在处理本地资源，完成后可以重新打开游戏。")
        self.note("开始转换。旧版衣柜在本次转换完成前仍可使用。")
        self.progress.start(16)
        for button in self.actions:
            button.configure(state="disabled")
        threading.Thread(target=self.worker,args=(commands,),daemon=True).start()

    def worker(self,commands):
        try:
            python=Path(sys.executable).with_name("python.exe")
            for command in commands:
                argv=[str(python),"-B","-X","utf8","-u",str(CLI),*command]
                with subprocess.Popen(argv,cwd=CLI.parent,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT,encoding="utf8",errors="replace",
                                      creationflags=subprocess.CREATE_NO_WINDOW) as process:
                    for line in process.stdout:
                        self.queue.put(("log",line.strip()))
                if process.returncode:
                    self.queue.put(("done",False))
                    return
            self.queue.put(("done",True))
        except Exception as e:
            self.queue.put(("log",str(e)))
            self.queue.put(("done",False))

    def poll(self):
        try:
            while True:
                event,value=self.queue.get_nowait()
                if event=="log":
                    self.note(value)
                    if value.startswith("Unity "):
                        self.status.set("正在读取 KK 模型和材质。批次 " + value.split()[1])
                    continue
                self.busy=False
                self.progress.stop()
                for button in self.actions:
                    button.configure(state="normal")
                self.status.set("已完成。重新打开「1003 分槽换装」即可使用。" if value else
                                "本批次未通过，原衣柜未切换。请查看下方日志。")
                self.reload()
                if not self.archive:
                    self.rows=dict(source_rows(self.records))
                self.redraw()
        except Empty:
            pass
        self.root.after(120,self.poll)

    def close(self):
        if self.busy:
            self.status.set("转换仍在运行。当前批次完成后即可关闭。")
            return
        self.root.destroy()


def main():
    if os.name=="nt":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    Window(root)
    root.mainloop()


if __name__ == "__main__":
    main()

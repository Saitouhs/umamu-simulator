// Windows desktop front end. Uses the Windows inbox .NET Framework, never a shell
// command, network client, Python on PATH, plugin directory or game executable.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace KKPortable
{
    internal sealed class Wardrobe : Form
    {
        readonly string home = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        readonly JavaScriptSerializer json = new JavaScriptSerializer();
        readonly ToolTip help = new ToolTip { AutoPopDelay=16000, InitialDelay=450 };
        readonly Timer timer = new Timer { Interval=120 };
        readonly Timer idle = new Timer { Interval=650 };
        readonly TextBox detail = new TextBox();
        bool indexing, queued, watching;
        readonly TextBox mods = new TextBox(), card = new TextBox();
        readonly Button browse = new Button(), pick = new Button(), run = new Button();
        readonly Button output = new Button(), preview = new Button();
        readonly Label status = new Label(), identity = new Label(), placeholder = new Label();
        readonly PictureBox image = new PictureBox();
        readonly ProgressBar bar = new ProgressBar();
        readonly bool viewer;
        readonly Color ink = Color.FromArgb(28,48,56);
        readonly Color gray = Color.FromArgb(77,100,106);
        readonly Color teal = Color.FromArgb(17,108,94);
        readonly Color soft = Color.FromArgb(222,241,235);
        Process worker;
        string ticket = "", result = "";
        string Data { get { return Path.Combine(home,"Data"); } }
        string Settings { get { return Path.Combine(Data,"last.json"); } }
        string Godot { get {return Path.Combine(home,"Viewer","Godot.exe"); } }
        string Project { get {return Path.Combine(home,"Studio"); } }
        string Python { get {return Path.Combine(home,"Runtime","pythonw.exe"); } }

        public Wardrobe(string[] args)
        {
            viewer = File.Exists(Godot) && File.Exists(Path.Combine(Project,"project.godot"));
            Text = "KK 衣柜   ·   角色卡转换器";
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            DoubleBuffered = true;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96,96);
            ClientSize = new Size(816,505);
            BackColor = Color.FromArgb(245,248,247);
            ForeColor = ink;
            Font = FontAt(10);
            AllowDrop = true;
            SuspendLayout();
            LabelAt(new Label(),"KK 衣柜",28,18,285,40,20,true,ink);
            LabelAt(new Label(),"在本机把恋活角色卡和 MOD 转成 Godot 换装资源",31,62,650,24,10,false,gray);
            Label tag = new Label();
            LabelAt(tag,viewer?"含 3D 试衣间":"轻量转换版",661,27,124,32,10,true,teal);
            tag.BackColor=soft;
            tag.TextAlign=ContentAlignment.MiddleCenter;

            Panel pane = new Panel { BackColor=Color.FromArgb(230,237,234) };
            pane.SetBounds(32,106,200,264);
            image.SetBounds(0,0,pane.Width,pane.Height);
            image.SizeMode=PictureBoxSizeMode.Zoom;
            image.BackColor=Color.Transparent;
            placeholder.Text="角色卡预览\r\n\r\n可将 PNG 拖到窗口";
            placeholder.Font=FontAt(10);
            placeholder.ForeColor=gray;
            placeholder.TextAlign=ContentAlignment.MiddleCenter;
            placeholder.Dock=DockStyle.Fill;
            pane.Controls.Add(placeholder);
            pane.Controls.Add(image);
            Controls.Add(pane);
            LabelAt(identity,"未选择角色卡",30,374,205,32,10,true,ink);
            identity.TextAlign=ContentAlignment.MiddleCenter;
            LabelAt(new Label(),"1    KK 安装目录",258,102,450,28,11,true,ink);
            Field(mods,"mods",260,137,414);
            ActionButton(browse,"浏览…",684,133,101,37,false,ChooseFolder);
            LabelAt(new Label(),"选择含 abdata 的 Koikatu 根目录。首次使用会在本机自动建库。",259,174,525,24,9,false,gray);
            LabelAt(new Label(),"2    原始角色卡",258,216,450,27,11,true,ink);
            Field(card,"card",260,251,414);
            ActionButton(pick,"选卡…",684,247,101,37,false,ChooseCard);
            LabelAt(new Label(),"使用含角色数据的 PNG 原文件。MOD 从所选 KK 的 mods 读取。",259,288,525,24,9,false,gray);

            bar.SetBounds(261,332,523,7);
            bar.Minimum=0;bar.Maximum=100;
            Controls.Add(bar);
            LabelAt(status,"选择安装目录后将自动建库。已有缓存会自动复用。",258,348,527,52,10,false,gray);
            status.TextAlign=ContentAlignment.TopLeft;
            status.AutoEllipsis=true;
            detail.Name="details";
            detail.SetBounds(32,411,752,130);
            detail.ReadOnly=true;
            detail.Multiline=true;
            detail.ScrollBars=ScrollBars.Vertical;
            detail.BackColor=Color.FromArgb(255,248,249);
            detail.ForeColor=Color.FromArgb(127,36,59);
            detail.BorderStyle=BorderStyle.FixedSingle;
            detail.Font=FontAt(9);
            detail.Visible=false;
            Controls.Add(detail);
            ActionButton(output,"打开资源目录",32,434,180,44,false,OpenOutput);
            ActionButton(preview,"进入试衣间",433,434,161,44,false,OpenPreview);
            preview.Visible=viewer;
            ActionButton(run,viewer?"转换并试穿":"开始转换",608,434,177,44,true,BeginConversion);
            AcceptButton=run;
            output.Enabled=preview.Enabled=false;
            browse.Name="browse"; pick.Name="pick";run.Name="convert";output.Name="open";preview.Name="view";
            status.Name="status";identity.Name="identity";
            mods.TextChanged+=delegate { Changed(false); ShowEnd(mods); };
            card.TextChanged+=delegate { Changed(true); ShowEnd(card); };
            card.Leave+=delegate { LoadPortrait(); };
            timer.Tick+=Poll;
            idle.Tick+=delegate {
                idle.Stop();
                if(worker==null && ValidInstall(Clean(mods))) StartConversion(true);
            };
            DragEnter+=delegate(object sender,DragEventArgs e) {
                if((worker==null || indexing) && e.Data.GetDataPresent(DataFormats.FileDrop))e.Effect=DragDropEffects.Copy;
            };
            DragDrop+=delegate(object sender,DragEventArgs e) {
                if(worker==null || (indexing && !queued))SelectPaths((string[])e.Data.GetData(DataFormats.FileDrop));
            };
            FormClosing+=delegate(object sender,FormClosingEventArgs e) {
                idle.Stop();timer.Stop();
                if(worker!=null)worker.Dispose(); // A running write finishes atomically even if the UI exits.
            };
            try {
                if(File.Exists(Settings)) {
                    var cfg=Read(Settings);
                    string root=cfg.ContainsKey("kk_root")?Str(cfg,"kk_root"):"";
                    if(String.IsNullOrEmpty(root) && cfg.ContainsKey("mods"))root=Str(cfg,"mods");
                    if(ValidInstall(root))mods.Text=root;
                    if(cfg.ContainsKey("card") && File.Exists(Str(cfg,"card")))card.Text=Str(cfg,"card");
                }
            } catch(Exception) { /* Invalid preferences should not prevent startup. */ }
            SelectPaths(args);
            ResumeLayout(true);
            Shown+=delegate {
                ActiveControl=run;
                ShowEnd(card); ShowEnd(mods);
            };
        }

        Font FontAt(float size, bool bold=false) {
            return new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Point);
        }
        void LabelAt(Label label,string text,int x,int y,int w,int h,float size,bool bold,Color color) {
            label.SetBounds(x,y,w,h);
            label.Text=text;
            label.TextAlign=ContentAlignment.MiddleLeft;
            label.Font=FontAt(size,bold);
            label.ForeColor=color;
            label.UseMnemonic=false;
            Controls.Add(label);
        }
        void Field(TextBox box,string name,int x,int y,int w) {
            box.Name=name;
            box.Font=FontAt(11);
            box.BorderStyle=BorderStyle.FixedSingle;
            box.SetBounds(x,y,w,29);
            Controls.Add(box);
        }
        void ActionButton(Button b,string title,int x,int y,int w,int h,bool main,EventHandler click) {
            b.SetBounds(x,y,w,h);
            b.Font=FontAt(10,true);
            b.FlatStyle=FlatStyle.Flat;
            b.FlatAppearance.BorderSize=0;
            b.BackColor=main?teal:soft;
            b.ForeColor=main?Color.White:teal;
            b.Cursor=Cursors.Hand;
            b.Text=title;
            b.Click+=click;
            Controls.Add(b);
        }

        string Clean(TextBox t) { return t.Text.Trim().Trim('"'); }
        static bool Local(string path) {
            return !String.IsNullOrWhiteSpace(path) && path.Length>2 &&
                Char.IsLetter(path[0]) && path[1]==':' && (path[2]=='\\'||path[2]=='/') && !path.Contains("\"");
        }
        string Q(string s) {
            if(s.Contains("\""))throw new ArgumentException("请选择有效的本机路径。");
            int tail=s.Length-s.TrimEnd('\\').Length;
            return "\""+s+new string('\\',tail)+"\"";
        }
        Dictionary<string,object> Read(string path) {
            return json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path,Encoding.UTF8));
        }
        static string Str(Dictionary<string,object> data,string key) {
            return Convert.ToString(data[key],System.Globalization.CultureInfo.InvariantCulture);
        }
        void ShowEnd(TextBox field) {
            help.SetToolTip(field,field.Text);
            if(field.Focused)return;
            field.Select(field.Text.Length,0);
            field.ScrollToCaret();
        }
        bool ValidInstall(string value) {
            if(!Local(value))return false;
            try {
                var dir=new DirectoryInfo(value);
                if((dir.Name.Equals("mods",StringComparison.OrdinalIgnoreCase) ||
                    dir.Name.Equals("abdata",StringComparison.OrdinalIgnoreCase)) && dir.Parent!=null)dir=dir.Parent;
                return Directory.Exists(Path.Combine(dir.FullName,"abdata"));
            } catch(Exception) { return false; }
        }
        int expanded;
        void Details(string message) {
            bool show=!String.IsNullOrEmpty(message);
            if(show && expanded==0) {
                int space=Screen.FromControl(this).WorkingArea.Height-Height-16;
                expanded=Math.Max(60,Math.Min(run.Height*3,space));
                ClientSize=new Size(ClientSize.Width,ClientSize.Height+expanded);
                foreach(var button in new[]{run,preview,output})button.Top+=expanded;
                detail.Height=run.Top-detail.Top-9;
                if(Bottom>Screen.FromControl(this).WorkingArea.Bottom)
                    Top=Math.Max(Screen.FromControl(this).WorkingArea.Top,Screen.FromControl(this).WorkingArea.Bottom-Height);
            } else if(!show && expanded!=0) {
                foreach(var button in new[]{run,preview,output})button.Top-=expanded;
                ClientSize=new Size(ClientSize.Width,ClientSize.Height-expanded);
                expanded=0;
            }
            detail.Visible=show;
            detail.Text=show?message.Replace("\r\n","\n").Replace("\n","\r\n"):"";
            if(show) { detail.BringToFront();detail.SelectionStart=0;detail.ScrollToCaret(); }
        }
        void Changed(bool png) {
            if(worker!=null && !indexing)return;
            if(!png) { idle.Stop();idle.Start(); }
            Details("");
            if(png) {
                if(image.Image!=null)image.Image.Dispose();
                image.Image=null;
                placeholder.Visible=true;
                identity.Text="未选择角色卡";
            }
            if(indexing)return;
            bar.Value=0;
            help.SetToolTip(status,"");
            output.Enabled=preview.Enabled=false;
            result="";
            status.ForeColor=gray;
            status.Text="选择安装目录后将自动建库。已有缓存会自动复用。";
        }
        void SelectPaths(string[] args) {
            if(args!=null)foreach(string p in args) {
                if(!Local(p))continue;
                if(Directory.Exists(p) && worker==null)mods.Text=p;
                else if(p.EndsWith(".png",StringComparison.OrdinalIgnoreCase))card.Text=p;
            }
            LoadPortrait();
        }
        void ChooseFolder(object sender,EventArgs e) {
            using(var d=new FolderBrowserDialog()) {
                d.Description="请选择含有 abdata 和 mods 的 Koikatu 根目录。";
                d.ShowNewFolderButton=false;
                if(Local(Clean(mods)) && Directory.Exists(Clean(mods)))d.SelectedPath=Clean(mods);
                if(d.ShowDialog(this)==DialogResult.OK)mods.Text=d.SelectedPath;
            }
        }
        void ChooseCard(object sender,EventArgs e) {
            using(var d=new OpenFileDialog()) {
                d.Title="选择 KK 角色卡";
                d.Filter="KK 角色卡 (*.png)|*.png";
                d.RestoreDirectory=true;
                if(Local(Clean(card)) && File.Exists(Clean(card)))d.InitialDirectory=Path.GetDirectoryName(Clean(card));
                else if(Local(Clean(mods))) {
                    var start=new DirectoryInfo(Clean(mods));
                    if(start.Name.Equals("mods",StringComparison.OrdinalIgnoreCase) && start.Parent!=null)start=start.Parent;
                    string suggested=Path.Combine(start.FullName,@"UserData\chara\female");
                    if(Directory.Exists(suggested))d.InitialDirectory=suggested;
                }
                if(d.ShowDialog(this)==DialogResult.OK)SelectPaths(new[]{d.FileName});
            }
        }
        void LoadPortrait() {
            string p=Clean(card);
            if(!Local(p) || !File.Exists(p))return;
            try {
                using(var s=File.OpenRead(p)) {
                    if(s.Length>16777216 || s.Length<128)return;
                    var h=new byte[24];
                    if(s.Read(h,0,h.Length)!=h.Length || h[0]!=137 || h[1]!=80 || h[2]!=78 || h[3]!=71)return;
                    for(int i=16;i<24;i+=4)if(h[i]!=0 || h[i+1]!=0 || (h[i+2]*256+h[i+3])>4096)return;
                    s.Position=0;
                    using(Image pic=Image.FromStream(s,false,true)) {
                        if(image.Image!=null)image.Image.Dispose();
                        image.Image=new Bitmap(pic);
                        placeholder.Visible=false;
                        identity.Text="角色卡预览";
                    }
                }
            } catch(Exception) { placeholder.Visible=true; }
        }
        void Busy(bool value) {
            browse.Enabled=!value;
            run.Enabled=pick.Enabled=!value || indexing;
            mods.ReadOnly=value;
            card.ReadOnly=value && !indexing;
            if(value)output.Enabled=preview.Enabled=false;
        }
        void Error(string message) {
            status.ForeColor=Color.FromArgb(167,39,73);
            int line=message.IndexOf('\n');
            status.Text=line<0?message:message.Substring(0,line).TrimEnd();
            Details(line<0?"":message.Substring(line+1));
            help.SetToolTip(status,message);
            bar.Value=0;
            Busy(false);
        }
        void BeginConversion(object sender,EventArgs e) {
            idle.Stop();
            if(worker!=null) {
                if(indexing && Local(Clean(card))) {
                    queued=true;
                    run.Enabled=false;
                    pick.Enabled=false;
                    card.ReadOnly=true;
                }
                return;
            }
            StartConversion(false);
        }
        void StartConversion(bool indexOnly) {
            try {
                Details("");
                string m=Clean(mods),p=Clean(card);
                if(!Local(m)){Error("请选择含有 abdata 的 Koikatu 安装目录。");return;}
                if(!indexOnly && (!Local(p) || !p.EndsWith(".png",StringComparison.OrdinalIgnoreCase))){Error("请选择本机角色卡 PNG 原文件。");return;}
                if(!File.Exists(Python)||!File.Exists(Path.Combine(home,"Runtime","Lib","portable","library.py"))) {
                    Error("缺少便携运行库。请完整解压压缩包后再启动。");return;
                }
                Directory.CreateDirectory(Data);
                ticket=Guid.NewGuid().ToString("N").Substring(0,16);
                indexing=indexOnly;queued=false;watching=false;
                Busy(true);bar.Value=1;
                status.ForeColor=gray;
                status.Text="正在检查这套 KK 的原版库…";
                var start=new ProcessStartInfo(Python,"-I -B -X utf8 -m portable --kk-root "+Q(m)+(indexOnly?" --index-only":" --current --card "+Q(p))+
                    " --data "+Q(Data)+" --ticket "+ticket) {
                    UseShellExecute=false,WorkingDirectory=home,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden
                };
                worker=Process.Start(start);
                timer.Start();
            } catch(Exception ex) { Finish();Error("工具启动失败，请确认解压目录可写。\r\n"+ex.Message); }
        }
        void Finish() {
            timer.Stop();
            if(worker!=null)worker.Dispose();
            worker=null;
            indexing=queued=false;
            Busy(false);
        }
        void Poll(object sender,EventArgs e) {
            try {
                bool ended=worker.HasExited;
                string path=Path.Combine(Data,"Status",ticket+".json");
                if(File.Exists(path)) {
                    var data=Read(path);
                    if(Str(data,"ticket")!=ticket)throw new InvalidDataException("进度编号无效");
                    bar.Value=Convert.ToInt32(data["percent"]);
                    status.Text=Str(data,"message");
                    if(viewer && !indexing && !watching && Str(data,"state")=="working" && data.ContainsKey("preview")) {
                        watching=LaunchViewer(Q("--kk-watch="+ticket)+" "+Q("--kk-worker="+worker.Id));
                    }
                    if(Str(data,"state")=="error") { Finish();Error(status.Text);return; }
                    if(Str(data,"state")=="ready") {
                        var lib=(Dictionary<string,object>)data["library"];
                    string library=(Str(lib,"cache")=="hit"?"复用":"新建")+"本机原版库 · "+Str(lib,"entries")+" 条记录";
                    if(indexing) {
                        bool next=queued;
                        Finish();
                        status.ForeColor=teal;
                        status.Text=library+"。请选择角色卡开始转换。";
                        if(next)StartConversion(false);
                        return;
                    }
                    string id=Str(data,"id");
                        if(id.Length!=16 || !System.Text.RegularExpressions.Regex.IsMatch(id,"^[0-9a-f]+$"))
                            throw new InvalidDataException("无效的缓存标识");
                        result=Path.Combine(Data,"Packages",id);
                        if(!File.Exists(Path.Combine(result,"receipt.json")))throw new InvalidDataException("资源目录不完整");
                        Finish();
                        bar.Value=99;
                        bar.Value=100;
                        ShowEnd(mods);ShowEnd(card);
                        identity.Text=Str(data,"actor").Replace("_","  ·  ");
                        status.ForeColor=teal;
                        status.Text=Str(data,"message")+"   ·   "+Str(data,"seconds")+" 秒    /    "+library+"\r\n"+
                            Str(data,"mods")+" 个 MOD    /    "+Str(data,"items")+" 件衣物    /    "+
                            "已备好 "+Str(data,"ready_coordinates")+" / "+Str(data,"coordinates")+" 套原卡搭配";
                        if (data.ContainsKey("notice")) Details(Str(data,"notice"));
                        output.Enabled=true;preview.Enabled=viewer;
                        help.SetToolTip(status,"资源已保存到 "+ result);
                        try { File.WriteAllText(Settings,json.Serialize(new {kk_root=Clean(mods),card=Clean(card)}),new UTF8Encoding(false)); }
                        catch(IOException) {}
                        if(viewer && !watching)OpenPreview(this,EventArgs.Empty);
                        return;
                    }
                }
                if(ended){Finish();Error("转换程序已退出。请确认完整解压工具，且当前文件夹可写。");}
            } catch(IOException) { if(worker!=null && worker.HasExited){Finish();Error("本机结果文件无法读取。");} }
            catch(Exception ex) {Finish(); Error(ex.Message);}
        }
        void OpenOutput(object sender,EventArgs e) {
            if(!Directory.Exists(result)) { Error("缓存已移动，请重新转换。");return; }
            try { Process.Start(new ProcessStartInfo(result){UseShellExecute=true}); }
            catch(Exception ex) { Error("无法打开结果目录。"+ex.Message); }
        }
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
        void OpenPreview(object sender,EventArgs e) {
            if(!viewer || !Directory.Exists(result))return;
            LaunchViewer(Q("--kk-package="+result));
        }
        bool LaunchViewer(string request) {
            string log=Path.Combine(Data,"Status",ticket+".godot.log");
            var proc=new ProcessStartInfo(Godot,"--path "+Q(Project)+" --log-file "+Q(log)+" --audio-driver Dummy -- "+
                Q("--kk-tool="+home)+" "+
                request+" "+Q("--kk-root="+Clean(mods))+" "+Q("--kk-card="+Clean(card))) {
                UseShellExecute=false,WorkingDirectory=Project,WindowStyle=IsWindowVisible(Handle)?ProcessWindowStyle.Normal:ProcessWindowStyle.Hidden
            };
            try { using(var started=Process.Start(proc))return started!=null; }
            catch(Exception ex) {
                if(worker==null)Error("资源已生成，试衣间启动失败。"+ex.Message);
                return false;
            }
        }
    }
    internal static class Program
    {
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
        [STAThread] static void Main(string[] args) {
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Wardrobe(args));
        }
    }
}

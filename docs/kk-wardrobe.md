# 本地 KK 试衣间

在 Windows x64 上，从本机 Koikatu 安装、原始 KK 女性角色卡和对应 zipmod 生成 Godot 换装包。工具只读游戏资源，不启动 KK，不写入原卡、MOD 或安装目录。原有地图、角色名单和游戏存档格式保持不变。

## 直接使用

1. 选择一个可写目录，完整解压 `KK-Wardrobe-Viewer.zip` 或 `KK-Converter.zip`。两者选其一即可。前者内含 Godot 4.7.2 试衣间，后者只输出资源。
2. 双击 `KK衣柜.exe`，选择含 `abdata` 的 Koikatu 安装根目录。工具自动在自己的 `Data` 目录建库。等候期间可以选择原卡 PNG，或把安装目录和原卡拖进窗口。截图、缩略图和重新导出的 PNG 可能丢失卡片数据。
3. 点击「转换并试穿」或「开始转换」。生成结果在 `Data/Packages/<编号>/`。迁移结果时保留整个目录，包括 `receipt.json`、`head.json`、`heads/` 和 `slots/`。

两版自带隔离的 CPython 3.13 x64、msgpack 和 lz4。需要本机 KK 原版数据和对应的原始 zipmod，无需系统 Python、Unity 工程、旧库或联网。请解压到 KK 目录以外。单独的 MOD 文件夹无法提供原版数据。

### 已验证的资源组合

| 角色 | 头部 GUID 与版本 | 身体与额外服装 | 首套校内搭配 |
| --- | --- | --- | --- |
| 1003_09_h00 | `saitou.umapair.collection.1003.28bd5b95513e.native0_48_0` 0.48.0 | `saitou.v028neck.32_df4267729a` 1.0.0 及 `uma_school_s_modpack_kai` 1.0 | 特雷森连衣式校服，原始编号 77302102 |
| 1019_09_h00 | `saitou.umapair.collection.1019.c82161760353.native0_50_0` 0.50.0 | 通用身体随头部包提供 | KK 原版校服外套和红格裙，编号 2、4 |

按卡片内部记录读取搭配，封面仅供识别。头、头发、双眼、身体和 MOD 校服从匹配的本机资源读取。检查 GUID、版本、原包 SHA-256 和表内编号。同版本重新打包也会触发错误。首次适配限定以上头部、身体和已收录的衣物及其配色。暂不覆盖其他头部版本、KKS、坐标卡、饰品、插件专有效果、超限体型和任意 zipmod。不会运行 MOD 里的脚本。

读取本机 `oo_base` 骨架、`cf_anmShapeBody` 动画曲线和 `cf_custombody` 通道映射，按卡片的 44 项身体参数计算变形。头部独立挂接。九个插槽共用当前角色的一具身体和一套骨架，可单独换件、显隐。连衣装覆盖下装，切回分体后恢复原选择。室内鞋和室外鞋二选一。每张卡有 7 套原卡搭配和 1 套 KK 默认校服。

首次建库解析所选安装的原版服装、拆分部件、纹样和校徽清单。本机验收的两套 KK 都有 379 条服装和拆分部件记录，目前有 16 件原版衣物已适配。1003 另从 MOD 加载一件特雷森校服。识别清单记录不代表能转换其中所有衣物。颜色来自本机原版预设及原卡，使用系统 Direct3D 11 离屏处理。无合适显卡时尝试 WARP 软件渲染，颜色可能略有差异。

缺少 MOD 会列出实际检查目录、名称、GUID、所需版本和原因。工具区分未安装、版本不符和同版本原包内容不符。将匹配的原始包放入所选安装的 `mods` 或其子目录后重试。失败不会用其他安装或先前角色的缓存顶替。

### 操作与存储

- 「更换卡片」可在当前窗口换卡。J 和 Shift+J 循环预设，0 恢复默认校服。鼠标拖动转身，滚轮缩放，双击复位。可以预览站立、步行和跑步。
- 每张卡独立保存搭配，书签按卡片摘要区分。游戏里按 Ctrl+J 暂停并打开试衣间，应用后保留当前位置，Esc 放弃草稿。Tab 可切回原角色，F5 可重载当前已核验的头部。比赛、电脑控制和锁定期间不接管输入。
- `Data/Libraries/kk-<编号>/` 按本机安装路径隔离，含 `index.json` 和 `wardrobe.kkdb`。原版清单增减、源文件标识、大小或时间戳变化、程序更新和库损坏会触发重建。显示的记录数随安装内容变化。如果替换文件时保留了全部元数据，可用 `--reindex` 强制重新提取。
- `Data/Index` 保存本地查找提示。每次重核原卡和当前目录中匹配 MOD 的内容，使用缓存前校验角色包文件。损坏时生成新包，保留旧包。进度和错误明细存放在 `Data/Status`，最近成功使用的路径在 `Data/last.json`。试衣间设置与搭配在 Godot 用户目录。
- 建库和读卡生成的 `Data` 含个人路径及本机游戏资源，保留在本机。源码、构建和原版库的生命周期彼此独立。

## 源码工程接入

在仓库根目录使用现有的 Godot 4.7.2。将 `GODOT` 设为本机可执行文件。将 `KK_WARDROBE_HOME` 设为含 `KK衣柜.exe` 和 `Runtime` 的解压目录，或用 `--kk-tool` 指定。也可在试衣间点击「定位已解压的便携转换器」。打开已转换资源包时可以省略转换器。

```powershell
tools\kk_wardrobe\start.cmd --kk-select "--kk-tool=$env:KK_WARDROBE_HOME"
tools\kk_wardrobe\start.cmd "--kk-root=$env:KK_ROOT" "--kk-card=$env:KK_CARD"
tools\kk_wardrobe\start.cmd "--kk-package=$env:KK_PACKAGE"
```

在解压目录中可直接使用命令行。`--index-only` 仅建库，正常读卡时会自动完成这一步。`--mods` 可随 `--kk-root` 显式选择另一份独立的 MOD 目录，默认只检查所选安装的 `mods`。`--reindex` 强制重建原版库并重查 MOD，`--rebuild` 新建角色包，`--audit` 输出 Python 环境记录，`--software` 强制软件渲染。读卡成功时最后一个 JSON 事件为 `ready`，其中 `path` 是角色包路径，`library.cache` 和 `cache` 分别表示原版库和角色包是否复用。缺件时返回退出码 2 和 `code=missing_mods`，`missing` 数组列出每个问题。

```powershell
.\Runtime\python.exe -I -B -X utf8 -m portable --kk-root "$env:KK_ROOT" --index-only
.\Runtime\python.exe -I -B -X utf8 -m portable --kk-root "$env:KK_ROOT" --card "$env:KK_CARD" --audit
.\Runtime\python.exe -I -B -X utf8 -m portable --kk-root "$env:KK_ROOT" --mods "$env:KK_MODS" --card "$env:KK_CARD"
```

## 维护与构建

`tools/kk_wardrobe/portable/` 负责原版建库、读卡、MOD 定位、UnityFS 解析、体型计算、材质、GLB 和缓存。`portable_build/` 只负责组装与验收。预览场景按白名单取试衣间、动作控制和主题脚本。构建不需要原卡、MOD、旧的 `stock.kkd`、骨架测量或 Unity 工程。运行包不含预建库、原版资源、Unity 播放器、校园场景或预转换模型。

从源码直接读卡时，在仓库根目录使用安装了 msgpack 和 lz4 的 Windows CPython 3.13 x64。指定可写的 `--data` 目录。只有独立的原生对照验收才需要额外的测量文件、NumPy 和 Pillow。

```powershell
Push-Location tools\kk_wardrobe
try { python -B -X utf8 -m portable --kk-root "$env:KK_ROOT" --card "$env:KK_CARD" --data "$env:LOCALAPPDATA/KKWardrobe/Data" }
finally { Pop-Location }
```

打包使用安装了 msgpack 1.1.2 和 lz4 4.4.5 的 Windows CPython 3.13 x64 及 .NET Framework 的 csc。选择仓库外的新输出目录。预览版还需对应 Godot 的许可证 JSON，含引擎许可证与第三方声明。

```powershell
$build = 'tools/kk_wardrobe/portable_build'
python -B "$build/package_windows.py" --dest ../KK-Converter --zip ../KK-Converter.zip
python -B "$build/package_windows.py" --viewer "$env:GODOT" --notices "$env:GODOT_NOTICES" --dest ../KK-Wardrobe-Viewer --zip ../KK-Wardrobe-Viewer.zip
```

### 独立验收

在仓库根目录运行 `python -B -m unittest discover -s tools/kk_wardrobe -p "test_portable.py"`。这组测试覆盖读卡结构、MOD 识别、缓存失效、独立安装和体型通道，不依赖实际游戏文件。

实卡验收时，指定本机 KK 根目录和只含四个已验证原包的测试目录。每张卡都用新解压目录、空用户配置和受限 PATH。带审计的进程只可访问隔离目录及指定安装的原版 UnityFS 包。检查冷启动、缓存复用、错误输入、原件未变、损坏重建和重新索引。可另用 `compare_native.py` 对照原生几何与材质，或用 `compare_curves.py` 核对单控件测量样本。

```powershell
$build = 'tools/kk_wardrobe/portable_build'
$files = Get-ChildItem -LiteralPath $env:TEST_MODS -Recurse -Filter '*.zipmod' | Select-Object -ExpandProperty FullName
python -B "$build/clean_checks.py" --zip ../KK-Converter.zip --work ../CleanQA --a "$env:CARD_A" --b "$env:CARD_B" --mods $files --kk-root "$env:KK_ROOT"
python -B "$build/compare_native.py" --package "$env:KK_PACKAGE" --native "$env:NATIVE_A" --output ../mesh-check.json
```

Godot 检查使用独立测试书签，`KK_EVIDENCE` 必须指向可写测试目录。第一项和换卡项不需要校园，第二项使用原项目已有的校园及导入缓存。更换 `ACTOR` 和 `KK_PACKAGE` 可分别测试 1003 与 1019。图形回看时去掉 `--headless`，在双短横线后加 `--screenshots`。 换卡测试中 `KK_ROOT` 是两张卡所需 MOD 都齐全的安装，`KK_MISSING` 是缺少对应 MOD 的第二套完整 KK 安装。

```powershell
$env:KK_EVIDENCE = (New-Item -ItemType Directory -Force ../WardrobeQA).FullName
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-wardrobe.gd -- --wardrobe-test "--expect-actor=$env:ACTOR" "--kk-package=$env:KK_PACKAGE"
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-wardrobe-runner.gd -- --wardrobe-test "--kk-package=$env:KK_PACKAGE"
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-card-swap.gd -- --wardrobe-test --kk-select "--input-a=$env:CARD_A" "--input-b=$env:CARD_B" "--kk-a=$env:KK_ROOT" "--kk-b=$env:KK_ROOT" "--kk-missing=$env:KK_MISSING"
```

在完整游戏中验证选卡时，先指定另一份空白的 `KK_EVIDENCE`，并将 `PORTABLE_DIR` 指向刚解压的轻量版。先清空环境变量 `KK_WARDROBE_HOME`，这次测试会从游戏内的工具目录选择器开始。测试覆盖 1003 上场、切换到缺少 MOD 的安装、取消换卡、1019 上场和切回 1003。

```powershell
& $env:GODOT --headless --max-fps 120 --path . --script res://game/tests/wardrobe/check-live-card-swap.gd -- --wardrobe-test --kk-select "--portable-dir=$env:PORTABLE_DIR" "--input-a=$env:CARD_A" "--input-b=$env:CARD_B" "--kk-a=$env:KK_ROOT" "--kk-b=$env:KK_ROOT" "--kk-missing=$env:KK_MISSING"
```

自动化检查覆盖卡片归属、逐件绑定、显隐回切、草稿、保存、撤回、换卡和移动。它不能替代逐个动作的穿插检查或人工验收。

## 旧版 1003 采集流程

旧版 `read_card.py`、`desktop.py` 和 `export_studio.py` 仍可单独使用。旧版资源包可继续通过 `--kk-package` 打开。要在开发环境从原卡启动旧流程，可用 `tools\kk_wardrobe\start.cmd --kk-legacy "--kk-root=$env:KK_ROOT"`。只使用指定卡的必要衣物时加 `--card-only`。原有开发工具另有一套依赖，按下文准备后可运行 `python -B -m unittest discover -s tools/kk_wardrobe -p "test_*.py"`。

旧版读卡适配限定为 `UserData/chara/female/LOCAL_Koikatu_F_20261219141207208_UMA 1003_09_h00.png`。程序验证这张卡的内容哈希，读取 44 个原卡身体参数、7 组坐标和 MOD 标识。头部固定为 0.48.0，V028 32 身体为 1.0.0。校服 GUID 与部件编号关联到已核验的 1.0 包。若所需资源不一致，保留上次有效包。任意角色卡和游戏内体型编辑不在这个适配范围内。

旧版首次转换依赖本机 KK 资源以及单独准备的 Unity 采集工具。只克隆源码无法从零生成资源。需要 Python 3.12 或更新版本、`numpy`、`msgpack`、`kkloader`，桌面服装工具另需 Tk。验证使用 Python 3.13 和 Unity 6000.3.10f1。

| 环境变量 | 用途 |
| --- | --- |
| `GODOT` | Windows Godot 可执行文件。启动脚本默认查找项目同级的 Engine 目录 |
| `KK_PYTHON` | 读卡使用的 Python 或 pythonw 完整路径 |
| `KK_ROOT` | KK 安装目录。命令行指定目录优先 |
| `KK_WARDROBE_DATA` | 仓库外的本机绝对目录，默认项目同级的 LocalData |
| `KK_WARDROBE_KIT` | 包含已有 v001 和 v002 采集工程的父目录，默认 LocalData 的上两级 |
| `KK_UNITY_DATA` | 指向 Unity 编辑器的 Editor/Data 目录，内含 dotnet 和 Roslyn |

采集工具按 `bake.py` 的目录约定读取 `tracen_kk_body_wardrobe_0744_v002` 中的 UnityProject、Tools/probe/compile.rsp、ProbePlayer、Input、LocalHeads 和 LocalCache。v001 的 UnityProject 提供编译时依赖。响应文件须匹配本机路径。程序在独立副本上编译和运行，原 KK 安装及采集工程的 DLL 保持不变。

```powershell
python -B tools/kk_wardrobe/read_card.py --kk-root "$env:KK_ROOT" --card-only
python -B tools/kk_wardrobe/convert.py prepare
python -B tools/kk_wardrobe/convert.py seed
python -B tools/kk_wardrobe/desktop.py
python -B tools/kk_wardrobe/read_card.py --kk-root "$env:KK_ROOT"
```

前一条读卡命令只处理指定卡和必要的基础服装。准备扩展衣柜后，桌面工具可选原版编号或本机 zipmod 清单中的衣物，再次读卡合并新件。命令行支持 `list`、`add --stock`、`add --zipmod`、`pack`、`refresh` 和 `rollback`。特定 MOD 的自定义插件行为不会被加载，无法识别的依赖可能导致该批失败。

运行数据分别落在 `KKCard1003`、`KKSlots`、`KK1003`。状态和校验结果可在 `KKCard1003/Status` 查看。读卡先核对缓存，必要时重用已采集的中间件并重新组包。可以传 `--reindex` 重新扫描清单，传 `--rebuild` 重新采集。不要把 LocalData、角色卡、MOD、编译工具、测试截图或本机配置加入 Git。

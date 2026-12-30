# 本地 KK 试衣间

在 Windows x64 上从一张 KK 女性角色卡和对应的原始 zipmod 生成 Godot 换装包。原有入口、地图、角色名单和游戏存档格式保持不变。便携程序只在本机运行。

## 直接使用

首次参加测试请先看[独立验证步骤与压缩包校验值](kk-portable-validation.md)。本仓库只提供源码、测试和说明。完整便携包由发起人私下提供。

1. 选择一个可写目录，完整解压 `KK-Wardrobe-Viewer.zip` 或 `KK-Converter.zip`。两者选其一即可。前者内含 Godot 4.7.2 试衣间，后者只输出资源。
2. 双击 `KK衣柜.exe`。选择存有 zipmod 的本机目录和原卡 PNG。也可选择整个 KK 安装目录，或将目录、原卡拖进窗口。改文件名不影响识别，截图、缩略图和重新导出的 PNG 可能已丢失卡片数据。
3. 点击「转换并试穿」或「开始转换」。生成结果在 `Data/Packages/<编号>/`。迁移结果时保留整个目录，包括 `receipt.json`、`head.json`、`heads/` 和 `slots/`。

两版内含隔离的 CPython 3.13 x64、msgpack、lz4 与本地共用服装库。运行转换不需要系统 Python、KK 主程序、abdata、Unity、旧采集工程、模拟器目录、联网或登录。桌面入口依赖 Windows 的 .NET Framework 4.x。带预览版还需要支持 Vulkan 的显卡驱动。

### 已验证的资源组合

| 角色 | 头部 GUID 与版本 | 身体与额外服装 | 首套校内搭配 |
| --- | --- | --- | --- |
| 1003_09_h00 | `saitou.umapair.collection.1003.28bd5b95513e.native0_48_0` 0.48.0 | `saitou.v028neck.32_df4267729a` 1.0.0 及 `uma_school_s_modpack_kai` 1.0 | 特雷森连衣式校服，原始编号 77302102 |
| 1019_09_h00 | `saitou.umapair.collection.1019.c82161760353.native0_50_0` 0.50.0 | 通用身体随头部包提供 | KK 原版校服外套和红格裙，编号 2、4 |

按卡片内部记录读取搭配，封面仅供识别。头、头发、双眼、身体和 MOD 校服从匹配的本机资源读取。检查 GUID、版本、原包 SHA-256 和表内编号。同版本重新打包也会触发错误。首次适配限定以上头部、身体和已收录的衣物及其配色。暂不覆盖其他头部版本、KKS、坐标卡、饰品、插件专有效果、超限体型和任意 zipmod。不会运行 MOD 里的脚本。

读取 44 项身体参数，用骨架采样曲线变形，保留独立的头部挂点。非参考体型使用插值，复杂联动与肤色可能有偏差。九个衣物槽共用当前角色的一具身体和一套骨架，可单独换件、显隐。连衣装暂时覆盖下装，切回分体恢复原选择。室内鞋和室外鞋二选一。每张卡有 7 套原卡搭配和 1 套 KK 默认校服。

### 操作与存储

- 「更换卡片」可在当前窗口换卡。J 和 Shift+J 循环预设，0 恢复默认校服。鼠标拖动转身，滚轮缩放，双击复位。可以预览站立、步行和跑步。
- 每张卡独立保存搭配，书签按卡片摘要区分。游戏里按 Ctrl+J 暂停并打开试衣间，应用后保留当前位置，Esc 放弃草稿。Tab 可切回原角色，F5 可重载当前已核验的头部。比赛、电脑控制和锁定期间不接管输入。
- `Data/Index` 只保存本机查找提示。每次重核卡片、对应 MOD 和全部包内文件。缓存按卡、MOD、公共库与代码区分。损坏时生成新包，不覆盖旧包。`Data/Status` 保存进度和错误，`Data/last.json` 记录最近选择的路径。试衣间设置与搭配在本机 Godot 用户目录。
- 原始卡和 MOD 只读。不要将 `Data`、个人文件、共用库、截图或构建产物加入 Git。共用库含本机采集的 KK 原版衣物网格、贴图、材质与骨架校准数据。本地测试构建未取得公开分发许可。

## 源码工程接入

在仓库根目录使用现有的 Godot 4.7.2。将 `GODOT` 设为本机可执行文件。将 `KK_WARDROBE_HOME` 设为含 `KK衣柜.exe` 和 `Runtime` 的解压目录，或用 `--kk-tool` 指定。也可在试衣间点击「定位已解压的便携转换器」。打开已转换资源包时可以省略转换器。

```powershell
tools\kk_wardrobe\start.cmd --kk-select "--kk-tool=$env:KK_WARDROBE_HOME"
tools\kk_wardrobe\start.cmd "--kk-root=$env:KK_MODS" "--kk-card=$env:KK_CARD"
tools\kk_wardrobe\start.cmd "--kk-package=$env:KK_PACKAGE"
```

在已解压的便携程序目录中可直接调用命令行。`--mods` 和 `--kk-root` 等效。`--reindex` 忽略路径提示，`--rebuild` 新建资源包，`--audit` 在结果中记录 Python 环境。最后一个 JSON 事件的 `state` 为 `ready` 时，`path` 是资源包路径。

```powershell
.\Runtime\python.exe -I -B -X utf8 -m portable --mods "$env:KK_MODS" --card "$env:KK_CARD" --audit
```

## 维护与构建

`tools/kk_wardrobe/portable/` 负责读卡、定位 MOD、读取 UnityFS 资源、体型处理、GLB 和遮罩生成及缓存。`portable_build/` 负责离线标定、组装 Windows 程序和验收。预览场景按白名单仅引用试衣间、动作控制及主题脚本。运行包不包含 Unity 播放器、校园场景、游戏资源目录、测试卡、zipmod 或预转换的角色 GLB。

源码仓库不附带 `Common/stock.kkd`。可从本机已有便携包取用相同格式的共用库。自行重建时，需要作者的两套原生测量目录、骨架校准记录、两张原卡和校服 MOD。读取这些资料的开发机需要 NumPy、Pillow、msgpack、lz4。普通使用者无需完成这些步骤。

```powershell
$build = 'tools/kk_wardrobe/portable_build'
python -B "$build/make_stock.py" --native-a "$env:NATIVE_A" --native-b "$env:NATIVE_B" --card-a "$env:CARD_A" --card-b "$env:CARD_B" --calibration "$env:SKELETON_CAL" --uniform "$env:UNIFORM_ZIPMOD" --output "$env:STOCK"
```

打包使用安装了 msgpack 1.1.2 和 lz4 4.4.5 的 Windows CPython 3.13 x64 及 .NET Framework 的 csc。选择仓库外的新输出目录。预览版还需对应 Godot 的许可证 JSON，含引擎许可证与第三方声明。

```powershell
$build = 'tools/kk_wardrobe/portable_build'
python -B "$build/package_windows.py" --stock "$env:STOCK" --dest ../KK-Converter --zip ../KK-Converter.zip
python -B "$build/package_windows.py" --stock "$env:STOCK" --viewer "$env:GODOT" --notices "$env:GODOT_NOTICES" --dest ../KK-Wardrobe-Viewer --zip ../KK-Wardrobe-Viewer.zip
```

### 独立验收

仅测读卡结构、MOD 识别、缓存和体型插值时，在仓库根目录运行 `python -B -m unittest discover -s tools/kk_wardrobe -p "test_portable.py"`。这组测试不依赖实际卡片或共用库。

实卡验收也在仓库根目录运行。每张卡分别解压到新目录，只复制对应的原始文件。子进程使用包内 Python、空用户目录和受限的 PATH。检查冷启动、缓存命中、错误的输入、原件未变和损坏后恢复。可另用 `compare_native.py` 对照原生测量数据。

```powershell
$build = 'tools/kk_wardrobe/portable_build'
$files = Get-ChildItem -LiteralPath $env:TEST_MODS -Recurse -Filter '*.zipmod' | Select-Object -ExpandProperty FullName
python -B "$build/clean_checks.py" --zip ../KK-Converter.zip --work ../CleanQA --a "$env:CARD_A" --b "$env:CARD_B" --mods $files
python -B "$build/compare_native.py" --package "$env:KK_PACKAGE" --native "$env:NATIVE_A" --output ../mesh-check.json
```

Godot 检查使用独立测试书签，`KK_EVIDENCE` 必须指向可写测试目录。第一项和换卡项不需要校园，第二项使用原项目已有的校园及导入缓存。更换 `ACTOR` 和 `KK_PACKAGE` 可分别测试 1003 与 1019。图形回看时去掉 `--headless`，在双短横线后加 `--screenshots`。

```powershell
$env:KK_EVIDENCE = (New-Item -ItemType Directory -Force ../WardrobeQA).FullName
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-wardrobe.gd -- --wardrobe-test "--expect-actor=$env:ACTOR" "--kk-package=$env:KK_PACKAGE"
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-wardrobe-runner.gd -- --wardrobe-test "--kk-package=$env:KK_PACKAGE"
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-card-swap.gd -- --wardrobe-test --kk-select "--input-a=$env:CARD_A" "--input-b=$env:CARD_B" "--mods-a=$env:MODS_A" "--mods-b=$env:MODS_B"
```

在完整游戏中验证选卡时，先指定另一份空白的 `KK_EVIDENCE`，并将 `PORTABLE_DIR` 指向刚解压的轻量版。先清空环境变量 `KK_WARDROBE_HOME`，这次测试会从游戏内的工具目录选择器开始。测试覆盖 1003 上场、错误的 MOD 目录、取消换卡、1019 上场和切回 1003。

```powershell
& $env:GODOT --headless --max-fps 120 --path . --script res://game/tests/wardrobe/check-live-card-swap.gd -- --wardrobe-test --kk-select "--portable-dir=$env:PORTABLE_DIR" "--input-a=$env:CARD_A" "--input-b=$env:CARD_B" "--mods-a=$env:MODS_A" "--mods-b=$env:MODS_B"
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

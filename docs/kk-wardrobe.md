# 本地 KK 试衣间

此功能以 Godot 4.7.2 和 Windows 为验证环境。原游戏的入口、角色名单、存档格式和地图保持原样。试衣间可以独立运行，也可以在原游戏的自由探索模式中打开。

## 使用

- **已转换的资源包**用 `tools\kk_wardrobe\start.cmd "--kk-package=<资源包绝对目录>"` 打开。目录中应有 `receipt.json`、`head.json`、`heads/` 和 `slots/`。此路径只需 Godot 和这个包，无需启动 Python、KK 或 Unity。
- **从原卡开始**用 `tools\kk_wardrobe\start.cmd --kk-select` 选择包含 `abdata`、`mods` 和 `UserData` 的 KK 根目录。也可传 `"--kk-root=<目录>"`。首次成功会在当前用户的 Godot 配置目录记住路径。只读卡时可取消「合并本机已转换的额外衣物」。
- **在游戏内**按 Ctrl+J 暂停并打开试衣间。应用后保留位置，再次打开可编辑当前搭配。Esc 放弃草稿并返回，Tab 可选回原游戏角色。比赛、电脑控制和移动锁定期间不接管输入。
- **操作**用 J 或 Shift+J 切换预设，0 恢复 KK 默认校服。进入试衣间时，首次读卡会选中原卡的校内学生服。拖动转身，滚轮局部放大，双击复位。站立、步行、跑步复用本仓库的动作控制器。F5 在游戏内重载同一份通过校验的头部。
- **保存**只维护一份本机搭配。点「试穿已保存」读回。切换资源包后，缺少对应部件的旧记录不会自动套用。

## 独立导出

在仓库根目录运行以下命令。目标须是仓库外的新目录。

```powershell
python -B tools/kk_wardrobe/export_studio.py ../Studio
```

导出程序按固定清单复制换装代码、原版动作与主题所需的八个文件，以及不依赖场景的测试。生成的 `project.godot` 从试衣间启动。它不复制游戏资源、校园场景、联网服务、运行缓存、Git 历史或安装目录。若只使用现成资源包，直接用 Godot 打开生成的项目即可。

## 读卡和转换

读卡适配目前限定为 `UserData/chara/female/LOCAL_Koikatu_F_20261219141207208_UMA 1003_09_h00.png`。程序验证这张卡的内容哈希，读取 44 个原卡身体参数、7 组坐标和 MOD 标识。头部固定为 0.48.0，V028 32 身体为 1.0.0。校服 GUID 与部件编号关联到已核验的 1.0 包。若所需资源不一致，保留上次有效包。任意角色卡和游戏内体型编辑不在这个适配范围内。

首次转换依赖本机 KK 资源以及单独准备的 Unity 采集工具。只克隆源码无法从零生成资源。需要 Python 3.12 或更新版本、`numpy`、`msgpack`、`kkloader`，桌面服装工具另需 Tk。验证使用 Python 3.13 和 Unity 6000.3.10f1。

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

## 行为与验证

九个槽位共用一具身体和一套骨架。每个槽位分别保存选件和显隐。连衣装暂时覆盖下装，室内鞋和室外鞋互斥。隐藏外衣时保留运动打底。按原卡读取 7 套搭配，另有 KK 默认校服。扩展衣柜数量取决于本机转换结果。头部通过 `cf_s_head` 骨骼挂点独立装配，读卡模式校验所选头部哈希。换装前先校验新件和遮罩，失败时保留原搭配。

在仓库根目录用已有资源包运行回归。两个 Godot 脚本都会使用单独测试书签。第二个脚本需要原仓库已有的校园及其 Godot 导入缓存。

```powershell
python -B -m unittest discover -s tools/kk_wardrobe -p "test_*.py"
$env:KK_EVIDENCE = (New-Item -ItemType Directory -Force ../WardrobeQA).FullName
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-wardrobe.gd -- --wardrobe-test "--kk-package=$env:KK_PACKAGE"
& $env:GODOT --headless --path . --script res://game/tests/wardrobe/check-wardrobe-runner.gd -- --wardrobe-test "--kk-package=$env:KK_PACKAGE"
```

其中 `KK_PACKAGE` 指向单个已转换的资源包目录。图形回看时去掉 `--headless` 并在双短横线后加 `--screenshots`。测试核对原卡搭配、逐件绑定、显隐回切、试穿草稿、保存与撤回、角色切换和移动。自动化检查无法覆盖每件衣服在所有动作中的穿插或视觉效果。

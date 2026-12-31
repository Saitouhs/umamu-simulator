# KK 角色卡、换装和本地角色绑定

Windows x64 下，选择本机 Koikatu 根目录和原始角色卡 PNG，即可按卡内的搭配、体型和本机资源生成 Godot 角色。运行时按角色身份与卡内容分别管理，原角色的运动逻辑、比赛能力、菜单名称和游戏存档格式保持不变。

## 在校园给角色换卡

1. 准备匹配本分支的便携转换器，完整解压到 KK 目录和源码仓库之外的可写位置。预览版也可以充当转换器。开发者可按下文从源码构建。
2. 在校园自由活动时按 **Ctrl+K**，或按 **Tab** 再点「角色与 NPC」。可按名称搜索，筛选可选角色、校园 NPC、比赛对手或已绑定的对象。
3. 选中目标后点「选择 KK 角色卡」。如未自动找到工具，定位到含 `Runtime` 的解压目录。选择含 `abdata` 的 KK 根目录，再选择原始男卡或女卡 PNG。首次自动建库。
4. 在试衣间核对人物和搭配，点击「确认绑定」。「资源来源」会列出本次转换使用的头部、身体、MOD 标识、版本及近似项，可以选中复制。MOD 清单没填版本号时显示「未标注版本」，记录仍保留 GUID、原始版本字段和文件摘要。清单中按 **Esc** 返回换装，换装页按 **Esc** 放弃本次试穿。已绑定的对象可再次打开试衣间换卡或调整搭配。
5. 使用「切换操控」或 Tab 选择可用角色。解除绑定和移除本地角色要点两次确认。原卡、MOD 和转换包保留在原处。

| 对象 | 绑定的作用 |
| --- | --- |
| 默认玩家 | 替换默认模型，保留其他可选角色。 |
| 原有可选角色 | 保留原身份与能力。角色档案有记录但缺少可选 GLB 时，绑定后可直接选择。 |
| 新增角色 | 创建有独立标识的本地可选角色。删除时一并移除该角色的校园及比赛覆盖项。 |
| 校园 NPC | 独立指定后优先使用该卡。解除后恢复对应角色的外观。远处 NPC 在下一次进入加载范围时更新。 |
| 新增 NPC | 新建校园访客，仅出现在校园居民中。 |
| 比赛对手 | 给指定参赛者或学院选手的比赛身份单独选卡。出现时使用该外观，保留跑法和能力。 |

没有单独覆盖的同名 NPC 和比赛选手可继承角色外观。每个实例独立持有骨架和服装状态，同一张卡可绑定多个对象。角色卡上的姓名只用于显示。卡片同名、改名或两边鞋子使用相同物品编号，都不会把角色绑定合并。比赛和输入锁定期间不能打开管理菜单。绑定只保存在本机。

## 独立试衣间和服装

在解压目录双击 `KK衣柜.exe`。轻量版生成资源目录，带预览版可直接试穿。预览版不含校园或比赛。两版均包含隔离的 CPython 3.13 x64、msgpack 和 lz4。无需系统 Python、Unity、运行中的 KK、预建库或联网。

首次读卡先显示原卡保存时的当前穿着。原卡的其他搭配仍列在预设菜单里，标有「按需」。选中后才核对该套的 MOD 并转换缺少的部件。已加载的服装可在九个槽中自由组合。每次补齐搭配都保留可还原的初始造型，确认前不会替换场内角色。

- **Ctrl+J** 在游戏中临时试穿。需要跨启动保存角色绑定时使用 **Ctrl+K**。
- **J / Shift+J** 切换下一套或上一套，**0** 恢复 KK 默认校服，**F5** 重载已校验的头部。
- 同次试穿回切已有搭配时直接使用本地部件。缺少另一套衣服所需的 MOD 不会阻止首次打开。选到该套时会显示缺件和版本，返回可继续试穿。选择返回后，已启动的转换可能还在后台完成，结果只写到本地缓存。
- 默认校服保留原卡当前搭配中可识别的配件发型和发饰，沿用原网格、颜色和挂点。识别依据包括实际挂点、原生头发有无网格和发饰插件记录。缺少原生头发且当前搭配找不到发型时，选择默认校服可能触发一次含发饰搭配的补充转换。只取同一套，避免叠加多套假发。非标准挂点仍可能漏选，空白头部的其他 MOD 头饰也可能一并保留。按 **J** 可核对原卡搭配。
- 试衣间用拖动、滚轮、双击控制旋转、缩放和复位。可预览站立、步行和跑步。
- 上衣、下装、内搭上下装、手套、连裤袜、袜子、室内鞋、室外鞋九个槽位可以分别选择和显隐。连衣装临时覆盖下装，换回分体可恢复。两种鞋二选一。隐藏外衣时保留运动打底。
- 初始搭配按原卡选中的坐标和穿着状态加载。独立试衣间的书签按卡片摘要保存，角色绑定另存一份搭配。更换原卡前可返回试衣间取消。

## 资源与限制

- 输入是原始 Koikatu 角色卡。封面只用于识别，普通 PNG、截图、KKS 和单独的服装卡没有所需的 KK 数据布局。支持男卡和女卡、1 至 32 套搭配，每套最多解析 256 个饰品槽。原生卡可无 `KKEx` 或 MOD。
- 自动从所选 KK 的原版清单、预设、`oo_base` 和形变曲线建立本地库。默认衣柜的常用衣物与原卡引用的物品分开，其他部件按当前卡从原版清单或 zipmod 读取。
- 默认只查找该安装的 `mods` 及其子目录。按 Sideloader 的 GUID、类别、原始编号、搭配、具体槽位和可用版本定位资源。卡内声明版本时要求一致，未声明时优先尝试能提供所需编号的较新版本。只在来源唯一时自动补充其他包提供的共享资源。每个被使用的包都计算完整的 SHA-256，用于缓存和复核。便携解释器在 Windows 上优先使用系统的 SHA-256 接口，不可用时回退到 Python 标准库。改名不影响匹配，同版本重新压包会触发新转换。
- 一些 MOD 的贴图栏误填 `chara/thumb.unity3d`。工具优先使用该 MOD 自带的贴图，否则在本件预制体中找同名贴图。服装清单的贴图名失效时，可回退到该渲染器的内嵌材质并提示。其他包的同名缩略图不会成为材质依赖，真实共享文件有多个来源时仍会报错。
- Unity 贴图和独立 PNG 的最长边可达 8192，总像素数最多 4096 × 4096，单份贴图数据最多 96 MiB。超过 4096 的长边会触发一次两边各减半的采样，保留原方向、透明度和色彩空间。例如 2048 × 6144 按 1024 × 3072 参与合成。转换提示会列出来源及尺寸，超过预算的纹理会报错。
- 若旧编号已经迁移，先找原包的原编号。找不到时，按本机清单中明确给出的同类别编号迁移或整包迁移（`MigrateAll`）解析。要求特定版本的引用不会改用其他包。转换记录同时保留原字段、迁移规则的来源和实际供应包。Godot 载入头部时按迁移后的供应包校验，原卡的引用保持不变。迁移冲突、循环及只声明移除的规则不会被用来猜测资源。
- 旧卡有时在原版和 MOD 中都找不到身份标记。对于原版清单以外、没有 GUID 的稳定编号，工具按需检索该安装中的物品清单。只有一个包提供相同类别和编号时使用它，并提示这种推断。多个包同时匹配会列出候选包。可在 KK 中重新选定并另存带 Sideloader 信息的副本。已有原卡不变。
- 同一搭配的多个饰品槽使用相同类别和编号时，可从明确标注且来源唯一的槽补回遗漏的 MOD 引用。每槽保留原本的颜色、挂点和变换。原版编号、来源冲突及临时编号不进行此补全。
- 转换完成前会对照变形后眼白和虹膜的表面深度。只在重合足够且虹膜明显被眼白遮住时校正深度，记录在 `iris_depth_m`。该步骤无法补出缺失的眼部网格或贴图。
- 未安装、版本不符、清单缺项或冲突会列出原因和对应 GUID。缺少已声明的 MOD 时不使用另一套安装或旧包替代。仅写入临时编号且没有 GUID 的旧卡，个别妆容、饰品或图案可能略过，转换提示和 `receipt.json` 记录近似项。缺少必要资源时请安装对应 MOD 或在 KK 中核对后另存。
- 读取 44 项身体参数和原版头部的 52 项脸部参数。自带成品头的 MOD 保留其预制体。读取原卡的头发、肤色、眼睛、衣物、常见饰品、MoreAccessories 和部分 KSOX 贴图。头部通过 `head.json` 独立挂接。只读解析资源，绝不执行 MOD 脚本。
- 支持部分常用扩展的静态外观数据。ABMX 在原版曲线之后按骨名应用缩放、长度、位置及旋转。骨骼轴缩放为零时，几何保持收缩，只对法线保留有效方向。不同搭配的身体骨骼修正以卡片当前搭配为准，身体和衣物共用它。KSOX 处理常见皮肤、眉眼覆盖层。KCOX 的 PNG 叠加层、替换图及身体、内衫遮罩按各套搭配读取。MaterialEditor 按对象、搭配、槽和材质名匹配支持的主贴图。部分发饰跟随发色和发长。
- 这些插件的脚本、运行期动画、材质参数和物理效果不会在 Godot 运行。转换记录中的 `info.extensions` 列出匹配的修正数量和未命中的 ABMX 骨骼。试衣间可悬停查看转换提示。成功读卡只说明对应资源通过检查且能够加载，外观仍需单独核对。
- 支持常见 KK Unity 5.6 预制体、Unity 2017.4 的独立贴图包，以及 zipmod 的独立 PNG。没有完整复刻 KK 的镜头、光照、动态骨骼、所有表情、半脱衣状态、全部材质插件或任意自定义网格格式。个别服装会有穿插，部分动态挂点按绑定姿势或下垂近似。显卡不支持 D3D11 时可用 Windows WARP。
- 绑定可以重复使用已转换的包。更改原卡或 MOD 后，在对应绑定中重新读卡。仅修改本机资源不会在游戏启动时强制覆盖已确认的搭配。如果原 PNG 已被替换或移动，绑定列表会隐藏旧记录的缩略图并提示重新选卡。

## 缓存和本地记录

| 目录或文件 | 用途 |
| --- | --- |
| `Data/Libraries/kk-<id>/` | 按安装隔离的 `wardrobe.kkdb` 和 `index.json`。首次自动建立。 |
| `Data/Index` | 本机 MOD 清单提示和包索引。命中时仍核对原卡、已用 MOD 摘要、原版资源标识和输出文件。 |
| `Data/Packages/<id>/` | 独立角色包，迁移时需完整保留 `receipt.json`、`head.json`、`heads/` 和 `slots/`。 |
| `Data/Status`、`Data/last.json` | 转换进度、错误及桌面工具最近使用的路径。 |
| `user://kk-cast-v1.json` | 模拟器的本地角色和 NPC 绑定。原始路径供再次选卡使用，包被移动时须恢复路径或重新绑定。 |
| `user://kk-wardrobe-source.json` | Godot 最近一次成功读卡的来源和工具目录。 |

#### 再次打开同一张卡

更新转换器后，首次正常读卡会生成与当前代码匹配的新包。已有的离线包和绑定仍保留。

正常读卡时，Godot 用本机工具目录、KK 根目录和卡片路径查找上次成功的按需包。工具代码、快照指针、回执摘要和包内文件通过本地检查后，界面显示「缓存预览」。可以转动角色、调整已加载的服装和试穿现成的预设。此时的画面来自上次转换，后台仍在核对当前 PNG、原版资源和所用 MOD 的版本、清单及整包 SHA-256。

核对一致后，试穿草稿和视角保留，保存、绑定、换卡及补套操作开放。原卡或所用资源变化时，旧预览撤下，重新载入有效版本。失败时显示原因，已有角色和绑定保留原状。关闭程序不会自动确认绑定。需要脱机使用时，仍可显式选择「打开上次缓存」。

#### 首次索引与中断恢复

第一次需要 MOD 时才扫描对应目录。变动包达到 512 个时，先用两路读取 128 个清单。若耗时达到 0.25 秒，再用四路读取下一批。第二批耗时缩短超过 15%才对其余文件沿用四路。需要校验的 MOD 达到三个时，最多同时校验三个不同 GUID，同一 GUID 的版本筛选和回退顺序保持不变。

清单和旧卡编号查询按批保留进度，文件为 `Data/Index/mods-*.resume`。中断后用相同工具和目录正常读卡即可续建。程序会重新枚举目录，重读新增、改名和变动的包，忽略移除的文件及损坏或未写完的记录。选中的 MOD 仍须重查并计算整包摘要。索引成功写入后，进度文件会被移除。未完成的原版建库和单张卡的绘制仍须重新执行。

`--reindex` 会主动放弃旧索引提示和已有断点，适合替换文件后保留全部时间、大小及文件标识的情况。日常续建请省略它。完成事件的 `mod_index` 包含目录文件数 `found`、匹配断点的数量 `resumed`、需重新读清单的数量 `scanned`、新增反查的清单数量 `lists` 和最后一轮扫描采用的并发数 `readers`。`manifest_seconds` 统计目录枚举、读取变动清单和写入断点的用时，不含最终汇总文件写入、旧编号反查和所用包的完整摘要。纯原版卡无需扫描时这些值可以为零。

转换器在开始绘制前核对本次要生成的身体、头发、衣物和饰品编号及必需的模型包。缺少来源或存在多个候选时，会标出搭配和对应槽位。可选材质、嵌入贴图、网格格式与挂点仍在读取实际内容时验证。单次任务内优先保留重复引用的资源包和预制体目录，内存紧张时先释放可重新解压的数据页。不同任务不会共用原始 MOD 句柄。

Windows 独立试衣间沿用桌面启动器发起的同一个转换任务。复核缓存时，转换器通过 `Data/Status` 里含任务编号和进程号的临时文件标记自己还在运行。Windows 在进程结束时自动移除该文件。若无法创建标记，启动器等复核完成后再打开试衣间。

性能排查时，`seconds` 记录转换器耗时，`preview_seconds` 仅记录子进程发出本地预览通知前的耗时。Godot 日志里的 `panel_ms` 从启动请求算到预览面板装配，`verified_ms` 记录界面收到完成结果并就绪的时间。实际第一帧还要计入绘制时间。

#### 搭配和存储

按需包记录已就绪的原卡搭配编号。再次选同一张卡会优先复用通过校验的最近衣柜。补充转换复用已有网格和贴图，出现新骨骼时扩展共用骨架。同名衣物骨骼的父级或初始姿势不一致时分别绑定。未改动的相同贴图在本次合成时只编码一次，大图使用快速无损 PNG 压缩，缓存可能稍大。每次扩展都会发布独立完整的目录，供先前的角色绑定和离线试穿继续使用。逐套打开七套时，旧包和新包会各自保存用到的部件。磁盘占用和累计等待时间可能超过一次完整导出。需要一次离线带走全部搭配时，可用下文的完整导出命令。

离线打开已有包能使用已转换部分。补齐其他搭配还需要原始卡、原安装、匹配的转换器和该包所属的 `Data/Index`。更新工具、原卡或已用资源后若提示不匹配，请用新版工具重新读卡。请勿只移动绑定中的单个文件。

`Data` 含个人路径和本机游戏资源，不要纳入源码或发布包。Windows 可批量读取文件标识和时间，文件系统不支持时退回逐文件读取。首次或大批量变更时以两个线程分批读取清单，按目录顺序处理结果。索引依据文件大小、修改和创建时间、文件标识判断是否重读清单。按需包的查询索引缺失或损坏时，如果独立的包记录、资源和原始依赖仍能通过校验，重新读卡会修复索引。实际文件损坏时另建新包，保留原目录。程序不读取旧的 `stock.kkd`。

### 从旧版本更新

更新分支后重新构建转换器，解压到新目录，在选择卡片时指定新版工具。已有角色包不会被覆盖。旧版完整包可以继续试穿。要使用按需加载、重复饰品和眼睛修复，请重新读取原始 PNG，核对当前穿着和 **0** 默认校服后再确认绑定。无需删除旧缓存、书签或存档。

## 源码接入和构建

仓库根目录使用已有 Godot 4.7.2 工程。将 `GODOT` 设为 Godot 可执行文件，将 `KK_WARDROBE_HOME` 指向含 `Runtime` 的便携目录。也可传 `--kk-tool` 或使用界面上的定位按钮。

```powershell
& $env:GODOT --path . res://game/campus/campus-walk.tscn -- "--kk-tool=$env:KK_WARDROBE_HOME"
tools\kk_wardrobe\start.cmd --kk-select "--kk-tool=$env:KK_WARDROBE_HOME"
tools\kk_wardrobe\start.cmd "--kk-package=$env:KK_PACKAGE"
```

游戏和桌面启动器传入 `--current`。单独调用 Python 命令行时默认完整导出，方便离线迁移和验证。按需模式首次返回的 `loaded` 只包含原卡当前穿着的编号。后续调用沿用同一安装、卡片和 Data 目录，将上次返回的 16 位 `id` 用作 `--extend`。命令行 `--coordinate` 从 0 起算，Godot 菜单的第 0 项另指默认校服。补套申请不能同时使用 `--rebuild` 或 `--reindex`。

```powershell
$common = @('-I','-B','-X','utf8','-m','portable','--kk-root',$env:KK_ROOT,'--card',$env:KK_CARD,'--current')
$first = & .\Runtime\python.exe @common | Select-Object -Last 1 | ConvertFrom-Json
if ($first.state -eq 'ready' -and $first.coordinates -gt 1) {
    $next = ($first.loaded[0] + 1) % $first.coordinates
    & .\Runtime\python.exe @common --extend $first.id --coordinate $next
}
```

在便携目录使用命令行时，`--index-only` 仅处理 KK 原版库，`--rebuild` 忽略已有角色包，`--mods` 可显式指定独立 MOD 目录。普通用户可省略 `--mods`。失败时退出码 2 表示输入或依赖问题，`missing_mods` 的 `missing` 列表给出具体原因。使用进度 JSON 的第三方界面只能把 `working.preview` 当作临时预览。收到 `superseded` 或错误应撤下旧预览，仅在同一任务返回 `state=ready` 且包标识及摘要匹配后允许绑定。

```powershell
.\Runtime\python.exe -I -B -X utf8 -m portable --kk-root "$env:KK_ROOT" --index-only
.\Runtime\python.exe -I -B -X utf8 -m portable --kk-root "$env:KK_ROOT" --card "$env:KK_CARD" --audit
```

源码在 `tools/kk_wardrobe/portable/`。直接运行时从 `tools/kk_wardrobe` 目录执行 `python -B -X utf8 -m portable` 并附上上述参数和仓库外的 `--data` 目录。Windows x64 打包需要 CPython 3.13、msgpack 1.1.2、lz4 4.4.5 及 .NET Framework 的 csc。可用完整 CPython 3.13 创建的 venv 构建。解释器、标准库和 DLL 从该环境的基础安装读取，两个第三方包取自当前环境。预览版还需 Godot 可执行文件及对应的引擎和第三方许可证 JSON。输出目标必须是仓库外的新目录。构建阶段无需任何 KK 文件。打包脚本会用刚生成的隔离解释器实际运行 `-m portable --help`，启动失败时不会生成发行 ZIP。

```powershell
$build = 'tools/kk_wardrobe/portable_build'
python -B "$build/package_windows.py" --dest ../KK-Converter --zip ../KK-Converter.zip
python -B "$build/package_windows.py" --viewer "$env:GODOT" --notices "$env:GODOT_NOTICES" --dest ../KK-Wardrobe-Viewer --zip ../KK-Wardrobe-Viewer.zip
```

### 验收

单元测试使用合成数据。通用版的构建和以下单测均只需 `msgpack==1.1.2` 和 `lz4==4.4.5` 两个第三方 Python 包。实际运行文末旧版采集读卡器时才需额外安装 `kkloader`。解压测试用新的工作目录和隔离用户配置，按原卡摘要、清单、九个槽、体型、头部、缓存和输出文件检查。可指定任意数量的本机原卡。只有独立的旧版回归夹具和原生几何对照工具使用固定参考样本。

```powershell
python -B -m unittest discover -s tools/kk_wardrobe -p "test*.py"
python -B "$build/verify_cards.py" --zip ../KK-Converter.zip --work ../CleanQA --kk-root "$env:KK_ROOT" --cards "$env:CARD_A" "$env:CARD_B"
python -B "$build/verify_cards.py" --zip ../KK-Converter.zip --work ../OtherQA --kk-root "$env:KK_OTHER" --cards "$env:STOCK_CARD" --expect-missing "$env:MOD_CARD"
```

首次导入后，`game/tests/wardrobe/` 下的测试脚本应已配有同名 `.gd.uid` 文件。Godot 生成的 `.godot/` 目录只保留在本机。

窗口回归需要同时检查测试断言、引擎日志和进程退出码。按需测试结束时先释放临时角色，等待绘制完成后再退出。

Godot 的测试参数须放在 `--` 后面。每个独立场景使用新的、可写的 `KK_EVIDENCE` 目录。下例第一项在完整导出包上核对全部搭配和各槽显隐。第二项使用有两套以上搭配的卡和单独的测试转换器，检查首套、补套、回切、快捷键、书签和 NPC 绑定恢复。第三项使用还有未转换搭配的按需包，检查缓存预览、确认、取消和失效后的恢复。末项实际通过菜单信号调用便携工具，三张原卡摘要必须不同。校园测试需要原项目的导入缓存。

```powershell
$tests = 'res://game/tests/wardrobe'
& $env:GODOT --headless --path . --script "$tests/check-general-card.gd" -- --wardrobe-test "--kk-package=$env:KK_PACKAGE" "--expected-card=$env:KK_CARD"
& $env:GODOT --headless --path . --script "$tests/check-on-demand.gd" -- --wardrobe-test --rebuild "--kk-root=$env:KK_ROOT" "--kk-tool=$env:KK_WARDROBE_HOME" "--kk-card=$env:KK_CARD"
& $env:GODOT --headless --path . --script "$tests/check-cache-preview.gd" -- --wardrobe-test "--kk-package=$env:KK_CURRENT_PACKAGE"
$options = @('--wardrobe-test','--live-convert',"--kk-tool=$env:KK_WARDROBE_HOME","--kk-root=$env:KK_ROOT","--card0=$env:CARD_A","--card1=$env:CARD_B","--card2=$env:CARD_C")
& $env:GODOT --headless --path . --script "$tests/check-bindings.gd" -- @options
& $env:GODOT --headless --path . --script "$tests/check-bindings.gd" -- @options --resume-test
```

`--resume-test` 仅在同一测试目录首次绑定完成后运行，重开并检验解绑。再换一个全新目录，用相同参数运行 `check-role-bindings.gd` 核对原角色、校园 NPC 和比赛对手的独立外观。图形模式去掉 `--headless` 并在用户参数后加 `--screenshots`。三人合照的站位和相机只在测试期间临时调整。

单张卡的解压验证、菜单实时转换默认各等 900 秒。大型 MOD 库的首次读取可能更慢，可给 `verify_cards.py` 加 `--timeout 1800`，给 Godot 菜单测试的用户参数加 `--kk-timeout=1800`。使用已知由两件配件构成发型的卡时，可给 `check-general-card.gd` 加 `--expect-hair-parts=2`，检查校服预设的发型件数、来源搭配和可见网格。原生发型且没有发饰时可传 0。

测试缺件恢复时，选择一张当前搭配能加载、另一套缺 MOD 的卡。`check-on-demand.gd` 会选择第一个非当前的原卡预设。传入 `--expect-missing=<该套缺少的 GUID>`，检查提示、原搭配不变和返回后继续操作。使用专门的测试安装或测试卡，无需移动日常安装中的文件。

在不同的空测试目录可运行下列补充场景。三份本地资源包应分别来自三张不同的原卡。

| 测试脚本 | `--wardrobe-test` 之后的参数和检查 |
| --- | --- |
| `check-roster-bindings.gd` | `--package0=… --package1=… --package2=…`。对每个内置档案分别生成可控、校园、比赛三种实例，比较身份、卡片和能力。 |
| `check-cast-storage.gd` | `--package0=…`。测试外部修改、损坏、回滚和移除。只在新的隔离测试配置运行。 |
| `check-installed-bindings.gd` | `--role=res://art/characters/<模型名>.glb --card0=… --package0=…`。需要已导入的原有 GLB，解绑后核对原始路径、模型及文件摘要。 |

## 旧版 1003 采集流程

旧版 `read_card.py`、`desktop.py` 和 `export_studio.py` 仍可单独使用。旧版资源包可继续通过 `--kk-package` 打开。旧版采集只供独立开发工具使用，通用试衣间直接打开其完整输出包。只使用指定卡的必要衣物时加 `--card-only`。原有开发工具另有一套依赖，按下文准备后可运行 `python -B -m unittest discover -s tools/kk_wardrobe -p "test_*.py"`。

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

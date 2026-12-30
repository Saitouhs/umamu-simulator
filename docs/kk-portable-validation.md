# KK 换装独立验证

这份说明适用于 Windows x64 的 `feature/kk-portable` 分支，转换与试衣间代码版本为 [`f76ab71`](https://github.com/Saitouhs/umamu-simulator/commit/f76ab71070a67a82ac4cdf6ae469e2791c74f019)。本轮先验证选卡、换装、缓存和游戏内切换。1019 红格裙在部分抬腿动作中有已知穿插，请将其他画面问题单独记录。

## 只想直接试穿

向测试发起人私下取得 **`KK-Wardrobe-Viewer.zip`**。它已经包含 Python、共用服装库和 Godot 试衣间。只需 Windows 自带的 .NET Framework 4.x 桌面组件，以及支持 Vulkan 的显卡驱动。无需克隆仓库、安装 Python 或启动 KK、Unity。

GitHub 的 **Code → Download ZIP** 只提供源码。仓库未包含 `Common/stock.kkd`、运行环境、角色卡和 MOD。上游游戏的公开发行版也不包含此分支的换装功能。

| 要验证的内容 | 私下取得的文件 | SHA-256 |
| --- | --- | --- |
| 转换和 3D 试衣间 | `KK-Wardrobe-Viewer.zip`，89.88 MiB | `ad63a15b88ae1123b4be86c26a6d59e559d65c1a47235fcfa996301cda671083` |
| 只转换，或接入已安装的 Godot 工程 | `KK-Converter.zip`，7.87 MiB | `8875e439b46ea5ebf6075040d01515ed9650fd809ee5762f67c4d99b5bb7fa93` |

两个包任选一个。可在下载目录打开 PowerShell，用 `Get-FileHash -Algorithm SHA256 -LiteralPath .\KK-Wardrobe-Viewer.zip` 核对文件。轻量版替换为对应文件名。

1. 完整解压到一个新的可写目录。不要从压缩包内直接启动，也不要复制别人已有的 `Data` 目录。
2. 准备原始 KK 角色卡 PNG 和对应的原始 zipmod。只需要其中一套也可以测试。完整 [MOD 标识和版本表](kk-wardrobe.md#已验证的资源组合) 可用来排查缺件。
3. 打开 `KK衣柜.exe`，指定存放 zipmod 的文件夹或 KK 安装根目录，再选角色卡。文件名可以改。截图和经过社交软件重新压缩的 PNG 不能代替原卡。
4. 点「转换并试穿」。轻量版点「开始转换」，成功后点「打开资源目录」，应该能看到 `receipt.json`、`head.json`、`heads` 和 `slots`。
5. 用相同输入再转换一次，观察是否提示已加载缓存。只测轻量版时，到这里即可反馈。

## 预期结果

| 角色 | 所需原始 zipmod | 首次打开的校内搭配 | 衣柜 |
| --- | --- | --- | --- |
| 1003_09_h00 | 0.48.0 头部、V028 32 身体 1.0.0、JohnDoe 校服 1.0 | 紫白色特雷森连衣校服 | 17 件 |
| 1019_09_h00 | 0.50.0 头部包，内含通用身体 | 蓝外套和红格裙，依据卡内记录，可能与封面不同 | 16 件 |

- 确认有 7 套原卡搭配和 1 套默认校服。按 J 和 Shift+J 前后切换，按 0 回到默认校服。
- 试一下袜子显隐和室内外鞋切换。连衣装会接管下装，换回分体上衣后下装应恢复。
- 点「保存搭配」，切换预设，再点「试穿已保存」。有两张卡时检查切换回来能否找回各自的搭配。
- 如要验证缺件提示，另建一个空文件夹，用它作为 MOD 目录重试。应提示缺少的组件，选回原目录后应可继续使用。无须更改或删除原始 MOD。

## 要在模拟器内验证

在已安装 Git LFS 和 Godot 4.7.2 的机器上拉取这个分支。使用已解压的任一便携包。安装步骤仅供完整游戏联调使用。

```powershell
git clone --branch feature/kk-portable --single-branch https://github.com/Saitouhs/umamu-simulator.git umamu-kk-test
Set-Location umamu-kk-test
git lfs pull
```

用 Godot 打开 `project.godot`，完成导入后进入自由探索。按 Ctrl+J，在需要时点击「定位已解压的便携转换器」，选择包含 `Runtime` 和 `Common` 的那一级目录。选卡并应用后确认可以移动。再次按 Ctrl+J 更换卡片，分别验证取消与应用。只有原版替身的全新工程也能验证换装。

## 反馈模板

请仅反馈测试结果，避免公开角色卡、MOD、缓存、完整日志或含用户名的路径。可以复制下面几行，将未测项目标为「未测」。

```text
Windows 版本、显卡、使用的压缩包
角色编号和 MOD 版本
首次转换、再次命中缓存
校内搭配、换装和显隐
保存、换卡后恢复
游戏内应用、取消和移动
失败步骤和提示文字（请隐去个人路径）
```

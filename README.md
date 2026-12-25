# X 视频下载器

**GodLin** · macOS 和 Windows 桌面版 · [非商业许可](LICENSE)

一条推文里有四个视频，只想保存第二个？粘贴末尾带 `/video/2` 的链接，勾选「仅下载链接指定的第 2 个视频」。取消勾选就能下载这条推文里的所有可用视频。

## 下载 v1.1.0

| 系统 | 安装包 | 安装方式 |
| --- | --- | --- |
| Apple 芯片 Mac（arm64） | [下载 macOS 磁盘映像](https://github.com/juechangli/x-download/releases/download/v1.1.0/x-download-v1.1.0-macOS-arm64.dmg) | 打开 DMG，把 X视频下载器.app 拖到 Applications |
| Windows x64 | [下载 Windows 安装程序](https://github.com/juechangli/x-download/releases/download/v1.1.0/x-download-v1.1.0-Windows-x64-Setup.exe) | 运行 EXE，按向导安装后从开始菜单打开 |

[版本说明](https://github.com/juechangli/x-download/releases/tag/v1.1.0) · [SHA-256 校验值](https://github.com/juechangli/x-download/releases/download/v1.1.0/SHA256SUMS.txt)

安装包内置基础下载所需的 Python 环境。Mac 应用使用本地临时签名，未经 Apple Developer ID 签名和公证。Windows 安装包未签名。系统可能提示风险或阻止启动。Intel Mac 或无法使用安装包的用户可[从源码运行](#从源码运行)。

**使用本地视频工具前**，请安装 FFmpeg 和 ffprobe。完整水印筛查还需要单独配置检测环境和模型。详见 [Mac 配置](VIDEO_TOOLS.md#配置-macos-版) 和 [Windows 配置](VIDEO_TOOLS.md#配置-windows-版)。

![v1.1.0 桌面界面，含推文链接、保存位置、下载后检测和本地视频工具](docs/desktop.png)

## 使用方法

1. 粘贴一条或多条公开的 X 或 Twitter 推文链接，每行一条。批量模式会合并重复的推文编号。
2. 选择保存目录，点击「开始下载」。程序优先选择像素数最高的可用 MP4，分辨率相同时优先选高码率。
3. 在「下载历史」中查看记录，或一键重试失败项。再次下载时，程序会跳过本地仍然有效的视频文件。

### v1.1.0 新增本地视频工具

| 想做什么 | 如何操作 |
| --- | --- |
| 检查刚下载的视频 | 勾选「下载后检测水印」，本批下载完成后自动检查新文件，重试成功的视频也会检查 |
| 检查电脑上已有的视频 | 点击「检测本地视频」，支持多选，无需粘贴链接 |
| 更细致地检查画面 | 默认最多抽查 24 帧，勾选「逐帧检测」检查全部可解码画面，耗时较长 |
| 清理封装标签 | 点击「导出清理副本」，或勾选「下载后另存清理副本」。副本使用随机文件名，保留原片 |

检测报告保存在输出目录下的 `检测报告` 文件夹，包含原始文件名。配置完整后，工具在本机检查 C2PA 凭证、VideoSeal 画面信号和 AudioSeal 音轨信号。缺少依赖时会提示未完成的项目。筛查结果无法确认生成模型，未检出也不能证明视频为实拍。

清理功能通过重新封装去掉 X-Qaptuur 等标签，并校验音视频流是否一致。清理可能丢弃内嵌来源凭证，仍会保留画面和音频中的水印、内容指纹及编码流内部信息。请保留原始文件，遵守署名和 AI 标注要求。[详细说明与限制](VIDEO_TOOLS.md)

## 从源码运行

建议使用 Python 3.12。在仓库根目录执行以下命令。Windows 可将 `python3` 换成 `py -3.12`，并将激活命令换成 PowerShell 的 `.\.venv\Scripts\Activate.ps1`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install PySide6
python x_video_downloader.py
```

## 命令行

基础下载命令不需要 PySide6。请把示例中的用户名和推文编号换成实际值。

```sh
# 只下载指定的视频
python3 x_video_downloader.py 'https://x.com/example/status/123/video/2' --only -o ~/Downloads

# 批量下载并自动检测
python3 x_video_downloader.py 'https://x.com/example/status/123' 'https://x.com/example/status/456' --scan

# 只重试失败项
python3 x_video_downloader.py --retry-failed -o ~/Downloads

# 逐帧检测本地文件并另存清理副本
python3 x_video_downloader.py --local clip.mp4 --full --clean -o ~/Downloads
```

## 隐私与使用范围

通过 FxTwitter 查询公开推文编号，从 `video.twimg.com` 获取 MP4。服务不可用或推文受限时，下载可能失败。程序不需要 X 账号密码。本地视频不会上传到检测服务。下载历史保存在当前用户目录。

- macOS 使用 `~/Library/Application Support/XVideoDownloader/history.sqlite3`。
- Windows 和其他系统使用 `~/.local/share/XVideoDownloader/history.sqlite3`。

请只下载自己创作或有权保存的内容。本项目与 X 官方无关联。

## 手机端后续开发

手机网页版和待验证的 HarmonyOS 工程在 [codex/mobile 分支](https://github.com/juechangli/x-download/tree/codex/mobile) 独立开发。欢迎补充 Android、iOS 和鸿蒙真机测试，改进批量保存、失败恢复和大文件处理。详见[开发计划](MOBILE.md)和[贡献指南](CONTRIBUTING.md)。

## 自行构建安装包

在干净的 Python 3.12 虚拟环境中运行。测试命令为 `python -m unittest discover -s tests -v`。完整测试需安装 FFmpeg 和 ffprobe。

**Apple 芯片 Mac** 需要 Xcode Command Line Tools。构建后在 `dist` 目录获取应用。

```sh
python -m pip install -r packaging/macos/requirements.txt
bash packaging/macos/build.sh
```

**Windows x64** 需要 Inno Setup 6。在 PowerShell 中运行以下命令，或参考 [Windows 自动构建与安装测试](.github/workflows/windows.yml)。

```powershell
python -m pip install -r packaging/windows/requirements.txt
.\packaging\windows\build.ps1
```

## 许可

本项目原创代码采用 [PolyForm Noncommercial 1.0.0](LICENSE)。允许在许可范围内进行非商业使用、修改和再分发。分发时须保留许可条款或其链接，以及下方的署名声明。商业使用请先联系作者取得单独授权。[第三方组件](packaging/macos/THIRD_PARTY.md)遵循各自许可。

Required Notice: Copyright 2026 GodLin

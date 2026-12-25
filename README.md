# X 视频下载器

**GodLin** · Python 桌面版和命令行工具 · [非商业许可](LICENSE)

一条推文里有四个视频，只想保存第二个？粘贴末尾带 `/video/2` 的链接，勾选指定视频即可。取消勾选就会下载这条推文里的所有可用视频。

![桌面版界面，含链接输入框、保存位置和下载历史](docs/desktop.png)

## 新增本地视频工具 · 1.1.0

勾选「下载后检测水印」可以自动检查新下载的视频。也可以点击「检测本地视频」多选本地文件，或使用「导出清理副本」另存一份无 X 封装标记的 MP4。原视频保留。工具无法保证无水印或无法溯源。

[使用说明、离线模型安装和检测边界](VIDEO_TOOLS.md) · 本地工具需要 FFmpeg，模型检测需要单独配置。下方已发布的 1.0.0 不包含新功能。

## 下载 Mac 版

[下载 v1.0.0 · Apple 芯片 Mac（arm64）](https://github.com/juechangli/x-download/releases/download/v1.0.0/x-download-v1.0.0-macOS-arm64.zip) · [版本说明及 SHA-256](https://github.com/juechangli/x-download/releases/tag/v1.0.0)

解压后把 `X Video Downloader.app` 拖到「应用程序」。无需另外安装 Python。该包使用本地临时签名，未通过 Apple Developer ID 签名或公证。macOS 可能阻止启动。如果无法运行，可用下面的源码方式。Intel Mac 请使用源码。

## 从源码运行

以下命令适用于 macOS。建议使用 Python 3.11 或 3.12，在仓库根目录执行。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install PySide6
python x_video_downloader.py
```

1. 粘贴公开的 X 或 Twitter 推文链接，每行一条。批量模式会合并重复的推文编号。
2. 选择保存目录，点击「开始下载」。程序优先选择像素数最高的可用 MP4，分辨率相同时优先选高码率。
3. 打开「下载历史」查看记录或重试失败项。再次下载时，程序会检查已保存的文件，跳过仍有效的视频。

## 命令行

仅使用命令行无需安装 PySide6。请把示例中的用户名和推文编号换成实际值。

```sh
# 只下载链接指定的视频
python3 x_video_downloader.py 'https://x.com/example/status/123/video/2' --only -o ~/Downloads

# 批量下载两条推文中的视频
python3 x_video_downloader.py 'https://x.com/example/status/123' 'https://x.com/example/status/456'

# 只重试失败项
python3 x_video_downloader.py --retry-failed -o ~/Downloads
```

## 手机端后续开发

手机端在 [`codex/mobile` 分支](https://github.com/juechangli/x-download/tree/codex/mobile) 独立开发，包含可自托管的手机网页版和待编译验证的 HarmonyOS 工程。当前没有已验证的鸿蒙安装包。

欢迎补充 Android、iOS、鸿蒙真机测试，改进批量保存、失败恢复和大文件处理，也欢迎提出其他方案。详见 [手机端开发计划](MOBILE.md) 和 [贡献指南](CONTRIBUTING.md)。

## 隐私与使用范围

桌面版将公开推文编号交给 FxTwitter 查询视频信息，从 `video.twimg.com` 获取 MP4。第三方服务不可用或推文受限时，下载可能失败。程序不需要 X 账号密码。macOS 的历史记录位于 `~/Library/Application Support/XVideoDownloader/history.sqlite3`，其他系统位于 `~/.local/share/XVideoDownloader/history.sqlite3`。

请只下载自己创作或有权保存的内容。本项目与 X 官方无关联。

## 自行构建 macOS 应用

在 Apple 芯片 Mac 上使用 Python 3.12 和 Xcode Command Line Tools，在项目根目录执行以下命令。构建产物位于 `dist/X Video Downloader.app`。发布包使用独立的 CPython 3.12.10 构建，本机 Python 和动态库的部署目标可能影响兼容性。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r packaging/macos/requirements.txt
bash packaging/macos/build.sh
```

[第三方组件及对应源码](packaging/macos/THIRD_PARTY.md)

## 许可

本项目的原创代码采用 [PolyForm Noncommercial 1.0.0](LICENSE)。允许在许可范围内进行非商业使用、修改和再分发。分发时须保留许可条款或其链接，以及下方的署名声明。商业使用请先联系作者取得单独授权。第三方组件遵循各自许可。

Required Notice: Copyright 2026 GodLin

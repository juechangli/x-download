# 本地水印检测和清理副本

## 使用

先选择输出文件夹。所有结果都保存在该文件夹中，原视频保持不变。

- **下载后检测水印**　在一批下载结束后，按顺序检查本次新保存的视频。重试成功的视频也会检查。历史中跳过的文件不重复检测。检测失败不会把已下载视频记为下载失败。
- **检测本地视频**　直接多选本地视频，支持 MP4、MOV 等容器。无需输入推文链接。点击结果行的「查看报告」打开完整报告。报告保存在「检测报告」子目录，含原文件名，请不要随清理副本一起分享。
- **逐帧检测**　默认抽查最多 24 帧，已知时长时尽量覆盖全片。勾选后检查全部可解码画面。逐帧模式在 CPU 上可能比片长慢很多。两种模式都检查第一条音轨的全长。
- **下载后另存清理副本**　对新下载的视频另外导出一个随机命名的 MP4。默认关闭，可与检测同时开启。先检测原片，再生成副本。
- **导出清理副本**　直接选择本地文件清理，支持多选。两种本地操作互相独立。取消任务只停止待处理的内容，已完成的文件仍然保留。

## 检测范围

每次检查都会读取封装标签和 AIGC 声明线索。模型环境配置完成后，使用 c2pa-python 离线读取内嵌 C2PA 凭证、Meta VideoSeal 检查画面、AudioSeal 检查音轨。检测时不会上传文件或自动下载模型。缺失模型、解码失败或样本过少会明确提示。C2PA 凭证本身不能证明视频由 AI 生成。

[VideoSeal](https://github.com/facebookresearch/videoseal/blob/main/docs/torchscript.md) 输出 256 位预测，当前模型没有可直接使用的水印存在概率。此工具只作筛查，至少取 5 帧，平均两两位一致率达到 90% 且输出绝对值均值达到 3 才提示复核。[AudioSeal](https://github.com/facebookresearch/audioseal) 使用 16 位检测模型，音频按 8 秒分块，任一声道的完整 1 秒窗口平均响应达到 0.90 时提示复核。短片、静止画面、重编码、分块边界均可能造成误判。上述阈值是经验值，不能当作 AI 生成概率。私有方案如 SynthID 不在检测范围内，无法据结果认定生成模型或作者。

## 清理范围

FFmpeg 以流复制方式重新封装，丢弃原始容器和轨道的可选标签、章节以及可能存在的内嵌来源声明，使用通用轨道名称。副本使用随机文件名。程序复查标签并比较导出前后压缩音视频流的 SHA-256。出现异常时不保留未通过检查的副本。仅支持可直接封装为 MP4 的单视频轨和最多一条音轨。额外音轨、字幕、封面等会触发提示，防止静默丢失内容。

清理不会移除画面和声音内的标记、内容指纹或编码流内部信息（如 x264 参数）。不保证无法溯源。请仅处理有权处理的文件，保留原始凭证并遵守署名及 AI 标注要求。

## 配置 macOS 版

普通下载功能可以独立使用。本地工具需要 FFmpeg 和 ffprobe，支持 Homebrew 默认路径。检测模型与 Python 环境安装在当前用户目录，未装入应用包。若已在本机配置好，无需重复安装。在终端中进入安装镜像里的 `Tools` 文件夹或源码仓库根目录，执行以下命令。安装过程需要联网，请先阅读上游模型许可，预留足够空间。

```sh
brew install ffmpeg python@3.13
base="$HOME/Library/Application Support/XVideoDownloader/detection"
python3.13 -m venv "$base/env"
"$base/env/bin/python" -m pip install -r packaging/macos/detection.txt
"$base/env/bin/python" watermark_worker.py --install "$base"
```

## 配置 Windows 版

基础下载功能直接可用。检测或清理视频前，请先安装 FFmpeg，确保新开的 PowerShell 里 `ffmpeg -version` 和 `ffprobe -version` 均可运行。安装后重启下载器。可从 [FFmpeg 官网](https://ffmpeg.org/download.html#build-windows) 选择 Windows 构建。

需要运行检测模型时，请另外安装 64 位 Python 3.13（含 Python 启动器），在 PowerShell 中运行下列命令。若已更改应用安装位置，请相应修改第一行。环境与模型保存在当前用户目录，不会随应用卸载而删除。

```powershell
$app = Join-Path $env:LOCALAPPDATA 'Programs\X Video Downloader'
$base = Join-Path $HOME '.local\share\XVideoDownloader\detection'
py -3.13 -m venv "$base\env"
& "$base\env\Scripts\python.exe" -m pip install -r "$app\detection.txt"
& "$base\env\Scripts\python.exe" "$app\_internal\watermark_worker.py" --install "$base"
```

## 模型下载与校验

脚本从 Meta 和 Hugging Face 获取两个官方检测模型，合计约 251 MiB。首次安装及每次加载都会核对 SHA-256。检测时保留本地 Python 环境和模型文件。第三方模型和依赖各自遵循原许可。

## 命令行

以下命令从源码目录运行。下载模式按需添加 `--scan` 和 `--clean`，`--full` 会启用逐帧检测。仅用 `--local` 时默认快速检测，`--local` 搭配 `--clean` 仅导出清理副本。

```sh
python3 x_video_downloader.py --local clip.mp4 other.mov -o ~/Downloads
python3 x_video_downloader.py --local clip.mp4 --full --clean -o ~/Downloads
python3 x_video_downloader.py 'https://x.com/example/status/123' --scan --clean
```

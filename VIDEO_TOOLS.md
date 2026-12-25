# 本地水印检测和清理副本

## 使用

先选择输出文件夹。所有结果都保存在该文件夹中，原视频保持不变。

- **下载后检测水印**　在一批下载结束后，按顺序检查本次新保存的视频。重试成功的视频也会检查。历史中跳过的文件不重复检测。检测失败不会把已下载视频记为下载失败。
- **检测本地视频**　直接多选本地视频，支持 MP4、MOV 等容器。无需输入推文链接。点击结果行的「查看报告」打开完整报告。报告保存在「检测报告」子目录，含原文件名，请不要随清理副本一起分享。
- **逐帧检测**　默认抽查最多 24 帧，已知时长时尽量覆盖全片。勾选后检查全部可解码画面。逐帧模式在 CPU 上可能比片长慢很多。两种模式都检查第一条音轨的全长。
- **下载后另存清理副本**　对新下载的视频另外导出一个随机命名的 MP4。默认关闭，可与检测同时开启。先检测原片，再生成副本。
- **导出清理副本**　直接选择本地文件清理，支持多选。两种本地操作互相独立。取消任务只停止待处理的内容，已完成的文件仍然保留。

## 检测范围

每次检查都会读取封装标签和 AIGC 声明线索。模型环境配置完成后，使用 c2pa-python 离线读取内嵌 C2PA 凭证、Meta VideoSeal 检查画面、AudioSeal 检查音轨。第一次检测会自动下载缺少的组件，检测过程不会上传视频。缺失模型、解码失败或样本过少会明确提示。C2PA 凭证本身不能证明视频由 AI 生成。

[VideoSeal](https://github.com/facebookresearch/videoseal/blob/main/docs/torchscript.md) 输出 256 位预测，当前模型没有可直接使用的水印存在概率。此工具只作筛查，至少取 5 帧，平均两两位一致率达到 90% 且输出绝对值均值达到 3 才提示复核。[AudioSeal](https://github.com/facebookresearch/audioseal) 使用 16 位检测模型，音频按 8 秒分块，任一声道的完整 1 秒窗口平均响应达到 0.90 时提示复核。短片、静止画面、重编码、分块边界均可能造成误判。上述阈值是经验值，不能当作 AI 生成概率。私有方案如 SynthID 不在检测范围内，无法据结果认定生成模型或作者。

## 清理范围

FFmpeg 以流复制方式重新封装，丢弃原始容器和轨道的可选标签、章节以及可能存在的内嵌来源声明，使用通用轨道名称。副本使用随机文件名。程序复查标签并比较导出前后压缩音视频流的 SHA-256。出现异常时不保留未通过检查的副本。仅支持可直接封装为 MP4 的单视频轨和最多一条音轨。额外音轨、字幕、封面等会触发提示，防止静默丢失内容。

清理不会移除画面和声音内的标记、内容指纹或编码流内部信息（如 x264 参数）。不保证无法溯源。请仅处理有权处理的文件，保留原始凭证并遵守署名及 AI 标注要求。

## 去画面水印

1. 在主窗口选好保存位置，点击「去画面水印」，选择自己有权修改的本地视频。
2. 在画面内拖出矩形，尽量贴近固定水印，向周围留一点干净背景。可以框选最多 6 个区域，点「撤销框选」撤回最后一处。
3. 拖动进度条，检查水印位置在全片是否一致。点击「预览修复」查看当前帧效果，再点「返回框选」调整。
4. 点击「导出修复副本」。新视频保存在主窗口的输出目录，文件名含「修复」。导出不修改原文件。

程序使用 [FFmpeg delogo](https://ffmpeg.org/ffmpeg-filters.html#delogo) 对整个视频的固定区域做插值填补。图案复杂、靠近边缘或水印移动时，可能留有模糊或拖影。请先查看预览。此功能不移除数字盲水印。视频重新编码为 H.264，复制兼容的音轨，必要时转换为 AAC。输出只保留主视频和音频，请保留含字幕、附件或其他轨道的原件。

## 首次使用和缓存

Apple 芯片 Mac 和 Windows x64 的测试安装包无需用户配置命令行环境。普通下载不触发大文件下载。第一次清理或修复只下载 FFmpeg 和 ffprobe。第一次检测会再下载独立 Python、检测依赖及模型，也可以提前点「准备组件」。应用启动时不会自动安装所有依赖。

请预留至少 2 GB 可用空间以及视频导出所需空间。首次准备需要下载数百 MB，取决于平台和已有组件。安装包通过 HTTPS 从 [Jellyfin FFmpeg](https://github.com/jellyfin/jellyfin-ffmpeg/releases/tag/v8.1.3-2)、[Python 独立构建](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215)、[PyPI](https://pypi.org/)、[Meta VideoSeal](https://github.com/facebookresearch/videoseal) 和 [AudioSeal](https://huggingface.co/facebook/audioseal) 获取组件。第三方软件和模型各自适用其原许可。归档、依赖包和模型均核对 SHA-256。安装只写入当前用户的应用数据目录，不修改系统 Python 或 PATH。视频仅在本地处理。

- Mac 缓存位于 `~/Library/Application Support/XVideoDownloader/detection`。
- Windows 缓存位于 `%USERPROFILE%\.local\share\XVideoDownloader\detection`。

安装中可取消。网络中断或磁盘空间不足时，已保存视频和已完成组件会保留。网络或空间恢复后点击「准备组件」重试。已验证的模型可复用，检测环境准备好后可以离线使用。若要彻底重新安装，退出应用后将上述 detection 文件夹改名备份再重试。旧版手动环境也可能保存在其中，请不要删除下载历史文件。

## 命令行

以下命令从源码目录运行。下载模式按需添加 `--scan` 和 `--clean`，`--full` 会启用逐帧检测。仅用 `--local` 时默认快速检测，`--local` 搭配 `--clean` 仅导出清理副本。

```sh
python3 x_video_downloader.py --prepare
python3 x_video_downloader.py --local clip.mp4 --repair 50,30,100,32 --repair 240,60,90,48 -o ~/Downloads
python3 x_video_downloader.py --local clip.mp4 other.mov -o ~/Downloads
python3 x_video_downloader.py --local clip.mp4 --full --clean -o ~/Downloads
python3 x_video_downloader.py 'https://x.com/example/status/123' --scan --clean
```

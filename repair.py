"""Preview and repair fixed, visible overlays without touching the input."""

from pathlib import Path
import tempfile
import uuid

from video_tools import decoder, execute, probe


def filters(regions):
    if len(regions) > 6:
        raise ValueError("最多可选 6 处固定区域")
    parts = []
    for box in regions:
        if len(box) != 4 or not all(type(v) is int for v in box):
            raise ValueError("无效的区域坐标")
        x, y, width, height = box
        if min(x, y) < 1 or min(width, height) < 4:
            raise ValueError("框选范围太小或紧贴边缘")
        parts.append(f"delogo=x={x}:y={y}:w={width}:h={height}")
    return ",".join(parts)


def snapshot(path, seconds, regions, stop):
    args = decoder(path)
    if seconds:
        args[2:2] = ["-ss", f"{seconds:.3f}"]
    args += ["-map", "0:V:0", "-an", "-frames:v", "1"]
    if regions:
        args += ["-vf", filters(regions)]
    image = execute([*args, "-threads", "1", "-c:v", "png", "-f", "image2pipe", "-"], stop)
    if not image:
        raise ValueError("该位置没有可用画面，请把进度条向前移动")
    return image


def export(path, folder, regions, stop):
    if not regions:
        raise ValueError("请先在画面上框选水印")
    vf = filters(regions) + ",pad=ceil(iw/2)*2:ceil(ih/2)*2"
    meta = probe(path, stop)
    audio = [s for s in meta["streams"] if s["codec_type"] == "audio"]
    audio_opts = (
        ["-c:a", "copy"]
        if all(t["codec_name"] in ("aac", "mp3", "alac") for t in audio)
        else ["-c:a", "aac", "-b:a", "192k"]
    )
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".repair-") as temp:
        output = Path(temp) / "repaired.mp4"
        execute(
            [
                *decoder(path),
                "-map",
                "0:V:0",
                "-map",
                "0:a?",
                "-vf",
                vf,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p",
                "-fps_mode",
                "passthrough",
                *audio_opts,
                "-movflags",
                "+faststart",
                str(output),
            ],
            stop,
        )
        result = probe(output, stop)
        if len(audio) != sum(t["codec_type"] == "audio" for t in result["streams"]):
            raise ValueError("输出音轨数量异常，未保存")
        original_duration = float(meta["format"].get("duration", 0))
        if original_duration and abs(float(result["format"].get("duration", 0)) - original_duration) > 1:
            raise ValueError("导出前后时长不一致，未保存")
        target = folder / f"{path.stem[:48]}-修复-{uuid.uuid4().hex[:8]}.mp4"
        if target.exists():
            raise FileExistsError("目标已存在，请重试")
        output.rename(target)
        return target

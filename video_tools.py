"""Local video checks and verified, non-destructive MP4 exports."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid

import runtime_setup as runtime
from runtime_setup import ROOT, Stopped

PYTHON = (runtime.RUNTIME / runtime.PY_REL if runtime.target() else ROOT / "env/bin/python")
WORKER = Path(__file__).with_name("watermark_worker.py")
LIMIT = "仅检查指定水印与来源线索。未检出不代表实拍或无水印，无法确认生成模型。"


def tool(name):
    if runtime.target() and runtime.binary(name).is_file():
        return str(runtime.binary(name))
    found = shutil.which(name)
    if found:
        return found
    for folder in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        binary = Path(folder) / name
        if binary.is_file():
            return str(binary)
    raise RuntimeError(f"未找到 {name}，请安装 FFmpeg 后重试")


def execute(cmd, stop):
    if stop.is_set():
        raise Stopped()
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        for key in ("DYLD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH"):
            env.pop(key, None)
    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        env=env,
        start_new_session=os.name == "posix",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    ) as p:
        while True:
            try:
                out, err = p.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if stop.is_set():
                    if os.name == "posix":
                        try:
                            os.killpg(p.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    else:
                        p.kill()
                    p.communicate()
                    raise Stopped()
        if stop.is_set():
            raise Stopped()
        if p.returncode:
            lines = err.decode(errors="replace").strip().splitlines()
            raise RuntimeError(lines[-1][:220] if lines else "媒体工具未能完成任务")
        return out


def source(path):
    if not path.is_file():
        raise ValueError("请选择本地视频文件")
    return [
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg,flv",
        "-i",
        str(path.resolve()),
    ]


def probe(path, stop):
    output = execute(
        [
            tool("ffprobe"),
            *source(path),
            "-show_entries",
            "format=duration:format_tags:stream=codec_type,codec_name,width,height:stream_tags:stream_disposition=attached_pic",
            "-of",
            "json",
        ],
        stop,
    )
    meta = json.loads(output)
    tracks = meta.get("streams", [])
    if not any(
        t["codec_type"] == "video" and not t.get("disposition", {}).get("attached_pic") for t in tracks
    ):
        raise ValueError("没有可用的视频轨")
    return meta


def metadata(meta):
    return [obj.get("tags", {}) for obj in [meta.get("format", {}), *meta["streams"]]]


def has_x(meta):
    return "x-qaptuur" in json.dumps(metadata(meta), ensure_ascii=False).lower()


def decoder(path):
    return [tool("ffmpeg"), "-nostdin", *source(path)]


def inspect_video(path, folder, stop, full=False):
    meta = probe(path, stop)
    duration = float(meta["format"].get("duration", 0))
    has_audio = any(t["codec_type"] == "audio" for t in meta["streams"])
    tags = metadata(meta)
    ai_hint = any(
        key.lower() in {"aigc", "ai_generated", "aigc_info"} or '"contentproducer"' in str(val).lower()
        for tag in tags
        for key, val in tag.items()
    )
    lines = [
        "X 视频下载器 · 本地水印检测",
        path.name,
        LIMIT,
        "",
        "X-Qaptuur 封装标记  " + ("有" if has_x(meta) else "未发现"),
        "AIGC 元数据线索  " + ("有，需复核" if ai_hint else "未发现"),
        "工具标记  "
        + " / ".join(
            dict.fromkeys(
                str(v)[:100]
                for tag in tags
                for k, v in tag.items()
                if k.lower() in {"encoder", "handler_name"}
            )
        ),
        "",
    ]
    options = dict(
        path=str(path.resolve()),
        root=str(ROOT),
        decoder=decoder(path),
        audio=has_audio,
        full=full,
        seconds=duration,
    )
    result = {}
    missing = []
    if not PYTHON.is_file():
        missing.append("本地检测环境尚未就绪，请点击准备组件后重试")
    else:
        try:
            result = json.loads(execute([str(PYTHON), "-I", str(WORKER), json.dumps(options)], stop))
        except (OSError, RuntimeError, ValueError) as exc:
            missing.append(str(exc))
    candidate = ai_hint
    for key, title in (("c2pa", "C2PA"), ("video", "VideoSeal"), ("audio", "AudioSeal")):
        obj = result.get(key)
        if key == "audio" and not has_audio:
            lines.append(title + "  无音轨")
        elif not obj or isinstance(obj, dict) and obj.get("error"):
            lines.append(title + "  未完成")
            if obj:
                missing.append(title + "  " + obj["error"])
            elif not missing:
                missing.append(title + "  未返回结果")
        elif key == "c2pa":
            lines.append(title + "  " + obj)
            if obj.startswith("发现内嵌"):
                lines.append("  来源凭证可用于记录拍摄或编辑历史，单独存在不能证明 AI 生成。")
        else:
            candidate |= bool(obj.get("candidate"))
            lines.append(title + "  " + obj["result"])
            if key == "video":
                mode = "逐帧" if full else "抽样"
                lines.append(f"  {mode}检查 {obj['frames']} 帧")
                if obj["frames"] < 5:
                    missing.append("少于 5 帧，无法判断。可尝试逐帧检测")
                else:
                    lines.append(
                        f"  水印位平均一致率 {obj['agreement']:.2%}，平均输出幅度 {obj['strength']:.3f}"
                    )
            else:
                ratios = " / ".join(f"{v:.3%}" for v in obj["fractions"])
                lines.append(
                    f"  左 / 右 / 混音超过阈值的采样点占比 {ratios}，最高整秒平均响应 {obj['peak']:.3f}"
                )
    summary = "有待复核信号" if candidate else "未确认水印"
    if missing:
        summary = ("有待复核信号 · " if candidate else "") + "部分未检测"
    if has_x(meta):
        summary += " · 含 X 封装标记"
    lines += [
        "",
        "结果  " + summary,
        *missing,
        "",
        "数值不是 AI 生成概率。相似场景、压缩和短片均会影响结果。未验证 SynthID 等私有水印。",
        "筛查规则（经验值）",
        "VideoSeal 至少 5 帧，两两位一致率 ≥ 90% 且平均输出幅度 ≥ 3。",
        "AudioSeal 任一声道的 1 秒窗口平均响应 ≥ 0.90。音频按 8 秒分块检查。",
    ]
    dest = folder / "检测报告"
    dest.mkdir(exist_ok=True, parents=True)
    report = dest / f"{path.stem[:50]}-{uuid.uuid4().hex[:8]}.txt"
    with report.open("x", encoding="utf-8") as h:
        h.write("\n".join(lines) + "\n")
    return summary, report, bool(missing)


MAP = ["-map", "0:V:0", "-map", "0:a:0?", "-c", "copy"]


def fingerprint(path, stop):
    return execute([*decoder(path), *MAP, "-f", "streamhash", "-hash", "sha256", "-"], stop)


def clean_copy(path, folder, stop):
    meta = probe(path, stop)
    if len(meta["streams"]) != 1 + sum(t["codec_type"] == "audio" for t in meta["streams"]):
        raise ValueError("含额外轨道，暂不自动精简，请先检查轨道")
    if sum(t["codec_type"] == "audio" for t in meta["streams"]) > 1:
        raise ValueError("含多条音轨，已停止以免丢失音频")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".export-") as work:
        temp = Path(work) / "export.mp4"
        execute(
            [
                *decoder(path),
                *MAP,
                "-map_metadata",
                "-1",
                "-map_metadata:s",
                "-1",
                "-map_chapters",
                "-1",
                "-fflags",
                "+bitexact",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(temp),
            ],
            stop,
        )
        output = probe(temp, stop)
        standard = {
            "major_brand",
            "minor_version",
            "compatible_brands",
            "language",
            "handler_name",
            "vendor_id",
        }
        if has_x(output) or any(k.lower() not in standard for tags in metadata(output) for k in tags):
            raise ValueError("导出后仍有额外元数据，已停止保存")
        before = fingerprint(path, stop)
        if not before.strip() or before != fingerprint(temp, stop):
            raise ValueError("音视频数据校验不一致，已停止保存")
        dest = folder / ("video-" + uuid.uuid4().hex[:16] + ".mp4")
        if dest.exists():
            raise FileExistsError("文件名冲突，请重试")
        temp.rename(dest)
        return dest


def process_files(paths, folder, stop, emit, scan, clean, full=False):
    problems = scans = copies = 0
    try:
        runtime.prepare(stop, emit, execute, models=scan)
    except Stopped:
        raise
    except Exception as exc:
        emit("problem", f"准备组件失败 · {str(exc)[:180]}")
        if not clean or not runtime.binary("ffmpeg").exists():
            return "组件未就绪，请重试。已保存的视频不受影响", True
        scan = False
        problems += 1
    for i, path in enumerate(paths, 1):
        for action in (["检测"] if scan else []) + (["清理"] if clean else []):
            if stop.is_set():
                raise Stopped()
            mode = ("逐帧检测，可能耗时数分钟" if full else "快速检测") if action == "检测" else "导出并校验"
            emit("status", f"{mode} {i}/{len(paths)} · {path.name[:50]}")
            try:
                if action == "检测":
                    summary, report, incomplete = inspect_video(path, folder, stop, full)
                    emit("artifact", (path.name, summary, report))
                    problems += int(incomplete)
                    scans += 1
                else:
                    output = clean_copy(path, folder, stop)
                    emit("artifact", (path.name, "已校验清理副本", output))
                    copies += 1
            except Stopped:
                raise
            except Exception as exc:
                problems += 1
                emit("problem", f"{path.name[:40]} · {action}失败 · {str(exc)[:160]}")
    parts = []
    if scan:
        parts.append(f"{scans} 份报告")
    if clean:
        parts.append(f"{copies} 个清理副本")
    if problems:
        parts.append(f"{problems} 项未完成")
    return " · ".join(parts), bool(problems)

"""Isolated, offline model worker. The install command alone downloads weights."""

import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

WEIGHTS = {
    "video.jit": (
        "https://dl.fbaipublicfiles.com/videoseal/y_256b_img.jit",
        "5c7a4581c36fc6090aafdcfb3999123bae5172a4847f22e2da4e7fd1a39d1e1b",
    ),
    "audio.pth": (
        "https://huggingface.co/facebook/audioseal/resolve/main/detector_base.pth",
        "8a78e8a83584113523e161fc599fcab10fd0e94c04d2eb9d2fa1e9ec91ab69d9",
    ),
}


def verify(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1048576), b""):
            h.update(block)
    if h.hexdigest() != WEIGHTS[path.name][1]:
        raise ValueError("模型校验失败，请重新安装")
    return str(path)


def install(root):
    root.mkdir(parents=True, exist_ok=True)
    for name, (url, _) in WEIGHTS.items():
        dest = root / name
        if dest.exists():
            try:
                verify(dest)
                continue
            except ValueError:
                pass
        print("下载并校验", name, flush=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            target = Path(tmp) / name
            with urllib.request.urlopen(url, timeout=90) as r, target.open("wb") as out:
                for chunk in iter(lambda: r.read(1048576), b""):
                    out.write(chunk)
            verify(target)
            target.replace(dest)


def credentials(path):
    import c2pa

    settings = c2pa.Settings.from_dict({"verify": {"remote_manifest_fetch": False, "ocsp_fetch": False}})
    types = {".mov": "video/quicktime", ".mp4": "video/mp4", ".m4v": "video/mp4"}
    if path.suffix.lower() not in types:
        return "未检查此容器的内嵌凭证"
    with c2pa.Context(settings) as context, path.open("rb") as f:
        try:
            with c2pa.Reader(types[path.suffix.lower()], f, context=context) as reader:
                data = json.loads(reader.json())
                active = data.get("manifests", {}).get(data.get("active_manifest"), {})
                generator = str(active.get("claim_generator", ""))[:140]
                return "发现内嵌来源凭证，需核实签名及编辑链。声明工具 " + (generator or "未知")
        except Exception as e:
            if "ManifestNotFound" in type(e).__name__ or "ManifestNotFound" in str(e):
                return "未找到内嵌凭证"
            raise


def read_blocks(cmd, size):
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0) as p:
        try:
            while True:
                data = p.stdout.read(size)
                if not data:
                    break
                yield data
            if p.wait():
                raise ValueError("解码失败")
        finally:
            if p.poll() is None:
                p.kill()


def video(cmd, root, duration, full):
    import numpy as np
    import torch

    model = torch.jit.load(verify(root / "video.jit"), map_location="cpu").eval()
    # A very short clip must still yield its first frame.
    interval = max(1.0, duration / 24)
    select = [] if full else ["-vf", f"select=isnan(prev_selected_t)+gte(t-prev_selected_t\\,{interval:.6f})"]
    args = cmd + ["-map", "0:V:0", "-an", *select, "-fps_mode", "passthrough"]
    if not full:
        args += ["-frames:v", "24"]
    # Bound decoder output size for large sources before running the model.
    scale = "scale=256:256:flags=bilinear"
    if select:
        args[args.index("-vf") + 1] += "," + scale
    else:
        args += ["-vf", scale]
    args += ["-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    n, signed, magnitude = 0, np.zeros(256, dtype=np.int64), 0.0
    with torch.inference_mode():
        for raw in read_blocks(args, 256 * 256 * 3):
            x = torch.from_numpy(np.frombuffer(raw, np.uint8).copy().reshape(1, 256, 256, 3))
            bits = model.detect(x.permute(0, 3, 1, 2).float() / 255)[0, 1:].numpy()
            signed += np.where(bits > 0, 1, -1)
            magnitude += float(np.abs(bits).mean())
            n += 1
    if n < 2:
        return {"frames": n, "result": "样本不足"}
    # Average agreement across unique pairs without storing a quadratic matrix.
    agreement = 0.5 + 0.5 * float((signed**2 - n).mean()) / (n * (n - 1))
    strength = magnitude / n
    # Conservative triage only. Official decoder has no calibrated presence score.
    candidate = n >= 5 and agreement >= 0.90 and strength >= 3
    return {
        "frames": n,
        "agreement": agreement,
        "strength": strength,
        "candidate": candidate,
        "result": "存在稳定候选信号，需已知消息复核"
        if candidate
        else ("样本不足" if n < 5 else "未确认稳定水印"),
    }


def audio(cmd, root):
    import numpy as np
    import torch
    from audioseal import AudioSeal, loader

    weights = verify(root / "audio.pth")
    # Resolve only the pinned local checkpoint, never consult a network model hub.
    loader.load_model_checkpoint = lambda *_args, **_kw: loader._safe_load_checkpoint(weights)
    model = AudioSeal.load_detector("audioseal_detector_16bits").eval()
    args = cmd + ["-map", "0:a:0", "-vn", "-ar", "16000", "-ac", "2", "-f", "f32le", "-"]
    ticks, counts, peak = 0, np.zeros(3), 0.0
    with torch.inference_mode():
        for raw in read_blocks(args, 8 * 16000 * 2 * 4):
            x = torch.from_numpy(np.frombuffer(raw, np.float32).copy().reshape(-1, 2).T)
            x = torch.cat([x, x.mean(0, keepdim=True)])[:, None, :]
            length = x.shape[-1]
            x = torch.nn.functional.pad(x, (0, max(0, 16000 - length)))
            y = model(x)[0][:, 1, :length]
            counts += (y > 0.5).sum(-1).numpy()
            ticks += length
            if length >= 16000:
                peak = max(peak, y.unfold(-1, 16000, 1600).mean(-1).max().item())
    if not ticks:
        raise ValueError("无可解码音频")
    candidate = peak >= 0.90
    return {
        "fractions": (counts / ticks).tolist(),
        "peak": peak,
        "candidate": candidate,
        "result": "存在持续候选信号，需复核" if candidate else "未确认持续水印",
    }


def detect(options):
    root = Path(options["root"])
    path = Path(options["path"])
    result = {}
    os.environ["NO_TORCH_COMPILE"] = "1"
    cmd = options["decoder"]
    seconds = float(options["seconds"])
    steps = {
        "c2pa": lambda: credentials(path),
        "video": lambda: video(cmd, root, seconds if math.isfinite(seconds) else 0, options["full"]),
    }
    if options["audio"]:
        steps["audio"] = lambda: audio(cmd, root)
    for key, action in steps.items():
        try:
            if key != "c2pa":
                import torch

                torch.set_num_threads(min(4, os.cpu_count() or 1))
            result[key] = action()
        except Exception as e:
            result[key] = {"error": f"{type(e).__name__} {str(e).splitlines()[0][:140] if str(e) else ''}"}
    print(json.dumps(result))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--install":
        install(Path(sys.argv[2]).expanduser())
    else:
        detect(json.loads(sys.argv[1]))

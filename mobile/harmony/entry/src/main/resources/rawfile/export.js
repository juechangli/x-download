(() => {
  if (
    location.href !== "https://example.invalid/xvideo/harmony/" ||
    window.xvArk
  )
    return;
  let pending = null,
    piece = "",
    reading = false;
  const show = (id) => document.getElementById(id);
  show("zip").checked = true;
  show("pack").hidden = show("choose").hidden = show("switch").hidden = true;
  show("dest").textContent = "本机 · 系统文件选择器";
  show("hint").textContent =
    "单个视频保存为 MP4，多个视频合并为 ZIP。下载时请保持应用在前台。";
  window.xvArk = {
    offer(blob, name, signal) {
      return new Promise((resolve, reject) => {
        if (pending || signal.aborted) return reject(Error("已取消"));
        const abort = () => {
          pending = null;
          reading = false;
          piece = "";
          reject(Error("已取消保存"));
        };
        signal.addEventListener("abort", abort, { once: true });
        pending = { blob, name, resolve, reject, signal, abort };
        show("status").textContent = "文件已就绪，请点击下方「保存到文件」";
        show("start").disabled = false;
        show("start").textContent = "取消保存";
      });
    },
    info() {
      return pending ? pending.name + "|" + pending.blob.size : "";
    },
    read(offset) {
      if (!pending) return "!";
      if (piece) {
        const s = piece;
        piece = "";
        return s;
      }
      if (!reading) {
        reading = true;
        const ref = pending;
        const reader = new FileReader();
        reader.onloadend = () => {
          if (ref !== pending) return;
          piece = reader.error
            ? "!"
            : String(reader.result).split(",")[1] || "!";
          reading = false;
        };
        reader.readAsDataURL(ref.blob.slice(offset, offset + 196608));
      }
      return "";
    },
    finish(ok) {
      const item = pending;
      if (!item) return;
      pending = null;
      reading = false;
      piece = "";
      item.signal.removeEventListener("abort", item.abort);
      if (ok) item.resolve();
      else item.reject(Error("保存未完成，请重试"));
    },
  };
})();

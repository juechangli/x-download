"use strict";
const $ = (id) => document.getElementById(id),
  API = "/xvideo/api/",
  harmony = location.pathname.includes("/harmony/");
const el = (tag, cls, text) => {
  let e = document.createElement(tag);
  e.className = cls || "";
  if (text != null) e.textContent = text;
  return e;
};
const btn = (name, fn) => {
  let b = el("button", "", name);
  b.onclick = fn;
  return b;
};
const fmt = (n) => (n > 0 ? (n / 1048576).toFixed(1) + " MB" : "");
const key = (j) => j.post + "/" + j.n;
let device;
try {
  device = localStorage.xvDevice ||= Array.from(
    crypto.getRandomValues(new Uint32Array(4)),
  ).join("-");
} catch {
  device = "";
}
let records = new Map(),
  folder = null,
  busy = false,
  controller,
  timer,
  urls = [],
  limit = 80;
const mobile = harmony || matchMedia("(pointer:coarse)").matches;
$("zip").checked = mobile;
if (harmony) {
  document.body.classList.add("harmony");
  document.title = "X 视频下载器 · 鸿蒙手机版";
  $("edition").textContent = "鸿蒙手机版 · 最高画质 MP4";
  $("switch").href = "/xvideo/";
  $("switch").textContent = "标准版";
  $("hint").textContent =
    "下载时请保持页面在前台。可在文件管理中打开下载文件，或使用系统分享保存单个视频。";
}
function toast(msg) {
  clearTimeout(timer);
  $("toast").textContent = msg;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 4200);
}
function gate(show) {
  $("home").hidden = show;
  $("gate").hidden = !show;
}
async function api(route, data, signal) {
  const res = await fetch(API + route, {
    method: data ? "POST" : "GET",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-XV": "1" },
    body: data ? JSON.stringify(data) : undefined,
    signal,
    cache: "no-store",
  });
  if (res.status === 401) {
    gate(true);
    throw Error("登录已过期");
  }
  const value = await res.json().catch(() => null);
  if (!res.ok || !value) throw Error(value?.error || "服务器未响应");
  return value;
}
function failures() {
  return [...records.values()].filter((j) => j.state === "failed");
}
function buttons() {
  let count = failures().length;
  $("retry").hidden = $("retryAll").hidden = !count;
  $("retry").textContent = "重试失败项 (" + count + ")";
  $("retryAll").textContent = "一键重试 (" + count + ")";
}
async function refresh() {
  const { items } = await api("history");
  records = new Map(items.map((j) => [key(j), j]));
  buttons();
  gate(false);
}
$("gate").onsubmit = async (e) => {
  e.preventDefault();
  $("authError").textContent = "";
  let b = e.target.querySelector("button");
  b.disabled = true;
  try {
    await api("login", { password: $("pw").value });
    $("pw").value = "";
    await refresh();
    restoreDirectory().catch(() => {});
  } catch (e) {
    $("authError").textContent = e.message;
  } finally {
    b.disabled = false;
  }
};
$("logout").onclick = async () => {
  try {
    await api("logout", {});
    location.reload();
  } catch (e) {
    toast(e.message);
  }
};
function parse() {
  const jobs = new Map(),
    invalid = [];
  let duplicates = 0;
  $("links")
    .value.split(/\r?\n/)
    .forEach((text, i) => {
      text = text.trim();
      if (!text) return;
      const m = text.match(
        /^(?:https?:\/\/)?(?:(?:mobile|www|m)\.)?(?:x|twitter)\.com\/(?:[a-z0-9_]{1,30}|i\/web)\/status(?:es)?\/(\d{1,24})(?:\/video\/([1-9]\d?)|\/photo\/\d+|\/analytics)?\/?(?:[?#].*)?$/i,
      );
      if (!m) {
        invalid.push(i + 1);
        return;
      }
      if (jobs.has(m[1])) {
        duplicates++;
        return;
      }
      jobs.set(m[1], { post: m[1], n: Number(m[2] || 0), line: i + 1 });
    });
  return { jobs: [...jobs.values()], invalid, duplicates };
}
function changed() {
  const { jobs, duplicates, invalid } = parse(),
    n = jobs.length === 1 && !duplicates && !invalid.length && jobs[0].n;
  $("count").textContent = jobs.length ? jobs.length + " 条推文" : "每行一个";
  $("one").hidden = !n;
  $("only").checked = false;
  if (n)
    $("one").querySelector("span").textContent = "仅下载第 " + n + " 个视频";
  $("start").textContent = jobs.length > 1 ? "批量下载" : "开始下载";
  $("status").textContent =
    [
      invalid.length ? "第 " + invalid.join("、") + " 行格式有误" : "",
      duplicates ? "已合并 " + duplicates + " 条重复链接" : "",
    ]
      .filter(Boolean)
      .join(" · ") || "已下载的视频会自动跳过";
}
$("links").oninput = changed;
$("clear").onclick = () => {
  $("links").value = "";
  changed();
  $("links").focus();
};
$("paste").onclick = async () => {
  try {
    let s = (await navigator.clipboard.readText()).trim();
    $("links").value = [$("links").value.trim(), s].filter(Boolean).join("\n");
    changed();
  } catch {
    $("links").focus();
    toast("请在输入框内长按或使用快捷键粘贴");
  }
};
$("choose").hidden = !window.showDirectoryPicker;
async function rememberDirectory(handle) {
  if (!window.indexedDB || !window.showDirectoryPicker) return;
  const connection = await new Promise((resolve, reject) => {
    const request = indexedDB.open("xv-files", 1);
    request.onupgradeneeded = () =>
      request.result.createObjectStore("settings");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    const store = connection
      .transaction("settings", handle === undefined ? "readonly" : "readwrite")
      .objectStore("settings");
    const op =
      handle === undefined
        ? store.get("dir")
        : handle
          ? store.put(handle, "dir")
          : store.delete("dir");
    return await new Promise((resolve, reject) => {
      op.onsuccess = () => resolve(op.result);
      op.onerror = () => reject(op.error);
    });
  } finally {
    connection.close();
  }
}
let remembered;
async function restoreDirectory() {
  if (window.xvArk || harmony) return;
  remembered = await rememberDirectory();
  if (remembered && !folder && !busy) {
    if (
      (await remembered.queryPermission({ mode: "readwrite" })) === "granted"
    ) {
      folder = remembered;
      destination();
    } else {
      $("reuse").hidden = false;
      $("reuse").textContent = "上次 · " + remembered.name;
    }
  }
}
$("reuse").onclick = async () => {
  try {
    if (
      (await remembered.requestPermission({ mode: "readwrite" })) === "granted"
    ) {
      folder = remembered;
      destination();
    } else toast("没有文件夹写入权限");
  } catch {
    toast("请重新选择文件夹");
  }
};

function destination() {
  $("reuse").hidden = true;
  $("reset").hidden = !folder;
  $("pack").hidden = !!folder;
  $("dest").textContent = folder
    ? "本机 · " + folder.name
    : "本机 · 浏览器下载目录";
}
$("choose").onclick = async () => {
  try {
    folder = await showDirectoryPicker({ mode: "readwrite", id: "x-video" });
    destination();
    rememberDirectory(folder).catch(() => {});
  } catch (e) {
    if (e.name !== "AbortError")
      toast("未获得文件夹权限，可使用浏览器默认下载");
  }
};
$("reset").onclick = () => {
  folder = null;
  destination();
  rememberDirectory(null).catch(() => {});
};
function draw(title, body, parent, cls = "", number = "") {
  const wrap = el("div", "result " + cls),
    detail = el("div", "detail"),
    text = el("small", "", body);
  if (number) wrap.append(el("span", "num", number));
  detail.append(el("b", "", title), text);
  wrap.append(detail);
  parent.append(wrap);
  return { wrap, text, detail };
}
function renderHistory() {
  const search = $("search").value.trim().toLowerCase();
  const items = [...records.values()].filter((j) =>
    (j.name + " " + j.post).toLowerCase().includes(search),
  );
  $("list").replaceChildren();
  $("summary").textContent =
    "共 " +
    items.length +
    " 条 · 失败 " +
    failures().length +
    " 条 · 重试保存到本机";
  for (const j of items.slice(0, limit)) {
    const status = {
      sent: "已交给浏览器",
      saved: "已写入文件夹",
      failed: "失败",
    }[j.state];
    const date = new Date(j.updated).toLocaleString("zh-CN", { hour12: false });
    const { wrap } = draw(
      j.name || j.post + (j.n ? " · 视频 " + j.n : " · 整条推文"),
      [status, j.note, fmt(j.size), date].filter(Boolean).join(" · "),
      $("list"),
      j.state,
    );
    wrap.append(
      btn(j.state === "failed" ? "重试" : "重新下载", () => run([j])),
    );
  }
  $("more").hidden = limit >= items.length;
}
$("more").onclick = () => {
  limit += 80;
  renderHistory();
};
$("search").oninput = () => {
  limit = 80;
  renderHistory();
};
$("history").onclick = async () => {
  try {
    await refresh();
    $("search").value = "";
    limit = 80;
    renderHistory();
    $("modal").hidden = false;
    $("close").focus();
  } catch (e) {
    toast(e.message);
  }
};
$("close").onclick = () => {
  $("modal").hidden = true;
};
$("modal").onclick = (e) => {
  if (e.target === $("modal")) $("close").click();
};
document.onkeydown = (e) => {
  if (e.key === "Escape") $("close").click();
};
$("retry").onclick = $("retryAll").onclick = () => run(failures());
$("start").onclick = () => {
  if (busy) {
    controller.abort();
    $("start").disabled = true;
    $("start").textContent = "正在取消…";
  } else run();
};
function setBusy(flag) {
  busy = flag;
  for (const k of [
    "links",
    "clear",
    "paste",
    "choose",
    "reuse",
    "reset",
    "only",
    "zip",
    "history",
    "retry",
    "logout",
  ])
    $(k).disabled = flag;
  $("start").disabled = false;
  $("start").classList.toggle("cancel", flag);
  $("start").textContent = flag
    ? "取消下载"
    : parse().jobs.length > 1
      ? "批量下载"
      : "开始下载";
}
function cancelled() {
  if (controller.signal.aborted) throw new DOMException("已取消", "AbortError");
}
async function attempt(fn) {
  let err;
  for (let i = 0; i < 2; i++) {
    cancelled();
    try {
      return await fn();
    } catch (e) {
      cancelled();
      err = e;
      if (i === 0) await new Promise((r) => setTimeout(r, 650));
    }
  }
  throw err;
}
function clearBlobs() {
  urls.forEach((u) => URL.revokeObjectURL(u));
  urls = [];
  $("saves").replaceChildren();
}
function present(blob, name, auto = true) {
  const url = URL.createObjectURL(blob);
  urls.push(url);
  const block = el("div", "save"),
    title = el("div", "spacer"),
    a = el("a", "", auto ? "再次保存" : "保存到本机");
  title.className += " detail";
  title.append(
    el("b", "", name),
    el(
      "small",
      "",
      fmt(blob.size) + (auto ? " · 未弹出下载时请点再次保存" : ""),
    ),
  );
  a.href = url;
  a.download = name;
  block.append(title, a);
  if (navigator.canShare && navigator.share) {
    const data = { files: [new File([blob], name, { type: blob.type })] };
    if (navigator.canShare(data))
      block.append(
        btn("系统分享", async () => {
          try {
            await navigator.share(data);
          } catch (e) {
            if (e.name !== "AbortError") toast("系统分享失败，请使用保存按钮");
          }
        }),
      );
  }
  $("saves").append(block);
  if (auto) a.click();
}
async function exists(j) {
  if (!folder || j.device !== device || j.state !== "saved") return true;
  try {
    if (localStorage.getItem("xvFolder:" + key(j)) !== folder.name) return true;
  } catch {
    return true;
  }
  try {
    return (
      (await (await folder.getFileHandle(j.name)).getFile()).size === j.size
    );
  } catch (e) {
    return e.name !== "NotFoundError";
  }
}
async function freeName(name) {
  for (let i = 0; ; i++) {
    const next = i ? name.replace(/\.mp4$/, " (" + i + ").mp4") : name;
    try {
      await folder.getFileHandle(next);
    } catch (e) {
      if (e.name === "NotFoundError") return next;
      throw e;
    }
  }
}
class DiskError extends Error {}
async function transfer(j, ui, relay) {
  const ac = new AbortController(),
    stop = () => ac.abort(),
    signal = controller.signal;
  signal.addEventListener("abort", stop, { once: true });
  let timeout,
    writer,
    created,
    committed = false;
  const reset = () => {
    clearTimeout(timeout);
    timeout = setTimeout(stop, relay ? 35000 : 13000);
  };
  const route = relay ? "服务器中转" : "直连";
  ui.text.textContent = route + "连接中…";
  ui.progress.removeAttribute("value");
  try {
    cancelled();
    reset();
    const r = await fetch(relay ? API + "relay" : j.url, {
      signal: ac.signal,
      redirect: "error",
      cache: "no-store",
      credentials: relay ? "same-origin" : "omit",
      ...(relay
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-XV": "1" },
            body: JSON.stringify({ ticket: j.ticket }),
          }
        : {}),
    });
    if (
      r.status !== 200 ||
      !r.headers.get("Content-Type")?.toLowerCase().includes("video/mp4")
    )
      throw Error(route + "未返回 MP4");
    const total = Number(r.headers.get("Content-Length")) || 0;
    let count = 0,
      header = new Uint8Array(8),
      parts = [],
      stamp = 0;
    if (folder) {
      try {
        const name = await freeName(j.name);
        const handle = await folder.getFileHandle(name, { create: true });
        created = name;
        writer = await handle.createWritable();
      } catch {
        throw new DiskError("无法写入所选文件夹，请重新授权");
      }
    }
    const reader = r.body?.getReader?.();
    for (;;) {
      cancelled();
      reset();
      const { value, done } = reader
        ? await reader.read()
        : { value: new Uint8Array(await r.arrayBuffer()), done: false };
      if (done) break;
      if (count < 8) header.set(value.subarray(0, 8 - count), count);
      count += value.length;
      if (count >= 8 && String.fromCharCode(...header.slice(4)) !== "ftyp")
        throw Error("视频格式异常");
      if (writer) {
        try {
          await writer.write(value);
        } catch {
          throw new DiskError("写入失败，请检查剩余空间");
        }
      } else parts.push(value);
      if (Date.now() - stamp > 120) {
        stamp = Date.now();
        if (total) ui.progress.value = count / total;
        ui.text.textContent = [
          j.quality,
          route,
          fmt(count),
          total ? Math.floor((count * 100) / total) + "%" : "",
        ]
          .filter(Boolean)
          .join(" · ");
      }
      if (!reader) break;
    }
    clearTimeout(timeout);
    cancelled();
    if (count < 12 || (total && total !== count)) throw Error("视频未下载完整");
    if (writer) {
      try {
        await writer.close();
        committed = true;
      } catch {
        throw new DiskError("文件保存失败");
      }
    }
    return {
      route,
      size: count,
      name: created || j.name,
      blob: writer ? null : new Blob(parts, { type: "video/mp4" }),
    };
  } finally {
    clearTimeout(timeout);
    signal.removeEventListener("abort", stop);
    ac.abort();
    if (created && !committed) {
      if (writer) await writer.abort().catch(() => {});
      try {
        const f = await (await folder.getFileHandle(created)).getFile();
        if (!f.size) await folder.removeEntry(created);
      } catch {}
    }
  }
}
async function getVideo(j, ui) {
  if (!j.url) throw Error("该视频没有 MP4 版本");
  try {
    return await transfer(j, ui, false);
  } catch (e) {
    cancelled();
    if (e instanceof DiskError) throw e;
  }
  ui.text.textContent = "直连失败，切换服务器中转…";
  return attempt(() => transfer(j, ui, true));
}
async function makeZip(files) {
  const pieces = [];
  let error;
  const zip = new fflate.Zip((err, chunk) => {
    if (err) error = err;
    else pieces.push(new Blob([chunk]));
  });
  for (const file of files) {
    const part = new fflate.ZipPassThrough(file.result.name);
    zip.add(part);
    const blob = file.result.blob;
    for (let i = 0; i < blob.size; i += 1048576) {
      const bytes = new Uint8Array(
        await blob.slice(i, i + 1048576).arrayBuffer(),
      );
      part.push(bytes, i + bytes.length === blob.size);
      if (error) throw error;
    }
  }
  zip.end();
  if (error) throw error;
  return new Blob(pieces, { type: "application/zip" });
}
async function run(selected) {
  if (busy) return;
  const { jobs, invalid, duplicates } = parse(),
    groups = new Map();
  if (selected) {
    for (const j of selected) {
      if (!groups.has(j.post))
        groups.set(j.post, {
          post: j.post,
          numbers: new Set(),
          force: new Set(),
        });
      const group = groups.get(j.post);
      group.numbers.add(j.n);
      if (j.state !== "failed") group.force.add(j.n);
    }
  } else {
    for (const j of jobs)
      groups.set(j.post, {
        ...j,
        numbers: new Set([$("only").checked ? j.n : 0]),
        force: new Set(),
      });
  }
  if (!groups.size) {
    toast(selected ? "暂无失败项" : "请粘贴有效的 X 推文链接");
    return;
  }
  $("modal").hidden = true;
  controller = new AbortController();
  setBusy(true);
  $("queue").replaceChildren();
  clearBlobs();
  let done = 0,
    skips = 0,
    failed = 0,
    position = 0,
    unsynced = 0,
    index = 0,
    packed = [],
    fatal = "";
  if (!selected)
    for (const n of invalid)
      draw(
        "第 " + n + " 行",
        "链接格式有误，请修改后再试",
        $("queue"),
        "failed",
      );
  const native = harmony && window.xvArk;
  const pack = !!native || (!folder && $("zip").checked);
  async function record(j, state, note = "", size = 0, name = j.name || "") {
    const item = { post: j.post, n: j.n, state, note, size, name, device };
    try {
      await api("record", item);
      if (state === "resolved") records.delete(key(j));
      else records.set(key(j), item);
    } catch {
      unsynced++;
    }
  }
  async function failure(j, ui, reason) {
    ui.wrap.className = "result failed";
    ui.text.textContent = reason;
    if (ui.progress) ui.progress.remove();
    failed++;
    await record(j, "failed", reason);
  }
  async function finish({ j, ui, result }, zipped = false) {
    const { size, name, route } = result;
    const state = folder || native ? "saved" : "sent";
    const how = native
      ? "已保存到文件"
      : folder
        ? "已写入文件夹"
        : zipped
          ? "已交给浏览器 · ZIP"
          : "已交给浏览器";
    ui.wrap.className = "result " + state;
    ui.text.textContent = [j.quality, fmt(size), route, how].join(" · ");
    if (folder)
      try {
        localStorage.setItem("xvFolder:" + key(j), folder.name);
      } catch {}
    done++;
    await record(j, state, route + (zipped ? " · ZIP" : ""), size, name);
  }
  try {
    $("status").textContent = "正在同步历史…";
    await refresh();
    for (const g of groups.values()) {
      cancelled();
      position++;
      const label = g.line ? "第 " + g.line + " 行" : "重试 " + position;
      $("status").textContent =
        "推文 " + position + " / " + groups.size + " · 正在解析…";
      let items;
      try {
        items = (
          await attempt(() =>
            api("resolve", { post: g.post }, controller.signal),
          )
        ).items;
      } catch (e) {
        cancelled();
        for (const n of g.numbers) {
          const j = records.get(g.post + "/" + n) || { post: g.post, n };
          await failure(
            j,
            draw(label + " · " + g.post, "", $("queue")),
            e.message,
          );
        }
        continue;
      }
      const all = g.numbers.has(0);
      if (!all) items = items.filter((j) => g.numbers.has(j.n));
      for (const n of g.numbers)
        if (n && !items.some((j) => j.n === n)) {
          await failure(
            { post: g.post, n },
            draw(label + " · 视频 " + n, "", $("queue")),
            "指定的视频不存在",
          );
        }
      for (const j of items) {
        cancelled();
        const prev = records.get(key(j));
        const ui = draw(j.name, j.quality, $("queue"), "", ++index);
        if (
          prev &&
          prev.state !== "failed" &&
          !g.force.has(j.n) &&
          (await exists(prev))
        ) {
          skips++;
          ui.text.textContent = j.quality + " · 已下载，自动跳过";
          continue;
        }
        $("status").textContent =
          "推文 " +
          position +
          " / " +
          groups.size +
          " · 视频 " +
          j.n +
          " · 已完成 " +
          (done + packed.length);
        ui.progress = el("progress");
        ui.progress.max = 1;
        ui.detail.append(ui.progress);
        try {
          const result = await getVideo(j, ui);
          ui.progress.remove();
          if (pack) {
            packed.push({ j, ui, result });
            ui.text.textContent = result.route + " · 等待本机打包";
          } else {
            if (!folder) present(result.blob, result.name);
            await finish({ j, ui, result });
          }
        } catch (e) {
          cancelled();
          await failure(j, ui, e.message || "下载失败");
        }
      }
      if (all && records.has(g.post + "/0"))
        await record({ post: g.post, n: 0 }, "resolved");
    }
  } catch (e) {
    if (!controller.signal.aborted) fatal = e.message;
  }
  if (controller.signal.aborted)
    for (const p of $("queue").querySelectorAll("progress")) {
      p.previousElementSibling.textContent = "已取消";
      p.remove();
    }
  if (packed.length) {
    $("start").disabled = true;
    $("status").textContent = "正在本机保存…";
    const zipped = packed.length > 1;
    try {
      const blob = zipped ? await makeZip(packed) : packed[0].result.blob;
      const fileName = zipped
        ? "X-videos-" + Date.now() + ".zip"
        : packed[0].result.name;
      if (native) await native.offer(blob, fileName, controller.signal);
      else present(blob, fileName);
      for (const file of packed) await finish(file, zipped);
    } catch {
      for (const file of packed) {
        if (!native) present(file.result.blob, file.result.name, false);
        await failure(
          file.j,
          file.ui,
          native ? "未保存到文件，请重试" : "打包失败，请手动保存",
        );
      }
    }
  }
  const stats = [
    controller.signal.aborted ? "已取消" : "",
    fatal,
    done ? (folder || native ? "已保存 " : "已交给浏览器 ") + done + " 个" : "",
    skips ? "已跳过 " + skips + " 个" : "",
    failed ? "失败 " + failed + " 个" : "",
    !selected && duplicates ? "合并 " + duplicates + " 条重复链接" : "",
    !selected && invalid.length ? invalid.length + " 行格式错误" : "",
    unsynced ? "有 " + unsynced + " 条记录未同步" : "",
  ];
  $("status").textContent = stats.filter(Boolean).join(" · ") || "已完成";
  setBusy(false);
  buttons();
}
refresh()
  .then(() => restoreDirectory().catch(() => {}))
  .catch((e) => {
    gate(true);
    if (e.message !== "请先登录") $("authError").textContent = e.message;
  });

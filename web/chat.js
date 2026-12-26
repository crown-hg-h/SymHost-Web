"use strict";
const $ = (id) => document.getElementById(id),
  input = $("input"),
  flow = $("flow"),
  box = $("messages");
const el = (tag, cls = "", text = "") => {
  const n = document.createElement(tag);
  n.className = cls;
  n.textContent = text;
  return n;
};
const mobile = matchMedia("(max-width:750px)");
let sid = location.hash.slice(1),
  rows = [],
  token = "",
  rev = "",
  messages = [],
  timer,
  epoch = 0,
  online = false,
  posting = false,
  currentJob = {},
  failure = "",
  listKey = "",
  flowKey = "";
let request = "",
  pending = "",
  pendingCount = 0;
const drafts = new Map(),
  photoDrafts = new Map(),
  seenPhotos = new Map();
let photos = [],
  pendingPhotos = [],
  encoding = false;
const maxPhotos = 4;
const historyPhotos = new Map();
const watchPhotos = new IntersectionObserver(
  (entries) => {
    for (const entry of entries)
      if (entry.isIntersecting) {
        watchPhotos.unobserve(entry.target);
        entry.target.loadPhoto();
      }
  },
  { root: box, rootMargin: "180px" },
);
function openPhoto(src) {
  $("fullPhoto").src = src;
  $("viewer").showModal();
}
$("viewer").onclick = () => $("viewer").close();
$("viewer").onclose = () => $("fullPhoto").removeAttribute("src");
function attachment(ref, i) {
  const button = el("button", "enlarge", "加载图片…"),
    thread = sid;
  button.type = "button";
  button.setAttribute("aria-label", "查看图片 " + (i + 1));
  button.loadPhoto = async () => {
    if (button.disabled) return;
    button.disabled = true;
    try {
      let src = ref;
      if (!src.startsWith("data:image/")) {
        const k = thread + "-" + ref;
        let promise = historyPhotos.get(k);
        if (!promise) {
          promise = api(
            "state?" + new URLSearchParams({ sid: thread, image: ref }),
            null,
            true,
          )
            .then((r) => {
              if (!r.data?.startsWith("data:image/")) throw Error();
              return r.data;
            })
            .catch((err) => {
              historyPhotos.delete(k);
              throw err;
            });
          historyPhotos.set(k, promise);
          if (historyPhotos.size > 16)
            historyPhotos.delete(historyPhotos.keys().next().value);
        }
        src = await promise;
      }
      if (sid !== thread) return;
      const image = thumb(src, i);
      button.replaceChildren(image);
      button.onclick = () => openPhoto(src);
    } catch {
      button.textContent = "图片加载失败，点此重试";
      button.onclick = button.loadPhoto;
    } finally {
      button.disabled = false;
    }
  };
  if (ref.startsWith("data:image/")) button.loadPhoto();
  else watchPhotos.observe(button);
  return button;
}
function thumb(src, idx) {
  const image = el("img");
  image.alt = "图片 " + (idx + 1);
  image.src = src;
  return image;
}
function preview() {
  $("photos").hidden = !photos.length;
  $("photos").replaceChildren(
    ...photos.map((src, i) => {
      const tile = el("div", "photo"),
        remove = el("button", "", "×");
      remove.type = "button";
      remove.setAttribute("aria-label", "移除图片 " + (i + 1));
      remove.onclick = () => {
        if (posting || encoding) return;
        photos.splice(i, 1);
        preview();
        failure = "";
        update();
      };
      const img = thumb(src, i);
      img.onclick = () => openPhoto(src);
      tile.append(img, remove);
      return tile;
    }),
  );
}
async function readPhoto(file) {
  if (
    !/^image\/(jpeg|png|webp|heic|heif)$/i.test(file.type) ||
    file.size > 25 * 1024 * 1024
  )
    throw Error("请选择 25 MB 以内的照片或截图。");
  const img = new Image();
  try {
    img.src = await new Promise((ok, fail) => {
      const r = new FileReader();
      r.onload = () => ok(r.result);
      r.onerror = fail;
      r.readAsDataURL(file);
    });
    await img.decode();
    if (!img.naturalWidth || img.naturalWidth * img.naturalHeight > 65000000)
      throw Error();
    const canvas = document.createElement("canvas");
    for (const [limit, quality] of [
      [1568, 0.9],
      [1440, 0.8],
      [1152, 0.72],
      [900, 0.66],
    ]) {
      const scale = Math.min(
        1,
        limit / Math.max(img.naturalWidth, img.naturalHeight),
      );
      canvas.width = Math.max(1, Math.round(scale * img.naturalWidth));
      canvas.height = Math.max(1, Math.round(scale * img.naturalHeight));
      const c = canvas.getContext("2d");
      c.fillStyle = "white";
      c.fillRect(0, 0, canvas.width, canvas.height);
      c.drawImage(img, 0, 0, canvas.width, canvas.height);
      const data = canvas.toDataURL("image/jpeg", quality);
      if (data.startsWith("data:image/jpeg;base64,") && data.length < 1220000)
        return data;
    }
    throw Error();
  } catch {
    throw Error("这张图片无法读取，请换用 JPG、PNG 或 WebP。");
  }
}
async function addPhotos(files) {
  if (posting || encoding || input.disabled || !files.length) return;
  if (photos.length + files.length > maxPhotos) {
    failure = "每次最多发送 4 张图片。";
    update();
    return;
  }
  const target = sid,
    group = photos;
  encoding = true;
  failure = "";
  update();
  try {
    for (const f of files) {
      const data = await readPhoto(f);
      if (target !== sid || group !== photos) break;
      photos.push(data);
      preview();
    }
  } catch (e) {
    if (target === sid) failure = e.message;
  } finally {
    encoding = false;
    update();
  }
}
$("attach").onclick = () => $("picker").click();
$("picker").onchange = (e) => {
  const files = Array.from(e.target.files);
  e.target.value = "";
  addPhotos(files);
};
input.onpaste = (e) => {
  const files = Array.from(e.clipboardData?.files || []);
  if (files.length) {
    e.preventDefault();
    addPhotos(files);
  }
};
for (const name of ["dragover", "dragleave", "drop"])
  document.addEventListener(name, (e) => {
    if (!e.dataTransfer?.types.includes("Files")) return;
    e.preventDefault();
    $("composer").classList.toggle("dragging", name === "dragover");
    if (name === "drop" && sid) addPhotos(Array.from(e.dataTransfer.files));
  });
function photoKey(m) {
  return JSON.stringify([sid, m.time, m.text]);
}

const tools = { codex: "Codex", claude: "Claude Code", agy: "Antigravity" };
let tool = "",
  filter = "",
  projects = [],
  projectKey = "",
  defaultProject = "",
  agyOnline = false;
function updateProjects(d) {
  projects = d.projects;
  defaultProject = d.defaultProject;
  agyOnline = d.agyOnline;
  const key = JSON.stringify(projects);
  if (key === projectKey) return;
  projectKey = key;
  const previous = $("project").value;
  const choices = projects.map((p) => {
    const opt = new Option(p.name, p.id);
    opt.title = p.path;
    return opt;
  });
  $("filter").replaceChildren(
    new Option("全部项目", ""),
    new Option("未关联项目", "-"),
    ...choices,
  );
  $("project").replaceChildren(...choices.map((o) => o.cloneNode(true)));
  if (!projects.some((p) => p.id === filter) && filter !== "-") filter = "";
  $("filter").value = filter;
  $("project").value = projects.some((p) => p.id === previous)
    ? previous
    : defaultProject;
}
function filtered() {
  const q = $("search").value.toLowerCase().trim();
  return rows.filter(
    (r) =>
      (!tool || r.provider === tool) &&
      (!filter || (r.projectId || "-") === filter) &&
      (r.title + " " + r.project + " " + tools[r.provider])
        .toLowerCase()
        .includes(q),
  );
}
function newChat(provider, project) {
  if (posting || (currentJob.state === "running" && sid === "new")) return;
  $("provider").value = provider || "codex";
  $("project").value = project || defaultProject;
  go("new");
  input.focus();
}
function pick() {
  if (posting) return;
  for (const b of $("tools").children)
    b.setAttribute("aria-pressed", String(b.dataset.tool === tool));
  const hits = filtered();
  if (!mobile.matches && !hits.some((r) => r.sid === sid)) {
    if (hits.length) go(hits[0].sid, true);
    else newChat(tool, filter === "-" ? "" : filter);
  } else renderList();
}
$("tools").onclick = (e) => {
  if (e.target.dataset.tool === undefined || posting) return;
  tool = e.target.dataset.tool;
  pick();
};
$("filter").onchange = () => {
  filter = $("filter").value;
  pick();
};
$("provider").onchange = $("project").onchange = () => {
  failure = "";
  update();
};
$("same").onclick = () => {
  const r = selected();
  if (r) newChat(r.provider, r.projectId);
};
function theme(dark) {
  document.documentElement.classList.toggle("dark", dark);
  $("theme")
    .querySelector("use")
    .setAttribute("href", dark ? "#i-sun" : "#i-moon");
}
theme(localStorage.getItem("chat-theme") === "dark");
$("theme").onclick = () => {
  const d = !document.documentElement.classList.contains("dark");
  theme(d);
  localStorage.setItem("chat-theme", d ? "dark" : "light");
};
function age(t) {
  const mins = Math.floor((Date.now() - t) / 60000);
  if (mins < 1) return "刚刚";
  if (mins < 60) return mins + " 分钟前";
  if (mins < 1440) return Math.floor(mins / 60) + " 小时前";
  return new Date(t).toLocaleDateString("zh-CN", {
    month: "short",
    day: "numeric",
  });
}
function renderList() {
  const key = JSON.stringify([
    sid,
    tool,
    filter,
    rows,
    $("search").value,
    Math.floor(Date.now() / 60000),
  ]);
  if (key === listKey) return;
  listKey = key;
  const q = $("search").value.toLowerCase().trim();
  const hits = filtered();
  const parts = document.createDocumentFragment();
  const bucket = (r) =>
    r.waiting
      ? "waiting"
      : r.busy
        ? "live"
        : r.sid !== sid &&
            +localStorage.getItem("read-" + r.sid) > 0 &&
            +localStorage.getItem("read-" + r.sid) < r.updated
          ? "fresh"
          : "history";
  for (const [type, label] of [
    ["waiting", "等待确认"],
    ["fresh", "已完成 · 待查看"],
    ["live", "正在运行"],
    ["history", "历史会话"],
  ]) {
    const group = hits.filter((r) => bucket(r) === type);
    if (!group.length) continue;
    const head = el("h3", type, label);
    head.append(el("span", "", group.length));
    parts.append(head);
    for (const r of group) {
      const b = el("button", "row " + type + (r.sid === sid ? " current" : ""));
      const line = el("div", "rowhead");
      line.append(
        el("b", "", r.title),
        el(
          "time",
          "",
          type === "waiting"
            ? "待确认"
            : type === "live"
              ? "运行中"
              : type === "fresh"
                ? "已完成"
                : age(r.updated),
        ),
      );
      const detail = el("span", "detail");
      detail.append(
        el("span", "tool " + r.provider, tools[r.provider]),
        document.createTextNode(r.project + (r.readonly ? " · 仅查看" : "")),
      );
      b.append(line, detail);
      b.title = r.title;
      b.onclick = () => go(r.sid);
      parts.append(b);
    }
  }
  if (!hits.length)
    parts.append(
      el("div", "empty", q ? "没有匹配的会话" : "此范围暂无会话，点右上角新建"),
    );
  $("threads").replaceChildren(parts);
}
function latest() {
  box.scrollTop = box.scrollHeight;
}
function renderMessages() {
  const tail = messages.slice(Math.min(pendingCount, 119));
  const showPending =
    pending &&
    !tail.some((m) => m.role === "user" && m.text.trim() === pending);
  const k = sid + rev + (showPending ? pending + currentJob.state : "");
  if (k === flowKey) return;
  const follow =
    !flowKey ||
    box.scrollHeight - box.scrollTop - box.clientHeight < 120 ||
    showPending;
  flowKey = k;
  watchPhotos.disconnect();
  const fragment = document.createDocumentFragment();
  let date = "";
  const data = showPending
    ? [...messages, { role: "user", text: pending, time: "" }]
    : messages;
  for (const m of data) {
    if (m.time && date !== m.time.slice(0, 10)) {
      date = m.time.slice(0, 10);
      fragment.append(el("div", "date", date));
    }
    const article = el("article", m.role === "user" ? "user" : "assistant"),
      p = el("div", "bubble");
    const images =
      m.role === "user" &&
      (m.time
        ? m.images?.length
          ? m.images
          : seenPhotos.get(photoKey(m))
        : pendingPhotos);
    if (images?.length) {
      const strip = el("div", "sent-images");
      strip.append(...images.map(attachment));
      p.append(strip);
    }
    const content = el("div");
    format(content, m.text);
    p.append(content);
    article.append(
      p,
      el(
        "time",
        "",
        m.time
          ? m.time.slice(11, 16)
          : currentJob.state === "queued"
            ? "已排队"
            : "正在发送…",
      ),
    );
    fragment.append(article);
  }
  if (!data.length)
    fragment.append(
      el(
        "div",
        "empty",
        sid === "new"
          ? "输入消息，开始一段新对话。"
          : rev
            ? "暂无可展示的文字消息。"
            : "正在读取会话…",
      ),
    );
  flow.replaceChildren(fragment);
  if (follow) requestAnimationFrame(latest);
}
const selected = () => rows.find((r) => r.sid === sid);
const original = () =>
  !!selected()?.canShare && $("shareMode").value === "original";
const waitingForDesktop = () =>
  ["submitting", "queued"].includes(currentJob.state);
const confirmedDesktop = new Set();
$("shareMode").onchange = () => {
  failure = "";
  update();
};
function update() {
  const row = selected(),
    waiting = !!row?.waiting,
    running = !waiting && currentJob.state === "running",
    busy = running || !!row?.busy;
  const engine = row?.provider || $("provider").value;
  const queued = currentJob.state === "queued",
    linking = waitingForDesktop();
  const linked = original() || linking;
  $("shareMode").hidden = !row?.canShare && !linking;
  $("shareMode").disabled = linking || posting;
  const project = projects.find(
    (p) => p.id === (row ? row.projectId : $("project").value),
  );
  const isNew = sid === "new",
    readOnly = row?.readonly || (isNew && engine === "agy" && !agyOnline);
  $("setup").hidden = !isNew;
  $("scope").hidden = !sid;
  $("same").hidden = isNew || !row?.projectId;
  $("path").textContent = project
    ? isNew
      ? project.path
      : project.name
    : "未关联项目";
  $("path").title = project?.path || "";
  $("provider").disabled = $("project").disabled = running || posting;
  input.disabled = !!readOnly || waiting;
  input.placeholder = waiting
    ? "请在桌面端处理"
    : readOnly
      ? "此会话仅可查看"
      : "给 " + tools[engine] + " 发消息";
  $("hint").textContent = readOnly
    ? engine === "agy" && !agyOnline
      ? "请打开 Antigravity 桌面端。"
      : "仅有本地记录，可在此项目新建对话。"
    : engine === "agy"
      ? "沿用反重力桌面端权限，项目作为工作目录提示。"
      : tools[engine] + " 只读对话 · Shift + Enter 换行";
  $("title").textContent =
    row?.title || (sid && sid !== "new" ? "会话不可用" : "新对话");
  $("state").textContent = !online
    ? "正在重新连接"
    : waiting
      ? "等待确认"
      : busy
        ? running
          ? tools[engine] + " 正在回复…"
          : "桌面端运行中"
        : tools[engine];
  $("state").classList.toggle("running", busy);
  $("online").textContent = online ? "本机已连接" : "连接中";
  $("online").classList.toggle("good", online);
  const error = failure || currentJob.error;
  $("notice").textContent =
    error ||
    (!online
      ? "正在连接本机总控台…"
      : posting
        ? "正在提交…"
        : running
          ? "正在生成回复…"
          : busy
            ? "桌面端正在处理这条会话，完成后可继续发送。"
            : currentJob.state === "stopped"
              ? currentJob.shared
                ? "排队消息已撤回。"
                : "已停止本次回复。"
              : "");
  if (waiting)
    $("notice").textContent =
      "等待确认或补充输入，请在 Mac 的 Antigravity 桌面端处理。网页不会自动批准。";
  $("notice").classList.toggle("bad", !!error || waiting);
  const fork = !!row?.occupied && !running && !linked;
  if (linked) {
    $("hint").textContent = "沿用 Codex 桌面权限 · 需要审批时请在 Mac 上处理";
    if (online)
      $("state").textContent = linking
        ? "等待桌面端接收"
        : busy
          ? "Codex · 桌面端运行中"
          : "Codex · 原会话同步";
  }
  $("attach").disabled =
    input.disabled ||
    encoding ||
    posting ||
    running ||
    linking ||
    photos.length >= maxPhotos;
  if (!error && !waiting && online && !posting) {
    if (linking)
      $("notice").textContent = queued
        ? "排队中 · 接收前可撤回，已接收的消息请在桌面端处理"
        : "正在发往原会话…";
    else if (encoding) $("notice").textContent = "正在处理图片…";
    else if (linked)
      $("notice").textContent = busy
        ? "桌面端正在处理 · 新消息将排队"
        : "与桌面端共用原会话";
    else if (fork)
      $("notice").textContent = "桌面端占用中 · 发送前可选择在分支中继续";
    else if (photos.length && !running)
      $("notice").textContent = "已选 " + photos.length + " / 4 张图片";
  }
  $("notice").classList.toggle("fork", fork && !error);
  $("notice").classList.toggle("linked", linked && !error && !failure);
  const send = $("send");
  send.classList.toggle("stop", running);
  send.classList.toggle("withdraw", queued);
  send
    .querySelector("use")
    .setAttribute("href", running ? "#i-stop" : queued ? "#i-back" : "#i-up");
  send.title = running
    ? "停止生成"
    : queued
      ? "撤回排队消息"
      : fork
        ? "在分支中继续"
        : linked
          ? "发送至原会话"
          : "发送";
  send.setAttribute("aria-label", send.title);
  send.disabled =
    posting ||
    !online ||
    waiting ||
    !sid ||
    currentJob.state === "submitting" ||
    (!running &&
      !queued &&
      (encoding ||
        readOnly ||
        (busy && !fork && !linked) ||
        (!input.value.trim() && !photos.length) ||
        (!row && sid !== "new")));
}
function size() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 150) + "px";
}
function go(id, replace = false) {
  if (posting) return;
  if (sid === "new" && input.value.trim() && id !== "new")
    drafts.set("new", input.value);
  else if (sid !== "new") drafts.set(sid, input.value);
  if (photos.length) photoDrafts.set(sid, photos);
  else photoDrafts.delete(sid);
  photos = photoDrafts.get(id) || [];
  pendingPhotos = [];
  preview();
  $("shareMode").value = "original";
  sid = id;
  rev = "";
  messages = [];
  flowKey = "";
  request = "";
  pending = "";
  failure = "";
  currentJob = {};
  history[replace ? "replaceState" : "pushState"](
    null,
    "",
    location.pathname + (id ? "#" + id : ""),
  );
  input.value = drafts.get(sid) || "";
  document.body.classList.toggle("chatting", !!sid);
  size();
  renderList();
  renderMessages();
  update();
  refresh();
}
async function api(action, data, photo = false) {
  const headers = { "X-SymHost": "chat-v1" };
  if (photo) headers["X-Chat-Token"] = token;
  const opts = {
    headers,
    cache: "no-store",
    signal: AbortSignal.timeout(data?.images?.length ? 65000 : 20000),
  };
  if (data) {
    headers["Content-Type"] = "application/json";
    headers["X-Chat-Token"] = token;
    opts.method = "POST";
    opts.body = JSON.stringify(data);
  }
  const r = await fetch("/api/codex-chat/" + action, opts);
  if (r.status === 413) throw Error("图片过大，请减少数量。");
  if (r.status === 401) throw Error("登录已失效，请重新登录。");
  const d = await r.json().catch(() => {
    throw Error("服务暂时不可用，请检查网络连接。");
  });
  if (!r.ok) throw Error(d.error || "请求未完成。");
  return d;
}
async function refresh() {
  clearTimeout(timer);
  const my = ++epoch;
  try {
    const d = await api("state?" + new URLSearchParams({ sid, rev, request }));
    if (my !== epoch) return;
    online = true;
    rows = d.threads;
    token = d.token;
    updateProjects(d);
    if (!sid && !mobile.matches) {
      go(rows[0]?.sid || "new", true);
      return;
    }
    if (
      request &&
      d.job.request === request &&
      d.job.key !== sid &&
      d.job.key &&
      d.job.key !== "new" &&
      rows.some((r) => r.sid === d.job.key)
    ) {
      drafts.delete(sid);
      photoDrafts.delete(sid);
      sid = d.job.key;
      currentJob = d.job;
      messages = [];
      pendingCount = 0;
      const row = selected();
      if (tool && tool !== row.provider) tool = row.provider;
      if (filter && filter !== row.projectId) {
        filter = row.projectId || "";
        $("filter").value = filter;
      }
      for (const b of $("tools").children)
        b.setAttribute("aria-pressed", String(b.dataset.tool === tool));
      history.replaceState(null, "", location.pathname + "#" + sid);
      rev = "";
      flowKey = "";
      return;
    }
    currentJob = d.job;
    if (sid && sid !== "new" && !selected()) {
      if (!failure) failure = "该会话暂不可用，请从列表重新选择。";
      messages = [];
      rev = "";
      flowKey = "";
      flow.replaceChildren(el("div", "empty", "找不到会话"));
      $("title").textContent = "会话不可用";
      renderList();
      update();
      return;
    }
    if (d.messages) {
      messages = d.messages;
      rev = d.rev;
    }
    if (pendingPhotos.length && pending) {
      const sent = messages
        .slice(Math.min(pendingCount, 119))
        .find((m) => m.role === "user" && m.text.trim().endsWith(pending));
      if (sent) {
        seenPhotos.set(photoKey(sent), pendingPhotos);
        if (seenPhotos.size > 10)
          seenPhotos.delete(seenPhotos.keys().next().value);
      }
    }
    if (
      sid === "new" &&
      d.job.key &&
      d.job.key !== "new" &&
      d.job.state === "done" &&
      !rows.some((r) => r.sid === d.job.key) &&
      Date.now() - d.job.end * 1000 > 15000
    ) {
      pending = "";
      request = "";
      failure = "已发送，暂未读到新会话。请刷新列表后查看。";
    }
    if (selected() && !selected().busy && !document.hidden)
      localStorage.setItem("read-" + sid, selected().updated);
    if (
      !waitingForDesktop() &&
      currentJob.state !== "running" &&
      currentJob.state &&
      !(sid === "new" && d.job.key !== "new" && d.job.state === "done")
    ) {
      const restore =
        currentJob.state === "failed" ||
        (currentJob.shared && currentJob.state === "stopped");
      if (restore && pending && !input.value) {
        input.value = pending;
        size();
      }
      if (restore && pendingPhotos.length && !photos.length) {
        photos = pendingPhotos;
        preview();
      }
      pendingPhotos = [];
      pending = "";
      request = "";
    }
    renderList();
    renderMessages();
  } catch (e) {
    if (my === epoch) online = false;
  } finally {
    if (my === epoch) {
      update();
      timer = setTimeout(
        refresh,
        document.hidden
          ? 8000
          : currentJob.state === "running" ||
              pending ||
              waitingForDesktop() ||
              selected()?.busy
            ? 1000
            : selected()?.canShare
              ? 1800
              : 3000,
      );
    }
  }
}
$("composer").onsubmit = async (e) => {
  e.preventDefault();
  if ($("send").disabled) return;
  clearTimeout(timer);
  epoch++;
  posting = true;
  failure = "";
  update();
  try {
    if (currentJob.state === "running" || currentJob.state === "queued") {
      if (
        currentJob.state === "queued" &&
        !confirm("撤回仍在排队的这条消息？已经开始的桌面任务不会中断。")
      )
        return;
      await api("stop", { sid: currentJob.key, request: currentJob.request });
    } else {
      const text = input.value.trim() || "请分析所附图片。";
      const shared = original();
      const fork = !!selected()?.occupied && !shared;
      if (shared && !confirmedDesktop.has(sid)) {
        if (
          !confirm(
            "发送到 Codex 原会话？消息会同步到 Mac，并沿用桌面端的文件、命令和插件权限。当前任务未结束时，消息会排队。",
          )
        )
          return;
        confirmedDesktop.add(sid);
      }
      if (
        fork &&
        !confirm(
          "Codex 桌面端正在占用这条会话。要从当前上下文创建分支并发送吗？分支会单独显示，后续消息不会写入原会话。",
        )
      )
        return;
      const id =
        crypto.randomUUID?.() ||
        "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
          (
            +c ^
            (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (+c / 4)))
          ).toString(16),
        );
      const provider = selected()?.provider || $("provider").value;
      const project = selected()?.projectId ?? $("project").value;
      if (
        provider === "agy" &&
        !confirm(
          "将发送到 Antigravity 桌面端，沿用它的工具与文件权限。继续发送吗？",
        )
      )
        return;
      const images = photos.map((src) => src.split(",")[1]);
      const result = await api("send", {
        sid,
        text,
        request: id,
        provider,
        project,
        images,
        fork,
        shared,
        confirmNative: shared || provider === "agy",
      });
      pendingPhotos = photos;
      photos = [];
      photoDrafts.delete(sid);
      preview();
      request = id;
      pending = text;
      pendingCount = messages.length;
      currentJob = result;
      if (input.value.trim() === text) input.value = "";
      drafts.delete(sid);
      size();
      renderMessages();
      latest();
    }
  } catch (err) {
    failure = ["TimeoutError", "TypeError", "AbortError"].includes(err.name)
      ? "连接中断，请先检查聊天记录，避免重复发送。"
      : err.message || "发送失败，请检查连接。";
  } finally {
    posting = false;
    update();
    refresh();
  }
};
input.oninput = () => {
  size();
  update();
};
input.onkeydown = (e) => {
  if (
    e.key === "Enter" &&
    !e.isComposing &&
    e.keyCode !== 229 &&
    !e.shiftKey &&
    !mobile.matches
  ) {
    e.preventDefault();
    if (currentJob.state !== "running" && !waitingForDesktop())
      $("composer").requestSubmit();
  }
};
$("back").onclick = () => go("");
$("latest").onclick = latest;
$("search").oninput = renderList;
$("create").onclick = () =>
  newChat(
    tool || selected()?.provider || "codex",
    filter && filter !== "-" ? filter : defaultProject,
  );
window.onpopstate = () => go(location.hash.slice(1), true);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !posting) refresh();
});
mobile.onchange = () => {
  if (!posting) refresh();
};
document.body.classList.toggle("chatting", !!sid);
refresh();

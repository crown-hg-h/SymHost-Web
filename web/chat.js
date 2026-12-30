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
  privateRuns = {},
  projectFiles = {},
  timer,
  epoch = 0,
  online = false,
  connectionError = "",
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
  const button = el("button", "enlarge", tr("加载图片…")),
    thread = sid;
  button.type = "button";
  button.setAttribute("aria-label", tr("查看图片") + " " + (i + 1));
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
      button.textContent = tr("图片加载失败，点此重试");
      button.onclick = button.loadPhoto;
    } finally {
      button.disabled = false;
    }
  };
  if (ref.startsWith("data:image/")) button.loadPhoto();
  else watchPhotos.observe(button);
  return button;
}
const panel = $("imagePanel"),
  panelPhoto = $("panelPhoto"),
  stage = $("imageStage");
let panelTrigger = null,
  zoom = 1;
function resizePhoto(factor, x, y) {
  const bounds = panelPhoto.getBoundingClientRect();
  const cx =
    x ??
    (stage.clientWidth / 2 - bounds.left + stage.getBoundingClientRect().left) /
      bounds.width;
  const cy =
    y ??
    (stage.clientHeight / 2 - bounds.top + stage.getBoundingClientRect().top) /
      bounds.height;
  zoom = Math.min(6, Math.max(1, factor));
  panelPhoto.style.width = zoom * 100 + "%";
  panelPhoto.style.maxHeight = zoom === 1 ? "100%" : "none";
  panelPhoto.style.cursor = zoom === 1 ? "zoom-in" : "zoom-out";
  $("shrinkImage").disabled = zoom === 1;
  $("growImage").disabled = zoom === 6;
  $("fitImage").textContent =
    zoom === 1 ? tr("适应窗口") : Math.round(zoom * 100) + "%";
  stage.scrollLeft = panelPhoto.width * cx - stage.clientWidth / 2;
  stage.scrollTop = panelPhoto.height * cy - stage.clientHeight / 2;
}
$("shrinkImage").onclick = () => resizePhoto(zoom - 0.5);
$("growImage").onclick = () => resizePhoto(zoom + 0.5);
$("fitImage").onclick = () => resizePhoto(1);
$("expandImage").onclick = () => openPhoto(panelPhoto.src);
panelPhoto.onclick = (e) =>
  resizePhoto(
    zoom === 1 ? 2.5 : 1,
    e.offsetX / panelPhoto.width,
    e.offsetY / panelPhoto.height,
  );
function clearPhoto() {
  if (panelPhoto.src) URL.revokeObjectURL(panelPhoto.src);
  panelPhoto.removeAttribute("src");
  $("saveImage").removeAttribute("href");
  panelPhoto.hidden = $("saveImage").hidden = $("imageTools").hidden = true;
}
function closePreview() {
  if (panel.hidden) return;
  const top = panelTrigger.getBoundingClientRect().top;
  clearPhoto();
  panel.hidden = true;
  document.querySelector("main").inert = false;
  if (panelTrigger.isConnected) {
    box.scrollTop += panelTrigger.getBoundingClientRect().top - top;
    panelTrigger.focus({ preventScroll: true });
  }
  panelTrigger = null;
}
$("closePanel").onclick = closePreview;
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open]"))
    closePreview();
});
mobile.addEventListener("change", () => {
  document.querySelector("main").inert = mobile.matches && !panel.hidden;
});
async function showPreview(trigger, file, load) {
  const top = trigger.getBoundingClientRect().top;
  panelTrigger = trigger;
  clearPhoto();
  panel.hidden = false;
  document.querySelector("main").inert = mobile.matches;
  $("imageName").textContent = $("imageName").title = file.name;
  $("imageStatus").textContent = tr("加载图片…");
  $("closePanel").focus({ preventScroll: true });
  box.scrollTop += trigger.getBoundingClientRect().top - top;
  try {
    const blob = await load();
    if (panelTrigger !== trigger) return;
    const src = URL.createObjectURL(blob);
    panelPhoto.src = src;
    panelPhoto.alt = file.name;
    await panelPhoto.decode();
    if (panelPhoto.src !== src) return;
    $("imageStatus").textContent = "";
    $("saveImage").href = src;
    $("saveImage").download = file.name;
    panelPhoto.hidden = $("saveImage").hidden = $("imageTools").hidden = false;
    resizePhoto(1);
  } catch {
    if (panelTrigger !== trigger) return;
    clearPhoto();
    $("imageStatus").textContent = tr("无法预览这张图片。");
  }
}
function projectFile(href, file, title) {
  const image = file.image;
  const button = el("button", image ? "projectPreview" : "projectDownload");
  const thread = sid;
  button.type = "button";
  button.title = file.name;
  const fetchFile = async () => {
    const query = new URLSearchParams({ sid: thread, file: href });
    const res = await fetch("/api/codex-chat/state?" + query, {
      headers: { "X-SymHost": "chat-v1", "X-Chat-Token": token },
    });
    if (!res.ok || !res.headers.has("Content-Disposition")) throw Error();
    return res.blob();
  };
  if (!image) {
    if (!title) button.textContent = file.name;
    button.onclick = async () => {
      button.disabled = true;
      try {
        const link = el("a");
        link.href = URL.createObjectURL(await fetchFile());
        link.download = file.name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      } catch {
        button.textContent = tr("附件不可用。");
      } finally {
        button.disabled = false;
      }
    };
    return button;
  }
  let pendingImage;
  function load() {
    if (!pendingImage)
      pendingImage = fetchFile().catch((err) => {
        pendingImage = null;
        throw err;
      });
    return pendingImage;
  }
  button.setAttribute("aria-controls", "imagePanel");
  button.onclick = (e) => showPreview(e.currentTarget, file, load);
  button.textContent = title || file.name;
  button.setAttribute(
    "aria-label",
    tr("查看图片") + " " + (title || file.name),
  );
  button.loadPhoto = async () => {
    button.disabled = true;
    try {
      const src = URL.createObjectURL(await load());
      if (!button.isConnected) {
        URL.revokeObjectURL(src);
        return;
      }
      const img = el("img");
      img.alt = title || file.name;
      img.src = src;
      img.onerror = () => {
        pendingImage = null;
        URL.revokeObjectURL(src);
        button.textContent = tr("图片加载失败，点此重试");
        button.onclick = button.loadPhoto;
      };
      button.replaceChildren(img);
      button.onclick = (e) => showPreview(e.currentTarget, file, load);
    } catch {
      button.textContent = tr("图片加载失败，点此重试");
      button.onclick = button.loadPhoto;
    } finally {
      button.disabled = false;
    }
  };
  return button;
}

function thumb(src, idx) {
  const image = el("img");
  image.alt = tr("图片") + " " + (idx + 1);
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
      remove.setAttribute("aria-label", tr("移除图片") + " " + (i + 1));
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
    throw Error(tr("请选择 25 MB 以内的照片或截图。"));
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
    throw Error(tr("这张图片无法读取，请换用 JPG、PNG 或 WebP。"));
  }
}
async function addPhotos(files) {
  if (posting || encoding || input.disabled || !files.length) return;
  if (sid.startsWith("group-")) {
    failure = tr("群聊暂只支持文字消息。");
    update();
    return;
  }
  if (photos.length + files.length > maxPhotos) {
    failure = tr("每次最多发送 4 张图片。");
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

const tools = {
  codex: "Codex",
  claude: "Claude Code",
  agy: "Antigravity",
  get group() {
    return tr("群聊");
  },
};
let tool = "",
  filter = "",
  projects = [],
  projectKey = "",
  defaultProject = "",
  agyOnline = false;
function updateProjects(d) {
  permissions = d.permissionModes;
  projects = d.projects;
  defaultProject = d.defaultProject;
  agyOnline = d.agyOnline;
  const key = JSON.stringify([document.documentElement.lang, projects]);
  if (key === projectKey) return;
  projectKey = key;
  const previous = $("project").value;
  const choices = projects.map((p) => {
    const opt = new Option(projectLabel(p.name), p.id);
    opt.title = p.path;
    return opt;
  });
  $("filter").replaceChildren(
    new Option(tr("全部项目"), ""),
    new Option(tr("未关联项目"), "-"),
    ...choices,
  );
  $("project").replaceChildren(...choices.map((o) => o.cloneNode(true)));
  if (!projects.some((p) => p.id === filter) && filter !== "-") filter = "";
  $("filter").value = filter;
  $("project").value = projects.some((p) => p.id === previous)
    ? previous
    : defaultProject;
}
let permissions = {}, codexSoloPermission;
const modelLists = new Map();
const effortLabels = {
  none: "关闭",
  minimal: "极低",
  low: "低",
  medium: "中",
  high: "高",
  xhigh: "很高",
  max: "最大",
  ultra: "极高",
  persistent: "持续",
};
async function loadModels(card, provider, member = {}) {
  const saved = member.model || "";
  const permission = card.querySelector(".permission");
  const modes = permissions[provider];
  permission.replaceChildren(
    ...Object.entries(modes).map(([id, [label]]) => new Option(tr(label), id)),
  );
  permission.value =
    member.permission ?? (provider === "codex" ? "on-request" : "default");
  const speed = card.querySelector(".speed");
  const effort = card.querySelector(".effort");
  const tuning = card.querySelector(".tuning");
  speed.options[0].text = provider === "codex" ? tr("标准") : tr("默认");
  speed.options[1].hidden = provider === "codex";
  let choices = {};
  const menu = card.querySelector(".memberModel");
  const custom = card.querySelector(".modelId");
  const note = card.querySelector(".modelNote");
  const desktop = provider === "agy";
  menu.replaceChildren(
    new Option(desktop ? tr("桌面默认（网关）") : tr("工具默认"), ""),
  );
  if (saved) menu.add(new Option(saved, saved));
  menu.add(new Option(tr("自定义模型 ID…"), ":custom"));
  menu.value = saved;
  custom.value = "";
  function showNote() {
    const managed = !!permission.value;
    card.querySelector(".permissionNote").textContent = tr(
      modes[permission.value][1],
    );
    if (desktop)
      menu.options[0].text = managed ? tr("CLI 默认") : tr("桌面默认（网关）");
    note.textContent =
      speed.value === "fast"
        ? tr("快速模式可能消耗更多额度。")
        : desktop && (menu.value || managed)
          ? tr("通过本机 agy CLI 发言。")
          : desktop && !agyOnline
            ? tr("网关离线，请选择一个 CLI 模型。")
            : "";
    note.hidden = !note.textContent;
  }
  function updateModel(savedSpeed = "", savedEffort = "") {
    custom.hidden = menu.value !== ":custom";
    custom.required = !custom.hidden;
    const model = choices[menu.value];
    const codexDefault = provider === "codex" && !menu.value;
    speed.value = savedSpeed;
    speed.parentElement.hidden = !(model?.fast || codexDefault || savedSpeed);
    const levels =
      model?.efforts ||
      (codexDefault ? ["low", "medium", "high", "xhigh"] : []);
    const defaultEffort = tr(effortLabels[model?.defaultEffort]);
    effort.replaceChildren(
      new Option(
        defaultEffort ? tr("默认") + " · " + defaultEffort : tr("默认"),
        "",
      ),
    );
    for (const level of levels)
      effort.add(new Option(tr(effortLabels[level]) || level, level));
    if (savedEffort && !levels.includes(savedEffort))
      effort.add(
        new Option(tr(effortLabels[savedEffort]) || savedEffort, savedEffort),
      );
    effort.value = savedEffort;
    effort.onchange = null;
    // Antigravity encodes effort in its model ID. Only offer listed variants.
    const variant =
      desktop && menu.value.match(/^(.+)-(low|medium|high|xhigh|max)$/);
    if (variant) {
      effort.replaceChildren();
      for (const level of Object.keys(effortLabels)) {
        const id = variant[1] + "-" + level;
        if (choices[id]) effort.add(new Option(tr(effortLabels[level]), id));
      }
      effort.value = menu.value;
      effort.onchange = () => {
        menu.value = effort.value;
      };
    }
    effort.parentElement.hidden = effort.options.length < 2;
    tuning.hidden = speed.parentElement.hidden && effort.parentElement.hidden;
    showNote();
  }
  permission.onchange = showNote;
  speed.onchange = showNote;
  menu.onchange = () => updateModel();
  updateModel(member.speed, member.effort);
  const loading = new Option(tr("正在获取模型…"), ":loading");
  loading.disabled = true;
  menu.add(loading, menu.options.length - 1);
  if (!modelLists.has(provider))
    modelLists.set(
      provider,
      api("models?provider=" + provider)
        .then((d) => d.models)
        .catch(() => {
          modelLists.delete(provider);
          return {};
        }),
    );
  choices = await modelLists.get(provider);
  if (!loading.isConnected) return;
  for (const [id, { name: title }] of Object.entries(choices)) {
    if (id === saved) menu.options[1].text = title;
    else menu.add(new Option(title, id), loading);
  }
  if (Object.keys(choices).length) loading.remove();
  else loading.text = tr("列表不可用，可手填模型 ID");
  updateModel(speed.value, desktop ? "" : effort.value);
}

function localTime(seconds) {
  return new Date(seconds * 1000).toLocaleString(
    document.documentElement.lang,
    {
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    },
  );
}
async function showQuota() {
  const list = $("quotaList");
  list.replaceChildren();
  if (!$("quotaDialog").open) $("quotaDialog").showModal();
  $("refreshQuota").disabled = true;
  await Promise.all(
    ["codex", "agy", "claude"].map(async (provider) => {
      const card = el("section", "quotaCard");
      const title = el("h3", "tool " + provider, tools[provider]);
      const status = el("div", "quotaStatus", tr("查询中…"));
      title.prepend(agentIcon(provider));
      card.append(title, status);
      list.append(card);
      try {
        const d = await api("quota?provider=" + provider);
        status.textContent = tr(d.note || "");
        for (const row of d.rows || []) {
          const item = el("div", "quotaItem");
          const label = quotaLabel(row.label);
          const line = el("div", "rowhead");
          line.append(
            el("span", "", label),
            el("strong", "", row.remaining + "%"),
          );
          const meter = el("progress");
          meter.max = 100;
          meter.value = row.remaining;
          meter.setAttribute("aria-label", label + tr("剩余"));
          item.append(line, meter);
          const times = [];
          if (row.observed) times.push(tr("{0} 上报", localTime(row.observed)));
          if (row.reset) times.push(tr("{0} 重置", localTime(row.reset)));
          if (times.length)
            item.append(el("div", "quotaStatus", times.join(" · ")));
          card.append(item);
        }
      } catch (e) {
        status.textContent = tr("暂时无法查询，请稍后刷新。");
      }
    }),
  );
  $("refreshQuota").disabled = false;
}
$("showQuota").onclick = () => {
  if ($("refreshQuota").disabled) $("quotaDialog").showModal();
  else showQuota();
};
$("refreshQuota").onclick = showQuota;
$("closeQuota").onclick = () => $("quotaDialog").close();

function updateRoster() {
  const count = $("roster").childElementCount;
  $("addMember").disabled = count >= 6;
  for (const button of $("roster").querySelectorAll("button"))
    button.disabled =
      count <= 2 ||
      (button === $("roster").querySelector("button") &&
        !$("inviteHistory").hidden);
}
function addMember(member) {
  const card = $("memberTemplate").content.firstElementChild.cloneNode(true);
  const [name, , role] = card.querySelectorAll("input");
  const provider = card.querySelector("select");
  for (const option of $("provider").options)
    provider.add(new Option(tools[option.value], option.value));
  provider.value = member.provider;
  provider.onchange = () => loadModels(card, provider.value);
  loadModels(card, provider.value, member);
  name.value = member.name;
  role.value = member.role;
  card.querySelector("button").onclick = () => {
    card.remove();
    updateRoster();
  };
  $("roster").append(card);
  updateRoster();
  return name;
}
$("addMember").onclick = () =>
  addMember({ name: "", role: "", provider: "codex" }).focus();
function showGroupPath() {
  const pid = $("groupProject").value;
  const custom = pid === "custom";
  $("customPath").hidden = !custom;
  $("customPath").required = custom;
  $("groupPath").textContent = custom
    ? tr("填写 Mac 上已有的工作目录")
    : projects.find((p) => p.id === pid)?.path || "";
}
$("groupProject").onchange = showGroupPath;
function editGroup(room, source) {
  $("groupForm").dataset.source = source?.sid || "";
  $("inviteHistory").hidden = !source;
  $("historyCount").value = "20";
  $("maxRounds").replaceChildren(
    ...Array.from({ length: 10 }, (_, i) => new Option(i + 1, i + 1)),
  );
  $("maxRounds").value = room?.maxRounds || 1;
  $("groupForm").dataset.sid = room?.sid || "new";
  $("groupHeading").textContent = source
    ? tr(room ? "从最近消息新建群聊" : "邀请智能体")
    : room
      ? tr("群设置")
      : tr("新建群聊");
  $("saveGroup").textContent =
    room && !source ? tr("保存修改") : tr("创建群聊");
  $("groupTitle").value = room?.title || source?.title?.slice(0, 48) || "";
  $("groupContext").value = room?.context || "";
  $("groupProject").replaceChildren(
    ...projects.map((p) => new Option(projectLabel(p.name), p.id)),
  );
  if (!room && !source?.projectId)
    $("groupProject").add(new Option(tr("指定其他工作目录…"), "custom"));
  $("groupProject").value =
    room?.projectId ||
    source?.projectId ||
    (filter !== "-" && filter) ||
    selected()?.projectId ||
    defaultProject;
  $("groupProject").disabled = !!room || !!source?.projectId;
  $("customPath").value = "";
  showGroupPath();
  $("roster").replaceChildren();
  const members =
    room?.members ||
    (source
      ? [
          {
            name:
              source.provider === "claude" ? "Claude" : tools[source.provider],
            provider: source.provider,
            role: "",
            permission: "",
          },
          {
            name: tr("搭档"),
            provider: source.provider === "codex" ? "agy" : "codex",
            role: "",
          },
        ]
      : [
          {
            name: tr("策划"),
            provider: "codex",
            role: tr("提出具体方案，说明理由和取舍。"),
          },
          {
            name: tr("评审"),
            provider: "codex",
            role: tr("检查方案的可行性，指出遗漏并提出改进建议。"),
          },
        ]);
  members.forEach((m) => addMember(room ? { permission: "", ...m } : m));
  if (source && !room) $("roster").querySelector("select").disabled = true;
  $("groupError").textContent = "";
  $("groupDialog").showModal();
  $("groupDialog").scrollTop = 0;
}
$("invite").onclick = () => {
  const current = selected();
  if (current.members) {
    editGroup(current);
    $("addMember").click();
  } else editGroup(null, current);
};
$("createGroup").onclick = () => editGroup();
$("editGroup").onclick = () => editGroup(selected());
$("cancelGroup").onclick = () => $("groupDialog").close();
$("groupDialog").oncancel = (event) => {
  if (posting) event.preventDefault();
};
$("groupForm").onsubmit = async (event) => {
  event.preventDefault();
  if (posting) return;
  const members = Array.from($("roster").children, (card) => {
    const [name, custom, role] = card.querySelectorAll("input");
    return {
      provider: card.querySelector("select").value,
      speed: card.querySelector(".speed").value,
      permission: card.querySelector(".permission").value,
      effort:
        card.querySelector("select").value === "agy"
          ? ""
          : card.querySelector(".effort").value,
      model: custom.hidden
        ? card.querySelector(".memberModel").value
        : custom.value.trim(),
      name: name.value.trim(),
      role: role.value.trim(),
    };
  });
  const project = $("groupProject").value;
  posting = true;
  $("saveGroup").disabled = $("cancelGroup").disabled = true;
  $("groupError").textContent = "";
  try {
    const result = await api("group", {
      sid: $("groupForm").dataset.sid,
      title: $("groupTitle").value,
      context: $("groupContext").value,
      maxRounds: Number($("maxRounds").value),
      source: $("groupForm").dataset.source,
      historyCount: Number($("historyCount").value),
      path: $("customPath").value,
      project,
      members,
    });
    $("groupDialog").close();
    $("search").value = "";
    if (filter && filter !== project) filter = $("filter").value = "";
    if (tool) tool = "group";
    for (const b of $("tools").children)
      b.setAttribute("aria-pressed", String(b.dataset.tool === tool));
    posting = false;
    archiveView = false;
    if (sidebarItems[result.sid]?.title) {
      delete sidebarItems[result.sid].title;
      localStorage.setItem(sidebarKey, JSON.stringify(sidebarItems));
    }
    go(result.sid, result.sid === sid);
    input.focus();
  } catch (err) {
    $("groupError").textContent = err.message;
  } finally {
    posting = false;
    $("saveGroup").disabled = $("cancelGroup").disabled = false;
  }
};
function agentIcon(provider) {
  const ns = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#i-" + provider);
  icon.setAttribute("aria-hidden", "true");
  icon.classList.add("agentIcon");
  icon.append(use);
  return icon;
}

function renderMentions(row) {
  const strip = $("mentions");
  const key = JSON.stringify([
    document.documentElement.lang,
    sid,
    row?.members,
  ]);
  strip.hidden = !row?.members;
  if (strip.dataset.key === key) return;
  strip.dataset.key = key;
  strip.replaceChildren();
  for (const member of row?.members || []) {
    const button = el("button", "tool " + member.provider, "@" + member.name);
    button.type = "button";
    button.prepend(agentIcon(member.provider));
    button.setAttribute(
      "aria-label",
      "@" + member.name + " · " + tools[member.provider],
    );
    button.title =
      [
        tools[member.provider],
        member.model,
        member.role,
        member.effort && tr("推理强度") + " " + tr(effortLabels[member.effort]),
        tr(permissions[member.provider][member.permission || ""][0]),
      ]
        .filter(Boolean)
        .join(" · ") || tools[member.provider];
    if (member.speed === "fast") button.append(" ⚡");
    button.append(
      el(
        "span",
        "",
        member.model
          ? tools[member.provider] + " · " + member.model
          : tools[member.provider],
      ),
    );
    bindAgentColors(button, member.provider, member.name);
    button.onclick = () => {
      const prefix =
        input.selectionStart &&
        !/\s$/.test(input.value.slice(0, input.selectionStart))
          ? " "
          : "";
      input.setRangeText(
        prefix + "@" + member.name + " ",
        input.selectionStart,
        input.selectionEnd,
        "end",
      );
      input.focus();
      input.oninput();
    };
    strip.append(button);
  }
}
function filtered() {
  const q = $("search").value.toLowerCase().trim();
  return rows.filter(
    (r) =>
      !itemFor(r).deleted &&
      !!itemFor(r).archived === archiveView &&
      (!tool || r.provider === tool) &&
      (!filter || (category(r)?.id || r.projectId || "-") === filter) &&
      (
        displayTitle(r) +
        " " +
        (itemFor(r).section || "") +
        " " +
        projectLabel(category(r)?.name || r.project) +
        " " +
        tools[r.provider] +
        " " +
        (r.members || []).map((m) => m.name + " " + tools[m.provider]).join(" ")
      )
        .toLowerCase()
        .includes(q),
  );
}
function newChat(provider, project) {
  if (posting || (currentJob.state === "running" && sid === "new")) return;
  $("provider").value = provider === "group" ? "codex" : provider || "codex";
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
    else if (tool === "group") {
      renderList();
      if (online) editGroup();
    } else newChat(tool, filter === "-" ? "" : filter);
  } else renderList();
}
$("tools").onclick = (e) => {
  const button = e.target.closest("button[data-tool]");
  if (!button || posting) return;
  tool = button.dataset.tool;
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
  applyPalette();
  $("theme")
    .querySelector("use")
    .setAttribute("href", dark ? "#i-sun" : "#i-moon");
}
theme(localStorage.getItem("chat-theme") === "dark");
setupSettings();
$("theme").onclick = () => {
  const d = !document.documentElement.classList.contains("dark");
  theme(d);
  localStorage.setItem("chat-theme", d ? "dark" : "light");
};
function age(t) {
  const mins = Math.floor((Date.now() - t) / 60000);
  if (mins < 1) return tr("刚刚");
  if (mins < 60) return tr("{0} 分钟前", mins);
  if (mins < 1440) return tr("{0} 小时前", Math.floor(mins / 60));
  return new Date(t).toLocaleDateString(document.documentElement.lang, {
    month: "short",
    day: "numeric",
  });
}
function renderList() {
  const key = JSON.stringify([
    document.documentElement.lang,
    sid,
    tool,
    filter,
    rows,
    archiveView,
    $("search").value,
    Math.floor(Date.now() / 60000),
  ]);
  if (key === listKey) return;
  listKey = key;
  const q = $("search").value.toLowerCase().trim();
  const hits = filtered();
  const parts = document.createDocumentFragment();
  const bucket = (r) =>
    itemFor(r).pinned
      ? "pinned"
      : r.waiting || r.reviewing
        ? "waiting"
        : r.busy
          ? "live"
          : itemFor(r).section
            ? "section:" + itemFor(r).section
            : unread(r)
              ? "fresh"
              : "history";
  if (
    archiveView ||
    rows.some((r) => itemFor(r).archived && !itemFor(r).deleted)
  ) {
    const toggle = el("button", "archiveToggle");
    toggle.append(
      menuIcon("archive"),
      tr(archiveView ? "返回会话列表" : "已归档"),
    );
    toggle.onclick = () => {
      archiveView = !archiveView;
      renderList();
      $("threads").scrollTop = 0;
    };
    parts.append(toggle);
  }
  const sections = [
    ...new Set(hits.map(bucket).filter((v) => v.startsWith("section:"))),
  ];
  for (const [type, label] of [
    ["pinned", tr("置顶")],
    ["waiting", tr("等待确认")],
    ["fresh", tr("未读")],
    ["live", tr("正在运行")],
    ...sections.map((v) => [v, v.slice(8)]),
    ["history", tr(archiveView ? "已归档" : "历史会话")],
  ]) {
    const group = hits.filter((r) => bucket(r) === type);
    if (!group.length) continue;
    const css = type.startsWith("section:") ? "section" : type;
    const head = el("h3", css, label);
    head.append(el("span", "", group.length));
    parts.append(head);
    for (const r of group) {
      const b = el("button", "row " + css + (r.sid === sid ? " current" : ""));
      const line = el("div", "rowhead");
      line.append(
        el("b", "", displayTitle(r)),
        el(
          "time",
          "",
          r.waiting || r.reviewing
            ? tr("待确认")
            : r.busy
              ? tr("运行中")
              : unread(r)
                ? tr("未读")
                : age(r.updated),
        ),
      );
      const detail = el("span", "detail");
      detail.append(
        el(
          "span",
          "tool " + r.provider,
          r.members ? tr("群聊 · {0} 位", r.members.length) : tools[r.provider],
        ),
        document.createTextNode(
          projectLabel(category(r)?.name || r.project) +
            (r.readonly ? tr(" · 仅查看") : ""),
        ),
      );
      b.append(agentIcon(r.provider), line, detail);
      b.title = displayTitle(r);
      b.onclick = () => go(r.sid);
      parts.append(sidebarRow(r, b));
    }
  }
  if (!hits.length)
    parts.append(
      el(
        "div",
        "empty",
        q ? tr("没有匹配的会话") : tr("此范围暂无会话，点上方新建对话"),
      ),
    );
  $("threads").replaceChildren(parts);
}
function latest() {
  box.scrollTop = box.scrollHeight;
}
function runPanel(run, live = false) {
  const panel = el("details", "runPanel");
  panel.open = live;
  const summary = el("summary");
  summary.append(
    el(
      "span",
      "runTitle",
      (run.speaker ? run.speaker + " · " : "") +
        (run.seconds
          ? tr(
              "用时 {0}",
              Math.floor(run.seconds / 60) +
                ":" +
                String(run.seconds % 60).padStart(2, "0"),
            )
          : tr("运行记录")),
    ),
    el("span", "runCount", tr("{0} 步", run.steps.length)),
    el("span", "runPrivate", tr("仅你可见")),
  );
  const list = el("div", "runList");
  const labels = {
    command: "已运行",
    edit: "已修改",
    read: "已读取",
    search: "已搜索",
    tool: "已调用",
    update: "进度",
  };
  const active = {
    command: "正在执行命令",
    edit: "正在修改文件",
    read: "正在读取文件",
    search: "正在搜索",
    tool: "正在调用工具",
  };
  let batch;
  for (const [index, step] of run.steps.entries()) {
    if (step.kind !== "command" || step.summary) batch = null;
    if (step.kind === "update") {
      const note = el("div", "stepNote");
      format(note, step.detail);
      list.append(note);
      continue;
    }
    let parent = list;
    if (step.kind === "command" && !step.summary) {
      if (!batch) {
        batch = el("details", "commandBatch");
        batch.dataset.index = index;
        batch.append(el("summary"));
        list.append(batch);
      }
      parent = batch;
    }
    const row = el("div", "runStep " + step.state);
    const label = {
      running: active[step.kind],
      done: labels[step.kind],
      failed: "执行失败",
      stopped: "已中止",
      unknown: "未报告结果",
    }[step.state];
    row.append(el("span", "stepStatus", tr(label)));
    if (step.summary) {
      const tool = el("details", "toolStep " + step.state);
      tool.dataset.index = index;
      const title = el("summary");
      title.append(
        el("span", "stepStatus", tr(label)),
        el("span", "", step.summary),
      );
      tool.append(title, el("pre", "", step.detail));
      list.append(tool);
      continue;
    }
    if (step.detail) {
      const detail = el(
        "button",
        "stepText",
        step.detail === "等待命令完成" ? tr(step.detail) : step.detail,
      );
      detail.type = "button";
      detail.title = step.detail;
      detail.setAttribute("aria-expanded", "false");
      detail.onclick = () =>
        detail.setAttribute(
          "aria-expanded",
          String(detail.getAttribute("aria-expanded") !== "true"),
        );
      row.append(detail);
    }
    parent.append(row);
  }
  for (const group of list.querySelectorAll(".commandBatch")) {
    const active = !!group.querySelector(".running");
    const failed = group.querySelectorAll(".failed").length;
    group.open = active && group.childElementCount <= 4;
    group.firstElementChild.addEventListener("click", () => {
      group.dataset.manual = "true";
    });
    group.firstElementChild.textContent =
      tr(
        active ? "正在运行 · {0} 条命令" : "已运行 {0} 条命令",
        group.childElementCount - 1,
      ) + (failed ? " · " + tr("{0} 条失败", failed) : "");
    group.firstElementChild.classList.toggle("hasError", failed > 0);
  }
  panel.append(summary, list);
  return panel;
}

function renderLiveRun(host, job) {
  if (job.state !== "running" || !job.steps?.length) {
    host.replaceChildren();
    delete host.dataset.key;
    return;
  }
  const key = [job.request, job.speaker, job.roundNumber].join("/");
  const prev = host.firstElementChild;
  const same = prev && host.dataset.key === key;
  const version = JSON.stringify([document.documentElement.lang, job.steps]);
  if (same && prev.runVersion === version) return;
  const follow = box.scrollHeight - box.scrollTop - box.clientHeight < 120;
  const next = runPanel(job, true);
  next.runVersion = version;
  const list = next.lastElementChild;
  let scroll;
  if (same) {
    next.open = prev.open;
    const old = prev.lastElementChild;
    if (old.scrollHeight - old.scrollTop - old.clientHeight > 30)
      scroll = old.scrollTop;
    for (const tool of list.querySelectorAll(".toolStep")) {
      const prior = old.querySelector(
        '.toolStep[data-index="' + tool.dataset.index + '"]',
      );
      tool.open = !!prior?.open;
    }
    for (const group of list.querySelectorAll(".commandBatch")) {
      const prior = old.querySelector(
        '.commandBatch[data-index="' + group.dataset.index + '"]',
      );
      if (prior?.dataset.manual) {
        group.open = prior.open;
        group.dataset.manual = "true";
      }
    }
    const rows = list.querySelectorAll(".stepText");
    old.querySelectorAll(".stepText").forEach((detail, i) => {
      if (detail.textContent === rows[i]?.textContent)
        rows[i].setAttribute(
          "aria-expanded",
          detail.getAttribute("aria-expanded"),
        );
    });
  }
  host.dataset.key = key;
  host.replaceChildren(next);
  list.scrollTop = scroll ?? list.scrollHeight;
  if (follow) requestAnimationFrame(latest);
}

function renderMessages() {
  const tail = messages.slice(Math.min(pendingCount, 119));
  const showPending =
    pending &&
    !tail.some((m) => m.role === "user" && m.text.trim() === pending);
  const k =
    document.documentElement.lang +
    sid +
    rev +
    (showPending ? pending + currentJob.state : "");
  if (k === flowKey) return;
  const follow =
    !flowKey ||
    box.scrollHeight - box.scrollTop - box.clientHeight < 120 ||
    showPending;
  flowKey = k;
  watchPhotos.disconnect();
  for (const img of flow.querySelectorAll(".projectPreview img"))
    URL.revokeObjectURL(img.src);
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
    if (m.role !== "user")
      bindAgentColors(article, m.provider || selected()?.provider, m.name);
    let byline;
    if (m.provider) {
      byline = el("div", "speaker tool " + m.provider, m.name);
      byline.prepend(agentIcon(m.provider));
      byline.append(el("span", "", tools[m.provider]));
      article.append(byline);
    }
    if (m.role === "error") article.classList.add("failed");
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
    format(
      content,
      m.role === "error" ? tr(m.text) : m.text,
      m.role === "assistant" ? projectFiles : {},
    );
    p.append(content);
    article.append(p);
    (byline || article).append(
      el(
        "time",
        "",
        m.time
          ? m.time.slice(11, 16)
          : currentJob.state === "queued"
            ? tr("已排队")
            : tr("正在发送…"),
      ),
    );
    fragment.append(article);
    if (m.id && privateRuns[m.id]) {
      const run = privateRuns[m.id];
      for (const prior of run.earlier || []) fragment.append(runPanel(prior));
      fragment.append(runPanel(run));
    }
    if (m.run?.steps.length && (m.run.finished || !currentJob.steps?.length))
      fragment.append(runPanel(m.run, !m.run.finished && m === data.at(-1)));
  }
  if (!data.length && sid === "new") {
    const welcome = el("div", "welcome");
    const choices = el("div", "providers");
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", tr("工具"));
    for (const { value } of $("provider").options) {
      const button = el("button", "tool " + value, tools[value]);
      button.value = value;
      button.prepend(agentIcon(value));
      button.onclick = () => {
        $("provider").value = value;
        $("provider").dispatchEvent(new Event("change"));
        input.focus();
      };
      choices.append(button);
    }
    welcome.append(
      document.querySelector(".wordmark svg").cloneNode(true),
      el("h2", "", tr("今天和谁聊？")),
      choices,
    );
    fragment.append(welcome);
  } else if (!data.length)
    fragment.append(
      el(
        "div",
        "empty",
        rev && selected()?.members
          ? tr("发消息让大家依次讨论，或点击下方昵称点名。")
          : rev
            ? tr("暂无可展示的文字消息。")
            : tr("正在读取会话…"),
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
const sideButton = $("toggleSidebar");
function toggleSide(collapsed) {
  document.body.classList.toggle("collapsed", collapsed);
  sideButton.setAttribute("aria-expanded", String(!collapsed));
}
toggleSide(localStorage.getItem("chat-sidebar") === "hidden");
sideButton.onclick = () => {
  const collapsed = !document.body.classList.contains("collapsed");
  toggleSide(collapsed);
  localStorage.setItem("chat-sidebar", collapsed ? "hidden" : "visible");
};
$("shareMode").onchange = () => {
  failure = "";
  update();
};
function renderApproval(host, job) {
  const review = job.approval;
  if (!review) {
    host.replaceChildren();
    return;
  }
  if (
    host.dataset.review !== review.id ||
    !host.firstChild ||
    host.lang !== document.documentElement.lang
  ) {
    host.dataset.review = review.id;
    host.lang = document.documentElement.lang;
    const panel = el("section", "approval");
    const heading = job.speaker + " · " + tr(review.label);
    panel.setAttribute("aria-label", heading);
    const pre = el("pre", "approvalDetail", tr(review.target));
    pre.tabIndex = 0;
    panel.append(
      el("strong", "", heading),
      el("div", "approvalProject", review.project),
      pre,
    );
    const actions = el("div", "approvalActions");
    const turn = review.scope === "turn";
    actions.append(
      el(
        "span",
        "",
        tr(turn ? "仅在该成员本轮发言期间生效" : "仅对本次操作生效"),
      ),
    );
    for (const allow of [false, true]) {
      const button = el(
        "button",
        allow ? "allowAction" : "denyAction",
        tr(allow ? (turn ? "允许本轮" : "允许一次") : "拒绝"),
      );
      button.type = "button";
      button.onclick = () => decideAction(review.id, allow);
      actions.append(button);
    }
    panel.append(actions);
    host.replaceChildren(panel);
  }
  for (const b of host.querySelectorAll("button"))
    b.disabled = posting || !online;
}
function renderTasks(jobs) {
  const runs = $("liveRun"),
    rows = $("taskRows");
  const multiple = jobs.length > 1;
  runs.classList.toggle("parallel", multiple);
  const ids = new Set(jobs.map((j) => j.request));
  for (const host of [runs, rows]) {
    for (const card of Array.from(host.children)) {
      if (!ids.has(card.dataset.request)) card.remove();
    }
  }
  // Keep each task's place and expanded private steps when a new send changes focus.
  for (const job of jobs) {
    let card = Array.from(rows.children).find(
      (c) => c.dataset.request === job.request,
    );
    if (!card) {
      card = el("div", "taskCard");
      card.dataset.request = job.request;
      card.run = el("div", "liveSteps");
      card.run.dataset.request = job.request;
      runs.append(card.run);
      const line = el("div", "taskStatus");
      const stop = el("button", "stopTask");
      stop.type = "button";
      stop.onclick = () => stopTask(job.request);
      line.append(el("strong"), el("span"), stop);
      card.append(line, el("div", "reviewSlot"));
      rows.append(card);
    }
    const line = card.firstElementChild;
    line.hidden = !multiple;
    if (multiple) {
      const [title, progress, stop] = line.children;
      title.textContent = "@" + job.speaker;
      if (job.messageId) title.append(el("small", "", " #" + job.messageId));
      progress.textContent = jobProgress(job);
      const state = job.approval
        ? "review"
        : job.waitingFor || job.waitingSession
          ? "waiting"
          : "running";
      line.dataset.state = state;
      stop.disabled = posting || !online;
      stop.textContent = tr("停止");
      stop.title = tr("停止 @{0} 的任务", job.speaker);
      stop.setAttribute("aria-label", stop.title + " #" + job.messageId);
    }
    renderApproval(card.lastElementChild, job);
    renderLiveRun(card.run, job);
  }
}
async function decideAction(approval, allow) {
  if (posting) return;
  posting = true;
  clearTimeout(timer);
  epoch++;
  failure = "";
  update();
  try {
    await api("approve", { sid, approval, allow });
    const target = [currentJob, ...(currentJob.concurrent || [])].find(
      (j) => j.approval?.id === approval,
    );
    if (target) delete target.approval;
  } catch (err) {
    failure = err.message;
  } finally {
    posting = false;
    update();
    refresh();
  }
}
function jobProgress(job) {
  if (job.waitingFor) return tr("等待 @{0} 完成当前任务", job.waitingFor);
  if (job.elapsed == null) return tr("正在生成回复…");
  const duration = (n) =>
    Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0");
  const fields = [
    tr(job.approval ? "等待你的审核" : job.activity),
    tr("已用 {0}", duration(job.elapsed)),
  ];
  if (job.operations) fields.push(tr("调用工具 {0} 次", job.operations));
  if (job.approval) fields.push(tr("已暂停空闲计时"));
  else if (job.idle >= 60) {
    fields.push(tr("无新进度 {0}", duration(job.idle)));
    if (job.idleMinutes) fields.push(tr("空闲上限 {0} 分钟", job.idleMinutes));
  }
  return fields.join(" · ");
}

// Only a single explicit mention can redirect a running turn. Broadcasts
// and multi-member messages keep their normal discussion semantics.
function directTarget(row, turns) {
  const match = input.value.trim().match(/^[@＠]([^@＠]+)$/u);
  if (!match) return;
  const text = match[1].toLowerCase();
  const matches = (name) =>
    text.startsWith(name.toLowerCase()) &&
    !/[a-z0-9_-]/.test(text.charAt(name.length));
  const members = row.members || [];
  let member = members
    .filter((m) => matches(m.name))
    .sort((a, b) => b.name.length - a.name.length)[0];
  if (!member) {
    const provider = matches("codex")
      ? "codex"
      : matches("反重力") || matches("antigravity")
        ? "agy"
        : "";
    const candidates = members.filter((m) => m.provider === provider);
    if (candidates.length === 1) member = candidates[0];
  }
  return turns.find((j) => j.steerKey && j.speaker === member?.name);
}

$("stopGroup").onclick = () => stopTask(currentJob.request);
async function stopTask(request) {
  if (posting) return;
  posting = true;
  clearTimeout(timer);
  epoch++;
  failure = "";
  update();
  try {
    await api("stop", { sid, request });
  } catch (err) {
    failure = err.message;
  } finally {
    posting = false;
    update();
    refresh();
  }
}
function update() {
  const row = selected(),
    waiting = !!row?.waiting,
    running = !waiting && currentJob.state === "running",
    busy = running || !!row?.busy;
  const engine = row?.provider || $("provider").value;
  const queued = currentJob.state === "queued",
    linking = waitingForDesktop();
  const linked = original() || linking;
  const tasks = running ? [currentJob, ...(currentJob.concurrent || [])] : [];
  const turns = engine === "group" ? tasks : [];
  renderTasks(tasks);
  const canSteer = engine === "codex" && running && !!currentJob.steerKey;
  $("engineLabel").textContent = tools[engine];
  $("engineLabel").hidden = engine === "group" || sid === "new";
  const desktopBusy = linked && !linking && row?.busy === "desktop";
  const busyMode = $("desktopBusyMode").value;
  const holdDraft = desktopBusy && busyMode === "draft";
  const noDirect = desktopBusy && !row.direct && busyMode === "original";
  const unavailable =
    row?.occupied &&
    !row.canShare &&
    !linking &&
    $("shareMode").value === "original";
  $("shareMode").hidden =
    !row?.occupied && !linking && $("shareMode").value !== "fork";
  $("shareMode").disabled = linking || posting;
  const project = projects.find(
    (p) => p.id === (row ? row.projectId : $("project").value),
  );
  const isNew = sid === "new",
    readOnly = row?.readonly || (isNew && engine === "agy" && !agyOnline);
  $("setup").hidden = !isNew;
  $("scope").hidden = !sid;
  const group = engine === "group";
  $("createGroup").disabled = !online || posting;
  $("editGroup").hidden = !group;
  $("editGroup").disabled =
    busy || posting || !online || !!readOnly || row?.context === undefined;
  $("same").hidden = isNew || group || !row?.projectId;
  $("invite").hidden = !row || isNew || row.members?.length >= 6;
  $("invite").disabled = group ? $("editGroup").disabled : posting || !online;
  $("attach").hidden = group;
  renderMentions(row);
  $("path").textContent = project
    ? isNew || group
      ? project.path
      : projectLabel(project.name)
    : tr("未关联项目");
  $("path").title = project?.path || "";
  $("provider").disabled = $("project").disabled = running || posting;
  if (isNew) {
    for (const button of flow.querySelectorAll(".providers button")) {
      button.disabled = $("provider").disabled;
      button.setAttribute("aria-pressed", String(button.value === engine));
    }
  }
  input.disabled = !!readOnly || waiting;
  input.placeholder = waiting
    ? tr("请在桌面端处理")
    : readOnly
      ? tr("此会话仅可查看")
      : tr("给 {0} 发消息", tools[engine]);
  $("hint").textContent = readOnly
    ? engine === "agy" && !agyOnline
      ? tr("请打开 Antigravity 桌面端。")
      : tr("仅有本地记录，可在此项目新建对话。")
    : engine === "agy"
      ? tr("沿用反重力桌面端权限，项目作为工作目录提示。")
      : engine === "codex" && codexSoloPermission === "full-access"
        ? tr("Codex 完全访问权限 · Shift + Enter 换行")
        : tools[engine] + tr(" 只读对话 · Shift + Enter 换行");
  $("title").textContent = row
    ? displayTitle(row)
    : sid && sid !== "new"
      ? tr("会话不可用")
      : tr("新对话");
  $("state").textContent = !online
    ? tr("正在重新连接")
    : waiting
      ? tr("等待确认")
      : busy
        ? running
          ? tools[engine] + tr(" 正在回复…")
          : tr("桌面端运行中")
        : tools[engine];
  if (group && readOnly) {
    $("path").textContent = tr("项目不可用");
    $("hint").textContent = tr("请恢复原项目目录后继续讨论。");
  }
  if (group && !readOnly) {
    input.placeholder = tr("发给全群，或 @成员");
    $("hint").textContent = tr(
      "未点名时全员依次回复 · 最多 {0} 轮",
      row.maxRounds || 1,
    );
    if (online)
      $("state").textContent =
        running && currentJob.speaker
          ? currentJob.speaker +
            tr(currentJob.waitingSession ? " 等待原会话" : " 正在回复…")
          : tr("群聊 · {0} 位智能体", row.members.length);
    if (running && currentJob.roundNumber && row.maxRounds > 1)
      $("hint").textContent = tr(
        "讨论进度 {0} · 可随时停止",
        currentJob.roundNumber + " / " + row.maxRounds,
      );
  }
  if (turns.length > 1) {
    $("state").textContent = tr("{0} 个任务", turns.length);
    $("hint").textContent = tr("单独点名可向正在执行的成员补充消息");
  }
  if (tasks.some((j) => j.approval))
    $("state").textContent = tr("等待你的审核");
  $("state").classList.toggle("running", busy);
  $("online").textContent = online
    ? tr("本机已连接")
    : tr(connectionError || "连接中");
  $("online").classList.toggle("good", online);
  const error = tr(failure || connectionError || currentJob.error);
  $("notice").textContent =
    error ||
    (!online
      ? tr("正在连接伐木累…")
      : posting
        ? tr("正在提交…")
        : running
          ? turns.length > 1
            ? ""
            : jobProgress(currentJob)
          : busy
            ? tr("桌面端正在处理这条会话，完成后可继续发送。")
            : currentJob.state === "stopped"
              ? currentJob.shared
                ? tr("排队消息已撤回。")
                : tr("已停止本次回复。")
              : "");
  if (waiting)
    $("notice").textContent = tr(
      "等待确认或补充输入，请在 Mac 的 Antigravity 桌面端处理。网页不会自动批准。",
    );
  $("notice").classList.toggle("bad", !!error || waiting);
  const fork =
    engine === "codex" &&
    $("shareMode").value === "fork" &&
    !running &&
    !linked;
  if (linked) {
    $("hint").textContent = tr(
      "沿用 Codex 桌面权限 · 需要审批时请在 Mac 上处理",
    );
    if (online)
      $("state").textContent = linking
        ? tr("等待桌面端接收")
        : busy
          ? tr("Codex · 桌面端运行中")
          : tr("Codex · 原会话同步");
  }
  $("attach").disabled =
    input.disabled ||
    encoding ||
    posting ||
    (running && !canSteer) ||
    linking ||
    photos.length >= maxPhotos;
  if (!error && !waiting && online && !posting) {
    if (linking)
      $("notice").textContent = queued
        ? tr("排队中 · 接收前可撤回，已接收的消息请在桌面端处理")
        : tr("正在发往原会话…");
    else if (encoding) $("notice").textContent = tr("正在处理图片…");
    else if (unavailable)
      $("notice").textContent = tr("原会话暂不可用，草稿已保留。");
    else if (noDirect)
      $("notice").textContent = tr(
        "当前无法直接插话，草稿保留。请用 ChatGPT-Family.command 启动桌面端，或在设置中允许排队。",
      );
    else if (holdDraft)
      $("notice").textContent = tr("桌面端运行中 · 请在任务结束后手动发送");
    else if (linked)
      $("notice").textContent = busy
        ? tr(
            row?.direct
              ? "正在处理 · 可直接补充消息"
              : "桌面端运行中 · 发送后由桌面端排队",
          )
        : "";
    else if (canSteer && !currentJob.operations)
      $("notice").textContent = tr("正在处理 · 可直接补充消息");
    else if (fork)
      $("notice").textContent = tr("将发送到新分支 · 回复单独保存");
    else if (photos.length && !running)
      $("notice").textContent = tr("已选 {0} / 4 张图片", photos.length);
  }
  $("notice").classList.toggle("fork", fork && !error);
  $("notice").classList.toggle("linked", linked && !error && !failure);
  const send = $("send");

  const stop = $("stopGroup");
  stop.hidden = turns.length > 1 || (!running && !queued);
  stop.disabled = posting || !online;
  stop.title = group
    ? tr("停止 @{0} 的任务", currentJob.speaker || "")
    : queued
      ? tr("撤回排队消息")
      : tr("停止生成");
  stop.setAttribute("aria-label", stop.title);
  const direct = turns.length && directTarget(row, turns);
  const mode = $("sendMode");
  mode.hidden = !direct;
  mode.disabled = posting;
  if (!direct) mode.value = "now";
  if (direct) {
    mode.setAttribute("aria-label", tr("发送方式"));
    mode.options[0].textContent = tr("立即发送给 @{0}", direct.speaker);
    mode.options[1].textContent = tr("排队发送");
  }
  send.title =
    canSteer || (desktopBusy && row.direct && !holdDraft)
      ? tr("立即发送")
      : direct
        ? mode.selectedOptions[0].textContent
        : fork
          ? tr("在分支中继续")
          : linked
            ? tr("发送至原会话")
            : tr("发送");
  send.setAttribute("aria-label", send.title);
  send.disabled =
    posting ||
    !online ||
    waiting ||
    !sid ||
    linking ||
    holdDraft ||
    noDirect ||
    unavailable ||
    encoding ||
    readOnly ||
    (busy && !group && !fork && !linked && !canSteer) ||
    (!input.value.trim() && !photos.length) ||
    (!row && sid !== "new" && !canSteer);
}
function size() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 150) + "px";
}
function go(id, replace = false) {
  if (posting) return;
  closeMenu();
  if (sidebarItems[id]?.unread) {
    delete sidebarItems[id].unread;
    localStorage.setItem(sidebarKey, JSON.stringify(sidebarItems));
  }
  closePreview();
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
  const controller = new AbortController();
  const opts = { headers, cache: "no-store", signal: controller.signal };
  if (data) {
    headers["Content-Type"] = "application/json";
    headers["X-Chat-Token"] = token;
    opts.method = "POST";
    opts.body = JSON.stringify(data);
  }
  const timeout = setTimeout(
    () => controller.abort(),
    data?.images?.length ? 65000 : 20000,
  );
  try {
    const r = await fetch("/api/codex-chat/" + action, opts);
    if (r.status === 413) throw Error(tr("图片过大，请减少数量。"));
    if (r.status === 401) throw Error(tr("登录已失效，请重新登录。"));
    const d = await r.json().catch((err) => {
      if (err.name === "AbortError") throw err;
      if (r.status === 403) throw Error(tr("访问被拒绝 (403)"));
      throw Error(tr("服务暂时不可用，请检查网络连接。"));
    });
    if (!r.ok) throw Error(tr(d.error) || tr("请求未完成。"));
    return d;
  } finally {
    clearTimeout(timeout);
  }
}
async function refresh() {
  clearTimeout(timer);
  const my = ++epoch;
  let received = false;
  try {
    const d = await api("state?" + new URLSearchParams({ sid, rev, request }));
    if (my !== epoch) return;
    received = true;
    connectionError = "";
    online = true;
    rows = d.threads;
    token = d.token;
    codexSoloPermission = d.codexSoloPermission;
    updateProjects(d);
    if (!sid && !mobile.matches) {
      go(filtered()[0]?.sid || "new", true);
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
      $("shareMode").value = "original";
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
      if (!failure) failure = tr("该会话暂不可用，请从列表重新选择。");
      messages = [];
      rev = "";
      flowKey = "";
      flow.replaceChildren(el("div", "empty", tr("找不到会话")));
      $("title").textContent = tr("会话不可用");
      renderList();
      update();
      return;
    }
    if (d.messages) {
      messages = d.messages;
      privateRuns = d.runs || {};
      projectFiles = d.files || {};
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
      failure = tr("已发送，暂未读到新会话。请刷新列表后查看。");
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
        (currentJob.state === "failed" && selected()?.provider !== "group") ||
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
    if (my !== epoch) return;
    online = false;
    if (received) {
      connectionError = "会话显示失败，请刷新";
      listKey = flowKey = "";
    } else if (e.name === "AbortError") {
      connectionError = "连接超时，正在重试";
    } else {
      connectionError =
        e.name === "TypeError" ? "网络中断，正在重试" : e.message;
    }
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
    const text = input.value.trim() || tr("请分析所附图片。");
    const shared = original();
    const fork =
      selected()?.provider === "codex" && $("shareMode").value === "fork";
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
        tr("将发送到 Antigravity 桌面端，沿用它的工具与文件权限。继续发送吗？"),
      )
    )
      return;
    const direct =
      provider === "codex" && currentJob.steerKey
        ? currentJob
        : provider === "group" &&
          $("sendMode").value === "now" &&
          directTarget(selected(), [
            currentJob,
            ...(currentJob.concurrent || []),
          ]);
    const result = await api("send", {
      steer: direct?.steerKey,
      sid: direct?.key || sid,
      text,
      request: id,
      idleMinutes: Number($("idleMinutes").value),
      provider,
      project,
      images: photos.map((src) => src.split(",")[1]),
      fork,
      shared,
      allowQueue: shared && $("desktopBusyMode").value === "queue",
      directOnly:
        shared &&
        selected()?.busy === "desktop" &&
        $("desktopBusyMode").value === "original",
      confirmNative: shared || provider === "agy",
    });
    pendingPhotos = photos;
    photos = [];
    photoDrafts.delete(sid);
    preview();
    request = result.request || id;
    pending = text;
    pendingCount = messages.length;
    if (provider === "group" && currentJob.state === "running") {
      result.concurrent = [currentJob, ...(currentJob.concurrent || [])]
        .filter((j) => j.request !== result.request)
        .map(({ concurrent, ...job }) => job);
    }
    currentJob = result;
    if (input.value.trim() === text) input.value = "";
    drafts.delete(sid);
    size();
    renderMessages();
    latest();
  } catch (err) {
    failure = ["TimeoutError", "TypeError", "AbortError"].includes(err.name)
      ? tr("连接中断，请先检查聊天记录，避免重复发送。")
      : err.message || tr("发送失败，请检查连接。");
  } finally {
    posting = false;
    update();
    refresh();
  }
};
$("sendMode").onchange = update;
input.oninput = () => {
  size();
  update();
};
function sendOnEnter(e) {
  e.preventDefault();
  if (!$("send").disabled) $("composer").requestSubmit();
}
let keepLineBreak = false;
input.onkeydown = (e) => {
  keepLineBreak =
    e.shiftKey || e.isComposing || (e.key === "Enter" && e.keyCode === 229);
  if (e.key === "Enter" && !keepLineBreak) sendOnEnter(e);
};
input.onkeyup = input.onblur = () => {
  keepLineBreak = false;
};
// Some virtual keyboards insert a line break without sending an Enter keydown.
input.onbeforeinput = (e) => {
  if (
    e.inputType === "insertLineBreak" &&
    e.cancelable &&
    !e.isComposing &&
    !keepLineBreak
  )
    sendOnEnter(e);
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

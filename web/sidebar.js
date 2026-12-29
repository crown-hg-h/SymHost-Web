"use strict";

// Sidebar organization is separate from the native session and working directory.
const sidebarKey = "chat-sidebar-items";
let sidebarItems = JSON.parse(localStorage.getItem(sidebarKey) || "{}");
let archiveView = false,
  contextMenu,
  noticeTimer;
function itemFor(row) {
  return sidebarItems[row.sid] || {};
}
function displayTitle(row) {
  return itemFor(row).title || row.title;
}
function category(row) {
  return projects.find((p) => p.id === itemFor(row).project);
}
function unread(row) {
  const read = Number(localStorage.getItem("read-" + row.sid));
  return (
    itemFor(row).unread || (row.sid !== sid && read > 0 && read < row.updated)
  );
}
function changeItem(row, patch) {
  sidebarItems[row.sid] = { ...itemFor(row), ...patch };
  localStorage.setItem(sidebarKey, JSON.stringify(sidebarItems));
  listKey = "";
  renderList();
  update();
}
window.addEventListener("storage", (e) => {
  if (e.key !== sidebarKey) return;
  sidebarItems = JSON.parse(e.newValue || "{}");
  listKey = "";
  renderList();
  update();
});
function sidebarNote(text) {
  const note = $("sidebarNote");
  note.textContent = tr(text);
  note.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => (note.hidden = true), 2600);
}
function sidebarForm(title, value, submit) {
  const dialog = $("sidebarDialog"),
    field = $("sidebarValue"),
    deleting = value === null;
  $("sidebarHeading").textContent = tr(title);
  $("sidebarDelete").hidden = !deleting;
  field.hidden = deleting;
  field.required = !deleting;
  field.value = value || "";
  const ok = $("sidebarSave");
  ok.textContent = tr(deleting ? "删除" : "保存");
  ok.classList.toggle("danger", deleting);
  dialog.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    if (!deleting && !field.value.trim()) return;
    dialog.close();
    submit(field.value.trim());
  };
  $("sidebarCancel").onclick = () => dialog.close();
  dialog.showModal();
  if (!deleting) {
    field.focus();
    field.select();
  } else $("sidebarCancel").focus();
}
const menuIcons = {
  pin: "M15 3 21 9l-3 1-4 5v5L4 10h5l5-4z M4 20l5-5",
  edit: "m4 16 13-13 4 4-13 13-5 1z M14 6l4 4",
  share: "M12 15V2m-5 5 5-5 5 5M6 10H4v10h16V10h-2",
  copy: "M8 8h12v12H8z M5 15H3V3h12v2",
  eye: "M2 12Q12-3 22 12 12 27 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  folder: "M3 17V5h7l2 3h9v9M6 17h11m-3-3 3 3-3 3",
  section: "M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5",
  fork: "M3 6h3c6 0 6 12 12 12h3m-4-4 4 4-4 4M3 18h3q2 0 4-3m3-6q2-3 5-3h3m-4-4 4 4-4 4",
  window: "M10 20H3V4h18v8M3 9h18M18 14v8m-4-4h8",
  archive: "M3 4h18v5H3zM5 9v11h14V9m-9 4h4",
  trash: "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
  arrow: "m9 5 7 7-7 7",
  check: "m4 12 5 5 11-11",
  plus: "M4 12h16M12 4v16",
};
function menuIcon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", menuIcons[id]);
  svg.append(path);
  return svg;
}
function closeMenu(restore = false) {
  if (!contextMenu) return;
  const { root, child, anchor } = contextMenu;
  root.remove();
  child?.remove();
  anchor.classList.remove("menuOpen");
  if (restore) anchor.querySelector(".row")?.focus({ preventScroll: true });
  contextMenu = null;
}
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest(".chatMenu")) closeMenu();
});
window.addEventListener("resize", () => closeMenu());
document.addEventListener(
  "scroll",
  (e) => {
    if (e.target.id === "threads") closeMenu();
  },
  true,
);
function placeMenu(menu, x, y) {
  document.body.append(menu);
  menu.style.left =
    Math.max(6, Math.min(x, innerWidth - menu.offsetWidth - 6)) + "px";
  menu.style.top =
    Math.max(6, Math.min(y, innerHeight - menu.offsetHeight - 6)) + "px";
}
function openMenu(row, anchor, x, y) {
  closeMenu();
  const item = itemFor(row);
  const url = location.origin + location.pathname + "#" + row.sid;
  const rename = () =>
    sidebarForm("重命名", displayTitle(row), (title) =>
      changeItem(row, { title }),
    );
  const copy = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      sidebarNote("已复制");
    } catch {
      sidebarNote("无法复制，请检查剪贴板权限。");
    }
  };
  const share = async () => {
    if (!navigator.share) return copy(url);
    try {
      await navigator.share({ title: displayTitle(row), url });
    } catch (e) {
      if (e.name !== "AbortError") await copy(url);
    }
  };
  const remove = (deleted) => {
    changeItem(row, deleted ? { deleted: true } : { archived: !item.archived });
    if (row.sid === sid)
      go(filtered()[0]?.sid || (mobile.matches ? "" : "new"), true);
  };
  const sections = [
    ...new Set(
      Object.values(sidebarItems)
        .filter((i) => !i.deleted)
        .map((i) => i.section)
        .filter(Boolean),
    ),
  ];
  const menu = [
    [
      "pin",
      tr(item.pinned ? "取消置顶" : "置顶"),
      () => changeItem(row, { pinned: !item.pinned }),
      "P",
    ],
    ["edit", tr("重命名"), rename, "R"],
    ["share", tr("分享"), share],
    [
      "copy",
      tr("复制"),
      [
        ["copy", tr("复制标题"), () => copy(displayTitle(row))],
        ["share", tr("复制会话链接"), () => copy(url)],
        ["section", tr("复制会话 ID"), () => copy(row.sid)],
        [
          "folder",
          tr("复制工作目录"),
          () => copy(projects.find((p) => p.id === row.projectId).path),
          null,
          !row.projectId,
        ],
      ],
    ],
    null,
    [
      "eye",
      tr(unread(row) ? "标记为已读" : "标记为未读"),
      () => {
        const was = unread(row);
        if (was) localStorage.setItem("read-" + row.sid, row.updated);
        changeItem(row, { unread: !was });
      },
      "U",
    ],
    [
      "folder",
      tr("移至项目"),
      [
        ["", tr("仅调整分类，工作目录不变")],
        ...projects.map((p) => [
          p.id === (category(row)?.id || row.projectId) ? "check" : "folder",
          projectLabel(p.name),
          () => {
            changeItem(row, { project: p.id === row.projectId ? null : p.id });
          },
          null,
          false,
          p.path,
        ]),
      ],
    ],
    [
      "section",
      tr("移至分区"),
      [
        [
          "plus",
          tr("新建分区"),
          () =>
            sidebarForm("新建分区", "", (section) =>
              changeItem(row, { section }),
            ),
        ],
        ...sections.map((name) => [
          item.section === name ? "check" : "section",
          name,
          () => changeItem(row, { section: name }),
        ]),
        ...(item.section
          ? [
              [
                "section",
                tr("移出分区"),
                () => changeItem(row, { section: null }),
              ],
            ]
          : []),
      ],
    ],
    null,
    [
      "fork",
      tr("分叉"),
      [
        ...(row.provider === "codex"
          ? [
              [
                "fork",
                tr("在新分支中继续"),
                () => {
                  go(row.sid);
                  $("shareMode").value = "fork";
                  update();
                  input.focus();
                },
                null,
                row.busy === "web" || row.readonly,
              ],
            ]
          : []),
        [
          "section",
          tr("从最近消息新建群聊"),
          async () => {
            if (row.provider !== "group") {
              editGroup(null, row);
              return;
            }
            try {
              const d = await api(
                "state?" + new URLSearchParams({ sid: row.sid }),
              );
              const original = d.threads.find((r) => r.sid === row.sid);
              editGroup(
                {
                  ...original,
                  sid: "new",
                  title: (displayTitle(row) + " · " + tr("分叉")).slice(0, 48),
                },
                original,
              );
            } catch (e) {
              sidebarNote(e.message);
            }
          },
          null,
          row.provider === "group" && row.readonly,
        ],
      ],
    ],
    null,
    [
      "window",
      tr("在新窗口中打开"),
      () => window.open(url, "_blank", "noopener,popup"),
      "W",
    ],
    null,
    [
      "archive",
      tr(item.archived ? "取消归档" : "归档"),
      () => remove(false),
      "A",
      !!row.busy || row.waiting,
    ],
    [
      "trash",
      tr("删除"),
      () => sidebarForm("从侧栏删除会话？", null, () => remove(true)),
      null,
      !!row.busy || row.waiting,
    ],
  ];
  function build(entries, parent) {
    const box = el("div", "chatMenu");
    box.setAttribute("role", "menu");
    const buttons = () => [...box.querySelectorAll("button:not(:disabled)")];
    function clearChild() {
      contextMenu.child?.remove();
      contextMenu.child = null;
      box
        .querySelector("[aria-expanded=true]")
        ?.setAttribute("aria-expanded", "false");
    }
    for (const entry of entries) {
      if (!entry) {
        box.append(el("hr"));
        continue;
      }
      const [icon, label, act, key, disabled, tip] = entry;
      if (!icon) {
        box.append(el("small", "", label));
        continue;
      }
      const b = el("button", icon);
      b.setAttribute("role", "menuitem");
      b.setAttribute("aria-label", label);
      b.disabled = !!disabled;
      b.append(menuIcon(icon), el("span", "", label));
      if (tip) b.title = tip;
      if (key) b.append(el("kbd", "", key));
      if (Array.isArray(act)) {
        b.setAttribute("aria-haspopup", "menu");
        b.setAttribute("aria-expanded", "false");
        b.append(menuIcon("arrow"));
        b.onclick = () => {
          clearChild();
          b.setAttribute("aria-expanded", "true");
          const child = (contextMenu.child = build(act, b));
          const rect = b.getBoundingClientRect();
          placeMenu(
            child,
            rect.right + 230 > innerWidth && rect.left > 240
              ? rect.left - 234
              : rect.right + 3,
            rect.top - 5,
          );
        };
      } else
        b.onclick = () => {
          closeMenu();
          act();
        };
      if (!parent)
        b.onpointerenter = (e) => {
          if (e.pointerType === "mouse") {
            if (Array.isArray(act)) b.onclick();
            else clearChild();
          }
        };
      box.append(b);
    }
    box.onkeydown = (e) => {
      const list = buttons(),
        i = list.indexOf(document.activeElement);
      const key = e.key;
      if (key === "Escape" || key === "Tab") closeMenu(true);
      else if (key === "ArrowUp" || key === "ArrowDown")
        list[
          (i + (key === "ArrowUp" ? -1 : 1) + list.length) % list.length
        ]?.focus();
      else if (key === "ArrowLeft" && parent) {
        clearChild();
        parent.setAttribute("aria-expanded", "false");
        parent.focus();
      } else if (
        key === "ArrowRight" &&
        list[i]?.hasAttribute("aria-haspopup")
      ) {
        list[i].click();
        contextMenu.child.querySelector("button:not(:disabled)")?.focus();
      } else if (!e.metaKey && !e.ctrlKey && !e.altKey && key.length === 1)
        list
          .find(
            (b) => b.querySelector("kbd")?.textContent === key.toUpperCase(),
          )
          ?.click();
      else return;
      e.preventDefault();
    };
    return box;
  }
  const root = build(menu);
  contextMenu = { anchor, root };
  anchor.classList.add("menuOpen");
  placeMenu(root, x, y);
  root.querySelector("button").focus({ preventScroll: true });
}
function sidebarRow(row, button) {
  const wrapper = el("div", "threadEntry" + (unread(row) ? " unread" : ""));
  const more = el("button", "more", "•••");
  more.setAttribute("aria-label", tr("会话操作"));
  more.setAttribute("aria-haspopup", "menu");
  more.onclick = () => {
    const rect = more.getBoundingClientRect();
    openMenu(row, wrapper, rect.right, rect.top);
  };
  wrapper.oncontextmenu = (e) => {
    e.preventDefault();
    if (!e.clientX && !e.clientY) more.click();
    else openMenu(row, wrapper, e.clientX, e.clientY);
  };
  wrapper.append(button, more);
  return wrapper;
}

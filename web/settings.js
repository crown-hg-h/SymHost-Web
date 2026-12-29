"use strict";

const palettes = JSON.parse(localStorage.getItem("chat-colors") || "{}");
function currentTheme() {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}
function palette() {
  return (palettes[currentTheme()] ??= {});
}
function inkOn(color) {
  const [r, g, b] = color
    .slice(1)
    .match(/../g)
    .map((hex) => {
      const v = parseInt(hex, 16) / 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.179 ? "#17171a" : "#ffffff";
}

function bindAgentColors(node, provider, name) {
  node.dataset.agent = provider;
  if (name) node.dataset.member = sid + "/" + name;
  paintAgent(node);
}
function agentColor(provider, member, kind) {
  const colors = palette();
  return (
    (member && colors[member + "." + kind]) || colors[provider + "." + kind]
  );
}
function paintAgent(node) {
  const { agent, member } = node.dataset;
  const reply = agentColor(agent, member, "reply");
  node.classList.toggle("hasReplyColor", Boolean(reply || palette().reply));
  node.style.setProperty(
    "--agent-name",
    agentColor(agent, member, "name") || "",
  );
  node.style.setProperty("--agent-reply", reply || "");
  node.style.setProperty("--agent-ink", reply ? inkOn(reply) : "");
}
function applyPalette() {
  const root = document.documentElement;
  const colors = palette();
  for (const key of ["chat", "my", "reply"]) {
    const color = colors[key];
    root.style.setProperty("--custom-" + key, color || "");
    root.style.setProperty(
      "--custom-" + key + "-ink",
      color ? inkOn(color) : "",
    );
  }
  for (const id of ["codex", "claude", "agy"])
    root.style.setProperty("--custom-" + id, colors[id + ".name"] || "");
  document.querySelectorAll("[data-agent]").forEach(paintAgent);
}
function setupSettings() {
  const dialog = $("settingsDialog");
  const language = $("language");
  const desktopBusy = $("desktopBusyMode");
  desktopBusy.value = localStorage.getItem("chat-desktop-busy") || "original";
  desktopBusy.onchange = () => {
    localStorage.setItem("chat-desktop-busy", desktopBusy.value);
    update();
  };
  const idle = $("idleMinutes");
  idle.value = localStorage.getItem("chat-idle-minutes") ?? "30";
  idle.onchange = () => localStorage.setItem("chat-idle-minutes", idle.value);
  let sample;
  function previewColors() {
    const { provider, name } = sample;
    const member = name && sid + "/" + name;
    const label = $("sampleName");
    label.textContent = name || tools[provider];
    label.className = "tool " + provider;
    label.style.color = agentColor(provider, member, "name") || "";
    const bubble = $("sampleReply");
    const reply = agentColor(provider, member, "reply");
    bubble.style.backgroundColor = reply || "";
    bubble.style.color = reply ? inkOn(reply) : "";
  }
  function saveColors() {
    localStorage.setItem("chat-colors", JSON.stringify(palettes));
    applyPalette();
    previewColors();
  }
  function renderColors() {
    const colors = palette();
    const defaults = getComputedStyle(document.documentElement);
    const base = (key) => defaults.getPropertyValue("--" + key).trim();
    const list = $("agentColors");
    const fields = [];
    function swatch(input, key, defaultValue, agent) {
      fields.push(() => (input.value = colors[key] || defaultValue()));
      input.oninput = () => {
        colors[key] = input.value;
        if (agent) sample = agent;
        saveColors();
        for (const fill of fields) fill();
      };
    }
    swatch($("chatColor"), "chat", () =>
      currentTheme() === "light" ? "#ffffff" : base("paper"),
    );
    swatch($("myColor"), "my", () => base("my"));
    swatch($("replyColor"), "reply", () => base("reply"));
    function row(provider, name) {
      const member = name && sid + "/" + name;
      const id = member || provider;
      const line = el("div", "agentRow");
      const label = el("span", "tool " + provider, name || tools[provider]);
      bindAgentColors(label, provider, name);
      if (name) label.append(el("span", "", tools[provider]));
      line.append(label);
      for (const kind of ["name", "reply"]) {
        const input = el("input");
        input.type = "color";
        input.setAttribute(
          "aria-label",
          (name || tools[provider]) +
            " · " +
            tr(kind === "name" ? "名称" : "回复气泡"),
        );
        swatch(
          input,
          id + "." + kind,
          () =>
            colors[provider + "." + kind] ||
            (kind === "reply" ? colors.reply || base("reply") : base(provider)),
          { provider, name },
        );
        line.append(input);
      }
      list.append(line);
    }
    list.replaceChildren();
    for (const provider of ["codex", "agy", "claude"]) row(provider);
    if (selected()?.members) {
      list.append(el("strong", "membersLabel", tr("当前群成员")));
      for (const m of selected().members) row(m.provider, m.name);
    }
    for (const fill of fields) fill();
    previewColors();
  }
  $("settings").onclick = $("chatSettings").onclick = () => {
    language.value = document.documentElement.lang;
    $("appearance").value = currentTheme();
    sample = selected()?.members?.[0] || {
      provider: selected()?.provider || $("provider").value,
    };
    renderColors();
    dialog.showModal();
    dialog.scrollTop = 0;
  };
  $("doneSettings").onclick = $("closeSettings").onclick = () => dialog.close();
  $("resetColors").onclick = () => {
    palettes[currentTheme()] = {};
    saveColors();
    renderColors();
  };
  $("appearance").onchange = (e) => {
    localStorage.setItem("chat-theme", e.target.value);
    theme(e.target.value === "dark");
    renderColors();
  };
  language.onchange = () => {
    localStorage.setItem("chat-language", language.value);
    localizePage(language.value);
    updateProjects({
      projects,
      defaultProject,
      agyOnline,
      permissionModes: permissions,
    });
    renderList();
    renderMessages();
    preview();
    update();
    renderColors();
  };
}

"use strict";
// Build an allowlisted DOM from Markdown tokens. Raw HTML stays literal.
function format(target, source) {
  const tags = {
    paragraph: "p",
    blockquote: "blockquote",
    em: "em",
    strong: "strong",
    del: "del",
  };
  function append(parent, tokens, depth = 0) {
    if (depth > 36) throw Error("nesting");
    for (const t of tokens) {
      if (t.type === "space") continue;
      if (t.type === "br") {
        parent.append(el("br"));
        continue;
      }
      if (t.type === "code" || t.type === "codespan") {
        const c = el("code", "", t.text);
        if (t.type === "codespan") {
          parent.append(c);
          continue;
        }
        const wrap = el("div", "snippet"),
          bar = el("div", "codebar"),
          button = el("button", "", "复制");
        button.type = "button";
        button.onclick = async () => {
          try {
            await navigator.clipboard.writeText(t.text);
            button.textContent = "已复制";
          } catch {
            button.textContent = "请手动复制";
          }
          setTimeout(() => (button.textContent = "复制"), 1800);
        };
        bar.append(el("span", "", (t.lang || "代码").split(" ")[0]), button);
        const pre = el("pre");
        pre.append(c);
        wrap.append(bar, pre);
        parent.append(wrap);
        continue;
      }
      if (t.type === "list") {
        const list = el(t.ordered ? "ol" : "ul");
        if (t.ordered) list.start = t.start;
        for (const item of t.items) {
          const li = el("li");
          if (item.task)
            li.append(document.createTextNode(item.checked ? "☑ " : "☐ "));
          append(li, item.tokens, depth + 1);
          list.append(li);
        }
        parent.append(list);
        continue;
      }
      if (t.type === "checkbox") continue;
      if (t.type === "table") {
        const outer = el("div", "tablewrap"),
          table = el("table");
        for (const [i, row] of [t.header, ...t.rows].entries()) {
          const tr = el("tr");
          row.forEach((cell, j) => {
            const td = el(i ? "td" : "th", t.align[j] || "");
            append(td, cell.tokens, depth + 1);
            tr.append(td);
          });
          table.append(tr);
        }
        outer.append(table);
        parent.append(outer);
        continue;
      }
      if (t.type === "hr") {
        parent.append(el("hr"));
        continue;
      }
      if (t.type === "link" || t.type === "image") {
        let link = el("span");
        try {
          const url = new URL(t.href);
          if (["https:", "http:"].includes(url.protocol)) {
            link = el("a");
            link.href = url.href;
            link.target = "_blank";
            link.rel = "noreferrer noopener";
          }
        } catch {}
        if (t.type === "image") link.textContent = t.text || "图片";
        else append(link, t.tokens, depth + 1);
        parent.append(link);
        continue;
      }
      if (t.type === "heading" || Object.hasOwn(tags, t.type)) {
        const n = el(
          t.type === "heading" ? "h" + Math.min(6, t.depth) : tags[t.type],
        );
        append(n, t.tokens, depth + 1);
        parent.append(n);
        continue;
      }
      if (t.type === "text" && t.tokens) {
        append(parent, t.tokens, depth + 1);
        continue;
      }
      parent.append(document.createTextNode(t.text ?? t.raw ?? ""));
    }
  }
  try {
    append(target, marked.lexer(source, { gfm: true, breaks: true }));
  } catch {
    target.textContent = source;
  }
}

"""UI-only tool summaries. Never include tool output or model reasoning."""

import re
import time

LABELS = {
    "command": "正在执行命令",
    "edit": "正在修改文件",
    "read": "正在读取文件",
    "search": "正在搜索",
    "tool": "正在调用工具",
}


def activity(job, label=None):
    job["activeAt"] = time.monotonic()
    if label:
        job["activity"] = label


def preview(value):
    if not isinstance(value, str):
        return ""
    if re.search(
        r"(?i)(authorization:|bearer\s|password|secret|token[=:\s]|api[_-]?key|sk-[\w-]{12,}|://[^/\s]+:[^/\s]+@)",
        value,
    ):
        return "•••"
    text = " ".join(value.split())
    return text[:320] + "…" if len(text) > 320 else text


def step(job, key, kind, detail, state="running", summary=None):
    steps = job.setdefault("steps", {})
    old = steps.get(key)
    if not old:
        job["operations"] = job.get("operations", 0) + 1
        if len(steps) >= 120:
            steps.pop(next(iter(steps)))
    entry = dict(kind=kind, detail=preview(detail), state=state)
    if old and not entry["detail"]:
        entry["detail"] = old["detail"]
    summary = preview(summary) or (old or {}).get("summary")
    if summary and summary != entry["detail"]:
        entry["summary"] = summary
    steps[key] = entry
    activity(job, LABELS[kind] if state == "running" else "正在处理")


def update(job, text, key=None):
    """Public progress prose, never thought/reasoning or tool output."""
    if not text or not text.strip():
        return
    steps = job.setdefault("steps", {})
    if key is None:
        key = ("update", job.get("updates", 0))
        job["updates"] = key[1] + 1
    if key not in steps and len(steps) >= 120:
        steps.pop(next(iter(steps)))
    steps[key] = dict(kind="update", state="done", detail=text.strip()[:4000])
    activity(job, "正在处理")


def codex(job, item, finished):
    if item["type"] in ("agentMessage", "agent_message"):
        if item.get("phase") == "commentary":
            update(job, item.get("text"), item.get("id"))
        return
    kind = {
        "commandExecution": "command",
        "command_execution": "command",
        "fileChange": "edit",
        "file_change": "edit",
        "imageView": "read",
        "mcpToolCall": "tool",
        "mcp_tool_call": "tool",
        "dynamicToolCall": "tool",
        "webSearch": "search",
        "web_search": "search",
        "toolCall": "tool",
    }.get(item["type"])
    if not kind:
        return
    detail = item.get("command") or item.get("path") or item.get("tool")
    if kind == "edit":
        detail = ", ".join(c["path"] for c in item.get("changes", []) if c.get("path"))
    failed = (
        item.get("status") in ("failed", "declined", "denied")
        or item.get("exitCode")
        or item.get("success") is False
    )
    step(
        job,
        item.get("id"),
        kind,
        detail,
        "failed" if failed else "done" if finished else "running",
    )


def antigravity(job, tool):
    kind = {
        "execute": "command",
        "edit": "edit",
        "read": "read",
        "search": "search",
    }.get(tool.get("kind"), "tool")
    args = tool.get("rawInput") or {}
    detail = None
    if isinstance(args, dict):
        detail = (
            args.get("command")
            or args.get("CommandLine")
            or args.get("path")
            or args.get("Path")
            or args.get("AbsolutePath")
            or args.get("TargetFile")
        )
    state = {"completed": "done", "failed": "failed"}.get(tool.get("status"), "running")
    summary = args.get("toolSummary") if isinstance(args, dict) else None
    step(job, tool["toolCallId"], kind, detail or tool.get("title"), state, summary)


def claude(job, event):
    content = event.get("message", {}).get("content", [])
    if not isinstance(content, list):
        return
    for block in content:
        if block["type"] == "tool_use":
            for text in job.pop("pendingNotes", []):
                update(job, text)
            args = block.get("input") or {}
            kind = {
                "Read": "read",
                "Write": "edit",
                "Edit": "edit",
                "Bash": "command",
                "Grep": "search",
                "Glob": "search",
            }.get(block["name"], "tool")
            step(
                job,
                block["id"],
                kind,
                args.get("command")
                or args.get("file_path")
                or args.get("path")
                or block["name"],
            )
        elif block["type"] == "tool_result":
            key = block["tool_use_id"]
            old = job.get("steps", {}).get(key)
            if old:
                step(
                    job,
                    key,
                    old["kind"],
                    old["detail"],
                    "failed" if block.get("is_error") else "done",
                )
        elif block["type"] == "text" and event["type"] == "assistant":
            job.setdefault("pendingNotes", []).append(block.get("text", ""))
            activity(job, "正在生成回复…")

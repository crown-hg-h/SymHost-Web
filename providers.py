import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from collections import deque
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

import uploads

HOME = Path.home()
BASE = HOME / "Library/Application Support/SymHost/projects"
AG = HOME / ".gemini/antigravity"
CC = HOME / ".claude/projects"
ID = re.compile("[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def load(path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}


def date(raw):
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone()
    except (ValueError, OSError, OverflowError):
        return None


def turn(role, ts, txt):
    dt = date(ts)
    return {
        "role": role,
        "time": dt.strftime("%Y-%m-%d %H:%M:%S") if dt else "",
        "text": txt.strip()[:64000],
    }


def lines(path):
    with path.open("rb") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                yield d


@lru_cache(500)
def codex_cwd(path, inode):
    first = next(lines(path), {})
    return first.get("payload", {}).get("cwd", "")


def key(path):
    return hashlib.sha256(str(path).encode()).hexdigest()[:24]


def codex_projects():
    folder = HOME / ".codex"
    database = folder / ".codex-global-state.sqlite"
    if database.is_file():
        try:
            with closing(
                sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=0.5)
            ) as db:
                rows = db.execute(
                    "SELECT key, value FROM settings WHERE scope='global' "
                    "AND key IN ('local-projects', 'thread-project-assignments')"
                )
                return {key: json.loads(value) for key, value in rows}
        except (sqlite3.Error, ValueError):
            pass
    return load(folder / ".codex-global-state.json")


class Projects:
    def __init__(self):
        self.items = {}
        self.ids = {}
        self.default = self.add(BASE, "默认工作区")
        data = codex_projects()
        self.assignments = data.get("thread-project-assignments", {})
        for ident, p in data.get("local-projects", {}).items():
            for root in p.get("rootPaths", []):
                pid = self.add(root, p.get("name", ""))
                if pid:
                    self.ids.setdefault(ident, pid)

    def add(self, path, label=""):
        if not path:
            return ""
        try:
            p = Path(path)
            if not p.is_absolute():
                return ""
            p = p.resolve()
            if not p.is_dir() or p in (HOME, Path("/"), Path("/Volumes")):
                return ""
            if not (p.is_relative_to(HOME) or p.is_relative_to("/Volumes")):
                return ""
            if (
                p.is_relative_to(HOME)
                and p != BASE
                and p.relative_to(HOME).parts[0].startswith(".")
            ):
                return ""
            pid = key(p)
            self.items.setdefault(pid, dict(id=pid, name=label or p.name, path=str(p)))
            return pid
        except (OSError, ValueError, RuntimeError, TypeError):
            return ""

    def bind(self, row, path, provider):
        original = Path(path) if path else None
        pid = ""
        if provider == "codex":
            pid = self.ids.get(
                self.assignments.get(row["sid"], {}).get("projectId"), ""
            )
        pid = pid or self.add(original)
        item = self.items.get(pid, {})
        row.update(
            provider=provider,
            projectId=pid,
            project=item.get("name")
            or (original.name if original else "")
            or "未关联项目",
        )

    def public(self):
        rows = []
        for p in self.items.values():
            try:
                label = "~/" + str(Path(p["path"]).relative_to(HOME))
            except ValueError:
                label = p["path"]
            rows.append(dict(p, path=label))
        return rows


def agy_bin():
    return os.getenv("AGY_BIN") or shutil.which("agy") or str(HOME / ".local/bin/agy")


def model_choices(provider):
    if provider == "codex":
        cache = load(HOME / ".codex/models_cache.json")
        return {
            m["slug"]: dict(
                name=m.get("display_name") or m["slug"],
                fast="fast" in m.get("additional_speed_tiers", []),
                efforts=[
                    level["effort"] for level in m.get("supported_reasoning_levels", [])
                ],
                defaultEffort=m.get("default_reasoning_level"),
            )
            for m in cache.get("models", [])
            if m.get("slug") and m.get("visibility") == "list"
        }
    if provider == "claude":
        return {
            "sonnet": dict(name="Sonnet", efforts=["low", "medium", "high"]),
            "opus": dict(
                name="Opus",
                fast=True,
                efforts=["low", "medium", "high", "xhigh", "max"],
            ),
            "haiku": dict(name="Haiku"),
        }
    if provider == "agy":
        output = subprocess.check_output(
            [agy_bin(), "models"],
            text=True,
            timeout=15,
            stderr=subprocess.DEVNULL,
        )
        return {
            key: dict(name=name)
            for line in output.splitlines()
            if "\t" in line
            for key, name in [line.split("\t", 1)]
        }
    raise ValueError("未知工具。")


def claude_command(sid, speed="", permission=""):
    settings = {"disableAllHooks": True}
    if speed:
        settings["fastMode"] = speed == "fast"
    args = [
        os.getenv("CLAUDE_BIN") or shutil.which("claude") or "/opt/homebrew/bin/claude",
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--tools",
        "Read,Glob,Grep,Edit,Write,Bash" if permission else "",
        "--permission-mode",
        permission or "dontAsk",
        "--disable-slash-commands",
        "--strict-mcp-config",
        "--setting-sources",
        "user",
        "--settings",
        json.dumps(settings),
    ]
    if permission:
        args.extend(
            ["--permission-prompt-tool", "stdio", "--input-format", "stream-json"]
        )
    if sid:
        args.extend(["--resume", sid])
    return args


@lru_cache(90)
def claude_history(path, mtime):
    name = project = preview = ""
    items = deque(maxlen=120)
    active = False
    for rec in lines(path):
        if rec.get("isSidechain") or rec.get("isMeta"):
            continue
        if not project:
            project = rec.get("cwd") or ""
        role = rec.get("type")
        if role == "ai-title":
            name = rec.get("aiTitle") or name
            continue
        if role not in ("user", "assistant"):
            continue
        msg = rec.get("message") or {}
        if not isinstance(msg, dict):
            continue
        data = msg.get("content")
        photos = uploads.refs(uploads.embedded(data)) if role == "user" else []
        if isinstance(data, list):
            data = "\n".join(
                str(a.get("text", ""))
                for a in data
                if isinstance(a, dict) and a.get("type") == "text"
            )
        if photos and not data:
            data = "图片"
        if not isinstance(data, str) or not data.strip():
            continue
        if data.lstrip().startswith(
            (
                "<command-",
                "<local-command",
                "<system-reminder",
                "<task-notification",
                "<ide_",
            )
        ):
            continue
        if role == "user" and not preview:
            preview = data.strip().splitlines()[0][:64]
        active = role == "user" or msg.get("stop_reason") == "tool_use"
        items.append(dict(turn(role, rec.get("timestamp"), data), images=photos))
    return project, name or preview or "Claude Code", list(items), active


@lru_cache(120)
def ag_history(path, mtime):
    items = deque(maxlen=120)
    for d in lines(path):
        t = d.get("type")
        role = (
            "user"
            if t == "USER_INPUT" and d.get("source") == "USER_EXPLICIT"
            else "assistant"
            if t == "PLANNER_RESPONSE" and d.get("source") == "MODEL"
            else ""
        )
        txt = d.get("content")
        if not role or not isinstance(txt, str):
            continue
        txt = (
            txt.split("<ADDITIONAL_METADATA>")[0]
            .split("<USER_SETTINGS_CHANGE>")[0]
            .strip()
        )
        txt = re.sub(r"</?USER_REQUEST>", "", txt).strip()
        if txt and not txt.startswith("<CONTEXT_SUMMARY>"):
            items.append(turn(role, d.get("created_at") or d.get("timestamp"), txt))
    return list(items)


def ag_info():
    summary = {}
    try:
        with closing(
            sqlite3.connect(
                (AG / "conversation_summaries.db").as_uri() + "?mode=ro",
                uri=True,
                timeout=0.4,
            )
        ) as c:
            for sid, name, paths in c.execute(
                "SELECT conversation_id,title,workspace_uris FROM conversation_summaries"
            ):
                cwd = ""
                try:
                    for uri in json.loads(paths or "[]"):
                        url = urlsplit(uri)
                        if url.scheme == "file" and url.hostname in (None, "localhost"):
                            cwd = unquote(url.path)
                            break
                except (ValueError, TypeError):
                    pass
                summary[sid] = (name, cwd)
    except sqlite3.Error:
        pass
    return summary


def gateway(route, data=None, timeout=8):
    req = Request(
        "http://127.0.0.1:8886/api/agy-native/" + route,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(req, timeout=timeout) as resp:
        d = json.load(resp)
        if not d.get("ok"):
            raise ValueError("Antigravity unavailable")
        return d


_cache = {}
_cache_lock = threading.Lock()


def ag_list(force=False):
    with _cache_lock:
        if not force and time.monotonic() < _cache.get("expires", 0):
            return _cache["rows"], _cache["connected"]
        try:
            data = gateway("conversations", timeout=5)
            rows = {
                r["id"]: r
                for r in data["conversations"]
                if ID.fullmatch(r.get("id", ""))
            }
            _cache.update(rows=rows, expires=time.monotonic() + 3, connected=True)
        except Exception:
            _cache.update(
                rows=_cache.get("rows", {}),
                expires=time.monotonic() + 10,
                connected=False,
            )
        return _cache["rows"], _cache["connected"]


_details = {}


def ag_detail(sid, force=False):
    until, result = _details.get(sid, (0, None))
    if not force and time.monotonic() < until:
        return result
    obj = gateway("conversation?id=" + sid)["conversation"]
    items = deque(maxlen=120)
    for t in obj.get("turns", []):
        role = t.get("role")
        if role not in ("user", "assistant"):
            continue
        for m in [t] if role == "user" else t.get("messages", []):
            photos = (
                uploads.refs(uploads.ag_images(sid, m.get("images")))
                if role == "user"
                else []
            )
            if m.get("text") or photos:
                items.append(
                    dict(
                        turn(
                            role,
                            m.get("createdAt") or t.get("createdAt"),
                            m.get("text") or "图片",
                        ),
                        images=photos,
                    )
                )
    result = (list(items), bool(obj.get("waitingInput")))
    _details[sid] = (time.monotonic() + 3, result)
    return result


def collect(codex):
    projects = Projects()
    for path, st, row in codex.values():
        projects.bind(row, codex_cwd(path, st.st_ino), "codex")
    rows = dict(codex)
    for path in CC.glob("*/*.jsonl"):
        try:
            if (
                not ID.fullmatch(path.stem)
                or path.is_symlink()
                or not path.resolve().is_relative_to(CC)
            ):
                continue
            st = path.stat()
            cwd, name, msgs, running = claude_history(path, st.st_mtime_ns)
            if not msgs:
                continue
            sid = "claude-" + path.stem
            row = dict(
                sid=sid,
                title=name[:96],
                updated=int(st.st_mtime * 1000),
                external=running and time.time() - st.st_mtime < 180,
            )
            projects.bind(row, cwd, "claude")
            row["homeOnly"] = cwd == str(HOME)
            row["readonly"] = not row["projectId"] and not row["homeOnly"]
            rows[sid] = (path, st, row)
        except (OSError, ValueError):
            continue
    native, connected = ag_list()
    details = ag_info()
    local = {
        p.parts[-4]: p
        for p in (AG / "brain").glob("*/.system_generated/logs/transcript.jsonl")
        if ID.fullmatch(p.parts[-4]) and p.resolve().is_relative_to(AG / "brain")
    }
    for raw in set(native) | set(local):
        try:
            item = native.get(raw, {})
            sid = "agy-" + raw
            path = local.get(raw)
            st = (
                path.stat()
                if path
                else SimpleNamespace(st_mtime=0, st_mtime_ns=0, st_size=0)
            )
            dt = date(item.get("updatedAt"))
            ts = max(st.st_mtime, dt.timestamp() if dt else 0)
            name, cwd = details.get(raw, ("", ""))
            title = item.get("title") or name
            if not title and path:
                title = next(
                    (
                        m["text"][:52]
                        for m in ag_history(path, st.st_mtime_ns)
                        if m["role"] == "user"
                    ),
                    "",
                )
            row = dict(
                sid=sid,
                title=title or "Antigravity",
                updated=int(ts * 1000),
                external=bool(item.get("running")),
                readonly=not (connected and item),
                native=bool(item),
            )
            if raw in _details:
                row["waiting"] = _details[raw][1][1]
            projects.bind(row, item.get("cwd") or cwd, "agy")
            rows[sid] = (path, st, row)
        except (OSError, ValueError):
            continue
    return rows, projects, connected


def claude_ready():
    import socket

    url = urlsplit(
        load(HOME / ".claude/settings.json")
        .get("env", {})
        .get("ANTHROPIC_BASE_URL", "")
    )
    if url.hostname not in ("127.0.0.1", "::1", "localhost") or not url.port:
        return True
    try:
        with socket.create_connection((url.hostname, url.port), timeout=0.6):
            return True
    except OSError:
        return False

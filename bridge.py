import contextlib
import fcntl
import json
import os
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import threading
import time
import uuid
from collections import deque
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import codex_chat
import desktop_queue
import providers
import uploads

BIN = Path(
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
)
BIN = os.getenv("CODEX_BIN") or (
    str(BIN) if BIN.is_file() else shutil.which("codex") or "codex"
)

LOCK_ERROR = "Codex 会话连接状态已变化，请刷新后选择原会话或分支。"


def occupied(sid):
    if not ID.fullmatch(sid):
        return False
    try:
        with (root.parent / "thread-writer-locks" / (sid + ".lock")).open("rb") as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def command(sid=None, images=(), fork=False):
    cmd = [
        str(BIN),
        "exec",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--json",
        "--ignore-user-config",
        "--web-search",
        "disabled",
    ]
    for flag in [
        "shell_tool",
        "unified_exec",
        "apps",
        "plugins",
        "hooks",
        "multi_agent",
    ]:
        cmd.extend(["--disable", flag])
    if sid:
        cmd.append("fork" if fork else "resume")
    for path in images:
        cmd.extend(["--image", path])
    if sid:
        cmd.append(sid)
    return cmd + ["-"]


def environment():
    env = {
        k: os.environ[k]
        for k in ("HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "PATH", "LC_ALL")
        if k in os.environ
    }

    # Mirror the user's enabled loopback proxy without changing system settings.
    try:
        raw = subprocess.check_output(
            ["/usr/sbin/scutil", "--proxy"], text=True, timeout=3
        )
        cfg = dict(re.findall(r"^\s*(\w+) : (\S+)", raw, re.M))
        if cfg.get("HTTPSEnable") == "1" and cfg.get("HTTPSProxy") == "127.0.0.1":
            port = int(cfg["HTTPSPort"])
            if 0 < port <= 65535:
                env.update(
                    HTTPS_PROXY=f"http://127.0.0.1:{port}",
                    HTTP_PROXY=f"http://127.0.0.1:{port}",
                    NO_PROXY="localhost,127.0.0.1,::1",
                )
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        pass
    return env


TOKEN = secrets.token_urlsafe(32)
ID = re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")
lock = threading.RLock()
jobs = {}
events = {}
root = Path.home() / ".codex/sessions"
chatdir = providers.BASE


def registered(sid, path):
    # Some older rollouts have a different filename after migration.
    try:
        db = Path.home() / ".codex/state_5.sqlite"
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.5) as conn:
            return bool(
                conn.execute(
                    "SELECT 1 FROM threads WHERE id=? AND rollout_path=? AND archived=0",
                    (sid, str(path)),
                ).fetchone()
            )
    except sqlite3.Error:
        return False


def can_share(sid, path):
    try:
        db = Path.home() / ".codex/state_5.sqlite"
        with contextlib.closing(
            sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.5)
        ) as conn:
            return bool(
                conn.execute(
                    """SELECT 1 FROM threads WHERE id=? AND rollout_path=?
              AND archived=0 AND source IN ('vscode','exec','cli')
              AND COALESCE(thread_source,'user') IN ('user','voice_chat','realtime_voice')""",
                    (sid, str(path)),
                ).fetchone()
            )
    except sqlite3.Error:
        return False


def threads():
    names = codex_chat.titles()
    out = {}
    for path in root.rglob("*.jsonl"):
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                continue
            meta = codex_chat.metadata(path)
            if not meta:
                continue
            sid, project = meta
            if not ID.fullmatch(sid) or (
                not path.stem.endswith(sid) and not registered(sid, path)
            ):
                continue
            st = path.stat()
            if sid in out and out[sid][1].st_mtime >= st.st_mtime:
                continue
            name = names.get(sid, "")
            if not name:
                name = first_question(
                    path, st.st_ino, st.st_size if st.st_size < 160000 else 0
                )
            out[sid] = (
                path,
                st,
                {
                    "sid": sid,
                    "title": name[:100] or "新对话",
                    "project": project,
                    "updated": int(st.st_mtime * 1000),
                },
            )
        except (ValueError, OSError):
            continue
    return out


@lru_cache(512)
def first_question(path, inode, size):
    return next(
        (
            t.replace("\n", " ")[:68]
            for r, _, t in codex_chat.messages(path)
            if r == "user"
        ),
        "",
    )


@lru_cache(256)
def active(path, size, mtime):
    # Look backwards for the most recent turn boundary, including large tool output.
    with path.open("rb") as f:
        pos = size
        rest = b""
        while pos:
            n = min(pos, 131072)
            pos -= n
            f.seek(pos)
            lines = (f.read(n) + rest).split(b"\n")
            rest = lines.pop(0) if pos else b""
            for line in reversed(lines):
                if b"event_msg" not in line[:150]:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("type") != "event_msg":
                    continue
                typ = (rec.get("payload") or {}).get("type")
                if typ in ("task_complete", "turn_aborted", "task_aborted"):
                    return False
                if typ == "task_started":
                    return True
    return False


@lru_cache(12)
def history(path, size, mtime):
    messages = deque(maxlen=120)
    for role, ts, txt, photos in codex_chat.messages(path, with_images=True):
        messages.append(
            {"role": role, "time": ts, "text": txt[:64000], "images": photos}
        )
    return list(messages)


def busy(sid, entry):
    if sid in jobs:
        return "desktop" if jobs[sid].get("shared") else "web"
    p, st, _ = entry
    if (
        not events.get(sid, {}).get("shared")
        and events.get(sid, {}).get("end", 0) >= st.st_mtime
    ):
        return ""
    if entry[2]["provider"] != "codex":
        return "desktop" if entry[2].get("external") else ""
    if time.time() - st.st_mtime < 1800 and active(p, st.st_size, st.st_mtime_ns):
        return "desktop"
    return ""


def terminate(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def assign(job, actual):
    with lock:
        jobs.pop(job["key"], None)
        job["key"] = actual
        jobs[actual] = job


def run_ag(job, text, images=()):
    old = job["key"]
    sid = old[4:] if old != "new" else ""
    if sid and providers.ag_detail(sid, True)[1]:
        return False
    payload = {"id": sid, "text": text}
    if not sid and job["cwd"] != str(chatdir):
        payload["cwd"] = job["cwd"]
    with uploads.files(images, "agy") as paths:
        if paths:
            payload["imagePaths"] = paths
        out = providers.gateway("send", payload, timeout=135)
    actual = out.get("id", "")
    if not ID.fullmatch(actual) or (sid and sid != actual):
        raise ValueError()
    if not sid:
        assign(job, "agy-" + actual)
    start = time.monotonic()
    while time.monotonic() - start < 600:
        if job.get("stop"):
            providers.gateway("stop", {"id": actual}, timeout=20)
            return True
        time.sleep(1.5)
        rows, connected = providers.ag_list(True)
        cur = rows.get(actual)
        if (
            connected
            and cur
            and not cur.get("running")
            and time.monotonic() - start > 5
        ):
            return True
    return False


def submit_shared(job, path, offset, text, images):
    # Do not resume or steer the desktop thread. Only enqueue the user's confirmed input.
    sid = job["key"]
    outcome = "uncertain"
    error = ""
    try:
        settings = (BIN, environment(), chatdir)
        if not occupied(sid):
            outcome = "failed"
            error = LOCK_ERROR
        else:
            item = desktop_queue.add(settings, sid, job["request"], text, images)
            with lock:
                job["state"] = "queued"
            outcome = desktop_queue.track(settings, job, path, offset, item)
    except desktop_queue.QueueRejected:
        if job["state"] == "submitting":
            outcome = "failed"
            error = "Codex 未接受消息，请检查客户端版本与登录状态。"
    except Exception:
        pass
    finally:
        with lock:
            if outcome == "uncertain":
                error = "暂时无法确认桌面端是否接收，请先查看原会话和消息队列，避免重复发送。"
            job.update(state=outcome, error=error, end=time.time())
            jobs.pop(sid, None)
            events[sid] = job
            if len(events) > 128:
                events.pop(next(iter(events)))


def worker(job, text, images=()):
    with contextlib.ExitStack() as stack:
        execute(job, text, images, stack)


def execute(job, text, images, stack):
    sid = job["key"]
    proc = None
    timer = None
    error = ""
    completed = False
    try:
        provider = job["provider"]
        if provider == "agy":
            completed = run_ag(job, text, images)
            if not completed:
                error = "请到 Antigravity 桌面端确认任务状态。"
            return
        if provider == "claude":
            cmd = providers.claude_command(sid[7:] if sid != "new" else None)
            if images:
                cmd[cmd.index("--output-format") + 1] = "stream-json"
                cmd.extend(["--verbose", "--input-format", "stream-json"])
                text = uploads.claude_input(images, text)
            if sid == "new":
                chosen = str(uuid.uuid4())
                cmd.extend(["--session-id", chosen])
                sid = "claude-" + chosen
                assign(job, sid)
        else:
            paths = stack.enter_context(uploads.files(images, provider))
            parent = job.get("forkFrom")
            cmd = command(
                parent or (None if sid == "new" else sid), paths, bool(parent)
            )
        proc = subprocess.Popen(
            cmd,
            cwd=job["cwd"],
            env=environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        # Keep just the diagnostic category. Never expose raw stderr, credentials or prompts.
        diagnostics = set()

        def read_errors():
            with proc.stderr as output:
                for line in output:
                    if b"active writer" in line or b"thread-store conflict" in line:
                        diagnostics.add("lock")
                    if b"not found" in line and b"thread" in line:
                        diagnostics.add("missing")

        reader = threading.Thread(target=read_errors, daemon=True)
        reader.start()
        with lock:
            job["proc"] = proc
            if job.get("stop"):
                terminate(proc)
        timer = threading.Timer(600, terminate, args=(proc,))
        timer.daemon = True
        timer.start()
        proc.stdin.write(text.encode())
        proc.stdin.close()
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            typ = ev.get("type")
            if provider == "claude":
                if typ == "result":
                    actual = ev.get("session_id", "")
                    if not ID.fullmatch(actual) or (
                        sid != "new" and sid != "claude-" + actual
                    ):
                        error = "Claude 会话未能恢复。"
                        break
                    if not ev.get("is_error") and ev.get("subtype") == "success":
                        if sid == "new":
                            assign(job, "claude-" + actual)
                        completed = True
                    else:
                        error = "Claude Code 无法回复，请检查登录、模型和额度。"
                continue
            if typ == "thread.started":
                actual = ev.get("thread_id", "")
                if not ID.fullmatch(actual) or (sid != "new" and actual != sid):
                    error = "会话 ID 不一致，已停止。"
                    terminate(proc)
                    break
                if sid == "new":
                    with lock:
                        jobs.pop("new", None)
                        sid = actual
                        job["key"] = actual
                        jobs[sid] = job
            elif typ == "turn.completed":
                completed = True
            elif typ in ("error", "turn.failed"):
                msg = str(ev.get("message") or ev.get("error", "")).lower()
                error = (
                    "请在 Mac 上重新登录 Codex。"
                    if any(x in msg for x in ("401", "unauthorized", "expired token"))
                    else "模型服务暂时不可用，请检查 Mac 网络和 Codex 额度。"
                )
        proc.wait(timeout=8)
        reader.join(timeout=1)
        if "lock" in diagnostics:
            error = LOCK_ERROR
        elif "missing" in diagnostics:
            error = "Codex 找不到原会话，请刷新列表。"
        elif not completed and not error:
            error = (
                "回复超过 10 分钟，请检查会话记录。"
                if proc.returncode == -signal.SIGTERM
                else f"{'Codex' if provider == 'codex' else 'Claude Code'} 未完成回复（退出码 {proc.returncode}），请检查桌面端。"
            )
    except Exception:
        error = (
            "Antigravity 连接失败，请检查桌面端后刷新。"
            if job["provider"] == "agy"
            else "未能完成请求，请检查登录和网络。"
        )
    finally:
        if timer:
            timer.cancel()
        if proc and proc.poll() is None:
            terminate(proc)
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        with lock:
            sid = job["key"]
            jobs.pop(sid, None)
            job["state"] = (
                "stopped" if job.get("stop") else ("done" if completed else "failed")
            )
            job["error"] = (
                ""
                if completed or job.get("stop")
                else (error or "请求已中断，请稍后重试。")
            )
            job["end"] = time.time()
            job.pop("proc", None)
            events[sid] = job
            if len(events) > 128:
                events.pop(next(iter(events)))


def safe_job(j):
    return {
        k: j[k] for k in ("key", "state", "error", "request", "end", "shared") if k in j
    }


def handle(handler, post):
    url = urlsplit(handler.path)
    if not url.path.startswith("/api/codex-chat/"):
        return False

    def reply(code, payload):
        try:
            handler.send_raw(code, json.dumps(payload, ensure_ascii=False).encode())
        except (BrokenPipeError, ConnectionResetError):
            pass
        return True

    host = handler.headers.get("Host", "")
    bad = (
        handler.client_address[0] != "127.0.0.1"
        or host
        not in (
            f"127.0.0.1:{handler.server.server_port}",
            f"localhost:{handler.server.server_port}",
        )
        or handler.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        or handler.headers.get("X-SymHost") != "chat-v1"
    )
    if bad:
        return reply(403, {"error": "仅支持从本机总控台访问。"})
    action = url.path.removeprefix("/api/codex-chat/")
    try:
        if not post and action == "state":
            params = parse_qs(url.query)
            sid = params.get("sid", [""])[0]
            req = params.get("request", [""])[0]
            rows, projects, connected = providers.collect(threads())
            with lock:
                status = [dict(v[2], busy=busy(k, v)) for k, v in rows.items()]
                job = next(
                    (
                        v
                        for v in [*jobs.values(), *events.values()]
                        if req and v["request"] == req
                    ),
                    None,
                )
                if not job and sid != "new":
                    job = jobs.get(sid) or events.get(sid)
                snapshot = safe_job(job or {})
            if sid in rows and rows[sid][2]["provider"] == "codex":
                result_row = next(r for r in status if r["sid"] == sid)
                result_row["occupied"] = result_row["busy"] != "web" and occupied(sid)
                result_row["canShare"] = result_row["occupied"] and can_share(
                    sid, rows[sid][0]
                )
                if (
                    result_row["occupied"]
                    and snapshot.get("state") == "failed"
                    and not req
                ):
                    snapshot = {}
            status.sort(key=lambda row: -row["updated"])
            result = {
                "projects": projects.public(),
                "defaultProject": projects.default,
                "agyOnline": connected,
                "threads": status,
                "token": TOKEN,
                "job": snapshot,
                "sid": sid,
            }
            if sid in rows:
                path, st, row = rows[sid]
                detail = []
                if row["provider"] == "agy" and not row.get("readonly"):
                    try:
                        detail, waiting = providers.ag_detail(sid[4:])
                        row["waiting"] = waiting
                        for item in status:
                            if item["sid"] == sid:
                                item["waiting"] = waiting
                    except Exception:
                        pass
                image = params.get("image", [""])[0]
                if image:
                    if not secrets.compare_digest(
                        handler.headers.get("X-Chat-Token", "").encode(), TOKEN.encode()
                    ):
                        return reply(403, {"error": "请刷新页面。"})
                    if not re.fullmatch(r"[0-9a-f]{64}", image):
                        return reply(400, {"error": "图片参数无效。"})
                    if row["provider"] == "codex":
                        recent = history(path, st.st_size, st.st_mtime_ns)
                    elif row["provider"] == "claude":
                        recent = providers.claude_history(path, st.st_mtime_ns)[2]
                    else:
                        recent = detail
                    if any(image in m.get("images", []) for m in recent):
                        data = uploads.lookup(path, row["provider"], sid, image)
                        if data:
                            return reply(200, {"data": data})
                    return reply(404, {"error": "这张图片暂时不可用。"})
                rev = f"photos1-{st.st_size}-{st.st_mtime_ns}-{row['updated']}-{row.get('external')}-{row.get('readonly')}"
                if row.get("waiting"):
                    rev += "-wait"
                if row["provider"] == "agy" and (row.get("external") or sid in jobs):
                    rev += "-" + str(int(time.time() / 2))
                result["rev"] = rev
                if params.get("rev", [""])[0] != rev:
                    if row["provider"] == "codex":
                        result["messages"] = history(path, st.st_size, st.st_mtime_ns)
                    elif row["provider"] == "claude":
                        result["messages"] = providers.claude_history(
                            path, st.st_mtime_ns
                        )[2]
                    else:
                        msgs = detail
                        if not msgs and path:
                            msgs = providers.ag_history(path, st.st_mtime_ns)
                        result["messages"] = msgs
            return reply(200, result)
        if not post or action not in ("send", "stop"):
            return reply(404, {"error": "未知操作"})
        if (
            handler.headers.get("Origin") != "http://" + host
            or handler.headers.get_content_type() != "application/json"
            or not secrets.compare_digest(
                handler.headers.get("X-Chat-Token", "").encode(), TOKEN.encode()
            )
        ):
            return reply(403, {"error": "请刷新本页后重试。"})
        size = int(handler.headers.get("Content-Length", "0"))
        if not 1 <= size <= (uploads.MAX_BODY if action == "send" else 80000):
            return reply(413, {"error": "图片或消息超过大小限制。"})
        body = json.loads(handler.rfile.read(size))
        if not isinstance(body, dict):
            raise ValueError
        sid = body.get("sid")
        if not isinstance(sid, str) or not (
            sid == "new"
            or ID.fullmatch(sid.removeprefix("agy-").removeprefix("claude-"))
        ):
            raise ValueError
        if action == "send":
            try:
                images = uploads.decode(body.get("images", []))
            except ValueError:
                return reply(
                    400, {"error": "图片格式或大小不支持，请重新选择，最多 4 张。"}
                )
            rows, projects, connected = providers.collect(threads())
        with lock:
            if action == "stop":
                item = jobs.get(sid)
                if sid == "new" and (
                    not item or item.get("request") != body.get("request")
                ):
                    item = next(
                        (
                            x
                            for x in jobs.values()
                            if x["request"] == body.get("request")
                        ),
                        None,
                    )
                if not item or item["request"] != body.get("request"):
                    return reply(409, {"error": "只能停止本网页发起的当前任务。"})
                if item.get("shared") and item["state"] != "queued":
                    return reply(409, {"error": "只能撤回尚未被桌面端接收的消息。"})
                item["stop"] = True
                if item.get("proc"):
                    terminate(item["proc"])
                return reply(200, {"ok": True})
            text = body.get("text", "")
            if images and isinstance(text, str) and not text.strip():
                text = "请分析所附图片。"
            fork = body.get("fork") is True
            shared = body.get("shared") is True
            if shared and (
                fork
                or sid == "new"
                or not ID.fullmatch(sid)
                or body.get("confirmNative") is not True
            ):
                return reply(400, {"error": "共用原会话需确认沿用 Codex 桌面权限。"})
            if fork and (sid == "new" or not ID.fullmatch(sid)):
                raise ValueError
            req = body.get("request")
            if (
                not isinstance(text, str)
                or not 1 <= len(text.strip()) <= 12000
                or not isinstance(req, str)
                or not ID.fullmatch(req)
            ):
                raise ValueError
            for item in [*jobs.values(), *events.values()]:
                if item["request"] == req:
                    return reply(200, safe_job(item))
            if sid != "new":
                entry = rows.get(sid)
                if not entry:
                    return reply(404, {"error": "本机找不到该会话。"})
                if shared:
                    if not occupied(sid) or not can_share(sid, entry[0]):
                        return reply(409, {"error": LOCK_ERROR})
                elif (
                    not fork and ID.fullmatch(sid) and sid not in jobs and occupied(sid)
                ):
                    return reply(409, {"error": LOCK_ERROR})
                if sid in jobs or (not fork and not shared and busy(sid, entry)):
                    return reply(409, {"error": "这条会话仍在回复，请稍后再发。"})
                row = entry[2]
                if row.get("waiting"):
                    return reply(
                        409, {"error": "请先在 Antigravity 桌面端处理待确认事项。"}
                    )
                if row.get("readonly"):
                    return reply(409, {"error": "原会话当前只能查看，请新建对话。"})
                provider = row["provider"]
                pid = row["projectId"]
                if (
                    body.get("provider", provider) != provider
                    or body.get("project", pid) != pid
                ):
                    return reply(
                        409, {"error": "已有会话不能更换工具或项目。请新建会话。"}
                    )
            else:
                provider = body.get("provider", "codex")
                pid = body.get("project", projects.default)
                if (
                    provider not in ("codex", "claude", "agy")
                    or not isinstance(pid, str)
                    or pid not in projects.items
                ):
                    return reply(400, {"error": "请选择有效项目和工具。"})
                if provider == "agy" and not connected:
                    return reply(409, {"error": "请先打开 Antigravity 桌面端。"})
            cwd = projects.items[pid]["path"] if pid else str(chatdir)
            if sid != "new" and provider == "claude" and row.get("homeOnly"):
                cwd = str(Path.home())
            if provider == "claude" and not providers.claude_ready():
                return reply(
                    503,
                    {
                        "error": "Claude Code 的本机代理离线，请先启动 CC Switch 再发送。"
                    },
                )
            if provider == "agy" and body.get("confirmNative") is not True:
                return reply(400, {"error": "需确认沿用 Antigravity 桌面权限。"})
            if fork and provider != "codex":
                raise ValueError
            parent = sid if fork else None
            if fork:
                sid = "new"
            if sid in jobs or len(jobs) >= 3:
                return reply(409, {"error": "请等待当前会话完成。"})
            job = {
                "key": sid,
                "request": req,
                "state": "running",
                "provider": provider,
                "cwd": cwd,
            }
            if parent:
                job["forkFrom"] = parent
            jobs[sid] = job
            events.pop(sid, None)
            if shared:
                job.update(shared=True, state="submitting")
                threading.Thread(
                    target=submit_shared,
                    args=(job, entry[0], entry[1].st_size, text.strip(), images),
                    daemon=True,
                ).start()
            else:
                threading.Thread(
                    target=worker, args=(job, text.strip(), images), daemon=True
                ).start()
            snap = safe_job(job)
        return reply(202, snap)
    except (TypeError, ValueError, UnicodeError):
        return reply(400, {"error": "请检查输入，最多 12,000 字。"})
    except OSError:
        return reply(503, {"error": "暂时无法读取本机会话。"})

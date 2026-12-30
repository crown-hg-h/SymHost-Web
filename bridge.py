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
from functools import lru_cache, partial
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import approvals
import artifacts
import codex_chat
import desktop_queue
import progress
import providers
import quota
import rooms
import shared_codex
import uploads

BIN = Path(
    "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
)
BIN = os.getenv("CODEX_BIN") or (
    str(BIN) if BIN.is_file() else shutil.which("codex") or "codex"
)

CODEX_SOLO_PERMISSION = "full-access"
NO_DIRECT = "无法连接桌面端当前任务，消息未发送。请用共享启动器打开 ChatGPT，或在设置中允许排队。"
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
# jobs[sid] represents the room in the sidebar. Each user message has its own
# discussion and stop handle, but a native member session has just one writer.
discussions = {}
available = threading.Condition(lock)


def acquire_member(job, name):
    sid = job["key"]
    with available:
        job.pop("using", None)
        job.pop("started", None)
        job.update(waitingFor=name, speaker=name, steps={})
        available.notify_all()

        def ready():
            for other in discussions.get(sid, []):
                if other is job:
                    continue
                if other.get("using") == name or (
                    other.get("waitingFor") == name
                    and other["messageId"] < job["messageId"]
                ):
                    return False
            return True

        available.wait_for(lambda: job.get("stop") or ready())
        if job.get("stop"):
            return False
        job.pop("waitingFor")
        job["using"] = name
        return True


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
    for role, ts, txt, photos, run in codex_chat.messages(
        path, with_images=True, with_progress=True
    ):
        messages.append(
            {"role": role, "time": ts, "text": txt[:64000], "images": photos}
        )
        if run is not None:
            messages[-1]["run"] = run
    for msg in messages:
        for step in msg.get("run", {}).get("steps", []):
            step.pop("call", None)
    return list(messages)


def chat_messages(entry, detail):
    path, st, row = entry
    if row["provider"] == "codex":
        return history(path, st.st_size, st.st_mtime_ns)
    if row["provider"] == "claude":
        return providers.claude_history(path, st.st_mtime_ns)[2]
    return detail or (providers.ag_history(path, st.st_mtime_ns) if path else [])


def invite_history(body, rows, groups=None):
    source = body.get("source")
    if not source:
        return []
    count = body.get("historyCount")
    if (
        body["sid"] != "new"
        or not isinstance(source, str)
        or (source not in rows and source not in (groups or {}))
        or type(count) is not int
        or count not in (0, 20, 120)
    ):
        raise ValueError("请选择有效的原会话和共享范围。")
    if groups and source in groups:
        if groups[source]["projectId"] != body.get("project"):
            raise ValueError("请保留原会话的项目。")
        return (
            [
                m
                for m in rooms.history(source)["messages"]
                if m["role"] in ("user", "assistant") and m["text"].strip()
            ][-count:]
            if count
            else []
        )
    entry = rows[source]
    row = entry[2]
    members = body.get("members")
    if (
        not isinstance(members, list)
        or not members
        or not isinstance(members[0], dict)
        or members[0].get("provider") != row["provider"]
    ):
        raise ValueError("请保留原会话的智能体。")
    if row.get("projectId") and row["projectId"] != body.get("project"):
        raise ValueError("请保留原会话的项目。")
    if not count:
        return []
    detail = []
    if row["provider"] == "agy" and not row.get("readonly"):
        try:
            detail, _ = providers.ag_detail(source[4:])
        except (OSError, ValueError, KeyError):
            if not entry[0]:
                raise ValueError("暂时无法获取原会话记录。")
    texts = [
        m
        for m in chat_messages(entry, detail)
        if m["role"] in ("user", "assistant")
        and m["text"].strip()
        and not (m.get("images") and m["text"] == "图片")
    ]
    return [
        {k: m[k] for k in ("role", "text", "time") if k in m} for m in texts[-count:]
    ]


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
    if isinstance(proc, shared_codex.Connection):
        # A close can discard an unacknowledged interrupt. Use a separate
        # request so that the job's reader can keep handling its notifications.
        try:
            if proc.turn:
                with desktop_queue.connection(5) as request:
                    request(2, "turn/interrupt", proc.turn)
        finally:
            proc.ws.close()
        return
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


def idle_remaining(job):
    seconds = job.get("idleMinutes", 30) * 60
    return (
        seconds if "approval" in job else seconds - (time.monotonic() - job["activeAt"])
    )


def run_ag(job, text, images=()):
    old = "new" if job.get("speaker") else job["key"]
    sid = old[4:] if old != "new" else job.get("native", "")
    if sid and providers.ag_detail(sid, True)[1]:
        return False
    payload = {"id": sid, "text": text}
    if not sid and (job.get("speaker") or job["cwd"] != str(chatdir)):
        payload["cwd"] = job["cwd"]
    with uploads.files(images, "agy") as paths:
        if paths:
            payload["imagePaths"] = paths
        out = providers.gateway("send", payload, timeout=135)
    actual = out.get("id", "")
    if not ID.fullmatch(actual) or (sid and sid != actual):
        raise ValueError()
    if not sid and not job.get("speaker"):
        assign(job, "agy-" + actual)
    if job.get("speaker"):
        approvals.remember(job, actual)
    start = time.monotonic()
    job["activeAt"] = start
    updated = None
    while True:
        if job.get("stop"):
            providers.gateway("stop", {"id": actual}, timeout=20)
            return True
        time.sleep(1.5)
        rows, connected = providers.ag_list(True)
        cur = rows.get(actual)
        if connected and cur and cur.get("updatedAt") != updated:
            updated = cur.get("updatedAt")
            progress.activity(job, "正在处理")
        if job.get("idleMinutes", 30) and idle_remaining(job) <= 0:
            raise approvals.ClientError(
                "反重力桌面长时间无更新，已停止等待。请在桌面端确认任务状态。"
            )
        if (
            connected
            and cur
            and not cur.get("running")
            and time.monotonic() - start > 5
        ):
            if job.get("speaker"):
                detail, waiting = providers.ag_detail(actual, True)
                if waiting:
                    return False
                last_user = max(
                    (i for i, m in enumerate(detail) if m["role"] == "user"), default=-1
                )
                job["answer"] = "\n\n".join(
                    m["text"]
                    for m in detail[last_user + 1 :]
                    if m["role"] == "assistant"
                )
            return True


def submit_shared(job, path, offset, text, images):
    sid = job["key"]
    outcome = "uncertain"
    error = ""
    try:
        settings = (BIN, environment(), chatdir)
        if not occupied(sid):
            outcome = "failed"
            error = LOCK_ERROR
        elif turn := desktop_queue.shared_turn(sid, include_id=True):
            result = desktop_queue.rpc(
                *settings,
                "turn/steer",
                dict(
                    threadId=sid,
                    expectedTurnId=turn,
                    clientUserMessageId=job["request"],
                    input=uploads.codex_input(text, images),
                ),
            )
            if result.get("turnId") == turn:
                outcome = "delivered"
        elif job.get("directOnly"):
            outcome = "failed"
            error = NO_DIRECT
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


def finish(job, completed, error):
    with lock:
        sid = job["key"]
        if sid in discussions:
            running = discussions[sid]
            running.remove(job)
            if running:
                jobs[sid] = running[0]
            else:
                del discussions[sid]
                jobs.pop(sid, None)
            available.notify_all()
        else:
            jobs.pop(sid, None)
        job["state"] = (
            "stopped" if job.get("stop") else ("done" if completed else "failed")
        )
        job["error"] = "" if completed or job.get("stop") else error
        job["end"] = time.time()
        job.pop("answer", None)
        job.pop("steps", None)
        events[sid] = job
        if len(events) > 128:
            events.pop(next(iter(events)))


def discuss(job, room, targets):
    sid = room["sid"]
    spoken = set()
    following = []
    failed = False
    round_no = 1
    try:
        while (targets or following) and not job.get("stop"):
            if not targets:
                targets, following = following, []
                round_no += 1
                spoken.clear()
            member = targets.pop(0)
            if not acquire_member(job, member["name"]):
                break
            spoken.add(member["name"])
            native, seen = rooms.session(sid, member)
            job.update(
                steps={},
                native=native,
                bind=partial(rooms.bind, sid, member),
                speaker=member["name"],
                roundNumber=round_no,
                provider=member["provider"],
                model=member.get("model", ""),
                speed=member.get("speed", ""),
                permission=member.get("permission", ""),
                effort=member.get("effort", ""),
                answer="",
                error="",
            )
            if member["provider"] == "claude" and not providers.claude_ready():
                job["error"] = "Claude Code 的本机代理离线，请先启动 CC Switch。"
            else:
                prompt = rooms.prompt(
                    room, member, round_no, seen, job.get("messageId"), job
                )
                worker(job, prompt)
            job.pop("bind")
            job.pop("native")
            steps = list(job["steps"].values())
            for step in steps:
                if step["state"] == "running":
                    step["state"] = (
                        "stopped" if job.get("stop") or job["error"] else "unknown"
                    )
            if job.get("stop"):
                if steps:
                    rooms.append(sid, None, "", member, steps)
                break
            answer = job["answer"].strip()
            if not job["error"] and rooms.needs_verification(
                member["provider"], answer
            ):
                job["error"] = rooms.AG_VERIFY
            if job["error"] or not answer:
                failed = True
                rooms.append(
                    sid, "error", job["error"] or "未收到文字回复。", member, steps
                )
                continue
            rooms.append(sid, "assistant", answer, member, steps, job.get("seen"))
            for other in rooms.mentions(answer, room["members"]):
                if other["name"] == member["name"] or other in targets:
                    continue
                if other["name"] not in spoken:
                    targets.append(other)
                elif round_no < room["maxRounds"] and other not in following:
                    following.append(other)
    except (sqlite3.Error, OSError):
        finish(job, False, "无法读写群聊记录，请检查本机存储。")
    except Exception:
        finish(job, False, "群聊意外中断，请检查已收到的回复。")
        raise
    else:
        finish(job, not failed, "")


def wait_for_member_session(job, native):
    # Do not hold the global job lock across a socket request.
    try:
        while not job.get("stop"):
            owner = desktop_queue.shared_turn(native) if occupied(native) else ""
            if owner == "":
                if job.get("waitingSession"):
                    job["afterRelease"] = True
                    progress.activity(job, "正在恢复会话")
                return True
            with available:
                if not job.get("waitingSession"):
                    job["waitingSession"] = True
                    progress.activity(
                        job,
                        "桌面端独占原会话 · 尚未发送，释放后自动继续"
                        if owner is None
                        else "原会话正在执行其他任务 · 结束后自动继续",
                    )
                remaining = idle_remaining(job) if job.get("idleMinutes", 30) else 1
                if remaining <= 0:
                    raise approvals.ClientError(
                        "等待原会话超时，未发送消息。请在桌面端释放该会话后重试。"
                    )
                available.wait(timeout=min(1, remaining))
        return False
    finally:
        job.pop("waitingSession", None)


def execute(job, text, images, stack):
    group = bool(job.get("speaker"))
    sid = "new" if group else job["key"]
    native = job.get("native")
    now = time.monotonic()
    job.update(
        started=now,
        activeAt=now,
        activity="正在恢复会话" if native else "正在连接客户端",
        operations=0,
        timedOut=False,
        denied=False,
        pendingNotes=[],
    )
    proc = None
    timer = None
    error = ""
    completed = False
    try:
        provider = job["provider"]
        model = job.get("model") if group else None
        if provider == "codex" and not group:
            job.update(permission=CODEX_SOLO_PERMISSION, images=images)
            if sid == "new":
                job["bind"] = partial(assign, job)
            else:
                job["native"] = sid
        permission = job.get("permission", "")
        if provider == "agy" and not model and not permission:
            completed = run_ag(job, text, images)
            if not completed:
                error = "请到 Antigravity 桌面端确认任务状态。"
            return
        if provider == "agy":
            cmd = [providers.agy_bin(), "acp", "--stdio", "--sandbox"]
        elif provider == "codex":
            if group and native and not wait_for_member_session(job, native):
                return
            cmd = [str(BIN), "app-server", "--stdio"]
            if not permission:
                cmd.extend(
                    [
                        "--disable",
                        "shell_tool",
                        "--disable",
                        "unified_exec",
                        "-c",
                        "mcp_servers={}",
                        "-c",
                        'web_search="disabled"',
                    ]
                )
            for flag in ("apps", "plugins", "hooks", "multi_agent"):
                cmd.extend(["--disable", flag])
        elif provider == "claude":
            cmd = providers.claude_command(
                sid[7:] if sid != "new" else native, job.get("speed", ""), permission
            )
            if permission:
                text = (
                    json.dumps(
                        dict(type="user", message=dict(role="user", content=text))
                    )
                    + "\n"
                )
            if images:
                cmd.extend(["--input-format", "stream-json"])
                text = uploads.claude_input(images, text)
            if group:
                if not native:
                    cmd.extend(["--session-id", str(uuid.uuid4())])
                if model:
                    cmd.extend(["--model", model])
                if job.get("effort"):
                    cmd.extend(["--effort", job["effort"]])
            elif sid == "new":
                chosen = str(uuid.uuid4())
                cmd.extend(["--session-id", chosen])
                sid = "claude-" + chosen
                assign(job, sid)
        shared = provider == "codex" and group and shared_codex.SOCKET
        if shared:
            proc = shared_codex.Connection()
            stack.callback(proc.ws.close)
        else:
            proc = subprocess.Popen(
                cmd,
                cwd=job["cwd"],
                env=environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            stack.callback(proc.stdout.close)
            stack.callback(proc.stdin.close)
            # Keep just the diagnostic category. Never expose raw stderr, credentials or prompts.
            diagnostics = set()

            def read_errors():
                with proc.stderr as output:
                    for line in output:
                        if b"active writer" in line or b"thread-store conflict" in line:
                            diagnostics.add("lock")
                        if (
                            b"not found" in line and b"thread" in line
                        ) or b"No conversation found with session ID" in line:
                            diagnostics.add("missing")

            reader = threading.Thread(target=read_errors, daemon=True)
            reader.start()
        with lock:
            job["proc"] = proc
            if job.get("stop"):
                terminate(proc)

        def check_idle():
            nonlocal timer
            with lock:
                if (
                    job.get("proc") is not proc
                    or job.get("stop")
                    or (not shared and proc.poll() is not None)
                ):
                    return
                remaining = idle_remaining(job)
                if remaining <= 0:
                    job["timedOut"] = True
                    terminate(proc)
                else:
                    timer = threading.Timer(remaining, check_idle)
                    timer.daemon = True
                    timer.start()

        if job.get("idleMinutes", 30):
            check_idle()
        if provider in ("agy", "codex"):
            run = approvals.antigravity if provider == "agy" else approvals.codex
            job["answer"] = run(proc, job, text, lock)
            completed = True
            return
        proc.stdin.write(text.encode())
        if permission:
            proc.stdin.flush()
        else:
            proc.stdin.close()
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            typ = ev.get("type")
            if typ in (
                "assistant",
                "user",
                "tool_progress",
                "control_request",
                "result",
            ):
                progress.activity(job, "正在处理")
            if group and typ == "system" and ev.get("subtype") == "init":
                approvals.remember(job, ev["session_id"])
            if typ in ("assistant", "user"):
                progress.claude(job, ev)
            if typ == "control_request" and permission:
                approvals.claude_response(proc, job, ev, lock)
            if typ == "rate_limit_event":
                quota.record_claude(ev.get("rate_limit_info") or {})
            if typ == "result":
                proc.stdin.close()
                actual = ev.get("session_id", "")
                if not ID.fullmatch(actual) or (
                    sid != "new" and sid != "claude-" + actual
                ):
                    error = "Claude 会话未能恢复。"
                    break
                if not ev.get("is_error") and ev.get("subtype") == "success":
                    if group:
                        approvals.remember(job, actual)
                        job["answer"] = ev.get("result") or ""
                    elif sid == "new":
                        assign(job, "claude-" + actual)
                    completed = True
                else:
                    error = approvals.failure(ev.get("result") or ev.get("errors"))
        proc.wait(timeout=8)
        reader.join(timeout=1)
        if "lock" in diagnostics:
            error = LOCK_ERROR
        elif "missing" in diagnostics:
            if native:
                raise approvals.SessionMissing
            error = "Claude 会话未能恢复。"
        elif not completed and not error:
            error = (
                f"Claude Code 未完成回复（退出码 {proc.returncode}），请检查桌面端。"
            )
    except approvals.SessionMissing:
        if group:
            error = "暂时找不到原会话，已保留会话关联。请检查客户端后重试。"
        else:
            error = "Codex 找不到原会话，请刷新列表。"
    except approvals.ClientError as exc:
        error = str(exc)
    except approvals.ModeUnavailable:
        error = (
            "客户端未应用所选审核权限，未发送消息。请检查群设置与客户端权限。"
            if group or provider != "codex"
            else "Codex 未启用完全访问权限，消息未发送。请检查客户端权限。"
        )
    except FileNotFoundError:
        error = f"未找到 {provider} 或项目目录，请检查安装和路径。"
    except (EOFError, StopIteration, BrokenPipeError):
        error = "客户端连接提前关闭，未收到完整回复。"
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        error = approvals.failure(exc)
    finally:
        with lock:
            job.pop("proc", None)
            if not group:
                job.pop("bind", None)
                job.pop("images", None)
                job.pop("native", None)
            job.pop("pendingNotes", None)
            job.pop("afterRelease", None)
            if timer:
                timer.cancel()
        if proc and not shared and proc.poll() is None:
            terminate(proc)
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        with lock:
            if job["timedOut"]:
                completed = False
                error = (
                    "长时间未收到任务进度，已超时停止。可调整空闲超时后发送「继续」。"
                )
            elif job["denied"] and (not completed or not job.get("answer")):
                completed = False
                error = "本次操作未获批准。"
            if group:
                job["error"] = "" if completed else error
            else:
                finish(job, completed, error or "请求已中断，请稍后重试。")


def safe_job(j):
    result = {
        k: j[k]
        for k in (
            "key",
            "state",
            "error",
            "request",
            "end",
            "shared",
            "speaker",
            "roundNumber",
            "waitingFor",
            "waitingSession",
            "messageId",
            "approval",
        )
        if k in j
    }

    if j.get("steerKey") and not (j.get("stop") or j.get("approval") or j.get("steer")):
        result["steerKey"] = j["steerKey"]
    if j.get("state") == "running" and "started" in j:
        now = time.monotonic()
        result.update(
            elapsed=int(now - j["started"]),
            idle=int(now - j["activeAt"]),
            activity=j["activity"],
            operations=j["operations"],
            steps=list(j.get("steps", {}).values()),
            idleMinutes=j.get("idleMinutes", 30),
        )
    return result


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
        if not post and action in ("models", "quota"):
            provider = parse_qs(url.query).get("provider", [""])[0]
            if provider not in rooms.ENGINES:
                return reply(400, {"error": "请选择有效工具。"})
            if action == "quota":
                settings = (
                    (BIN, environment(), chatdir) if provider == "codex" else None
                )
                return reply(200, quota.read(provider, settings))
            try:
                return reply(200, {"models": providers.model_choices(provider)})
            except (OSError, subprocess.SubprocessError):
                return reply(503, {"error": "未能获取模型列表，请检查本机客户端。"})
        if not post and action == "state":
            params = parse_qs(url.query)
            sid = params.get("sid", [""])[0]
            req = params.get("request", [""])[0]
            attachment = params.get("file", [""])[0]
            if attachment:
                if not secrets.compare_digest(
                    handler.headers.get("X-Chat-Token", "").encode(), TOKEN.encode()
                ):
                    return reply(403, {"error": "请刷新页面。"})
                params.pop("rev", None)
            rows, projects, connected = providers.collect(threads())
            rooms.hide_sessions(rows)
            groups = rooms.listing(projects, sid)
            with lock:
                status = [dict(v[2], busy=busy(k, v)) for k, v in rows.items()]
                status.extend(
                    dict(
                        row,
                        busy="web" if key in jobs else "",
                        reviewing=any(
                            "approval" in j for j in discussions.get(key, ())
                        ),
                    )
                    for key, row in groups.items()
                )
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
                if sid in discussions:
                    turns = discussions[sid]
                    focused = next((j for j in turns if "approval" in j), None)
                    focused = focused or next(
                        (j for j in turns if j["request"] == req), turns[0]
                    )
                    snapshot = safe_job(focused)
                    snapshot["concurrent"] = [
                        safe_job(j) for j in turns if j is not focused
                    ]
                else:
                    snapshot = safe_job(job or {})
            if sid in rows and rows[sid][2]["provider"] == "codex":
                result_row = next(r for r in status if r["sid"] == sid)
                result_row["occupied"] = result_row["busy"] != "web" and occupied(sid)
                result_row["canShare"] = result_row["occupied"] and can_share(
                    sid, rows[sid][0]
                )
                if (
                    result_row["canShare"]
                    and result_row["busy"] == "desktop"
                    and shared_codex.SOCKET
                ):
                    with contextlib.suppress(OSError, approvals.ClientError):
                        result_row["direct"] = bool(desktop_queue.shared_turn(sid))
                if (
                    result_row["occupied"]
                    and snapshot.get("state") == "failed"
                    and not req
                ):
                    snapshot = {}
            status.sort(key=lambda row: -row["updated"])
            result = {
                "projects": projects.public(),
                "permissionModes": approvals.MODES,
                "codexSoloPermission": CODEX_SOLO_PERMISSION,
                "defaultProject": projects.default,
                "agyOnline": connected,
                "threads": status,
                "token": TOKEN,
                "job": snapshot,
                "sid": sid,
            }
            if sid in groups:
                result.update(rooms.history(sid, params.get("rev", [""])[0]))
            elif sid in rows:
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
                    result["messages"] = chat_messages(rows[sid], detail)
            if "messages" in result:
                selected = groups[sid] if sid in groups else rows[sid][2]
                root = projects.items.get(selected.get("projectId"), {}).get("path")
                files = artifacts.attachments(result["messages"], root)
                if attachment in files:
                    target = files[attachment]
                    mime = artifacts.IMAGES.get(
                        target.suffix.lower(), "application/octet-stream"
                    )
                    return handler.send_file(target, mime)
                result["files"] = {
                    href: dict(
                        name=file.name, image=file.suffix.lower() in artifacts.IMAGES
                    )
                    for href, file in files.items()
                }
            if attachment:
                return reply(404, {"error": "附件不可用。"})
            return reply(200, result)
        if not post or action not in ("send", "stop", "group", "approve"):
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
            or (sid.startswith("group-") and ID.fullmatch(sid[6:]))
            or ID.fullmatch(sid.removeprefix("agy-").removeprefix("claude-"))
        ):
            raise ValueError
        if action == "group":
            rows, projects, _ = providers.collect(threads())
            rooms.hide_sessions(rows)
            groups = rooms.listing(projects)
            try:
                recent = invite_history(body, rows, groups)
            except ValueError as exc:
                return reply(400, {"error": str(exc)})
            with lock:
                if sid != "new" and sid in jobs:
                    return reply(409, {"error": "请在本轮讨论结束后编辑群聊。"})
                try:
                    return reply(200, {"sid": rooms.save(body, projects, recent)})
                except ValueError as exc:
                    return reply(400, {"error": str(exc)})
        if action == "send":
            try:
                images = uploads.decode(body.get("images", []))
            except ValueError:
                return reply(
                    400, {"error": "图片格式或大小不支持，请重新选择，最多 4 张。"}
                )
            if "steer" in body:
                text = body.get("text")
                req = body.get("request")
                if (
                    (sid.startswith("group-") and images)
                    or not isinstance(text, str)
                    or not 1 <= len(text.strip()) <= 12000
                    or not isinstance(req, str)
                    or not ID.fullmatch(req)
                    or not body["steer"]
                ):
                    raise ValueError
                with lock:
                    job = next(
                        (
                            j
                            for j in discussions.get(sid, [jobs.get(sid)])
                            if j and j.get("steerKey") == body["steer"]
                        ),
                        None,
                    )
                    if (
                        not job
                        or job.get("stop")
                        or job.get("approval")
                        or job.get("steer")
                    ):
                        return reply(
                            409,
                            {"error": "当前任务暂时无法接收补充消息，请查看任务状态。"},
                        )
                    group = sid.startswith("group-")
                    if group:
                        targets = rooms.mentions(text, job["members"])
                        if len(targets) != 1 or targets[0]["name"] != job["using"]:
                            return reply(409, {"error": "请只点名正在执行的成员。"})

                    def accepted():
                        if group:
                            job["messageId"] = rooms.append(sid, "user", text.strip())

                    try:
                        pending = approvals.steer(
                            job, req, text.strip(), accepted, images
                        )
                    except (OSError, ValueError):
                        return reply(
                            409,
                            {"error": "当前任务暂时无法接收补充消息，请查看任务状态。"},
                        )
                if not pending["done"].wait(8):
                    return reply(
                        504,
                        {
                            "error": "尚未收到客户端确认，请先查看消息记录，避免重复发送。"
                        },
                    )
                if not pending["ok"]:
                    return reply(
                        409, {"error": "当前任务暂时无法接收补充消息，请查看任务状态。"}
                    )
                with lock:
                    return reply(200, dict(safe_job(job), steered=True))
            rows, projects, connected = providers.collect(threads())
            rooms.hide_sessions(rows)
        with lock:
            if action == "send" and (sid == "new" or sid.startswith("group-")):
                groups = rooms.listing(projects, sid)
            if action == "approve":
                if not any(
                    approvals.decide(j, body.get("approval"), body.get("allow"))
                    for j in discussions.get(sid, [jobs.get(sid)])
                ):
                    return reply(409, {"error": "审核请求已结束。"})
                return reply(200, {"ok": True})
            if action == "stop":
                item = next(
                    (
                        j
                        for j in discussions.get(sid, [])
                        if j["request"] == body.get("request")
                    ),
                    jobs.get(sid),
                )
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
                available.notify_all()
                if item.get("reviewEvent"):
                    item["reviewEvent"].set()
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
            idle = body.get("idleMinutes", 30)
            if type(idle) is not int or idle not in (0, 5, 10, 20, 30, 60, 120):
                return reply(400, {"error": "请选择有效的空闲超时。"})
            if (
                not isinstance(text, str)
                or not 1 <= len(text.strip()) <= 12000
                or not isinstance(req, str)
                or not ID.fullmatch(req)
            ):
                raise ValueError
            for item in [*jobs.values(), *events.values(), *discussions.get(sid, ())]:
                if item["request"] == req:
                    return reply(200, safe_job(item))
            if sid.startswith("group-"):
                room = groups.get(sid)
                if not room or room["readonly"]:
                    return reply(404, {"error": "找不到群聊或关联项目。"})
                if images:
                    return reply(400, {"error": "群聊暂只支持文字消息。"})
                if (sid not in jobs and len(jobs) >= 3) or len(
                    discussions.get(sid, ())
                ) >= 12:
                    return reply(409, {"error": "当前排队任务较多，请稍后再发。"})
                targets = rooms.mentions(text, room["members"])
                if not targets and text.lstrip().startswith(("@", "＠")):
                    return reply(400, {"error": "未找到点名的成员，请点击群成员昵称。"})
                targets = targets or room["members"].copy()
                job = dict(
                    key=sid,
                    idleMinutes=idle,
                    request=req,
                    state="running",
                    members=room["members"],
                    cwd=projects.items[room["projectId"]]["path"],
                )
                job["messageId"] = rooms.append(sid, "user", text.strip())
                job["waitingFor"] = targets[0]["name"]
                job["speaker"] = targets[0]["name"]
                discussions.setdefault(sid, []).append(job)
                jobs.setdefault(sid, job)
                events.pop(sid, None)
                threading.Thread(
                    target=discuss,
                    args=(job, room, targets),
                    daemon=True,
                ).start()
                return reply(202, safe_job(job))
            if sid != "new":
                entry = rows.get(sid)
                if not entry:
                    return reply(404, {"error": "本机找不到该会话。"})
                if shared:
                    desktop_active = active(
                        entry[0], entry[1].st_size, entry[1].st_mtime_ns
                    )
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
                "idleMinutes": idle,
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
                # A desktop writer can accept queued messages without owning the
                # active turn on our server. Never silently downgrade a steer.
                job.update(
                    shared=True,
                    state="submitting",
                    directOnly=body.get("allowQueue") is not True
                    and (body.get("directOnly") is True or desktop_active),
                )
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
    except (OSError, sqlite3.Error):
        return reply(503, {"error": "暂时无法读取本机会话。"})

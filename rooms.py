"""Project group chats. Only the room transcript is shared across speakers."""

import json
import re
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime

import approvals
import providers

DB = providers.BASE.parent / "groups.sqlite3"
NAME = re.compile(r"[\w-]{1,20}")
ENGINES = {
    "codex": ("Codex",),
    "claude": ("Claude Code", "Claude"),
    "agy": ("Antigravity", "反重力"),
}


def session_table(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS private_runs (after_id INTEGER PRIMARY KEY, data TEXT)"
    )
    db.execute("""
        CREATE TABLE IF NOT EXISTS member_sessions (
            sid TEXT, name TEXT, provider TEXT, native TEXT, seen INTEGER DEFAULT 0,
            UNIQUE(sid, name)
        )
    """)


def session(sid, member):
    with closing(sqlite3.connect(DB)) as db:
        return db.execute(
            "SELECT native, seen FROM member_sessions WHERE sid=? AND name=? AND provider=?",
            (sid, member["name"], member["provider"]),
        ).fetchone() or ("", 0)


def bind(sid, member, native):
    with closing(sqlite3.connect(DB, isolation_level=None)) as db:
        db.execute(
            "INSERT INTO member_sessions(sid,name,provider,native) VALUES (?,?,?,?)",
            (sid, member["name"], member["provider"], native),
        )


def hide_sessions(rows):
    # Member threads contain group prompts. Keep them out of the solo chat list.
    if DB.is_file():
        with closing(sqlite3.connect(DB)) as db:
            for provider, native in db.execute(
                "SELECT provider, native FROM member_sessions"
            ):
                rows.pop(
                    native if provider == "codex" else provider + "-" + native, None
                )


def upgrade():
    if DB.is_file():
        with closing(sqlite3.connect(DB, isolation_level=None)) as db:
            session_table(db)
            columns = {row[1] for row in db.execute("PRAGMA table_info(rooms)")}
            if columns and "max_rounds" not in columns:
                db.execute(
                    "ALTER TABLE rooms ADD COLUMN max_rounds INTEGER NOT NULL DEFAULT 1"
                )


def save(body, projects, recent=()):
    sid = body.get("sid")
    title = body.get("title", "")
    context = body.get("context", "")
    if not isinstance(context, str) or len(context) > 4000:
        raise ValueError("共享上下文最多 4,000 字。")
    rounds = body.get("maxRounds", 1)
    if type(rounds) is not int or not 1 <= rounds <= 10:
        raise ValueError("讨论轮数须为 1 到 10 之间的整数。")
    members = body.get("members")
    pid = body.get("project")
    if sid == "new" and pid == "custom":
        path = body.get("path", "")
        if not isinstance(path, str):
            raise ValueError("请填写工作目录。")
        path = path.strip()
        if path.startswith("~/"):
            path = str(providers.HOME / path[2:])
        pid = projects.add(path)
        if not pid:
            raise ValueError("请填写 Mac 用户目录或 /Volumes 下已有的项目文件夹。")
    project = projects.items.get(pid)
    if not project or not isinstance(title, str) or not 1 <= len(title.strip()) <= 48:
        raise ValueError("请选择项目并填写群名（最多 48 字）。")
    if not isinstance(members, list) or not 2 <= len(members) <= 6:
        raise ValueError("请选择 2 至 6 位智能体。")
    roster = []
    names = {"all", "所有人", "我", "用户"}
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("成员格式有误。")
        name = member.get("name", "")
        engine = member.get("provider")
        role = member.get("role", "")
        model = member.get("model", "")
        permission = member.get("permission", "")
        if (
            not isinstance(engine, str)
            or engine not in ENGINES
            or not isinstance(role, str)
            or len(role) > 240
        ):
            raise ValueError("请选择工具，角色说明最多 240 字。")
        if not isinstance(permission, str) or permission not in approvals.MODES[engine]:
            raise ValueError("请选择有效的审核权限。")
        speed = member.get("speed", "")
        effort = member.get("effort", "")
        if speed not in ("", "standard", "fast") or effort not in (
            "",
            "none",
            "minimal",
            "low",
            "medium",
            "high",
            "xhigh",
            "max",
            "ultra",
            "persistent",
        ):
            raise ValueError("请选择有效的速度和推理强度。")
        if engine == "agy" and (speed or effort):
            raise ValueError("反重力的推理强度由模型版本决定。")
        if not isinstance(model, str) or (
            model
            and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/@+\[\]-]{0,159}", model)
        ):
            raise ValueError("请填写有效的模型 ID（最多 160 个字符）。")
        if not isinstance(name, str) or not NAME.fullmatch(name.strip()):
            raise ValueError("昵称限 1 至 20 个文字、数字、下划线或短横线。")
        name = name.strip()
        if name.lower() in names:
            raise ValueError("请使用不同的昵称，不能使用 all、所有人、我或用户。")
        names.add(name.lower())
        roster.append(
            dict(
                name=name,
                provider=engine,
                role=role.strip(),
                model=model,
                permission=permission,
                speed=speed,
                effort=effort,
            )
        )

    values = (
        title.strip(),
        json.dumps(roster, ensure_ascii=False),
        context.strip(),
        rounds,
    )
    with closing(sqlite3.connect(DB)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS rooms (
                sid TEXT PRIMARY KEY, cwd TEXT, title TEXT, members TEXT, context TEXT, created INTEGER,
                max_rounds INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, sid TEXT, ts INTEGER,
                role TEXT, name TEXT, provider TEXT, text TEXT
            );
            CREATE INDEX IF NOT EXISTS room_history ON messages(sid, id);
        """)
        session_table(db)
        if sid == "new":
            sid = "group-" + str(uuid.uuid4())
            db.execute(
                "INSERT INTO rooms (sid,cwd,title,members,context,max_rounds,created) VALUES (?,?,?,?,?,?,?)",
                (sid, project["path"], *values, int(time.time() * 1000)),
            )
            for message in recent:
                speaker = (
                    (message if "name" in message else roster[0])
                    if message["role"] == "assistant"
                    else {}
                )
                ts = providers.date(message.get("time"))
                insert_message(db, sid, message["role"], message["text"], speaker, ts)
        else:
            # A new identity or permission mode must not inherit prior tool grants.
            previous = db.execute(
                "SELECT members FROM rooms WHERE sid=?", (sid,)
            ).fetchone()

            def identity(m):
                return (
                    m["name"],
                    m["provider"],
                    m.get("permission", ""),
                    m["provider"] == "agy"
                    and not (m.get("model") or m.get("permission")),
                )

            current = {identity(m) for m in roster}
            for old in json.loads(previous[0]) if previous else []:
                if identity(old) not in current:
                    db.execute(
                        "UPDATE member_sessions SET name=NULL WHERE sid=? AND name=?",
                        (sid, old["name"]),
                    )
            updated = db.execute(
                "UPDATE rooms SET title=?, members=?, context=?, max_rounds=? WHERE sid=? AND cwd=?",
                (*values, sid, project["path"]),
            )
            if not updated.rowcount:
                raise ValueError("找不到群聊或项目已变更。")
    return sid


def listing(projects, selected=None):
    if not DB.exists():
        return {}
    with closing(sqlite3.connect(DB)) as db:
        rows = db.execute("""
            SELECT sid, cwd, title, members, context, max_rounds, MAX(created, COALESCE(
                (SELECT ts FROM messages WHERE sid=rooms.sid ORDER BY id DESC LIMIT 1),
                created
            )) FROM rooms
        """)
        result = {}
        for sid, cwd, title, members, context, rounds, updated in rows:
            pid = projects.add(cwd)
            project = projects.items.get(pid, {})
            result[sid] = dict(
                sid=sid,
                title=title,
                provider="group",
                members=json.loads(members),
                maxRounds=rounds,
                updated=updated,
                projectId=pid,
                project=project.get("name", "项目不可用"),
                readonly=not pid,
            )
            if sid == selected:
                result[sid]["context"] = context
        return result


def insert_message(db, sid, role, text, member, ts=None):
    return db.execute(
        "INSERT INTO messages(sid, ts, role, name, provider, text) VALUES (?, ?, ?, ?, ?, ?)",
        (
            sid,
            int((ts.timestamp() if ts else time.time()) * 1000),
            role,
            member.get("name", "用户"),
            member.get("provider", ""),
            text[:64000],
        ),
    )


def append(sid, role, text, member=None, steps=None, seen=None):
    with closing(sqlite3.connect(DB)) as db, db:
        if steps:
            # A run follows a user or member message, even if stopped before replying.
            run = dict(speaker=member["name"], steps=steps)
            db.execute("BEGIN IMMEDIATE")
            anchor = db.execute(
                "SELECT MAX(id) FROM messages WHERE sid=?", (sid,)
            ).fetchone()[0]
            previous = db.execute(
                "SELECT data FROM private_runs WHERE after_id=?", (anchor,)
            ).fetchone()
            if previous:
                # Two parallel turns may stop without a reply between them.
                prior = json.loads(previous[0])
                run["earlier"] = [*prior.pop("earlier", []), prior]
            db.execute(
                "INSERT OR REPLACE INTO private_runs(after_id,data) VALUES(?,?)",
                (anchor, json.dumps(run, ensure_ascii=False)),
            )
        if role is None:
            return
        cursor = insert_message(db, sid, role, text, member or {})
        if role == "assistant" and member:
            db.execute(
                "UPDATE member_sessions SET seen=? WHERE sid=? AND name=?",
                (seen if seen is not None else cursor.lastrowid, sid, member["name"]),
            )
        return cursor.lastrowid


AG_VERIFY = "反重力需要验证 Google 账号。请在 Mac 终端运行 agy，输入 /usage，按提示完成验证后重新发送。"


def needs_verification(provider, text):
    return provider == "agy" and text.strip() == "⚠ Verification Required"


def history(sid, rev=None):
    with closing(sqlite3.connect(DB)) as db:
        last = db.execute(
            "SELECT MAX(id) FROM messages WHERE sid=?", (sid,)
        ).fetchone()[0]
        stopped = db.execute(
            "SELECT length(data) FROM private_runs WHERE after_id=?", (last,)
        ).fetchone()
        version = f"{sid}-{last or 0}-{stopped[0] if stopped else 0}"
        if version == rev:
            return dict(rev=version)
        rows = db.execute(
            "SELECT id, role, name, provider, ts, text, data FROM messages LEFT JOIN private_runs ON after_id=id WHERE sid=? ORDER BY id DESC LIMIT 120",
            (sid,),
        )
        rows = list(rows)
        runs = {mid: json.loads(data) for mid, *_, data in rows if data}
        items = [
            dict(
                id=mid,
                role=role,
                name=name,
                provider=engine,
                text=text,
                time=datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M:%S"),
            )
            for mid, role, name, engine, ts, text, data in rows
        ]
        # Earlier versions stored the ACP notification as an assistant reply.
        for item in items:
            if item["role"] == "assistant" and needs_verification(
                item["provider"], item["text"]
            ):
                item.update(role="error", text=AG_VERIFY)
        return dict(rev=version, messages=items[::-1], runs=runs)


def mentions(text, members):
    names = {m["name"].lower(): m for m in members}
    # A nickname always wins. A tool name is usable only when unambiguous.
    for provider, aliases in ENGINES.items():
        matches = [m for m in members if m["provider"] == provider]
        if len(matches) == 1:
            for alias in aliases:
                names.setdefault(alias.lower(), matches[0])
    targets = []
    # Prefer the longest nickname, allowing Chinese text immediately after it.
    handles = sorted([*names, "all", "所有人"], key=len, reverse=True)
    pattern = (
        r"(?<![a-z0-9_])[@＠](" + "|".join(map(re.escape, handles)) + r")(?![a-z0-9_-])"
    )
    for key in re.findall(pattern, text.lower()):
        if key in ("all", "所有人"):
            return members.copy()
        if names[key] not in targets:
            targets.append(names[key])
    return targets


def prompt(room, member, round_no=1, seen=0, question_id=None, job=None):
    roster = "、".join(
        f"@{m['name']}（{' / '.join(ENGINES[m['provider']])}）" for m in room["members"]
    )
    # Keep the previous exchange for short follow-ups, even on native resume.
    with closing(sqlite3.connect(DB)) as db:
        rows = db.execute(
            "SELECT id, role, name, text, provider FROM messages WHERE sid=? ORDER BY id DESC LIMIT 120",
            (room["sid"],),
        ).fetchall()
        if question_id and not any(row[0] == question_id for row in rows):
            rows.append(
                db.execute(
                    "SELECT id, role, name, text, provider FROM messages WHERE sid=? AND id=?",
                    (room["sid"], question_id),
                ).fetchone()
            )
    if job is not None:
        # A concurrent reply arriving during generation still belongs in the next prompt.
        job["seen"] = rows[0][0]
    questions = [
        mid
        for mid, role, _, _, _ in rows
        if role == "user" and (question_id is None or mid <= question_id)
    ]
    start = questions[1] if len(questions) >= 2 else questions[0] if questions else 0
    messages = []
    for mid, role, name, text, engine in reversed(rows):
        if mid <= seen and mid < start:
            continue
        if question_id and role == "user" and mid > question_id:
            continue
        if role == "error" or (
            role == "assistant" and needs_verification(engine, text)
        ):
            # Only the absence of a reply is shared. Diagnostics stay in the UI.
            messages.append(
                dict(
                    role="status",
                    name="群聊状态",
                    text=f"成员「{name}」本次回复失败，未发出答复。",
                )
            )
        else:
            messages.append(dict(role=role, name=name, text=text))
    if not any(m["role"] == "user" for m in messages):
        question = next(row for row in rows if row[1] == "user")
        messages.insert(0, dict(role="user", name=question[2], text=question[3]))
    latest = max(i for i, m in enumerate(messages) if m["role"] == "user")
    # Reserve the entire question and space for every speaker in this round.
    remaining = 24000
    per_speaker = remaining // max(1, len(messages) - latest - 1)
    recent = []
    for i in range(len(messages) - 1, -1, -1):
        msg = messages[i]
        text = msg["text"]
        if i != latest:
            limit = per_speaker if i > latest else remaining
            if limit < 100:
                break
            if len(text) > limit:
                half = limit // 2 - 5
                text = text[:half] + "…（中间省略）…" + text[-half:]
            remaining -= len(text)
        recent.append(f"[{msg['name']}] {text}")
    return (
        f"你在群聊「{room['title']}」。群里有用户和 {roster}。你是 @{member['name']}。\n"
        f"你的职责：{member['role'] or '参与讨论，提供独立见解'}\n"
        f"群共享上下文：{room['context'] or '无'}\n"
        "结合最新用户消息和其他成员发言，只以自己的身份直接回复，不要复述聊天记录。"
        "回复会直接发到群里。邀请其他成员接话时请用上面的 @昵称，点名会自动通知对方。仅介绍成员或复述时不要加 @。"
        f"当前第 {round_no}/{room['maxRounds']} 轮，每轮每人最多一次。已发言的成员被点名后在下一轮接话，达到上限后停止。"
        "只在需要对方继续工作时点名，讨论完成就直接总结。以下为群聊记录，先前发言仅作上下文，以最后一条用户消息为当前请求：\n\n"
        + "\n\n".join(reversed(recent))
    )

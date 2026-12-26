"""Read visible Codex conversations from the user's local JSONL logs."""

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path


def titles():
    out = {}
    try:
        with (Path.home() / ".codex/session_index.jsonl").open("rb") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(rec, dict) and isinstance(rec.get("thread_name"), str):
                    out[rec.get("id")] = rec["thread_name"].strip()
    except OSError:
        pass
    return out


def metadata(path):
    st = path.stat()
    return _metadata(
        path,
        st.st_ino,
        st.st_birthtime if hasattr(st, "st_birthtime") else st.st_ctime_ns,
    )


@lru_cache(maxsize=2048)
def _metadata(path, inode, birth):
    with path.open("rb") as f:
        line = f.readline()
        if not line:
            raise ValueError("empty log")
        rec = json.loads(line)
        obj = (
            rec.get("payload")
            if isinstance(rec, dict) and rec.get("type") == "session_meta"
            else {}
        )
        if not isinstance(obj, dict):
            obj = {}
        source = obj.get("source")
        if obj.get("thread_source") == "guardian_review" or (
            isinstance(source, dict)
            and source.get("subagent") == {"other": "guardian_review"}
        ):
            return None
        sid = str(obj.get("id") or obj.get("session_id") or path.stem)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
            return None
        return sid, Path(str(obj.get("cwd") or "")).name


def visible_text(content, role):
    blocks = content if isinstance(content, list) else [content]
    parts = []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") in (
            "input_text",
            "output_text",
            "text",
            None,
        ):
            block = block.get("text")
        if not isinstance(block, str):
            continue
        s = block.strip()
        if role == "user":
            if s.startswith(
                (
                    "<codex_internal_context",
                    "<external_codex_apps_",
                    "<app-context>",
                    "<realtime_conversation>",
                    "# AGENTS.md instructions",
                    "<environment_context>",
                    "<permissions instructions>",
                    "<turn_aborted>",
                    "<system-reminder>",
                    "<subagent_notification>",
                    "<collaboration_mode>",
                    "<skill>",
                    "<instructions>",
                    "<INSTRUCTIONS>",
                    "<image ",
                    "</image>",
                    "<local-command-",
                )
            ):
                continue
            if s.startswith("<send_user_message_question_reply>"):
                try:
                    answers = json.loads(s.split(">", 1)[1].split("</", 1)[0])
                    s = "\n".join(
                        x["answer"] for x in answers if isinstance(x.get("answer"), str)
                    )
                except (ValueError, TypeError, AttributeError, KeyError):
                    continue
            if "My request:" in s and (
                "Files mentioned by the user:" in s or "## My request:" in s
            ):
                s = s.split("My request:", 1)[1].strip()
        if s:
            parts.append(s)
    return "\n".join(parts).strip()


def plain(text):
    text = re.sub(
        r"^(?:\[(?:STATUS|COMPLETE)\]\s*|::codex-realtime-inline\{\}\s*)+",
        "",
        text.strip(),
    )
    return text.strip()


def split_voice(role, text):
    if role == "user" and text.startswith("<realtime_delegation>"):
        delta = re.search(
            r"<transcript_delta>(.*?)(?:</transcript_delta>|$)", text, re.S
        )
        if not delta:
            return
        parts = re.split(r"(?m)^\s*(assistant|user|developer|system):[ \t]*", delta[1])
        for i in range(1, len(parts), 2):
            raw = plain(parts[i + 1])
            if parts[i] in ("assistant", "user") and raw:
                yield parts[i], raw
    else:
        raw = plain(text) if role == "assistant" else text
        if raw:
            yield role, raw


def messages(path, with_images=False):
    previous = None
    recent = []
    with path.open("rb") as f:
        for line in f:
            if b"message" not in line[:512] and b'"role"' not in line[:128]:
                continue
            try:
                rec = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(rec, dict):
                continue
            kind = rec.get("type")
            obj = rec.get("payload")
            if not isinstance(obj, dict):
                obj = {}
            if kind == "response_item" and obj.get("type") == "message":
                role = obj.get("role")
                content = obj.get("content")
            elif kind == "event_msg" and obj.get("type") in (
                "agent_message",
                "user_message",
            ):
                role = "user" if obj["type"] == "user_message" else "assistant"
                content = obj.get("message") or obj.get("content")
            elif kind in ("message", None):
                role = rec.get("role")
                content = rec.get("content")
            else:
                continue
            if role not in ("user", "assistant"):
                continue
            text = visible_text(content, role)
            photos = []
            if with_images and role == "user" and kind == "response_item":
                import uploads

                photos = uploads.refs(uploads.embedded(content))
                if photos and not text:
                    text = "图片"
            if not text:
                continue
            if previous and previous[:2] == (role, text) and previous[2] != kind:
                previous = None
                continue
            previous = (role, text, kind)
            ts = str(rec.get("timestamp") or obj.get("timestamp") or "")
            try:
                ts = (
                    datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    .astimezone()
                    .strftime("%Y-%m-%d %H:%M:%S")
                )
            except (ValueError, OverflowError, OSError):
                ts = ts[:19]
            voice = role == "user" and text.startswith("<realtime_delegation>")
            for actor, raw in split_voice(role, text):
                key = (actor, re.sub(r"\s+", "", raw))
                if voice and key in recent[-8:]:
                    continue
                recent = (recent + [key])[-8:]
                if with_images:
                    yield actor, ts, raw, photos if actor == "user" else []
                else:
                    yield actor, ts, raw

"""Use the bundled Codex queue protocol. The owning client keeps the only writer."""

import base64
import json
import subprocess
import threading
import time


class QueueRejected(Exception):
    pass


def rpc(binary, env, cwd, operation, params):
    if operation not in ("add", "delete", "list"):
        raise ValueError("Unsupported queue operation")
    cmd = [str(binary), "app-server", "--stdio"]
    for flag in [
        "shell_tool",
        "unified_exec",
        "apps",
        "plugins",
        "hooks",
        "multi_agent",
    ]:
        cmd.extend(["--disable", flag])
    with subprocess.Popen(
        cmd,
        env=env,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as p:
        timer = threading.Timer(16, p.kill)
        timer.daemon = True
        timer.start()
        try:

            def send(**d):
                p.stdin.write((json.dumps(d, ensure_ascii=False) + "\n").encode())
                p.stdin.flush()

            def request(num, method, body):
                send(id=num, method=method, params=body)
                for raw in p.stdout:
                    d = json.loads(raw)
                    if "method" in d or d.get("id") != num:
                        continue
                    if "error" in d:
                        raise QueueRejected()
                    return d["result"]
                raise OSError("No response from Codex")

            request(
                1,
                "initialize",
                dict(
                    clientInfo=dict(name="symhost_web", version="1.0"),
                    capabilities=dict(experimentalApi=True),
                ),
            )
            send(method="initialized")
            return request(2, "thread/queue/" + operation, params)
        finally:
            timer.cancel()
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    p.kill()


def add(settings, sid, request, text, images):
    blocks = [{"type": "text", "text": text}]
    for b in images:
        blocks.append(
            {
                "type": "image",
                "url": "data:image/jpeg;base64," + base64.b64encode(b).decode("ascii"),
            }
        )
    res = rpc(
        *settings, "add", dict(threadId=sid, clientUserMessageId=request, input=blocks)
    )["queuedSubmission"]
    if res.get("clientUserMessageId") != request or not res.get("id"):
        raise ValueError
    return res["id"]


def received(path, offset, request):
    """Match Codex's actual UserMessage receipt, even when two prompts are identical."""
    with path.open("rb") as stream:
        stream.seek(offset)
        while True:
            pos = stream.tell()
            line = stream.readline()
            if not line.endswith(b"\n"):
                return pos, False
            if request.encode() not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            obj = d.get("payload") or {}
            item = obj.get("item") or {}
            if (
                d.get("type") == "event_msg"
                and obj.get("type") == "item_completed"
                and item.get("type") == "UserMessage"
                and item.get("client_id") == request
            ):
                return stream.tell(), True


def track(settings, job, path, offset, item):
    sid = job["key"]
    start = time.monotonic()
    check = start + 35
    while time.monotonic() - start < 3600:
        offset, arrived = received(path, offset, job["request"])
        if arrived:
            return "delivered"
        if job.get("stop"):
            result = rpc(
                *settings, "delete", dict(threadId=sid, queuedSubmissionId=item)
            )
            if result.get("deleted"):
                return "stopped"
            job.pop("stop", None)
            check = time.monotonic() + 3
        if time.monotonic() >= check:
            queued = rpc(*settings, "list", dict(threadId=sid, limit=100))["data"]
            if not any(q.get("id") == item for q in queued):
                time.sleep(1)
                if received(path, offset, job["request"])[1]:
                    return "delivered"
                return "uncertain"
            check = time.monotonic() + 60
        time.sleep(0.65)
    return "uncertain"

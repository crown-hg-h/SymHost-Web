"""Relay native client approvals to the current group conversation."""

import json
import threading
import time
import uuid

import progress
import shared_codex
import uploads

MODES = {
    "codex": {
        "": ("只读对话", "只读对话，不启用命令工具。"),
        "on-request": (
            "请求批准",
            "工作区内可直接操作，越界操作按 Codex 规则在这里询问。",
        ),
        "auto_review": ("帮我批准", "使用 Codex 自动审核，可能增加额度消耗。"),
        "config": ("自定义 (config.toml)", "使用本机 Codex 配置中的权限和审核方式。"),
        "full-access": (
            "完全访问权限",
            "无需审批，可使用网络、执行命令并修改电脑上的任意文件。",
        ),
    },
    "agy": {
        "": (
            "沿用客户端",
            "桌面默认走网关，审批在桌面处理。选择 CLI 模型后按客户端设置在这里审批。",
        ),
        "default": ("默认 · Default", "按反重力的权限设置审核编辑和命令。"),
        "accept-edits": ("接受编辑 · Accept edits", "自动批准工作区内文件编辑。"),
        "auto": ("自动 · Auto", "允许编辑和安全命令，不可逆操作会请求批准。"),
        "plan": ("计划 · Plan", "使用反重力的计划模式。"),
    },
    "claude": {
        "": ("只读对话", "只读对话，不开放工具。"),
        "default": ("默认 · Default", "按 Claude Code 规则询问文件修改和命令。"),
        "acceptEdits": ("接受编辑 · Accept edits", "自动接受工作区文件编辑。"),
        "plan": ("计划 · Plan", "先探索项目并制定计划。"),
        "auto": ("自动 · Auto", "由 Claude Code 自动判断操作风险。"),
        "dontAsk": ("不询问 · Don't ask", "拒绝需要审批的操作。"),
    },
}


def remember(job, native):
    if job.get("native") and native != job["native"]:
        raise ClientError("会话 ID 不一致，已停止。")
    if not job.get("native") and job.get("bind"):
        job["bind"](native)
        job["native"] = native


class ClientError(Exception):
    """Only display locally generated messages."""


def failure(error):
    msg = str(error).lower()
    if any(
        k in msg
        for k in (
            "unauthorized",
            "401",
            "expired token",
            "not logged in",
            "authentication",
        )
    ):
        return "客户端登录已失效，请重新登录。"
    if any(
        k in msg
        for k in (
            "permission denied",
            "denied",
            "rejected",
            "forbidden",
            "403",
            "declined",
            "not permitted",
        )
    ):
        return "客户端拒绝了操作，请检查权限设置。"
    if any(k in msg for k in ("quota", "rate limit", "usage limit", "429")):
        return "模型额度不足或请求过于频繁，请检查额度。"
    if any(
        k in msg
        for k in (
            "network",
            "connection",
            "disconnected",
            "timed out",
            "timeout",
            "unreachable",
            "dns",
            "failed to connect",
            "transport error",
        )
    ):
        return "客户端与模型服务的网络连接异常，请稍后再试。"
    return "客户端未完成本次请求，请查看客户端日志。"


class SessionMissing(Exception):
    pass


class ModeUnavailable(Exception):
    """The client did not apply the selected approval policy."""


def confirm(job, lock, label, target, scope="once"):
    event = threading.Event()
    if not isinstance(target, str):
        target = json.dumps(target, ensure_ascii=False, indent=2)
    with lock:
        if job.get("stop"):
            return False
        job["approval"] = dict(
            id=str(uuid.uuid4()),
            label=label,
            target=target,
            project=job["cwd"],
            scope=scope,
        )
        job["reviewEvent"] = event
    event.wait()
    with lock:
        job.pop("approval")
        job.pop("reviewEvent")
        decision = job.pop("decision", False)
        progress.activity(job, "正在继续任务" if decision else "已拒绝操作")
        if not decision and not job.get("stop"):
            job["denied"] = True
        return decision and not job.get("stop")


def decide(job, review_id, allow):
    if (
        not job
        or "approval" not in job
        or not isinstance(allow, bool)
        or job["approval"]["id"] != review_id
        or job["reviewEvent"].is_set()
    ):
        return False
    job["decision"] = allow
    job["reviewEvent"].set()
    return True


def send(proc, message):
    if isinstance(proc, shared_codex.Connection):
        return proc.send(message)
    proc.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
    proc.stdin.flush()


def rpc(proc, num, method, params, handle):
    send(proc, dict(jsonrpc="2.0", id=num, method=method, params=params))
    for line in proc.stdout:
        event = json.loads(line)
        if "method" in event:
            handle(event)
        elif event.get("id") == num:
            if "error" in event:
                if method == "session/set_config_option":
                    raise ModeUnavailable
                if method in (
                    "thread/resume",
                    "session/resume",
                    "session/load",
                ) and any(
                    word in str(event["error"]).lower()
                    for word in ("not found", "no rollout", "does not exist")
                ):
                    raise SessionMissing
                raise ClientError(failure(event["error"]))
            return event["result"]
    raise EOFError(method)


def respond(proc, event, result):
    send(proc, dict(jsonrpc="2.0", id=event["id"], result=result))


def unsupported(proc, event):
    send(
        proc,
        dict(
            jsonrpc="2.0",
            id=event["id"],
            error=dict(code=-32601, message="Unsupported client request"),
        ),
    )


def initialize_codex(proc, handle):
    rpc(
        proc,
        1,
        "initialize",
        dict(
            clientInfo=dict(name="family_is_all_you_need", version="1.0"),
            capabilities=dict(experimentalApi=True),
        ),
        handle,
    )
    send(proc, dict(method="initialized"))


def codex_start(job):
    params = dict(cwd=job["cwd"])
    if job.get("model"):
        params["model"] = job["model"]
    params["serviceTier"] = "priority" if job.get("speed") == "fast" else "default"
    mode = job["permission"]
    if not mode:
        params.update(
            sandbox="read-only",
            approvalPolicy="never",
            config={"web_search": "disabled", "mcp_servers": {}},
        )
    elif mode == "full-access":
        params.update(sandbox="danger-full-access", approvalPolicy="never")
    elif mode != "config":
        params.update(
            sandbox="workspace-write",
            approvalPolicy="on-request",
            approvalsReviewer="auto_review" if mode == "auto_review" else "user",
        )
    return params


def steer(job, request, text, accepted, images=()):
    """Called with the job lock held. Only codex() reads the RPC stream."""
    pending = dict(id=request, done=threading.Event(), accepted=accepted, ok=False)
    if "agyPrompts" in job:
        # ACP accepts another prompt on the running session. Its RPC reply
        # can arrive at the end of the turn, not at submission time.
        agy_prompt(job["proc"], request, job["agySession"], text)
        job["agyPrompts"].add(request)
        accepted()
        progress.activity(job, "已向反重力发送补充消息")
        pending["ok"] = True
        pending["done"].set()
        return pending
    params = dict(
        threadId=job["native"],
        expectedTurnId=job["turnId"],
        input=uploads.codex_input(text, images),
        clientUserMessageId=request,
    )
    send(
        job["proc"], dict(jsonrpc="2.0", id=request, method="turn/steer", params=params)
    )
    job["steer"] = pending
    return pending


def codex(proc, job, text, lock):
    changes = {}
    answer = ""
    done = False
    commentary = {}

    def handle(event):
        nonlocal answer, done
        method = event["method"]
        p = event.get("params") or {}
        if isinstance(proc, shared_codex.Connection):
            if p.get("threadId") and p["threadId"] != job.get("native"):
                return
            turn_id = p.get("turnId") or (p.get("turn") or {}).get("id")
            if turn_id and turn_id != job.get("turnId"):
                return
        if method in ("item/started", "item/completed"):
            item = p["item"]
            kind = item["type"]
            progress.activity(
                job,
                "正在生成回复…"
                if kind == "agentMessage" and method == "item/started"
                else "正在处理",
            )
            if (
                kind == "agentMessage"
                and item.get("phase") == "commentary"
                and method == "item/started"
            ):
                commentary[item["id"]] = item.get("text", "")
            progress.codex(job, item, method == "item/completed")
            if item["type"] == "fileChange":
                changes[item["id"]] = item.get("changes", [])
            if (
                method == "item/completed"
                and item["type"] == "agentMessage"
                and item.get("phase") != "commentary"
            ):
                answer = item["text"]
        elif method == "item/agentMessage/delta" and p.get("itemId") in commentary:
            key = p["itemId"]
            commentary[key] += p.get("delta", "")
            progress.update(job, commentary[key], key)
        elif method == "item/fileChange/patchUpdated":
            progress.activity(job, "正在修改文件")
            changes[p["itemId"]] = p["changes"]
        elif method.startswith("item/") and method.endswith(
            ("/delta", "Delta", "/progress")
        ):
            progress.activity(
                job, "正在生成回复…" if "agentMessage" in method else None
            )
        elif method in (
            "turn/started",
            "turn/plan/updated",
            "turn/diff/updated",
            "thread/tokenUsage/updated",
        ):
            progress.activity(job, "正在处理")
        elif method == "error" and not p.get("willRetry"):
            raise ClientError(failure(p.get("error")))
        elif method == "turn/completed":
            done = True
            if p["turn"]["status"] != "completed":
                raise ClientError(failure(p["turn"].get("error")))
        elif method == "item/commandExecution/requestApproval":
            parts = [p.get("reason"), p.get("command")]
            if p.get("cwd") and p["cwd"] != job["cwd"]:
                parts.append("执行目录 " + p["cwd"])
            for key in ("additionalPermissions", "networkApprovalContext"):
                if p.get(key):
                    parts.append(json.dumps(p[key], ensure_ascii=False, indent=2))
            detail = "\n\n".join(filter(None, parts)) or "客户端未提供命令详情"
            allow = confirm(job, lock, "执行命令", detail)
            respond(proc, event, dict(decision="accept" if allow else "decline"))
        elif method == "item/fileChange/requestApproval":
            parts = [p.get("reason")]
            if p.get("grantRoot"):
                parts.append("申请本轮写入目录 " + p["grantRoot"])
            for change in changes.get(p["itemId"], []):
                kind = change.get("kind", {})
                path = change["path"]
                if kind.get("move_path"):
                    path += " → " + kind["move_path"]
                label = {"add": "新增", "delete": "删除", "update": "修改"}.get(
                    kind.get("type"), "修改"
                )
                parts.append(f"{label} {path}\n{change['diff']}")
            detail = "\n\n".join(filter(None, parts)) or "客户端未提供文件变更详情"
            allow = confirm(
                job, lock, "修改文件", detail, "turn" if p.get("grantRoot") else "once"
            )
            respond(proc, event, dict(decision="accept" if allow else "decline"))
        elif method == "item/permissions/requestApproval":
            allow = confirm(
                job,
                lock,
                "扩展权限",
                dict(reason=p.get("reason"), permissions=p["permissions"]),
                "turn",
            )
            respond(
                proc,
                event,
                dict(permissions=p["permissions"] if allow else {}, scope="turn"),
            )
        elif "id" in event:
            unsupported(proc, event)

    initialize_codex(proc, handle)
    settings = codex_start(job)
    shared = isinstance(proc, shared_codex.Connection)
    if shared:
        features = dict(apps=False, plugins=False, hooks=False, multi_agent=False)
        if not job["permission"]:
            features.update(shell_tool=False, unified_exec=False)
        settings.setdefault("config", {})["features"] = features
    if job.get("forkFrom"):
        settings["threadId"] = job["forkFrom"]
        thread = rpc(proc, 2, "thread/fork", settings, handle)
    elif job.get("native"):
        settings["threadId"] = job["native"]
        # A desktop release can unlock the writer before the session is
        # available again. Only retry a rejected resume, never turn/start.
        try:
            thread = rpc(proc, 2, "thread/resume", settings, handle)
        except (ClientError, SessionMissing):
            if not shared or not job.get("afterRelease"):
                raise
            time.sleep(1)
            if job.get("stop"):
                return ""
            try:
                thread = rpc(proc, 4, "thread/resume", settings, handle)
            except ClientError as exc:
                raise ClientError(
                    "原会话恢复失败，消息未发送。请确认桌面端已释放该会话后重试。"
                ) from exc
    else:
        thread = rpc(proc, 2, "thread/start", settings, handle)
    if shared and thread["thread"].get("status", {}).get("type") == "active":
        raise ClientError("原会话正在执行其他任务，本次未发送。")
    if job["permission"] != "config":
        expected = {
            "read-only": "readOnly",
            "danger-full-access": "dangerFullAccess",
            "workspace-write": "workspaceWrite",
        }[settings["sandbox"]]
        if (
            thread["sandbox"]["type"] != expected
            or thread["approvalPolicy"] != settings["approvalPolicy"]
            or (
                "approvalsReviewer" in settings
                and thread["approvalsReviewer"] != settings["approvalsReviewer"]
            )
        ):
            raise ModeUnavailable
    remember(job, thread["thread"]["id"])
    params = dict(
        threadId=thread["thread"]["id"],
        input=uploads.codex_input(text, job.pop("images", ())),
    )
    if job.get("effort"):
        params["effort"] = job["effort"]
    if shared:
        # A loaded thread retains its previous settings on resume.
        params["cwd"] = job["cwd"]
        if job.get("model"):
            params["model"] = job["model"]
        params["serviceTier"] = settings["serviceTier"]
    result = rpc(proc, 3, "turn/start", params, handle)
    with lock:
        if not done and result.get("turn", {}).get("id"):
            job["turnId"] = result["turn"]["id"]
            if shared:
                proc.turn = dict(threadId=params["threadId"], turnId=job["turnId"])
            job["steerKey"] = str(uuid.uuid4())
    try:
        while not done:
            event = json.loads(next(proc.stdout))
            if "method" in event:
                handle(event)
                continue
            with lock:
                pending = job.get("steer")
                if not pending or event.get("id") != pending["id"]:
                    continue
                if (event.get("result") or {}).get("turnId") == job["turnId"]:
                    pending["accepted"]()
                    pending["ok"] = True
                    progress.activity(job, "正在处理")
                job.pop("steer")
                pending["done"].set()
    finally:
        with lock:
            if shared:
                proc.turn = None
            job.pop("turnId", None)
            job.pop("steerKey", None)
            pending = job.pop("steer", None)
            if pending:
                pending["done"].set()
    return answer


def agy_prompt(proc, request, sid, text):
    send(
        proc,
        dict(
            jsonrpc="2.0",
            id=request,
            method="session/prompt",
            params=dict(sessionId=sid, prompt=[dict(type="text", text=text)]),
        ),
    )


def antigravity(proc, job, text, lock):
    chunks = []
    tools = {}
    draft = ""

    def handle(event):
        nonlocal draft
        p = event.get("params") or {}
        if event["method"] == "session/update":
            update = p["update"]
            kind = update["sessionUpdate"]
            if kind in ("agent_message_chunk", "agent_thought_chunk", "plan"):
                progress.activity(
                    job,
                    "正在生成回复…" if kind == "agent_message_chunk" else "正在处理",
                )
            if kind == "agent_message_chunk" and update["content"]["type"] == "text":
                part = update["content"]["text"]
                chunks.append(part)
                if len(draft) < 4000:
                    draft = (draft + part)[:4000]
                    progress.update(job, draft, ("agy", len(tools)))
            elif kind in ("tool_call", "tool_call_update"):
                # Text before a new tool stays in the private timeline. Status
                # changes for an existing tool do not split the reply.
                if update["toolCallId"] not in tools:
                    chunks.clear()
                    draft = ""
                tool = tools.setdefault(update["toolCallId"], {})
                tool.update(update)
                progress.antigravity(job, tool)
        elif event["method"] == "session/request_permission":
            call = p["toolCall"]
            detail = {**tools.get(call["toolCallId"], {}), **call}
            options = {opt["kind"]: opt["optionId"] for opt in p["options"]}
            allow = "allow_once" in options and confirm(
                job,
                lock,
                detail.get("title") or "使用工具",
                {
                    k: detail[k]
                    for k in ("rawInput", "locations", "content")
                    if detail.get(k)
                }
                or detail,
            )
            key = "allow_once" if allow else "reject_once"
            outcome = (
                dict(outcome="selected", optionId=options[key])
                if key in options
                else dict(outcome="cancelled")
            )
            respond(proc, event, dict(outcome=outcome))
        elif "id" in event:
            unsupported(proc, event)

    init = rpc(
        proc, 1, "initialize", dict(protocolVersion=1, clientCapabilities={}), handle
    )
    caps = init.get("agentCapabilities", {})
    params = dict(cwd=job["cwd"], mcpServers=[])
    sid = job.get("native")
    if sid:
        params["sessionId"] = sid
        # Loading may replay old messages. Never include them in the new reply.
        method = (
            "session/resume"
            if "resume" in caps.get("sessionCapabilities", {})
            else "session/load"
        )
        rpc(proc, 2, method, params, lambda event: None)
    else:
        sid = rpc(proc, 2, "session/new", params, handle)["sessionId"]
        if caps.get("loadSession") or "resume" in caps.get("sessionCapabilities", {}):
            remember(job, sid)
    if job.get("model"):
        rpc(
            proc,
            3,
            "session/set_model",
            dict(sessionId=sid, modelId=job["model"]),
            handle,
        )
    if job.get("permission"):
        config = rpc(
            proc,
            4,
            "session/set_config_option",
            dict(sessionId=sid, configId="mode", value=job["permission"]),
            handle,
        )
        if not any(
            o["id"] == "mode" and o["currentValue"] == job["permission"]
            for o in config["configOptions"]
        ):
            raise ModeUnavailable
    with lock:
        agy_prompt(proc, 5, sid, text)
        job.update(agySession=sid, agyPrompts={5}, steerKey=str(uuid.uuid4()))
    rejected = False
    completed = False
    try:
        for line in proc.stdout:
            event = json.loads(line)
            if "method" in event:
                handle(event)
                continue
            with lock:
                request = event.get("id")
                prompts = job["agyPrompts"]
                if request not in prompts:
                    continue
                prompts.remove(request)
                if "error" in event:
                    if request == 5:
                        raise ClientError(failure(event["error"]))
                    rejected = True
                elif event["result"].get("stopReason") == "end_turn":
                    completed = True
                if not prompts:
                    job.pop("steerKey", None)
                    break
        else:
            raise EOFError("session/prompt")
    finally:
        with lock:
            job.pop("agySession", None)
            job.pop("agyPrompts", None)
            job.pop("steerKey", None)
    if rejected:
        raise ClientError("反重力未接受补充消息，请检查原会话后重试。")
    if not completed:
        raise ClientError("反重力提前结束了本次任务。")
    # The last text block becomes the public reply, so don't show it twice.
    job.get("steps", {}).pop(("agy", len(tools)), None)
    return "".join(chunks)


def claude_response(proc, job, event, lock):
    request = event["request"]
    data = request.get("input") or {}
    allow = request["subtype"] == "can_use_tool" and confirm(
        job, lock, request["tool_name"], data
    )
    result = (
        dict(behavior="allow", updatedInput=data)
        if allow
        else dict(behavior="deny", message="用户拒绝了本次操作")
    )
    send(
        proc,
        dict(
            type="control_response",
            response=dict(
                subtype="success", request_id=event["request_id"], response=result
            ),
        ),
    )

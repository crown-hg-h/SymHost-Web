import io
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import approvals
import providers


def client(*events):
    return SimpleNamespace(
        stdin=io.BytesIO(),
        stdout=io.BytesIO(
            b"".join((json.dumps(event) + "\n").encode() for event in events)
        ),
    )


def sent(proc):
    return [json.loads(line) for line in proc.stdin.getvalue().splitlines()]


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.lock = threading.Lock()
        self.job = dict(
            cwd="/project",
            permission="on-request",
            model="example",
            speed="fast",
            effort="high",
        )

    def test_codex_modes(self):
        args = approvals.codex_start(self.job)
        self.assertEqual(
            (args["sandbox"], args["approvalPolicy"], args["approvalsReviewer"]),
            ("workspace-write", "on-request", "user"),
        )
        self.assertEqual(args["serviceTier"], "priority")
        self.job["permission"] = "config"
        self.assertNotIn("sandbox", approvals.codex_start(self.job))
        self.job["permission"] = "auto_review"
        self.assertEqual(
            approvals.codex_start(self.job)["approvalsReviewer"], "auto_review"
        )
        self.job["permission"] = "full-access"
        self.assertEqual(
            approvals.codex_start(self.job)["sandbox"], "danger-full-access"
        )

    def test_codex_request_responses(self):
        proc = client(
            dict(id=1, result={}),
            dict(
                id=2,
                result=dict(
                    thread=dict(id="abc"),
                    sandbox=dict(type="workspaceWrite"),
                    approvalPolicy="on-request",
                    approvalsReviewer="user",
                ),
            ),
            dict(id=3, result={}),
            dict(
                id=4,
                method="item/commandExecution/requestApproval",
                params=dict(command="pwd", cwd="/project"),
            ),
            dict(
                method="item/started",
                params=dict(
                    item=dict(
                        id="edit",
                        type="fileChange",
                        changes=[dict(path="notes", diff="+text")],
                    )
                ),
            ),
            dict(
                id=5,
                method="item/fileChange/requestApproval",
                params=dict(itemId="edit"),
            ),
            dict(
                id=6,
                method="item/permissions/requestApproval",
                params=dict(permissions=dict(network=dict(enabled=True))),
            ),
            dict(
                method="item/completed",
                params=dict(item=dict(type="agentMessage", text="完成")),
            ),
            dict(method="turn/completed", params=dict(turn=dict(status="completed"))),
        )
        with patch.object(
            approvals, "confirm", side_effect=[False, True, True]
        ) as confirm:
            self.assertEqual(approvals.codex(proc, self.job, "消息", self.lock), "完成")
        self.assertIn("notes", str(confirm.call_args_list[1].args[3]))
        self.assertEqual(confirm.call_args_list[2].args[-1], "turn")
        messages = sent(proc)
        self.assertEqual(messages[3]["params"]["effort"], "high")
        self.assertEqual(
            messages[4:],
            [
                dict(jsonrpc="2.0", id=4, result=dict(decision="decline")),
                dict(jsonrpc="2.0", id=5, result=dict(decision="accept")),
                dict(
                    jsonrpc="2.0",
                    id=6,
                    result=dict(
                        permissions=dict(network=dict(enabled=True)), scope="turn"
                    ),
                ),
            ],
        )

    def test_steer_and_private_commentary(self):
        proc = client()
        self.job.update(proc=proc, native="thread", permission="config")
        accepted = []

        def stream():
            for event in [
                dict(id=1, result={}),
                dict(id=2, result=dict(thread=dict(id="thread"))),
                dict(id=3, result=dict(turn=dict(id="turn1"))),
                dict(
                    method="item/started",
                    params=dict(
                        item=dict(
                            id="note", type="agentMessage", phase="commentary", text=""
                        )
                    ),
                ),
                dict(
                    method="item/agentMessage/delta",
                    params=dict(itemId="note", delta="@乙 私有进度"),
                ),
                dict(
                    method="item/completed",
                    params=dict(
                        item=dict(
                            id="note",
                            type="agentMessage",
                            phase="commentary",
                            text="@乙 私有进度",
                        )
                    ),
                ),
                dict(
                    method="item/completed",
                    params=dict(
                        item=dict(id="cmd", type="commandExecution", command="pwd")
                    ),
                ),
            ]:
                yield json.dumps(event)
            for req, response in [
                ("a", dict(error={})),
                ("b", dict(result=dict(turnId="turn1"))),
            ]:
                pending = approvals.steer(
                    self.job, req, "补充", lambda req=req: accepted.append(req)
                )
                self.assertFalse(pending["done"].is_set())
                yield json.dumps(dict(id=req, **response))
                self.assertTrue(pending["done"].is_set())
                self.assertEqual(pending["ok"], req == "b")
            yield json.dumps(
                dict(
                    method="item/completed",
                    params=dict(
                        item=dict(
                            type="agentMessage", phase="final_answer", text="最终回复"
                        )
                    ),
                )
            )
            yield json.dumps(
                dict(
                    method="turn/completed", params=dict(turn=dict(status="completed"))
                )
            )

        proc.stdout = stream()
        self.assertEqual(approvals.codex(proc, self.job, "开始", self.lock), "最终回复")
        self.assertNotIn("steerKey", self.job)
        self.assertEqual(accepted, ["b"])
        self.assertEqual(sent(proc)[-1]["method"], "turn/steer")
        self.assertEqual(
            sent(proc)[-1]["params"],
            dict(
                threadId="thread",
                expectedTurnId="turn1",
                clientUserMessageId="b",
                input=[dict(type="text", text="补充")],
            ),
        )
        steps = list(self.job["steps"].values())
        self.assertEqual([x["kind"] for x in steps], ["update", "command"])
        self.assertEqual(steps[0]["detail"], "@乙 私有进度")
        self.assertEqual(self.job["operations"], 1)

    def test_readonly_fork_uses_new_thread_for_text_and_image(self):
        bound = []
        self.job.update(
            permission="", forkFrom="parent", bind=bound.append, images=[b"jpeg"]
        )
        proc = client(
            dict(id=1, result={}),
            dict(
                id=2,
                result=dict(
                    thread=dict(id="branch"),
                    sandbox=dict(type="readOnly"),
                    approvalPolicy="never",
                ),
            ),
            dict(id=3, result={}),
            dict(method="turn/completed", params=dict(turn=dict(status="completed"))),
        )
        approvals.codex(proc, self.job, "继续", self.lock)
        fork, turn = sent(proc)[2:4]
        self.assertEqual(fork["method"], "thread/fork")
        self.assertEqual(fork["params"]["threadId"], "parent")
        self.assertEqual(fork["params"]["sandbox"], "read-only")
        self.assertEqual(bound, ["branch"])
        self.assertEqual(turn["params"]["threadId"], "branch")
        self.assertEqual(
            turn["params"]["input"],
            [
                dict(type="text", text="继续"),
                dict(type="image", url="data:image/jpeg;base64,anBlZw=="),
            ],
        )

    def test_codex_resume_and_progress(self):
        self.job["native"] = "saved"
        proc = client(
            dict(id=1, result={}),
            dict(
                id=2,
                result=dict(
                    thread=dict(id="saved"),
                    sandbox=dict(type="workspaceWrite"),
                    approvalPolicy="on-request",
                    approvalsReviewer="user",
                ),
            ),
            dict(id=3, result={}),
            dict(
                method="item/started", params=dict(item=dict(type="commandExecution"))
            ),
            dict(
                method="item/commandExecution/outputDelta",
                params=dict(delta="private output"),
            ),
            dict(
                method="item/completed",
                params=dict(item=dict(type="agentMessage", text="ok")),
            ),
            dict(method="turn/completed", params=dict(turn=dict(status="completed"))),
        )
        self.assertEqual(approvals.codex(proc, self.job, "继续", self.lock), "ok")
        request = sent(proc)[2]
        self.assertEqual(request["method"], "thread/resume")
        self.assertEqual(request["params"]["threadId"], "saved")
        self.assertNotIn("ephemeral", request["params"])
        self.assertEqual(self.job["operations"], 1)
        self.assertNotIn("private output", str(self.job))

    def test_acp_live_text_and_tool_summary_stay_private(self):
        self.job.update(permission="", model="", steps={})
        proc = client()

        def update(event_kind, **data):
            return json.dumps(
                dict(
                    method="session/update",
                    params=dict(update=dict(sessionUpdate=event_kind, **data)),
                )
            )

        def text(part):
            return update("agent_message_chunk", content=dict(type="text", text=part))

        def stream():
            yield json.dumps(dict(id=1, result={}))
            yield json.dumps(dict(id=2, result=dict(sessionId="a")))
            yield update(
                "agent_thought_chunk",
                content=dict(type="text", text="private reasoning"),
            )
            yield text("正在")
            yield text("核对 @执行")
            self.assertEqual(
                [s["detail"] for s in self.job["steps"].values()], ["正在核对 @执行"]
            )
            yield update(
                "tool_call",
                toolCallId="one",
                kind="execute",
                status="in_progress",
                rawInput=dict(
                    CommandLine="ls -lt", toolSummary="List latest experiments"
                ),
            )
            yield update(
                "tool_call_update",
                toolCallId="one",
                status="completed",
                rawOutput="private stdout",
            )
            yield text("已完")
            yield update("tool_call_update", toolCallId="one", status="completed")
            yield text("成")
            self.assertEqual(list(self.job["steps"].values())[-1]["detail"], "已完成")
            yield json.dumps(dict(id=5, result=dict(stopReason="end_turn")))

        proc.stdout = stream()
        self.assertEqual(
            approvals.antigravity(proc, self.job, "开始", self.lock), "已完成"
        )
        self.assertEqual(
            list(self.job["steps"].values()),
            [
                dict(kind="update", detail="正在核对 @执行", state="done"),
                dict(
                    kind="command",
                    detail="ls -lt",
                    summary="List latest experiments",
                    state="done",
                ),
            ],
        )
        self.assertEqual(self.job["operations"], 1)

    def test_acp_resume_without_history_replay(self):
        self.job.update(native="saved", permission="", model="")
        proc = client(
            dict(
                id=1,
                result=dict(
                    agentCapabilities=dict(sessionCapabilities=dict(resume={}))
                ),
            ),
            dict(id=2, result={}),
            dict(
                method="session/update",
                params=dict(
                    update=dict(
                        sessionUpdate="agent_message_chunk",
                        content=dict(type="text", text="new"),
                    )
                ),
            ),
            dict(id=5, result=dict(stopReason="end_turn")),
        )
        self.assertEqual(
            approvals.antigravity(proc, self.job, "继续", self.lock), "new"
        )
        self.assertEqual(sent(proc)[1]["method"], "session/resume")
        self.assertEqual(sent(proc)[1]["params"]["sessionId"], "saved")

    def test_mismatched_client_settings_block_prompt(self):
        proc = client(
            dict(id=1, result={}),
            dict(
                id=2,
                result=dict(
                    sandbox=dict(type="workspaceWrite"),
                    approvalPolicy="on-request",
                    approvalsReviewer="auto_review",
                ),
            ),
        )
        with self.assertRaises(approvals.ModeUnavailable):
            approvals.codex(proc, self.job, "question", self.lock)
        self.assertEqual(sent(proc)[-1]["method"], "thread/start")
        self.job["permission"] = "plan"
        proc = client(
            dict(id=1, result={}),
            dict(id=2, result=dict(sessionId="a")),
            dict(id=3, result={}),
            dict(
                id=4, result=dict(configOptions=[dict(id="mode", currentValue="auto")])
            ),
        )
        with self.assertRaises(approvals.ModeUnavailable):
            approvals.antigravity(proc, self.job, "question", self.lock)
        self.assertEqual(sent(proc)[-1]["method"], "session/set_config_option")

    def test_acp_mode_and_permission(self):
        self.job["permission"] = "plan"
        options = [
            dict(kind=k, optionId=i)
            for k, i in [
                ("allow_always", "all"),
                ("allow_once", "yes"),
                ("reject_once", "no"),
            ]
        ]
        for allow in (True, False):
            proc = client(
                dict(id=1, result={}),
                dict(id=2, result=dict(sessionId="a")),
                dict(id=3, result={}),
                dict(
                    id=4,
                    result=dict(configOptions=[dict(id="mode", currentValue="plan")]),
                ),
                dict(
                    method="session/update",
                    params=dict(
                        update=dict(
                            sessionUpdate="tool_call",
                            toolCallId="tool",
                            rawInput=dict(path="a.md"),
                        )
                    ),
                ),
                dict(
                    id="request",
                    method="session/request_permission",
                    params=dict(
                        toolCall=dict(toolCallId="tool", title="查看"), options=options
                    ),
                ),
                dict(
                    method="session/update",
                    params=dict(
                        update=dict(
                            sessionUpdate="agent_message_chunk",
                            content=dict(type="text", text="ok"),
                        )
                    ),
                ),
                dict(id=5, result=dict(stopReason="end_turn")),
            )
            with patch.object(approvals, "confirm", return_value=allow) as confirm:
                self.assertEqual(
                    approvals.antigravity(proc, self.job, "question", self.lock), "ok"
                )
            self.assertIn("a.md", str(confirm.call_args.args[3]))
            messages = sent(proc)
            self.assertEqual(messages[3]["params"]["value"], "plan")
            self.assertEqual(
                messages[-1]["result"]["outcome"]["optionId"], "yes" if allow else "no"
            )

    def test_ag_followups_use_same_live_acp_session(self):
        for order in [(5, "a", "b"), ("b", "a", 5)]:
            proc = client()
            self.job.update(
                proc=proc, native="original", permission="", model="", steps={}
            )
            accepted = []

            def stream(order=order, accepted=accepted):
                yield json.dumps(
                    dict(
                        id=1,
                        result=dict(
                            agentCapabilities=dict(sessionCapabilities=dict(resume={}))
                        ),
                    )
                )
                yield json.dumps(dict(id=2, result={}))
                self.assertTrue(self.job["steerKey"])
                for msg in ("a", "b"):
                    pending = approvals.steer(
                        self.job, msg, msg, lambda msg=msg: accepted.append(msg)
                    )
                    self.assertTrue(pending["done"].is_set())
                yield json.dumps(dict(id=order[0], result=dict(stopReason="end_turn")))
                yield json.dumps(
                    dict(
                        method="session/update",
                        params=dict(
                            update=dict(
                                sessionUpdate="agent_message_chunk",
                                content=dict(type="text", text="收到"),
                            )
                        ),
                    )
                )
                for i in order[1:]:
                    yield json.dumps(dict(id=i, result=dict(stopReason="end_turn")))

            proc.stdout = stream()
            self.assertEqual(
                approvals.antigravity(proc, self.job, "hello", self.lock), "收到"
            )
            self.assertNotIn("steerKey", self.job)
            prompts = sent(proc)[2:]
            self.assertEqual(accepted, ["a", "b"])
            self.assertEqual([m["method"] for m in prompts], ["session/prompt"] * 3)
            self.assertEqual(
                [m["params"]["sessionId"] for m in prompts], ["original"] * 3
            )

    def test_claude_permission(self):
        cmd = providers.claude_command(None, permission="acceptEdits")
        self.assertIn("acceptEdits", cmd)
        self.assertIn("--permission-prompt-tool", cmd)
        proc = client()
        request = dict(
            request_id="id",
            request=dict(
                subtype="can_use_tool", tool_name="Read", input=dict(file_path="a.md")
            ),
        )
        with patch.object(approvals, "confirm", return_value=False):
            approvals.claude_response(proc, self.job, request, self.lock)
        self.assertEqual(sent(proc)[0]["response"]["response"]["behavior"], "deny")

    def test_stale_and_duplicate_decisions(self):
        self.job.update(approval=dict(id="current"), reviewEvent=threading.Event())
        self.assertFalse(approvals.decide(self.job, "old", True))
        self.assertFalse(approvals.decide(self.job, "current", "false"))
        self.assertTrue(approvals.decide(self.job, "current", False))
        self.assertFalse(approvals.decide(self.job, "current", True))
        self.assertFalse(self.job["decision"])

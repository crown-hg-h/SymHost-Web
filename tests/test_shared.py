import json
import threading
import unittest
from unittest.mock import patch, Mock

import approvals
import bridge
import shared_codex


class SharedTests(unittest.TestCase):
    def setUp(self):
        self.client = object.__new__(shared_codex.Connection)
        self.client.ws = Mock()
        self.client.errors = (OSError,)
        self.client.turn = None
        self.job = dict(
            native="original",
            speaker="执行",
            provider="codex",
            permission="on-request",
            cwd="/project",
            steps={},
            model="chosen",
            speed="fast",
        )

    def resume(self, policy, retry=False):
        self.client.stdout = iter(
            json.dumps(e)
            for e in [
                dict(id=1, result={}),
                *(
                    [dict(id=2, error=dict(message="session unavailable"))]
                    if retry
                    else []
                ),
                dict(
                    id=4 if retry else 2,
                    result=dict(
                        thread=dict(id="original", status=dict(type="idle")),
                        sandbox=dict(type="workspaceWrite"),
                        approvalPolicy=policy,
                        approvalsReviewer="user",
                    ),
                ),
                dict(id=3, result=dict(turn=dict(id="mine"))),
                dict(
                    method="turn/completed",
                    params=dict(
                        threadId="original", turn=dict(id="old", status="failed")
                    ),
                ),
                dict(
                    method="item/completed",
                    params=dict(
                        threadId="original",
                        turnId="mine",
                        item=dict(id="m", type="agentMessage", text="done"),
                    ),
                ),
                dict(
                    method="turn/completed",
                    params=dict(
                        threadId="original", turn=dict(id="mine", status="completed")
                    ),
                ),
            ]
        )
        return approvals.codex(self.client, self.job, "hello", threading.Lock())

    def calls(self):
        return [json.loads(c.args[0]) for c in self.client.ws.send.call_args_list]

    def test_idle_shared_writer_is_reused(self):
        with (
            patch.object(bridge, "occupied", return_value=True),
            patch.object(bridge.desktop_queue, "shared_turn", return_value=""),
        ):
            self.assertTrue(bridge.wait_for_member_session(self.job, "original"))
        self.assertEqual(self.resume("on-request"), "done")
        calls = self.calls()
        self.assertEqual(
            [m["method"] for m in calls],
            ["initialize", "initialized", "thread/resume", "turn/start"],
        )
        self.assertEqual(
            [m["params"]["threadId"] for m in calls[-2:]], ["original"] * 2
        )
        self.assertEqual(calls[-1]["params"]["model"], "chosen")
        self.assertIsNone(self.client.turn)

    def test_wrong_approval_never_starts_turn(self):
        with self.assertRaises(approvals.ModeUnavailable):
            self.resume("never")
        self.assertEqual(self.calls()[-1]["method"], "thread/resume")

    def test_uncertain_steer_never_resubmits(self):
        job = dict(key="original", request="req", state="submitting")
        with (
            patch.dict(bridge.events),
            patch.object(bridge, "environment", return_value={}),
            patch.object(bridge, "occupied", return_value=True),
            patch.object(bridge.desktop_queue, "shared_turn", return_value="turn"),
            patch.object(bridge.desktop_queue, "rpc", side_effect=OSError) as send,
            patch.object(bridge.desktop_queue, "add") as add,
        ):
            bridge.submit_shared(job, None, 0, "hello", [])
            self.assertEqual(job["state"], "uncertain")
            self.assertEqual(send.call_args.args[-1]["expectedTurnId"], "turn")
            add.assert_not_called()

    def test_after_release_only_retries_resume(self):
        self.job["afterRelease"] = True
        with patch.object(approvals.time, "sleep"):
            self.assertEqual(self.resume("on-request", retry=True), "done")
        calls = self.calls()[2:]
        self.assertEqual(
            [m["method"] for m in calls],
            ["thread/resume", "thread/resume", "turn/start"],
        )
        self.assertTrue(all(m["params"]["threadId"] == "original" for m in calls))

    def test_separate_desktop_queue_requires_opt_in(self):
        for direct in (True, False):
            job = dict(
                key="original", request="req", state="submitting", directOnly=direct
            )
            with (
                patch.dict(bridge.events),
                patch.object(bridge, "environment", return_value={}),
                patch.object(bridge, "occupied", return_value=True),
                patch.object(bridge.desktop_queue, "shared_turn", return_value=None),
                patch.object(bridge.desktop_queue, "add", return_value="item") as add,
                patch.object(bridge.desktop_queue, "track", return_value="delivered"),
            ):
                bridge.submit_shared(job, None, 0, "hello", [])
                if direct:
                    add.assert_not_called()
                    self.assertEqual(job["error"], bridge.NO_DIRECT)
                    self.assertEqual(job["state"], "failed")
                else:
                    add.assert_called_once()
                    self.assertEqual(job["state"], "delivered")

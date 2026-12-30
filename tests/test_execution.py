import os
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import approvals
import bridge
import progress


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(
            provider="codex",
            permission="auto_review",
            speaker="执行",
            key="group-test",
            cwd=os.getcwd(),
            model="test",
        )

    def test_codex_solo_full_access_on_start_and_resume(self):
        for sid in ("new", "saved"):
            with (
                self.subTest(sid=sid),
                patch.object(bridge, "environment", return_value={}),
                patch.object(subprocess, "Popen") as popen,
                patch.object(approvals, "codex") as run,
                patch.object(bridge, "finish"),
            ):
                popen.return_value.stderr.__enter__.return_value = ()
                job = dict(key=sid, provider="codex", cwd=os.getcwd(), idleMinutes=0)

                def check_mode(proc, active, text, lock):
                    settings = approvals.codex_start(active)
                    self.assertEqual(settings["sandbox"], "danger-full-access")
                    self.assertEqual(settings["approvalPolicy"], "never")
                    self.assertEqual(active.get("native"), None if sid == "new" else sid)
                    self.assertNotIn("forkFrom", active)
                    return "done"

                run.side_effect = check_mode
                bridge.worker(job, "继续")
                run.assert_called_once()
                command = popen.call_args.args[0]
                self.assertNotIn("shell_tool", command)
                self.assertNotIn("unified_exec", command)

    def test_stalled_app_server_reports_timeout(self):
        # Exercise the actual stdio EOF path, without starting Codex.
        popen, timer = subprocess.Popen, threading.Timer

        def slow_server(cmd, **kwargs):
            self.child = popen(
                [sys.executable, "-c", "import time; time.sleep(4)"], **kwargs
            )
            return self.child

        with (
            patch.object(bridge, "environment", return_value={}),
            patch.object(subprocess, "Popen", slow_server),
            patch.object(threading, "Timer", lambda seconds, cb: timer(0.15, cb)),
        ):
            self.job["idleMinutes"] = 0.002
            bridge.worker(self.job, "模拟任务")
        self.assertEqual(self.child.returncode, -15)
        self.assertIn("超时", self.job["error"])

    def test_elapsed_time_is_not_idle_time(self):
        now = time.monotonic()
        self.job.update(
            started=now - 2400,
            activeAt=now - 8,
            idleMinutes=10,
            state="running",
            activity="正在执行命令",
            operations=1,
        )
        self.assertGreater(bridge.idle_remaining(self.job), 590)
        status = bridge.safe_job(self.job)
        self.assertGreaterEqual(status["elapsed"], 2400)
        self.assertNotIn("activeAt", status)
        self.job["activeAt"] -= 1000
        self.assertLessEqual(bridge.idle_remaining(self.job), 0)
        self.job["approval"] = {"id": "review"}
        self.assertGreater(bridge.idle_remaining(self.job), 0)
        self.job.pop("approval")
        progress.activity(self.job, "正在执行命令")
        self.assertGreater(bridge.idle_remaining(self.job), 590)

    def test_watchdog_rechecks_progress_before_terminating(self):
        # Advance an isolated clock through a long task, human review, then silence.
        from unittest.mock import Mock

        timers = []
        clock = Mock(return_value=0)
        proc = Mock()
        proc.poll.return_value = None
        proc.stderr = open(os.devnull, "rb")

        def schedule(delay, callback):
            timers.append((delay, callback))
            return Mock()

        def run(proc, job, text, lock):
            for n in range(1, 5):
                clock.return_value = n * 600 - 1
                progress.activity(job, "正在执行命令")
                clock.return_value += 1
                timers.pop()[1]()
                self.assertFalse(job["timedOut"])
            job["approval"] = {}
            clock.return_value += 3600
            timers.pop()[1]()
            self.assertFalse(job["timedOut"])
            job.pop("approval")
            progress.activity(job)
            clock.return_value += 600
            timers.pop()[1]()
            raise StopIteration()

        self.job["idleMinutes"] = 10
        with (
            patch.object(bridge, "environment", return_value={}),
            patch.object(subprocess, "Popen", return_value=proc),
            patch.object(threading, "Timer", side_effect=schedule),
            patch.object(bridge.time, "monotonic", clock),
            patch.object(approvals, "codex", run),
            patch.object(
                bridge,
                "terminate",
                side_effect=lambda p: setattr(p.poll, "return_value", -15),
            ) as stop,
        ):
            bridge.worker(self.job, "hello")
        stop.assert_called_once_with(proc)
        self.assertIn("超时", self.job["error"])

    def test_only_safe_tool_metadata_enters_live_view(self):
        self.job.update(state="running", started=time.monotonic(), operations=0)
        progress.codex(
            self.job,
            dict(
                id="a",
                type="commandExecution",
                command="pytest -q",
                aggregatedOutput="private raw",
            ),
            False,
        )
        progress.codex(
            self.job, dict(id="a", type="commandExecution", exitCode=1), True
        )
        progress.codex(
            self.job, dict(id="b", type="reasoning", text="private reasoning"), True
        )
        progress.antigravity(
            self.job,
            dict(
                toolCallId="c",
                kind="read",
                rawInput=dict(AbsolutePath="main.py"),
                status="completed",
                content="private raw",
            ),
        )
        progress.claude(
            self.job,
            dict(
                type="assistant",
                message=dict(
                    content=[
                        dict(
                            type="tool_use",
                            id="x",
                            name="Bash",
                            input=dict(
                                command="curl -H 'Authorization: Bearer private'"
                            ),
                        ),
                    ]
                ),
            ),
        )
        progress.claude(
            self.job,
            dict(
                type="user",
                message=dict(
                    content=[
                        dict(
                            type="tool_result",
                            tool_use_id="x",
                            content="private output",
                        ),
                    ]
                ),
            ),
        )
        status = bridge.safe_job(self.job)
        self.assertNotIn("private", str(status))
        self.assertEqual(status["operations"], 3)
        self.assertEqual(
            [step["detail"] for step in status["steps"]],
            ["pytest -q", "main.py", "•••"],
        )
        self.assertEqual(
            [step["state"] for step in status["steps"]], ["failed", "done", "done"]
        )

    def test_failure_categories(self):
        self.assertIn("网络", approvals.failure("stream disconnected"))
        self.assertIn("权限", approvals.failure("permission denied"))
        self.assertIn("登录", approvals.failure("unauthorized"))

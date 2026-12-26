import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import bridge
import codex_chat
import providers


class Test(unittest.TestCase):
    def setUp(self):
        self.addCleanup(bridge.jobs.clear)

    def test_voice(self):
        raw = "<realtime_delegation>\n<input>note</input>\n<transcript_delta>assistant: [STATUS] 好的\nuser: 继续\n</transcript_delta>\n</realtime_delegation>"
        self.assertEqual(
            list(codex_chat.split_voice("user", raw)),
            [("assistant", "好的"), ("user", "继续")],
        )
        self.assertEqual(
            list(codex_chat.split_voice("assistant", "[COMPLETE] 完成")),
            [("assistant", "完成")],
        )

    def test_send(self):
        actual = str(uuid.uuid4())
        job = dict(key="new", cwd="/tmp/project-a", provider="agy")
        with (
            patch.object(
                providers, "gateway", return_value={"ok": True, "id": actual}
            ) as g,
            patch.object(
                providers, "ag_list", return_value=({actual: {"running": False}}, True)
            ),
            patch.object(time, "sleep"),
            patch.object(time, "monotonic", side_effect=[0, 1, 6]),
        ):
            self.assertTrue(bridge.run_ag(job, "test"))
            self.assertEqual(
                g.call_args.args[1], {"text": "test", "cwd": "/tmp/project-a", "id": ""}
            )
            self.assertEqual(job["key"], "agy-" + actual)
        with (
            patch.object(providers, "ag_detail", return_value=([], False)),
            patch.object(
                providers, "gateway", return_value={"ok": True, "id": actual}
            ) as g,
        ):
            job["stop"] = True
            self.assertTrue(bridge.run_ag(job, "followup"))
            self.assertEqual(
                g.call_args_list[0].args[1], {"text": "followup", "id": actual}
            )
            self.assertEqual(g.call_args_list[1].args[0], "stop")

    def test_wait(self):
        raw = str(uuid.uuid4())
        with patch.object(
            providers,
            "gateway",
            return_value={"conversation": {"turns": [], "waitingInput": True}},
        ) as g:
            self.assertFalse(
                bridge.run_ag({"key": "agy-" + raw, "cwd": "/tmp"}, "test")
            )
            self.assertEqual(g.call_count, 1)
            self.assertTrue(g.call_args.args[0].startswith("conversation?id="))

    def test_claude(self):
        self.assertIn("--resume", providers.claude_command(str(uuid.uuid4())))
        self.assertNotIn("--resume", providers.claude_command(None))

    def test_projects(self):
        with (
            patch.object(providers, "load", return_value={}),
            patch.object(Path, "is_dir", return_value=True),
        ):
            p = providers.Projects()
        self.assertIn(p.default, p.items)
        self.assertFalse(p.add("/"))
        self.assertFalse(p.add(str(Path.home() / ".ssh")))


if __name__ == "__main__":
    unittest.main()

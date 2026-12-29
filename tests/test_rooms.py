import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import bridge
import providers
import progress
import rooms


class RoomTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        project = home / "example"
        project.mkdir()
        for config in (
            patch.object(rooms, "DB", home / "groups.sqlite3"),
            patch.object(providers, "HOME", home),
            patch.object(providers, "BASE", project),
            patch.dict(bridge.jobs),
            patch.dict(bridge.events),
            patch.object(providers, "claude_ready", return_value=True),
        ):
            config.start()
            self.addCleanup(config.stop)
        self.project = project
        projects = providers.Projects()
        self.a = dict(
            name="策划",
            provider="codex",
            role="设计功能",
            model="planner-v2",
            speed="fast",
            effort="xhigh",
        )
        self.b = dict(
            name="评审",
            provider="claude",
            role="评估风险",
            model="opus",
            speed="fast",
            effort="high",
        )
        data = dict(
            sid="new",
            title="工作组",
            members=[self.a, self.b],
            project=projects.default,
            context="移动优先",
        )
        self.sid = rooms.save(data, projects)
        self.room = rooms.listing(projects, self.sid)[self.sid]
        other = rooms.save(data, projects)
        rooms.append(other, "user", "另一群的消息")
        self.job = dict(
            key=self.sid, request=str(uuid.uuid4()), state="running", cwd=str(project)
        )
        bridge.jobs[self.sid] = self.job

    def test_ag_verification_is_a_private_error(self):
        review = dict(name="评审", provider="agy", permission="auto", role="评审")
        rooms.append(self.sid, "user", "@评审 继续")
        # Reproduce a previously stored ACP end_turn with just the banner.
        rooms.append(self.sid, "assistant", "⚠ Verification Required", review)

        def reply(job, text):
            job["answer"] = "⚠ Verification Required"

        with patch.object(bridge, "worker", side_effect=reply):
            bridge.discuss(self.job, self.room, [review])
        self.assertEqual(self.job["state"], "failed")
        messages = rooms.history(self.sid)["messages"]
        for item in messages[-2:]:
            self.assertEqual(item["role"], "error")
            self.assertIn("Google", item["text"])
        prompt = rooms.prompt(self.room, self.a)
        self.assertNotIn("Verification Required", prompt)
        self.assertNotIn("Google", prompt)
        self.assertIn("回复失败", prompt)

    def test_private_steps_never_reach_members_or_mentions(self):
        rooms.append(self.sid, "user", "先运行测试")
        calls = []

        def reply(job, text):
            self.assertNotIn("private-cmd", text)
            calls.append(job["speaker"])
            if job["speaker"] == "策划":
                progress.step(job, "cmd", "command", "private-cmd @评审")
                progress.step(job, "cmd", "command", "", "done")
            job["answer"] = "测试已完成"

        with patch.object(bridge, "worker", side_effect=reply):
            bridge.discuss(self.job, self.room, [self.a])
            self.assertEqual(calls, ["策划"])
            rooms.append(self.sid, "user", "继续")
            bridge.discuss(self.job, self.room, [self.b])
        result = rooms.history(self.sid)
        self.assertEqual(calls, ["策划", "评审"])
        self.assertNotIn("private-cmd", json.dumps(result["messages"]))
        run = result["runs"][result["messages"][0]["id"]]
        self.assertEqual(
            run["steps"],
            [dict(kind="command", state="done", detail="private-cmd @评审")],
        )
        self.assertNotIn("private-cmd", rooms.prompt(self.room, self.a))
        self.assertNotIn("private-cmd", rooms.prompt(self.room, self.b))

    def test_stopped_run_is_private_and_visible_after_refresh(self):
        rooms.append(self.sid, "user", "只看操作")
        initial = rooms.history(self.sid)

        def stop(job, text):
            progress.step(job, "cmd", "command", "pytest -q")
            job["stop"] = True

        with patch.object(bridge, "worker", side_effect=stop):
            bridge.discuss(self.job, self.room, [self.a])
        after = rooms.history(self.sid, initial["rev"])
        self.assertEqual(after["messages"], initial["messages"])
        self.assertEqual(
            next(iter(after["runs"].values()))["steps"][0]["state"], "stopped"
        )

    def test_followup_includes_previous_exchange_and_public_failure_status(self):
        rooms.append(self.sid, "user", "更早的问题")
        previous = rooms.append(self.sid, "user", "如何选择节点？")
        rooms.append(
            self.sid,
            "assistant",
            "先做轻量重排",
            self.b,
            steps=[dict(kind="update", detail="私有进度")],
            seen=previous,
        )
        rooms.append(self.sid, "error", "私有诊断", self.a)
        current = rooms.append(self.sid, "user", "@评审 你看一下")
        rooms.append(self.sid, "user", "并行问题")
        prompt = rooms.prompt(self.room, self.b, seen=previous, question_id=current)
        self.assertIn("[用户] 如何选择节点？", prompt)
        self.assertIn("[评审] 先做轻量重排", prompt)
        self.assertIn("[群聊状态] 成员「策划」本次回复失败", prompt)
        self.assertTrue(prompt.endswith("[用户] @评审 你看一下"))
        self.assertNotIn("私有", prompt)
        self.assertNotIn("更早的问题", prompt)
        self.assertNotIn("并行问题", prompt)

    def test_wait_for_original_session_and_resume(self):
        rooms.bind(self.sid, self.a, "original")
        rooms.append(self.sid, "user", "继续评估")

        def check_wait(timeout):
            self.assertTrue(bridge.safe_job(self.job)["waitingSession"])
            self.assertEqual(self.job["native"], "original")
            self.assertNotIn("proc", self.job)

        def resume(proc, job, text, lock):
            self.assertNotIn("waitingSession", job)
            self.assertEqual(job["native"], "original")
            self.assertIn("继续评估", text)
            return "已评估"

        with (
            patch.object(bridge, "occupied", side_effect=[True, False]),
            patch.object(bridge.available, "wait", side_effect=check_wait),
            patch.object(bridge, "environment", return_value={}),
            patch.object(bridge.subprocess, "Popen") as start,
            patch.object(bridge.approvals, "codex", side_effect=resume) as codex,
        ):
            bridge.discuss(self.job, self.room, [self.a])
            codex.assert_called_once()
            start.assert_called_once()
        self.assertEqual(rooms.session(self.sid, self.a)[0], "original")
        self.assertEqual(rooms.history(self.sid)["messages"][-1]["text"], "已评估")

    def test_stopping_or_timing_out_does_not_replace_session(self):
        rooms.bind(self.sid, self.a, "original")
        for stop in (False, True):
            job = dict(self.job)
            rooms.append(self.sid, "user", "继续")

            def cancel(timeout, job=job):
                job["stop"] = True

            with (
                patch.object(bridge, "occupied", return_value=True),
                patch.object(bridge, "idle_remaining", return_value=10 if stop else 0),
                patch.object(bridge.available, "wait", side_effect=cancel),
                patch.object(bridge.subprocess, "Popen") as launch,
            ):
                bridge.discuss(job, self.room, [self.a])
                launch.assert_not_called()
            self.assertEqual(job["state"], "stopped" if stop else "failed")
            self.assertNotIn("waitingSession", job)
            self.assertEqual(rooms.session(self.sid, self.a)[0], "original")

    def test_missing_session_keeps_binding(self):
        rooms.bind(self.sid, self.a, "original")
        rooms.append(self.sid, "user", "继续")
        with (
            patch.object(bridge, "environment", return_value={}),
            patch.object(bridge.subprocess, "Popen"),
            patch.object(
                bridge.approvals, "codex", side_effect=bridge.approvals.SessionMissing
            ),
        ):
            bridge.discuss(self.job, self.room, [self.a])
        self.assertEqual(self.job["state"], "failed")
        self.assertEqual(rooms.session(self.sid, self.a)[0], "original")

    def test_resume_after_interruption_and_isolation(self):
        first = self.room["members"][0]
        second = dict(first, name="搭档")
        self.room["members"].append(second)
        rooms.append(self.sid, "user", "第一条")
        calls = []

        def reply(job, text):
            calls.append((job["native"], text))
            if not job["native"]:
                job["bind"]("native-" + job["speaker"])
            if len(calls) == 1:
                job["error"] = "超时"
            else:
                job["answer"] = "已处理"

        with patch.object(bridge, "worker", side_effect=reply):
            bridge.discuss(self.job, self.room, [first])
            self.assertEqual(self.job["state"], "failed")
            rooms.append(self.sid, "user", "继续")
            bridge.discuss(self.job, self.room, [first, second])
            rooms.append(self.sid, "user", "再查一下")
            bridge.discuss(self.job, self.room, [first])
        self.assertEqual([c[0] for c in calls], ["", "native-策划", "", "native-策划"])
        self.assertNotIn("第一条", calls[-1][1])
        self.assertIn("[搭档] 已处理", calls[-1][1])
        self.assertIn("再查一下", calls[-1][1])
        self.assertEqual(rooms.session("another", first), ("", 0))
        rows = {"native-策划": 1, "native-搭档": 2, "solo": 3}
        rooms.hide_sessions(rows)
        self.assertEqual(rows, {"solo": 3})
        first["permission"] = "on-request"
        rooms.save(
            dict(self.room, project=self.room["projectId"]), providers.Projects()
        )
        self.assertEqual(rooms.session(self.sid, first), ("", 0))

    def test_moved_project_uses_current_desktop_assignment(self):
        folder = providers.HOME / ".codex"
        folder.mkdir()
        moved = providers.HOME / "moved"
        moved.mkdir()
        with sqlite3.connect(folder / ".codex-global-state.sqlite") as db:
            db.execute("CREATE TABLE settings (scope TEXT, key TEXT, value TEXT)")
            db.executemany(
                "INSERT INTO settings VALUES ('global', ?, ?)",
                [
                    (
                        "local-projects",
                        json.dumps({"p": {"rootPaths": [str(moved)], "name": "moved"}}),
                    ),
                    (
                        "thread-project-assignments",
                        json.dumps({"thread": {"projectId": "p"}}),
                    ),
                ],
            )
        db.close()
        projects = providers.Projects()
        row = {"sid": "thread"}
        projects.bind(row, providers.HOME / "old", "codex")
        self.assertEqual(projects.items[row["projectId"]]["path"], str(moved))
        self.assertEqual(row["project"], "moved")

    def test_discussion_and_followup(self):
        first = "@策划请发言"
        rooms.append(self.sid, "user", first)
        prompts = []

        def speak(job, prompt):
            prompts.append(prompt)
            job["answer"] = (
                "先做手机端。@评审 请复核" if job["speaker"] == "策划" else "@策划 同意"
            )

        with patch.object(bridge, "worker", side_effect=speak):
            bridge.discuss(
                self.job, self.room, rooms.mentions(first, self.room["members"])
            )
        self.assertEqual(len(prompts), 2)
        self.assertIn("[策划] 先做手机端", prompts[1])
        self.assertIn("评估风险", prompts[1])
        self.assertNotIn("设计功能", prompts[1])
        self.assertNotIn("另一群的消息", prompts[1])
        self.assertIn("移动优先", prompts[1])
        self.assertNotIn(self.sid, bridge.jobs)
        rooms.append(self.sid, "user", "下一步呢？")
        follow = rooms.prompt(self.room, self.a)
        self.assertIn("[评审] @策划 同意", follow)
        self.assertIn("下一步呢？", follow)

    def test_codex_calls_antigravity_by_nickname_or_unique_tool(self):
        execute = dict(self.a, name="执行")
        review = dict(
            self.b, provider="agy", model="gemini-4-neon-high", speed="", effort=""
        )
        self.room["members"] = [execute, review]
        rooms.append(self.sid, "user", "@执行 你艾特一下反重力")
        calls = []

        def reply(job, prompt):
            calls.append((job["provider"], job["model"], prompt))
            job["answer"] = (
                "@评审 哈喽，搭档！" if job["provider"] == "codex" else "@执行 在的。"
            )

        with patch.object(bridge, "worker", side_effect=reply):
            bridge.discuss(self.job, self.room, [execute])
        self.assertEqual([c[0] for c in calls], ["codex", "agy"])
        self.assertEqual(calls[1][1], review["model"])
        self.assertIn("@评审（Antigravity / 反重力）", calls[0][2])
        self.assertIn("[执行] @评审 哈喽，搭档！", calls[1][2])
        self.assertEqual(rooms.history(self.sid)["messages"][-1]["name"], "评审")
        self.assertEqual(
            rooms.mentions("@反重力 哈喽，在吗？ @评审", self.room["members"]), [review]
        )
        self.room["members"].append(dict(review, name="设计"))
        self.assertEqual(rooms.mentions("@反重力", self.room["members"]), [])
        self.assertEqual(rooms.mentions("@评审", self.room["members"]), [review])

    def test_capped_rounds_and_early_finish(self):
        self.room["maxRounds"] = 3
        rooms.append(self.sid, "user", "@策划 开始")
        turns = []

        def reply(job, prompt):
            turns.append((job["roundNumber"], job["speaker"]))
            self.assertIn(f"当前第 {job['roundNumber']}/3 轮", prompt)
            if job["roundNumber"] > 1:
                self.assertIn("[评审] @策划 请更新", prompt)
            job["answer"] = (
                "@评审 @评审" if job["speaker"] == "策划" else "@策划 请更新"
            )

        with patch.object(bridge, "worker", side_effect=reply):
            bridge.discuss(self.job, self.room, [self.a])
        self.assertEqual(
            turns, [(i, name) for i in (1, 2, 3) for name in ("策划", "评审")]
        )

        rooms.append(self.sid, "user", "@评审 还有吗")

        def done(job, prompt):
            job["answer"] = "@评审 是我自己，无需继续。"

        with patch.object(bridge, "worker", side_effect=done) as worker:
            bridge.discuss(self.job, self.room, [self.b])
            worker.assert_called_once()
            self.assertEqual(self.job["roundNumber"], 1)

    def test_rounds_no_double_queue_for_multiple_agents(self):
        self.room["maxRounds"] = 2
        self.room["members"].append(dict(self.a, name="开发"))
        rooms.append(self.sid, "user", "开始")
        calls = []

        def reply(job, prompt):
            calls.append((job["roundNumber"], job["speaker"]))
            job["answer"] = "@all" if job["roundNumber"] == 1 else "讨论结束"

        with patch.object(bridge, "worker", side_effect=reply):
            bridge.discuss(self.job, self.room, self.room["members"].copy())
        self.assertEqual(
            calls, [(1, "策划"), (1, "评审"), (1, "开发"), (2, "策划"), (2, "评审")]
        )

    def test_existing_group_defaults_to_one_round(self):
        old = self.project / "old.sqlite3"
        with sqlite3.connect(old) as db:
            db.execute(
                "CREATE TABLE rooms(sid TEXT PRIMARY KEY, cwd TEXT, title TEXT, members TEXT, context TEXT, created INTEGER)"
            )
            db.execute(
                "INSERT INTO rooms VALUES ('old',?, '旧群','[]','旧上下文',1)",
                (str(self.project),),
            )
            db.execute(
                "CREATE TABLE messages(id INTEGER PRIMARY KEY, sid TEXT, ts INTEGER)"
            )
        db.close()
        with patch.object(rooms, "DB", old):
            rooms.upgrade()
            room = rooms.listing(providers.Projects(), "old")["old"]
            self.assertEqual(room["maxRounds"], 1)
            self.assertEqual(room["context"], "旧上下文")

    def test_long_round_and_member_failure(self):
        rooms.append(self.sid, "user", "本轮问题")
        for member in (self.a, self.b):
            rooms.append(
                self.sid,
                "assistant",
                member["name"] + "开头" + "长" * 30000 + "结论",
                member,
            )
        prompt = rooms.prompt(self.room, self.b)
        self.assertIn("[用户] 本轮问题", prompt)
        self.assertIn("策划开头", prompt)
        self.assertIn("评审开头", prompt)
        self.assertEqual(prompt.count("结论"), 2)

        def speak(job, prompt):
            if job["speaker"] == "策划":
                job["error"] = "模拟离线"
            else:
                job["answer"] = "照常回复"

        with patch.object(bridge, "worker", side_effect=speak):
            bridge.discuss(
                self.job, self.room, rooms.mentions("@all", self.room["members"])
            )
        items = rooms.history(self.sid)["messages"]
        self.assertEqual([m["role"] for m in items[-2:]], ["error", "assistant"])
        self.assertNotIn("模拟离线", rooms.prompt(self.room, self.a))

    def test_cli_group_output_and_workdir(self):
        # Run a local stand-in for both CLIs through the real subprocess adapter.
        cli = self.project / "mock-cli"
        cli.write_text("""#!/usr/bin/env python3
import json, sys, uuid
from pathlib import Path
if 'acp' in sys.argv:
    assert '--sandbox' in sys.argv
    for line in sys.stdin:
        msg = json.loads(line)
        result={}
        if msg['method']=='initialize':
            result=dict(agentCapabilities=dict(sessionCapabilities=dict(resume={})))
        if msg['method']=='session/resume':
            assert msg['params']['sessionId']=='abc'
            resumed=True
        if msg['method']=='session/new':
            resumed=False
            assert msg['params']['cwd']==str(Path.cwd()) and not msg['params']['mcpServers']
            result=dict(sessionId='abc')
        if msg['method']=='session/set_model':
            assert msg['params']['modelId']=='neon-high'
            selected=True
        if msg['method']=='session/prompt':
            text=msg['params']['prompt'][0]['text']
            assert selected and '[评审] beta' in text
            assert resumed == ('[用户] 继续' in text)
            update=dict(sessionUpdate='agent_message_chunk',content=dict(type='text',text='gamma'))
            print(json.dumps(dict(method='session/update',params=dict(update=update))))
            result=dict(stopReason='end_turn')
        print(json.dumps(dict(id=msg['id'],result=result)),flush=True)
    sys.exit()
if "app-server" in sys.argv:
    assert "shell_tool" in sys.argv and "unified_exec" in sys.argv
    for line in sys.stdin:
        msg=json.loads(line)
        if 'id' not in msg: continue
        method=msg['method']
        args=msg['params']
        result={}
        if method in ("thread/start","thread/resume"):
            resumed=method=="thread/resume"
            assert args["sandbox"]=="read-only" and args["approvalPolicy"]=="never"
            model=args.get("model","")
            assert args["serviceTier"]==("priority" if model else "default")
            result=dict(thread=dict(id=args.get("threadId",str(uuid.uuid4()))),sandbox=dict(type="readOnly"),approvalPolicy="never")
        if method=="turn/start":
            prompt=args["input"][0]["text"]
            assert model == ('planner-v2' if '你是 @策划' in prompt else '')
            assert args.get("effort")==("xhigh" if model else None)
            assert resumed==('[用户] 继续' in prompt)
            result=dict(turn=dict(id="one"))
        print(json.dumps(dict(id=msg['id'],result=result)),flush=True)
        if method=="turn/start":
            print(json.dumps(dict(method="item/completed",params=dict(item=dict(type="agentMessage",text="alpha")))),flush=True)
            print(json.dumps(dict(method="turn/completed",params=dict(turn=dict(status="completed")))),flush=True)
else:
    prompt=sys.stdin.read()
    assert Path.cwd().resolve()==Path(__file__).resolve().parent
    model = sys.argv[sys.argv.index('--model') + 1] if '--model' in sys.argv else ''
    assert model=='opus'
    assert sys.argv[sys.argv.index('--effort')+1]=='high'
    assert json.loads(sys.argv[sys.argv.index('--settings')+1])=={'fastMode':True,'disableAllHooks':True}
    assert '--no-session-persistence' not in sys.argv and '[策划] alpha' in prompt
    key = '--resume' if '[用户] 继续' in prompt else '--session-id'
    actual = sys.argv[sys.argv.index(key)+1]
    print(json.dumps(dict(type='result',subtype='success',session_id=actual,result='beta')))
""")
        cli.chmod(0o700)
        self.room["members"].extend(
            [
                dict(name="测试", provider="agy", model="neon-high", role="核对"),
                dict(name="总结", provider="codex", role="总结"),
            ]
        )
        rooms.append(self.sid, "user", "hello")
        with (
            patch.object(bridge, "BIN", str(cli)),
            patch.dict("os.environ", CLAUDE_BIN=str(cli), AGY_BIN=str(cli)),
        ):
            bridge.discuss(self.job, self.room, self.room["members"].copy())
            sessions = [rooms.session(self.sid, m)[0] for m in self.room["members"]]
            self.assertEqual(len(set(sessions)), 4)
            self.assertNotIn("", sessions)
            rooms.append(self.sid, "user", "继续")
            bridge.discuss(self.job, self.room, self.room["members"].copy())
            self.assertEqual(
                sessions, [rooms.session(self.sid, m)[0] for m in self.room["members"]]
            )
        self.assertEqual(
            [m["text"] for m in rooms.history(self.sid)["messages"]],
            [
                "hello",
                "alpha",
                "beta",
                "gamma",
                "alpha",
                "继续",
                "alpha",
                "beta",
                "gamma",
                "alpha",
            ],
        )
        self.assertEqual(self.job["key"], self.sid)

    def test_gateway_resume_returns_only_latest_reply(self):
        actual = str(uuid.uuid4())
        self.job.update(speaker="反重力", provider="agy", native=actual)
        detail = [
            dict(role="assistant", text="old"),
            dict(role="user", text="continue"),
            dict(role="assistant", text="new"),
        ]
        with (
            patch.object(providers, "gateway", return_value={"id": actual}) as gateway,
            patch.object(
                providers, "ag_list", return_value=({actual: {"running": False}}, True)
            ),
            patch.object(providers, "ag_detail", return_value=(detail, False)),
            patch("bridge.time.sleep"),
            patch("bridge.time.monotonic", side_effect=[0, 1, 6]),
        ):
            self.assertTrue(bridge.run_ag(self.job, "continue"))
            self.assertEqual(gateway.call_args.args[1]["id"], actual)
            self.assertEqual(self.job["answer"], "new")

    def test_ag_workdir_and_output(self):
        actual = str(uuid.uuid4())
        self.job.update(speaker="反重力", provider="agy")
        with (
            patch.object(providers, "gateway", return_value={"id": actual}) as gateway,
            patch.object(
                providers, "ag_list", return_value=({actual: {"running": False}}, True)
            ),
            patch.object(
                providers,
                "ag_detail",
                return_value=([dict(role="assistant", text="ok")], False),
            ),
            patch("bridge.time.sleep"),
            patch("bridge.time.monotonic", side_effect=[0, 1, 6]),
        ):
            self.assertTrue(bridge.run_ag(self.job, "question"))
            self.assertEqual(gateway.call_args.args[1]["cwd"], str(self.project))
            self.assertEqual(self.job["key"], self.sid)
            self.assertEqual(self.job["answer"], "ok")

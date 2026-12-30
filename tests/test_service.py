import json
import tempfile
import threading
import unittest
import uuid
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch

import bridge
import desktop_queue
import rooms
import server
import uploads


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.project = self.home / "group project"
        self.project.mkdir()
        db = patch.object(rooms, "DB", self.home / "groups.sqlite3")
        db.start()
        self.addCleanup(db.stop)

    def request(self, path, body=None, **headers):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=4)
        try:
            conn.request("GET" if body is None else "POST", path, body, headers)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def test_parallel_members(self):
        headers = {
            "Content-Type": "application/json",
            "X-SymHost": "chat-v1",
            "Origin": f"http://127.0.0.1:{self.http.server_port}",
            "X-Chat-Token": bridge.TOKEN,
        }

        def api(action, data=None, expected=200):
            body = json.dumps(data) if data else None
            code, payload = self.request(server.API + action, body, **headers)
            self.assertEqual(code, expected, payload)
            return json.loads(payload)

        def collect(_):
            return {}, bridge.providers.Projects(), False

        started = {name: threading.Event() for name in "甲乙"}
        release = threading.Event()
        prompts = []

        def worker(job, prompt):
            prompts.append(prompt)
            if job["speaker"] == "甲":
                bridge.progress.update(job, "@乙 私有进度")
                job["steerKey"] = "current"
            started[job["speaker"]].set()
            release.wait(3)
            job["answer"] = "完成"

        def steer(job, req, text, accepted, images):
            accepted()
            done = threading.Event()
            done.set()
            return dict(ok=True, done=done)

        with (
            patch.object(bridge.providers, "HOME", self.home),
            patch.object(bridge.providers, "BASE", self.home / "default"),
            patch.object(bridge, "threads", return_value={}),
            patch.object(bridge.providers, "collect", side_effect=collect),
            patch.object(bridge, "worker", side_effect=worker),
            patch.object(bridge.approvals, "steer", side_effect=steer),
            patch.dict(bridge.events),
        ):
            sid = api(
                "group",
                dict(
                    sid="new",
                    title="并行",
                    project="custom",
                    path="~/group project",
                    members=[
                        dict(name="甲", provider="codex"),
                        dict(name="乙", provider="agy"),
                    ],
                ),
            )["sid"]
            state = "state?sid=" + sid

            def send(text, expected=202, **kw):
                return api(
                    "send",
                    dict(sid=sid, text=text, request=str(uuid.uuid4()), **kw),
                    expected,
                )

            first = send("@甲 开始")
            self.assertTrue(started["甲"].wait(2))
            send("@乙 错误", 409, steer="current")
            send("@甲 过期", 409, steer="old")
            self.assertEqual(len(api(state)["messages"]), 1)
            self.assertEqual(
                send("@甲 补充", 200, steer="current")["request"], first["request"]
            )
            send("@乙 并行")
            self.assertTrue(started["乙"].wait(2))
            queued = send("@甲 等待")
            snapshot = api(state + "&request=" + queued["request"])["job"]
            self.assertEqual(snapshot["waitingFor"], "甲")
            self.assertEqual(len(snapshot["concurrent"]), 2)
            api("stop", dict(sid=sid, request=queued["request"]))
            release.set()
            with bridge.available:
                self.assertTrue(
                    bridge.available.wait_for(lambda: sid not in bridge.jobs, timeout=2)
                )
            result = api(state)
            self.assertEqual(len(prompts), 2)
            self.assertNotIn("私有进度", str(prompts) + str(result["messages"]))
            self.assertIn("私有进度", str(result["runs"]))
            self.assertEqual(
                sum(m["role"] == "assistant" for m in result["messages"]), 2
            )

    def test_group_lifecycle(self):
        headers = {
            "Content-Type": "application/json",
            "X-SymHost": "chat-v1",
            "Origin": f"http://127.0.0.1:{self.http.server_port}",
            "X-Chat-Token": bridge.TOKEN,
        }

        def api(action, data=None, expected=200):
            body = json.dumps(data) if data else None
            code, payload = self.request(server.API + action, body, **headers)
            self.assertEqual(code, expected, payload)
            return json.loads(payload)

        def collect(_):
            return {}, bridge.providers.Projects(), False

        called = []
        entered = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        finish = bridge.finish

        def done(*args):
            finish(*args)
            finished.set()

        def worker(job, prompt):
            called.append((job["speaker"], job["cwd"], prompt))
            entered.set()
            release.wait(2)
            job["answer"] = (
                "你好。" if "你好" in prompt.split("[用户]")[-1] else "请 @乙 复核。"
            )

        with (
            patch.object(bridge.providers, "HOME", self.home),
            patch.object(bridge.providers, "BASE", self.home / "default"),
            patch.object(bridge, "threads", return_value={}),
            patch.object(bridge.providers, "collect", side_effect=collect),
            patch.object(bridge, "worker", side_effect=worker),
            patch.object(bridge, "finish", side_effect=done),
            patch.dict(bridge.events),
        ):
            members = [dict(name=name, provider="codex") for name in ("甲", "乙")]
            group = dict(
                sid="new",
                title="设计",
                context="移动优先",
                members=members,
                project="custom",
                path="~/group project",
            )
            api("group", dict(group, path="~/missing"), 400)
            api("group", dict(group, members=members[:1] * 2), 400)
            members[0]["permission"] = "accept-edits"
            api("group", group, 400)
            members[0]["permission"] = "on-request"
            for invalid in (0, 11, 1.5, True, "3"):
                api("group", dict(group, maxRounds=invalid), 400)
            sid = api("group", group)["sid"]
            state = api("state?sid=" + sid)
            row = state["threads"][0]
            self.assertEqual(row["context"], "移动优先")
            self.assertEqual(row["maxRounds"], 1)
            self.assertEqual(row["members"][0]["permission"], "on-request")
            self.assertIn("on-request", state["permissionModes"]["codex"])
            self.assertIn("accept-edits", state["permissionModes"]["agy"])
            self.assertEqual(state["messages"], [])
            group.update(sid=sid, project=row["projectId"], title="设计组", maxRounds=3)
            api("group", group)
            request = dict(sid=sid, text="给出建议", request=str(uuid.uuid4()))
            api("send", dict(request, idleMinutes=-1), 400)
            api("send", dict(request, idleMinutes=0), 202)
            self.assertTrue(entered.wait(2))
            self.assertEqual(bridge.jobs[sid]["idleMinutes"], 0)
            self.assertEqual(api("send", request)["state"], "running")
            api("group", group, 409)
            api("stop", request)
            release.set()
            self.assertTrue(finished.wait(2))
            self.assertEqual(len(called), 1)
            self.assertEqual(called[0][1], str(self.project))
            self.assertIn("移动优先", called[0][2])
            state = api("state?sid=" + sid)
            self.assertEqual(state["job"]["state"], "stopped")
            self.assertEqual(state["threads"][0]["title"], "设计组")
            self.assertEqual(state["threads"][0]["maxRounds"], 3)
            self.assertEqual(len(state["messages"]), 1)
            self.assertNotIn(
                "messages", api("state?sid=" + sid + "&rev=" + state["rev"])
            )
            members[1]["provider"] = "agy"
            api("group", group)
            finished.clear()
            called.clear()
            api("send", dict(request, text="@甲 你好", request=str(uuid.uuid4())), 202)
            self.assertTrue(finished.wait(2))
            self.assertEqual([c[0] for c in called], ["甲"])
            state = api("state?sid=" + sid)
            self.assertNotIn("invite", state["job"])
            self.assertEqual(len(state["messages"]), 3)

            for text, speakers in (
                ("@甲 请邀请同事", ["甲", "乙"]),
                ("@乙 你好", ["乙"]),
                ("大家好", ["甲", "乙"]),
                ("@甲 @乙 一起看", ["甲", "乙"]),
                ("@all", ["甲", "乙"]),
            ):
                called.clear()
                finished.clear()
                api("send", dict(request, text=text, request=str(uuid.uuid4())), 202)
                self.assertTrue(finished.wait(2))
                self.assertEqual([c[0] for c in called], speakers)
            self.project.rmdir()
            self.assertTrue(api("state?sid=" + sid)["threads"][0]["readonly"])
            api("send", dict(request, request=str(uuid.uuid4())), 404)

    def test_desktop_updates_and_project_files(self):
        sid = str(uuid.uuid4())
        pic = self.project / "标注图.png"
        pic.write_bytes(b"png")
        archive = self.project / "完整文档.zip"
        archive.write_bytes(b"zip")
        outside = self.home / "other.zip"
        outside.write_bytes(b"outside")
        (self.project / "alias.zip").symlink_to(outside)
        (self.project / "unlisted.zip").write_bytes(b"unlisted")
        log = self.home / "thread.jsonl"
        events = [
            dict(type="message", role="user", content="[user](unlisted.zip)"),
            dict(
                type="message",
                role="assistant",
                phase="commentary",
                content="处理中 @评审",
            ),
            dict(
                type="function_call",
                name="exec_command",
                call_id="id",
                arguments='{"cmd":"pytest -q"}',
            ),
            dict(type="function_call_output", call_id="id", output="private output"),
            dict(
                type="message",
                role="assistant",
                phase="final_answer",
                content=f"![图](<{pic}>) [下载](完整文档.zip) [外部]({outside}) [越界](alias.zip)",
            ),
            dict(type="task_complete", duration_ms=78000),
        ]
        log.write_text(
            "".join(
                json.dumps(
                    dict(
                        type="event_msg"
                        if e["type"] == "task_complete"
                        else "response_item",
                        payload=e,
                    )
                )
                + "\n"
                for e in events
            )
        )
        headers = {"X-SymHost": "chat-v1"}
        with (
            patch.object(bridge.providers, "HOME", self.home),
            patch.object(bridge.providers, "BASE", self.project),
            patch.object(bridge, "threads", return_value={}),
        ):
            projects = bridge.providers.Projects()
            row = dict(sid=sid, projectId=projects.default, provider="codex", updated=5)
            rows = {sid: (log, log.stat(), row)}
            with patch.object(
                bridge.providers, "collect", return_value=(rows, projects, False)
            ):
                path = server.API + "state?sid=" + sid
                code, raw = self.request(path, **headers)
                self.assertEqual(code, 200)
                state = json.loads(raw)
                self.assertNotIn("private output", str(state))
                self.assertEqual(len(state["messages"]), 2)
                run = state["messages"][0]["run"]
                self.assertEqual(run["seconds"], 78)
                self.assertEqual(run["steps"][0]["detail"], "处理中 @评审")
                self.assertEqual(run["steps"][1]["detail"], "pytest -q")
                self.assertEqual(set(state["files"]), {str(pic), archive.name})
                self.assertEqual(
                    self.request(path + "&" + urlencode({"file": str(pic)}), **headers)[
                        0
                    ],
                    403,
                )
                headers["X-Chat-Token"] = bridge.TOKEN

                def get(name):
                    return self.request(
                        path + "&" + urlencode({"file": str(name)}), **headers
                    )

                self.assertEqual(get(pic), (200, b"png"))
                self.assertEqual(get(archive.name), (200, b"zip"))
                for name in [outside, "unlisted.zip", "alias.zip", "../other.zip"]:
                    self.assertEqual(get(name)[0], 404)
                invite = dict(
                    sid="new",
                    source=sid,
                    project=projects.default,
                    historyCount=20,
                    members=[dict(provider="codex")],
                )
                self.assertNotIn("处理中", str(bridge.invite_history(invite, rows)))

    def test_invite_from_chat(self):
        source = str(uuid.uuid4())
        log = self.project / "thread.jsonl"
        log.write_text(
            "".join(
                json.dumps(
                    dict(
                        role="user" if i % 2 == 0 else "assistant",
                        content="line " + str(i),
                        timestamp="2026-12-01T04:03:02Z",
                    )
                )
                + "\n"
                for i in range(24)
            )
        )
        original = log.read_bytes()
        headers = {
            "Content-Type": "application/json",
            "X-SymHost": "chat-v1",
            "Origin": f"http://127.0.0.1:{self.http.server_port}",
            "X-Chat-Token": bridge.TOKEN,
        }
        with (
            patch.object(bridge.providers, "HOME", self.home),
            patch.object(bridge.providers, "BASE", self.project),
            patch.object(bridge, "threads", return_value={}),
            patch.object(bridge, "worker") as worker,
        ):
            projects = bridge.providers.Projects()
            row = dict(sid=source, provider="codex", projectId=projects.default)
            rows = {source: (log, log.stat(), row)}
            data = dict(
                sid="new",
                source=source,
                historyCount=20,
                title="继续讨论",
                maxRounds=2,
                project=projects.default,
                members=[
                    dict(name="原成员", provider="codex"),
                    dict(name="新成员", provider="agy"),
                ],
            )

            def invite(**changes):
                return self.request(
                    server.API + "group", json.dumps(dict(data, **changes)), **headers
                )

            with patch.object(
                bridge.providers, "collect", return_value=(rows, projects, False)
            ):
                self.assertEqual(invite(project="other")[0], 400)
                self.assertEqual(invite(source="missing")[0], 400)
                self.assertEqual(invite(historyCount=21)[0], 400)
                self.assertEqual(invite(members=data["members"][::-1])[0], 400)
                for count, expected in ((20, 20), (0, 0), (120, 24)):
                    status, payload = invite(historyCount=count)
                    self.assertEqual(status, 200, payload)
                    sid = json.loads(payload)["sid"]
                    messages = rooms.history(sid)["messages"]
                    self.assertEqual(len(messages), expected)
                    if expected:
                        self.assertEqual(
                            messages[0]["text"], "line " + str(24 - expected)
                        )
                        self.assertEqual(messages[-1]["name"], "原成员")
                        self.assertEqual(messages[-1]["provider"], "codex")
                        room = rooms.listing(projects, sid)[sid]
                        rooms.append(sid, "user", "新问题")
                        self.assertIn(
                            "[原成员] line 23", rooms.prompt(room, room["members"][1])
                        )
                worker.assert_not_called()
                self.assertEqual(log.read_bytes(), original)

    def test_chat_bootstrap(self):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=4)
        self.addCleanup(conn.close)
        conn.request("GET", "/chat/")
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        policy = response.getheader("Content-Security-Policy")
        html = response.read()
        nonce = html.split(b'<style nonce="', 1)[1].split(b'"', 1)[0]
        for kind in ("style", "script"):
            self.assertIn(f"{kind}-src 'nonce-{nonce.decode()}'", policy)
        self.assertNotIn(b"<script src=", html)
        self.assertNotIn(b'rel="stylesheet"', html)
        self.assertEqual(html.count(b'<script nonce="' + nonce + b'"'), 6)
        self.assertLess(
            html.index(b"function applyPalette("), html.index(b"function theme(")
        )
        self.assertIn(b"function refresh(", html)

    def test_static_allowlist(self):
        self.assertEqual(self.request("/")[0], 302)
        for name in server.ASSETS:
            self.assertEqual(self.request("/chat/" + name)[0], 200)
        for path in (
            "/chat/../server.py",
            "/chat/.git/config",
            "/api/mode",
            "/chat/README.md",
        ):
            self.assertEqual(self.request(path)[0], 404)

    def test_state(self):
        route = server.API + "state"
        self.assertEqual(self.request(route)[0], 403)
        header = {"X-SymHost": "chat-v1"}
        self.assertEqual(self.request(route, Host="outside.invalid", **header)[0], 403)
        with (
            patch.object(bridge, "threads", return_value={}),
            patch.object(bridge.providers, "collect") as collect,
        ):
            projects = unittest.mock.Mock(default="demo")
            projects.public.return_value = []
            collect.return_value = ({}, projects, False)
            status, payload = self.request(route, **header)
            self.assertEqual(status, 200)
            state = json.loads(payload)
            self.assertEqual(state["threads"], [])
            self.assertEqual(state["codexSoloPermission"], "full-access")

    def test_origin_and_token(self):
        h = {
            "Content-Type": "application/json",
            "X-SymHost": "chat-v1",
            "Origin": f"http://127.0.0.1:{self.http.server_port}",
        }
        self.assertEqual(self.request(server.API + "send", "{}", **h)[0], 403)
        h["X-Chat-Token"] = bridge.TOKEN
        self.assertEqual(self.request(server.API + "send", "{}", **h)[0], 400)
        h["Origin"] = "https://outside.invalid"
        self.assertEqual(self.request(server.API + "send", "{}", **h)[0], 403)

    def test_solo_steer_targets_running_turn_only(self):
        headers = {
            "Content-Type": "application/json",
            "X-SymHost": "chat-v1",
            "Origin": f"http://127.0.0.1:{self.http.server_port}",
            "X-Chat-Token": bridge.TOKEN,
        }
        sid = str(uuid.uuid4())
        job = dict(
            key=sid, state="running", request=str(uuid.uuid4()), steerKey="current"
        )
        data = dict(sid=sid, request=str(uuid.uuid4()), text="补充", steer="old")

        def accept(active, req, text, accepted, images):
            self.assertIs(active, job)
            self.assertEqual((req, text, images), (data["request"], "补充", [b"jpeg"]))
            accepted()
            done = threading.Event()
            done.set()
            return dict(ok=True, done=done)

        with (
            patch.dict(bridge.jobs, {sid: job}),
            patch.object(bridge, "threads") as discover,
            patch.object(uploads, "decode", return_value=[b"jpeg"]),
            patch.object(bridge.approvals, "steer", side_effect=accept) as steer,
        ):

            def send():
                return self.request(server.API + "send", json.dumps(data), **headers)

            self.assertEqual(send()[0], 409)
            data["steer"] = "current"
            job["approval"] = {"id": "waiting"}
            self.assertEqual(send()[0], 409)
            del job["approval"]
            code, body = send()
            self.assertEqual(code, 200)
            self.assertTrue(json.loads(body)["steered"])
            self.assertEqual(json.loads(body)["request"], job["request"])
            steer.assert_called_once()
            discover.assert_not_called()

    def test_desktop_consent(self):
        h = {
            "Content-Type": "application/json",
            "X-SymHost": "chat-v1",
            "Origin": f"http://127.0.0.1:{self.http.server_port}",
            "X-Chat-Token": bridge.TOKEN,
        }
        data = dict(
            shared=True, sid=str(uuid.uuid4()), request=str(uuid.uuid4()), text="demo"
        )
        with (
            patch.object(bridge, "threads", return_value={}),
            patch.object(bridge.providers, "collect", return_value=({}, None, False)),
            patch.object(desktop_queue, "add") as add,
        ):
            self.assertEqual(
                self.request(server.API + "send", json.dumps(data), **h)[0], 400
            )
            add.assert_not_called()


class PayloadTests(unittest.TestCase):
    def test_invalid_images(self):
        for items in (
            None,
            ["invalid"],
            ["a"] * 5,
            ["file:///tmp/test.png"],
            ["PHN2Zy8+"],
        ):
            with self.assertRaises(ValueError):
                uploads.decode(items)

    def test_receipt_waits_for_complete_record(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "fixture"
            request = str(uuid.uuid4())
            message = dict(
                type="event_msg",
                payload=dict(
                    type="item_completed",
                    item=dict(type="UserMessage", client_id=request),
                ),
            )
            path.write_text(json.dumps(message))
            self.assertEqual(desktop_queue.received(path, 0, request), (0, False))
            with path.open("a") as f:
                f.write("\n")
            self.assertFalse(desktop_queue.received(path, 0, "unrelated")[1])
            self.assertTrue(desktop_queue.received(path, 0, request)[1])

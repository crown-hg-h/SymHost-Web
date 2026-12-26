import json
import tempfile
import threading
import unittest
import uuid
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import bridge
import desktop_queue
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

    def request(self, path, body=None, **headers):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=4)
        try:
            conn.request("GET" if body is None else "POST", path, body, headers)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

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
            self.assertEqual(json.loads(payload)["threads"], [])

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

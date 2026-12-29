"""Local Codex app-server transport. One connection per web job or short query."""

import json
import os

SOCKET = os.getenv("FAMILY_CODEX_SOCKET")


class Connection:
    def __init__(self, timeout=None):
        from websockets.sync.client import unix_connect
        from websockets.exceptions import WebSocketException

        self.errors = (WebSocketException, OSError)
        self.turn = None
        try:
            self.ws = unix_connect(
                SOCKET,
                "ws://localhost/rpc",
                open_timeout=3,
                close_timeout=1,
                max_size=64 * 1024 * 1024,
            )
        except self.errors as exc:
            raise OSError("Codex socket unavailable") from exc
        self.stdout = self.messages(timeout)

    def messages(self, timeout):
        try:
            while True:
                yield self.ws.recv(timeout=timeout)
        except self.errors as exc:
            raise ConnectionError("Codex disconnected") from exc

    def send(self, message):
        try:
            self.ws.send(json.dumps(message, ensure_ascii=False))
        except self.errors as exc:
            raise BrokenPipeError from exc

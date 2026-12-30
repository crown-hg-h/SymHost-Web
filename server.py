"""Loopback HTTP entry point for we are family."""

import argparse
import os
import secrets
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

import bridge
import rooms

WEB = Path(__file__).resolve().parent / "web"
SCRIPTS = ("marked.js", "i18n.js", "settings.js", "format.js", "sidebar.js", "chat.js")
ASSETS = {
    "index.html": "text/html",
    "chat.css": "text/css",
    **dict.fromkeys(SCRIPTS, "application/javascript"),
}
API = "/api/codex-chat/"


def chat_page(nonce):
    # Send the complete UI over the authenticated connection that loaded the page.
    html = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "chat.css").read_text(encoding="utf-8")
    scripts = "\n".join(
        f'<script nonce="{nonce}">{(WEB / name).read_text(encoding="utf-8")}</script>'
        for name in SCRIPTS
    )
    html = html.replace("<!--styles-->", f'<style nonce="{nonce}">{css}</style>')
    return html.replace("<!--scripts-->", scripts).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    timeout = 35
    nonce = None

    def log_message(self, *args):
        # Avoid logging session identifiers, query strings or message content.
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        inline = (
            f"script-src 'nonce-{self.nonce}'; style-src 'nonce-{self.nonce}'; "
            if self.nonce
            else ""
        )
        self.send_header(
            "Content-Security-Policy",
            inline
            + "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        super().end_headers()

    def send_raw(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, mime):
        with path.open("rb") as source:
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + quote(path.name),
            )
            self.send_header("Content-Length", str(os.fstat(source.fileno()).st_size))
            self.end_headers()
            try:
                shutil.copyfileobj(source, self.wfile)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/chat"):
            self.send_response(302)
            self.send_header("Location", "/chat/")
            self.end_headers()
            return
        if path in (API + "state", API + "models", API + "quota"):
            return bridge.handle(self, False)
        if path.startswith("/chat/"):
            name = path[6:] or "index.html"
            if name == "index.html":
                self.nonce = secrets.token_urlsafe(18)
                return self.send_raw(
                    200, chat_page(self.nonce), "text/html; charset=utf-8"
                )
            if name in ASSETS:
                return self.send_raw(
                    200, (WEB / name).read_bytes(), ASSETS[name] + "; charset=utf-8"
                )
        self.send_error(404)

    def do_POST(self):
        if urlsplit(self.path).path not in (
            API + "send",
            API + "stop",
            API + "group",
            API + "approve",
        ):
            return self.send_error(404)
        if (
            self.headers.get("Transfer-Encoding")
            or len(self.headers.get_all("Content-Length", [])) != 1
        ):
            return self.send_error(400)
        return bridge.handle(self, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8890)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be in 1..65535")
    os.umask(0o077)
    bridge.chatdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    rooms.upgrade()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(
            f"伐木累 · we are family  http://127.0.0.1:{server.server_port}/chat/",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

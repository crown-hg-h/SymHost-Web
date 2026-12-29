"""Accept only small, inline JPEGs. Client paths and filenames are never used."""

import base64
import contextlib
import json
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

MAX_BODY = 5_100_000
MAX_IMAGE = 920_000
MAX_COUNT = 4


def dimensions(b):
    if b[:2] != b"\xff\xd8" or b[-2:] != b"\xff\xd9":
        return False
    i = 2
    while i + 10 < len(b) and b[i] == 255:
        marker = b[i + 1]
        length = int.from_bytes(b[i + 2 : i + 4], "big")
        if length < 2 or i + 2 + length > len(b):
            return False
        if marker in (192, 194):
            h, w = struct.unpack_from(">HH", b, i + 5)
            return 0 < h <= 1600 and 0 < w <= 1600
        if marker not in (*range(224, 240), 254, 219, 196, 221):
            return False
        i += 2 + length
    return False


def decode(items):
    if not isinstance(items, list) or len(items) > MAX_COUNT:
        raise ValueError
    out = []
    for item in items:
        if not isinstance(item, str) or len(item) > 1_230_000:
            raise ValueError
        data = base64.b64decode(item, validate=True)
        if len(data) > MAX_IMAGE or not dimensions(data):
            raise ValueError
        try:
            data = subprocess.run(
                [
                    shutil.which("jpegtran") or "/opt/homebrew/bin/jpegtran",
                    "-strict",
                    "-copy",
                    "none",
                    "-maxscans",
                    "16",
                    "-maxmemory",
                    "32m",
                ],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=4,
                check=True,
            ).stdout
        except (OSError, subprocess.SubprocessError) as ex:
            raise ValueError from ex
        if not dimensions(data) or len(data) > 1_200_000:
            raise ValueError
        out.append(data)
    return out


@contextlib.contextmanager
def files(images, provider):
    if not images or provider == "claude":
        yield []
        return
    parent = None
    if provider == "agy":
        parent = Path.home() / "Library/Application Support/SymHost/gate/chat-uploads"
        parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="symhost-img-", dir=parent) as folder:
        paths = []
        for i, data in enumerate(images):
            path = Path(folder) / f"photo-{i + 1}.jpg"
            path.write_bytes(data)
            paths.append(str(path))
        yield paths


def codex_input(text, images):
    blocks = [{"type": "text", "text": text}]
    for image in images:
        blocks.append(
            {
                "type": "image",
                "url": "data:image/jpeg;base64,"
                + base64.b64encode(image).decode("ascii"),
            }
        )
    return blocks


def claude_input(images, text):
    blocks = [
        dict(
            type="image",
            source=dict(
                type="base64",
                media_type="image/jpeg",
                data=base64.b64encode(b).decode("ascii"),
            ),
        )
        for b in images
    ]
    blocks.append(dict(type="text", text=text))
    return (
        json.dumps(dict(type="user", message=dict(role="user", content=blocks))) + "\n"
    )


# Only inline images on user messages. Never resolve paths or remote URLs supplied by a client.
def embedded(content):
    if not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict):
            continue
        data = block.get("image_url", "") if block.get("type") == "input_image" else ""
        if block.get("type") == "image":
            src = block.get("source")
            if not isinstance(src, dict) or src.get("type") != "base64":
                continue
            data = (
                "data:"
                + str(src.get("media_type", ""))
                + ";base64,"
                + str(src.get("data", ""))
            )
        if (
            isinstance(data, str)
            and len(data) < 12_000_000
            and data.startswith(
                (
                    "data:image/png;base64,iVBOR",
                    "data:image/jpeg;base64,/9j/",
                    "data:image/webp;base64,UklGR",
                    "data:image/gif;base64,R0lG",
                )
            )
        ):
            yield data


def ag_images(sid, items):
    import re

    base = Path.home() / "Library/Application Support/SymHost/gate/img-cache"
    for item in items or []:
        if not isinstance(item, dict):
            continue
        path = Path(str(item.get("path", "")))
        if path.parent != base or not re.fullmatch(
            "inline_" + re.escape(sid[:8]) + r"_\d+_\d+\.(png|jpg)", path.name
        ):
            continue
        try:
            if path.is_symlink() or path.stat().st_size > 8_000_000:
                continue
            b = path.read_bytes()
        except OSError:
            continue
        mime = (
            "png"
            if b.startswith(bytes.fromhex("89504e470d0a1a0a"))
            else "jpeg"
            if b.startswith(bytes.fromhex("ffd8ff"))
            else ""
        )
        if mime:
            yield (
                "data:image/" + mime + ";base64," + base64.b64encode(b).decode("ascii")
            )


def key(data):
    import hashlib

    return hashlib.sha256(data.encode()).hexdigest()


def refs(items):
    return [key(x) for x in items][:12]


def lookup(path, provider, sid, ident):
    # Re-read only a selected conversation. Photos are not copied into a permanent web cache.
    import providers

    if provider == "agy":
        obj = providers.gateway("conversation?id=" + sid[4:])["conversation"]
        for m in obj.get("turns", []):
            if m.get("role") == "user":
                for data in ag_images(sid[4:], m.get("images")):
                    if key(data) == ident:
                        return data
    else:
        for rec in providers.lines(path):
            if provider == "codex":
                if rec.get("type") != "response_item":
                    continue
                message = rec.get("payload")
            else:
                if (
                    rec.get("type") != "user"
                    or rec.get("isSidechain")
                    or rec.get("isMeta")
                ):
                    continue
                message = rec.get("message")
            if not isinstance(message, dict) or message.get("role") != "user":
                continue
            for data in embedded(message.get("content")):
                if key(data) == ident:
                    return data

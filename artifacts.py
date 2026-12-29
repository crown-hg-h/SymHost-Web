"""Serve Markdown attachments from assistant replies in the selected project."""

import re
from pathlib import Path
from urllib.parse import unquote

IMAGES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
DOCUMENTS = {
    ".zip",
    ".pdf",
    ".xlsx",
    ".xls",
    ".csv",
    ".docx",
    ".doc",
    ".pptx",
    ".ppt",
    ".txt",
    ".md",
    ".json",
    ".html",
    ".svg",
    ".tar",
    ".gz",
    ".7z",
}
DESTINATION = re.compile(
    r"\]\(\s*(?:<([^>\n]+)>|((?:[^\s()<>]|\([^()\n]*\))+))(?:\s+\"[^\"\n]*\")?\s*\)"
)


def attachments(messages, root):
    if not root:
        return {}
    root = Path(root).resolve()
    files = {}
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for match in DESTINATION.finditer(msg["text"]):
            href = unquote(match[1] or match[2])
            if href in files or href.startswith("//") or re.match(r"^[\w+.-]+:", href):
                continue
            try:
                path = (root / href).resolve()
                suffix = path.suffix.lower()
                if suffix not in IMAGES and suffix not in DOCUMENTS:
                    continue
                if any(part.startswith(".") for part in path.relative_to(root).parts):
                    continue
                if path.is_file():
                    files[href] = path
            except (ValueError, OSError, RuntimeError):
                continue
    return files

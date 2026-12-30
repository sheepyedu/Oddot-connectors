"""Display text and bounded, on-device extraction for Feishu messages."""

import io
import json
import re
import subprocess
import tempfile
import threading
import time
import zipfile
import zlib
from http.client import HTTPException
from pathlib import Path
from xml.etree import ElementTree

from .. import media
from .query import redact
from .transport import MAX_RESOURCE, SYNC_AUTH_ERRORS, Problem

LABEL = {
    "audio": "语音",
    "image": "图片",
    "media": "视频",
    "video": "视频",
    "file": "附件",
    "folder": "文件夹",
    "interactive": "卡片",
    "merge_forward": "合并转发",
}
VISIBLE = (
    "header",
    "title",
    "subtitle",
    "body",
    "elements",
    "columns",
    "fields",
    "text",
    "content",
    "alt",
    "summary",
    "description",
    "i18n_elements",
    "i18n_content",
    "zh_cn",
    "en_us",
    "zh_CN",
    "en_US",
)
TEXT_FILES = {".txt", ".md", ".csv", ".tsv", ".log", ".srt", ".vtt"}
OFFICE = {
    ".docx": r"word/document\.xml",
    ".pptx": r"ppt/slides/slide\d+\.xml",
    ".xlsx": r"xl/(?:sharedStrings|worksheets/sheet\d+)\.xml",
}
NATIVE = Path(__file__).with_name("feishu-media")
MAX_TEXT = 16_000


def visible(value, depth=0):
    """Only visible card/post fields. Never index button payloads, keys or raw JSON."""
    if depth > 12:
        return ""
    if isinstance(value, str):
        return value[:MAX_TEXT]
    if isinstance(value, list):
        return "\n".join(filter(None, (visible(v, depth + 1) for v in value[:256])))[
            :MAX_TEXT
        ]
    if not isinstance(value, dict):
        return ""
    if value.get("tag") == "at":
        return "@" + str(value.get("user_name") or value.get("user_id") or "")
    if value.get("tag") in ("img", "media", "emotion"):
        return "[" + value["tag"] + "]"
    if value.get("tag") == "a" and isinstance(value.get("href"), str):
        return visible(value.get("text"), depth + 1) + " " + value["href"]
    return "\n".join(
        filter(None, (visible(value[k], depth + 1) for k in VISIBLE if k in value))
    )[:MAX_TEXT]


def decode(message):
    envelope = message.get("body")
    raw = envelope.get("content", "") if isinstance(envelope, dict) else ""
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (ValueError, RecursionError):
            return raw if message["msg_type"] == "text" else {}
    return raw


def body(message):
    if message.get("deleted"):
        return ""
    kind = message["msg_type"]
    data = decode(message)
    if (
        kind == "post"
        and isinstance(data, dict)
        and isinstance(data.get("content"), list)
    ):
        # Post rows are paragraphs of inline fragments, unlike card elements.
        lines = [visible(data.get("title"))]
        for row in data["content"]:
            if isinstance(row, list):
                lines.append("".join(visible(element) for element in row))
            else:
                lines.append(visible(row))
        text = "\n".join(filter(None, lines))
    elif kind in LABEL and kind != "interactive":
        fields = data if isinstance(data, dict) else {}
        parts = [
            visible(fields.get(k))
            for k in (
                "file_name",
                "title",
                "caption",
                "description",
                "summary",
                "text",
                "transcript",
                "transcription",
                "ocr_text",
                "alt",
            )
        ]
        for key, unit in (("duration", "ms"), ("file_size", "B")):
            value = str(fields.get(key, ""))
            if re.fullmatch(r"\d{1,12}", value):
                parts.append(value + " " + unit)
        text = " ".join(dict.fromkeys(filter(None, parts)))
    else:
        text = visible(data)
    if kind in LABEL:
        text = ("[" + LABEL[kind] + "] " + text).rstrip()
    for a in sorted(
        message.get("mentions") or [], key=lambda a: -len(a.get("key", ""))
    ):
        if a.get("key") and a.get("name"):
            text = text.replace(a["key"], "@" + a["name"])
    return redact(text or "[" + kind + "]")[:MAX_TEXT]


def office_text(raw, suffix):
    """Read only selected text nodes. No unpacking, relationships or external files."""
    chunks = []
    remaining = 2 << 20
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.filelist) > 2000:
            return ""
        for info in archive.filelist:
            if not re.fullmatch(OFFICE[suffix], info.filename):
                continue
            if info.file_size > remaining:
                break
            with archive.open(info) as f:
                data = f.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0 or b"<!DOCTYPE" in data or b"\0" in data:
                return ""
            for node in ElementTree.fromstring(data).iter():
                if node.tag.rsplit("}", 1)[-1] == "t" and node.text:
                    chunks.append(node.text)
    return "\n".join(chunks)[:MAX_TEXT]


def extract(raw, kind, suffix, *, capabilities=None):
    if not raw or len(raw) > MAX_RESOURCE:
        return ""
    if kind == "file" and suffix in TEXT_FILES:
        text = raw[: MAX_TEXT * 4].decode("utf-8-sig", "replace")
        return text[:MAX_TEXT] if "\0" not in text else ""
    if kind == "file" and suffix in OFFICE:
        return office_text(raw, suffix)
    if not NATIVE.is_file() or NATIVE.is_symlink():
        return ""
    # AVFoundation needs an extension. Derive it from magic bytes, never the
    # provider's filename, MIME type, path or URL.
    ext = {b"OggS": ".ogg", b"RIFF": ".wav", b"fLaC": ".flac", b"caff": ".caf"}.get(
        raw[:4], ""
    )
    if raw.startswith(b"ID3"):
        ext = ".mp3"
    if raw[4:8] == b"ftyp":
        ext = ".m4a" if kind == "audio" else ".mp4"
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ("input" + ext)
        path.write_bytes(raw)
        result = subprocess.run(
            [str(NATIVE), kind, str(path)],
            cwd=directory,
            env={"PATH":"/usr/bin:/bin", "ODDOT_FRAME_OCR":"1" if "ocr" in (capabilities or ()) else "0"},
            timeout=20,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return result.stdout.decode("utf-8")[:MAX_TEXT].strip()


class Enrichment:
    """One budget shared across all chat workers, including the thread poll."""

    def __init__(self, transport):
        self.resource = getattr(transport, "resource", None)
        self.lock = threading.Lock()
        self.capabilities = media.installed()
        self.remaining = 24
        self.deadline = time.monotonic() + 75

    def render(self, message, db=None):
        base = body(message)
        kind = message["msg_type"]
        if (
            not base
            or message.get("deleted")
            or media.KINDS.get(kind) not in self.capabilities
            or not self.resource
            or kind not in ("audio", "image", "video", "media", "file")
        ):
            return base
        data = decode(message)
        if not isinstance(data, dict):
            return base
        suffix = Path(str(data.get("file_name") or "")).suffix.lower()
        if kind == "file" and suffix not in TEXT_FILES | OFFICE.keys() | {".pdf"}:
            return base
        key = data.get("image_key" if kind == "image" else "file_key")
        size = str(data.get("file_size") or 0)
        if not key or not re.fullmatch(r"\d{1,12}", size) or int(size) > MAX_RESOURCE:
            return base
        mid = message["message_id"]
        prefix = base + "\n[本机提取] "
        if db is not None:
            row = db.execute(
                "SELECT text,deleted,updated FROM messages WHERE id=? AND chat=?",
                (mid, message["chat_id"]),
            ).fetchone()
            revision = int(message.get("update_time") or message["create_time"])
            if row and (row[1] or row[2] > revision):
                return base
            if row and row[2] == revision and row[0].startswith(prefix):
                return row[0]
        def mark(status, delay=0):
            if db is None:
                return
            if status == "ok":
                db.execute("DELETE FROM media_pending WHERE id=?", (mid,))
            else:
                db.execute("INSERT OR REPLACE INTO media_pending VALUES(?,?,?,?,?)",
                           (mid, message["chat_id"], revision, status, int(time.time()) + delay))
        if db is not None:
            waiting = db.execute("SELECT status,retry_at FROM media_pending WHERE id=? AND rev=?",
                                 (mid,revision)).fetchone()
            if waiting and (waiting[0] in ("denied", "empty") or waiting[1] > time.time()):
                return base
        with self.lock:
            if not self.remaining or time.monotonic() >= self.deadline:
                mark("deferred")
                return base
            self.remaining -= 1
        try:
            raw = self.resource(mid, key, "image" if kind == "image" else "file")
            text = extract(raw, kind, suffix, capabilities=self.capabilities)
            if kind in ("media", "video") and "transcribe" in self.capabilities:
                words = extract(raw, "audio", suffix, capabilities=self.capabilities)
                text = "\n".join(filter(None, (text, words)))
        except Problem as error:
            if str(error) in SYNC_AUTH_ERRORS:
                raise
            if str(error) in ("http_403","http_404","permission_denied","response_size","forbidden"):
                mark("denied")
            else:
                mark("retry",3600)
            return base
        except (
            OSError,
            ValueError,
            HTTPException,
            subprocess.SubprocessError,
            zipfile.BadZipFile,
            zlib.error,
            RuntimeError,
            ElementTree.ParseError,
        ):
            mark("retry",3600)
            return base
        mark("ok" if text else "empty")
        return prefix + redact(text) if text else base

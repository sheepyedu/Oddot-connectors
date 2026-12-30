"""Bounded, offline WeChat media reads. Never interpret a message as a host path."""

import hashlib
import io
import os
import re
import selectors
import sqlite3
import stat
import subprocess
import time
import wave
from . import media as shared
from pathlib import Path

MIB = 1024 * 1024
MAX_MEDIA = 16 * MIB
EXTENSIONS = {
    "图片": ("png", "jpg", "jpeg", "webp", "heic"),
    "语音": ("silk", "amr", "wav", "m4a", "mp3", "ogg", "aac"),
    "视频": ("mp4", "mov", "m4v", "webm"),
    "文件": ("txt", "md", "csv", "srt", "vtt"),
}


def regular(path, limit):
    """Pin each component before opening the next, including directories."""
    path = Path(os.path.abspath(path))
    parts = list(path.parts[1:])
    if os.uname().sysname == "Darwin" and parts and parts[0] in ("var", "tmp"):
        parts.insert(0, "private")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open("/", flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(parts):
            new = os.open(
                part, flags | (os.O_DIRECTORY if i + 1 < len(parts) else 0), dir_fd=fd
            )
            os.close(fd)
            fd = new
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("size")
        with os.fdopen(fd, "rb", closefd=False) as source:
            data = source.read(limit + 1)
        if len(data) > limit:
            raise ValueError("size")
        return data
    finally:
        os.close(fd)


def _tool(name):
    # Fixed local tools only. No PATH search, shell, config or code from an export.
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        path = Path(prefix) / name
        try:
            info = path.stat()
            if (
                stat.S_ISREG(info.st_mode)
                and info.st_uid in (0, os.getuid())
                and not info.st_mode & 0o022
                and os.access(path, os.X_OK)
            ):
                return str(path)
        except OSError:
            continue
    return None


def _run(command, data, deadline, cap=32768):
    """Bound both directions even for malformed streams or a stuck decoder."""
    if not command[0] or time.monotonic() >= deadline:
        return b""
    with (
        subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd="/",
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            close_fds=True,
        ) as proc,
        selectors.DefaultSelector() as sel,
    ):
        try:
            out = bytearray()
            src = memoryview(data)
            for stream, event in (
                (proc.stdin, selectors.EVENT_WRITE),
                (proc.stdout, selectors.EVENT_READ),
            ):
                os.set_blocking(stream.fileno(), False)
                sel.register(stream, event)
            while time.monotonic() < deadline:
                for key, event in sel.select(max(0, deadline - time.monotonic())):
                    if event == selectors.EVENT_WRITE:
                        try:
                            src = src[os.write(key.fd, src[:16384]) :]
                        except BrokenPipeError:
                            src = src[:0]
                        if not src:
                            sel.unregister(proc.stdin)
                            proc.stdin.close()
                    else:
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            status = proc.wait(
                                timeout=max(0, deadline - time.monotonic())
                            )
                            return bytes(out) if status == 0 else b""
                        out.extend(chunk)
                        if len(out) > cap:
                            return b""
            return b""
        except (OSError, subprocess.TimeoutExpired):
            return b""
        finally:
            if proc.poll() is None:
                proc.kill()


def _format(data):
    for magic, fmt in (
        (b"\x89PNG\r\n\x1a\n", "png_pipe"),
        (b"\xff\xd8\xff", "jpeg_pipe"),
        (b"#!AMR", "amr"),
        (b"OggS", "ogg"),
        (b"ID3", "mp3"),
        (b"\x1aE\xdf\xa3", "matroska"),
    ):
        if data.startswith(magic):
            return fmt
    if data[4:8] == b"ftyp":
        return "mov"
    if data.startswith(b"RIFF"):
        return {b"WAVE": "wav", b"WEBP": "webp_pipe"}.get(data[8:12])
    if len(data) > 1 and data[0] == 255 and data[1] & 224 == 224:
        return "aac" if data[1] & 6 == 0 else "mp3"
    return None


# Constant code. Vision receives bytes via stdin and returns text via stdout.
# ImageIO downsamples before recognition, including for HEIC files.
_VISION = """
ObjC.import("Vision")
ObjC.import("ImageIO")
function run() {
    const input = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile
    const source = $.CGImageSourceCreateWithData(input, null)
    const options = $.NSMutableDictionary.alloc.init
    options.setObjectForKey($(true), $.kCGImageSourceCreateThumbnailFromImageAlways)
    options.setObjectForKey($(true), $.kCGImageSourceCreateThumbnailWithTransform)
    options.setObjectForKey($(1600), $.kCGImageSourceThumbnailMaxPixelSize)
    const image = $.CGImageSourceCreateThumbnailAtIndex(source, 0, options)
    const request = $.VNRecognizeTextRequest.alloc.init
    request.recognitionLanguages = $(["zh-Hans", "en-US"])
    const handler = $.VNImageRequestHandler.alloc.initWithCGImageOptions(image, $({}))
    if (!handler.performRequestsError($([request]), null)) return ""
    const lines = []
    for (let i = 0; i < Math.min(request.results.count, 64); i++) {
        const candidates = request.results.objectAtIndex(i).topCandidates(1)
        if (candidates.count) lines.push(ObjC.unwrap(candidates.firstObject.string))
    }
    return lines.join(" ")
}
"""


def _ocr(data, deadline):
    if os.uname().sysname == "Darwin":
        text = _run(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", _VISION], data, deadline
        )
        if text.strip():
            return text
    ocr = _tool("tesseract")
    if ocr:
        for lang in ("chi_sim+eng", "eng"):
            text = _run([ocr, "stdin", "stdout", "-l", lang], data, deadline)
            if text.strip():
                return text
    return b""


def _decode(kind, data, deadline):
    """Limit video to two representative frames and the first minute of audio."""
    fmt = _format(data)
    if kind == "语音" and data.startswith((b"#!SILK_V3", b"\x02#!SILK_V3")):
        yield "SILK"
        data = _run(
            [_tool("silk_v3_decoder"), "/dev/stdin", "/dev/stdout", "-Fs_API", "24000"],
            data,
            deadline,
            3 * MIB,
        )
        if not data:
            return
        fmt = "s16le"
    if not fmt:
        return
    if fmt == "wav":
        with wave.open(io.BytesIO(data)) as audio:
            yield f"{audio.getnframes() / audio.getframerate():g} 秒"
    if kind == "图片":
        if fmt in ("png_pipe", "jpeg_pipe", "webp_pipe", "mov"):
            words = _ocr(data, deadline)
            if words.strip():
                yield "图片文字 " + words.decode("utf-8", "ignore").strip()
        return
    ffmpeg = _tool("ffmpeg")
    if not ffmpeg:
        return
    # Force the demuxer and restrict nested resources to the input pipe.
    base = [
        ffmpeg,
        "-nostdin",
        "-loglevel",
        "error",
        "-max_alloc",
        "67108864",
        "-threads",
        "1",
        "-protocol_whitelist",
        "pipe",
        "-f",
        fmt,
    ]
    if fmt == "s16le":
        base += ["-ar", "24000", "-ac", "1"]
    base += ["-i", "pipe:0", "-t", "60", "-threads", "1"]
    if kind == "视频" and (os.uname().sysname == "Darwin" or _tool("tesseract")):
        for second in (0, 5):
            frame = _run(
                base
                + [
                    "-ss",
                    str(second),
                    "-frames:v",
                    "1",
                    "-an",
                    "-vf",
                    "scale=1600:1600:force_original_aspect_ratio=decrease",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "pipe:1",
                ],
                data,
                deadline,
                10 * MIB,
            )
            if frame:
                words = _ocr(frame, deadline)
                if words.strip():
                    yield "画面文字 " + words.decode("utf-8", "ignore").strip()
    if kind in ("语音", "视频"):
        model = Path.home() / ".local/share/oddot-wechat-bridge/ggml-base.bin"
        if not _tool("whisper-cli") or model.resolve() != model or not model.is_file():
            return
        audio = _run(
            base + ["-vn", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"],
            data,
            deadline,
            2 * MIB,
        )
        if audio:
            words = _run(
                [
                    _tool("whisper-cli"),
                    "-m",
                    str(model),
                    "-l",
                    "auto",
                    "-nt",
                    "-np",
                    "-f",
                    "-",
                ],
                audio,
                deadline,
            )
            if words.strip():
                yield "转写 " + words.decode("utf-8", "ignore").strip()


def _snapshot_voice(base, ref):
    # Only an already exported plaintext shard. A server ID alone is not a scope.
    path = base / "message" / ref["shard"].replace("message_", "media_")
    if not ref["server"] or path.resolve() != path or not path.is_file():
        return None
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.2)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        expiry = time.monotonic() + 0.25
        db.set_progress_handler(lambda: time.monotonic() > expiry, 1000)
        rows = db.execute(
            """SELECT v.voice_data FROM VoiceInfo v JOIN Name2Id n ON n.rowid=v.chat_name_id
               WHERE n.user_name=? AND v.svr_id=? AND v.local_id=? AND v.create_time=?
               AND typeof(v.voice_data)='blob' AND length(v.voice_data) BETWEEN 1 AND ? LIMIT 2""",
            (ref["peer"], ref["server"], ref["local"], ref["time"], MAX_MEDIA),
        ).fetchall()
        return rows[0][0] if len(rows) == 1 else None
    finally:
        db.close()


def snapshot_data(kind, ref):
    # Construct names from trusted SQLite row metadata, never from message text.
    if not re.fullmatch(r"Msg_[a-f0-9]{32}", ref["table"]) or not re.fullmatch(
        r"message_[0-9]+\.db", ref["shard"]
    ):
        return None
    base = Path(ref["base"])
    stem = str(ref["server"]) if ref["server"] else f"{ref['shard']}-{ref['local']}"
    for ext in EXTENSIONS[kind]:
        try:
            return regular(
                base / "media" / ref["table"] / (stem + "." + ext), MAX_MEDIA
            )
        except FileNotFoundError:
            continue
    if kind == "语音":
        return _snapshot_voice(base, ref)
    return None


class Media:
    def __init__(self, load=None, seconds=30):
        self.capabilities = shared.installed()
        self.load = load
        self.until = time.monotonic() + seconds
        self.remaining = 64 * MIB
        self.cache = {}

    def extract(self, kind, path, ref=None):
        if (
            kind not in EXTENSIONS
            or shared.KINDS.get(kind) not in self.capabilities
            or time.monotonic() >= self.until
            or self.remaining <= 0
        ):
            return []
        try:
            if ref:
                data = snapshot_data(kind, ref)
            elif (
                self.load
                and path
                and path.lower().endswith(tuple("." + ext for ext in EXTENSIONS[kind]))
            ):
                data = self.load(path)
            else:
                return []
            if not data or len(data) > min(MAX_MEDIA, self.remaining):
                return []
            self.remaining -= len(data)
            key = (kind, hashlib.sha256(data).digest())
            if key not in self.cache:
                from .feishu.content import NATIVE
                if NATIVE.is_file() and kind != "文件" and not data.startswith((b"#!SILK_V3", b"\x02#!SILK_V3")):
                    operation = shared.KINDS[kind]
                    value = shared.process({"protocol":shared.PROTOCOL, "request_id":"wechat",
                        "operation":operation, "input":{"handle":"attachment"}},
                        assets={"attachment":data}, enabled=self.capabilities)
                    parts = [part["text"] for part in value["segments"]]
                    if kind == "视频" and "transcribe" in self.capabilities:
                        speech = shared.process({"protocol":shared.PROTOCOL, "request_id":"wechat-audio",
                            "operation":"transcribe","input":{"handle":"attachment"}},
                            assets={"attachment":data},enabled=self.capabilities)
                        parts += [part["text"] for part in speech["segments"]]
                elif kind == "文件":
                    parts = (
                        [data[:8192].decode("utf-8-sig")]
                        if b"\0" not in data[:8192]
                        else []
                    )
                else:
                    parts = list(
                        _decode(kind, data, min(self.until, time.monotonic() + 10))
                    )
                self.cache[key] = parts
            return self.cache[key]
        except (
            OSError,
            ValueError,
            EOFError,
            wave.Error,
            sqlite3.Error,
            ZeroDivisionError,
        ):
            return []

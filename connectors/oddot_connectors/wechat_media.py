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
from contextlib import contextmanager
from pathlib import Path

from . import media as shared

MIB = 1024 * 1024
MAX_MEDIA = 16 * MIB
EXTENSIONS = {
    "图片": ("png", "jpg", "jpeg", "webp", "heic"),
    "语音": ("silk", "amr", "wav", "m4a", "mp3", "ogg", "aac"),
    "视频": ("mp4", "mov", "m4v", "webm"),
    "文件": ("txt", "md", "csv", "srt", "vtt", "pdf", "docx", "xlsx", "pptx"),
}
LABELS = {"image": "图片", "video": "视频", "audio": "语音", "file": "文件"}
MEDIA_DIRS = ("media", "images", "image", "voice", "audio", "video", "files", "assets")
TRANSCRIPTS = (".json", ".jsonl", ".ndjson", ".csv", ".txt")


@contextmanager
def _opened(path, *, directory=False):
    """Pin each component before opening the next, including directories."""
    if ".." in Path(path).parts:
        raise ValueError("unsafe_path")
    path = Path(os.path.abspath(path))
    parts = list(path.parts[1:])
    if os.uname().sysname == "Darwin" and parts and parts[0] in ("var", "tmp"):
        parts.insert(0, "private")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open("/", flags | os.O_DIRECTORY)
    try:
        for i, part in enumerate(parts):
            new = os.open(
                part, flags | (os.O_DIRECTORY if directory or i + 1 < len(parts) else 0), dir_fd=fd
            )
            os.close(fd)
            fd = new
        yield fd
    finally:
        os.close(fd)


def export_files(path):
    """Only root-level transcripts. Sibling media directories are never scanned."""
    path = Path(path).expanduser().absolute()
    if not path.is_dir():
        return [path]
    with _opened(path, directory=True) as fd:
        files = []
        for name in sorted(os.listdir(fd)):
            if name.startswith(".") or Path(name).suffix.lower() not in TRANSCRIPTS:
                continue
            if stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                files.append(path / name)
            if len(files) > 200:
                raise ValueError("too_many_files")
    if not files:
        raise ValueError("missing_transcript")
    return files


def _metadata(fd, limit):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise ValueError("size")
    return {"mtime": info.st_mtime_ns, "size": info.st_size}


def regular(path, limit, *, expected=None):
    with _opened(path) as fd:
        meta = _metadata(fd, limit)
        if expected and any(k in expected and expected[k] != v for k, v in meta.items()):
            raise PermissionError("changed_file")
        with os.fdopen(fd, "rb", closefd=False) as source:
            data = source.read(limit + 1)
        if len(data) > limit or (expected and meta != _metadata(fd, limit)):
            raise ValueError("size")
        return data


def candidates(name):
    if (not isinstance(name, str) or not name or len(name) > 1024
            or any(c in name for c in ("\0", "\n", "\r", ":"))):
        return
    path = Path(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.name or len(path.parts) > 16:
        return
    yield str(path)
    if len(path.parts) == 1:
        for folder in MEDIA_DIRS:
            yield f"{folder}/{path}"


class DirectoryMediaLoader:
    """Resolve a relative reference without decoding or reading the attachment."""

    def __init__(self, root):
        self.root = Path(root).expanduser().absolute()

    def locator(self, name, *, siblings=True):
        for index, relative in enumerate(candidates(name)):
            if index and not siblings:
                break
            path = self.root / relative
            try:
                with _opened(path) as fd:
                    meta = _metadata(fd, MAX_MEDIA)
                    if meta["size"]:
                        return {"kind": "local_file", "path": str(path), "root": str(self.root), **meta}
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                break
        return None

    def __contains__(self, name):
        # Most lines in a native TXT transcript are ordinary text. Do not probe
        # the filesystem for each one or interpret arbitrary filenames as media.
        ext = Path(name).suffix.lower()[1:]
        return any(ext in suffixes for suffixes in EXTENSIONS.values()) and self.locator(name) is not None

    def load(self, name):
        loc = self.locator(name)
        if loc:
            return regular(loc["path"], MAX_MEDIA, expected=loc)
        return None

    __call__ = load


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


def _decode(kind, data, deadline, *, packs=None):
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
    if (kind == "视频" and (packs is None or "ocr" in packs)
            and (os.uname().sysname == "Darwin" or _tool("tesseract"))):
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
    if kind in ("语音", "视频") and (packs is None or "transcribe" in packs):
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


def snapshot_message(ref, pack):
    """Revalidate the scoped message and read bounded metadata only at drain time."""
    table, shard, peer = ref["table"], ref["shard"], ref["peer"]
    if (not isinstance(peer, str) or not peer or len(peer) > 512
            or table != "Msg_" + hashlib.md5(peer.encode(), usedforsecurity=False).hexdigest()
            or not re.fullmatch(r"message_[0-9]+\.db", shard)
            or not all(type(ref.get(k)) is int for k in ("server", "local", "time"))):
        raise PermissionError
    path = Path(ref["base"]) / "message" / shard
    if not path.is_absolute() or path.resolve() != path or not path.is_file():
        raise PermissionError
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.25)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        deadline = time.monotonic() + 1
        db.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        columns = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        if not {"local_type", "local_id", "server_id", "create_time"} <= columns:
            raise PermissionError
        bounded = [
            f"CASE WHEN length(CAST({field} AS BLOB)) BETWEEN 1 AND {limit} THEN CAST({field} AS BLOB) END"
            if field in columns else "NULL"
            for field, limit in (("message_content", 256 * 1024), ("compress_content", 256 * 1024),
                                 ("packed_info_data", 64 * 1024))
        ]
        rows = db.execute(
            f"""SELECT local_type,{','.join(bounded)} FROM {table}
                WHERE local_id=? AND coalesce(server_id,0)=? AND create_time=? LIMIT 2""",
            (ref["local"], ref["server"], ref["time"]),
        ).fetchall()
    finally:
        db.close()
    if len(rows) != 1:
        raise PermissionError
    local_type, content, compressed, packed = rows[0]
    code = local_type & 0xffffffff
    if code not in {"ocr": (3,), "frames": (43, 62), "transcribe": (34,), "document": (49,)}[pack]:
        raise PermissionError
    if "local_type" in ref and (ref["local_type"] & 0xffffffff) != code:
        raise PermissionError
    return code, content, compressed, packed


def snapshot_recognition(ref, pack):
    """Use only embedded recognition fields. Never treat arbitrary message text as a path."""
    from .wechat_content import _protobuf_bytes, _xml, clean

    code, content, compressed, packed = snapshot_message(ref, pack)
    if code == 34 and packed:
        try:
            transcript = _protobuf_bytes(_protobuf_bytes(packed, 5), 2).decode("utf-8")
            if transcript.strip():
                return clean(transcript)
        except (ValueError, IndexError):
            pass
    if code == 49:
        return ""
    for raw in (compressed, content):
        if not raw:
            continue
        if raw.startswith(b"\x28\xb5\x2f\xfd"):
            raw = _run([_tool("zstd"), "-dcq"], raw, time.monotonic() + 1, 256 * 1024)
        try:
            xml = _xml(re.sub(r"^[^:\s]{1,128}:\r?\n(?=<)", "", raw.decode("utf-8"), count=1))
        except UnicodeDecodeError:
            continue
        if xml is not None:
            for node in xml.iter():
                for field in ("transcript", "transtext", "voicetrans", "voicetext") if code == 34 else ("ocr", "ocr_text"):
                    if value := node.get(field) or node.findtext(field):
                        return clean(value)
    return ""


def snapshot_file(kind, ref):
    # Construct names from trusted SQLite row metadata, never from message text.
    if not re.fullmatch(r"Msg_[a-f0-9]{32}", ref["table"]) or not re.fullmatch(
        r"message_[0-9]+\.db", ref["shard"]
    ):
        return None, ""
    if not all(type(ref.get(key)) is int for key in ("server", "local", "time")):
        return None, ""
    base = Path(ref["base"])
    stem = str(ref["server"]) if ref["server"] else f"{ref['shard']}-{ref['local']}"
    for ext in EXTENSIONS[kind]:
        try:
            path = base / "media" / ref["table"] / (stem + "." + ext)
            return regular(path, MAX_MEDIA), path.name
        except FileNotFoundError:
            continue
    if kind == "语音":
        return _snapshot_voice(base, ref), ""
    return None, ""


def snapshot_data(kind, ref):
    return snapshot_file(kind, ref)[0]


class QueuedMedia:
    """Buffer export jobs until validation, and never project extracted text into an event."""

    def __init__(self, source, loader=None, *, transient=False):
        self.source = source
        self.loader = loader
        self.transient = transient
        self.candidates = {}
        self.capabilities = shared.available_packs(source)
        self.db = None

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def __bool__(self):
        return bool(self.capabilities)

    def publish(self, rows):
        from importlib.util import find_spec
        # The isolated archive probe can ship with only the text projection.
        if find_spec("oddot_connectors.media_queue") is None:
            return
        from . import media_queue
        accepted = {row[0] for row in rows}
        jobs = (job for key, group in self.candidates.items() if key in accepted for job in group)
        media_queue.reconcile(
            self.source, jobs,
            retain=lambda ref, pack, scope: pack not in self.capabilities and ref.split(":attachment:")[0] in accepted,
        )

    def extract(self, kind, path, ref=None, *, source_ref="", message_time_ms=0, scope_key="",
                chat_title="", sender="", mine=None, direct_key=None, index=0):
        pack = shared.KINDS.get(kind)
        if pack not in self.capabilities:
            return []
        from . import media_queue
        from .wechat_content import clean
        if ref and self.source == "wechat":
            fields = ("base", "shard", "table", "peer", "server", "local", "time")
            if (not all(type(ref.get(k)) is int for k in ("time", "server", "local"))
                    or not all(isinstance(ref.get(k), str) and ref[k] for k in fields[:4])
                    or not re.fullmatch(r"Msg_[a-f0-9]{32}", ref["table"])
                    or not re.fullmatch(r"message_[0-9]+\.db", ref["shard"])):
                return []
            loc = {"kind": "wechat_snapshot", **{k: ref[k] for k in fields}}
            if type(ref.get("local_type")) is int:
                loc["local_type"] = ref["local_type"] & 0xffffffff
            group = ref["peer"].endswith("@chatroom")
            scope_key = ("group:id:" if group else "direct:id:") + ref["peer"]
            source_ref = ref["table"] + ":" + (
                f"s{ref['server']}" if ref["server"] else f"{ref['shard']}:l{ref['local']}"
            )
            message_time_ms = ref["time"] * 1000
            if not group:
                direct_key = hashlib.sha256(("wechat-peer\0" + ref["table"]).encode()).hexdigest()[:24]
        elif self.source == "wechat-export" and self.loader and path and Path(path).suffix.lower()[1:] in EXTENSIONS[kind]:
            loc = self.loader.locator(path)
        else:
            return []
        if not loc or not source_ref:
            return []
        parent = source_ref
        if index:
            source_ref += f":attachment:{index}"
        job = {
            "source_ref": source_ref, "pack": pack, "media_kind": media_queue.PACK_KINDS[pack],
            "locator": loc, "message_time_ms": message_time_ms,
            "chat_title": clean(chat_title, 100), "sender": clean(sender, 100),
            "mine": mine, "direct_key": direct_key, "scope_key": scope_key,
        }
        if self.source == "wechat-export":
            self.candidates.setdefault(parent, []).append(job)
            return []
        if self.transient:
            text = media_queue.get_committed_text(self.source, source_ref, pack)
            return [text] if text else []
        if self.db is None:
            self.db = media_queue.connect()
        media_queue.enqueue(self.source, **job, db=self.db)
        return []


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

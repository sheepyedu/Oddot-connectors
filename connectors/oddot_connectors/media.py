"""Oddot media v1. The host supplies bytes, never URLs, file names or credentials."""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree.ElementTree import ParseError

from .runtime_env import data_home

PROTOCOL = "oddot.media.v1"
PINS = {'ocr': '0924852745343c731e1f7a6ff16920bc99aff1ec34a8a9ce4820fc1ddeb77655', 'frames': '71810416b944aac2cce046e35c828308d90736a4455d520d17074b4bb812d92b', 'transcribe': '97637180ccf6d518ae4e20f2b3abd2823ec44f5929e6293bdf407fecdc0c7944', 'document': 'e23838fb89d49dd1bd2ee1ee3067560fbe372d68ef91a3f1c6f16180ab7b729f'}
LIMIT = 16 * 1024 * 1024
KINDS = {"image":"ocr", "video":"frames", "media":"frames", "audio":"transcribe", "file":"document",
         "图片":"ocr", "视频":"frames", "语音":"transcribe", "文件":"document"}
MULTIMODAL_SOURCES = ("feishu", "feishu-workspace", "wechat", "wechat-export")


def canonical_source(source: str) -> str:
    if source in MULTIMODAL_SOURCES:
        return source
    match = re.fullmatch(r"(?:feishu@|account-feishu-)([2-9]|[1-9][0-9]{1,8})", source)
    if match:
        return "account-feishu-" + match[1]
    raise ValueError("unsupported_source")


def provider(source: str) -> str:
    key = canonical_source(source)
    return "feishu" if key.startswith("account-feishu-") else key


def private_folder(root=None, *, create=False):
    root = Path(root) if root is not None else data_home()
    folder = root / "oddot"
    if root.is_symlink() or folder.is_symlink():
        raise ValueError("unsafe_media_directory")
    if create:
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if stat.S_IMODE(os.fstat(fd).st_mode) != 0o700:
                os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
    return folder


def multimodal_config_path(data_home: Path | None = None) -> Path:
    path = private_folder(data_home) / "multimodal.json"
    if path.is_symlink():
        raise ValueError("unsafe_media_config")
    return path


def _config(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {"version": 1, "sources": {}}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536 or info.st_nlink != 1:
            raise ValueError("unsafe_media_config")
        config = json.loads(stream.read(65537))
    if (not isinstance(config, dict) or type(config.get("version")) is not int or config["version"] != 1
            or not isinstance(config.get("sources"), dict)
            or any(type(value) is not bool for value in config["sources"].values())):
        raise ValueError("invalid_media_config")
    sources = config["sources"]
    for key in list(sources):
        if key.startswith("feishu@"):
            # An explicit canonical grant (including False) wins over the legacy alias.
            sources.setdefault(canonical_source(key), sources.pop(key))
    limited = config.get("limitedPacks", {})
    if not isinstance(limited, dict) or any(
        not isinstance(packs, list) or not packs or not set(packs).issubset(PINS)
        for packs in limited.values()
    ):
        raise ValueError("invalid_media_config")
    return config


def usage_enabled(source, root=None):
    """Queue workers can outlive the sync that enqueued a resource."""
    key = canonical_source(source)
    kind = provider(key)
    if kind not in ("feishu", "feishu-workspace"):
        return True
    from .oddot.timing import preference

    root = Path(root) if root is not None else data_home()
    base = root / "Accounts" / key if key != kind else root
    timing = private_folder(root) / "timing-v1.json"
    return (not timing.is_symlink() and preference(root, key).get("enabled", True)
            and not (base / kind / "paused").exists())


def authorized_packs(source, root=None):
    try:
        key = canonical_source(source)
        config = _config(multimodal_config_path(root))
        if config["sources"].get(key) is True and usage_enabled(key, root):
            return set(config.get("limitedPacks", {}).get(key, PINS))
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return set()


def multimodal_enabled(source: str, data_home: Path | None = None) -> bool:
    try:
        key = canonical_source(source)
        sources = _config(multimodal_config_path(data_home))["sources"]
        return sources.get(key) is True
    except (OSError, ValueError, TypeError, RecursionError):
        return False


def set_multimodal_enabled(source: str, enabled: bool, data_home: Path | None = None) -> dict:
    source = canonical_source(source)
    if type(enabled) is not bool:
        raise ValueError("invalid_media_setting")
    folder = private_folder(data_home, create=True)
    lock = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = multimodal_config_path(data_home)
        sources = dict.fromkeys(MULTIMODAL_SOURCES, False)
        config = _config(path)
        sources.update(config["sources"])
        sources[source] = enabled
        config["sources"] = sources
        if not enabled:
            config.get("limitedPacks", {}).pop(source, None)
        fd, tmp = tempfile.mkstemp(dir=folder)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump(config, stream, sort_keys=True)
                stream.flush()
                os.fsync(fd)
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return config
    finally:
        os.close(lock)


def available_packs(source: str | None = None, data_home: Path | None = None) -> set[str]:
    granted = authorized_packs(source, data_home) if source is not None else set(PINS)
    if not granted:
        return set()
    return granted & (installed() if data_home is None else installed(data_home))


def installed(root=None):
    folder = (root or data_home()) / "oddot" / "media-v1"
    available = set()
    if folder.is_symlink() or folder.parent.is_symlink():
        return available
    for operation, digest in PINS.items():
        path = folder / (operation + ".json")
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                available.add(operation)
        except OSError:
            continue
    return available


def process(request, *, assets=None, enabled=None):
    """Process one untrusted envelope, without opening caller-controlled paths."""
    result = {"protocol": PROTOCOL, "status": "unsupported", "segments": [], "missing": []}

    def fail(status):
        result.update(status=status, missing=[{"reason":status}])
        return result

    if not isinstance(request, dict) or request.get("protocol") != PROTOCOL:
        return fail("invalid")
    rid = request.get("request_id")
    if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", rid):
        return fail("invalid")
    result["request_id"] = rid
    op = request.get("operation")
    if not isinstance(op, str) or op not in PINS:
        return fail("unsupported")
    allowed = installed() if enabled is None else enabled
    if op not in allowed:
        return fail("not_installed")
    inp = request.get("input")
    if not isinstance(inp, dict) or set(inp) - {"mime", "data_base64", "content", "handle", "digest"}:
        return fail("invalid")
    if sum(x in inp for x in ("data_base64", "content", "handle")) != 1:
        return fail("invalid")
    try:
        from .feishu.content import extract, visible
        from .feishu.query import redact
        if "content" in inp:
            if op != "document" or len(json.dumps(inp["content"])) > 262144:
                return fail("invalid")
            text = visible(inp["content"])
        else:
            if "handle" in inp:
                handle = inp["handle"]
                if not isinstance(handle, str) or not assets or handle not in assets:
                    return fail("denied")
                data = assets[handle]
            else:
                encoded = inp["data_base64"]
                if not isinstance(encoded, str) or len(encoded) > LIMIT * 4 // 3 + 4:
                    return fail("limit")
                data = base64.b64decode(encoded, validate=True)
            if not isinstance(data, bytes) or not data or len(data)>LIMIT:
                return fail("limit")
            digest = hashlib.sha256(data).hexdigest()
            if inp.get("digest", digest) != digest:
                return fail("invalid")
            mime = inp.get("mime", "")
            if not isinstance(mime, str):
                return fail("invalid")
            kind = {"ocr":"image","transcribe":"audio","frames":"video","document":"file"}[op]
            suffix = {"text/plain":".txt","text/markdown":".md","text/csv":".csv",
                "application/pdf":".pdf",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document":".docx",
                "application/vnd.openxmlformats-officedocument.presentationml.presentation":".pptx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":".xlsx"}.get(mime, "")
            if op == "document" and mime == "application/json":
                text = visible(json.loads(data.decode("utf-8")))
            else:
                text = extract(data, kind, suffix, capabilities=allowed)
        # OCR is multiline. Split only at the timestamp printed by the
        # native frame reader and retain the body of each frame as a unit.
        lines = re.split(r"\n(?=\[\d+(?:\.\d+)?s\] )", text) if op == "frames" else [text]
        for line in lines[:32]:
            if not line.strip():
                continue
            segment = {"method":op, "text":redact(line[:16000])}
            if op=="frames" and (stamp := re.match(r"^\[(\d+(?:\.\d+)?)s\]", line)):
                segment["time_s"] = float(stamp.group(1))
            result["segments"].append(segment)
        result["status"] = "ok" if result["segments"] else "empty"
        return result
    except (ValueError, TypeError, KeyError, RecursionError, zipfile.BadZipFile, ParseError):
        return fail("invalid")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return fail("unavailable")


def handle(value, *, assets=None, enabled=None):
    if isinstance(value, list):
        if len(value)>24:
            raise ValueError("batch_limit")
        return [process(row, assets=assets, enabled=enabled) for row in value]
    return process(value, assets=assets, enabled=enabled)


if __name__ == "__main__":
    import sys
    for index, line in enumerate(sys.stdin.buffer):
        if index>=24:
            break
        try:
            value = json.loads(line) if len(line)<=24*1024*1024 else None
            response = handle(value)
        except (ValueError, RecursionError):
            response = {"status": "invalid", "segments":[]}
        print(json.dumps(response, ensure_ascii=False), flush=True)

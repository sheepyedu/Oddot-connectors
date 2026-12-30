"""Batch B1 staged pure-stdlib Oddot adapters: douyin, ximalaya, baidu-netdisk, netease-music.

Pure Python 3.12 stdlib only (imports cleanly under `python3.12 -I -S -B`).
All adapters are strictly read-only, never bypass login/CAPTCHA/anti-bot walls,
enforce strict HTTPS host allowlists or local/LAN SSRF guards, reject symlinks,
enforce file/response size caps, and never store or echo plaintext credentials.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import ssl
import time
import urllib.error
import urllib.parse as url
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Public Catalog & Host Allowlist Exports
# ---------------------------------------------------------------------------

EXTRA_HOSTS = {
    "open.douyin.com",
    "api.ximalaya.com",
    "www.ximalaya.com",
    "aigc.ximalaya.com",
    "pan.baidu.com",
    "mcp-pan.baidu.com",
    "music.163.com",
    "interface.music.163.com",
}

CLOUD_SERVICES = ("douyin", "ximalaya", "baidu-netdisk", "netease-music")
ALL_NEW_SERVICES = ("douyin", "ximalaya", "baidu-netdisk", "netease-music")
LOCAL_MCP_BRIDGES_ADD = ("baidu-netdisk",)

ADAPTER_SPECS = [
    {
        "id": "douyin",
        "zh": "抖音（开放 CLI 与分享导入）",
        "en": "Douyin (Open CLI & Share)",
        "scope_zh": "官方 douyin-open-cli 导出作品、字幕转写与分享链接整理",
        "scope_en": "Official douyin-open-cli exports, transcripts and shared video links",
        "source_type": "cli_or_local_import",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://developer.open-douyin.com",
        "portal_zh": "前往抖音开放平台查看官方 CLI 文档",
        "portal_en": "Open Douyin Open Platform CLI docs",
        "symbol": "play.square.stack.fill",
        "accent_group": "red",
        "live_mcp": None,
        "upstream_refs": [
            "https://developer.open-douyin.com",
            "douyin-open-cli",
        ],
        "kit_files": [
            "一键运行抖音CLI或整理分享链接.command",
            "sample-douyin.json",
        ],
        "summary_notes": (
            "Official douyin-open-cli JSON/JSONL/CSV exports and safe local share-link import; "
            "deduplicates by aweme_id, gracefully preserves partial fields on transcript errors, "
            "and never scrapes or bypasses anti-bot protections."
        ),
    },
    {
        "id": "ximalaya",
        "zh": "喜马拉雅（小雅开放密钥）",
        "en": "Ximalaya (Xiaoya Skill)",
        "scope_zh": "小雅开放密钥同步订阅与收听历史，或离线导入播客单集清单",
        "scope_en": "Xiaoya API subscriptions & listening history, or offline podcast import",
        "source_type": "official_api_or_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://www.ximalaya.com/xiaoya-skill/index.html",
        "portal_zh": "前往喜马拉雅小雅技能页申请 API Key",
        "portal_en": "Get Ximalaya Xiaoya Skill API Key",
        "symbol": "headphones.circle.fill",
        "accent_group": "orange",
        "live_mcp": None,
        "upstream_refs": [
            "https://www.ximalaya.com/xiaoya-skill/index.html",
            "https://api.ximalaya.com",
        ],
        "kit_files": [
            "一键配置喜马拉雅小雅密钥.command",
            "sample-ximalaya.json",
        ],
        "summary_notes": (
            "Official Xiaoya Skill read-only API endpoints plus local JSON/CSV/OPML import; "
            "deduplicates by album_id + track_id and stores only returned playback progress "
            "without ever fabricating progress."
        ),
    },
    {
        "id": "baidu-netdisk",
        "zh": "百度网盘（官方只读 MCP）",
        "en": "Baidu Netdisk (Read-Only MCP)",
        "scope_zh": "官方只读 MCP 与指定目录 OpenAPI 检索，默认屏蔽一切上传分享删除",
        "scope_en": "Official read-only MCP & folder OpenAPI search; all write tools gated",
        "source_type": "mcp_or_openapi_or_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://pan.baidu.com/union/doc/",
        "portal_zh": "前往百度网盘开放平台与官方 MCP 文档",
        "portal_en": "Open Baidu Netdisk MCP & OpenAPI docs",
        "symbol": "externaldrive.connected.to.line.below.fill",
        "accent_group": "blue",
        "live_mcp": {
            "enabled": True,
            "kind": "hybrid_mcp",
            "endpoint": "https://mcp-pan.baidu.com/sse",
            "local_proxy_supported": True,
            "auth_mode": "queryAccessToken",
            "read_actions": [
                "file_list",
                "file_doc_list",
                "file_image_list",
                "file_video_list",
                "file_meta",
                "file_keyword_search",
                "file_semantics_search",
                "user_info",
                "get_quota",
            ],
            "write_risk": "mutating",
            "note": (
                "Only official read-only tools (file_list, file_doc_list, file_image_list, "
                "file_video_list, file_meta, file_keyword_search, file_semantics_search, "
                "user_info, get_quota) are read-only; make_dir/file_del/file_sharelink_set/"
                "file_upload_*/create/move/copy/rename are strictly write-gated."
            ),
        },
        "upstream_refs": [
            "https://pan.baidu.com/union/doc/",
            "https://mcp-pan.baidu.com/sse",
            "baidu-netdisk/mcp",
        ],
        "kit_files": [
            "一键配置百度网盘官方MCP.command",
            "sample-baidu-netdisk.json",
        ],
        "summary_notes": (
            "Official Baidu Netdisk MCP (local proxy or mcp.pan.baidu.com) plus folder-scoped "
            "read-only OpenAPI and local JSON snapshot; strictly classifies upload/create/share/"
            "link/move/copy/rename/delete tools as write and blocks root wildcard scans by default."
        ),
    },
    {
        "id": "netease-music",
        "zh": "网易云音乐（官方 CLI 与歌单导入）",
        "en": "NetEase Cloud Music",
        "scope_zh": "官方 ncm-cli 歌单与日推导出，或标准 CSV/JSON/M3U8 歌单只读导入",
        "scope_en": "Official ncm-cli exports or CSV/JSON/M3U8 playlist read-only import",
        "source_type": "cli_or_local_import",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://github.com/NetEase/skills",
        "portal_zh": "查看官方 NetEase/skills (ncm-cli) 仓库",
        "portal_en": "View official NetEase/skills (ncm-cli)",
        "symbol": "music.note.list",
        "accent_group": "red",
        "live_mcp": None,
        "upstream_refs": [
            "https://github.com/NetEase/skills",
            "ncm-cli",
        ],
        "kit_files": [
            "一键导出网易云音乐歌单.command",
            "sample-netease-music.json",
        ],
        "summary_notes": (
            "Official NetEase/skills (ncm-cli) read-only export import plus standard CSV/JSON/M3U8 "
            "playlist fallback when open platform partner credentials are not yet configured; "
            "deduplicates by playlist_id + track_id with playback and write operations disabled."
        ),
    },
]

# ---------------------------------------------------------------------------
# Constants & Shared Security Helpers
# ---------------------------------------------------------------------------

_MAX_HTTP_BYTES = 8 * 1024 * 1024  # 8 MiB
_MAX_FILE_BYTES = 64 * 1024 * 1024  # 64 MiB

_CAPTCHA_MARKERS = (
    "captcha",
    "verify_required",
    "human_verify",
    "anti_bot",
    "antibot",
    "risk_control",
    "人机验证",
    "滑块验证",
    "安全验证",
    "验证码",
)

_DOUYIN_HOSTS = {"open.douyin.com"}
_XIMALAYA_HOSTS = {"api.ximalaya.com", "www.ximalaya.com", "aigc.ximalaya.com"}
_BAIDU_MCP_HOSTS = {"mcp-pan.baidu.com"}
_BAIDU_API_HOSTS = {"pan.baidu.com"}
_NETEASE_HOSTS = {"music.163.com", "interface.music.163.com"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_https_host(cs, uri: str, allowed_hosts: set[str]):
    if not isinstance(uri, str) or not uri.strip() or any(ord(ch) <= 32 for ch in uri):
        raise cs.Failure("destination")
    p = url.urlsplit(uri)
    if p.scheme != "https" or p.fragment:
        raise cs.Failure("destination")
    if p.username is not None or p.password is not None:
        raise cs.Failure("destination")
    try:
        port = p.port
    except ValueError:
        raise cs.Failure("destination") from None
    if port is not None and port != 443:
        raise cs.Failure("destination")
    host = (p.hostname or "").lower().rstrip(".")
    if not host or host not in allowed_hosts or host not in EXTRA_HOSTS:
        raise cs.Failure("destination")
    return p


def _fetch_https_raw(
    cs,
    uri: str,
    headers: dict[str, str],
    allowed_hosts: set[str],
    *,
    body: bytes | None = None,
    method: str | None = None,
    transport_raw=None,
):
    _validate_https_host(cs, uri, allowed_hosts)
    if transport_raw is not None:
        status, resp_headers, raw = transport_raw(uri, headers, body, method)
        if raw is None:
            raw = b""
        if len(raw) > _MAX_HTTP_BYTES:
            raise cs.Failure("size")
        return status, resp_headers or {}, raw

    ca = Path(cs.__file__).resolve().parents[1] / "Connector/dependencies/certifi/cacert.pem"
    ctx = ssl.create_default_context(cafile=str(ca) if ca.exists() else None)
    opener = urllib.request.build_opener(cs.NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    req = urllib.request.Request(uri, data=body, headers=headers or {}, method=method)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=20) as response:
                raw = response.read(_MAX_HTTP_BYTES + 1)
                if len(raw) > _MAX_HTTP_BYTES:
                    raise cs.Failure("size")
                return response.status, cs._pack_headers(response.headers), raw
        except urllib.error.HTTPError as err:
            if err.code >= 500 and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raw = err.read(_MAX_HTTP_BYTES + 1) if hasattr(err, "read") else b""
            if len(raw) > _MAX_HTTP_BYTES:
                raise cs.Failure("size")
            return err.code, cs._pack_headers(getattr(err, "headers", None)), raw
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                raise cs.Failure("network") from None
    raise cs.Failure("network")


def _check_captcha_text(cs, text: str) -> None:
    low = str(text or "").lower()
    if any(m in low for m in _CAPTCHA_MARKERS):
        raise cs.Failure("captcha")


def _https_json_call(
    cs,
    uri: str,
    headers: dict[str, str],
    allowed_hosts: set[str],
    *,
    body: bytes | None = None,
    method: str | None = None,
    transport_raw=None,
):
    status, resp_headers, raw = _fetch_https_raw(
        cs, uri, headers, allowed_hosts, body=body, method=method, transport_raw=transport_raw
    )
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status >= 400:
        _check_captcha_text(cs, raw[:1024].decode("utf-8", errors="replace"))
        raise cs.Failure("api")
    raw = cs._maybe_gunzip(raw, resp_headers)
    try:
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        _check_captcha_text(cs, raw[:1024].decode("utf-8", errors="replace"))
        raise cs.Failure("format") from None
    if isinstance(parsed, dict):
        msg = str(
            parsed.get("message")
            or parsed.get("msg")
            or parsed.get("error_msg")
            or parsed.get("description")
            or ""
        )
        _check_captcha_text(cs, msg)
    return parsed


def _read_text_safe(cs, path: Path, *, max_bytes: int = _MAX_FILE_BYTES) -> str:
    if path.is_symlink():
        raise cs.Failure("size")
    if not path.exists() or not path.is_file():
        raise cs.Failure("scope")
    try:
        size = path.stat().st_size
    except OSError:
        raise cs.Failure("scope") from None
    if size > max_bytes:
        raise cs.Failure("size")
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _default_import_dir(subdir: str) -> Path:
    return Path.home() / "Documents" / "Oddot-Imports" / subdir


def _resolve_local_files(cs, scope: str, default_subdir: str, allowed_exts: tuple[str, ...]) -> list[Path]:
    raw = str(scope or "").strip()
    if raw:
        target = Path(raw).expanduser()
        if target.is_symlink():
            raise cs.Failure("size")
        if not target.exists():
            raise cs.Failure("scope")
    else:
        target = _default_import_dir(default_subdir)
        if target.is_symlink():
            raise cs.Failure("size")
        if not target.exists():
            raise cs.Failure("scope")

    if target.is_file():
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        return [target]

    if target.is_dir():
        try:
            if target.resolve() == Path("/"):
                raise cs.Failure("scope")
        except OSError:
            raise cs.Failure("scope") from None
        latest = target / "latest.json"
        if latest.is_symlink():
            raise cs.Failure("size")
        files: list[Path] = []
        if latest.exists() and latest.is_file() and ".json" in allowed_exts:
            files.append(latest)
        for child in sorted(target.iterdir()):
            if child.name.startswith(".") or child == latest:
                continue
            if child.is_symlink():
                raise cs.Failure("size")
            if child.is_file() and child.suffix.lower() in allowed_exts:
                files.append(child)
        if not files:
            raise cs.Failure("scope")
        return files[:50]

    raise cs.Failure("scope")


_URI_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://")


def _reject_non_http_uri_scheme(cs, raw_scope: str) -> None:
    m = _URI_SCHEME_RE.match(str(raw_scope or "").strip())
    if m and m.group(1).lower() not in ("http", "https"):
        raise cs.Failure("destination")


def _looks_like_path_or_local_file(scope: str, allowed_exts: tuple[str, ...]) -> bool:
    raw = str(scope or "").strip()
    if not raw or _URI_SCHEME_RE.match(raw):
        return False
    if "\n" in raw or "\r" in raw:
        return False
    p = Path(raw).expanduser()
    if p.suffix.lower() in allowed_exts:
        return True
    try:
        return p.is_symlink() or p.exists()
    except OSError:
        return False


def _format_duration_seconds(value, *, allow_zero: bool = False) -> str:
    if value is None or isinstance(value, bool):
        return ""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return ""
    if num != num or num == float("inf") or num == float("-inf"):
        return ""
    total = int(round(num))
    if total < 0 or (total == 0 and not allow_zero):
        return ""
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _safe_duration_from_ms(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    s = str(value).strip()
    if not s:
        return ""
    try:
        ms = float(s)
    except (TypeError, ValueError):
        return ""
    if ms != ms or ms == float("inf") or ms == float("-inf") or ms <= 0:
        return ""
    return _format_duration_seconds(ms / 1000.0)


def _clean_tags(raw_tags) -> list[str]:
    if not raw_tags:
        return []
    if isinstance(raw_tags, str):
        parts = re.split(r"[,，;；#\s]+", raw_tags)
        return [p.strip() for p in parts if p.strip()][:20]
    if isinstance(raw_tags, list):
        out = []
        for t in raw_tags:
            if isinstance(t, dict):
                v = str(t.get("name") or t.get("tag") or t.get("title") or "").strip()
            else:
                v = str(t or "").strip().lstrip("#")
            if v and v not in out:
                out.append(v)
        return out[:20]
    return []


# ---------------------------------------------------------------------------
# 1. Douyin Adapter (`douyin_sync`)
# ---------------------------------------------------------------------------

_DOUYIN_URL_RE = re.compile(
    r"https?://(?:www\.douyin\.com|v\.douyin\.com|www\.iesdouyin\.com|m\.douyin\.com)/[^\s\"'<>，。；;！!）)\]]+",
    re.IGNORECASE,
)
_DOUYIN_ID_IN_URL_RE = re.compile(
    r"(?:/(?:video|note|slides|share/video)/|[?&](?:modal_id|item_ids|aweme_id)=)(\d{8,24})",
    re.IGNORECASE,
)
_DOUYIN_SHORT_RE = re.compile(r"https?://v\.douyin\.com/([A-Za-z0-9_-]{4,32})/?", re.IGNORECASE)
_DOUYIN_AUTHOR_IN_SHARE_RE = re.compile(r"看看【([^】]{1,64}?)的作品】")
_DOUYIN_AT_AUTHOR_RE = re.compile(r"@([^\s#【】/]{1,40})")


def _douyin_extract_id_from_url(link: str) -> str:
    if not link:
        return ""
    m = _DOUYIN_ID_IN_URL_RE.search(link)
    if m:
        return m.group(1)
    m_short = _DOUYIN_SHORT_RE.search(link)
    if m_short:
        return "short_" + m_short.group(1)
    return ""


def _douyin_extract_transcript(item: dict) -> tuple[str, str]:
    """Return (transcript_text, partial_error_note). Never raises on partial errors."""
    err_note = str(
        item.get("transcript_error")
        or item.get("subtitle_error")
        or item.get("asr_error")
        or ""
    ).strip()

    raw = (
        item.get("transcript")
        if item.get("transcript") is not None
        else item.get("subtitles")
        if item.get("subtitles") is not None
        else item.get("subtitle")
        if item.get("subtitle") is not None
        else item.get("asr_text")
        if item.get("asr_text") is not None
        else item.get("文案")
        or item.get("字幕")
    )

    if isinstance(raw, dict):
        if raw.get("ok") is False or raw.get("status") in ("error", "failed") or raw.get("error"):
            code = str(raw.get("error_code") or raw.get("code") or raw.get("error") or "unavailable").strip()
            return "", f"{err_note or code}"[:160]
        if isinstance(raw.get("segments"), list):
            segs = [
                str(s.get("text") or s.get("content") or "").strip()
                for s in raw["segments"]
                if isinstance(s, dict) and str(s.get("text") or s.get("content") or "").strip()
            ]
            return "\n".join(segs), err_note[:160]
        text = str(raw.get("text") or raw.get("content") or "").strip()
        return text, err_note[:160]

    if isinstance(raw, list):
        parts = []
        for seg in raw:
            if isinstance(seg, dict):
                t = str(seg.get("text") or seg.get("content") or "").strip()
                if t:
                    parts.append(t)
            elif isinstance(seg, str) and seg.strip():
                parts.append(seg.strip())
        return "\n".join(parts), err_note[:160]

    text = str(raw or "").strip()
    if not err_note and item.get("transcript_status") in ("error", "failed", "partial_error"):
        err_note = str(item.get("transcript_status"))
    return text, err_note[:160]


def _douyin_parse_share_text(text: str) -> list[dict]:
    """Parse user-shared Douyin share snippets or URLs line/block by line."""
    raw = str(text or "").strip()
    if not raw:
        return []
    blocks = [b.strip() for b in re.split(r"\r?\n+", raw) if b.strip()]
    parsed: list[dict] = []
    for block in blocks:
        m_url = _DOUYIN_URL_RE.search(block)
        if not m_url:
            continue
        link = m_url.group(0).rstrip(".,;:!?，。；：！？)）]】")
        if link.lower().startswith("http://"):
            link = "https://" + link[7:]
        aweme_id = _douyin_extract_id_from_url(link)
        author = ""
        m_auth = _DOUYIN_AUTHOR_IN_SHARE_RE.search(block)
        if m_auth:
            author = m_auth.group(1).strip()
        else:
            m_at = _DOUYIN_AT_AUTHOR_RE.search(block)
            if m_at:
                author = m_at.group(1).strip()

        # Strip boilerplate copy text and trailing share codes to keep human title
        cleaned = _DOUYIN_URL_RE.sub(" ", block)
        cleaned = re.sub(r"^\s*\d+(?:\.\d+)?\s*", "", cleaned)
        cleaned = re.sub(r"复制打开抖音[，,\s]*看看(?:【[^】]+】)?", " ", cleaned)
        cleaned = re.sub(r"长按复制此条消息[，,\s]*打开抖音搜索[，,\s]*查看TA的更多作品", " ", cleaned)
        cleaned = re.sub(r"\b\d{2}/\d{2}\s+[A-Za-z0-9@./_-]{2,20}\b", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -—|:：")
        tags = re.findall(r"#([^\s#]{1,32})", cleaned)
        title = re.sub(r"#[^\s#]{1,32}", "", cleaned).strip() or cleaned
        parsed.append(
            {
                "aweme_id": aweme_id,
                "title": title,
                "author": author,
                "url": link,
                "tags": tags,
                "source_kind": "share_link",
            }
        )
    return parsed


def _douyin_load_records_from_file(cs, path: Path) -> list[dict]:
    text = _read_text_safe(cs, path)
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        return _douyin_parse_share_text(text)

    if suffix == ".csv":
        out = []
        for row in csv.DictReader(io.StringIO(text)):
            clean = {
                str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k is not None
            }
            if any(clean.values()):
                out.append(clean)
        return out

    if suffix in (".jsonl", ".ndjson"):
        out = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                raise cs.Failure("format") from None
            if not isinstance(obj, dict):
                raise cs.Failure("format")
            if obj.get("_type") == "header":
                continue
            out.append(obj)
        return out

    # JSON
    try:
        parsed = json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None

    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if not isinstance(parsed, dict):
        raise cs.Failure("format")

    transcripts_map: dict[str, dict | str] = {}
    raw_tr = parsed.get("transcripts")
    if isinstance(raw_tr, dict):
        transcripts_map = {str(k).strip(): v for k, v in raw_tr.items() if str(k).strip()}
    elif isinstance(raw_tr, list):
        for t in raw_tr:
            if isinstance(t, dict):
                tid = str(t.get("aweme_id") or t.get("video_id") or t.get("item_id") or t.get("id") or "").strip()
                if tid:
                    transcripts_map[tid] = t

    records: list[dict] = []
    found_collection = False
    for section_key, default_kind in (
        ("works", "work"),
        ("videos", "work"),
        ("aweme_list", "work"),
        ("favorites", "favorite"),
        ("likes", "favorite"),
        ("share_links", "share_link"),
        ("items", ""),
        ("records", ""),
        ("list", ""),
    ):
        val = parsed.get(section_key)
        if isinstance(val, list):
            found_collection = True
            for it in val:
                if isinstance(it, dict):
                    rec = dict(it)
                    if default_kind and not rec.get("source_kind") and not rec.get("category"):
                        rec["source_kind"] = default_kind
                    records.append(rec)
                elif isinstance(it, str) and it.strip():
                    records.extend(_douyin_parse_share_text(it))

    if not found_collection:
        data_field = parsed.get("data")
        if isinstance(data_field, list):
            records.extend(x for x in data_field if isinstance(x, dict))
        elif isinstance(data_field, dict):
            for sub_key in ("list", "works", "videos", "aweme_list", "items", "favorites"):
                if isinstance(data_field.get(sub_key), list):
                    records.extend(x for x in data_field[sub_key] if isinstance(x, dict))
                    found_collection = True
                    break
            if not found_collection and any(k in data_field for k in ("aweme_id", "video_id", "item_id", "title", "url")):
                records.append(data_field)
        elif any(k in parsed for k in ("aweme_id", "video_id", "item_id", "title", "desc", "url", "share_url")):
            records.append(parsed)

    if transcripts_map:
        for rec in records:
            aid = str(rec.get("aweme_id") or rec.get("video_id") or rec.get("item_id") or rec.get("id") or "").strip()
            if aid and aid in transcripts_map and rec.get("transcript") is None:
                rec["transcript"] = transcripts_map[aid]

    return records


def _douyin_merge_item(existing: dict, incoming: dict) -> dict:
    merged = dict(existing)
    for field in ("title", "author", "url", "transcript", "desc", "stamp", "source_kind"):
        if not merged.get(field) and incoming.get(field):
            merged[field] = incoming[field]
    # Prefer valid transcript over partial error note
    if incoming.get("transcript"):
        merged["transcript"] = incoming["transcript"]
        merged["transcript_error"] = ""
    elif not merged.get("transcript") and incoming.get("transcript_error") and not merged.get("transcript_error"):
        merged["transcript_error"] = incoming["transcript_error"]
    tags = list(merged.get("tags") or [])
    for t in incoming.get("tags") or []:
        if t not in tags:
            tags.append(t)
    merged["tags"] = tags
    if incoming.get("duration") and not merged.get("duration"):
        merged["duration"] = incoming["duration"]
    return merged


def _douyin_fetch_open_api(cs, token: str, open_id: str, *, transport_raw=None) -> list[dict]:
    bare = cs._strip_bearer(token)
    if not re.fullmatch(r"[A-Za-z0-9._-]{4,128}", open_id):
        raise cs.Failure("scope")
    headers = {
        "access-token": bare,
        "Accept": "application/json",
        "User-Agent": "Oddot/1.0",
    }
    uri = "https://open.douyin.com/api/douyin/v1/video/video_list/?" + url.urlencode(
        {"open_id": open_id, "count": 20}
    )
    resp = _https_json_call(cs, uri, headers, _DOUYIN_HOSTS, transport_raw=transport_raw)
    if not isinstance(resp, dict):
        raise cs.Failure("format")
    extra = resp.get("extra") if isinstance(resp.get("extra"), dict) else {}
    data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
    err_code = extra.get("error_code") if extra.get("error_code") is not None else data.get("error_code")
    if err_code not in (None, 0, "0"):
        code_s = str(err_code)
        if code_s in ("2190008", "10008", "401", "403"):
            raise cs.Failure("auth")
        if code_s in ("2190015", "429"):
            raise cs.Failure("rate")
        _check_captcha_text(cs, str(extra.get("description") or data.get("description") or ""))
        raise cs.Failure("api")
    raw_list = data.get("list") if isinstance(data.get("list"), list) else []
    out: list[dict] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        rec = dict(item)
        aid = str(rec.get("item_id") or rec.get("aweme_id") or "").strip()
        if aid and rec.get("transcript") is None and rec.get("fetch_transcript"):
            tr_uri = "https://open.douyin.com/api/douyin/v1/video/transcript/?" + url.urlencode(
                {"open_id": open_id, "item_id": aid}
            )
            try:
                tr_resp = _https_json_call(cs, tr_uri, headers, _DOUYIN_HOSTS, transport_raw=transport_raw)
                if isinstance(tr_resp, dict):
                    tr_data = tr_resp.get("data") if isinstance(tr_resp.get("data"), dict) else tr_resp
                    if tr_data.get("error_code") not in (None, 0, "0"):
                        rec["transcript_error"] = str(tr_data.get("description") or tr_data.get("error_code"))
                    else:
                        rec["transcript"] = tr_data.get("transcript") or tr_data.get("text") or ""
            except cs.Failure as err:
                if str(err) in ("auth", "captcha"):
                    raise
                rec["transcript_error"] = str(err)
        out.append(rec)
    return out


def douyin_sync(cs, token="", scope="", *, transport_raw=None):
    """Sync Douyin works/transcripts/favorites from official douyin-open-cli exports or shared links."""
    now_iso = _now_iso()
    raw_scope = str(scope or "").strip()
    raw_records: list[dict] = []

    if raw_scope.lower().startswith("open_id="):
        open_id = raw_scope.split("=", 1)[1].strip()
        raw_records = _douyin_fetch_open_api(cs, token, open_id, transport_raw=transport_raw)
    elif _DOUYIN_URL_RE.search(raw_scope) and not _looks_like_path_or_local_file(
        raw_scope, (".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md")
    ):
        raw_records = _douyin_parse_share_text(raw_scope)
    else:
        _reject_non_http_uri_scheme(cs, raw_scope)
        if raw_scope.lower().startswith(("http://", "https://")):
            raise cs.Failure("destination")
        files = _resolve_local_files(
            cs, raw_scope, "douyin", (".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md")
        )
        for fpath in files:
            raw_records.extend(_douyin_load_records_from_file(cs, fpath))

    merged_by_id: dict[str, dict] = {}
    for idx, rec in enumerate(raw_records[:2000]):
        if not isinstance(rec, dict):
            continue
        link = str(rec.get("url") or rec.get("share_url") or rec.get("link") or rec.get("链接") or "").strip()
        if not link and isinstance(rec.get("share_text"), str):
            m_u = _DOUYIN_URL_RE.search(rec["share_text"])
            if m_u:
                link = m_u.group(0).rstrip(".,;:!?，。；：！？)）]】")

        aweme_id = str(
            rec.get("aweme_id")
            or rec.get("video_id")
            or rec.get("item_id")
            or rec.get("id")
            or ""
        ).strip()
        if not aweme_id and link:
            aweme_id = _douyin_extract_id_from_url(link)

        title = str(rec.get("title") or rec.get("desc") or rec.get("caption") or rec.get("标题") or "").strip()
        if not title and isinstance(rec.get("share_text"), str):
            parsed_sh = _douyin_parse_share_text(rec["share_text"])
            if parsed_sh:
                title = parsed_sh[0].get("title", "")

        author_raw = rec.get("author") if rec.get("author") is not None else rec.get("creator")
        if isinstance(author_raw, dict):
            author = str(author_raw.get("nickname") or author_raw.get("name") or "").strip()
        else:
            author = str(author_raw or rec.get("nickname") or rec.get("作者") or "").strip()

        transcript, tr_err = _douyin_extract_transcript(rec)
        desc = str(rec.get("description") or rec.get("note") or rec.get("summary") or rec.get("备注") or "").strip()
        if desc == title:
            desc = ""

        if not aweme_id and not title and not link and not transcript:
            continue

        if not aweme_id:
            aweme_id = "h_" + hashlib.sha256(f"{title}:{author}:{link}".encode("utf-8")).hexdigest()[:16]
        if not link and re.fullmatch(r"\d{8,24}", aweme_id):
            link = f"https://www.douyin.com/video/{aweme_id}"

        tags = _clean_tags(rec.get("tags") or rec.get("hashtags") or rec.get("标签"))
        stamp = cs._safe_stamp(
            rec.get("create_time")
            or rec.get("publish_time")
            or rec.get("created_at")
            or rec.get("updated_at")
            or rec.get("collected_at")
            or rec.get("time")
            or rec.get("发布时间"),
            now_iso,
        )
        duration = _format_duration_seconds(rec.get("duration")) or _safe_duration_from_ms(rec.get("duration_ms"))
        kind_raw = str(rec.get("source_kind") or rec.get("category") or rec.get("type") or "").strip()

        item_norm = {
            "aweme_id": aweme_id,
            "title": title,
            "author": author,
            "url": link,
            "transcript": transcript,
            "transcript_error": tr_err,
            "desc": desc,
            "tags": tags,
            "stamp": stamp,
            "duration": duration,
            "source_kind": kind_raw,
        }
        if aweme_id in merged_by_id:
            merged_by_id[aweme_id] = _douyin_merge_item(merged_by_id[aweme_id], item_norm)
        else:
            merged_by_id[aweme_id] = item_norm

    if not merged_by_id:
        raise cs.Failure("empty")

    kind_labels = {"work": "个人作品", "favorite": "收藏视频", "share_link": "分享链接"}
    rows = []
    for aid, it in merged_by_id.items():
        lines = [f"作品ID：{aid}"]
        if it["source_kind"]:
            lines.append(f"来源：{kind_labels.get(it['source_kind'], it['source_kind'])}")
        if it["author"]:
            lines.append(f"作者：{it['author']}")
        if it["duration"]:
            lines.append(f"时长：{it['duration']}")
        if it["tags"]:
            lines.append("标签：" + " ".join(f"#{t}" for t in it["tags"]))
        if it["url"]:
            lines.append(f"链接：{it['url']}")
        if it["desc"]:
            lines.append(f"备注：{it['desc'][:2000]}")
        if it["transcript"]:
            lines.append("字幕转写：\n" + it["transcript"][:9000])
        elif it["transcript_error"]:
            lines.append(f"字幕转写：暂未获取（{it['transcript_error']}，已保留基础信息）")
        rows.append(
            cs.entry(
                f"douyin:video:{aid}",
                it["stamp"],
                f"抖音 · {it['title'] or aid}",
                "\n".join(lines),
                mine=1,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 2. Ximalaya Adapter (`ximalaya_sync`)
# ---------------------------------------------------------------------------

_XIMA_SUBSCRIPTIONS_URL = "https://api.ximalaya.com/xiaoya/v1/subscriptions"
_XIMA_HISTORY_URL = "https://api.ximalaya.com/xiaoya/v1/listening-history"
_XIMA_ALBUM_URL_RE = re.compile(r"ximalaya\.com/(?:[^/]+/)?album/(\d+)", re.IGNORECASE)
_XIMA_TRACK_URL_RE = re.compile(r"ximalaya\.com/(?:[^/]+/)?sound/(\d+)", re.IGNORECASE)


def _xima_extract_progress(rec: dict) -> tuple[int | None, float | None, str]:
    """Extract ONLY explicitly returned playback progress. Never fabricates progress."""
    played_sec: int | None = None
    for key in ("played_seconds", "break_second", "play_position", "position_seconds", "position", "progress_seconds"):
        val = rec.get(key)
        if val is None or isinstance(val, bool) or str(val).strip() == "":
            continue
        try:
            num = float(str(val).strip())
        except ValueError:
            continue
        if num >= 0 and num == num and num != float("inf"):
            played_sec = int(round(num))
            break

    pct: float | None = None
    for key in ("progress_pct", "progress_percent", "play_progress_percent"):
        val = rec.get(key)
        if val is None or isinstance(val, bool) or str(val).strip() == "":
            continue
        s = str(val).strip().rstrip("%")
        try:
            num = float(s)
        except ValueError:
            continue
        if 0.0 <= num <= 100.0 and num == num:
            pct = round(num, 1)
            break

    raw_str = ""
    if played_sec is None and pct is None:
        raw_prog = rec.get("progress") if rec.get("progress") is not None else rec.get("播放进度")
        if raw_prog is not None and not isinstance(raw_prog, bool):
            s = str(raw_prog).strip()
            if s:
                if re.fullmatch(r"\d+(?:\.\d+)?%", s):
                    try:
                        p = float(s[:-1])
                        if 0.0 <= p <= 100.0:
                            pct = round(p, 1)
                    except ValueError:
                        pass
                elif re.fullmatch(r"\d+(?:\.\d+)?", s):
                    num = float(s)
                    if 0.0 <= num <= 1.0 and "." in s:
                        pct = round(num * 100.0, 1)
                    elif num >= 0:
                        played_sec = int(round(num))
                else:
                    raw_str = s[:64]

    return played_sec, pct, raw_str


def _xima_format_progress_line(played_sec: int | None, pct: float | None, raw_str: str, duration_sec: int | None) -> str:
    """Build playback progress line ONLY if actual progress data was returned."""
    if played_sec is None and pct is None and not raw_str:
        return ""
    parts = []
    if played_sec is not None:
        pos_s = _format_duration_seconds(played_sec, allow_zero=True)
        if duration_sec is not None and duration_sec > 0:
            dur_s = _format_duration_seconds(duration_sec)
            parts.append(f"{pos_s} / {dur_s}")
        else:
            parts.append(pos_s)
    if pct is not None:
        parts.append(f"{pct:.1f}%")
    elif raw_str:
        parts.append(raw_str)
    return "播放进度：" + " · ".join(parts) if parts else ""


def _xima_parse_opml(cs, text: str) -> list[dict]:
    if hasattr(cs, "_decode_xml_text_safe"):
        text = cs._decode_xml_text_safe(text, allow_doctype=False)
    elif hasattr(cs, "_reject_unsafe_xml"):
        cs._reject_unsafe_xml(text, allow_doctype=False)
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise cs.Failure("format") from None
    records: list[dict] = []
    for elem in root.iter():
        if cs._local_tag(elem.tag).lower() != "outline":
            continue
        title = str(elem.attrib.get("title") or elem.attrib.get("text") or "").strip()
        xml_url = str(elem.attrib.get("xmlUrl") or elem.attrib.get("url") or "").strip()
        html_url = str(elem.attrib.get("htmlUrl") or "").strip()
        link = html_url or xml_url
        if not title and not link:
            continue
        # Skip pure category folder outlines that only wrap child outlines and have no URL
        if not link and list(elem):
            continue
        album_id = str(elem.attrib.get("albumId") or elem.attrib.get("album_id") or "").strip()
        track_id = str(elem.attrib.get("trackId") or elem.attrib.get("track_id") or "").strip()
        if not album_id and link:
            m_a = _XIMA_ALBUM_URL_RE.search(link)
            if m_a:
                album_id = m_a.group(1)
        if not track_id and link:
            m_t = _XIMA_TRACK_URL_RE.search(link)
            if m_t:
                track_id = m_t.group(1)
        records.append(
            {
                "album_id": album_id,
                "track_id": track_id,
                "album_title": title,
                "url": link,
                "summary": str(elem.attrib.get("description") or "").strip(),
                "record_kind": "subscription",
            }
        )
    return records


def _xima_extract_api_items(payload, default_kind: str) -> list[dict]:
    out: list[dict] = []
    if isinstance(payload, list):
        for it in payload:
            if isinstance(it, dict):
                rec = dict(it)
                rec.setdefault("record_kind", default_kind)
                out.append(rec)
        return out
    if not isinstance(payload, dict):
        return out

    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    found = False
    for key, kind in (
        ("subscriptions", "subscription"),
        ("albums", "subscription"),
        ("listening_history", "history"),
        ("history", "history"),
        ("recent_history", "history"),
        ("tracks", "history"),
        ("episodes", "history"),
        ("items", default_kind),
        ("records", default_kind),
        ("list", default_kind),
    ):
        val = data.get(key) if isinstance(data, dict) else None
        if isinstance(val, list):
            found = True
            for it in val:
                if isinstance(it, dict):
                    rec = dict(it)
                    rec.setdefault("record_kind", kind)
                    out.append(rec)
    if not found and isinstance(payload.get("data"), list):
        for it in payload["data"]:
            if isinstance(it, dict):
                rec = dict(it)
                rec.setdefault("record_kind", default_kind)
                out.append(rec)
    elif not found and any(k in payload for k in ("album_id", "track_id", "album_title", "track_title")):
        rec = dict(payload)
        rec.setdefault("record_kind", default_kind)
        out.append(rec)
    return out


def _xima_load_local_file(cs, path: Path) -> list[dict]:
    text = _read_text_safe(cs, path)
    suffix = path.suffix.lower()
    if suffix in (".opml", ".xml"):
        return _xima_parse_opml(cs, text)
    if suffix == ".csv":
        out = []
        for row in csv.DictReader(io.StringIO(text)):
            clean = {
                str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k is not None
            }
            if any(clean.values()):
                out.append(clean)
        return out
    if suffix in (".jsonl", ".ndjson"):
        out = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                raise cs.Failure("format") from None
            if not isinstance(obj, dict):
                raise cs.Failure("format")
            if obj.get("_type") == "header":
                continue
            out.append(obj)
        return out
    try:
        parsed = json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None
    return _xima_extract_api_items(parsed, "episode")


def _xima_check_api_error(cs, resp) -> None:
    if not isinstance(resp, dict):
        return
    raw_code = None
    for key in ("error_no", "code", "errno", "err_code"):
        if key in resp and resp.get(key) not in (None, ""):
            raw_code = resp.get(key)
            break
    if raw_code is not None and not isinstance(raw_code, bool):
        code_s = str(raw_code).strip()
        if code_s not in ("0", "200", "ok", "OK"):
            if code_s in ("401", "403", "10001", "10002", "10003", "20001"):
                raise cs.Failure("auth")
            if code_s in ("429", "10004", "20004"):
                raise cs.Failure("rate")
            err_msg = str(
                resp.get("error_desc")
                or resp.get("error_msg")
                or resp.get("message")
                or resp.get("msg")
                or ""
            )
            _check_captcha_text(cs, err_msg)
            raise cs.Failure("api")
    if resp.get("ok") is False:
        err_msg = str(resp.get("error") or resp.get("message") or resp.get("msg") or "")
        _check_captcha_text(cs, err_msg)
        raise cs.Failure("api")


def ximalaya_sync(cs, token="", scope="", *, transport_raw=None):
    """Sync Ximalaya subscriptions & listening history via Xiaoya Skill API or local JSON/CSV/OPML."""
    now_iso = _now_iso()
    raw_scope = str(scope or "").strip()
    raw_token = str(token or "").strip()
    raw_records: list[dict] = []

    _reject_non_http_uri_scheme(cs, raw_scope)

    is_local = _looks_like_path_or_local_file(
        raw_scope, (".json", ".jsonl", ".ndjson", ".csv", ".opml", ".xml")
    ) or (not raw_token and not raw_scope.lower().startswith(("http://", "https://")))

    if is_local:
        files = _resolve_local_files(
            cs, raw_scope, "ximalaya", (".json", ".jsonl", ".ndjson", ".csv", ".opml", ".xml")
        )
        for fpath in files:
            raw_records.extend(_xima_load_local_file(cs, fpath))
    else:
        if raw_scope.lower().startswith(("http://", "https://")):
            _validate_https_host(cs, raw_scope, _XIMALAYA_HOSTS)
            bare = cs._strip_bearer(raw_token)
            headers = {"Authorization": "Bearer " + bare, "Accept": "application/json", "User-Agent": "Oddot/1.0"}
            resp = _https_json_call(cs, raw_scope, headers, _XIMALAYA_HOSTS, transport_raw=transport_raw)
            _xima_check_api_error(cs, resp)
            raw_records.extend(_xima_extract_api_items(resp, "history"))
        else:
            bare = cs._strip_bearer(raw_token)
            headers = {"Authorization": "Bearer " + bare, "Accept": "application/json", "User-Agent": "Oddot/1.0"}
            mode_low = raw_scope.lower()
            endpoints = []
            if mode_low in ("", "all", "subscriptions", "subs"):
                endpoints.append((_XIMA_SUBSCRIPTIONS_URL, "subscription"))
            if mode_low in ("", "all", "history", "listening"):
                endpoints.append((_XIMA_HISTORY_URL, "history"))
            if not endpoints:
                endpoints = [(_XIMA_SUBSCRIPTIONS_URL, "subscription"), (_XIMA_HISTORY_URL, "history")]

            first_err = None
            saw_404 = False
            any_ok = False
            for ep_url, default_kind in endpoints:
                try:
                    st, rhdrs, raw_b = _fetch_https_raw(
                        cs, ep_url, headers, _XIMALAYA_HOSTS, transport_raw=transport_raw
                    )
                    if st in (401, 403):
                        raise cs.Failure("auth")
                    if st == 429:
                        raise cs.Failure("rate")
                    if st == 404:
                        saw_404 = True
                        if first_err is None:
                            first_err = cs.Failure(
                                "api: 喜马拉雅默认接口返回 404，请在 scope 填写官方 Xiaoya SKILL / aigc.ximalaya.com 端点，或改用本地 OPML/JSON/CSV 离线导入"
                            )
                        continue
                    if st >= 400:
                        _check_captcha_text(cs, raw_b[:1024].decode("utf-8", errors="replace"))
                        raise cs.Failure("api")
                    raw_b = cs._maybe_gunzip(raw_b, rhdrs)
                    try:
                        resp = json.loads(raw_b.decode("utf-8", errors="replace"))
                    except ValueError:
                        _check_captcha_text(cs, raw_b[:1024].decode("utf-8", errors="replace"))
                        raise cs.Failure("format") from None
                    if isinstance(resp, dict):
                        _check_captcha_text(
                            cs,
                            str(
                                resp.get("message")
                                or resp.get("msg")
                                or resp.get("error_msg")
                                or resp.get("description")
                                or ""
                            ),
                        )
                    _xima_check_api_error(cs, resp)
                    raw_records.extend(_xima_extract_api_items(resp, default_kind))
                    any_ok = True
                except cs.Failure as err:
                    if str(err) in ("auth", "rate", "captcha", "destination"):
                        raise
                    if first_err is None:
                        first_err = err
            if not any_ok and first_err is not None:
                if saw_404 and not str(first_err).startswith("api: "):
                    raise cs.Failure(
                        "api: 喜马拉雅默认接口返回 404，请在 scope 填写官方 Xiaoya SKILL / aigc.ximalaya.com 端点，或改用本地 OPML/JSON/CSV 离线导入"
                    )
                raise first_err

    # Deduplicate by (album_id, track_id) while preserving exact returned playback progress
    deduped: dict[str, dict] = {}
    for idx, rec in enumerate(raw_records[:2000]):
        if not isinstance(rec, dict):
            continue
        album_obj = rec.get("album") if isinstance(rec.get("album"), dict) else {}
        track_obj = rec.get("track") if isinstance(rec.get("track"), dict) else {}

        link = str(rec.get("url") or rec.get("link") or track_obj.get("url") or album_obj.get("url") or "").strip()
        album_id = str(
            rec.get("album_id")
            or rec.get("albumId")
            or album_obj.get("id")
            or album_obj.get("album_id")
            or ""
        ).strip()
        track_id = str(
            rec.get("track_id")
            or rec.get("trackId")
            or rec.get("sound_id")
            or rec.get("episode_id")
            or track_obj.get("id")
            or track_obj.get("track_id")
            or ""
        ).strip()

        if not album_id and link:
            m_a = _XIMA_ALBUM_URL_RE.search(link)
            if m_a:
                album_id = m_a.group(1)
        if not track_id and link:
            m_t = _XIMA_TRACK_URL_RE.search(link)
            if m_t:
                track_id = m_t.group(1)

        album_title = str(
            rec.get("album_title")
            or rec.get("albumTitle")
            or album_obj.get("title")
            or (rec.get("album") if isinstance(rec.get("album"), str) else "")
            or rec.get("专辑")
            or ""
        ).strip()
        track_title = str(
            rec.get("track_title")
            or rec.get("trackTitle")
            or track_obj.get("title")
            or rec.get("title")
            or rec.get("单集")
            or ""
        ).strip()
        if not album_title and track_title and not track_id:
            album_title = track_title
            track_title = ""

        if not album_id and not track_id and not album_title and not track_title:
            continue

        anchor = str(
            rec.get("anchor")
            or rec.get("author")
            or rec.get("announcer")
            or album_obj.get("anchor")
            or rec.get("主播")
            or ""
        ).strip()
        summary = str(rec.get("summary") or rec.get("intro") or rec.get("description") or rec.get("简介") or "").strip()
        record_kind = str(rec.get("record_kind") or rec.get("type") or ("history" if track_id else "subscription")).strip()

        duration_sec: int | None = None
        raw_dur = rec.get("duration") if rec.get("duration") is not None else rec.get("duration_seconds")
        if raw_dur is not None and not isinstance(raw_dur, bool) and str(raw_dur).strip() != "":
            try:
                d_val = float(str(raw_dur).strip())
                if d_val > 0 and d_val == d_val and d_val != float("inf"):
                    duration_sec = int(round(d_val))
            except ValueError:
                pass

        played_sec, pct, raw_prog = _xima_extract_progress(rec)
        stamp = cs._safe_stamp(
            rec.get("played_at")
            or rec.get("listened_at")
            or rec.get("updated_at")
            or rec.get("subscribed_at")
            or rec.get("created_at")
            or rec.get("time")
            or rec.get("收听时间"),
            now_iso,
        )
        ts_ms = cs.millis(stamp)

        if album_id or track_id:
            dkey = f"a:{album_id or '_'}:t:{track_id or '_'}"
        else:
            dkey = "h:" + hashlib.sha256(f"{album_title}:{track_title}:{link}".encode("utf-8")).hexdigest()[:16]

        item = {
            "dkey": dkey,
            "album_id": album_id,
            "track_id": track_id,
            "album_title": album_title,
            "track_title": track_title,
            "anchor": anchor,
            "url": link,
            "summary": summary,
            "record_kind": record_kind,
            "duration_sec": duration_sec,
            "played_sec": played_sec,
            "pct": pct,
            "raw_prog": raw_prog,
            "stamp": stamp,
            "ts_ms": ts_ms,
        }

        if dkey in deduped:
            prev = deduped[dkey]
            # Keep newest timestamp and preserve actual returned progress (never fabricating!)
            newer = item if item["ts_ms"] >= prev["ts_ms"] else prev
            older = prev if newer is item else item
            merged = dict(newer)
            for f in ("album_title", "track_title", "anchor", "url", "summary", "duration_sec"):
                if not merged.get(f) and older.get(f):
                    merged[f] = older[f]
            if merged["played_sec"] is None and older["played_sec"] is not None:
                merged["played_sec"] = older["played_sec"]
            if merged["pct"] is None and older["pct"] is not None:
                merged["pct"] = older["pct"]
            if not merged["raw_prog"] and older["raw_prog"]:
                merged["raw_prog"] = older["raw_prog"]
            deduped[dkey] = merged
        else:
            deduped[dkey] = item

    if not deduped:
        raise cs.Failure("empty")

    rows = []
    for dkey, it in deduped.items():
        lines = []
        if it["album_title"]:
            aid_suffix = f" ({it['album_id']})" if it["album_id"] else ""
            lines.append(f"专辑：{it['album_title']}{aid_suffix}")
        elif it["album_id"]:
            lines.append(f"专辑ID：{it['album_id']}")
        if it["track_title"]:
            tid_suffix = f" ({it['track_id']})" if it["track_id"] else ""
            lines.append(f"单集：{it['track_title']}{tid_suffix}")
        elif it["track_id"]:
            lines.append(f"单集ID：{it['track_id']}")
        if it["anchor"]:
            lines.append(f"主播：{it['anchor']}")
        if it["duration_sec"]:
            lines.append(f"时长：{_format_duration_seconds(it['duration_sec'])}")
        prog_line = _xima_format_progress_line(
            it["played_sec"], it["pct"], it["raw_prog"], it["duration_sec"]
        )
        if prog_line:
            lines.append(prog_line)
        if it["url"]:
            lines.append(f"链接：{it['url']}")
        if it["summary"]:
            lines.append(f"简介：{it['summary'][:2000]}")

        label_prefix = "喜马拉雅收听" if it["track_title"] or it["track_id"] else "喜马拉雅订阅"
        display_title = it["track_title"] or it["album_title"] or it["track_id"] or it["album_id"]
        rows.append(
            cs.entry(
                f"ximalaya:{dkey}",
                it["stamp"],
                f"{label_prefix} · {display_title}",
                "\n".join(lines) or display_title,
                mine=1,
            )
        )
    return rows


# ---------------------------------------------------------------------------
# 3. Baidu Netdisk Adapter (`baidu_netdisk_sync`)
# ---------------------------------------------------------------------------

_BAIDU_MCP_DEFAULT_URL = "https://mcp-pan.baidu.com/sse"
_BAIDU_XPAN_LIST_URL = "https://pan.baidu.com/rest/2.0/xpan/file"

# Strict read-only allowlist for Baidu Netdisk MCP: 9 official read tools + legacy aliases
_BAIDU_READONLY_TOOL_RE = re.compile(
    r"^(?:(?:baidu|pan|netdisk|xpan)[_-])?(?:"
    r"file_list|file_doc_list|file_image_list|file_video_list|file_meta|"
    r"file_keyword_search|file_semantics_search|user_info|get_quota|"
    r"doc_list|search"
    r")$",
    re.IGNORECASE,
)
# Explicit write/mutating verbs that MUST always be classified as `write`
_BAIDU_WRITE_TOOL_RE = re.compile(
    r"(?:^|[_-])("
    r"upload|create|mkdir|make|share|sharelink|link|move|copy|rename|delete|del|remove|rm|"
    r"write|edit|update|modify|put|post|transfer|save|offline|recycle|"
    r"restore|clear|filemanager|set|grant|revoke|batch|lock|refund|issue|cancel|login|like|cookie|claim|redeem|points"
    r")(?:$|[_-])",
    re.IGNORECASE,
)


def baidu_netdisk_classify_tool_risk(tool_or_name) -> str:
    """Strictly classify Baidu Netdisk MCP tool risk.

    Only explicit official read-only tools (without destructive annotations or
    write descriptions) are classified as `read`. Any make_dir/file_del/
    file_sharelink_set/file_upload_*/upload/create/share/link/move/copy/rename/
    delete or unknown tool is strictly classified as `write`.
    """
    desc = ""
    if isinstance(tool_or_name, dict):
        name = str(tool_or_name.get("name") or "").strip()
        desc = str(tool_or_name.get("description") or "").strip()
        ann = tool_or_name.get("annotations") if isinstance(tool_or_name.get("annotations"), dict) else {}
        if ann.get("destructiveHint") is True:
            return "write"
        if ann.get("readOnlyHint") is False:
            return "write"
    else:
        name = str(tool_or_name or "").strip()

    if not name:
        return "write"
    norm = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    if _BAIDU_WRITE_TOOL_RE.search(norm):
        return "write"
    if desc:
        clean_d = re.sub(
            r"\b(?:does\s+not|cannot|can't|never|without|no|read[-\s]?only)\s+[a-z0-9\s,/\-]{0,36}",
            " ",
            desc,
            flags=re.IGNORECASE,
        )
        clean_d = re.sub(r"(?:不会|不可|不能|禁止|无需|免|无|非)[^，。；;\n]{0,20}", " ", clean_d)
        if _BAIDU_WRITE_TOOL_RE.search(re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", clean_d).lower()):
            return "write"
        if re.search(r"(?:删除|上传|分享|创建目录|新建文件夹|修改|写入|移动|重命名)", clean_d):
            return "write"
    if _BAIDU_READONLY_TOOL_RE.fullmatch(norm):
        return "read"
    # Default-deny: any tool outside the explicit read-only allowlist is write-gated
    return "write"


def _baidu_reclassify_mcp_tools(mcp_tools: list[tuple]) -> list[tuple]:
    reclassified = []
    for name, desc, schema_json, digest, orig_risk in mcp_tools:
        strict_risk = "write" if orig_risk == "write" else baidu_netdisk_classify_tool_risk({"name": name, "description": desc})
        reclassified.append((name, desc, schema_json, digest, strict_risk))
    return reclassified


def _baidu_build_mcp_catalog_row(cs, host: str, proto_label: str, mcp_tools: list[tuple], now_iso: str):
    read_count = sum(1 for t in mcp_tools if t[4] == "read")
    write_count = len(mcp_tools) - read_count
    lines = [
        f"服务：百度网盘官方 MCP ({host})",
        f"协议：{proto_label} ({cs.MCP_PROTOCOL_VERSION})",
        f"已发现工具：{len(mcp_tools)} 个（只读放行 {read_count} 个 · 写/分享/删除受门禁拦截 {write_count} 个）",
        "安全策略：仅官方只读工具（file_list/file_doc_list/file_image_list/file_video_list/file_meta/file_keyword_search/file_semantics_search/user_info/get_quota）放行；make_dir/file_del/file_sharelink_set/file_upload_* 等写入工具强制标为 write。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())
    return cs.entry(
        "baidu-netdisk:catalog",
        now_iso,
        f"百度网盘 MCP · 已连接（{read_count} 只读 / {write_count} 写入门禁）",
        "\n".join(lines),
    )


def _baidu_remote_mcp_rpc(
    cs,
    endpoint: str,
    headers: dict[str, str],
    method: str,
    *,
    params: dict | None = None,
    session_id: str | None = None,
    transport_raw=None,
    disable_sampling: bool = False,
    request_id: int = 1,
    protocol_version: str | None = None,
):
    _validate_https_host(cs, endpoint, _BAIDU_MCP_HOSTS)
    is_notification = method.startswith("notifications/")
    req_id = None if is_notification else request_id
    payload: dict = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        payload["id"] = req_id
    if params is not None and not (is_notification and params == {}):
        payload["params"] = params
    if disable_sampling and method == "initialize":
        p_dict = dict(payload.get("params") or {})
        caps = dict(p_dict.get("capabilities") or {})
        caps.pop("sampling", None)
        p_dict["capabilities"] = caps
        payload["params"] = p_dict

    req_headers = dict(headers or {})
    req_headers["Accept"] = "application/json, text/event-stream"
    req_headers["Content-Type"] = "application/json"
    if method != "initialize":
        req_headers["MCP-Protocol-Version"] = str(protocol_version or cs.MCP_PROTOCOL_VERSION)
    if session_id:
        req_headers["Mcp-Session-Id"] = session_id

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    status, resp_headers, raw = _fetch_https_raw(
        cs, endpoint, req_headers, _BAIDU_MCP_HOSTS, body=body, method="POST", transport_raw=transport_raw
    )
    new_session = cs._header(resp_headers, "Mcp-Session-Id") or session_id

    if is_notification and status in (202, 204, 400, 404, 405, 501):
        return None, new_session
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status >= 400:
        raise cs.Failure("api")

    raw = cs._maybe_gunzip(raw, resp_headers)
    if is_notification and (not raw or not raw.strip()):
        return None, new_session

    ctype = cs._header(resp_headers, "Content-Type").lower()
    if "text/event-stream" in ctype:
        frame = cs._parse_sse_jsonrpc(raw, req_id=req_id)
    else:
        if not raw or not raw.strip():
            if is_notification:
                return None, new_session
            raise cs.Failure("format")
        try:
            frame = json.loads(raw)
        except ValueError:
            if b"data:" in raw:
                frame = cs._parse_sse_jsonrpc(raw, req_id=req_id)
            else:
                raise cs.Failure("format") from None

    if not isinstance(frame, dict):
        raise cs.Failure("format")
    if frame.get("error"):
        err = frame["error"]
        code = err.get("code") if isinstance(err, dict) else None
        msg = str(err.get("message", "") if isinstance(err, dict) else err).lower()
        if code in (-32001, -32002, 401, 403) or "unauth" in msg or "invalid token" in msg or "forbidden" in msg:
            raise cs.Failure("auth")
        if code == 429 or "rate" in msg:
            raise cs.Failure("rate")
        raise cs.Failure("api")
    return frame.get("result"), new_session


def _baidu_remote_mcp_handshake(cs, endpoint: str, token: str, *, transport_raw=None):
    p = _validate_https_host(cs, endpoint, _BAIDU_MCP_HOSTS)
    if not (p.path.startswith("/sse") or p.path.startswith("/mcp")) or ".." in p.path:
        raise cs.Failure("destination")
    bare = cs._strip_bearer(token)
    is_sse = p.path.rstrip("/").lower().endswith("/sse")

    if is_sse:
        # Official Baidu Netdisk MCP at https://mcp-pan.baidu.com/sse?access_token=...
        q_pairs = [(k, v) for k, v in url.parse_qsl(p.query, keep_blank_values=True) if k.lower() != "access_token"]
        q_pairs.append(("access_token", bare))
        sse_url = url.urlunsplit((p.scheme, p.netloc, p.path, url.urlencode(q_pairs), ""))
        res_map = cs._mcp_legacy_sse_exchange(
            sse_url,
            {},
            [
                (
                    "initialize",
                    {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "Oddot", "version": "1.0.0"},
                    },
                    1,
                ),
                ("notifications/initialized", None, None),
                ("tools/list", {}, 2),
            ],
            transport_raw=transport_raw,
            allow_local=False,
        )
        list_res = res_map.get(2)
        if not isinstance(list_res, dict) or not isinstance(list_res.get("tools"), list):
            raise cs.Failure("format")
        tools = list_res["tools"]
        proto_label = "官方远程 Legacy HTTP+SSE MCP"
    else:
        headers = {"Authorization": "Bearer " + bare}
        init_params = {
            "protocolVersion": cs.MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "Oddot", "version": "1.0.0"},
        }
        init_res, session_id = _baidu_remote_mcp_rpc(
            cs,
            endpoint,
            headers,
            "initialize",
            params=init_params,
            session_id=None,
            transport_raw=transport_raw,
            disable_sampling=True,
            request_id=1,
        )
        neg_ver = (
            str(init_res.get("protocolVersion") or cs.MCP_PROTOCOL_VERSION).strip()
            if isinstance(init_res, dict)
            else cs.MCP_PROTOCOL_VERSION
        )
        _, session_id = _baidu_remote_mcp_rpc(
            cs,
            endpoint,
            headers,
            "notifications/initialized",
            params=None,
            session_id=session_id,
            transport_raw=transport_raw,
            protocol_version=neg_ver,
        )

        tools = []
        cursor = None
        for page_idx in range(5):
            params = {"cursor": cursor} if cursor else {}
            res, session_id = _baidu_remote_mcp_rpc(
                cs,
                endpoint,
                headers,
                "tools/list",
                params=params,
                session_id=session_id,
                transport_raw=transport_raw,
                request_id=2 + page_idx,
                protocol_version=neg_ver,
            )
            if not isinstance(res, dict) or not isinstance(res.get("tools"), list):
                raise cs.Failure("format")
            tools.extend(res["tools"])
            cursor = res.get("nextCursor")
            if not cursor:
                break
        proto_label = "官方远程 Streamable HTTP MCP"

    mcp_tools = []
    seen = set()
    for t in tools:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        desc = str(t.get("description") or "").strip()[:4000]
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        schema_json, digest = cs._mcp_tool_digest(name, desc, schema)
        risk = baidu_netdisk_classify_tool_risk(t)
        mcp_tools.append((name, desc, schema_json, digest, risk))

    now_iso = _now_iso()
    cat_row = _baidu_build_mcp_catalog_row(cs, p.netloc, proto_label, mcp_tools, now_iso)
    return [cat_row], mcp_tools


def _baidu_parse_folder_scope(cs, raw_scope: str) -> str:
    """Validate user-selected Baidu Netdisk folder. Rejects `*`, `..`, and unexplicit root `/`."""
    s = str(raw_scope or "").strip()
    allow_root = False
    if "|" in s:
        parts = [p.strip() for p in s.split("|") if p.strip()]
        folder_part = ""
        for p in parts:
            pl = p.lower()
            if pl in ("allow_root=1", "allow_root=true", "allow_root"):
                allow_root = True
            elif not folder_part:
                folder_part = p
        s = folder_part

    for prefix in ("openapi:", "dir=", "folder="):
        if s.lower().startswith(prefix):
            s = s[len(prefix) :].strip()
            break
    if s.lower().startswith("allow_root:"):
        allow_root = True
        s = s[len("allow_root:") :].strip()

    if not s or "*" in s or "?" in s or "\x00" in s or "//" in s:
        raise cs.Failure("scope")
    if not s.startswith("/"):
        raise cs.Failure("scope")
    segments = [seg for seg in s.split("/") if seg]
    if any(seg in (".", "..") for seg in segments):
        raise cs.Failure("scope")
    if not segments:
        if not allow_root:
            raise cs.Failure("scope")
        return "/"
    return "/" + "/".join(segments)


def _baidu_rows_from_file_list(cs, items: list[dict], folder_label: str, source_tag: str, now_iso: str) -> list[tuple]:
    deduped: dict[str, tuple] = {}
    for idx, f in enumerate(items[:1000]):
        if not isinstance(f, dict):
            continue
        name = str(f.get("server_filename") or f.get("name") or f.get("filename") or f.get("title") or "").strip()
        fpath = str(f.get("path") or "").strip()
        if not name and fpath:
            name = fpath.rstrip("/").rsplit("/", 1)[-1]
        if not name and not fpath:
            continue
        fs_id = str(f.get("fs_id") or f.get("id") or "").strip()
        key = fs_id or hashlib.sha256(f"{fpath or name}".encode("utf-8")).hexdigest()[:16]
        is_dir = bool(f.get("isdir") in (1, True, "1", "true"))
        size_val = f.get("size")
        stamp = cs._safe_stamp(
            f.get("server_mtime") or f.get("local_mtime") or f.get("mtime") or f.get("updated_at"),
            now_iso,
        )
        lines = [
            f"目录范围：{folder_label}",
            f"类型：{'文件夹' if is_dir else '文件'}",
        ]
        if fpath:
            lines.append(f"网盘路径：{fpath}")
        if fs_id:
            lines.append(f"FS_ID：{fs_id}")
        if not is_dir and isinstance(size_val, int) and size_val >= 0:
            lines.append(f"大小：{size_val} B")
        summary = str(f.get("summary") or f.get("snippet") or f.get("note") or "").strip()
        if summary:
            lines.append(summary[:3000])
        deduped[key] = cs.entry(
            f"baidu-netdisk:{source_tag}:{key}",
            stamp,
            f"百度网盘 · {name or key}",
            "\n".join(lines),
            mine=1,
        )
    return list(deduped.values())


def baidu_netdisk_sync(cs, token="", scope="", *, transport_raw=None):
    """Sync Baidu Netdisk via Official MCP (local/remote), folder-scoped Read-Only OpenAPI, or local JSON snapshot.

    Returns (rows, mcp_tools) where mcp_tools is a list of strictly risk-classified tool tuples
    in MCP modes, or None in OpenAPI / local JSON snapshot modes.
    """
    now_iso = _now_iso()
    raw_scope = str(scope or "").strip()
    raw_token = str(token or "").strip()

    _reject_non_http_uri_scheme(cs, raw_scope)

    # Mode 1B: Remote official Baidu Netdisk MCP (https://mcp-pan.baidu.com/sse)
    if raw_scope.lower().startswith("https://mcp-pan.baidu.com"):
        return _baidu_remote_mcp_handshake(cs, raw_scope, raw_token, transport_raw=transport_raw)

    if raw_scope.lower() in ("mcp", "remote", "remote-mcp") or (not raw_scope and raw_token):
        return _baidu_remote_mcp_handshake(cs, _BAIDU_MCP_DEFAULT_URL, raw_token, transport_raw=transport_raw)

    # Mode 1A: Local/LAN official Baidu Netdisk MCP proxy
    if raw_scope.lower().startswith(("http://", "https://")):
        cs._validate_local_or_lan_uri(raw_scope, allow_public_https=False)
        headers = cs._optional_bearer_headers(raw_token)
        _, raw_tools = cs._mcp_local_handshake_and_catalog(
            "baidu-netdisk", raw_scope, headers, "百度网盘官方 MCP", transport_raw=transport_raw
        )
        strict_tools = _baidu_reclassify_mcp_tools(raw_tools)
        host = url.urlsplit(raw_scope).netloc
        cat_row = _baidu_build_mcp_catalog_row(cs, host, "本机/局域网 Streamable HTTP MCP", strict_tools, now_iso)
        return [cat_row], strict_tools

    # Mode 2B: Local JSON / JSONL directory snapshot (when scope is local file/dir or empty without token)
    _explicit_cloud_folder = (
        raw_scope in ("/", "*", "/*")
        or raw_scope.lower().startswith(("dir=", "folder=", "openapi:", "allow_root:"))
        or (raw_scope.startswith("/") and "*" in raw_scope)
    )
    is_local_snapshot = (not _explicit_cloud_folder) and (
        (not raw_scope and not raw_token)
        or (
            bool(raw_scope)
            and (
                Path(raw_scope).expanduser().suffix.lower() in (".json", ".jsonl", ".ndjson")
                or Path(raw_scope).expanduser().is_symlink()
                or (
                    not raw_token
                    and _looks_like_path_or_local_file(raw_scope, (".json", ".jsonl", ".ndjson"))
                )
            )
        )
    )
    if is_local_snapshot:
        files = _resolve_local_files(cs, raw_scope, "baidu-netdisk", (".json", ".jsonl", ".ndjson"))
        all_items: list[dict] = []
        folder_label = "本地网盘目录快照"
        for fpath in files:
            text = _read_text_safe(cs, fpath)
            if fpath.suffix.lower() in (".jsonl", ".ndjson"):
                for line in text.splitlines():
                    s = line.strip()
                    if not s:
                        continue
                    try:
                        obj = json.loads(s)
                    except ValueError:
                        raise cs.Failure("format") from None
                    if not isinstance(obj, dict):
                        raise cs.Failure("format")
                    if obj.get("_type") != "header":
                        all_items.append(obj)
            else:
                try:
                    parsed = json.loads(text)
                except ValueError:
                    raise cs.Failure("format") from None
                if isinstance(parsed, list):
                    all_items.extend(x for x in parsed if isinstance(x, dict))
                elif isinstance(parsed, dict):
                    if isinstance(parsed.get("dir"), str) and parsed["dir"].strip():
                        folder_label = parsed["dir"].strip()
                    elif isinstance(parsed.get("folder"), str) and parsed["folder"].strip():
                        folder_label = parsed["folder"].strip()
                    for k in ("list", "files", "items", "records", "data"):
                        if isinstance(parsed.get(k), list):
                            all_items.extend(x for x in parsed[k] if isinstance(x, dict))
                            break
                    else:
                        if any(k in parsed for k in ("server_filename", "path", "fs_id", "name")):
                            all_items.append(parsed)
                else:
                    raise cs.Failure("format")
        rows = _baidu_rows_from_file_list(cs, all_items, folder_label, "local", now_iso)
        if not rows:
            raise cs.Failure("empty")
        return rows, None

    # Mode 2A: Folder-scoped strictly Read-Only OpenAPI (`method=list` only)
    folder = _baidu_parse_folder_scope(cs, raw_scope)
    bare = cs._strip_bearer(raw_token)
    query = url.urlencode(
        {
            "method": "list",
            "dir": folder,
            "access_token": bare,
            "limit": 100,
            "web": 1,
        }
    )
    uri = f"{_BAIDU_XPAN_LIST_URL}?{query}"
    headers = {"Accept": "application/json", "User-Agent": "Oddot/1.0"}
    resp = _https_json_call(cs, uri, headers, _BAIDU_API_HOSTS, method="GET", transport_raw=transport_raw)
    if not isinstance(resp, dict):
        raise cs.Failure("format")
    errno = resp.get("errno")
    if errno not in (None, 0, "0"):
        e_str = str(errno)
        if e_str in ("-6", "110", "111", "401", "403"):
            raise cs.Failure("auth")
        if e_str in ("31034", "429"):
            raise cs.Failure("rate")
        if e_str in ("-9", "31066", "31023", "-7", "2"):
            raise cs.Failure("scope")
        raise cs.Failure("api")

    raw_list = resp.get("list") if isinstance(resp.get("list"), list) else []
    rows = _baidu_rows_from_file_list(cs, raw_list, folder, "file", now_iso)
    if not rows:
        rows = [
            cs.entry(
                "baidu-netdisk:ready",
                now_iso,
                f"百度网盘 · 目录为空（{folder}）",
                f"只读目录范围：{folder}\n当前目录下暂无文件。",
                mine=1,
            )
        ]
    return rows, None


# ---------------------------------------------------------------------------
# 4. NetEase Cloud Music Adapter (`netease_music_sync`)
# ---------------------------------------------------------------------------

_NCM_SONG_ID_RE = re.compile(r"music\.163\.com/(?:#/)?song\?[^#\s]*\bid=(\d+)", re.IGNORECASE)
_M3U_EXTINF_RE = re.compile(r"^#EXTINF\s*:\s*(-?\d+(?:\.\d+)?)\s*(?:[^,]*?),\s*(.*)$", re.IGNORECASE)


def _ncm_format_artists(raw_artists) -> str:
    if not raw_artists:
        return ""
    if isinstance(raw_artists, str):
        return raw_artists.strip()
    if isinstance(raw_artists, dict):
        return str(raw_artists.get("name") or "").strip()
    if isinstance(raw_artists, list):
        names = []
        for a in raw_artists:
            if isinstance(a, dict):
                n = str(a.get("name") or a.get("artist") or "").strip()
            else:
                n = str(a or "").strip()
            if n and n not in names:
                names.append(n)
        return " / ".join(names)
    return ""


def _ncm_format_album(raw_album) -> str:
    if isinstance(raw_album, dict):
        return str(raw_album.get("name") or raw_album.get("title") or "").strip()
    return str(raw_album or "").strip()


def _ncm_parse_m3u8(text: str, path: Path) -> tuple[dict, list[dict]]:
    playlist_name = path.stem
    playlist_id = "m3u_" + hashlib.sha256(path.name.encode("utf-8")).hexdigest()[:12]
    tracks: list[dict] = []

    pending_dur: int | None = None
    pending_artist = ""
    pending_title = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.upper().startswith("#EXTM3U"):
            continue
        if line.upper().startswith("#PLAYLIST:"):
            pname = line.split(":", 1)[1].strip()
            if pname:
                playlist_name = pname
            continue
        if line.upper().startswith("#EXTINF:"):
            m = _M3U_EXTINF_RE.match(line)
            if m:
                try:
                    d_val = int(round(float(m.group(1))))
                    pending_dur = d_val if d_val > 0 else None
                except ValueError:
                    pending_dur = None
                label = m.group(2).strip()
                if " - " in label:
                    a_part, t_part = label.split(" - ", 1)
                    pending_artist = a_part.strip()
                    pending_title = t_part.strip()
                else:
                    pending_artist = ""
                    pending_title = label
            continue
        if line.startswith("#"):
            continue

        # Media URI or local file path line
        track_id = ""
        m_id = _NCM_SONG_ID_RE.search(line)
        if m_id:
            track_id = m_id.group(1)
        title = pending_title
        artist = pending_artist
        if not title:
            leaf = line.rstrip("/").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
            stem = leaf.rsplit(".", 1)[0] if "." in leaf else leaf
            title = url.unquote(stem).strip() or line
        if not track_id:
            track_id = "m3u_" + hashlib.sha256(f"{artist}:{title}:{line}".encode("utf-8")).hexdigest()[:14]

        tracks.append(
            {
                "playlist_id": playlist_id,
                "playlist_name": playlist_name,
                "track_id": track_id,
                "name": title,
                "artist": artist,
                "duration_sec": pending_dur,
                "url": line if line.startswith("https://") else "",
            }
        )
        pending_dur = None
        pending_artist = ""
        pending_title = ""

    pl_meta = {"id": playlist_id, "name": playlist_name, "description": "", "tags": []}
    return pl_meta, tracks


def _ncm_load_file(cs, path: Path) -> tuple[dict[str, dict], list[dict], list[dict], dict | None]:
    """Return (playlists_meta, track_records, daily_recs, liked_summary)."""
    text = _read_text_safe(cs, path)
    suffix = path.suffix.lower()
    playlists_meta: dict[str, dict] = {}
    tracks: list[dict] = []
    daily_recs: list[dict] = []
    liked_summary: dict | None = None

    if suffix in (".m3u8", ".m3u"):
        pl_meta, m3u_tracks = _ncm_parse_m3u8(text, path)
        playlists_meta[pl_meta["id"]] = pl_meta
        tracks.extend(m3u_tracks)
        return playlists_meta, tracks, daily_recs, liked_summary

    if suffix == ".csv":
        default_pl_id = "csv_" + hashlib.sha256(path.name.encode("utf-8")).hexdigest()[:12]
        default_pl_name = path.stem
        for row in csv.DictReader(io.StringIO(text)):
            clean = {
                str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k is not None
            }
            if not any(clean.values()):
                continue
            pl_id = str(clean.get("playlist_id") or clean.get("歌单ID") or default_pl_id).strip()
            pl_name = str(clean.get("playlist_name") or clean.get("playlist") or clean.get("歌单") or clean.get("歌单名称") or default_pl_name).strip()
            playlists_meta.setdefault(pl_id, {"id": pl_id, "name": pl_name, "description": "", "tags": []})
            tracks.append(
                {
                    "playlist_id": pl_id,
                    "playlist_name": pl_name,
                    "track_id": clean.get("track_id") or clean.get("song_id") or clean.get("id") or clean.get("歌曲ID") or "",
                    "name": clean.get("track_name") or clean.get("song_name") or clean.get("title") or clean.get("name") or clean.get("歌曲") or clean.get("歌名") or clean.get("歌曲名") or "",
                    "artist": clean.get("artist") or clean.get("artists") or clean.get("singer") or clean.get("歌手") or clean.get("艺人") or "",
                    "album": clean.get("album") or clean.get("album_name") or clean.get("专辑") or "",
                    "duration": clean.get("duration") or clean.get("duration_sec") or clean.get("时长") or "",
                    "duration_ms": clean.get("duration_ms") or "",
                    "updated_at": clean.get("added_at") or clean.get("updated_at") or clean.get("time") or clean.get("收藏时间") or "",
                }
            )
        return playlists_meta, tracks, daily_recs, liked_summary

    def _consume_object(obj: dict, fallback_pl_id: str, fallback_pl_name: str):
        nonlocal liked_summary
        rec_type = str(obj.get("record_type") or obj.get("_type") or "").strip().lower()
        if rec_type == "header":
            return
        if rec_type in ("liked_summary", "preference_summary") or (
            isinstance(obj.get("liked_summary"), dict) and not obj.get("playlists") and not obj.get("tracks")
        ):
            liked_summary = obj.get("liked_summary") if isinstance(obj.get("liked_summary"), dict) else obj
            return

        if isinstance(obj.get("liked_summary"), dict):
            liked_summary = obj["liked_summary"]
        elif isinstance(obj.get("preference_summary"), dict):
            liked_summary = obj["preference_summary"]

        if isinstance(obj.get("daily_recommendations"), list):
            for dr in obj["daily_recommendations"]:
                if isinstance(dr, dict):
                    daily_recs.append(dr)
        if isinstance(obj.get("daily_songs"), list):
            for dr in obj["daily_songs"]:
                if isinstance(dr, dict):
                    daily_recs.append(dr)
        if isinstance(obj.get("dailySongs"), list):
            for dr in obj["dailySongs"]:
                if isinstance(dr, dict):
                    daily_recs.append(dr)
        if isinstance(obj.get("data"), dict) and isinstance(obj["data"].get("dailySongs"), list):
            for dr in obj["data"]["dailySongs"]:
                if isinstance(dr, dict):
                    daily_recs.append(dr)

        if isinstance(obj.get("playlist"), dict) and not obj.get("playlists"):
            pl = obj["playlist"]
            pl_id = str(pl.get("id") or pl.get("playlist_id") or fallback_pl_id).strip()
            pl_name = str(pl.get("name") or pl.get("title") or fallback_pl_name).strip()
            playlists_meta[pl_id] = {
                "id": pl_id,
                "name": pl_name,
                "description": str(pl.get("description") or "").strip(),
                "tags": _clean_tags(pl.get("tags")),
                "updated_at": pl.get("updateTime") or pl.get("updated_at") or pl.get("trackUpdateTime"),
            }
            for tr in pl.get("tracks") or pl.get("songs") or []:
                if isinstance(tr, dict):
                    tr_copy = dict(tr)
                    tr_copy["playlist_id"] = pl_id
                    tr_copy["playlist_name"] = pl_name
                    tracks.append(tr_copy)
            return

        if isinstance(obj.get("playlists"), list):
            for pl in obj["playlists"]:
                if not isinstance(pl, dict):
                    continue
                pl_id = str(pl.get("id") or pl.get("playlist_id") or "").strip()
                pl_name = str(pl.get("name") or pl.get("title") or pl_id or "未命名歌单").strip()
                if not pl_id:
                    pl_id = "pl_" + hashlib.sha256(pl_name.encode("utf-8")).hexdigest()[:12]
                playlists_meta[pl_id] = {
                    "id": pl_id,
                    "name": pl_name,
                    "description": str(pl.get("description") or "").strip(),
                    "tags": _clean_tags(pl.get("tags")),
                    "updated_at": pl.get("updateTime") or pl.get("updated_at") or pl.get("trackUpdateTime"),
                }
                for tr in pl.get("tracks") or pl.get("songs") or []:
                    if isinstance(tr, dict):
                        tr_copy = dict(tr)
                        tr_copy["playlist_id"] = pl_id
                        tr_copy["playlist_name"] = pl_name
                        tracks.append(tr_copy)
            return

        if rec_type in ("daily_recommend", "daily_recommendation"):
            daily_recs.append(obj)
            return

        if isinstance(obj.get("tracks"), list) or isinstance(obj.get("songs"), list):
            pl_id = str(obj.get("id") or obj.get("playlist_id") or fallback_pl_id).strip()
            pl_name = str(obj.get("name") or obj.get("playlist_name") or obj.get("title") or fallback_pl_name).strip()
            playlists_meta[pl_id] = {
                "id": pl_id,
                "name": pl_name,
                "description": str(obj.get("description") or "").strip(),
                "tags": _clean_tags(obj.get("tags")),
                "updated_at": obj.get("updateTime") or obj.get("updated_at"),
            }
            for tr in obj.get("tracks") or obj.get("songs") or []:
                if isinstance(tr, dict):
                    tr_copy = dict(tr)
                    tr_copy.setdefault("playlist_id", pl_id)
                    tr_copy.setdefault("playlist_name", pl_name)
                    tracks.append(tr_copy)
            return

        # Single flat track record
        if any(k in obj for k in ("track_id", "song_id", "name", "title", "track_name")):
            pl_id = str(obj.get("playlist_id") or fallback_pl_id).strip()
            pl_name = str(obj.get("playlist_name") or fallback_pl_name).strip()
            playlists_meta.setdefault(pl_id, {"id": pl_id, "name": pl_name, "description": "", "tags": []})
            tr_copy = dict(obj)
            tr_copy.setdefault("playlist_id", pl_id)
            tr_copy.setdefault("playlist_name", pl_name)
            tracks.append(tr_copy)

    fallback_id = "pl_" + hashlib.sha256(path.name.encode("utf-8")).hexdigest()[:12]
    fallback_name = path.stem

    if suffix in (".jsonl", ".ndjson"):
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                raise cs.Failure("format") from None
            if not isinstance(obj, dict):
                raise cs.Failure("format")
            _consume_object(obj, fallback_id, fallback_name)
        return playlists_meta, tracks, daily_recs, liked_summary

    # JSON
    try:
        parsed = json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None

    if isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, dict):
                _consume_object(item, fallback_id, fallback_name)
    elif isinstance(parsed, dict):
        _consume_object(parsed, fallback_id, fallback_name)
    else:
        raise cs.Failure("format")
    return playlists_meta, tracks, daily_recs, liked_summary


def _ncm_parse_duration(tr: dict) -> str:
    if tr.get("duration_sec") not in (None, ""):
        return _format_duration_seconds(tr.get("duration_sec"))
    for ms_key in ("duration_ms", "dt"):
        val = tr.get(ms_key)
        if val not in (None, "") and not isinstance(val, bool):
            dur = _safe_duration_from_ms(val)
            if dur:
                return dur
    raw_d = tr.get("duration")
    if raw_d not in (None, "") and not isinstance(raw_d, bool):
        s = str(raw_d).strip()
        if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", s):
            return s
        try:
            num = float(s)
            if num == num and num != float("inf") and num > 0:
                return _format_duration_seconds(num / 1000.0 if num > 10000 else num)
        except ValueError:
            pass
    return ""


_NCM_FORBIDDEN_PATH_SEG_RE = re.compile(
    r"(?:^|/)(?:play|playback|like|unlike|subscribe|create|delete|update|comment)(?:/|$)",
    re.IGNORECASE,
)


def netease_music_sync(cs, token="", scope="", *, transport_raw=None):
    """Sync NetEase Cloud Music read-only metadata from ncm-cli JSON/JSONL or CSV/JSON/M3U8 exports.

    Strictly read-only (playback and write/like/playlist mutations disabled).
    Deduplicates tracks by (playlist_id, track_id).
    """
    now_iso = _now_iso()
    raw_scope = str(scope or "").strip()

    _reject_non_http_uri_scheme(cs, raw_scope)

    if raw_scope.lower().startswith(("http://", "https://")):
        # Strictly reject non-allowlisted hosts or write/playback URL segments
        p = _validate_https_host(cs, raw_scope, _NETEASE_HOSTS)
        low_path = p.path.lower()
        if _NCM_FORBIDDEN_PATH_SEG_RE.search(low_path):
            raise cs.Failure("destination")
        bare = cs._strip_bearer(token)
        headers = {"Authorization": "Bearer " + bare, "Accept": "application/json", "User-Agent": "Oddot/1.0"}
        resp = _https_json_call(cs, raw_scope, headers, _NETEASE_HOSTS, method="GET", transport_raw=transport_raw)
        if not isinstance(resp, dict):
            raise cs.Failure("format")
        # Convert partner response through the same read-only normalizer
        playlists_meta: dict[str, dict] = {}
        raw_tracks: list[dict] = []
        raw_daily: list[dict] = []
        liked_summary: dict | None = resp.get("liked_summary") if isinstance(resp.get("liked_summary"), dict) else None
        for pl in resp.get("playlists") or []:
            if isinstance(pl, dict):
                pid = str(pl.get("id") or pl.get("playlist_id") or "partner").strip()
                pname = str(pl.get("name") or pid).strip()
                playlists_meta[pid] = {
                    "id": pid,
                    "name": pname,
                    "description": str(pl.get("description") or "").strip(),
                    "tags": _clean_tags(pl.get("tags")),
                    "updated_at": pl.get("updateTime") or pl.get("updated_at"),
                }
                for tr in pl.get("tracks") or []:
                    if isinstance(tr, dict):
                        tc = dict(tr)
                        tc["playlist_id"] = pid
                        tc["playlist_name"] = pname
                        raw_tracks.append(tc)
        for dr in resp.get("daily_recommendations") or []:
            if isinstance(dr, dict):
                raw_daily.append(dr)
    else:
        files = _resolve_local_files(
            cs, raw_scope, "netease-music", (".json", ".jsonl", ".ndjson", ".csv", ".m3u8", ".m3u")
        )
        playlists_meta = {}
        raw_tracks = []
        raw_daily = []
        liked_summary = None
        for fpath in files:
            p_meta, f_tracks, f_daily, f_liked = _ncm_load_file(cs, fpath)
            playlists_meta.update(p_meta)
            raw_tracks.extend(f_tracks)
            raw_daily.extend(f_daily)
            if f_liked is not None:
                liked_summary = f_liked

    # Deduplicate by (playlist_id, track_id)
    dedup_tracks: dict[tuple[str, str], dict] = {}
    tracks_by_playlist: dict[str, list[dict]] = defaultdict(list)

    for idx, tr in enumerate(raw_tracks[:3000]):
        if not isinstance(tr, dict):
            continue
        pl_id = str(tr.get("playlist_id") or "default").strip()
        pl_name = str(
            tr.get("playlist_name")
            or (playlists_meta.get(pl_id) or {}).get("name")
            or pl_id
        ).strip()
        t_name = str(tr.get("name") or tr.get("track_name") or tr.get("title") or "").strip()
        artist = _ncm_format_artists(tr.get("artists") if tr.get("artists") is not None else tr.get("ar") or tr.get("artist"))
        album = _ncm_format_album(tr.get("album") if tr.get("album") is not None else tr.get("al"))
        track_id = str(tr.get("track_id") or tr.get("id") or tr.get("song_id") or "").strip()
        if not t_name and not track_id:
            continue
        if not track_id:
            track_id = "t_" + hashlib.sha256(f"{t_name}:{artist}:{album}".encode("utf-8")).hexdigest()[:14]

        key = (pl_id, track_id)
        if key in dedup_tracks:
            # Merge missing metadata on duplicate (playlist_id, track_id)
            prev = dedup_tracks[key]
            if not prev["artist"] and artist:
                prev["artist"] = artist
            if not prev["album"] and album:
                prev["album"] = album
            continue

        dur = _ncm_parse_duration(tr)
        stamp = cs._safe_stamp(
            tr.get("updated_at")
            or tr.get("added_at")
            or tr.get("publishTime")
            or (playlists_meta.get(pl_id) or {}).get("updated_at"),
            now_iso,
        )
        link = str(tr.get("url") or "").strip()
        if not link and re.fullmatch(r"\d{4,16}", track_id):
            link = f"https://music.163.com/song?id={track_id}"
        rec = {
            "playlist_id": pl_id,
            "playlist_name": pl_name,
            "track_id": track_id,
            "name": t_name or track_id,
            "artist": artist,
            "album": album,
            "duration": dur,
            "stamp": stamp,
            "url": link,
        }
        dedup_tracks[key] = rec
        tracks_by_playlist[pl_id].append(rec)

    # Deduplicate daily recommendations by ("daily_recommendations", track_id)
    dedup_daily: dict[str, dict] = {}
    for idx, dr in enumerate(raw_daily[:200]):
        if not isinstance(dr, dict):
            continue
        t_name = str(dr.get("name") or dr.get("track_name") or dr.get("title") or "").strip()
        artist = _ncm_format_artists(dr.get("artists") if dr.get("artists") is not None else dr.get("ar") or dr.get("artist"))
        album = _ncm_format_album(dr.get("album") if dr.get("album") is not None else dr.get("al"))
        track_id = str(dr.get("track_id") or dr.get("id") or dr.get("song_id") or "").strip()
        if not t_name and not track_id:
            continue
        if not track_id:
            track_id = "d_" + hashlib.sha256(f"{t_name}:{artist}".encode("utf-8")).hexdigest()[:14]
        if track_id in dedup_daily:
            continue
        dedup_daily[track_id] = {
            "track_id": track_id,
            "name": t_name or track_id,
            "artist": artist,
            "album": album,
            "reason": str(dr.get("reason") or dr.get("recommendReason") or "").strip(),
            "stamp": cs._safe_stamp(dr.get("updated_at") or dr.get("date"), now_iso),
        }

    if not dedup_tracks and not dedup_daily and not liked_summary:
        raise cs.Failure("empty")

    rows = []

    # 1. Playlist overview entries
    for pl_id, pl_tracks in tracks_by_playlist.items():
        meta = playlists_meta.get(pl_id) or {"id": pl_id, "name": pl_tracks[0]["playlist_name"], "description": "", "tags": []}
        pl_name = meta["name"] or pl_id
        stamp = cs._safe_stamp(meta.get("updated_at"), pl_tracks[0]["stamp"] if pl_tracks else now_iso)
        lines = [
            f"歌单ID：{pl_id}",
            f"曲目数：{len(pl_tracks)} 首（只读元数据，播放与写入已禁用）",
        ]
        if meta.get("tags"):
            lines.append("标签：" + " ".join(f"#{t}" for t in meta["tags"]))
        if meta.get("description"):
            lines.append(f"简介：{meta['description'][:1000]}")
        lines.append("\n曲目清单：")
        for tr in pl_tracks[:80]:
            artist_s = f" - {tr['artist']}" if tr["artist"] else ""
            alb_s = f" 《{tr['album']}》" if tr["album"] else ""
            lines.append(f"- {tr['name']}{artist_s}{alb_s}")
        rows.append(
            cs.entry(
                f"netease-music:playlist:{pl_id}",
                stamp,
                f"网易云歌单 · {pl_name}（{len(pl_tracks)} 首）",
                "\n".join(lines),
                mine=1,
            )
        )

    # 2. Individual deduplicated track entries keyed by (playlist_id, track_id)
    for (pl_id, track_id), tr in list(dedup_tracks.items())[:1500]:
        lines = [
            f"歌单：{tr['playlist_name']} ({pl_id})",
            f"曲目ID：{track_id}",
        ]
        if tr["artist"]:
            lines.append(f"歌手：{tr['artist']}")
        if tr["album"]:
            lines.append(f"专辑：{tr['album']}")
        if tr["duration"]:
            lines.append(f"时长：{tr['duration']}")
        if tr["url"]:
            lines.append(f"链接：{tr['url']}")
        title_s = f"{tr['name']} - {tr['artist']}" if tr["artist"] else tr["name"]
        rows.append(
            cs.entry(
                f"netease-music:track:{pl_id}:{track_id}",
                tr["stamp"],
                f"网易云曲目 · {title_s}",
                "\n".join(lines),
                mine=1,
            )
        )

    # 3. Daily recommendations
    if dedup_daily:
        d_lines = [f"每日推荐曲目：{len(dedup_daily)} 首（只读摘要，不含播放控制）"]
        latest_stamp = now_iso
        for dr in dedup_daily.values():
            latest_stamp = dr["stamp"]
            artist_s = f" - {dr['artist']}" if dr["artist"] else ""
            reason_s = f"（{dr['reason']}）" if dr["reason"] else ""
            d_lines.append(f"- {dr['name']}{artist_s}{reason_s}")
        rows.append(
            cs.entry(
                "netease-music:daily-recommendations",
                latest_stamp,
                f"网易云每日推荐（{len(dedup_daily)} 首）",
                "\n".join(d_lines),
                mine=1,
            )
        )

    # 4. Liked / preference summary
    if isinstance(liked_summary, dict):
        l_lines = ["只读听歌偏好摘要（播放与收藏写入已禁用）"]
        if liked_summary.get("total_liked") is not None:
            l_lines.append(f"我喜欢的音乐总数：{liked_summary['total_liked']} 首")
        top_artists = _clean_tags(liked_summary.get("top_artists"))
        if top_artists:
            l_lines.append("常听歌手：" + "、".join(top_artists))
        top_genres = _clean_tags(liked_summary.get("top_genres") or liked_summary.get("top_tags"))
        if top_genres:
            l_lines.append("偏好风格：" + "、".join(top_genres))
        note = str(liked_summary.get("note") or liked_summary.get("summary") or "").strip()
        if note:
            l_lines.append(note[:2000])
        l_stamp = cs._safe_stamp(liked_summary.get("updated_at"), now_iso)
        rows.append(
            cs.entry(
                "netease-music:liked-summary",
                l_stamp,
                "网易云音乐 · 偏好与常听摘要",
                "\n".join(l_lines),
                mine=1,
            )
        )

    return rows

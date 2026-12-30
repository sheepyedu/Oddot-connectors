"""Staged Batch A3 connectors: Weibo, QQ Music (Official), and QQ Music Playlists (Community).

Pure Python 3.12 stdlib only (imports cleanly under ``python3.12 -I -S -B``).
All adapters are strictly read-only, validate HTTPS hosts against explicit
allowlists (no redirects, 8 MiB response cap), reject symlinks and >64 MiB
local files, and fail cleanly on authentication, rate-limit, or verification
challenges without bypassing platform controls.
"""

from __future__ import annotations

import csv
import email.utils
import gzip
import hashlib
import io
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse as url
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Catalog exports consumed by Exchange / connector_sources integration
# ---------------------------------------------------------------------------

EXTRA_HOSTS = {
    "api.weibo.com",
    "open.weibo.com",
    "a.y.qq.com",
    "y.qq.com",
    "u.y.qq.com",
    "i.y.qq.com",
}

WEIBO_ALLOWED_HOSTS = {"api.weibo.com", "open.weibo.com"}
QQ_MUSIC_ALLOWED_HOSTS = {"a.y.qq.com", "y.qq.com", "u.y.qq.com", "i.y.qq.com"}

CLOUD_SERVICES = ("weibo", "qq-music")
ALL_NEW_SERVICES = ("weibo", "qq-music", "qq-music-community")

WEIBO_HOME_TIMELINE_URL = "https://api.weibo.com/2/statuses/home_timeline.json"
WEIBO_HOT_SEARCH_URL = "https://api.weibo.com/2/search/hot.json"
WEIBO_SEARCH_TOPICS_URL = "https://api.weibo.com/2/search/topics.json"

QQ_MUSIC_GATEWAY = "https://a.y.qq.com"
QQ_MUSIC_DEFAULT_VERSION = "1.0.0"

MAX_HTTP_BYTES = 8 * 1024 * 1024
MAX_LOCAL_FILE_BYTES = 64 * 1024 * 1024
MAX_LOCAL_FILES = 200
MAX_WEIBO_POSTS = 500
MAX_QQ_PLAYLIST_IDS = 20
MAX_COMMUNITY_TRACKS = 2000

ADAPTER_SPECS = [
    {
        "id": "weibo",
        "zh": "微博",
        "en": "Weibo",
        "scope_zh": "官方 weibo-cli 导出与开放平台只读时间线和搜索",
        "scope_en": "Official weibo-cli export & OpenAPI read-only feed/search",
        "source_type": "cloud_or_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://open.weibo.com/cli",
        "portal_zh": "前往微博开放平台获取 weibo-cli 或令牌",
        "portal_en": "Open Weibo CLI & OpenAPI portal",
        "symbol": "bubble.left.and.text.bubble.right.fill",
        "accent_group": "red",
        "live_mcp": False,
        "upstream_refs": [
            "https://open.weibo.com/cli",
            "https://open.weibo.com/wiki/",
        ],
        "kit_files": [
            "一键登录微博CLI并导出.command",
            "sample-weibo.json",
        ],
        "summary_notes": (
            "Official Weibo CLI local JSON/JSONL export (~/Documents/Oddot-Imports/weibo/) "
            "or Official Weibo OpenAPI read-only timeline/hot/search. Strictly read-only: "
            "no post, repost, comment, or like write tools."
        ),
    },
    {
        "id": "qq-music",
        "zh": "QQ 音乐",
        "en": "QQ Music",
        "scope_zh": "官方技能 API Key 听歌统计、个性化推荐与歌单元数据",
        "scope_en": "Official Skills API stats, recommendations & playlist info",
        "source_type": "cloud_or_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://y.qq.com/n/ryqq_v2/qqmusic_skills",
        "portal_zh": "前往 QQ 音乐官方技能页获取 API Key",
        "portal_en": "Get Official QQ Music Skills API key",
        "symbol": "music.note.list",
        "accent_group": "green",
        "live_mcp": False,
        "upstream_refs": [
            "https://y.qq.com/n/ryqq_v2/qqmusic_skills",
        ],
        "kit_files": [
            "一键获取QQ音乐官方密钥指引.command",
            "sample-qq-music.json",
        ],
        "summary_notes": (
            "Official Tencent Music qqmusic-skills connector (API Key gateway or local "
            "skills JSON/JSONL export). Strictly separates aggregated listening statistics, "
            "personalized recommendations, and playlist metadata; never fabricates per-track play logs."
        ),
    },
    {
        "id": "qq-music-community",
        "zh": "QQ 音乐歌单（社区版）",
        "en": "QQ Music Playlists (Community)",
        "scope_zh": "离线导入社区 qq-music-cli 导出的个人歌单与收藏（只读）",
        "scope_en": "Offline read-only import of community qq-music-cli playlists",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://github.com/jinhuang712/qq-music-cli",
        "portal_zh": "查看社区开源项目 qq-music-cli",
        "portal_en": "View community qq-music-cli repo",
        "symbol": "music.quarternote.3",
        "accent_group": "teal",
        "live_mcp": False,
        "upstream_refs": [
            "https://github.com/jinhuang712/qq-music-cli",
        ],
        "kit_files": [
            "一键导出QQ音乐歌单(社区版).command",
            "sample-qq-music-community.json",
        ],
        "summary_notes": (
            "Third-Party Community Edition wrapping offline local exports from "
            "jinhuang712/qq-music-cli (JSON/JSONL/CSV/M3U8). Pure read-only import with "
            "song mid+playlist deduplication; relies on unofficial web APIs outside Oddot."
        ),
    },
]


# ---------------------------------------------------------------------------
# Internal HTTP, Host-Allowlist, Timestamp, and Safe-File Helpers
# ---------------------------------------------------------------------------

_NO_REDIRECT_CLS = None


class _BatchNoRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, failure_cls):
        self._failure_cls = failure_cls

    def redirect_request(self, *args, **kwargs):
        raise self._failure_cls("redirect")


def _validate_batch_uri(cs, uri, allowed_hosts):
    if not isinstance(uri, str) or not uri.strip() or any(ord(ch) <= 32 for ch in uri):
        raise cs.Failure("destination")
    parsed = url.urlsplit(uri)
    if (
        parsed.scheme != "https"
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
        or parsed.netloc not in allowed_hosts
        or parsed.netloc not in EXTRA_HOSTS
    ):
        raise cs.Failure("destination")
    return parsed


def _header(headers, name, default=""):
    if not headers:
        return default
    target = name.lower()
    for k, v in headers.items():
        if str(k).lower() == target:
            return str(v)
    return default


def _pack_headers(msg):
    out = {}
    if not msg:
        return out
    items = msg.items() if hasattr(msg, "items") else []
    for k, v in items:
        existing = next((ek for ek in out if ek.lower() == k.lower()), None)
        if existing is not None:
            out[existing] = out[existing] + ", " + v
        else:
            out[k] = v
    return out


def _maybe_gunzip(cs, raw, resp_headers=None):
    if hasattr(cs, "_maybe_gunzip"):
        return cs._maybe_gunzip(raw, resp_headers)
    if not raw:
        return raw
    is_gz = raw[:2] == b"\x1f\x8b" or "gzip" in _header(resp_headers, "Content-Encoding").lower()
    if not is_gz:
        return raw
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            out = gz.read(MAX_HTTP_BYTES + 1)
    except OSError:
        raise cs.Failure("format") from None
    if len(out) > MAX_HTTP_BYTES:
        raise cs.Failure("size")
    return out


def _batch_fetch_raw(cs, uri, headers, *, allowed_hosts, body=None, method=None):
    _validate_batch_uri(cs, uri, allowed_hosts)
    ca_path = None
    cs_file = getattr(cs, "__file__", None)
    if cs_file:
        cand = Path(cs_file).resolve().parents[1] / "Connector/dependencies/certifi/cacert.pem"
        if cand.exists():
            ca_path = str(cand)
    ctx = ssl.create_default_context(cafile=ca_path)
    opener = urllib.request.build_opener(
        _BatchNoRedirect(cs.Failure),
        urllib.request.HTTPSHandler(context=ctx),
    )
    req = urllib.request.Request(uri, data=body, headers=headers or {}, method=method)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=20) as response:
                raw = response.read(MAX_HTTP_BYTES + 1)
                if len(raw) > MAX_HTTP_BYTES:
                    raise cs.Failure("size")
                return response.status, _pack_headers(response.headers), raw
        except urllib.error.HTTPError as err:
            if err.code >= 500 and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raw = err.read(MAX_HTTP_BYTES + 1) if hasattr(err, "read") else b""
            if len(raw) > MAX_HTTP_BYTES:
                raise cs.Failure("size")
            return err.code, _pack_headers(getattr(err, "headers", None)), raw
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                raise cs.Failure("network") from None


def _batch_http_json(
    cs,
    uri,
    headers,
    *,
    allowed_hosts,
    body=None,
    method=None,
    transport_raw=None,
):
    _validate_batch_uri(cs, uri, allowed_hosts)
    if transport_raw is not None:
        status, resp_headers, raw = transport_raw(uri, headers, body, method)
    else:
        status, resp_headers, raw = _batch_fetch_raw(
            cs, uri, headers, allowed_hosts=allowed_hosts, body=body, method=method
        )
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status == 499:
        raise cs.Failure("upgrade")
    if status >= 400:
        raise cs.Failure("api")
    if isinstance(raw, (bytes, bytearray)) and len(raw) > MAX_HTTP_BYTES:
        raise cs.Failure("size")
    raw_bytes = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode("utf-8")
    raw_bytes = _maybe_gunzip(cs, bytes(raw_bytes), resp_headers)
    try:
        data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except ValueError:
        raise cs.Failure("format") from None
    return data, resp_headers or {}


def _sanitize_url(raw_url):
    s = str(raw_url or "").strip()
    if not s or any(ord(ch) <= 32 for ch in s):
        return ""
    try:
        p = url.urlsplit(s)
    except ValueError:
        return ""
    if p.scheme.lower() != "https" or not p.netloc or p.username is not None or p.password is not None:
        return ""
    if p.query:
        pairs = [
            (k, v)
            for k, v in url.parse_qsl(p.query, keep_blank_values=False)
            if not re.search(r"(?:token|secret|key|cookie|auth|passwd|password|sig)", k, re.IGNORECASE)
        ]
        clean_query = url.urlencode(pairs)
    else:
        clean_query = ""
    return url.urlunsplit(("https", p.netloc, p.path, clean_query, ""))


def _normalize_timestamp(cs, value, fallback):
    if value is None or isinstance(value, bool):
        return fallback
    s = str(value).strip()
    if not s or s == "0":
        return fallback
    # 1) Try connector_sources native ISO / epoch / YYYY/MM/DD first
    try:
        cs.millis(s)
        return s
    except cs.Failure:
        pass
    # 2) Weibo / Twitter format: "Tue Dec 29 10:15:30 +0800 2026"
    for fmt in (
        "%a %b %d %H:%M:%S %z %Y",
        "%a %b %d %H:%M:%S %Y",
        "%Y-%m-%d %H:%M:%S %z",
        "%Y/%m/%d %H:%M:%S",
        "%Y年%m月%d日 %H:%M:%S",
        "%Y年%m月%d日 %H:%M",
        "%Y年%m月%d日",
    ):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.isoformat(timespec="seconds")
        except ValueError:
            continue
    # 3) RFC 2822 fallback
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.isoformat(timespec="seconds")
    except (TypeError, ValueError, IndexError):
        pass
    # 4) ISO-8601 with compact offset like +0800
    norm = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s.replace("Z", "+00:00"))
    try:
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat(timespec="seconds")
    except ValueError:
        return fallback


def _is_local_path_hint(scope_str, exts):
    s = str(scope_str or "").strip()
    if not s or s.lower().startswith(("http://", "https://")):
        return False
    if s.startswith(("/", "~", "./", "../")):
        return True
    p = Path(s).expanduser()
    if p.suffix.lower() in exts:
        return True
    try:
        return p.is_symlink() or p.exists()
    except OSError:
        return False


def _default_import_dir(connector_id):
    return Path.home() / "Documents" / "Oddot-Imports" / connector_id


def _collect_local_files(cs, scope_str, allowed_exts, *, default_connector_id=None, max_files=MAX_LOCAL_FILES):
    raw = str(scope_str or "").strip()
    target = Path(raw).expanduser() if raw else _default_import_dir(default_connector_id)
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")
    if target.is_file():
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        if target.stat().st_size > MAX_LOCAL_FILE_BYTES:
            raise cs.Failure("size")
        return [target]
    if not target.is_dir():
        raise cs.Failure("scope")

    found = []
    skipped_symlink_matches = 0
    for root_dir, dirs, files in os.walk(target):
        dirs[:] = sorted(
            d for d in dirs if not d.startswith(".") and not Path(root_dir, d).is_symlink()
        )
        for fname in sorted(files):
            if fname.startswith("."):
                continue
            fpath = Path(root_dir) / fname
            if fpath.suffix.lower() not in allowed_exts:
                continue
            if fpath.is_symlink():
                skipped_symlink_matches += 1
                continue
            if not fpath.is_file():
                continue
            if fpath.stat().st_size > MAX_LOCAL_FILE_BYTES:
                raise cs.Failure("size")
            found.append(fpath)
            if len(found) >= max_files:
                break
        if len(found) >= max_files:
            break

    if not found:
        if skipped_symlink_matches > 0:
            raise cs.Failure("size")
        raise cs.Failure("empty")
    return found


def _read_text_safe(cs, path):
    file = Path(path)
    if file.is_symlink():
        raise cs.Failure("size")
    if not file.exists() or not file.is_file():
        raise cs.Failure("scope")
    if file.stat().st_size > MAX_LOCAL_FILE_BYTES:
        raise cs.Failure("size")
    if hasattr(cs, "_read_text_file_safe"):
        return cs._read_text_file_safe(file, max_bytes=MAX_LOCAL_FILE_BYTES)
    raw = file.read_bytes()
    for enc in ("utf-8-sig", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _load_json_or_jsonl(cs, path):
    text = _read_text_safe(cs, path)
    suffix = Path(path).suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        rows = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError:
                raise cs.Failure("format") from None
            if not isinstance(obj, dict):
                raise cs.Failure("format")
            if obj.get("_type") == "header":
                continue
            rows.append(obj)
        return rows
    try:
        return json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None


_HTML_MARKUP_RE = re.compile(
    r"(?i)</?(?:a|br|p|div|span|img|b|i|em|strong|ul|ol|li|blockquote|pre|code|h[1-6])\b[^>]*>|"
    r"&(?:amp|lt|gt|quot|apos|nbsp|#\d+|#x[0-9a-f]+);"
)


def _clean_text(cs, value, *, is_raw=False):
    raw = str(value or "").strip()
    if not raw:
        return ""
    if is_raw:
        return raw
    if _HTML_MARKUP_RE.search(raw) and hasattr(cs, "_html_to_text"):
        return cs._html_to_text(raw)
    return raw


def _format_duration_sec(value):
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return ""
        m = re.fullmatch(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})", s)
        if m:
            h = int(m.group(1) or 0)
            mi = int(m.group(2))
            sec = int(m.group(3))
            return f"{h:02d}:{mi:02d}:{sec:02d}" if h > 0 else f"{mi:02d}:{sec:02d}"
        try:
            num = float(s)
        except ValueError:
            return ""
    elif isinstance(value, (int, float)):
        num = float(value)
    else:
        return ""
    if num <= 0 or num != num or num == float("inf"):
        return ""
    total = int(num // 1000) if num > 36000 else int(num)
    if total <= 0:
        return ""
    h, rem = divmod(total, 3600)
    mi, sec = divmod(rem, 60)
    return f"{h:02d}:{mi:02d}:{sec:02d}" if h > 0 else f"{mi:02d}:{sec:02d}"


def _int_or_zero(value):
    if value is None or isinstance(value, bool):
        return 0
    try:
        return max(0, int(float(str(value).replace(",", "").strip())))
    except (TypeError, ValueError):
        return 0


def _contains_verification_signal(text):
    low = str(text or "").lower()
    return any(
        kw in low
        for kw in (
            "captcha",
            "slider",
            "verify",
            "verification",
            "anti-bot",
            "antibot",
            "challenge",
            "验证码",
            "安全验证",
            "人机验证",
            "滑块",
            "风控",
        )
    )


# ---------------------------------------------------------------------------
# 1. Weibo (Official weibo-cli local export + Official Weibo OpenAPI, Read-Only)
# ---------------------------------------------------------------------------

_WEIBO_AUTH_CODES = {"21301", "21314", "21315", "21316", "21317", "21327", "21332"}
_WEIBO_SCOPE_CODES = {"10014"}
_WEIBO_RATE_CODES = {"10022", "10023", "10024"}
_WEIBO_VERIFY_CODES = {"10029", "20016", "21335"}


def _check_weibo_api_error(cs, payload):
    if not isinstance(payload, dict):
        return
    code = payload.get("error_code")
    if code is None:
        code = payload.get("errcode")
    if code is None or str(code) in ("0", ""):
        return
    scode = str(code).strip()
    err_msg = str(payload.get("error") or payload.get("errmsg") or payload.get("message") or "")
    if scode in _WEIBO_AUTH_CODES:
        raise cs.Failure("auth")
    if scode in _WEIBO_SCOPE_CODES:
        raise cs.Failure("scope")
    if scode in _WEIBO_RATE_CODES:
        raise cs.Failure("rate")
    if scode in _WEIBO_VERIFY_CODES or _contains_verification_signal(err_msg):
        raise cs.Failure("verification")
    raise cs.Failure("api")


def _extract_weibo_rate_hints(resp_headers, payload):
    hints = {}
    header_map = (
        ("X-RateLimit-Remaining", "remaining"),
        ("X-RateLimit-Limit", "limit"),
        ("X-RateLimit-Reset", "reset"),
        ("X-Weibo-Credit-Remaining", "credit_remaining"),
        ("X-Credit-Remaining", "credit_remaining"),
    )
    for hdr, key in header_map:
        val = _header(resp_headers, hdr, "").strip()
        if val:
            hints[key] = val
    if isinstance(payload, dict):
        for pkey, hkey in (
            ("remaining_hits", "remaining"),
            ("hourly_limit", "limit"),
            ("reset_time_in_seconds", "reset"),
            ("credits_remaining", "credit_remaining"),
            ("credit", "credit_remaining"),
            ("total_number", "total_number"),
        ):
            val = payload.get(pkey)
            if val is not None and str(val).strip() != "":
                hints.setdefault(hkey, str(val).strip())
        rl = payload.get("rate_limit")
        if isinstance(rl, dict):
            for k in ("remaining", "limit", "reset", "credit_remaining"):
                if rl.get(k) is not None:
                    hints.setdefault(k, str(rl[k]))
    return hints


def _extract_weibo_items(payload):
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("statuses", "posts", "items", "list", "records", "realtime", "band_list", "topics"):
        val = payload.get(key)
        if isinstance(val, list):
            return [x for x in val if isinstance(x, dict)]
    data = payload.get("data")
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("statuses", "posts", "items", "list", "realtime", "band_list", "cards", "topics"):
            val = data.get(key)
            if isinstance(val, list):
                out = []
                for it in val:
                    if not isinstance(it, dict):
                        continue
                    if isinstance(it.get("mblog"), dict):
                        out.append(it["mblog"])
                    else:
                        out.append(it)
                return out
    if any(k in payload for k in ("mid", "idstr", "text", "text_raw", "word")):
        return [payload]
    return []


def _parse_weibo_item(cs, raw_item, now_iso, idx):
    if not isinstance(raw_item, dict):
        return None

    # Hot-search / topic item shape (e.g. /2/search/hot.json)
    if ("word" in raw_item or "note" in raw_item) and "text" not in raw_item and "text_raw" not in raw_item:
        word = str(raw_item.get("word") or raw_item.get("note") or raw_item.get("title") or "").strip()
        if not word:
            return None
        rank = raw_item.get("rank") or raw_item.get("realpos") or (idx + 1)
        hot_val = raw_item.get("raw_hot") or raw_item.get("num") or raw_item.get("hot_score") or ""
        category = str(raw_item.get("category") or raw_item.get("label_name") or "").strip()
        link = _sanitize_url(raw_item.get("url") or raw_item.get("scheme") or "")
        if not link:
            link = f"https://s.weibo.com/weibo?q={url.quote('#' + word + '#')}"
        stamp = _normalize_timestamp(cs, raw_item.get("onboard_time") or raw_item.get("created_at"), now_iso)
        key = "hot:" + hashlib.sha256(word.encode("utf-8")).hexdigest()[:16]
        lines = [f"热搜词：{word}", f"排名：#{rank}"]
        if hot_val:
            lines.append(f"热度：{hot_val}")
        if category:
            lines.append(f"分类：{category}")
        lines.append(f"链接：{link}")
        return {
            "key": key,
            "id": key,
            "stamp": stamp,
            "title": f"微博热搜 · {word}",
            "body": "\n".join(lines),
            "author": "微博热搜",
            "text": word,
            "url": link,
            "reposts_count": 0,
            "comments_count": 0,
            "attitudes_count": _int_or_zero(hot_val),
        }

    # Standard Weibo post / status object
    mid = str(raw_item.get("mid") or raw_item.get("idstr") or raw_item.get("id") or "").strip()
    mblogid = str(raw_item.get("mblogid") or raw_item.get("bid") or "").strip()

    long_text = raw_item.get("longText")
    raw_text = ""
    is_plain_raw = False
    if isinstance(long_text, dict) and long_text.get("longTextContent"):
        raw_text = str(long_text.get("longTextContent"))
        is_plain_raw = True
    if not raw_text and raw_item.get("text_raw"):
        raw_text = str(raw_item.get("text_raw"))
        is_plain_raw = True
    if not raw_text:
        raw_text = str(raw_item.get("text") or raw_item.get("content") or "")
    text = _clean_text(cs, raw_text, is_raw=is_plain_raw)

    user_obj = raw_item.get("user")
    uid = ""
    if isinstance(user_obj, dict):
        author = str(user_obj.get("screen_name") or user_obj.get("name") or "").strip()
        uid = str(user_obj.get("idstr") or user_obj.get("id") or "").strip()
    else:
        author = str(raw_item.get("screen_name") or raw_item.get("author") or user_obj or "").strip()
        uid = str(raw_item.get("uid") or "").strip()

    if not text and not mid:
        return None

    stamp = _normalize_timestamp(
        cs,
        raw_item.get("created_at") or raw_item.get("createdAt") or raw_item.get("time") or raw_item.get("timestamp"),
        now_iso,
    )
    reposts = _int_or_zero(raw_item.get("reposts_count"))
    comments = _int_or_zero(raw_item.get("comments_count"))
    attitudes = _int_or_zero(raw_item.get("attitudes_count") or raw_item.get("likes_count"))

    post_url = _sanitize_url(raw_item.get("url") or raw_item.get("link") or "")
    if not post_url:
        if uid and mblogid:
            post_url = f"https://weibo.com/{uid}/{mblogid}"
        elif mid and re.fullmatch(r"\d{6,24}", mid):
            post_url = f"https://m.weibo.cn/detail/{mid}"

    key = mid or mblogid or hashlib.sha256(f"{author}:{stamp}:{text[:120]}:{idx}".encode("utf-8")).hexdigest()[:16]

    snippet = re.sub(r"\s+", " ", text).strip()
    title_author = f"@{author}" if author else "微博动态"
    title = f"微博 · {title_author}：{snippet[:42]}" if snippet else f"微博 · {title_author} ({key})"

    lines = []
    if author:
        lines.append(f"作者：@{author}")
    if mid:
        lines.append(f"微博 ID：{mid}")
    lines.append(f"互动：转发 {reposts} · 评论 {comments} · 赞 {attitudes}")
    if post_url:
        lines.append(f"链接：{post_url}")
    if text:
        lines.append("")
        lines.append(text[:8000])

    rt = raw_item.get("retweeted_status")
    if isinstance(rt, dict):
        rt_user = rt.get("user")
        rt_author = (
            str(rt_user.get("screen_name") or rt_user.get("name") or "").strip()
            if isinstance(rt_user, dict)
            else str(rt.get("screen_name") or "").strip()
        )
        rt_raw = rt.get("text_raw")
        if rt_raw:
            rt_text = _clean_text(cs, rt_raw, is_raw=True)
        else:
            rt_text = _clean_text(cs, rt.get("text") or "", is_raw=False)
        if rt_text:
            prefix = f"原博(@{rt_author})：" if rt_author else "原博："
            lines.append("")
            lines.append(prefix + rt_text[:1200])

    return {
        "key": key,
        "id": mid or key,
        "stamp": stamp,
        "title": title,
        "body": "\n".join(lines).strip(),
        "author": author,
        "text": text,
        "url": post_url,
        "reposts_count": reposts,
        "comments_count": comments,
        "attitudes_count": attitudes,
    }


def _weibo_read_only_tool(cs):
    return cs._make_tool_row(
        "search_weibo",
        "通过微博开放平台只读检索公开微博与热搜话题（严格只读，不含发博/转发/评论/点赞写操作）",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "微博只读检索关键词"},
            },
            "required": ["query"],
        },
        risk="read",
    )


def _parse_weibo_csv(cs, fpath):
    text = _read_text_safe(cs, fpath)
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        if not isinstance(row, dict):
            continue
        norm = {
            str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
            for k, v in row.items()
            if k is not None
        }
        rec = {
            "mid": norm.get("mid") or norm.get("id") or norm.get("idstr") or norm.get("微博id") or norm.get("微博ID") or "",
            "text_raw": norm.get("text_raw") or norm.get("text") or norm.get("正文") or norm.get("微博正文") or norm.get("内容") or "",
            "screen_name": norm.get("screen_name") or norm.get("author") or norm.get("user") or norm.get("作者") or norm.get("用户昵称") or norm.get("昵称") or "",
            "created_at": norm.get("created_at") or norm.get("发布时间") or norm.get("时间") or norm.get("time") or "",
            "reposts_count": norm.get("reposts_count") or norm.get("转发数") or norm.get("转发") or 0,
            "comments_count": norm.get("comments_count") or norm.get("评论数") or norm.get("评论") or 0,
            "attitudes_count": norm.get("attitudes_count") or norm.get("点赞数") or norm.get("赞") or 0,
            "url": norm.get("url") or norm.get("link") or norm.get("链接") or norm.get("微博链接") or "",
        }
        if rec["text_raw"] or rec["mid"]:
            out.append(rec)
    return out


def _weibo_sync_local(cs, scope_str):
    files = _collect_local_files(
        cs,
        scope_str,
        (".json", ".jsonl", ".ndjson", ".csv"),
        default_connector_id="weibo",
    )
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    dedup = {}
    duplicates = 0

    for fpath in files:
        if fpath.suffix.lower() == ".csv":
            items = _parse_weibo_csv(cs, fpath)
        else:
            payload = _load_json_or_jsonl(cs, fpath)
            items = _extract_weibo_items(payload)
        for idx, raw_item in enumerate(items):
            parsed = _parse_weibo_item(cs, raw_item, now_iso, idx)
            if parsed is None:
                continue
            k = parsed["key"]
            if k in dedup:
                duplicates += 1
                if len(parsed["body"]) > len(dedup[k]["body"]):
                    dedup[k] = parsed
                continue
            if len(dedup) >= MAX_WEIBO_POSTS:
                continue
            dedup[k] = parsed

    if not dedup:
        raise cs.Failure("empty")

    rows = [
        cs.entry(
            f"weibo:post:{item['key']}",
            item["stamp"],
            item["title"],
            item["body"],
            mine=1,
        )
        for item in dedup.values()
    ]
    summary_lines = [
        "模式：官方 weibo-cli 本地离线导出（严格只读，不含发博/转发/评论/点赞）",
        f"导入文件数：{len(files)} 个",
        f"解析微博条数：{len(rows)} 条" + (f"（去重跳过 {duplicates} 条）" if duplicates else ""),
    ]
    rows.insert(
        0,
        cs.entry("weibo:summary", now_iso, "微博 · 官方 CLI 本地导出汇总", "\n".join(summary_lines)),
    )
    return rows, [_weibo_read_only_tool(cs)]


def weibo_sync(cs, token, scope="", *, transport_raw=None):
    """Sync Weibo posts via official ``weibo-cli`` local export or Official OpenAPI (read-only)."""
    scope_str = str(scope or "").strip()
    token_str = str(token or "").strip()

    # Mode 1: Local JSON/JSONL/CSV output exported by official weibo-cli or backup tool
    if _is_local_path_hint(scope_str, (".json", ".jsonl", ".ndjson", ".csv")):
        return _weibo_sync_local(cs, scope_str)
    if not token_str and not scope_str:
        return _weibo_sync_local(cs, "")

    # Mode 2: Official Weibo OpenAPI (strictly read-only)
    bare = cs._strip_bearer(token_str)
    headers = {
        "Authorization": f"OAuth2 {bare}",
        "Accept": "application/json",
    }

    low = scope_str.lower()
    if not scope_str or low in ("home", "timeline", "home_timeline", "首页"):
        mode_label = "关注时间线"
        uri = WEIBO_HOME_TIMELINE_URL + "?" + url.urlencode({"count": 50})
    elif low in ("hot", "trending", "热搜", "热榜"):
        mode_label = "实时热搜"
        uri = WEIBO_HOT_SEARCH_URL
    else:
        kw = scope_str[7:].strip() if low.startswith("search:") else scope_str
        if not kw:
            raise cs.Failure("format")
        mode_label = f"关键词搜索({kw})"
        uri = WEIBO_SEARCH_TOPICS_URL + "?" + url.urlencode({"q": kw, "count": 20})

    data, resp_headers = _batch_http_json(
        cs,
        uri,
        headers,
        allowed_hosts=WEIBO_ALLOWED_HOSTS,
        transport_raw=transport_raw,
    )
    _check_weibo_api_error(cs, data)
    rate_hints = _extract_weibo_rate_hints(resp_headers, data)
    raw_items = _extract_weibo_items(data)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    dedup = {}
    for idx, raw_item in enumerate(raw_items[:100]):
        parsed = _parse_weibo_item(cs, raw_item, now_iso, idx)
        if parsed is None:
            continue
        k = parsed["key"]
        if k not in dedup:
            dedup[k] = parsed

    rows = [
        cs.entry(f"weibo:post:{item['key']}", item["stamp"], item["title"], item["body"])
        for item in dedup.values()
    ]

    summary_lines = [
        f"模式：微博官方 OpenAPI 只读同步（{mode_label}）",
        "权限：严格只读（禁止发博、转发、评论、点赞等写入操作）",
        f"本次获取条目：{len(rows)} 条",
    ]
    if rate_hints:
        hint_parts = []
        if "remaining" in rate_hints:
            lim = f"/{rate_hints['limit']}" if "limit" in rate_hints else ""
            hint_parts.append(f"剩余请求 {rate_hints['remaining']}{lim}")
        if "credit_remaining" in rate_hints:
            hint_parts.append(f"剩余额度 {rate_hints['credit_remaining']}")
        if "reset" in rate_hints:
            hint_parts.append(f"重置 {rate_hints['reset']}")
        if hint_parts:
            summary_lines.append("配额提示：" + " · ".join(hint_parts))

    rows.insert(
        0,
        cs.entry("weibo:summary", now_iso, f"微博 · {mode_label}同步完成", "\n".join(summary_lines)),
    )
    return rows, [_weibo_read_only_tool(cs)]


def weibo_search(cs, token, query, *, transport_raw=None):
    """Read-only search over Official Weibo OpenAPI."""
    bare = cs._strip_bearer(token)
    q = str(query or "").strip()
    if not q:
        raise cs.Failure("format")
    headers = {
        "Authorization": f"OAuth2 {bare}",
        "Accept": "application/json",
    }
    uri = WEIBO_SEARCH_TOPICS_URL + "?" + url.urlencode({"q": q, "count": 20})
    data, resp_headers = _batch_http_json(
        cs,
        uri,
        headers,
        allowed_hosts=WEIBO_ALLOWED_HOSTS,
        transport_raw=transport_raw,
    )
    _check_weibo_api_error(cs, data)
    rate_hints = _extract_weibo_rate_hints(resp_headers, data)
    raw_items = _extract_weibo_items(data)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    seen = set()
    formatted = []
    for idx, raw_item in enumerate(raw_items[:20]):
        parsed = _parse_weibo_item(cs, raw_item, now_iso, idx)
        if parsed is None or parsed["key"] in seen:
            continue
        seen.add(parsed["key"])
        formatted.append(
            {
                "id": parsed["id"],
                "author": parsed["author"],
                "text": parsed["text"][:500],
                "created_at": parsed["stamp"],
                "reposts_count": parsed["reposts_count"],
                "comments_count": parsed["comments_count"],
                "attitudes_count": parsed["attitudes_count"],
                "url": parsed["url"],
            }
        )
    return {
        "ok": True,
        "read_only": True,
        "query": q,
        "count": len(formatted),
        "rate_limit": rate_hints,
        "items": formatted,
    }


# ---------------------------------------------------------------------------
# 2. QQ Music Official Edition (Tencent Music qqmusic-skills API Key / Export)
# ---------------------------------------------------------------------------

_PERIOD_LABELS = {
    "daily": "日度",
    "day": "日度",
    "today": "日度",
    "weekly": "周度",
    "week": "周度",
    "monthly": "月度",
    "month": "月度",
}


def _qq_music_version(scope):
    m = re.search(r"(?:^|[\s,，;；&])version=([A-Za-z0-9._-]{1,32})(?=$|[\s,，;；&])", str(scope or ""))
    return m.group(1) if m else QQ_MUSIC_DEFAULT_VERSION


def _qq_music_parse_playlist_ids(cs, scope):
    raw = str(scope or "").strip()
    if not raw:
        return []
    cleaned = re.sub(r"(?:^|[\s,，;；&])version=[A-Za-z0-9._-]{1,32}(?=$|[\s,，;；&])", " ", raw)
    cleaned = re.sub(r"(?i)(?:^|[\s,，;；&])playlists?\s*[:=]\s*", " ", cleaned)
    ids = []
    seen = set()
    for part in re.split(r"[\s,，;；&]+", cleaned):
        token = part.strip()
        if not token:
            continue
        if token.lower().startswith(("http://", "https://")):
            _validate_batch_uri(cs, token, QQ_MUSIC_ALLOWED_HOSTS)
            m_url = re.search(r"(?:/playlist/|disstid=|id=)(\d{4,20})", token)
            if not m_url:
                raise cs.Failure("scope")
            pid = m_url.group(1)
        elif re.fullmatch(r"\d{4,20}", token):
            pid = token
        else:
            raise cs.Failure("scope")
        if pid not in seen:
            seen.add(pid)
            ids.append(pid)
        if len(ids) >= MAX_QQ_PLAYLIST_IDS:
            break
    return ids


def _qq_music_gateway_call(cs, token, api_name, params=None, *, skill_version=QQ_MUSIC_DEFAULT_VERSION, transport_raw=None):
    ep_path = "/" + str(api_name or "").lstrip("/")
    uri = QQ_MUSIC_GATEWAY.rstrip("/") + ep_path
    payload = {
        "comm": {"skill_version": skill_version},
        "params": dict(params) if isinstance(params, dict) else {},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    try:
        data, _ = _batch_http_json(
            cs,
            uri,
            headers,
            allowed_hosts=QQ_MUSIC_ALLOWED_HOSTS,
            body=body,
            method="POST",
            transport_raw=transport_raw,
        )
    except cs.Failure as err:
        if str(err) == "upgrade":
            raise cs.Failure("qq_music_upgrade") from None
        raise
    if not isinstance(data, dict):
        raise cs.Failure("format")

    # Parse real tencentmusic/qqmusic-skills ret / sub_ret envelopes first
    sub_ret = data.get("sub_ret")
    if sub_ret is not None and str(sub_ret).strip() not in ("0", ""):
        sub_s = str(sub_ret).strip()
        msg = str(data.get("msg") or data.get("errmsg") or data.get("message") or "")
        if sub_s == "10006":
            raise cs.Failure("auth")
        if sub_s in ("401", "403", "1000"):
            raise cs.Failure("auth")
        if sub_s in ("429", "1004"):
            raise cs.Failure("rate")
        if _contains_verification_signal(msg):
            raise cs.Failure("verification")
        raise cs.Failure("api")

    ret = data.get("ret")
    if ret is not None and str(ret).strip() not in ("0", ""):
        ret_s = str(ret).strip()
        msg = str(data.get("msg") or data.get("errmsg") or data.get("message") or "")
        if ret_s == "499":
            raise cs.Failure("qq_music_upgrade")
        if ret_s in ("-2012", "-2010", "401", "403", "1000", "10006"):
            raise cs.Failure("auth")
        if ret_s in ("429", "1004"):
            raise cs.Failure("rate")
        if _contains_verification_signal(msg):
            raise cs.Failure("verification")
        raise cs.Failure("api")

    code = data.get("errcode")
    if code is None:
        code = data.get("errCode")
    if code is None:
        code = data.get("code")
    if code is not None and str(code) not in ("0", ""):
        scode = str(code).strip()
        msg = str(data.get("errmsg") or data.get("message") or data.get("msg") or "")
        if scode == "499":
            raise cs.Failure("qq_music_upgrade")
        if scode in ("-2012", "-2010", "401", "403", "1000", "10006"):
            raise cs.Failure("auth")
        if scode in ("429", "1004"):
            raise cs.Failure("rate")
        if _contains_verification_signal(msg):
            raise cs.Failure("verification")
        raise cs.Failure("api")
    return data


def _extract_singers(raw_singers):
    if raw_singers is None:
        return ""
    if isinstance(raw_singers, str):
        return raw_singers.strip()
    if isinstance(raw_singers, dict):
        return str(raw_singers.get("name") or raw_singers.get("title") or "").strip()
    if isinstance(raw_singers, list):
        names = []
        for s in raw_singers:
            if isinstance(s, dict):
                nm = str(s.get("name") or s.get("title") or "").strip()
            else:
                nm = str(s or "").strip()
            if nm and nm not in names:
                names.append(nm)
        return " / ".join(names)
    return ""


def _extract_album(raw_album):
    if raw_album is None:
        return ""
    if isinstance(raw_album, dict):
        return str(raw_album.get("name") or raw_album.get("title") or "").strip()
    return str(raw_album).strip()


def _qq_stats_rows(cs, stats_obj, now_iso):
    """Build strictly aggregated listening-stat rows (never synthetic play logs)."""
    periods = []
    if isinstance(stats_obj, dict):
        if any(k in stats_obj for k in ("daily", "weekly", "monthly")):
            for pkey in ("daily", "weekly", "monthly"):
                sub = stats_obj.get(pkey)
                if isinstance(sub, dict):
                    item = dict(sub)
                    item.setdefault("period", pkey)
                    periods.append(item)
        elif any(
            k in stats_obj
            for k in (
                "period",
                "total_minutes",
                "listen_minutes",
                "total_seconds",
                "listen_seconds",
                "song_count",
                "track_count",
                "top_artists",
                "top_genres",
            )
        ):
            periods.append(stats_obj)
    elif isinstance(stats_obj, list):
        periods = [x for x in stats_obj if isinstance(x, dict)]

    rows = {}
    for idx, st in enumerate(periods[:12]):
        raw_period = str(st.get("period") or st.get("granularity") or st.get("range") or f"period_{idx}").strip().lower()
        label = _PERIOD_LABELS.get(raw_period, raw_period)
        date_range = str(st.get("date_range") or st.get("window") or st.get("date") or "").strip()

        total_min = st.get("total_minutes")
        if total_min is None:
            total_min = st.get("listen_minutes")
        if total_min is None:
            sec = st.get("total_seconds") if st.get("total_seconds") is not None else st.get("listen_seconds")
            if sec is not None:
                try:
                    total_min = round(float(sec) / 60.0, 1)
                except (TypeError, ValueError):
                    total_min = None

        song_count = st.get("song_count")
        if song_count is None:
            song_count = st.get("track_count")
        if song_count is None:
            song_count = st.get("play_count")

        top_artists = _extract_singers(st.get("top_artists") or st.get("top_singers"))
        raw_genres = st.get("top_genres") or st.get("genres") or st.get("styles") or []
        if isinstance(raw_genres, list):
            top_genres = "、".join(
                str(g.get("name") if isinstance(g, dict) else g).strip()
                for g in raw_genres
                if (g.get("name") if isinstance(g, dict) else g)
            )
        else:
            top_genres = str(raw_genres or "").strip()

        peak_hour = str(st.get("peak_hour") or st.get("active_period") or "").strip()
        if total_min is None and song_count is None and not top_artists and not top_genres:
            continue

        stamp = _normalize_timestamp(cs, st.get("updated_at") or st.get("as_of") or st.get("end_date"), now_iso)
        lines = [
            "数据类型：官方聚合听歌统计（不含逐首精确播放流水）",
            f"统计周期：{label}" + (f"（{date_range}）" if date_range else ""),
        ]
        if total_min is not None:
            lines.append(f"累计听歌时长：{total_min} 分钟")
        if song_count is not None:
            lines.append(f"聚合曲目/播放次数：{song_count}")
        if top_artists:
            lines.append(f"常听歌手：{top_artists}")
        if top_genres:
            lines.append(f"偏好曲风：{top_genres}")
        if peak_hour:
            lines.append(f"活跃时段：{peak_hour}")

        key = f"qq-music:stats:{raw_period}"
        rows[key] = cs.entry(
            key,
            stamp,
            f"QQ音乐听歌统计 · {label}",
            "\n".join(lines),
            mine=1,
        )
    return rows


def _qq_recommend_rows(cs, rec_list, now_iso):
    """Build strictly labeled personalized recommendation rows (distinct from listening history)."""
    if isinstance(rec_list, dict):
        for k in ("items", "songs", "tracks", "recommendations", "list", "data"):
            if isinstance(rec_list.get(k), list):
                rec_list = rec_list[k]
                break
    if not isinstance(rec_list, list):
        return {}

    rows = {}
    for idx, rec in enumerate(rec_list[:100]):
        if not isinstance(rec, dict):
            continue
        title = str(rec.get("title") or rec.get("name") or rec.get("songname") or "").strip()
        if not title:
            continue
        mid = str(rec.get("songmid") or rec.get("mid") or rec.get("id") or "").strip()
        singers = _extract_singers(rec.get("singers") or rec.get("singer") or rec.get("artist"))
        album = _extract_album(rec.get("album") or rec.get("albumname"))
        reason = str(rec.get("reason") or rec.get("recommend_reason") or rec.get("desc") or "").strip()
        scene = str(rec.get("scene") or rec.get("tag") or rec.get("category") or "").strip()
        rec_type = str(rec.get("item_type") or rec.get("media_type") or "推荐曲目").strip()
        link = _sanitize_url(rec.get("url") or "")
        if not link and mid and re.fullmatch(r"[A-Za-z0-9_-]{6,32}", mid):
            link = f"https://y.qq.com/n/ryqq/songDetail/{mid}"

        stamp = _normalize_timestamp(cs, rec.get("recommended_at") or rec.get("updated_at") or rec.get("time"), now_iso)
        stable_id = mid or hashlib.sha256(f"rec:{title}:{singers}:{idx}".encode("utf-8")).hexdigest()[:16]
        key = f"qq-music:recommend:{stable_id}"
        if key in rows:
            continue

        lines = [
            "数据类型：官方个性化推荐（并非你的已播放记录）",
            f"推荐类别：{rec_type}",
            f"标题：{title}",
        ]
        if singers:
            lines.append(f"歌手：{singers}")
        if album:
            lines.append(f"专辑：{album}")
        if reason:
            lines.append(f"推荐理由：{reason}")
        if scene:
            lines.append(f"场景标签：{scene}")
        if link:
            lines.append(f"链接：{link}")

        display_title = f"QQ音乐推荐 · {title}" + (f" - {singers}" if singers else "")
        rows[key] = cs.entry(key, stamp, display_title, "\n".join(lines), mine=0)
    return rows


def _qq_playlist_rows(cs, playlists_obj, now_iso):
    """Build strictly labeled official playlist metadata rows (not play logs)."""
    if isinstance(playlists_obj, dict):
        if any(k in playlists_obj for k in ("playlists", "items", "list", "data")) and not any(
            k in playlists_obj for k in ("disstid", "playlist_id", "dissname", "songs", "songlist", "tracks")
        ):
            for k in ("playlists", "items", "list", "data"):
                if isinstance(playlists_obj.get(k), list):
                    playlists_obj = playlists_obj[k]
                    break
        else:
            playlists_obj = [playlists_obj]
    if not isinstance(playlists_obj, list):
        return {}

    rows = {}
    for idx, pl in enumerate(playlists_obj[:50]):
        if not isinstance(pl, dict):
            continue
        pid = str(pl.get("playlist_id") or pl.get("disstid") or pl.get("id") or "").strip()
        name = str(pl.get("title") or pl.get("name") or pl.get("dissname") or "").strip()
        if not name and not pid:
            continue
        creator_raw = pl.get("creator") or pl.get("nickname") or pl.get("author")
        if isinstance(creator_raw, dict):
            creator = str(creator_raw.get("nickname") or creator_raw.get("name") or "").strip()
        else:
            creator = str(creator_raw or "").strip()
        desc = _clean_text(cs, pl.get("description") or pl.get("desc") or pl.get("intro") or "")
        tracks = pl.get("songs") or pl.get("songlist") or pl.get("tracks") or []
        if not isinstance(tracks, list):
            tracks = []
        song_count = pl.get("song_count") or pl.get("songnum") or len(tracks)
        tags_raw = pl.get("tags") or []
        if isinstance(tags_raw, list):
            tags = "、".join(
                str(t.get("name") if isinstance(t, dict) else t).strip()
                for t in tags_raw
                if (t.get("name") if isinstance(t, dict) else t)
            )
        else:
            tags = str(tags_raw or "").strip()

        link = _sanitize_url(pl.get("url") or "")
        if not link and pid and re.fullmatch(r"\d{4,20}", pid):
            link = f"https://y.qq.com/n/ryqq/playlist/{pid}"

        stamp = _normalize_timestamp(cs, pl.get("updated_at") or pl.get("modify_time") or pl.get("created_at"), now_iso)
        stable_pid = pid or hashlib.sha256(f"pl:{name}:{idx}".encode("utf-8")).hexdigest()[:16]
        key = f"qq-music:playlist:{stable_pid}"

        lines = [
            "数据类型：官方歌单元数据（仅歌单曲目清单，不含逐首播放流水）",
            f"歌单名称：{name or stable_pid}",
        ]
        if pid:
            lines.append(f"歌单 ID：{pid}")
        if creator:
            lines.append(f"创建者：{creator}")
        if song_count:
            lines.append(f"曲目数：{song_count}")
        if tags:
            lines.append(f"标签：{tags}")
        if link:
            lines.append(f"链接：{link}")
        if desc:
            lines.append(f"简介：{desc[:600]}")

        track_lines = []
        for tr in tracks[:60]:
            if not isinstance(tr, dict):
                continue
            tname = str(tr.get("title") or tr.get("name") or tr.get("songname") or "").strip()
            if not tname:
                continue
            tsingers = _extract_singers(tr.get("singers") or tr.get("singer") or tr.get("artist"))
            dur = _format_duration_sec(tr.get("duration") or tr.get("interval"))
            suffix = f" ({dur})" if dur else ""
            track_lines.append(f"- {tname}" + (f" - {tsingers}" if tsingers else "") + suffix)
        if track_lines:
            lines.append("曲目预览：\n" + "\n".join(track_lines))

        rows[key] = cs.entry(
            key,
            stamp,
            f"QQ音乐歌单 · {name or stable_pid}",
            "\n".join(lines),
            mine=1,
        )
    return rows


def _qq_music_sync_local(cs, scope_str):
    files = _collect_local_files(
        cs,
        scope_str,
        (".json", ".jsonl", ".ndjson"),
        default_connector_id="qq-music",
    )
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stats_rows = {}
    rec_rows = {}
    pl_rows = {}

    for fpath in files:
        payload = _load_json_or_jsonl(cs, fpath)
        objects = payload if isinstance(payload, list) else [payload]
        for obj in objects:
            if not isinstance(obj, dict):
                continue
            inner = obj.get("data") if isinstance(obj.get("data"), dict) and not any(
                k in obj for k in ("listening_stats", "stats", "recommendations", "recommend", "playlists", "playlist", "type", "kind")
            ) else obj
            rec_kind = str(inner.get("type") or inner.get("kind") or "").strip().lower()
            if rec_kind in ("stats", "listening_stats", "stat"):
                stats_rows.update(_qq_stats_rows(cs, inner, now_iso))
                continue
            if rec_kind in ("recommend", "recommendation", "personalized"):
                rec_rows.update(_qq_recommend_rows(cs, [inner], now_iso))
                continue
            if rec_kind in ("playlist", "playlist_meta"):
                pl_rows.update(_qq_playlist_rows(cs, [inner], now_iso))
                continue

            if "listening_stats" in inner or "stats" in inner:
                stats_rows.update(_qq_stats_rows(cs, inner.get("listening_stats") or inner.get("stats"), now_iso))
            if "recommendations" in inner or "recommend" in inner or "daily_recommend" in inner:
                rec_rows.update(
                    _qq_recommend_rows(
                        cs,
                        inner.get("recommendations") or inner.get("recommend") or inner.get("daily_recommend"),
                        now_iso,
                    )
                )
            if "playlists" in inner or "playlist" in inner:
                pl_rows.update(_qq_playlist_rows(cs, inner.get("playlists") or inner.get("playlist"), now_iso))

    all_rows = list(stats_rows.values()) + list(rec_rows.values()) + list(pl_rows.values())
    if not all_rows:
        raise cs.Failure("empty")

    summary = cs.entry(
        "qq-music:summary",
        now_iso,
        "QQ音乐(官方技能) · 本地导出同步完成",
        "\n".join(
            [
                "版本：腾讯音乐官方 qqmusic-skills 本地导出（严格只读）",
                f"聚合听歌统计：{len(stats_rows)} 条（不含逐首播放流水）",
                f"个性化推荐：{len(rec_rows)} 条（与历史播放严格区分）",
                f"歌单元数据：{len(pl_rows)} 个",
            ]
        ),
    )
    return [summary] + all_rows


def qq_music_sync(cs, token, scope="", *, transport_raw=None):
    """Sync QQ Music via Official ``qqmusic-skills`` API Key gateway or local skills JSON/JSONL export."""
    scope_str = str(scope or "").strip()
    token_str = str(token or "").strip()

    # Mode 2: Local JSON/JSONL export from official qqmusic-skills
    if _is_local_path_hint(scope_str, (".json", ".jsonl", ".ndjson")):
        return _qq_music_sync_local(cs, scope_str)
    if not token_str and not scope_str:
        default_dir = _default_import_dir("qq-music")
        if default_dir.is_symlink():
            raise cs.Failure("size")
        if default_dir.exists():
            return _qq_music_sync_local(cs, "")
        raise cs.Failure("auth")

    # Mode 1: Official Tencent Music qqmusic-skills HTTPS gateway (https://a.y.qq.com)
    bare = cs._strip_bearer(token_str)
    version = _qq_music_version(scope_str)
    playlist_ids = _qq_music_parse_playlist_ids(cs, scope_str)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    stats_rows = {}
    rec_rows = {}
    pl_rows = {}

    stats_resp = _qq_music_gateway_call(
        cs,
        bare,
        "/me/report",
        {"periods": ["daily", "weekly", "monthly"]},
        skill_version=version,
        transport_raw=transport_raw,
    )
    stats_data = stats_resp.get("data") if isinstance(stats_resp.get("data"), (dict, list)) else stats_resp
    stats_rows.update(_qq_stats_rows(cs, stats_data, now_iso))

    rec_resp = _qq_music_gateway_call(
        cs,
        bare,
        "/discover/daily-mix",
        {"limit": 30},
        skill_version=version,
        transport_raw=transport_raw,
    )
    rec_data = rec_resp.get("data") if isinstance(rec_resp.get("data"), (dict, list)) else rec_resp
    rec_rows.update(_qq_recommend_rows(cs, rec_data, now_iso))

    if playlist_ids:
        for pid in playlist_ids:
            pl_resp = _qq_music_gateway_call(
                cs,
                bare,
                "/playlist/detail",
                {"playlist_id": pid},
                skill_version=version,
                transport_raw=transport_raw,
            )
            pl_data = pl_resp.get("data") if isinstance(pl_resp.get("data"), (dict, list)) else pl_resp
            if isinstance(pl_data, dict):
                pl_item = dict(pl_data)
                pl_item.setdefault("playlist_id", pid)
                pl_rows.update(_qq_playlist_rows(cs, [pl_item], now_iso))
            elif isinstance(pl_data, list):
                pl_rows.update(_qq_playlist_rows(cs, pl_data, now_iso))
    else:
        try:
            charts_resp = _qq_music_gateway_call(
                cs,
                bare,
                "/charts",
                {"limit": 10},
                skill_version=version,
                transport_raw=transport_raw,
            )
            charts_data = charts_resp.get("data") if isinstance(charts_resp.get("data"), (dict, list)) else charts_resp
            pl_rows.update(_qq_playlist_rows(cs, charts_data, now_iso))
        except cs.Failure as err:
            if str(err) in ("auth", "rate", "qq_music_upgrade", "verification"):
                raise

    summary = cs.entry(
        "qq-music:summary",
        now_iso,
        "QQ音乐(官方技能) · 只读同步完成",
        "\n".join(
            [
                f"版本：腾讯音乐官方 qqmusic-skills 网关（v{version}，严格只读）",
                f"聚合听歌统计：{len(stats_rows)} 条（日/周/月聚合，绝不伪造逐首播放流水）",
                f"个性化推荐：{len(rec_rows)} 条（已与个人播放统计严格隔离）",
                f"指定歌单元数据：{len(pl_rows)} 个",
            ]
        ),
    )
    return [summary] + list(stats_rows.values()) + list(rec_rows.values()) + list(pl_rows.values())


# ---------------------------------------------------------------------------
# 3. QQ Music Community Edition (Offline import of jinhuang712/qq-music-cli)
# ---------------------------------------------------------------------------

_COMMUNITY_EXTS = (".json", ".jsonl", ".ndjson", ".csv", ".m3u", ".m3u8")


def _extract_song_mid_from_uri(uri_line):
    s = str(uri_line or "").strip()
    if not s:
        return ""
    m = re.search(r"songDetail/([A-Za-z0-9_-]{6,32})", s)
    if m:
        return m.group(1)
    m2 = re.search(r"(?:songmid|mid)=([A-Za-z0-9_-]{6,32})", s)
    if m2:
        return m2.group(1)
    return ""


def _parse_m3u8_tracks(text, file_path, import_iso):
    playlist_name = Path(file_path).stem
    playlist_id = ""
    tracks = []
    pending_meta = None
    pending_album = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#PLAYLIST:"):
            val = line.split(":", 1)[1].strip()
            if val:
                playlist_name = val
            continue
        if line.startswith("#EXT-QQ-PLAYLIST-ID:"):
            playlist_id = line.split(":", 1)[1].strip()
            continue
        if line.startswith("#EXTALB:"):
            pending_album = line.split(":", 1)[1].strip()
            continue
        if line.startswith("#EXTINF:"):
            body = line[8:].strip()
            dur_part, _, rest = body.partition(",")
            m_dur = re.match(r"(-?\d+(?:\.\d+)?)", dur_part.strip())
            dur_sec = m_dur.group(1) if m_dur else ""
            m_mid = re.search(r'(?:qq-mid|mid|tvg-id)="([^"]+)"', dur_part)
            m_alb = re.search(r'album="([^"]+)"', dur_part)
            mid = m_mid.group(1).strip() if m_mid else ""
            album = m_alb.group(1).strip() if m_alb else pending_album
            rest = rest.strip()
            if " - " in rest:
                artist, title = rest.split(" - ", 1)
            else:
                artist, title = "", rest
            pending_meta = {
                "mid": mid,
                "title": title.strip(),
                "singers": artist.strip(),
                "album": album,
                "duration": dur_sec,
                "playlist_id": playlist_id,
                "playlist_name": playlist_name,
                "imported_at": import_iso,
            }
            pending_album = ""
            continue
        if line.startswith("#"):
            continue
        if pending_meta is not None:
            if not pending_meta["mid"]:
                pending_meta["mid"] = _extract_song_mid_from_uri(line)
            if pending_meta["title"] or pending_meta["mid"]:
                tracks.append(pending_meta)
            pending_meta = None
        else:
            # Bare filename/URI line without #EXTINF
            stem = Path(url.urlsplit(line).path).stem if "://" in line else Path(line).stem
            mid = _extract_song_mid_from_uri(line)
            if stem or mid:
                tracks.append(
                    {
                        "mid": mid,
                        "title": stem or mid,
                        "singers": "",
                        "album": pending_album,
                        "duration": "",
                        "playlist_id": playlist_id,
                        "playlist_name": playlist_name,
                        "imported_at": import_iso,
                    }
                )
            pending_album = ""

    if pending_meta is not None and (pending_meta["title"] or pending_meta["mid"]):
        tracks.append(pending_meta)
    return tracks


def _parse_csv_tracks(text, file_path, import_iso):
    tracks = []
    default_pl = Path(file_path).stem
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        if not isinstance(row, dict):
            continue
        norm = {
            str(k).strip().lstrip("\ufeff").lower(): (str(v).strip() if v is not None else "")
            for k, v in row.items()
            if k is not None
        }

        def pick(*keys):
            for k in keys:
                if norm.get(k):
                    return norm[k]
            return ""

        title = pick("title", "name", "songname", "song_name", "歌名", "歌曲", "标题")
        mid = pick("songmid", "mid", "song_mid", "id", "song_id", "songid", "歌曲id")
        if not title and not mid:
            continue
        tracks.append(
            {
                "mid": mid,
                "title": title,
                "singers": pick("singers", "singer", "artist", "artists", "歌手", "演唱者"),
                "album": pick("album", "albumname", "album_name", "专辑"),
                "duration": pick("duration", "interval", "duration_sec", "length", "时长"),
                "playlist_id": pick("playlist_id", "disstid", "playlistid", "歌单id"),
                "playlist_name": pick("playlist_name", "playlist", "dissname", "folder", "歌单", "歌单名称", "收藏夹") or default_pl,
                "imported_at": pick("imported_at", "exported_at", "added_at", "time", "timestamp", "导入时间", "收藏时间") or import_iso,
            }
        )
    return tracks


def _normalize_json_track(raw_song, *, pl_id="", pl_name="", exported_at=""):
    if not isinstance(raw_song, dict):
        return None
    mid = str(
        raw_song.get("songmid")
        or raw_song.get("mid")
        or raw_song.get("song_mid")
        or raw_song.get("id")
        or raw_song.get("songid")
        or raw_song.get("song_id")
        or ""
    ).strip()
    title = str(
        raw_song.get("title")
        or raw_song.get("name")
        or raw_song.get("songname")
        or raw_song.get("song_name")
        or raw_song.get("歌名")
        or ""
    ).strip()
    if not title and not mid:
        return None
    singers = _extract_singers(
        raw_song.get("singers")
        or raw_song.get("singer")
        or raw_song.get("artists")
        or raw_song.get("artist")
        or raw_song.get("歌手")
    )
    album = _extract_album(
        raw_song.get("album")
        or raw_song.get("albumname")
        or raw_song.get("album_name")
        or raw_song.get("专辑")
    )
    duration = raw_song.get("duration")
    if duration is None:
        duration = raw_song.get("interval")
    if duration is None:
        duration = raw_song.get("duration_sec") or raw_song.get("length") or raw_song.get("时长")

    row_pl_id = str(raw_song.get("playlist_id") or raw_song.get("disstid") or pl_id or "").strip()
    row_pl_name = str(
        raw_song.get("playlist_name")
        or raw_song.get("playlist")
        or raw_song.get("dissname")
        or raw_song.get("folder")
        or pl_name
        or ""
    ).strip()
    stamp = (
        raw_song.get("imported_at")
        or raw_song.get("exported_at")
        or raw_song.get("added_at")
        or raw_song.get("fav_time")
        or raw_song.get("time")
        or exported_at
    )
    return {
        "mid": mid,
        "title": title,
        "singers": singers,
        "album": album,
        "duration": duration,
        "playlist_id": row_pl_id,
        "playlist_name": row_pl_name,
        "imported_at": stamp,
    }


def _extract_json_community_tracks(payload, default_pl_name, default_ts):
    tracks = []

    def walk_playlist(pl_obj, outer_ts):
        if not isinstance(pl_obj, dict):
            return
        pl_id = str(pl_obj.get("playlist_id") or pl_obj.get("disstid") or pl_obj.get("id") or "").strip()
        pl_name = str(
            pl_obj.get("playlist_name")
            or pl_obj.get("dissname")
            or pl_obj.get("name")
            or pl_obj.get("title")
            or default_pl_name
        ).strip()
        pl_ts = pl_obj.get("exported_at") or pl_obj.get("imported_at") or pl_obj.get("updated_at") or outer_ts
        song_list = None
        for sk in ("songs", "songlist", "tracks", "items", "list", "medias"):
            if isinstance(pl_obj.get(sk), list):
                song_list = pl_obj[sk]
                break
        if song_list is not None:
            for s in song_list:
                norm = _normalize_json_track(s, pl_id=pl_id, pl_name=pl_name, exported_at=pl_ts)
                if norm:
                    tracks.append(norm)
        else:
            norm = _normalize_json_track(pl_obj, pl_id="", pl_name=default_pl_name, exported_at=outer_ts)
            if norm:
                tracks.append(norm)

    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict) and any(isinstance(item.get(k), list) for k in ("songs", "songlist", "tracks")):
                walk_playlist(item, default_ts)
            else:
                norm = _normalize_json_track(item, pl_name=default_pl_name, exported_at=default_ts)
                if norm:
                    tracks.append(norm)
        return tracks

    if isinstance(payload, dict):
        top_ts = payload.get("exported_at") or payload.get("imported_at") or payload.get("generated_at") or default_ts
        for pk in ("playlists", "disslist", "folders", "collections"):
            if isinstance(payload.get(pk), list):
                for pl in payload[pk]:
                    walk_playlist(pl, top_ts)
                return tracks
        if isinstance(payload.get("data"), dict):
            nested = _extract_json_community_tracks(payload["data"], default_pl_name, top_ts)
            if nested:
                return nested
        if isinstance(payload.get("data"), list):
            return _extract_json_community_tracks(payload["data"], default_pl_name, top_ts)
        walk_playlist(payload, top_ts)
    return tracks


def qq_music_community_sync(cs, scope=""):
    """Pure offline read-only import of QQ Music playlists exported by community ``qq-music-cli``."""
    files = _collect_local_files(
        cs,
        scope,
        _COMMUNITY_EXTS,
        default_connector_id="qq-music-community",
    )
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    dedup_tracks = {}
    duplicates_skipped = 0
    playlists_seen = set()

    for fpath in files:
        suffix = fpath.suffix.lower()
        file_mtime = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        if suffix in (".m3u", ".m3u8"):
            raw_tracks = _parse_m3u8_tracks(_read_text_safe(cs, fpath), fpath, file_mtime)
        elif suffix == ".csv":
            raw_tracks = _parse_csv_tracks(_read_text_safe(cs, fpath), fpath, file_mtime)
        else:
            payload = _load_json_or_jsonl(cs, fpath)
            raw_tracks = _extract_json_community_tracks(payload, fpath.stem, file_mtime)

        for tr in raw_tracks:
            title = str(tr.get("title") or "").strip()
            mid = str(tr.get("mid") or "").strip()
            singers = str(tr.get("singers") or "").strip()
            album = str(tr.get("album") or "").strip()
            pl_id = str(tr.get("playlist_id") or "").strip()
            pl_name = str(tr.get("playlist_name") or fpath.stem).strip()
            dur_str = _format_duration_sec(tr.get("duration"))
            stamp = _normalize_timestamp(cs, tr.get("imported_at"), file_mtime)

            if not title and not mid:
                continue

            # Deduplicate by (playlist_id_or_name, song_mid_or_id)
            pl_bucket = pl_id or hashlib.sha256(pl_name.lower().encode("utf-8")).hexdigest()[:12]
            song_bucket = mid or hashlib.sha256(
                f"{title.lower()}|{singers.lower()}|{album.lower()}".encode("utf-8")
            ).hexdigest()[:16]
            dedup_key = f"{pl_bucket}:{song_bucket}"

            if dedup_key in dedup_tracks:
                duplicates_skipped += 1
                continue
            if len(dedup_tracks) >= MAX_COMMUNITY_TRACKS:
                continue

            playlists_seen.add(pl_id or pl_name)

            lines = [
                "来源：第三方社区版离线导入（jinhuang712/qq-music-cli 或本地歌单文件，只读）",
                f"歌单：{pl_name}" + (f"（ID: {pl_id}）" if pl_id else ""),
                f"歌曲：{title or mid}",
            ]
            if singers:
                lines.append(f"歌手：{singers}")
            if album:
                lines.append(f"专辑：{album}")
            if dur_str:
                lines.append(f"时长：{dur_str}")
            if mid:
                lines.append(f"歌曲 MID/ID：{mid}")
            lines.append(f"导入时间：{stamp}")

            display_title = f"QQ音乐(社区版) · {title or mid}" + (f" - {singers}" if singers else "")
            dedup_tracks[dedup_key] = cs.entry(
                f"qq-music-community:track:{dedup_key}",
                stamp,
                display_title,
                "\n".join(lines),
                mine=1,
            )

    if not dedup_tracks:
        raise cs.Failure("empty")

    summary_lines = [
        "版本声明：第三方社区版（封装社区开源工具 jinhuang712/qq-music-cli 的本地导出快照，非腾讯音乐官方接口）",
        "稳定性提示：社区工具依赖非官方 Web API，平台接口变更时导出可能失效；如需官方通道请选用「QQ 音乐」官方技能连接器。",
        "权限模式：纯本地离线只读（不登录账号、不保存 Cookie、不支持播放控制或修改歌单）",
        f"扫描文件数：{len(files)} 个",
        f"歌单/收藏夹数：{len(playlists_seen)} 个",
        f"唯一曲目数：{len(dedup_tracks)} 首" + (f"（去重跳过 {duplicates_skipped} 首）" if duplicates_skipped else ""),
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry(
        "qq-music-community:summary",
        now_iso,
        "QQ音乐歌单(社区版) · 本地导入汇总",
        "\n".join(summary_lines),
        mine=1,
    )
    return [summary] + list(dedup_tracks.values())

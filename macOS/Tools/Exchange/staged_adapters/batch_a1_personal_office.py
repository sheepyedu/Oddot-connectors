"""Staged Batch A1 personal & office Oddot adapters (pure Python 3.12 stdlib only).

Connectors in this batch:
- flomo: Local free HTML/ZIP/JSON export import + Official Remote MCP read/search
- tencent-meeting-mcp: Official local/remote MCP (write-gated) + official snapshot import
- feishu-workspace: Official lark-cli JSON/JSONL import + Official read-only OpenAPI
- zhihu-mcp: Official Zhihu Unified MCP + OpenAPI public collections completeness check + local export

Must import cleanly under ``python3.12 -I -S -B`` with zero third-party dependencies.
"""

from __future__ import annotations

import gzip
import hashlib
import html as html_lib
import io
import ipaddress
import json
import re
import ssl
import time
import urllib.error
import urllib.parse as url
import urllib.request
import zipfile
import zlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

EXTRA_HOSTS = {
    "flomoapp.com",
    "open.feishu.cn",
    "open.larksuite.com",
    "api.meeting.qq.com",
    "mcp.meeting.tencent.com",
    "developer.zhihu.com",
    "openapi.zhihu.com",
}

CLOUD_SERVICES = (
    "flomo",
    "tencent-meeting-mcp",
    "feishu-workspace",
    "zhihu-mcp",
)

ALL_NEW_SERVICES = (
    "flomo",
    "tencent-meeting-mcp",
    "feishu-workspace",
    "zhihu-mcp",
)

MCP_PROTOCOL_VERSION = "2025-06-18"
MAX_HTTP_BYTES = 8 * 1024 * 1024
MAX_LOCAL_FILE_BYTES = 64 * 1024 * 1024
MAX_ZIP_ENTRIES = 500
MAX_ZIP_TOTAL_ENTRIES = 50_000
MAX_ZIP_TOTAL_BYTES = 64 * 1024 * 1024

FLOMO_MCP_URL = "https://flomoapp.com/mcp"
TENCENT_MEETING_MCP_URL = "https://mcp.meeting.tencent.com/mcp"
FEISHU_API_BASE = "https://open.feishu.cn/open-apis"
LARK_API_BASE = "https://open.larksuite.com/open-apis"
ZHIHU_MCP_URL = "https://developer.zhihu.com/api/mcp/global_search/v1/sse"
ZHIHU_OPENAPI_BASE = "https://openapi.zhihu.com/openapi"

ADAPTER_SPECS = [
    {
        "id": "flomo",
        "zh": "flomo 浮墨笔记",
        "en": "flomo Notes",
        "scope_zh": "本地 HTML/ZIP 免费导出导入或官方远程 MCP 只读检索",
        "scope_en": "Free local HTML/ZIP export import or official remote MCP search",
        "source_type": "hybrid_mcp_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://v.flomoapp.com/mine/?source=export",
        "portal_zh": "flomo 导出与官方 MCP",
        "portal_en": "flomo Export & Official MCP",
        "symbol": "lightbulb.fill",
        "accent_group": "green",
        "live_mcp": {
            "enabled": True,
            "endpoint": FLOMO_MCP_URL,
            "auth_mode": "bearerHeader",
            "read_actions": ["flomo_search"],
            "write_risk": "mutating",
            "note": "Read-only memo search runs automatically; creating or editing memos requires confirmation.",
        },
        "upstream_refs": [
            "https://help.flomoapp.com/advance/export.html",
            "https://flomoapp.com/mcp",
        ],
        "kit_files": [
            "一键导入flomo导出文件.command",
            "sample-flomo.html",
        ],
        "summary_notes": (
            "Supports zero-membership local HTML/ZIP/JSON export parsing with SHA-256 deduplication "
            "and official Streamable HTTP MCP at https://flomoapp.com/mcp."
        ),
    },
    {
        "id": "tencent-meeting-mcp",
        "zh": "腾讯会议官方 MCP",
        "en": "Tencent Meeting MCP",
        "scope_zh": "官方本地/远程 MCP 与会议纪要快照，预约变更强制确认",
        "scope_en": "Official local/remote MCP and snapshots with write confirmation",
        "source_type": "hybrid_mcp_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://cloud.tencent.com/product/wemeet",
        "portal_zh": "腾讯会议开放平台",
        "portal_en": "Tencent Meeting Platform",
        "symbol": "video.circle.fill",
        "accent_group": "blue",
        "live_mcp": {
            "enabled": True,
            "endpoint": TENCENT_MEETING_MCP_URL,
            "local_proxy_supported": True,
            "auth_mode": "optionalBearerHeader",
            "read_actions": ["list_meetings", "get_meeting_schedule", "get_meeting_minutes", "list_recordings"],
            "write_risk": "mutating",
            "note": "Schedule, recording and minutes lookup are read-only; book/create/schedule/modify/cancel/delete are write-gated.",
        },
        "upstream_refs": [
            "https://cloud.tencent.com/document/product/1095",
            "https://mcp.meeting.tencent.com/mcp",
        ],
        "kit_files": [
            "一键配置腾讯会议官方MCP.command",
            "sample-tencent-meeting-mcp.json",
        ],
        "summary_notes": (
            "Paired with built-in local tencent-meeting; adds official local/remote MCP and recurring-instance "
            "snapshot parsing with host/role and minutes permission metadata."
        ),
    },
    {
        "id": "feishu-workspace",
        "zh": "飞书日历文档与任务",
        "en": "Feishu Workspace",
        "scope_zh": "通过只读 OpenAPI 或本地导出同步日程、任务、文档正文、妙记和视频会议记录",
        "scope_en": "Read-only calendar, tasks, Docx, Wiki, Minutes and video meeting records",
        "source_type": "hybrid_api_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://open.feishu.cn/app",
        "portal_zh": "飞书开放平台",
        "portal_en": "Feishu Open Platform",
        "symbol": "calendar.badge.clock",
        "accent_group": "teal",
        "live_mcp": {
            "enabled": False,
            "endpoint": FEISHU_API_BASE,
            "auth_mode": "bearerHeader",
            "read_actions": [],
            "write_risk": "mutating",
            "note": "Strictly read-only sync for Calendar, Drive, Docx, Wiki, Minutes, VC and Tasks; complements built-in IM feishu connector.",
        },
        "upstream_refs": [
            "https://open.feishu.cn/document/server-docs/calendar-v4/calendar/list",
            "https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/task-v2/task/list",
            "https://open.feishu.cn/document/server-docs/docs/drive-v1/file/list",
        ],
        "kit_files": [
            "一键同步飞书日历文档任务.command",
            "sample-feishu-workspace.jsonl",
        ],
        "summary_notes": (
            "Extends built-in IM feishu with Calendar (tenant+event_id dedup), Docx/Wiki bodies, Minutes, VC and Tasks "
            "via official lark-cli local exports or strictly read-only OpenAPI GET endpoints."
        ),
    },
    {
        "id": "zhihu-mcp",
        "zh": "知乎 MCP 与公开收藏夹",
        "en": "Zhihu MCP & Collections",
        "scope_zh": "官方统一 MCP 检索、公开收藏夹分页核验与本地快照导入",
        "scope_en": "Official Zhihu MCP search, public collections check & local import",
        "source_type": "hybrid_mcp_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://openapi.zhihu.com",
        "portal_zh": "知乎开放平台与 MCP",
        "portal_en": "Zhihu Open Platform & MCP",
        "symbol": "questionmark.circle.fill",
        "accent_group": "blue",
        "live_mcp": {
            "enabled": True,
            "endpoint": ZHIHU_MCP_URL,
            "auth_mode": "bearerHeader",
            "read_actions": ["search_zhihu_mcp"],
            "write_risk": "mutating",
            "note": "Official Zhihu MCP search and public collection pagination completeness verification; private collections excluded unless authorized.",
        },
        "upstream_refs": [
            "https://openapi.zhihu.com",
            "https://developer.zhihu.com/api/mcp/global_search/v1/sse",
        ],
        "kit_files": [
            "一键准备知乎MCP与收藏夹.command",
            "sample-zhihu-mcp.json",
        ],
        "summary_notes": (
            "Complements zhihu-open with official Zhihu Unified MCP, OpenAPI public collections pagination "
            "completeness verification, and local JSON/JSONL import."
        ),
    },
]


# ---------------------------------------------------------------------------
# Standalone-compatible core primitives (delegate to cs when provided)
# ---------------------------------------------------------------------------


class _StandaloneFailure(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, failure_cls):
        self._failure_cls = failure_cls

    def redirect_request(self, *args, **kwargs):
        raise self._failure_cls("redirect")


def _failure_cls(cs):
    return cs.Failure if cs is not None and hasattr(cs, "Failure") else _StandaloneFailure


def _raise(cs, code):
    raise _failure_cls(cs)(code)


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _millis(cs, value):
    if cs is not None and hasattr(cs, "millis"):
        return cs.millis(value)
    if value is None or isinstance(value, bool):
        _raise(cs, "format")
    s = str(value).strip()
    if not s:
        _raise(cs, "format")
    if re.fullmatch(r"\d{9,13}(\.\d+)?", s):
        num = float(s)
        if num <= 0 or num != num or num == float("inf"):
            _raise(cs, "format")
        return int(num * (1 if num >= 10**12 else 1000))
    norm = s.replace("Z", "+00:00")
    if re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?", norm):
        parts = re.split(r"[ T]", norm, maxsplit=1)
        y, mo, d = parts[0].split("/")
        norm = f"{int(y):04d}-{int(mo):02d}-{int(d):02d}" + (" " + parts[1] if len(parts) > 1 else "")
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        _raise(cs, "format")
    return int(dt.timestamp() * 1000)


def _safe_stamp(cs, value, fallback):
    if cs is not None and hasattr(cs, "_safe_stamp"):
        return cs._safe_stamp(value, fallback)
    if value is None or isinstance(value, bool):
        return fallback
    s = str(value).strip()
    if not s or s == "0":
        return fallback
    try:
        _millis(cs, s)
        return s
    except _failure_cls(cs):
        return fallback


def _entry(cs, key, stamp, title, body, mine=None):
    if cs is not None and hasattr(cs, "entry"):
        return cs.entry(key, stamp, title, body, mine=mine)
    if not key or not stamp or not isinstance(title, str) or not isinstance(body, str):
        _raise(cs, "format")
    return (str(key), _millis(cs, stamp), mine, title[:500], body[:12000])


def _strip_bearer(cs, token):
    if cs is not None and hasattr(cs, "_strip_bearer"):
        return cs._strip_bearer(token)
    raw = str(token or "").strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    if not re.fullmatch(r"[!-~]{6,16384}", raw):
        _raise(cs, "auth")
    return raw


def _optional_bearer_headers(cs, token):
    if cs is not None and hasattr(cs, "_optional_bearer_headers"):
        return cs._optional_bearer_headers(token)
    raw = str(token or "").strip()
    if not raw:
        return {}
    bare = raw[7:].strip() if raw.lower().startswith("bearer ") else raw
    if not re.fullmatch(r"[!-~]{1,16384}", bare):
        _raise(cs, "auth")
    return {"Authorization": "Bearer " + bare}


def _header(cs, headers, name, default=""):
    if cs is not None and hasattr(cs, "_header"):
        return cs._header(headers, name, default)
    if not headers:
        return default
    target = name.lower()
    for k, v in headers.items():
        if k.lower() == target:
            return v
    return default


def _pack_headers(msg):
    out = {}
    if not msg:
        return out
    items = msg.items() if hasattr(msg, "items") else []
    for k, v in items:
        existing = next((ek for ek in out if ek.lower() == k.lower()), None)
        if existing is not None:
            sep = "\n" if k.lower() == "set-cookie" else ", "
            out[existing] = out[existing] + sep + v
        else:
            out[k] = v
    return out


def _maybe_gunzip(cs, raw, resp_headers=None):
    if cs is not None and hasattr(cs, "_maybe_gunzip"):
        return cs._maybe_gunzip(raw, resp_headers)
    if not raw:
        return raw
    is_gz = (raw[:2] == b"\x1f\x8b") or ("gzip" in _header(cs, resp_headers, "Content-Encoding").lower())
    if not is_gz:
        return raw
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            out = gz.read(MAX_HTTP_BYTES + 1)
    except OSError:
        _raise(cs, "format")
    if len(out) > MAX_HTTP_BYTES:
        _raise(cs, "size")
    return out


def _html_to_text(cs, raw_html):
    if cs is not None and hasattr(cs, "_html_to_text"):
        return cs._html_to_text(raw_html)
    if not raw_html:
        return ""

    class _Plain(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []
            self._skip = 0

        def handle_starttag(self, tag, attrs):
            tl = tag.lower()
            if tl in ("script", "style"):
                self._skip += 1
            elif tl in ("br", "p", "div", "li"):
                self.parts.append("\n")

        def handle_endtag(self, tag):
            if tag.lower() in ("script", "style") and self._skip > 0:
                self._skip -= 1

        def handle_data(self, data):
            if not self._skip:
                self.parts.append(data)

    p = _Plain()
    p.feed(str(raw_html))
    p.close()
    text = html_lib.unescape("".join(p.parts))
    lines = [ln.strip() for ln in text.splitlines()]
    out = []
    blank = False
    for ln in lines:
        if not ln:
            if not blank and out:
                out.append("")
            blank = True
        else:
            out.append(ln)
            blank = False
    return "\n".join(out).strip()


def _mcp_tool_digest(cs, name, description, input_schema):
    if cs is not None and hasattr(cs, "_mcp_tool_digest"):
        return cs._mcp_tool_digest(name, description, input_schema)
    schema_json = json.dumps(
        input_schema if isinstance(input_schema, dict) else {},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    material = f"{name}\n{description}\n{schema_json}".encode("utf-8")
    return schema_json, hashlib.sha256(material).hexdigest()


def _make_tool_row(cs, name, description, schema, risk="read"):
    if cs is not None and hasattr(cs, "_make_tool_row"):
        return cs._make_tool_row(name, description, schema, risk=risk)
    schema_json, digest = _mcp_tool_digest(cs, name, description, schema)
    return (name, description, schema_json, digest, risk)


def _parse_sse_jsonrpc(cs, raw_bytes, req_id=None):
    if cs is not None and hasattr(cs, "_parse_sse_jsonrpc"):
        return cs._parse_sse_jsonrpc(raw_bytes, req_id=req_id)
    text = raw_bytes.decode("utf-8", errors="replace")
    frames = []
    data_lines = []

    def flush():
        nonlocal data_lines
        if not data_lines:
            return
        chunk = "\n".join(data_lines).strip()
        data_lines = []
        if chunk and chunk != "[DONE]":
            try:
                obj = json.loads(chunk)
                if isinstance(obj, dict):
                    frames.append(obj)
            except ValueError:
                pass

    for line in text.splitlines():
        if line == "":
            flush()
            continue
        if line.startswith(":"):
            continue
        if line.startswith("data:"):
            val = line[5:]
            if val.startswith(" "):
                val = val[1:]
            data_lines.append(val)
    flush()

    if req_id is not None:
        for frame in frames:
            if frame.get("id") == req_id:
                return frame
    for frame in reversed(frames):
        if "result" in frame or "error" in frame:
            return frame
    _raise(cs, "format")


# ---------------------------------------------------------------------------
# Security: HTTPS host allowlist, local/LAN SSRF guard, safe file reading
# ---------------------------------------------------------------------------


_LINK_LOCAL_V4 = ipaddress.ip_network("169.254.0.0/16")
_LINK_LOCAL_V6 = ipaddress.ip_network("fe80::/10")
_RFC1918_V4 = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_LOOPBACK_V4 = ipaddress.ip_network("127.0.0.0/8")
_METADATA_HOSTNAMES = {
    "metadata.google.internal",
    "metadata",
    "metadata.goog",
    "metadata.tencentyun.com",
    "metadata.aliyun.com",
}
_OBFUSCATED_IP_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+))*$", re.IGNORECASE)
_VALID_HOSTNAME_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)


def _validate_https_host(cs, uri, allowed_hosts):
    if not isinstance(uri, str) or not uri.strip() or any(ord(ch) <= 32 for ch in uri):
        _raise(cs, "destination")
    p = url.urlsplit(uri)
    if (
        p.scheme != "https"
        or p.fragment
        or p.username is not None
        or p.password is not None
        or p.netloc not in allowed_hosts
    ):
        _raise(cs, "destination")
    return p


def _validate_local_uri(cs, uri):
    if cs is not None and hasattr(cs, "_validate_local_or_lan_uri"):
        return cs._validate_local_or_lan_uri(uri, allow_public_https=False)
    if not isinstance(uri, str) or not uri.strip() or any(ord(ch) <= 32 for ch in uri):
        _raise(cs, "destination")
    p = url.urlsplit(uri)
    if p.scheme not in ("http", "https") or p.fragment or not p.hostname:
        _raise(cs, "destination")
    if p.username is not None or p.password is not None:
        _raise(cs, "destination")
    try:
        port = p.port
    except ValueError:
        _raise(cs, "destination")
    if port is not None and not (1 <= port <= 65535):
        _raise(cs, "destination")
    raw_host = p.hostname.lower().rstrip(".")
    if not raw_host or "%" in raw_host or raw_host in _METADATA_HOSTNAMES or raw_host.endswith(".internal"):
        _raise(cs, "destination")
    ip_obj = None
    try:
        ip_obj = ipaddress.ip_address(raw_host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
            _raise(cs, "destination")
        if isinstance(ip_obj, ipaddress.IPv4Address):
            if ip_obj in _LINK_LOCAL_V4 or str(ip_obj) == "100.100.100.200":
                _raise(cs, "destination")
            if (ip_obj in _LOOPBACK_V4) or any(ip_obj in net for net in _RFC1918_V4):
                return p
            _raise(cs, "destination")
        if ip_obj in _LINK_LOCAL_V6 or not ip_obj.is_loopback:
            _raise(cs, "destination")
        return p
    if _OBFUSCATED_IP_RE.fullmatch(raw_host) or not _VALID_HOSTNAME_RE.fullmatch(raw_host):
        _raise(cs, "destination")
    if raw_host == "localhost" or raw_host.endswith(".local"):
        return p
    _raise(cs, "destination")


_NON_HTTP_SCHEME_RE = re.compile(
    r"^(?:(?!https?://)[a-z][a-z0-9+.-]*://|(?:file|gopher|ftp|javascript|data):)",
    re.IGNORECASE,
)

_SENSITIVE_QUERY_KEYS = {
    "pwd",
    "passcode",
    "password",
    "passwd",
    "token",
    "access_token",
    "refresh_token",
    "key",
    "api_key",
    "apikey",
    "secret",
    "code",
    "auth",
    "sig",
    "signature",
    "ticket",
    "session",
}


def _reject_non_http_url_scheme(cs, scope_str):
    if scope_str and _NON_HTTP_SCHEME_RE.match(scope_str):
        _raise(cs, "destination")


def _scrub_url_secrets(raw_url):
    s = str(raw_url or "").strip()
    if not s or not s.lower().startswith("https://"):
        return ""
    try:
        p = url.urlsplit(s)
    except ValueError:
        return ""
    if p.scheme.lower() != "https" or not p.hostname:
        return ""
    netloc = p.hostname
    if p.port is not None:
        netloc = f"{netloc}:{p.port}"
    kept_params = []
    for k, v in url.parse_qsl(p.query, keep_blank_values=True):
        kl = k.strip().lower()
        if kl in _SENSITIVE_QUERY_KEYS or any(
            bad in kl for bad in ("password", "passcode", "passwd", "secret", "token", "api_key", "apikey")
        ):
            continue
        kept_params.append((k, v))
    clean_query = url.urlencode(kept_params, doseq=True)
    return url.urlunsplit(("https", netloc, p.path, clean_query, ""))


def _ssl_context(cs=None):
    here = Path(__file__).resolve()
    candidates = [
        here.parents[1] / "Connector/dependencies/certifi/cacert.pem",
        here.parents[2] / "Resources/Connector/dependencies/certifi/cacert.pem",
    ]
    if cs is not None and getattr(cs, "__file__", None):
        cs_path = Path(cs.__file__).resolve()
        if len(cs_path.parents) > 1:
            candidates.insert(0, cs_path.parents[1] / "Connector/dependencies/certifi/cacert.pem")
    for ca in candidates:
        if ca.exists():
            return ssl.create_default_context(cafile=str(ca))
    return ssl.create_default_context()


def _fetch_https_raw(cs, uri, headers, body=None, method=None, *, allowed_hosts, transport_raw=None):
    _validate_https_host(cs, uri, allowed_hosts)
    if transport_raw is not None:
        status, resp_headers, raw = (
            transport_raw(uri, headers, body) if method is None else transport_raw(uri, headers, body, method)
        )
        if isinstance(raw, (bytes, bytearray)) and len(raw) > MAX_HTTP_BYTES:
            _raise(cs, "size")
        return status, resp_headers, raw
    p = url.urlsplit(uri)
    if cs is not None and p.netloc in getattr(cs, "HOSTS", ()) and hasattr(cs, "fetch_raw"):
        return cs.fetch_raw(uri, headers, body=body, method=method)
    failure_cls = _failure_cls(cs)
    opener = urllib.request.build_opener(
        _NoRedirect(failure_cls),
        urllib.request.HTTPSHandler(context=_ssl_context(cs)),
    )
    req = urllib.request.Request(uri, data=body, headers=headers or {}, method=method)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=20) as response:
                raw = response.read(MAX_HTTP_BYTES + 1)
                if len(raw) > MAX_HTTP_BYTES:
                    _raise(cs, "size")
                return response.status, _pack_headers(response.headers), raw
        except urllib.error.HTTPError as e:
            if e.code >= 500 and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raw = e.read(MAX_HTTP_BYTES + 1) if hasattr(e, "read") else b""
            if len(raw) > MAX_HTTP_BYTES:
                _raise(cs, "size")
            return e.code, _pack_headers(getattr(e, "headers", None)), raw
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                _raise(cs, "network")


def _fetch_local_raw(cs, uri, headers, body=None, method=None, *, transport_raw=None):
    _validate_local_uri(cs, uri)
    if transport_raw is not None:
        status, resp_headers, raw = (
            transport_raw(uri, headers, body) if method is None else transport_raw(uri, headers, body, method)
        )
        if isinstance(raw, (bytes, bytearray)) and len(raw) > MAX_HTTP_BYTES:
            _raise(cs, "size")
        return status, resp_headers, raw
    if cs is not None and hasattr(cs, "fetch_local_raw"):
        return cs.fetch_local_raw(uri, headers, body=body, method=method, allow_public_https=False)
    failure_cls = _failure_cls(cs)
    opener = urllib.request.build_opener(
        _NoRedirect(failure_cls),
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(context=_ssl_context(cs)),
    )
    req = urllib.request.Request(uri, data=body, headers=headers or {}, method=method)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=20) as response:
                raw = response.read(MAX_HTTP_BYTES + 1)
                if len(raw) > MAX_HTTP_BYTES:
                    _raise(cs, "size")
                return response.status, _pack_headers(response.headers), raw
        except urllib.error.HTTPError as e:
            if e.code >= 500 and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raw = e.read(MAX_HTTP_BYTES + 1) if hasattr(e, "read") else b""
            if len(raw) > MAX_HTTP_BYTES:
                _raise(cs, "size")
            return e.code, _pack_headers(getattr(e, "headers", None)), raw
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                _raise(cs, "network")


def _http_json_https(cs, uri, headers, *, allowed_hosts, body=None, method="GET", transport_raw=None):
    status, resp_headers, raw = _fetch_https_raw(
        cs,
        uri,
        headers,
        body=body,
        method=method,
        allowed_hosts=allowed_hosts,
        transport_raw=transport_raw,
    )
    if status in (401, 403):
        _raise(cs, "auth")
    if status == 429:
        _raise(cs, "rate")
    if status >= 400:
        _raise(cs, "api")
    raw = _maybe_gunzip(cs, raw, resp_headers)
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        _raise(cs, "format")


def _decode_text_bytes(cs, raw_bytes):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    _raise(cs, "format")


def _read_bytes_safe(cs, path, *, max_bytes=MAX_LOCAL_FILE_BYTES):
    file = Path(path).expanduser()
    if file.is_symlink():
        _raise(cs, "size")
    if not file.exists() or not file.is_file():
        _raise(cs, "scope")
    if file.stat().st_size > max_bytes:
        _raise(cs, "size")
    return file.read_bytes()


def _read_text_safe(cs, path, *, max_bytes=MAX_LOCAL_FILE_BYTES):
    return _decode_text_bytes(cs, _read_bytes_safe(cs, path, max_bytes=max_bytes))


def _looks_like_local_path(scope, exts):
    s = str(scope or "").strip()
    if not s or s.lower().startswith(("http://", "https://")):
        return False
    p = Path(s).expanduser()
    if p.suffix.lower() in exts:
        return True
    if s.startswith(("~/", "/", "./", "../")) or "/" in s or "\\" in s:
        return True
    return False


def _collect_local_files(cs, scope, exts):
    """Resolve a single file or directory into a sorted list of non-symlink files."""
    p = Path(str(scope).strip()).expanduser()
    if p.is_symlink():
        _raise(cs, "size")
    if not p.exists():
        _raise(cs, "scope")
    if p.is_file():
        if p.suffix.lower() not in exts:
            _raise(cs, "format")
        return [p]
    if p.is_dir():
        found = []
        for child in sorted(p.iterdir()):
            if child.is_symlink() or child.name.startswith("."):
                continue
            if child.is_file() and child.suffix.lower() in exts:
                found.append(child)
            elif child.is_dir():
                for sub in sorted(child.iterdir()):
                    if sub.is_symlink() or sub.name.startswith("."):
                        continue
                    if sub.is_file() and sub.suffix.lower() in exts:
                        found.append(sub)
        if not found:
            _raise(cs, "empty")
        return found[:200]
    _raise(cs, "scope")


def _load_json_or_jsonl(cs, path):
    """Load JSON (dict/list) or JSONL/NDJSON from a safe non-symlink local file."""
    file = Path(path).expanduser()
    text = _read_text_safe(cs, file)
    suffix = file.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        items = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError:
                _raise(cs, "format")
            if not isinstance(obj, dict):
                _raise(cs, "format")
            if obj.get("_type") == "header":
                continue
            items.append(obj)
        return items
    try:
        parsed = json.loads(text)
    except ValueError:
        _raise(cs, "format")
    if not isinstance(parsed, (dict, list)):
        _raise(cs, "format")
    return parsed


# ---------------------------------------------------------------------------
# Streamable HTTP MCP client + strict write-risk classifier
# ---------------------------------------------------------------------------


_READ_PREFIX_RE = re.compile(
    r"^(?:get|list|query|read|search|fetch|describe|show|find|check|view|lookup|browse)[_-]",
    re.IGNORECASE,
)

# Unambiguous mutating / financial / security verbs that ALWAYS imply write risk even after a read prefix
_STRICT_WRITE_VERBS_RE = re.compile(
    r"(?:^|[_-])("
    r"create|update|edit|write|delete|del|remove|drop|destroy|insert|append|replace|"
    r"set|put|patch|post|send|submit|pay|book|reserve|buy|sell|claim|redeem|cancel|refund|issue|"
    r"grant|revoke|upload|import|place|control|unlock|lock|modify|change|reschedule|"
    r"dismiss|terminate|close|finish|invite|kick|mute|unmute|publish|vote|upvote|downvote|"
    r"follow|unfollow|comment|reply|like|unlike|add|save|transfer|dispatch|"
    r"login|cookie|make|sharelink|points|"
    r"execute|exec|trigger|toggle|start|stop|end"
    r")(?:$|[_-])",
    re.IGNORECASE,
)

# Standalone action verbs that are write when NOT preceded by a read prefix
# (e.g., `schedule_meeting` is write, whereas `get_meeting_schedule` is read)
_CONTEXT_WRITE_VERBS_RE = re.compile(
    r"(?:^|[_-])(schedule|order|share|collect|record|new|memo[_-]?write)(?:$|[_-])",
    re.IGNORECASE,
)

_DESC_EN_WRITE_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    r"create|update|edit|write|delete|del|remove|drop|destroy|insert|append|replace|"
    r"send|submit|pay|book|reserve|buy|sell|claim|redeem|cancel|refund|issue|"
    r"grant|revoke|upload|import|place|control|unlock|lock|modify|change|reschedule|"
    r"dismiss|terminate|invite|kick|mute|unmute|publish|vote|upvote|downvote|"
    r"follow|unfollow|like|unlike|transfer|dispatch|"
    r"login|cookie|make|sharelink|points|share|"
    r"execute|exec|trigger|toggle|mutate|schedule[_-]?meeting|end[_-]?meeting"
    r")(?:$|[^a-z0-9])",
    re.IGNORECASE,
)

_DESC_ZH_WRITE_RE = re.compile(
    r"(?:发布行程|确认约车|取消行程|下单|支付|付款|退款|退票|改签|出票|开票|预订|预定|预约|选座|值机|"
    r"删除|移除|清空|修改|更改|编辑|写入|创建|新建|新增|添加|上传|分享|转发|发布|发表|提交|发送|"
    r"登录|登陆|点赞|发帖|私信|领取|兑换|核销|充值|提现|转账|买入|卖出|"
    r"平仓|锁定|解锁|开锁|关锁|控制|重启|升级|刷机|执行|取消|终止|结束会议|踢出|静音|开启录制|分享链接|积分)"
)

_A1_NEGATED_EN_RE = re.compile(
    r"\b(?:read[-\s]?only|readonly|non[-\s]?destructive|"
    r"(?:does\s+not|doesn't|do\s+not|don't|cannot|can't|can\s+not|will\s+not|won't|never|without|no|not\s+(?:a\s+|to\s+)?)\s+"
    r"(?:(?:[a-z_-]+\s+){0,2}?"
    r"(?:create|creating|update|updating|edit|editing|write|writing|writes|delete|deleting|del|remove|removing|"
    r"drop|destroy|insert|append|replace|set|put|post|send|sending|submit|submitting|pay|paying|payment|payments|"
    r"book|booking|buy|buying|sell|selling|claim|claiming|redeem|redeeming|cancel|canceling|cancelling|"
    r"refund|refunding|issue|issuing|publish|publishing|confirm|confirming|reserve|reserving|withdraw|liquidate|"
    r"make|making|share|sharing|sharelink|points|grant|revoke|upload|uploading|import|importing|place|placing|"
    r"control|controlling|lock|locking|unlock|unlocking|modify|modifying|modification|modifications|"
    r"login|like|liking|cookie|cookies|order|ordering|orders|mutat(?:e|ing|ion)|change|changing)"
    r"(?:\s*(?:,\s*(?:or|and)|,|/|or|and)\s*(?:create|creating|update|updating|edit|editing|write|writing|writes|delete|deleting|del|remove|removing|"
    r"drop|destroy|insert|append|replace|set|put|post|send|sending|submit|submitting|pay|paying|payment|payments|"
    r"book|booking|buy|buying|sell|selling|claim|claiming|redeem|redeeming|cancel|canceling|cancelling|"
    r"refund|refunding|issue|issuing|publish|publishing|confirm|confirming|reserve|reserving|withdraw|liquidate|"
    r"make|making|share|sharing|sharelink|points|grant|revoke|upload|uploading|import|importing|place|placing|"
    r"control|controlling|lock|locking|unlock|unlocking|modify|modifying|modification|modifications|"
    r"login|like|liking|cookie|cookies|order|ordering|orders|mutat(?:e|ing|ion)|change|changing))*))\b",
    re.IGNORECASE,
)

_A1_ZH_NEG_VERBS = (
    r"(?:下单|支付|付款|退款|退票|改签|出票|开票|预订|预定|预约|选座|值机|删除|移除|清空|修改|更改|更新|编辑|"
    r"写入|写操作|创建|新建|新增|添加|上传|分享|转发|发布|发表|提交|发送|账号登录|用户登录|登录|登陆|点赞|"
    r"发帖|私信|领取|兑换|核销|充值|提现|转账|买入|卖出|平仓|锁定|解锁|开锁|关锁|控制|重启|升级|刷机|"
    r"执行|取消|终止|操作|约车|打车|分享链接|积分)"
)
_A1_NEGATED_ZH_RE = re.compile(
    r"(?:不会|不可|不能|禁止|无法|无需|不必|不支持|不涉及|不执行|不进行|不做|不含|不|免|无|非)"
    + _A1_ZH_NEG_VERBS
    + r"(?:[、/与和或及]?"
    + _A1_ZH_NEG_VERBS
    + r")*"
)


def _strip_negated_desc(text):
    s = str(text or "").strip()
    if not s:
        return ""
    s = _A1_NEGATED_EN_RE.sub(" ", s)
    s = _A1_NEGATED_ZH_RE.sub(" ", s)
    s = re.sub(r"\bpoints\s+of\s+interest\b", " ", s, flags=re.IGNORECASE)
    return s


def _classify_tool_risk(tool, *, extra_write_re=None, fail_closed_unknown=False):
    """Classify an MCP tool as 'read' or 'write', failing closed on EN & ZH write verbs in name & description."""
    if not isinstance(tool, dict):
        return "write"
    annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    if annotations.get("destructiveHint") is True:
        return "write"
    if annotations.get("readOnlyHint") is False:
        return "write"

    name = str(tool.get("name") or "").strip()
    desc = str(tool.get("description") or "").strip()
    if not name:
        return "write"
    norm = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    clean_desc = _strip_negated_desc(desc)
    norm_desc = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", clean_desc).lower()

    # Fail-closed: inspect EN & ZH write/financial/security verbs BEFORE readOnlyHint=True.
    if extra_write_re is not None and (extra_write_re.search(norm) or extra_write_re.search(norm_desc)):
        return "write"
    if _STRICT_WRITE_VERBS_RE.search(norm) or _DESC_ZH_WRITE_RE.search(name):
        return "write"
    if _DESC_EN_WRITE_RE.search(norm_desc) or _DESC_ZH_WRITE_RE.search(clean_desc):
        return "write"

    is_tm_strict = fail_closed_unknown or (extra_write_re is _TENCENT_MEETING_WRITE_RE)
    if _READ_PREFIX_RE.search(norm):
        return "read"
    if is_tm_strict:
        # Tencent Meeting MCP fails closed on unknown tool names even if readOnlyHint=True
        return "write"
    if _CONTEXT_WRITE_VERBS_RE.search(norm):
        return "write"
    if annotations.get("readOnlyHint") is True:
        return "read"
    return "read"


def _mcp_rpc_call(
    cs,
    endpoint,
    headers,
    method,
    *,
    params=None,
    session_id=None,
    request_id=1,
    allowed_hosts=None,
    allow_local=False,
    transport_raw=None,
    protocol_version=None,
):
    is_notification = method.startswith("notifications/")
    req_id = None if is_notification else request_id
    payload = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        payload["id"] = req_id
    if params is not None and not (is_notification and params == {}):
        if method == "initialize":
            p_dict = dict(params)
            caps = dict(p_dict.get("capabilities") or {})
            caps.pop("sampling", None)
            p_dict["capabilities"] = caps
            payload["params"] = p_dict
        else:
            payload["params"] = params

    req_headers = dict(headers or {})
    req_headers["Accept"] = "application/json, text/event-stream"
    req_headers["Content-Type"] = "application/json"
    if method != "initialize":
        req_headers["MCP-Protocol-Version"] = str(protocol_version or MCP_PROTOCOL_VERSION)
    if session_id:
        req_headers["Mcp-Session-Id"] = session_id

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if allow_local:
        status, resp_headers, raw = _fetch_local_raw(
            cs, endpoint, req_headers, body=body, method=None, transport_raw=transport_raw
        )
    else:
        status, resp_headers, raw = _fetch_https_raw(
            cs,
            endpoint,
            req_headers,
            body=body,
            method=None,
            allowed_hosts=allowed_hosts or set(),
            transport_raw=transport_raw,
        )

    new_session = _header(cs, resp_headers, "Mcp-Session-Id") or session_id
    if is_notification and status in (202, 204, 400, 404, 405, 501):
        return None, new_session
    if status in (401, 403):
        _raise(cs, "auth")
    if status == 429:
        _raise(cs, "rate")
    if status == 404 and session_id and method != "initialize" and not is_notification:
        if cs is not None and hasattr(cs, "_MCPSessionExpired"):
            raise cs._MCPSessionExpired()
        _raise(cs, "api")
    if status == 400 and method == "initialize":
        if cs is not None and hasattr(cs, "_MCPVersionError"):
            raise cs._MCPVersionError()
        _raise(cs, "api")
    if status >= 400:
        _raise(cs, "api")

    raw = _maybe_gunzip(cs, raw, resp_headers)
    if is_notification and (not raw or not raw.strip()):
        return None, new_session

    ctype = _header(cs, resp_headers, "Content-Type").lower()
    if "text/event-stream" in ctype:
        frame = _parse_sse_jsonrpc(cs, raw, req_id=req_id)
    else:
        if not raw or not raw.strip():
            if is_notification:
                return None, new_session
            _raise(cs, "format")
        try:
            frame = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            if b"data:" in raw:
                frame = _parse_sse_jsonrpc(cs, raw, req_id=req_id)
            else:
                _raise(cs, "format")

    if not isinstance(frame, dict):
        _raise(cs, "format")

    if "result" not in frame or isinstance(frame.get("result"), bool):
        top_code = str(frame.get("code") or "").strip()
        top_msg = str(frame.get("message") or frame.get("msg") or "")
        if (
            top_code in ("401", "403")
            or "鉴权失败" in top_msg
            or "令牌无效" in top_msg
            or "unauthorized" in top_msg.lower()
        ):
            _raise(cs, "auth")

    if frame.get("error"):
        err = frame["error"]
        code = err.get("code") if isinstance(err, dict) else None
        msg = str(err.get("message", "") if isinstance(err, dict) else err).lower()
        if (
            code in (-32001, -32002, 401, 403)
            or "unauth" in msg
            or "invalid token" in msg
            or "forbidden" in msg
            or "鉴权失败" in msg
            or "令牌无效" in msg
            or ("无效" in msg and any(k in msg for k in ("key", "token", "凭据", "鉴权")))
        ):
            _raise(cs, "auth")
        if code == 429 or "rate" in msg:
            _raise(cs, "rate")
        if method == "initialize" and any(
            k in msg for k in ("protocol version", "unsupported version", "unsupported protocol", "invalid version")
        ):
            if cs is not None and hasattr(cs, "_MCPVersionError"):
                raise cs._MCPVersionError()
        _raise(cs, "api")

    return frame.get("result"), new_session


def _is_legacy_sse_endpoint(endpoint):
    return (url.urlsplit(str(endpoint or "")).path or "").rstrip("/").lower().endswith("/sse")


def _mcp_session_handshake(
    cs,
    endpoint,
    headers,
    *,
    allowed_hosts=None,
    allow_local=False,
    transport_raw=None,
    extra_write_re=None,
):
    if _is_legacy_sse_endpoint(endpoint) and cs is not None and hasattr(cs, "_mcp_legacy_sse_exchange"):
        if not allow_local:
            _validate_https_host(cs, endpoint, allowed_hosts or set())
        else:
            _validate_local_uri(cs, endpoint)
        res_map = cs._mcp_legacy_sse_exchange(
            endpoint,
            headers,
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
            allow_local=allow_local,
        )
        list_res = res_map.get(2)
        if not isinstance(list_res, dict) or not isinstance(list_res.get("tools"), list):
            _raise(cs, "format")
        raw_tools = list_res["tools"]
        session_id = None
    else:
        negotiated_ver = MCP_PROTOCOL_VERSION
        session_id = None
        last_err = None
        for ver in ("2025-06-18", "2025-03-26", "2024-11-05"):
            init_params = {
                "protocolVersion": ver,
                "capabilities": {},
                "clientInfo": {"name": "Oddot", "version": "1.0.0"},
            }
            try:
                init_res, session_id = _mcp_rpc_call(
                    cs,
                    endpoint,
                    headers,
                    "initialize",
                    params=init_params,
                    session_id=None,
                    request_id=1,
                    allowed_hosts=allowed_hosts,
                    allow_local=allow_local,
                    transport_raw=transport_raw,
                )
                if isinstance(init_res, dict) and str(init_res.get("protocolVersion") or "").strip():
                    negotiated_ver = str(init_res["protocolVersion"]).strip()
                else:
                    negotiated_ver = ver
                break
            except _failure_cls(cs) as err:
                if cs is not None and hasattr(cs, "_MCPVersionError") and isinstance(err, cs._MCPVersionError):
                    last_err = err
                    continue
                raise
        else:
            raise last_err or _failure_cls(cs)("api")

        _, session_id = _mcp_rpc_call(
            cs,
            endpoint,
            headers,
            "notifications/initialized",
            params=None,
            session_id=session_id,
            allowed_hosts=allowed_hosts,
            allow_local=allow_local,
            transport_raw=transport_raw,
            protocol_version=negotiated_ver,
        )

        raw_tools = []
        cursor = None
        recovered = False
        page_idx = 0
        while page_idx < 5:
            params = {"cursor": cursor} if cursor else {}
            try:
                res, session_id = _mcp_rpc_call(
                    cs,
                    endpoint,
                    headers,
                    "tools/list",
                    params=params,
                    session_id=session_id,
                    request_id=2 + page_idx,
                    allowed_hosts=allowed_hosts,
                    allow_local=allow_local,
                    transport_raw=transport_raw,
                    protocol_version=negotiated_ver,
                )
            except _failure_cls(cs) as err:
                if (
                    not recovered
                    and cs is not None
                    and hasattr(cs, "_MCPSessionExpired")
                    and isinstance(err, cs._MCPSessionExpired)
                ):
                    recovered = True
                    init_res, session_id = _mcp_rpc_call(
                        cs,
                        endpoint,
                        headers,
                        "initialize",
                        params={
                            "protocolVersion": negotiated_ver,
                            "capabilities": {},
                            "clientInfo": {"name": "Oddot", "version": "1.0.0"},
                        },
                        session_id=None,
                        request_id=1,
                        allowed_hosts=allowed_hosts,
                        allow_local=allow_local,
                        transport_raw=transport_raw,
                    )
                    _, session_id = _mcp_rpc_call(
                        cs,
                        endpoint,
                        headers,
                        "notifications/initialized",
                        params=None,
                        session_id=session_id,
                        allowed_hosts=allowed_hosts,
                        allow_local=allow_local,
                        transport_raw=transport_raw,
                        protocol_version=negotiated_ver,
                    )
                    continue
                raise
            if not isinstance(res, dict):
                _raise(cs, "format")
            page_tools = res.get("tools")
            if not isinstance(page_tools, list):
                _raise(cs, "format")
            raw_tools.extend(page_tools)
            cursor = res.get("nextCursor")
            page_idx += 1
            if not cursor:
                break

    mcp_tools = []
    tool_dicts = []
    seen = set()
    for t in raw_tools:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        desc = str(t.get("description") or "").strip()[:4000]
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        schema_json, digest = _mcp_tool_digest(cs, name, desc, schema)
        risk = _classify_tool_risk(t, extra_write_re=extra_write_re)
        mcp_tools.append((name, desc, schema_json, digest, risk))
        tool_dicts.append((t, risk))

    return session_id, mcp_tools, tool_dicts


def _pick_readonly_search_tool(tool_dicts):
    """Pick the best verified read-only search/query tool from an MCP catalog."""
    candidates = []
    for t, risk in tool_dicts:
        if risk != "read":
            continue
        name = str(t.get("name") or "").strip()
        low = name.lower()
        if not name:
            continue
        if "search" in low:
            candidates.append((0, t))
        elif "query" in low or "find" in low:
            candidates.append((1, t))
        elif "list" in low or "get" in low:
            candidates.append((2, t))
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1] if candidates else None


def _build_search_arguments(tool_dict, query):
    schema = tool_dict.get("inputSchema") if isinstance(tool_dict.get("inputSchema"), dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    args = {}
    matched_key = None
    for cand in ("query", "keyword", "keywords", "q", "search", "text", "content", "term"):
        if cand in props:
            matched_key = cand
            break
    if matched_key is None:
        required = schema.get("required") if isinstance(schema.get("required"), list) else []
        if required and isinstance(required[0], str):
            matched_key = required[0]
        else:
            matched_key = "query"
    args[matched_key] = query
    for lim_key in ("limit", "page_size", "pageSize", "size", "top_k", "count"):
        if lim_key in props and lim_key != matched_key:
            args[lim_key] = 20
            break
    return args


def _extract_mcp_text_and_items(result):
    if not isinstance(result, dict):
        return "", []
    if result.get("isError"):
        return "", []
    texts = []
    content = result.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"].strip())
    joined = "\n".join(t for t in texts if t).strip()
    parsed = None
    if joined:
        try:
            parsed = json.loads(joined)
        except ValueError:
            parsed = None
    elif any(isinstance(result.get(k), list) for k in ("items", "memos", "results", "data", "list")):
        parsed = result

    items = []
    if isinstance(parsed, list):
        items = [x for x in parsed if isinstance(x, dict)]
    elif isinstance(parsed, dict):
        for key in ("items", "memos", "notes", "results", "list", "data", "collections", "answers"):
            val = parsed.get(key)
            if isinstance(val, list):
                items = [x for x in val if isinstance(x, dict)]
                break
            if isinstance(val, dict):
                for sub_k in ("items", "memos", "results", "list", "data"):
                    if isinstance(val.get(sub_k), list):
                        items = [x for x in val[sub_k] if isinstance(x, dict)]
                        break
                if items:
                    break
    return joined, items


# ---------------------------------------------------------------------------
# 1. flomo (Local free HTML/ZIP/JSON export + Official Remote MCP)
# ---------------------------------------------------------------------------

_FLOMO_TAG_RE = re.compile(
    r"(?:^|[\s\u3000(（\[【,，;；:：])#([^\s#<>()（）\[\]【】\"'`.,!?;:，。！？；：]{1,64})"
)
_URL_STRIP_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _extract_flomo_tags(text, extra_tags=None):
    tags = []
    seen = set()

    def _add(raw_tag):
        t = str(raw_tag or "").strip().lstrip("#").strip("/")
        if not t or len(t) > 64:
            return
        if t not in seen:
            seen.add(t)
            tags.append(t)

    if isinstance(extra_tags, str):
        for part in re.split(r"[,，;；\s]+", extra_tags):
            _add(part)
    elif isinstance(extra_tags, list):
        for part in extra_tags:
            _add(part)

    cleaned = _URL_STRIP_RE.sub(" ", str(text or ""))
    for m in _FLOMO_TAG_RE.finditer(cleaned):
        _add(m.group(1))
    return tags


class _FlomoHTMLParser(HTMLParser):
    """Streaming stdlib HTML parser for flomo's official HTML export."""

    def __init__(self):
        super().__init__()
        self.memos = []
        self._in_memo = False
        self._memo_div_depth = 0
        self._section = None  # "time" | "content" | "files"
        self._section_div_depth = 0
        self._skip_depth = 0
        self._cur_time = []
        self._cur_content = []
        self._cur_files = []
        self._cur_tags = []
        self._in_tag_span = False

    def handle_starttag(self, tag, attrs):
        tl = tag.lower()
        if tl in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}
        classes = set(attr_map.get("class", "").split())

        if not self._in_memo:
            if tl == "div" and "memo" in classes:
                self._in_memo = True
                self._memo_div_depth = 1
                self._section = None
                self._section_div_depth = 0
                self._cur_time = []
                self._cur_content = []
                self._cur_files = []
                self._cur_tags = []
            return

        if tl == "div":
            self._memo_div_depth += 1
            if self._section is None:
                if "time" in classes:
                    self._section = "time"
                    self._section_div_depth = 1
                    return
                if "content" in classes:
                    self._section = "content"
                    self._section_div_depth = 1
                    return
                if "files" in classes:
                    self._section = "files"
                    self._section_div_depth = 1
                    return
            else:
                self._section_div_depth += 1
                if self._section == "content":
                    self._cur_content.append("\n")
            return

        if self._section == "content":
            if tl in ("br", "p", "li", "blockquote", "h1", "h2", "h3", "h4"):
                self._cur_content.append("\n")
            elif tl == "span" and "tag" in classes:
                self._in_tag_span = True
        elif self._section == "files":
            if tl == "img":
                src = (attr_map.get("src") or "").strip()
                alt = (attr_map.get("alt") or "").strip()
                if src and not src.lower().startswith("data:"):
                    self._cur_files.append(Path(src).name)
                elif alt and not alt.lower().startswith("data:"):
                    self._cur_files.append(Path(alt).name)
            elif tl == "a":
                href = (attr_map.get("href") or "").strip()
                if href and not href.lower().startswith("data:"):
                    self._cur_files.append(Path(href).name)

    def handle_endtag(self, tag):
        tl = tag.lower()
        if tl in ("script", "style"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0 or not self._in_memo:
            return

        if tl == "span" and self._in_tag_span:
            self._in_tag_span = False
        elif self._section == "content" and tl in ("p", "li", "blockquote"):
            self._cur_content.append("\n")

        if tl == "div":
            if self._section is not None:
                self._section_div_depth -= 1
                if self._section_div_depth <= 0:
                    self._section = None
                    self._section_div_depth = 0
            self._memo_div_depth -= 1
            if self._memo_div_depth <= 0:
                self._flush_memo()

    def handle_data(self, data):
        if self._skip_depth > 0 or not self._in_memo:
            return
        if self._section == "time":
            self._cur_time.append(data)
        elif self._section == "content":
            self._cur_content.append(data)
            if self._in_tag_span:
                self._cur_tags.append(data)

    def _flush_memo(self):
        self._in_memo = False
        self._memo_div_depth = 0
        self._section = None
        self._section_div_depth = 0
        raw_time = html_lib.unescape("".join(self._cur_time)).strip()
        raw_content = html_lib.unescape("".join(self._cur_content))
        lines = [ln.strip() for ln in raw_content.splitlines()]
        clean_lines = []
        prev_blank = False
        for ln in lines:
            if not ln:
                if not prev_blank and clean_lines:
                    clean_lines.append("")
                prev_blank = True
            else:
                clean_lines.append(ln)
                prev_blank = False
        content = "\n".join(clean_lines).strip()
        if content:
            self.memos.append(
                {
                    "time": raw_time,
                    "content": content,
                    "tags": [html_lib.unescape(t).strip() for t in self._cur_tags if t.strip()],
                    "files": [f for f in self._cur_files if f],
                    "_parsed_html": True,
                }
            )


def _parse_flomo_html_text(html_text):
    parser = _FlomoHTMLParser()
    parser.feed(str(html_text or ""))
    parser.close()
    return parser.memos


def _parse_flomo_zip(cs, zip_path):
    raw_bytes = _read_bytes_safe(cs, zip_path, max_bytes=MAX_LOCAL_FILE_BYTES)
    memos = []
    total_read = 0
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, RuntimeError, EOFError):
        _raise(cs, "format")

    try:
        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_TOTAL_ENTRIES:
                _raise(cs, "size")
            html_infos = []
            json_infos = []
            for info in infos:
                name = info.filename
                if info.is_dir() or name.startswith("__MACOSX/") or "/__MACOSX/" in name:
                    continue
                if name.startswith("/") or ".." in Path(name).parts:
                    continue
                base = Path(name).name
                if base.startswith("."):
                    continue
                ext = Path(name).suffix.lower()
                if ext in (".html", ".htm"):
                    html_infos.append(info)
                elif ext in (".json", ".jsonl", ".ndjson"):
                    json_infos.append(info)

            # Enforce parsed-file ceiling only on HTML/JSON files actually inspected (real flomo exports
            # frequently contain >500 image/audio attachments under file/).
            if len(html_infos) > MAX_ZIP_ENTRIES or len(json_infos) > MAX_ZIP_ENTRIES:
                _raise(cs, "size")

            def _safe_read_info(info):
                nonlocal total_read
                if info.file_size > MAX_ZIP_TOTAL_BYTES:
                    _raise(cs, "size")
                with zf.open(info, "r") as member:
                    chunk = member.read(MAX_ZIP_TOTAL_BYTES - total_read + 1)
                total_read += len(chunk)
                if total_read > MAX_ZIP_TOTAL_BYTES:
                    _raise(cs, "size")
                return _decode_text_bytes(cs, chunk)

            for info in html_infos:
                memos.extend(_parse_flomo_html_text(_safe_read_info(info)))
            if not memos:
                for info in json_infos:
                    text = _safe_read_info(info)
                    memos.extend(_extract_flomo_json_records(cs, text, Path(info.filename).suffix.lower()))
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, RuntimeError, EOFError):
        _raise(cs, "format")
    return memos


def _extract_flomo_json_records(cs, text, suffix):
    if suffix in (".jsonl", ".ndjson"):
        records = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                _raise(cs, "format")
            if not isinstance(obj, dict):
                _raise(cs, "format")
            if obj.get("_type") == "header":
                continue
            records.append(obj)
        return records
    try:
        parsed = json.loads(text)
    except ValueError:
        _raise(cs, "format")
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if isinstance(parsed, dict):
        for key in ("memos", "notes", "records", "items", "data", "list"):
            if isinstance(parsed.get(key), list):
                return [x for x in parsed[key] if isinstance(x, dict)]
        return [parsed]
    _raise(cs, "format")


_HTML_TAG_HINT_RE = re.compile(
    r"</?(?:p|br|div|span|a|ul|ol|li|b|strong|i|em|h[1-6]|blockquote|pre|code|table|tr|td|th|hr|img)\b",
    re.IGNORECASE,
)


def _flomo_memos_to_entries(cs, raw_memos):
    now_iso = _now_iso()
    rows = []
    seen_hashes = set()

    for m in raw_memos:
        if not isinstance(m, dict):
            continue
        raw_content = m.get("content") or m.get("text") or m.get("body") or m.get("memo") or ""
        if m.get("_parsed_html"):
            content = str(raw_content).strip()
        elif _HTML_TAG_HINT_RE.search(str(raw_content)):
            content = _html_to_text(cs, raw_content)
        else:
            content = str(raw_content).strip()
        if not content:
            continue

        raw_time = (
            m.get("time")
            or m.get("created_at")
            or m.get("updated_at")
            or m.get("createTime")
            or m.get("created")
            or ""
        )
        norm_time = str(raw_time or "").strip()
        stamp = _safe_stamp(cs, norm_time, now_iso)

        normalized_content = re.sub(r"[ \t]+", " ", content)
        dedup_material = f"{norm_time}\n{normalized_content}".encode("utf-8")
        digest = hashlib.sha256(dedup_material).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)

        tags = _extract_flomo_tags(content, extra_tags=m.get("tags"))
        files = m.get("files") if isinstance(m.get("files"), list) else []

        first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), content)
        title_snippet = first_line[:60] + ("…" if len(first_line) > 60 else "")
        body_lines = []
        if tags:
            body_lines.append("标签：" + " ".join(f"#{t}" for t in tags))
        body_lines.append(content)
        if files:
            body_lines.append(f"附件：{len(files)} 个（" + "、".join(str(f) for f in files[:5]) + "）")

        rows.append(
            _entry(
                cs,
                f"flomo:memo:{digest[:16]}",
                stamp,
                f"flomo · {title_snippet}",
                "\n".join(body_lines),
                mine=1,
            )
        )
        if len(rows) >= 5000:
            break

    if not rows:
        _raise(cs, "empty")
    return rows


def _parse_flomo_local(cs, scope):
    exts = (".html", ".htm", ".zip", ".json", ".jsonl", ".ndjson")
    files = _collect_local_files(cs, scope, exts)
    all_memos = []
    for f in files:
        ext = f.suffix.lower()
        if ext in (".html", ".htm"):
            all_memos.extend(_parse_flomo_html_text(_read_text_safe(cs, f)))
        elif ext == ".zip":
            all_memos.extend(_parse_flomo_zip(cs, f))
        else:
            all_memos.extend(_extract_flomo_json_records(cs, _read_text_safe(cs, f), ext))
    return _flomo_memos_to_entries(cs, all_memos)


def flomo_sync(cs, token, scope="", *, transport_raw=None):
    """Sync flomo memos via Mode 1 (free local HTML/ZIP/JSON export) or Mode 2 (official remote MCP)."""
    scope_str = str(scope or "").strip()
    _reject_non_http_url_scheme(cs, scope_str)
    local_exts = (".html", ".htm", ".zip", ".json", ".jsonl", ".ndjson")
    if _looks_like_local_path(scope_str, local_exts):
        return _parse_flomo_local(cs, scope_str), None

    if scope_str.lower().startswith(("http://", "https://")):
        _validate_https_host(cs, scope_str, {"flomoapp.com"})
        endpoint = scope_str
    else:
        endpoint = FLOMO_MCP_URL

    bare = _strip_bearer(cs, token)
    headers = {"Authorization": "Bearer " + bare}
    session_id, mcp_tools, tool_dicts = _mcp_session_handshake(
        cs,
        endpoint,
        headers,
        allowed_hosts={"flomoapp.com"},
        allow_local=False,
        transport_raw=transport_raw,
    )

    now_iso = _now_iso()
    read_cnt = sum(1 for t in mcp_tools if t[4] == "read")
    write_cnt = sum(1 for t in mcp_tools if t[4] == "write")
    summary_lines = [
        f"服务：flomo 浮墨笔记 ({url.urlsplit(endpoint).netloc})",
        f"协议：官方远程 Streamable HTTP MCP ({MCP_PROTOCOL_VERSION})",
        f"已发现官方工具：{len(mcp_tools)} 个（只读 {read_cnt} / 写入需确认 {write_cnt}）",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    rows = [
        _entry(
            cs,
            "flomo:catalog",
            now_iso,
            f"flomo · 官方 MCP 已连接（{len(mcp_tools)} 个工具）",
            "\n".join(summary_lines),
        )
    ]

    if scope_str and not scope_str.lower().startswith("https://"):
        search_tool = _pick_readonly_search_tool(tool_dicts)
        if search_tool is not None:
            tname = str(search_tool["name"]).strip()
            args = _build_search_arguments(search_tool, scope_str)
            try:
                call_res, _ = _mcp_rpc_call(
                    cs,
                    endpoint,
                    headers,
                    "tools/call",
                    params={"name": tname, "arguments": args},
                    session_id=session_id,
                    request_id=10,
                    allowed_hosts={"flomoapp.com"},
                    transport_raw=transport_raw,
                )
                joined, items = _extract_mcp_text_and_items(call_res)
                if items:
                    rows.extend(_flomo_memos_to_entries(cs, items))
                elif joined:
                    rows.append(
                        _entry(
                            cs,
                            f"flomo:search:{hashlib.sha256(scope_str.encode('utf-8')).hexdigest()[:12]}",
                            now_iso,
                            f"flomo 检索 · {scope_str}",
                            joined[:12000],
                            mine=1,
                        )
                    )
            except _failure_cls(cs) as err:
                if str(err) == "auth":
                    raise

    return rows, mcp_tools


def flomo_search(cs, token, query, *, transport_raw=None):
    """LiveMCP read-only search against official flomo MCP (https://flomoapp.com/mcp)."""
    q = str(query or "").strip()
    if not q:
        _raise(cs, "format")

    bare = _strip_bearer(cs, token)
    headers = {"Authorization": "Bearer " + bare}
    session_id, _, tool_dicts = _mcp_session_handshake(
        cs,
        FLOMO_MCP_URL,
        headers,
        allowed_hosts={"flomoapp.com"},
        allow_local=False,
        transport_raw=transport_raw,
    )
    search_tool = _pick_readonly_search_tool(tool_dicts)
    if search_tool is None:
        _raise(cs, "api")

    tname = str(search_tool["name"]).strip()
    args = _build_search_arguments(search_tool, q)
    result, _ = _mcp_rpc_call(
        cs,
        FLOMO_MCP_URL,
        headers,
        "tools/call",
        params={"name": tname, "arguments": args},
        session_id=session_id,
        request_id=10,
        allowed_hosts={"flomoapp.com"},
        transport_raw=transport_raw,
    )
    joined, items = _extract_mcp_text_and_items(result)
    formatted = []
    for it in items[:20]:
        content = str(it.get("content") or it.get("text") or it.get("body") or "").strip()
        formatted.append(
            {
                "id": str(it.get("id") or it.get("slug") or ""),
                "time": str(it.get("time") or it.get("created_at") or it.get("updated_at") or ""),
                "content": content[:1000],
                "tags": _extract_flomo_tags(content, extra_tags=it.get("tags")),
            }
        )
    return {
        "ok": True,
        "query": q,
        "tool": tname,
        "count": len(formatted) if formatted else (1 if joined else 0),
        "items": formatted,
        "text": joined[:8000],
    }


# ---------------------------------------------------------------------------
# 2. tencent-meeting-mcp (Official local/remote MCP + local snapshot import)
# ---------------------------------------------------------------------------

_TENCENT_MEETING_REMOTE_HOSTS = {"mcp.meeting.tencent.com", "api.meeting.qq.com"}
_TENCENT_MEETING_ALLOWED_PATHS = ("/mcp", "/mcp/wemeet-open/v1")
_TENCENT_MEETING_WRITE_RE = re.compile(
    r"(?:^|[_-])(book|reserve|create|schedule_meeting|reschedule|modify|change|cancel|delete|del|dismiss|close|finish|end|end_meeting|terminate|lock|unlock|kick|mute|unmute|invite)(?:$|[_-])",
    re.IGNORECASE,
)


def _tencent_meeting_auth_headers(cs, token, *, optional=False):
    raw = str(token or "").strip()
    if cs is not None and hasattr(cs, "_clean_token"):
        raw = cs._clean_token(raw)
    if not raw:
        if optional:
            return {}
        _raise(cs, "auth")
    if raw.lower().startswith("bearer "):
        bare = _strip_bearer(cs, raw)
        return {"Authorization": "Bearer " + bare}
    bare = _strip_bearer(cs, raw)
    return {"X-Tencent-Meeting-Token": bare}


def _format_minutes_access(val):
    if val is True:
        return "可访问"
    if val is False:
        return "受限（无查看权限或需主持人授权）"
    s = str(val or "").strip().lower()
    if not s:
        return "未知"
    if s in ("allowed", "granted", "readable", "public", "yes", "true", "1", "可访问", "已开启"):
        return "可访问"
    if s in ("denied", "restricted", "forbidden", "host_only", "private", "no", "false", "0", "受限", "无权限"):
        return f"受限（{val}）"
    if s in ("none", "absent", "not_generated", "无", "无纪要"):
        return "暂无纪要"
    return str(val).strip()


def _parse_tencent_meeting_snapshots(cs, scope):
    files = _collect_local_files(cs, scope, (".json", ".jsonl", ".ndjson"))
    raw_records = []
    for f in files:
        loaded = _load_json_or_jsonl(cs, f)
        if isinstance(loaded, list):
            raw_records.extend(x for x in loaded if isinstance(x, dict))
        elif isinstance(loaded, dict):
            found = None
            for key in ("meetings", "meeting_info_list", "records", "items", "list", "data"):
                if isinstance(loaded.get(key), list):
                    found = [x for x in loaded[key] if isinstance(x, dict)]
                    break
            raw_records.extend(found if found is not None else [loaded])

    now_iso = _now_iso()
    rows = []
    seen_keys = set()

    for idx, mtg in enumerate(raw_records[:2000]):
        if not isinstance(mtg, dict):
            continue
        mid = str(mtg.get("meeting_id") or mtg.get("meetingId") or mtg.get("id") or "").strip()
        subject = str(mtg.get("subject") or mtg.get("title") or mtg.get("meeting_name") or "").strip()
        if not mid and not subject:
            continue
        if not mid:
            mid = hashlib.sha256(f"{subject}:{idx}".encode("utf-8")).hexdigest()[:12]

        sub_id = str(
            mtg.get("sub_meeting_id")
            or mtg.get("subMeetingId")
            or mtg.get("occurrence_id")
            or mtg.get("instance_id")
            or ""
        ).strip()
        start_raw = (
            mtg.get("start_time")
            or mtg.get("startTime")
            or mtg.get("begin_time")
            or mtg.get("scheduled_start")
            or mtg.get("time")
            or ""
        )
        end_raw = mtg.get("end_time") or mtg.get("endTime") or mtg.get("scheduled_end") or ""
        stamp = _safe_stamp(cs, start_raw, now_iso)

        # Recurring meeting instance disambiguation: meeting_id + sub_meeting_id (or start_time)
        if sub_id:
            instance_token = re.sub(r"[^A-Za-z0-9._-]+", "_", sub_id)[:64]
        elif str(start_raw or "").strip():
            instance_token = str(_millis(cs, stamp))
        else:
            instance_token = f"idx_{idx}"

        mid_safe = re.sub(r"[^A-Za-z0-9._-]+", "_", mid)[:64]
        entry_key = f"tencent-meeting-mcp:mtg:{mid_safe}:{instance_token}"
        if entry_key in seen_keys:
            continue
        seen_keys.add(entry_key)

        meeting_code = str(mtg.get("meeting_code") or mtg.get("meetingCode") or "").strip()
        role = str(
            mtg.get("role") or mtg.get("my_role") or mtg.get("user_role") or mtg.get("participant_role") or ""
        ).strip()
        hosts = mtg.get("hosts")
        if isinstance(hosts, list):
            host_names = [
                str(h.get("user_name") or h.get("name") or h.get("userid") or "") if isinstance(h, dict) else str(h)
                for h in hosts
            ]
            host_str = "、".join(n.strip() for n in host_names if n.strip())
        else:
            host_str = str(mtg.get("host") or mtg.get("host_name") or mtg.get("creator") or "").strip()

        minutes_flag = None
        for mk in ("minutes_accessible", "has_minutes_access", "can_view_minutes", "minutes_permission", "minutes_access"):
            if mk in mtg:
                minutes_flag = mtg.get(mk)
                break
        minutes_access_str = _format_minutes_access(minutes_flag)

        is_recurring = bool(sub_id or mtg.get("is_recurring") or mtg.get("recurring_rule") or mtg.get("meeting_type") == 1)
        summary = str(mtg.get("minutes") or mtg.get("smart_minutes") or mtg.get("summary") or mtg.get("transcript") or "").strip()
        action_items = mtg.get("action_items") or mtg.get("todos") or []
        rec_url = _scrub_url_secrets(mtg.get("recording_url") or mtg.get("minutes_url") or "")

        # Explicitly omit any meeting password / passcode fields!
        body_lines = [f"会议ID：{mid}"]
        if sub_id:
            body_lines.append(f"周期子场次ID：{sub_id}")
        elif is_recurring:
            body_lines.append("周期会议实例：是")
        if meeting_code:
            body_lines.append(f"会议号：{meeting_code}")
        if str(start_raw or "").strip():
            time_line = f"时间：{start_raw}" + (f" ~ {end_raw}" if str(end_raw or "").strip() else "")
            body_lines.append(time_line)
        if host_str:
            body_lines.append(f"主持人：{host_str}")
        if role:
            body_lines.append(f"我的角色：{role}")
        body_lines.append(f"纪要权限：{minutes_access_str}")
        if rec_url:
            body_lines.append(f"链接：{rec_url}")
        if summary:
            body_lines.append("会议纪要/摘要：\n" + summary[:8000])
        if isinstance(action_items, list) and action_items:
            ai_lines = []
            for ai in action_items[:30]:
                if isinstance(ai, str) and ai.strip():
                    ai_lines.append(f"- {ai.strip()}")
                elif isinstance(ai, dict):
                    at = str(ai.get("content") or ai.get("title") or ai.get("task") or "").strip()
                    owner = str(ai.get("owner") or ai.get("assignee") or "").strip()
                    if at:
                        ai_lines.append(f"- {at}" + (f"（负责人：{owner}）" if owner else ""))
            if ai_lines:
                body_lines.append("待办事项：\n" + "\n".join(ai_lines))

        title_suffix = f"（子场次 {sub_id}）" if sub_id else ""
        rows.append(
            _entry(
                cs,
                entry_key,
                stamp,
                f"腾讯会议 · {subject or mid}{title_suffix}",
                "\n".join(body_lines),
                mine=1 if role.lower() in ("host", "cohost", "creator", "主持人", "联席主持人") else None,
            )
        )

    if not rows:
        _raise(cs, "empty")
    return rows


def tencent_meeting_mcp_sync(cs, token, scope="", *, transport_raw=None):
    """Sync Tencent Meeting via official local MCP proxy, remote HTTPS MCP, or local JSON/JSONL snapshot."""
    scope_str = str(scope or "").strip()
    _reject_non_http_url_scheme(cs, scope_str)

    # Mode 2: Local JSON / JSONL snapshot exported via official Tencent Meeting MCP/Skill
    if _looks_like_local_path(scope_str, (".json", ".jsonl", ".ndjson")):
        return _parse_tencent_meeting_snapshots(cs, scope_str), None

    # Mode 1: Determine Local MCP proxy vs Official Remote HTTPS MCP
    allow_local = False
    allowed_hosts = _TENCENT_MEETING_REMOTE_HOSTS
    if not scope_str:
        endpoint = TENCENT_MEETING_MCP_URL
        headers = _tencent_meeting_auth_headers(cs, token, optional=False)
    else:
        parsed = url.urlsplit(scope_str)
        if parsed.scheme == "https" and parsed.netloc in _TENCENT_MEETING_REMOTE_HOSTS:
            _validate_https_host(cs, scope_str, _TENCENT_MEETING_REMOTE_HOSTS)
            norm_path = (parsed.path or "/").rstrip("/")
            if norm_path not in _TENCENT_MEETING_ALLOWED_PATHS:
                _raise(cs, "destination")
            endpoint = scope_str
            headers = _tencent_meeting_auth_headers(cs, token, optional=False)
        else:
            # Must pass strict local/LAN SSRF guard (blocks metadata, public HTTP, arbitrary public HTTPS)
            _validate_local_uri(cs, scope_str)
            endpoint = scope_str
            allow_local = True
            headers = _optional_bearer_headers(cs, token)

    _, mcp_tools, _ = _mcp_session_handshake(
        cs,
        endpoint,
        headers,
        allowed_hosts=allowed_hosts,
        allow_local=allow_local,
        transport_raw=transport_raw,
        extra_write_re=_TENCENT_MEETING_WRITE_RE,
    )

    now_iso = _now_iso()
    read_cnt = sum(1 for t in mcp_tools if t[4] == "read")
    write_cnt = sum(1 for t in mcp_tools if t[4] == "write")
    mode_label = "本地/局域网官方 MCP 代理" if allow_local else "官方远程 Streamable HTTP MCP"
    summary_lines = [
        f"服务：腾讯会议官方 MCP ({url.urlsplit(endpoint).netloc})",
        f"模式：{mode_label} ({MCP_PROTOCOL_VERSION})",
        f"已发现工具：{len(mcp_tools)} 个（只读查询 {read_cnt} / 预约变更写操作需强确认 {write_cnt}）",
        "安全策略：预约、创建、修改、取消、删除会议等工具统一标记为 write，执行前强制人工确认。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    rows = [
        _entry(
            cs,
            "tencent-meeting-mcp:catalog",
            now_iso,
            f"腾讯会议官方 MCP · 已连接（{len(mcp_tools)} 个工具）",
            "\n".join(summary_lines),
        )
    ]
    return rows, mcp_tools


# ---------------------------------------------------------------------------
# 3. feishu-workspace (lark-cli JSON/JSONL local export + read-only OpenAPI)
# ---------------------------------------------------------------------------

_FEISHU_TOKEN_AUTH_CODES = {99991661, 99991663, 99991664, 99991668, 99991671, 99991677}
_FEISHU_SCOPE_PERM_CODES = {99991672}
_FEISHU_AUTH_ERROR_CODES = _FEISHU_TOKEN_AUTH_CODES | _FEISHU_SCOPE_PERM_CODES
_FEISHU_RATE_ERROR_CODES = {99991400, 99991403}


class _FeishuScopeDenied(Exception):
    pass


def _feishu_time_value(raw_val):
    if isinstance(raw_val, dict):
        return raw_val.get("timestamp") or raw_val.get("date") or raw_val.get("time") or ""
    return raw_val or ""


def _feishu_build_calendar_entry(cs, ev, tenant, now_iso):
    eid = str(ev.get("event_id") or ev.get("id") or "").strip()
    summary = str(ev.get("summary") or ev.get("title") or "").strip()
    if not eid and not summary:
        return None
    if not eid:
        eid = hashlib.sha256(f"{tenant}:{summary}:{_feishu_time_value(ev.get('start_time'))}".encode("utf-8")).hexdigest()[:16]

    tenant_eff = str(ev.get("tenant_key") or ev.get("tenant_id") or tenant or "default").strip() or "default"
    tenant_safe = re.sub(r"[^A-Za-z0-9._-]+", "_", tenant_eff)[:48]
    eid_safe = re.sub(r"[^A-Za-z0-9._-]+", "_", eid)[:80]
    rec_inst = str(ev.get("recurrence_id") or ev.get("instance_id") or "").strip()
    key = f"feishu-workspace:cal:{tenant_safe}:{eid_safe}" + (
        ":" + re.sub(r"[^A-Za-z0-9._-]+", "_", rec_inst)[:32] if rec_inst else ""
    )

    start_val = _feishu_time_value(ev.get("start_time") or ev.get("start"))
    end_val = _feishu_time_value(ev.get("end_time") or ev.get("end"))
    stamp = _safe_stamp(cs, start_val or ev.get("update_time") or ev.get("create_time"), now_iso)

    loc_obj = ev.get("location")
    location = str(loc_obj.get("name") or loc_obj.get("address") or "") if isinstance(loc_obj, dict) else str(loc_obj or "")
    location = location.strip()
    cal_name = str(ev.get("calendar_name") or ev.get("calendar_summary") or "").strip()
    desc = str(ev.get("description") or ev.get("desc") or "").strip()
    status = str(ev.get("status") or "").strip()

    body_lines = [f"租户：{tenant_eff}"]
    if cal_name:
        body_lines.append(f"日历：{cal_name}")
    if start_val:
        body_lines.append(f"开始：{start_val}" + (f" ~ 结束：{end_val}" if end_val else ""))
    if location:
        body_lines.append(f"地点：{location}")
    if status:
        body_lines.append(f"状态：{status}")
    if desc:
        body_lines.append(desc)

    return _entry(cs, key, stamp, f"飞书日程 · {summary or eid}", "\n".join(body_lines))


def _feishu_clean(text):
    # Redact before segmentation, including secrets straddling a chunk boundary.
    def clean_link(match):
        try:
            return _scrub_url_secrets(match[0])
        except ValueError:
            return ""

    text = re.sub(r"(?i)https?://[^\s]+", clean_link, text.replace("\0", ""))
    return re.sub(
        r"(?i)(?:bearer\s+|(?:password|api[_ -]?key|token|secret|密码|口令|验证码|密钥)\s*[\"']*\s*[=:：]\s*[\"']*"
        r"|sk-|ghp_|github_pat_|xox[baprs]-|AKIA)[^\s，,。;]{4,}",
        "[已遮盖]", text,
    )


def _feishu_text(value, depth=0):
    if isinstance(value, str):
        return value.strip()
    if depth > 5:
        return ""
    if isinstance(value, dict):
        value = [value.get(k) for k in (
            "speaker", "speaker_name", "title", "text", "content", "summary_content", "paragraphs", "sentences", "segments",
        )]
    if isinstance(value, list):
        return "\n".join(filter(None, (_feishu_text(v, depth + 1) for v in value)))
    return ""


def _feishu_sections(record):
    extra = record.get("artifacts")
    if isinstance(extra, dict):
        record = {**record, **extra}
    seen = set()
    for label, keys in (
        ("纪要", ("summary", "minutes_summary", "notes", "meeting_notes")),
        ("章节", ("minute_chapters", "chapters")),
        ("待办", ("minute_todos", "todos", "action_items")),
        ("逐字稿", ("transcript", "transcripts", "verbatim", "sentences", "segments")),
        ("正文", ("raw_content", "content", "text", "body", "excerpt")),
    ):
        for key in keys:
            text = _feishu_text(record.get(key))
            if text and text not in seen:
                seen.add(text)
                yield label + "\n" + text


def _feishu_content_rows(cs, rec, tenant, now_iso, kind):
    if rec.get("deleted") or rec.get("is_deleted") or rec.get("private") is True:
        return []
    tenant = str(rec.get("tenant_key") or rec.get("tenant_id") or tenant or "default").strip()
    token_keys = {
        "minutes": ("minute_token", "minutes_token", "token", "id"),
        "vc": ("meeting_id", "id"),
        "doc": ("token", "doc_token", "document_id", "file_token", "node_token", "obj_token", "id"),
    }
    ident = next((str(rec[k]).strip() for k in token_keys[kind] if rec.get(k)), "")
    title = _feishu_text(rec.get("name") or rec.get("title") or rec.get("topic") or "")
    sections = list(_feishu_sections(rec))
    if not ident and not title and not sections:
        return []
    if not ident:
        ident = hashlib.sha256((title or sections[0]).encode()).hexdigest()[:24]

    def component(value):
        if re.fullmatch(r"[A-Za-z0-9._-]{1,80}", value):
            return value
        return hashlib.sha256(value.encode()).hexdigest()[:32]

    key = f"feishu-workspace:{kind}:{component(tenant)}:{component(ident)}"
    stamp = _safe_stamp(cs, _feishu_time_value(
        rec.get("modified_time") or rec.get("obj_edit_time") or rec.get("updated_at") or rec.get("update_time")
        or rec.get("start_time") or rec.get("create_time") or rec.get("created_time")
    ), now_iso)
    label = {"doc": "飞书文档", "vc": "飞书视频会议", "minutes": "飞书妙记"}[kind]
    heading = _feishu_clean(f"{label} · {title}" if title else label)[:180]
    meta = []
    if kind == "doc":
        meta.append("类型：" + str(rec.get("obj_type") or rec.get("type") or rec.get("file_type") or "doc"))
        owner = _feishu_text(rec.get("owner") or rec.get("owner_name"))
        if owner:
            meta.append("所有者：" + owner)
        link = _feishu_clean(_feishu_text(rec.get("url") or rec.get("web_url")))
        if link:
            meta.append("链接：" + link)
    else:
        for field, name in (("start_time", "开始"), ("end_time", "结束"), ("duration", "时长（毫秒）"),
                            ("recording_duration", "录制时长（秒）"), ("status", "状态")):
            value = rec.get(field)
            if isinstance(value, (str, int)) and str(value):
                meta.append(f"{name}：{value}")
    text = _feishu_clean("\n".join(meta + sections)) or label
    # DreamInputs retains 1,600 characters per evidence item. Keep stable ids
    # (including the existing first-row id) and some overlap for phrase search.
    if len(text) > 360_000:
        text = text[:360_000] + "\n[内容已截断]"
    rows = []
    for start in range(0, len(text), 1440):
        part = len(rows) + 1
        suffix = f":part:{part}" if part > 1 else ""
        name = heading + (f" · {part}" if part > 1 else "")
        rows.append(_entry(cs, key + suffix, stamp, name, text[start:start + 1500]))
        if start + 1500 >= len(text):
            break
    return rows


def _feishu_build_task_entry(cs, task, tenant, now_iso):
    guid = str(task.get("guid") or task.get("task_guid") or task.get("task_id") or task.get("id") or "").strip()
    summary = str(task.get("summary") or task.get("title") or task.get("subject") or "").strip()
    if not guid and not summary:
        return None
    if not guid:
        guid = hashlib.sha256(f"{tenant}:{summary}".encode("utf-8")).hexdigest()[:16]

    tenant_eff = str(task.get("tenant_key") or task.get("tenant_id") or tenant or "default").strip() or "default"
    tenant_safe = re.sub(r"[^A-Za-z0-9._-]+", "_", tenant_eff)[:48]
    guid_safe = re.sub(r"[^A-Za-z0-9._-]+", "_", guid)[:80]
    key = f"feishu-workspace:task:{tenant_safe}:{guid_safe}"

    completed_at = str(task.get("completed_at") or "").strip()
    is_done = bool(
        (completed_at and completed_at != "0")
        or task.get("is_completed")
        or str(task.get("status") or "").lower() in ("completed", "done", "已完成")
    )
    due_val = _feishu_time_value(task.get("due") or task.get("due_time"))
    stamp = _safe_stamp(
        cs,
        task.get("updated_at") or task.get("update_time") or due_val or task.get("created_at"),
        now_iso,
    )
    desc = str(task.get("description") or task.get("note") or "").strip()
    task_url = _scrub_url_secrets(task.get("url") or "")

    body_lines = [f"状态：{'已完成' if is_done else '待办'}", f"租户：{tenant_eff}"]
    if due_val:
        body_lines.append(f"截止：{due_val}")
    if task_url:
        body_lines.append(f"链接：{task_url}")
    if desc:
        body_lines.append(desc)

    return _entry(cs, key, stamp, f"飞书任务 · {summary or guid}", "\n".join(body_lines), mine=1)


def _feishu_classify_local_record(rec):
    kind = str(rec.get("kind") or rec.get("record_type") or rec.get("resource_type") or rec.get("type") or "").lower()
    if kind in ("vc", "meeting", "video_conference", "vc_meeting") or "meeting_id" in rec:
        return "vc"
    if kind in ("minutes", "minute", "transcript") or "minute_token" in rec or "minutes_token" in rec:
        return "minutes"
    if kind in ("calendar", "event", "calendar_event", "schedule") or "event_id" in rec or "calendar_id" in rec:
        return "calendar"
    if kind in ("task", "tasks", "todo") or "guid" in rec or "task_guid" in rec:
        return "task"
    if kind in ("doc", "docs", "drive", "file", "wiki", "docx", "sheet", "bitable", "raw_content",
                "mindnote", "slides", "folder") or any(k in rec for k in (
                    "doc_token", "document_id", "file_token", "obj_token", "node_token", "file_type", "obj_type",
                    "raw_content", "content",
                )):
        return "doc"
    if "start_time" in rec:
        return "calendar"
    return "doc" if "url" in rec and "name" in rec else "task"


def _feishu_records(value, tenant="default", depth=0):
    """Accept official JSON envelopes, grouped exports and individual JSONL rows."""
    if depth > 5:
        return
    if isinstance(value, list):
        for rec in value:
            yield from _feishu_records(rec, tenant, depth + 1)
        return
    if not isinstance(value, dict) or value.get("_type") == "header":
        return
    tenant = value.get("tenant_key") or value.get("tenant_id") or tenant
    if isinstance(value.get("data"), dict):
        value = {**value, **value["data"]}
    for key, kind in (("minute", "minutes"), ("meeting", "vc"), ("node", "doc"), ("document", "doc")):
        if isinstance(value.get(key), dict):
            yield kind, {**value, **value[key]}, tenant
            return
    if value.get("kind") or any(k in value for k in ("minute_token", "meeting_id", "document_id", "event_id")):
        yield _feishu_classify_local_record(value), value, tenant
        return
    grouped = False
    for kind, keys in (
        ("calendar", ("calendar", "events", "calendar_events")),
        ("doc", ("docs", "files", "drive", "wiki", "documents")),
        ("minutes", ("minutes",)),
        ("vc", ("vc", "meetings")),
        ("task", ("tasks", "todos")),
    ):
        for key in keys:
            if isinstance(value.get(key), list):
                grouped = True
                for rec in value[key]:
                    if isinstance(rec, dict):
                        yield kind, rec, tenant
    if grouped:
        return
    for key in ("records", "items"):
        if isinstance(value.get(key), list):
            yield from _feishu_records(value[key], tenant, depth + 1)
            return
    yield _feishu_classify_local_record(value), value, tenant


def _feishu_local_bytes(cs, f, limit):
    import os
    import stat

    # Do not follow a symlink in any user-selected component. Open relative
    # to pinned directories so a subsequent rename cannot redirect the read.
    path = f.absolute()
    if path.parts[1] in ("tmp", "var") and Path("/" + path.parts[1]).resolve() == Path("/private", path.parts[1]):
        path = Path("/private", *path.parts[1:])
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in path.parts[1:-1]:
            if name == "..":
                _raise(cs, "scope")
            child = os.open(name, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.fdopen(os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                _raise(cs, "size")
            raw = stream.read(limit + 1)
            if len(raw) > limit:
                _raise(cs, "size")
    except OSError:
        _raise(cs, "scope")
    finally:
        os.close(fd)
    return raw, str(info.st_mtime)


_FEISHU_MEDIA = {
    **dict.fromkeys((".m4a", ".ogg", ".wav", ".mp3", ".aac", ".flac"), "transcribe"),
    **dict.fromkeys((".mp4", ".mov", ".m4v", ".webm"), "frames"),
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".webp", ".heic"), "ocr"),
    **dict.fromkeys((".pdf", ".docx", ".xlsx", ".pptx"), "document"),
}


def _feishu_attachment_paths(value, depth=0, *, allow_string=False):
    if depth > 6:
        return
    if isinstance(value, str):
        if allow_string and Path(value).suffix.lower() in _FEISHU_MEDIA:
            yield value
    elif isinstance(value, list):
        for item in value[:64]:
            yield from _feishu_attachment_paths(item, depth + 1, allow_string=allow_string)
    elif isinstance(value, dict):
        for field in ("content", "body", "blocks"):
            if isinstance(value.get(field), (dict, list)):
                yield from _feishu_attachment_paths(value[field], depth + 1)
        for field in (
            "path", "relative_path", "relativePath", "file_path", "filePath", "local_path", "localPath",
            "media_path", "mediaPath", "audio_path", "video_path", "image_path", "recording_path",
            "attachment_path", "attachment_paths", "media_paths", "attachment", "attachments", "media",
            "images", "image", "files", "file", "audio", "video", "recording", "artifacts", "resources",
            "src", "audio_file", "video_file", "image_file",
        ):
            if field in value:
                yield from _feishu_attachment_paths(value[field], depth + 1, allow_string=True)


def _feishu_publish_media(jobs, rows, packs):
    from oddot_connectors import media_queue

    accepted = {row[0] for row in rows}
    candidates = []
    for key, stamp, mine, title, _ in rows:
        for index, (pack, locator) in enumerate(jobs.get(key, ())):
            candidates.append({
                "source_ref": f"{key}:attachment:{index}", "pack": pack,
                "media_kind": media_queue.PACK_KINDS[pack], "locator": locator,
                "message_time_ms": stamp, "chat_title": title, "mine": mine,
            })
    media_queue.reconcile(
        "feishu-workspace", candidates,
        retain=lambda ref, pack, scope: pack not in packs and ref.rpartition(":attachment:")[0] in accepted,
    )


def _parse_feishu_local(cs, scope, packs, jobs):
    from oddot_connectors.wechat_media import DirectoryMediaLoader

    selected = Path(scope).expanduser().absolute()
    if ".." in selected.parts:
        _raise(cs, "scope")
    folder = selected.is_dir()
    root = selected if folder else selected.parent
    loader = DirectoryMediaLoader(root)
    files = _collect_local_files(cs, scope, (".json", ".jsonl", ".ndjson") + tuple(_FEISHU_MEDIA))
    groups = {}
    referenced = set()
    count = 0
    # Process exported records first so a referenced file is not indexed twice.
    for path in sorted(files, key=lambda p: p.suffix.lower() in _FEISHU_MEDIA):
        suffix = path.suffix.lower()
        if suffix in _FEISHU_MEDIA:
            relative = str(path.absolute().relative_to(root))
            pack = _FEISHU_MEDIA[suffix]
            if str(path.absolute()) in referenced:
                continue
            if folder and not path.stem.lower().startswith(("minutes-", "vc-", "feishu-", "doc-")):
                continue
            loc = loader.locator(relative)
            if not loc:
                if not folder:
                    _raise(cs, "size")
                continue
            fallback = str(loc["mtime"] / 1_000_000_000)
            category = {"frames": "vc", "transcribe": "minutes"}.get(pack, "doc")
            label = {"frames": "[视频]", "transcribe": "[语音]", "ocr": "[图片]", "document": "[文件]"}[pack]
            rec = {"id": hashlib.sha256(relative.encode()).hexdigest(), "title": path.name,
                   "type": suffix[1:], "content": label}
            entries = _feishu_content_rows(cs, rec, "local", fallback, category)
            key = entries[0][0]
            groups[key] = entries
            if pack in packs:
                jobs[key] = [(pack, loc)]
            count += len(entries)
            if count > 5000:
                _raise(cs, "size")
            continue
        raw, fallback = _feishu_local_bytes(cs, path, MAX_LOCAL_FILE_BYTES)
        text = _decode_text_bytes(cs, raw)
        try:
            if path.suffix.lower() == ".json":
                loaded = json.loads(text)
            else:
                loaded = [json.loads(line) for line in text.splitlines() if line.strip()]
                if not all(isinstance(row, dict) for row in loaded):
                    _raise(cs, "format")
        except (ValueError, RecursionError):
            _raise(cs, "format")
        for kind, rec, tenant in _feishu_records(loaded):
            if rec.get("deleted") or rec.get("is_deleted") or rec.get("private") is True:
                continue
            attached = {}
            local = DirectoryMediaLoader(path.absolute().parent)
            for name in _feishu_attachment_paths(rec):
                if len(attached) >= 64:
                    break
                # Resolve exactly the referenced path. A basename must not
                # authorize searching unrelated sibling directories.
                loc = local.locator(name, siblings=False)
                if not loc and local.root != root:
                    loc = loader.locator(name, siblings=False)
                if loc:
                    attached[loc["path"]] = (_FEISHU_MEDIA[Path(name).suffix.lower()], loc)
            if attached and kind == "task" and not any(rec.get(k) for k in ("guid", "task_guid", "summary")):
                kind = "doc"
            if attached and kind == "doc" and not rec.get("title") and not rec.get("name"):
                rec = dict(rec, title=Path(next(iter(attached))).name)
            if kind == "calendar":
                entries = [_feishu_build_calendar_entry(cs, rec, tenant, fallback)]
            elif kind == "task":
                entries = [_feishu_build_task_entry(cs, rec, tenant, fallback)]
            else:
                entries = _feishu_content_rows(cs, rec, tenant, fallback, kind)
            if entries and entries[0]:
                key = entries[0][0]
                if attached:
                    labels = {"frames": "[视频]", "transcribe": "[语音]", "ocr": "[图片]", "document": "[文件]"}
                    hints = " ".join(dict.fromkeys(labels[pack] for pack, _ in attached.values()))
                    if len(hints) + len(entries[0][4]) < 1500:
                        entries[0] = (*entries[0][:4], hints + "\n" + entries[0][4])
                count += len(entries) - len(groups.get(key, ()))
                groups[key] = entries
                referenced.update(attached)
                jobs[key] = [(pack, loc) for pack, loc in attached.values() if pack in packs]
            if count > 5000:
                _raise(cs, "size")
    if not groups:
        _raise(cs, "empty")
    return _feishu_flatten(cs, groups)


def _feishu_flatten(cs, groups):
    rows = []
    for entries in groups.values():
        if len(rows) + len(entries) > 5000:
            _raise(cs, "size")
        for key, stamp, mine, title, body in entries:
            rows.append((key, stamp, mine, _feishu_clean(title), _feishu_clean(body)))
    return rows


def _feishu_api_get(cs, path, headers, params=None, *, api_base=FEISHU_API_BASE, transport_raw=None, allow_scope_skip=False, transcript=False):
    uri = api_base + path
    if params:
        uri = uri + "?" + url.urlencode({k: v for k, v in params.items() if v is not None and v != ""})
    status, resp_headers, raw = _fetch_https_raw(
        cs,
        uri,
        headers,
        method="GET",
        allowed_hosts={"open.feishu.cn", "open.larksuite.com"},
        transport_raw=transport_raw,
    )
    if status == 401:
        _raise(cs, "auth")
    if status == 403:
        if allow_scope_skip:
            raise _FeishuScopeDenied("403")
        _raise(cs, "auth")
    if status == 429:
        _raise(cs, "rate")
    if not 200 <= status < 300:
        _raise(cs, "api")
    raw = _maybe_gunzip(cs, raw, resp_headers)
    if transcript and not raw.lstrip().startswith(b"{"):
        try:
            return {"transcript": raw.decode("utf-8-sig")}
        except UnicodeDecodeError:
            _raise(cs, "format")
    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        _raise(cs, "format")
    if not isinstance(payload, dict):
        _raise(cs, "format")
    code = payload.get("code", 0)
    if code not in (0, "0", None):
        try:
            code_int = int(code)
        except (TypeError, ValueError):
            code_int = -1
        if code_int in _FEISHU_SCOPE_PERM_CODES:
            if allow_scope_skip:
                raise _FeishuScopeDenied(str(code_int))
            _raise(cs, "auth")
        if code_int in _FEISHU_AUTH_ERROR_CODES:
            _raise(cs, "auth")
        if code_int in _FEISHU_RATE_ERROR_CODES:
            _raise(cs, "rate")
        _raise(cs, "api")
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def _feishu_api_base_for_scope(scope):
    s = str(scope or "").strip().lower()
    if not s:
        return FEISHU_API_BASE
    if s.startswith(("http://", "https://")):
        if url.urlsplit(s).netloc == "open.larksuite.com":
            return LARK_API_BASE
        return FEISHU_API_BASE
    body = s.split("|", 1)[1] if ("|" in s and s.split("|", 1)[0].strip().startswith("tenant=")) else s
    toks = [t for t in re.split(r"[\s,，;；|]+", body) if t]
    if any(t in ("lark", "larksuite", "open.larksuite.com") for t in toks):
        return LARK_API_BASE
    return FEISHU_API_BASE


def _parse_feishu_api_scope(cs, scope):
    s = str(scope or "").strip()
    _reject_non_http_url_scheme(cs, s)
    if s.lower().startswith(("http://", "https://")):
        _validate_https_host(cs, s, {"open.feishu.cn", "open.larksuite.com"})
        return "default", {"calendar", "tasks", "docs"}
    tenant = "default"
    modules = set()
    if "|" in s:
        left, right = s.split("|", 1)
        if left.strip().lower().startswith("tenant="):
            tenant = left.strip().split("=", 1)[1].strip() or "default"
            s = right.strip()
        else:
            s = left + "," + right
    elif s.lower().startswith("tenant="):
        tenant = s.split("=", 1)[1].strip() or "default"
        s = ""

    if not s or s.lower() == "all":
        return tenant, {"calendar", "tasks", "docs"}

    aliases = {
        "cal": "calendar",
        "calendar": "calendar",
        "events": "calendar",
        "task": "tasks",
        "tasks": "tasks",
        "todo": "tasks",
        "doc": "docs",
        "docs": "docs",
        "drive": "docs",
        "files": "docs",
        "images": "images",
        "bodies": "bodies",
        "all": "all",
    }
    for selector in re.split(r"[\s,，;；]+", s):
        tok = selector.lower()
        if "=" in selector:
            name, ident = selector.split("=", 1)
            if name.lower() not in ("docx", "wiki", "minutes", "vc") or len(modules) >= 12:
                _raise(cs, "scope")
            modules.add(name.lower() + "=" + _feishu_id(cs, ident))
            continue
        if not tok:
            continue
        if tok in ("lark", "larksuite", "open.larksuite.com"):
            continue
        if tok == "all":
            modules.update({"calendar", "tasks", "docs"})
        elif tok in aliases:
            modules.add(aliases[tok])
        else:
            _raise(cs, "scope")
    if "images" in modules and not any(m == "docs" or m.startswith(("wiki=", "docx=")) for m in modules):
        _raise(cs, "scope")
    return tenant, modules or {"calendar", "tasks", "docs"}


def _feishu_id(cs, value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        _raise(cs, "scope")
    return value


def _feishu_read_content(cs, get, kind, ident, metadata, skipped, *, images=None, read_body=True):
    """Follow only typed, selected API resources. Never dereference a returned URL."""
    ident = _feishu_id(cs, ident)

    def optional(path, params=None, *, transcript=False):
        try:
            return get(path, params, transcript=transcript)
        except _FeishuScopeDenied:
            skipped.add("transcript" if transcript else kind + " content")
        except _failure_cls(cs) as exc:
            if str(exc) not in ("api", "size", "format", "scope"):
                raise
            skipped.add(kind + " content")
        return {}

    def raw(token):
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
            return ""
        path = f"/docx/v1/documents/{token}"
        text = _feishu_text(optional(path + "/raw_content").get("content")) if read_body else ""
        if images is None:
            return text
        blocks = optional(path + "/blocks", {"page_size": 100})
        if blocks.get("has_more"):
            skipped.add("images")
        for block in blocks.get("items") or []:
            img = block.get("image") if isinstance(block, dict) else None
            if not isinstance(img, dict):
                continue
            key = img.get("token")
            description = _feishu_text(img.get("caption"))
            if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
                images.append(key)
            if description.strip():
                text += "\n[配图] " + description.strip()
            elif isinstance(key, str) and key in images:
                text += "\n[图片]"
        return text

    if kind == "minutes":
        path = f"/minutes/v1/minutes/{ident}"
        minute = get(path).get("minute")
        if not isinstance(minute, dict) or minute.get("token", ident) != ident:
            _raise(cs, "format")
        artifacts = optional(path + "/artifacts")
        if not artifacts.get("transcript"):
            artifacts.update(optional(path + "/transcript", {
                "file_format": "txt", "need_speaker": "true", "need_timestamp": "true",
            }, transcript=True))
        return "minutes", {**minute, "minute_token": ident, "artifacts": artifacts}
    if kind == "vc":
        path = f"/vc/v1/meetings/{ident}"
        meeting = get(path).get("meeting")
        if not isinstance(meeting, dict) or str(meeting.get("id", ident)) != ident:
            _raise(cs, "format")
        result = {**meeting, "meeting_id": ident}
        artifacts = optional(path, {"query_mode": 1}).get("related_artifacts")
        if isinstance(artifacts, dict):
            for field, key in (("note_doc_token", "meeting_notes"), ("verbatim_doc_token", "verbatim")):
                if artifacts.get(field):
                    result[key] = raw(artifacts[field])
        if not result.get("verbatim"):
            recording = optional(path + "/recording").get("recording")
            if isinstance(recording, dict) and str(recording.get("meeting_id", ident)) == ident:
                result["recording_duration"] = recording.get("duration")
                # A recording may link to Minutes instead of a transcript Docx.
                # Never pass the credential to a URL supplied by a meeting.
                match = re.fullmatch(
                    r"https://[a-zA-Z0-9-]+\.(?:feishu\.cn|larksuite\.com)/minutes/([A-Za-z0-9_-]{1,128})(?:[?#].*)?",
                    str(recording.get("url") or ""),
                )
                if match:
                    result["artifacts"] = optional(f"/minutes/v1/minutes/{match[1]}/artifacts")
        return "vc", result
    if kind == "wiki":
        node = get("/wiki/v2/spaces/get_node", {"token": ident}).get("node")
        if not isinstance(node, dict) or node.get("node_token", ident) != ident:
            _raise(cs, "format")
        doc = {**metadata, **node, "node_token": ident}
        if node.get("obj_type") == "docx":
            doc["raw_content"] = raw(node.get("obj_token"))
        return "doc", doc
    if not metadata:
        metadata = get(f"/docx/v1/documents/{ident}").get("document")
        if not isinstance(metadata, dict) or metadata.get("document_id", ident) != ident:
            _raise(cs, "format")
    return "doc", {**metadata, "document_id": ident, "type": "docx", "raw_content": raw(ident)}


def _feishu_reuse_times(cs, rows, observed, snapshot):
    """Docx metadata may omit the edit time. Replaying it must not create a new DreamStamp."""
    import sqlite3
    from contextlib import closing

    fallback = _millis(cs, observed)
    if not snapshot or not any(row[1] == fallback for row in rows):
        return
    path = Path(snapshot).absolute()
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        return
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            for i, (key, ts, mine, title, body) in enumerate(rows):
                if ts != fallback:
                    continue
                prior = db.execute(
                    "SELECT ts FROM events WHERE id=? AND title=? AND body=? AND mine IS ?",
                    (key, title, body, mine),
                ).fetchone()
                if prior and isinstance(prior[0], int):
                    rows[i] = (key, prior[0], mine, title, body)
    except sqlite3.Error:
        # A missing/corrupt previous snapshot cannot supply a trusted date.
        return


def feishu_workspace_sync(cs, token, scope="", *, transport_raw=None, prior_snapshot=None, pending_media=None):
    """Read a local export or selected Feishu Workspace resources using GET only."""
    scope_str = str(scope or "").strip()
    _reject_non_http_url_scheme(cs, scope_str)
    from oddot_connectors import media
    installed = media.available_packs("feishu-workspace")
    jobs = {}
    if pending_media is not None:
        pending_media.append(lambda accepted: _feishu_publish_media(jobs, accepted, installed))
    if _looks_like_local_path(scope_str, (".json", ".jsonl", ".ndjson") + tuple(_FEISHU_MEDIA)):
        rows = _parse_feishu_local(cs, scope_str, installed, jobs)
        if pending_media is None:
            _feishu_publish_media(jobs, rows, installed)
        return rows

    tenant, modules = _parse_feishu_api_scope(cs, scope_str)
    if "ocr" not in installed:
        modules.discard("images")
    expand_bodies = "bodies" in modules and "document" in installed
    modules.discard("bodies")
    if not modules:
        _raise(cs, "scope")
    api_base = _feishu_api_base_for_scope(scope_str)
    bare = _strip_bearer(cs, token)
    headers = {
        "Authorization": "Bearer " + bare,
        "Accept": "application/json",
    }

    now_iso = _now_iso()
    rows_by_key = {}
    allow_partial = len(modules) > 1
    succeeded_modules = []
    skipped_modules = []
    truncated_notes = []

    if "calendar" in modules:
        try:
            cal_data = _feishu_api_get(
                cs,
                "/calendar/v4/calendars",
                headers,
                params={"page_size": 50},
                api_base=api_base,
                transport_raw=transport_raw,
                allow_scope_skip=allow_partial,
            )
            cal_list = cal_data.get("calendar_list") or cal_data.get("items") or []
            if isinstance(cal_list, list):
                primary_first = sorted(
                    [c for c in cal_list if isinstance(c, dict) and c.get("calendar_id")],
                    key=lambda c: (0 if c.get("type") == "primary" else 1),
                )
                for cal in primary_first[:3]:
                    cal_id = str(cal["calendar_id"]).strip()
                    cal_name = str(cal.get("summary") or cal.get("summary_alias") or "").strip()
                    cal_tenant = str(cal.get("tenant_key") or tenant)
                    page_token = None
                    for page_i in range(3):
                        ev_data = _feishu_api_get(
                            cs,
                            f"/calendar/v4/calendars/{url.quote(cal_id, safe='')}/events",
                            headers,
                            params={"page_size": 50, "page_token": page_token},
                            api_base=api_base,
                            transport_raw=transport_raw,
                            allow_scope_skip=allow_partial,
                        )
                        ev_items = ev_data.get("items") or []
                        if isinstance(ev_items, list):
                            for ev in ev_items:
                                if not isinstance(ev, dict):
                                    continue
                                ev_copy = dict(ev)
                                if cal_name and not ev_copy.get("calendar_name"):
                                    ev_copy["calendar_name"] = cal_name
                                ent = _feishu_build_calendar_entry(cs, ev_copy, cal_tenant, now_iso)
                                if ent is not None:
                                    rows_by_key[ent[0]] = ent
                        page_token = ev_data.get("page_token")
                        if not ev_data.get("has_more") or not page_token:
                            break
                        if page_i == 2 and ev_data.get("has_more"):
                            truncated_notes.append(f"日历 {cal_name or cal_id} 超过 3 页上限，仍有更多日程未拉取。")
            succeeded_modules.append("calendar")
        except _FeishuScopeDenied:
            skipped_modules.append("calendar")

    if "tasks" in modules:
        try:
            page_token = None
            for page_i in range(3):
                task_data = _feishu_api_get(
                    cs,
                    "/task/v2/tasks",
                    headers,
                    params={"page_size": 50, "page_token": page_token},
                    api_base=api_base,
                    transport_raw=transport_raw,
                    allow_scope_skip=allow_partial,
                )
                task_items = task_data.get("items") or []
                if isinstance(task_items, list):
                    for task in task_items:
                        if not isinstance(task, dict):
                            continue
                        ent = _feishu_build_task_entry(cs, task, tenant, now_iso)
                        if ent is not None:
                            rows_by_key[ent[0]] = ent
                page_token = task_data.get("page_token")
                if not task_data.get("has_more") or not page_token:
                    break
                if page_i == 2 and task_data.get("has_more"):
                    truncated_notes.append("飞书任务超过 3 页上限，仍有更多任务未拉取。")
            succeeded_modules.append("tasks")
        except _FeishuScopeDenied:
            skipped_modules.append("tasks")

    details = {}
    partial = set()
    budget = 48
    deadline = time.monotonic() + 100

    def get_detail(path, params=None, *, transcript=False):
        nonlocal budget
        if budget <= 0 or time.monotonic() >= deadline:
            _raise(cs, "size")
        budget -= 1
        return _feishu_api_get(
            cs, path, headers, params, api_base=api_base, transport_raw=transport_raw,
            allow_scope_skip=True, transcript=transcript,
        )

    def schedule_images(entries, images):
        if entries and images:
            jobs[entries[0][0]] = [
                ("ocr", dict(kind="feishu_drive_media", token=block, api_base=api_base))
                for block in dict.fromkeys(images[:100])
            ]

    # Process explicitly requested objects before the bounded Drive listing.
    for selector in sorted(m for m in modules if "=" in m):
        kind, ident = selector.split("=", 1)
        try:
            images = [] if "images" in modules and kind in ("docx", "wiki") else None
            category, record = _feishu_read_content(
                cs, get_detail, kind, ident, {}, partial, images=images
            )
            entries = _feishu_content_rows(cs, record, tenant, now_iso, category)
            schedule_images(entries, images)
            if entries:
                details[entries[0][0]] = entries
            succeeded_modules.append(kind)
        except _FeishuScopeDenied:
            skipped_modules.append(kind)

    if "docs" in modules:
        try:
            page_token = None
            for page_i in range(3):
                drive_data = _feishu_api_get(
                    cs,
                    "/drive/v1/files",
                    headers,
                    params={"page_size": 50, "page_token": page_token},
                    api_base=api_base,
                    transport_raw=transport_raw,
                    allow_scope_skip=allow_partial,
                )
                file_items = drive_data.get("files") or drive_data.get("items") or []
                if isinstance(file_items, list):
                    for doc in file_items:
                        if not isinstance(doc, dict):
                            continue
                        kind = doc.get("type")
                        ident = doc.get("token")
                        if f"{kind}={ident}" in modules:
                            continue
                        images = [] if "images" in modules else None
                        # Images and document bodies are separate opt-ins. A
                        # request for blocks must not authorize raw_content.
                        if (expand_bodies or images is not None) and kind in ("docx", "wiki") and ident and not doc.get("deleted") and not doc.get("private"):
                            try:
                                _, doc = _feishu_read_content(cs, get_detail, kind, ident, doc, partial,
                                                              images=images, read_body=expand_bodies)
                            except _FeishuScopeDenied:
                                partial.add("wiki")
                            except _failure_cls(cs) as exc:
                                if str(exc) not in ("api", "scope", "size", "format"):
                                    raise
                                partial.add("docs")
                        entries = _feishu_content_rows(cs, doc, tenant, now_iso, "doc")
                        schedule_images(entries, images)
                        if entries:
                            details[entries[0][0]] = entries
                page_token = drive_data.get("next_page_token") or drive_data.get("page_token")
                if not drive_data.get("has_more") or not page_token:
                    break
                if page_i == 2 and drive_data.get("has_more"):
                    truncated_notes.append("飞书云文档超过 3 页上限，仍有更多文档未拉取。")
            succeeded_modules.append("docs")
        except _FeishuScopeDenied:
            skipped_modules.append("docs")

    if skipped_modules and not succeeded_modules:
        _raise(cs, "auth")

    if partial:
        truncated_notes.append("部分正文不可用或超出本次读取上限（" + ", ".join(sorted(partial)) + "）。")
    groups = {key: [entry] for key, entry in rows_by_key.items()}
    groups.update(details)
    rows = _feishu_flatten(cs, groups)
    _feishu_reuse_times(cs, rows, now_iso, prior_snapshot)
    if truncated_notes:
        rows.append(
            _entry(
                cs,
                "feishu-workspace:truncation-warning",
                now_iso,
                f"飞书工作台 · 分页截断提示（{len(truncated_notes)} 项）",
                "\n".join(f"- {n}" for n in truncated_notes),
            )
        )
    if skipped_modules:
        rows.append(
            _entry(
                cs,
                "feishu-workspace:scope-warning",
                now_iso,
                "飞书工作台 · 部分模块权限未开通提示",
                (
                    f"已成功同步模块：{', '.join(succeeded_modules)}\n"
                    f"因权限未开通（99991672/403）已跳过模块：{', '.join(skipped_modules)}\n"
                    "如需同步上述模块，请在飞书开放平台为应用补充对应只读权限并重新授权。"
                ),
            )
        )
    if not rows:
        rows.append(
            _entry(
                cs,
                "feishu-workspace:ready",
                now_iso,
                "飞书工作台 · 只读同步完成（暂无条目）",
                f"已同步模块：{', '.join(sorted(succeeded_modules))}（租户：{tenant}）",
            )
        )
    if pending_media is None:
        _feishu_publish_media(jobs, rows, installed)
    return rows


# ---------------------------------------------------------------------------
# 4. zhihu-mcp (Official Unified MCP + OpenAPI Public Collections + Local JSON)
# ---------------------------------------------------------------------------

_ZHIHU_MCP_HOSTS = {"developer.zhihu.com"}
_ZHIHU_OPENAPI_HOSTS = {"openapi.zhihu.com"}


def _zhihu_extract_items_and_paging(payload):
    """Extract item dicts plus pagination metadata (expected_total, is_end, next_url, next_cursor)."""
    expected_total = None
    is_end = None
    next_url = ""
    next_cursor = ""
    items = []

    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)], expected_total, True, next_url, next_cursor
    if not isinstance(payload, dict):
        return [], expected_total, True, next_url, next_cursor

    def _read_paging(obj):
        nonlocal expected_total, is_end, next_url, next_cursor
        if not isinstance(obj, dict):
            return
        for tk in ("totals", "total", "total_count", "totalCount"):
            if isinstance(obj.get(tk), int) and not isinstance(obj.get(tk), bool) and obj[tk] >= 0:
                if expected_total is None:
                    expected_total = obj[tk]
        if isinstance(obj.get("is_end"), bool) and is_end is None:
            is_end = obj["is_end"]
        elif isinstance(obj.get("has_more"), bool) and is_end is None:
            is_end = not obj["has_more"]
        if isinstance(obj.get("next"), str) and obj["next"].strip() and not next_url:
            next_url = obj["next"].strip()
        for ck in ("next_cursor", "nextCursor", "cursor"):
            if isinstance(obj.get(ck), str) and obj[ck].strip() and not next_cursor:
                next_cursor = obj[ck].strip()

    _read_paging(payload.get("paging"))
    _read_paging(payload)

    data = payload.get("data")
    if isinstance(data, list):
        items = [x for x in data if isinstance(x, dict)]
    elif isinstance(data, dict):
        _read_paging(data.get("paging"))
        _read_paging(data)
        for key in ("items", "collections", "list", "results", "answers", "data"):
            if isinstance(data.get(key), list):
                items = [x for x in data[key] if isinstance(x, dict)]
                break

    if not items:
        for key in ("items", "collections", "answers", "records", "list", "results"):
            if isinstance(payload.get(key), list):
                items = [x for x in payload[key] if isinstance(x, dict)]
                break

    return items, expected_total, is_end, next_url, next_cursor


def _zhihu_items_to_entries(cs, raw_items, *, source_label="公开收藏夹"):
    now_iso = _now_iso()
    rows = []
    seen_keys = set()

    for idx, raw_item in enumerate(raw_items[:2000]):
        if not isinstance(raw_item, dict):
            continue
        content_obj = raw_item.get("content") if isinstance(raw_item.get("content"), dict) else None
        target = raw_item.get("target") if isinstance(raw_item.get("target"), dict) else (content_obj or raw_item)
        question = target.get("question") if isinstance(target.get("question"), dict) else {}

        item_type = str(target.get("type") or raw_item.get("type") or "item").strip().lower()
        item_id = str(target.get("id") or raw_item.get("id") or "").strip()
        title = str(
            raw_item.get("title")
            or target.get("title")
            or question.get("title")
            or raw_item.get("question_title")
            or ""
        ).strip()
        excerpt = _html_to_text(
            cs,
            target.get("excerpt")
            or target.get("content")
            or raw_item.get("excerpt")
            or raw_item.get("description")
            or raw_item.get("body")
            or "",
        )
        if not title and not excerpt:
            continue

        if not item_id:
            item_id = hashlib.sha256(f"{item_type}:{title}:{excerpt[:120]}:{idx}".encode("utf-8")).hexdigest()[:16]
        key_id = re.sub(r"[^A-Za-z0-9._-]+", "_", f"{item_type}_{item_id}")[:80]
        entry_key = f"zhihu-mcp:item:{key_id}"
        if entry_key in seen_keys:
            continue
        seen_keys.add(entry_key)

        author_obj = target.get("author") if isinstance(target.get("author"), dict) else raw_item.get("author")
        author = str(author_obj.get("name") or "") if isinstance(author_obj, dict) else str(author_obj or "")
        author = author.strip()
        col_title = str(raw_item.get("collection_title") or raw_item.get("folder") or "").strip()
        link = _scrub_url_secrets(target.get("url") or raw_item.get("url") or raw_item.get("link_url") or "")
        visibility = ""
        if raw_item.get("is_public") is False or str(raw_item.get("visibility") or "").lower() == "private":
            visibility = "私密（仅本地导出可见）"
        elif raw_item.get("is_public") is True or str(raw_item.get("visibility") or "").lower() == "public":
            visibility = "公开"

        stamp = _safe_stamp(
            cs,
            raw_item.get("created")
            or raw_item.get("created_time")
            or target.get("updated_time")
            or target.get("created_time")
            or raw_item.get("updated_time"),
            now_iso,
        )

        body_lines = []
        if col_title:
            body_lines.append(f"收藏夹：{col_title}")
        if author:
            body_lines.append(f"作者：{author}")
        if visibility:
            body_lines.append(f"可见性：{visibility}")
        if link:
            body_lines.append(f"链接：{link}")
        if excerpt:
            body_lines.append(excerpt)

        rows.append(
            _entry(
                cs,
                entry_key,
                stamp,
                f"知乎{source_label} · {title or item_id}",
                "\n".join(body_lines) or title,
            )
        )

    return rows


def _zhihu_is_private_item(obj):
    if not isinstance(obj, dict):
        return False
    if obj.get("is_public") is False:
        return True
    for k in ("privacy", "visibility"):
        if str(obj.get(k) or "").strip().lower() == "private":
            return True
    target = obj.get("target") if isinstance(obj.get("target"), dict) else None
    if target is not None:
        if target.get("is_public") is False:
            return True
        for k in ("privacy", "visibility"):
            if str(target.get(k) or "").strip().lower() == "private":
                return True
    return False


def _zhihu_pagination_gap_entry(cs, collected_count, expected_total, is_end, now_iso, *, excluded_private=0):
    accounted = collected_count + excluded_private
    incomplete_by_total = expected_total is not None and accounted < expected_total
    incomplete_by_flag = is_end is False
    if not incomplete_by_total and not incomplete_by_flag:
        return None
    lines = [
        f"实际拉取公开有效条目：{collected_count} 条",
    ]
    if excluded_private > 0:
        lines.append(f"已自动排除私密条目：{excluded_private} 条（避免误标为公开收藏）")
    if expected_total is not None:
        missing = max(0, expected_total - accounted)
        lines.append(f"接口声明总数：{expected_total} 条（存在 {missing} 条未拉取或已被折叠/删除）")
    if incomplete_by_flag:
        lines.append("分页状态：接口仍返回未结束标记（is_end=false / has_more=true），可能已达到单次同步页数上限。")
    lines.append("已保留当前成功拉取的全部公开记录，未丢弃任何数据。")
    lines.append("隐私说明：私密收藏夹默认排除，仅当获得显式个人授权范围时才可能包含。")
    return _entry(
        cs,
        "zhihu-mcp:pagination-warning",
        now_iso,
        "知乎收藏夹 · 分页同步不完整提示",
        "\n".join(lines),
    )


def _parse_zhihu_local(cs, scope):
    files = _collect_local_files(cs, scope, (".json", ".jsonl", ".ndjson"))
    all_items = []
    declared_total = None
    declared_is_end = None

    for f in files:
        loaded = _load_json_or_jsonl(cs, f)
        items, exp_total, is_end, _, _ = _zhihu_extract_items_and_paging(loaded)
        if exp_total is not None:
            declared_total = (declared_total or 0) + exp_total
        if is_end is False:
            declared_is_end = False
        # Flatten nested collection objects if items themselves contain child `items`
        for it in items:
            if isinstance(it.get("items"), list) and it["items"]:
                col_name = str(it.get("title") or it.get("name") or "").strip()
                for child in it["items"]:
                    if isinstance(child, dict):
                        c_copy = dict(child)
                        if col_name and not c_copy.get("collection_title"):
                            c_copy["collection_title"] = col_name
                        all_items.append(c_copy)
            else:
                all_items.append(it)

    rows = _zhihu_items_to_entries(cs, all_items, source_label="本地收藏")
    if not rows:
        _raise(cs, "empty")
    gap_row = _zhihu_pagination_gap_entry(cs, len(rows), declared_total, declared_is_end, _now_iso())
    if gap_row is not None:
        rows.append(gap_row)
    return rows


def _zhihu_openapi_collections_sync(cs, bare, scope_str, *, transport_raw=None):
    headers = {"Authorization": "Bearer " + bare, "Accept": "application/json"}
    sc_low = scope_str.lower()

    if sc_low.startswith("https://"):
        _validate_https_host(cs, scope_str, _ZHIHU_OPENAPI_HOSTS)
        start_uri = scope_str
        source_label = "公开收藏夹"
    elif sc_low.startswith(("collection:", "collections:")):
        cid = scope_str.split(":", 1)[1].strip()
        if not cid or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", cid):
            _raise(cs, "scope")
        start_uri = f"{ZHIHU_OPENAPI_BASE}/collections/{url.quote(cid, safe='')}/items?offset=0&limit=20"
        source_label = "公开收藏夹"
    elif sc_low in ("contents", "user", "answers"):
        start_uri = f"{ZHIHU_OPENAPI_BASE}/user/contents?offset=0&limit=20"
        source_label = "公开内容"
    else:
        start_uri = f"{ZHIHU_OPENAPI_BASE}/collections?offset=0&limit=20"
        source_label = "公开收藏夹"

    collected_raw = []
    expected_total = None
    last_is_end = True
    next_uri = start_uri
    seen_uris = set()

    for page_idx in range(10):
        if not next_uri or next_uri in seen_uris:
            break
        seen_uris.add(next_uri)
        payload = _http_json_https(
            cs,
            next_uri,
            headers,
            allowed_hosts=_ZHIHU_OPENAPI_HOSTS,
            method="GET",
            transport_raw=transport_raw,
        )
        page_items, page_total, is_end, next_url, next_cursor = _zhihu_extract_items_and_paging(payload)
        if page_total is not None and expected_total is None:
            expected_total = page_total
        collected_raw.extend(page_items)

        if is_end is True:
            last_is_end = True
            break
        if is_end is False:
            last_is_end = False

        if next_url:
            # Strict host validation on pagination `next` link to prevent SSRF!
            _validate_https_host(cs, next_url, _ZHIHU_OPENAPI_HOSTS)
            next_uri = next_url
        elif next_cursor:
            base_part = start_uri.split("?", 1)[0]
            next_uri = base_part + "?" + url.urlencode({"cursor": next_cursor, "limit": 20})
        elif is_end is False and page_items:
            base_part = start_uri.split("?", 1)[0]
            next_uri = base_part + "?" + url.urlencode({"offset": len(collected_raw), "limit": 20})
        else:
            if is_end is None:
                last_is_end = True
            break

    now_iso = _now_iso()
    flattened_raw = []
    excluded_private = 0
    for it in collected_raw:
        if _zhihu_is_private_item(it):
            nested_items = it.get("items") if isinstance(it.get("items"), list) else None
            excluded_private += len(nested_items) if nested_items else 1
            continue
        if isinstance(it.get("items"), list) and it["items"]:
            col_name = str(it.get("title") or it.get("name") or "").strip()
            for child in it["items"]:
                if not isinstance(child, dict):
                    continue
                if _zhihu_is_private_item(child):
                    excluded_private += 1
                    continue
                c_copy = dict(child)
                if col_name and not c_copy.get("collection_title"):
                    c_copy["collection_title"] = col_name
                flattened_raw.append(c_copy)
        else:
            flattened_raw.append(it)
    rows = _zhihu_items_to_entries(cs, flattened_raw, source_label=source_label)
    gap_row = _zhihu_pagination_gap_entry(
        cs, len(rows), expected_total, last_is_end, now_iso, excluded_private=excluded_private
    )
    if gap_row is not None:
        rows.append(gap_row)
    elif excluded_private > 0:
        rows.append(
            _entry(
                cs,
                "zhihu-mcp:privacy-notice",
                now_iso,
                "知乎公开收藏夹 · 私密条目已排除提示",
                (
                    f"已同步公开条目：{len(rows)} 条\n"
                    f"已自动排除私密条目：{excluded_private} 条\n"
                    "说明：OpenAPI 公开收藏夹模式不将私密条目标记为公开收藏。"
                ),
            )
        )

    if not rows:
        rows.append(
            _entry(
                cs,
                "zhihu-mcp:ready",
                now_iso,
                "知乎公开收藏夹 · 同步完成（暂无公开条目）",
                "当前接口未返回公开收藏条目。注：私密收藏夹默认排除，仅在显式授权范围内可见。",
            )
        )

    tool = _make_tool_row(
        cs,
        "search_zhihu_mcp",
        "通过知乎官方 MCP / 开放平台只读检索公开问答与文章（不含私密收藏夹）",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "知乎检索关键词"},
            },
            "required": ["query"],
        },
        risk="read",
    )
    return rows, [tool]


def zhihu_mcp_sync(cs, token, scope="", *, transport_raw=None):
    """Sync Zhihu via Mode 1 (Official Unified MCP or OpenAPI public collections) or Mode 2 (local JSON/JSONL)."""
    scope_str = str(scope or "").strip()
    _reject_non_http_url_scheme(cs, scope_str)
    if _looks_like_local_path(scope_str, (".json", ".jsonl", ".ndjson")):
        return _parse_zhihu_local(cs, scope_str), None

    sc_low = scope_str.lower()
    is_openapi_mode = (
        sc_low in ("collections", "collection", "contents", "user", "answers", "openapi")
        or sc_low.startswith(("collection:", "collections:", "https://openapi.zhihu.com/"))
    )

    if scope_str.lower().startswith(("http://", "https://")) and not is_openapi_mode:
        _validate_https_host(cs, scope_str, _ZHIHU_MCP_HOSTS)

    bare = _strip_bearer(cs, token)
    if is_openapi_mode:
        return _zhihu_openapi_collections_sync(cs, bare, scope_str, transport_raw=transport_raw)

    endpoint = scope_str if sc_low.startswith("https://developer.zhihu.com/") else ZHIHU_MCP_URL
    headers = {"Authorization": "Bearer " + bare}
    session_id, mcp_tools, tool_dicts = _mcp_session_handshake(
        cs,
        endpoint,
        headers,
        allowed_hosts=_ZHIHU_MCP_HOSTS,
        allow_local=False,
        transport_raw=transport_raw,
    )

    now_iso = _now_iso()
    read_cnt = sum(1 for t in mcp_tools if t[4] == "read")
    write_cnt = sum(1 for t in mcp_tools if t[4] == "write")
    proto_label = "Legacy HTTP+SSE MCP (2024-11-05)" if _is_legacy_sse_endpoint(endpoint) else f"Streamable HTTP MCP ({MCP_PROTOCOL_VERSION})"
    summary_lines = [
        f"服务：知乎官方统一 MCP ({url.urlsplit(endpoint).netloc})",
        f"协议：{proto_label}",
        f"已发现官方工具：{len(mcp_tools)} 个（只读 {read_cnt} / 写入需确认 {write_cnt}）",
        "范围说明：默认仅访问公开内容与已授权范围；私密收藏夹默认排除。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    rows = [
        _entry(
            cs,
            "zhihu-mcp:catalog",
            now_iso,
            f"知乎官方 MCP · 已连接（{len(mcp_tools)} 个工具）",
            "\n".join(summary_lines),
        )
    ]

    if scope_str and sc_low != "mcp" and not sc_low.startswith("https://"):
        kw = scope_str[4:].strip() if sc_low.startswith("mcp:") else scope_str
        search_tool = _pick_readonly_search_tool(tool_dicts)
        if kw and search_tool is not None:
            tname = str(search_tool["name"]).strip()
            args = _build_search_arguments(search_tool, kw)
            try:
                if _is_legacy_sse_endpoint(endpoint) and cs is not None and hasattr(cs, "_mcp_legacy_sse_rpc"):
                    call_res = cs._mcp_legacy_sse_rpc(
                        endpoint,
                        headers,
                        "tools/call",
                        params={"name": tname, "arguments": args},
                        transport_raw=transport_raw,
                        allow_local=False,
                        request_id=10,
                    )
                else:
                    call_res, _ = _mcp_rpc_call(
                        cs,
                        endpoint,
                        headers,
                        "tools/call",
                        params={"name": tname, "arguments": args},
                        session_id=session_id,
                        request_id=10,
                        allowed_hosts=_ZHIHU_MCP_HOSTS,
                        transport_raw=transport_raw,
                    )
                joined, items = _extract_mcp_text_and_items(call_res)
                if items:
                    rows.extend(_zhihu_items_to_entries(cs, items, source_label="检索"))
                elif joined:
                    rows.append(
                        _entry(
                            cs,
                            f"zhihu-mcp:search:{hashlib.sha256(kw.encode('utf-8')).hexdigest()[:12]}",
                            now_iso,
                            f"知乎 MCP 检索 · {kw}",
                            joined[:12000],
                        )
                    )
            except _failure_cls(cs) as err:
                if str(err) == "auth":
                    raise

    return rows, mcp_tools


def zhihu_mcp_search(cs, token, query, *, scope="", transport_raw=None):
    """LiveMCP read-only search via official Zhihu MCP (or OpenAPI when scope='openapi')."""
    q = str(query or "").strip()
    if not q:
        _raise(cs, "format")

    bare = _strip_bearer(cs, token)
    sc_low = str(scope or "").strip().lower()
    _reject_non_http_url_scheme(cs, sc_low)
    if sc_low == "openapi" or sc_low.startswith("https://openapi.zhihu.com/"):
        uri = f"{ZHIHU_OPENAPI_BASE}/search/global?" + url.urlencode({"query": q})
        headers = {"Authorization": "Bearer " + bare, "Accept": "application/json"}
        data = _http_json_https(
            cs,
            uri,
            headers,
            allowed_hosts=_ZHIHU_OPENAPI_HOSTS,
            method="GET",
            transport_raw=transport_raw,
        )
        items, _, _, _, _ = _zhihu_extract_items_and_paging(data)
        formatted = []
        for it in items[:20]:
            target = it.get("target") if isinstance(it.get("target"), dict) else it
            formatted.append(
                {
                    "id": str(it.get("id") or target.get("id") or ""),
                    "title": str(it.get("title") or target.get("title") or "").strip(),
                    "excerpt": _html_to_text(
                        cs, it.get("excerpt") or target.get("excerpt") or it.get("body") or ""
                    )[:500],
                    "url": str(it.get("link_url") or it.get("url") or target.get("url") or "").strip(),
                }
            )
        return {"ok": True, "query": q, "tool": "openapi_search", "count": len(formatted), "items": formatted}

    endpoint = scope.strip() if sc_low.startswith("https://developer.zhihu.com/") else ZHIHU_MCP_URL
    headers = {"Authorization": "Bearer " + bare}
    session_id, _, tool_dicts = _mcp_session_handshake(
        cs,
        endpoint,
        headers,
        allowed_hosts=_ZHIHU_MCP_HOSTS,
        allow_local=False,
        transport_raw=transport_raw,
    )
    search_tool = _pick_readonly_search_tool(tool_dicts)
    if search_tool is None:
        _raise(cs, "api")

    tname = str(search_tool["name"]).strip()
    args = _build_search_arguments(search_tool, q)
    if _is_legacy_sse_endpoint(endpoint) and cs is not None and hasattr(cs, "_mcp_legacy_sse_rpc"):
        result = cs._mcp_legacy_sse_rpc(
            endpoint,
            headers,
            "tools/call",
            params={"name": tname, "arguments": args},
            transport_raw=transport_raw,
            allow_local=False,
            request_id=10,
        )
    else:
        result, _ = _mcp_rpc_call(
            cs,
            endpoint,
            headers,
            "tools/call",
            params={"name": tname, "arguments": args},
            session_id=session_id,
            request_id=10,
            allowed_hosts=_ZHIHU_MCP_HOSTS,
            transport_raw=transport_raw,
        )
    joined, items = _extract_mcp_text_and_items(result)
    formatted = []
    for it in items[:20]:
        target = it.get("target") if isinstance(it.get("target"), dict) else it
        formatted.append(
            {
                "id": str(it.get("id") or target.get("id") or ""),
                "title": str(it.get("title") or target.get("title") or "").strip(),
                "excerpt": _html_to_text(
                    cs, it.get("excerpt") or target.get("excerpt") or it.get("body") or ""
                )[:500],
                "url": str(it.get("link_url") or it.get("url") or target.get("url") or "").strip(),
            }
        )
    return {
        "ok": True,
        "query": q,
        "tool": tname,
        "count": len(formatted) if formatted else (1 if joined else 0),
        "items": formatted,
        "text": joined[:8000],
    }

"""Batch B2 staged pure-stdlib Oddot connectors: smzdm, huawei-health, rail-12306-trips, ctrip-trips.

Pure Python 3.12 standard library only (must import cleanly under `python3.12 -I -S -B`).
"""

from __future__ import annotations

import csv
import email.parser
import email.policy
import email.utils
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
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

EXTRA_HOSTS = {
    "gw-openapi.zhidemai.com",
    "ai.zhidemai.com",
    "openapi.zhidemai.com",
    "health-api.cloud.huawei.com",
}

CLOUD_SERVICES = ("smzdm", "huawei-health")
LOCAL_MCP_BRIDGES_ADD = ("rail-12306-trips",)
ALL_NEW_SERVICES = ("smzdm", "huawei-health", "rail-12306-trips", "ctrip-trips")

SMZDM_HOSTS = {"gw-openapi.zhidemai.com", "ai.zhidemai.com", "openapi.zhidemai.com"}
HUAWEI_HEALTH_HOSTS = {"health-api.cloud.huawei.com"}

SMZDM_MCP_URL = "https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp"
SMZDM_REST_URL = "https://openapi.zhidemai.com/v1/deals/search"
HUAWEI_HEALTH_POLYMERIZE_URL = "https://health-api.cloud.huawei.com/healthkit/v1/sampleSet:polymerize"

MAX_LOCAL_FILE_BYTES = 64 * 1024 * 1024
MAX_HTTP_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_ZIP_MEMBERS = 200
MAX_DIR_FILES = 500
MAX_EML_ATTACHMENTS = 10
MAX_EML_ATTACHMENT_BYTES = 10 * 1024 * 1024
_SAFE_EML_ATTACHMENT_EXTS = (".ofd", ".xml", ".ics", ".html", ".htm", ".txt", ".json", ".csv")

ADAPTER_SPECS = [
    {
        "id": "smzdm",
        "zh": "什么值得买 · 海纳比价",
        "en": "SMZDM Haina Deals",
        "scope_zh": "海纳官方 MCP/REST 比价检索与本地关注好价清单导入",
        "scope_en": "Official Haina MCP/REST deal search and local price watchlist import",
        "source_type": "partner_mcp_or_local",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://ai.zhidemai.com",
        "portal_zh": "前往什么值得买海纳开放平台申请合作 Key",
        "portal_en": "Open SMZDM Haina Open Platform",
        "symbol": "tag.fill",
        "accent_group": "red",
        "live_mcp": {
            "kind": "remote_mcp_optional",
            "endpoint": SMZDM_MCP_URL,
            "tools": [{"name": "smzdm_search", "risk": "read"}],
        },
        "upstream_refs": [
            SMZDM_MCP_URL,
            "https://openapi.zhidemai.com",
        ],
        "kit_files": [
            "一键配置什么值得买海纳或导入清单.command",
            "sample-smzdm.json",
        ],
        "summary_notes": (
            "Official partner Haina MCP/REST + local personal watchlist JSON/CSV. "
            "Separately preserves page_price, coupon_terms, final_price, source_url, and fetched_at."
        ),
    },
    {
        "id": "huawei-health",
        "zh": "华为运动健康",
        "en": "Huawei Health",
        "scope_zh": "本地隐私导出包解析与官方 HMS 只读步数聚合（非医疗诊断）",
        "scope_en": "Local privacy export parser and official HMS read-only daily steps",
        "source_type": "local_or_partner_rest",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://developer.huawei.com/consumer/cn/hms/huawei-healthkit/",
        "portal_zh": "前往华为 Health Kit 开放平台了解官方接口",
        "portal_en": "Open Huawei Health Kit developer portal",
        "symbol": "figure.walk.circle.fill",
        "accent_group": "red",
        "live_mcp": None,
        "upstream_refs": [
            HUAWEI_HEALTH_POLYMERIZE_URL,
        ],
        "kit_files": [
            "一键导入华为运动健康导出包.command",
            "sample-huawei-health.json",
        ],
        "summary_notes": (
            "Mode 1 parses local Huawei Health JSON/CSV/ZIP privacy exports immediately; "
            "Mode 2 calls official HMS Health Kit read-only steps polymerize endpoint. "
            "Aggregates steps by (local_date, device) to prevent multi-device double-counting "
            "and strictly preserves original local timezone."
        ),
    },
    {
        "id": "rail-12306-trips",
        "zh": "12306 我的铁路行程",
        "en": "12306 Personal Trips",
        "scope_zh": "导入 12306 购票/改签/退票通知邮件或连接本机 12306-mcp",
        "scope_en": "Import 12306 ticket emails or connect local 12306-mcp bridge",
        "source_type": "local_import_or_local_mcp",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": True,
        "portal_url": "https://github.com/Joooook/12306-mcp",
        "portal_zh": "查看社区 Joooook/12306-mcp 项目说明",
        "portal_en": "View community Joooook/12306-mcp repository",
        "symbol": "ticket.fill",
        "accent_group": "teal",
        "live_mcp": {
            "kind": "local_mcp_bridge",
            "default_url": "http://127.0.0.1:8080/mcp",
            "read_only": True,
        },
        "upstream_refs": [
            "https://github.com/Joooook/12306-mcp",
        ],
        "kit_files": [
            "一键导入12306通知邮件或启动社区MCP.command",
            "sample-12306-booking.eml",
            "sample-12306-refund.eml",
        ],
        "summary_notes": (
            "Complements anonymous rail-12306. Mode 1 imports 12306 booking/change/refund "
            "notification files with strict refund-precedence chronological merge and PII/order masking; "
            "Mode 2 connects to local/LAN Joooook/12306-mcp."
        ),
    },
    {
        "id": "ctrip-trips",
        "zh": "携程我的行程与确认单",
        "en": "Ctrip Personal Trips",
        "scope_zh": "离线导入携程机票、酒店与火车确认单并按订单合并退改状态",
        "scope_en": "Offline Ctrip flight, hotel and train confirmations with status merge",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://my.ctrip.com",
        "portal_zh": "前往携程查看并导出个人确认单邮件",
        "portal_en": "Open Ctrip to export personal booking confirmations",
        "symbol": "airplane.departure",
        "accent_group": "teal",
        "live_mcp": None,
        "upstream_refs": [
            "https://my.ctrip.com",
        ],
        "kit_files": [
            "一键导入携程确认单.command",
            "sample-ctrip-trips.json",
        ],
        "summary_notes": (
            "Complements ctrip-wendao guide search. Offline parser for user-provided Ctrip "
            "booking confirmations (.eml/.html/.json/.jsonl/.csv or directory) with monotonic "
            "cancellation precedence and order-tail masking."
        ),
    },
]


# ---------------------------------------------------------------------------
# Shared Security, HTTP, MCP, Decoding & Masking Helpers
# ---------------------------------------------------------------------------


def _validate_b2_https_uri(cs, uri, allowed_hosts):
    if not isinstance(uri, str) or not uri.strip() or any(ord(ch) <= 32 for ch in uri):
        raise cs.Failure("destination")
    p = url.urlsplit(uri)
    if (
        p.scheme != "https"
        or p.fragment
        or p.username is not None
        or p.password is not None
        or p.netloc not in allowed_hosts
    ):
        raise cs.Failure("destination")
    return p


def _fetch_b2_https_raw(cs, uri, headers, body=None, method=None, *, allowed_hosts, idempotent=True):
    _validate_b2_https_uri(cs, uri, allowed_hosts)
    expected_id = cs._extract_jsonrpc_id_from_body(body) if hasattr(cs, "_extract_jsonrpc_id_from_body") else None
    ca = Path(cs.__file__).resolve().parents[1] / "Connector/dependencies/certifi/cacert.pem"
    ctx = ssl.create_default_context(cafile=str(ca) if ca.exists() else None)
    opener = urllib.request.build_opener(cs.NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    current_uri = uri
    trailing_slash_hops = 0
    for attempt in range(3):
        req = urllib.request.Request(current_uri, data=body, headers=headers or {}, method=method)
        try:
            with opener.open(req, timeout=20) as response:
                if hasattr(cs, "_read_http_response_bounded"):
                    raw = cs._read_http_response_bounded(
                        response, MAX_HTTP_RESPONSE_BYTES, expected_id=expected_id
                    )
                else:
                    raw = response.read(MAX_HTTP_RESPONSE_BYTES + 1)
                    if len(raw) > MAX_HTTP_RESPONSE_BYTES:
                        raise cs.Failure("size")
                return response.status, cs._pack_headers(response.headers), raw
        except urllib.error.HTTPError as err:
            err_headers = cs._pack_headers(getattr(err, "headers", None))
            if err.code in (301, 307, 308) and trailing_slash_hops < 1 and hasattr(cs, "_same_origin_trailing_slash_redirect"):
                loc = cs._header(err_headers, "Location")
                next_uri = cs._same_origin_trailing_slash_redirect(current_uri, loc)
                if next_uri:
                    _validate_b2_https_uri(cs, next_uri, allowed_hosts)
                    current_uri = next_uri
                    trailing_slash_hops += 1
                    continue
            if idempotent and err.code == 429 and attempt < 2:
                retry_after = cs._parse_retry_after(cs._header(err_headers, "Retry-After"), cap=5.0) if hasattr(cs, "_parse_retry_after") else 1.0
                time.sleep(retry_after if retry_after is not None else (1 + attempt))
                continue
            if idempotent and err.code in (502, 503, 504) and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raw = err.read(MAX_HTTP_RESPONSE_BYTES + 1) if hasattr(err, "read") else b""
            if len(raw) > MAX_HTTP_RESPONSE_BYTES:
                raise cs.Failure("size")
            return err.code, err_headers, raw
        except (TimeoutError, urllib.error.URLError):
            if not idempotent or attempt == 2:
                raise cs.Failure("network") from None
            time.sleep(1 + attempt)
    raise cs.Failure("network")


def _b2_http_json(cs, uri, headers, body=None, method=None, *, allowed_hosts, transport_raw=None):
    _validate_b2_https_uri(cs, uri, allowed_hosts)
    if transport_raw is not None:
        status, resp_headers, raw = transport_raw(uri, headers, body, method)
    else:
        status, resp_headers, raw = _fetch_b2_https_raw(
            cs, uri, headers, body=body, method=method, allowed_hosts=allowed_hosts, idempotent=True
        )
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status >= 400:
        raise cs.Failure("api")
    if len(raw) > MAX_HTTP_RESPONSE_BYTES:
        raise cs.Failure("size")
    raw = cs._maybe_gunzip(raw, resp_headers)
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        raise cs.Failure("format") from None


def _b2_mcp_rpc(
    cs,
    endpoint,
    headers,
    method,
    params=None,
    *,
    session_id=None,
    protocol_version=None,
    transport_raw=None,
    request_id=1,
    allowed_hosts,
    idempotent=True,
):
    _validate_b2_https_uri(cs, endpoint, allowed_hosts)
    is_notification = method.startswith("notifications/")
    req_id = None if is_notification else request_id
    payload = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        payload["id"] = req_id
    if params is not None and not (is_notification and not params):
        p_dict = dict(params)
        if method == "initialize":
            caps = dict(p_dict.get("capabilities") or {})
            caps.pop("sampling", None)
            p_dict["capabilities"] = caps
        payload["params"] = p_dict

    req_headers = dict(headers or {})
    req_headers["Accept"] = "application/json, text/event-stream"
    req_headers["Content-Type"] = "application/json"
    if method != "initialize":
        req_headers["MCP-Protocol-Version"] = protocol_version or cs.MCP_PROTOCOL_VERSION
    if session_id:
        req_headers["Mcp-Session-Id"] = session_id

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if transport_raw is not None:
        status, resp_headers, raw = transport_raw(endpoint, req_headers, body, "POST")
    else:
        status, resp_headers, raw = _fetch_b2_https_raw(
            cs,
            endpoint,
            req_headers,
            body=body,
            method="POST",
            allowed_hosts=allowed_hosts,
            idempotent=(idempotent and method != "tools/call"),
        )
    new_session = cs._header(resp_headers, "Mcp-Session-Id") or session_id

    if is_notification and status in (400, 404, 405, 501):
        return None, new_session
    if status == 404 and session_id and method != "initialize":
        if hasattr(cs, "_MCPSessionExpired"):
            raise cs._MCPSessionExpired("api")
        raise cs.Failure("api")
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status == 400 and method == "initialize" and hasattr(cs, "_MCPVersionError"):
        raise cs._MCPVersionError("api")
    if status >= 400:
        raise cs.Failure("api")
    if len(raw) > MAX_HTTP_RESPONSE_BYTES:
        raise cs.Failure("size")
    if is_notification and (status in (202, 204) or not raw or not raw.strip()):
        return None, new_session
    raw = cs._maybe_gunzip(raw, resp_headers)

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
        if method == "initialize" and ("version" in msg or "protocol" in msg) and hasattr(cs, "_MCPVersionError"):
            raise cs._MCPVersionError("api")
        if (
            code in (-32001, -32002, 401, 403)
            or "unauth" in msg
            or "invalid token" in msg
            or "forbidden" in msg
            or "鉴权失败" in msg
            or "令牌无效" in msg
        ):
            raise cs.Failure("auth")
        if code == 429 or "rate" in msg:
            raise cs.Failure("rate")
        raise cs.Failure("api")
    return frame.get("result"), new_session


def _b2_mcp_initialize(cs, endpoint, headers, *, transport_raw=None, allowed_hosts):
    versions = getattr(cs, "MCP_PROTOCOL_VERSIONS", (cs.MCP_PROTOCOL_VERSION, "2025-03-26", "2024-11-05"))
    last_err = None
    for idx, ver in enumerate(versions):
        init_params = {
            "protocolVersion": ver,
            "capabilities": {},
            "clientInfo": {"name": "Oddot", "version": "1.0.0"},
        }
        try:
            init_res, session_id = _b2_mcp_rpc(
                cs,
                endpoint,
                headers,
                "initialize",
                params=init_params,
                session_id=None,
                transport_raw=transport_raw,
                request_id=1,
                allowed_hosts=allowed_hosts,
            )
            neg_ver = (
                str(init_res.get("protocolVersion") or "").strip()
                if isinstance(init_res, dict)
                else ""
            ) or ver
            _, session_id = _b2_mcp_rpc(
                cs,
                endpoint,
                headers,
                "notifications/initialized",
                params=None,
                session_id=session_id,
                protocol_version=neg_ver,
                transport_raw=transport_raw,
                allowed_hosts=allowed_hosts,
            )
            return init_res, session_id, neg_ver
        except cs.Failure as err:
            last_err = err
            if hasattr(cs, "_MCPVersionError") and isinstance(err, cs._MCPVersionError) and idx < len(versions) - 1:
                continue
            raise
    if last_err is not None:
        raise last_err
    raise cs.Failure("api")


def _decode_bytes_safe(cs, raw):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _read_bytes_safe(cs, path, *, max_bytes=MAX_LOCAL_FILE_BYTES):
    target = Path(path)
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists() or not target.is_file():
        raise cs.Failure("scope")
    if target.stat().st_size > max_bytes:
        raise cs.Failure("size")
    return target.read_bytes()


def _collect_local_files(cs, scope, allowed_exts):
    raw = str(scope or "").strip()
    if not raw:
        raise cs.Failure("scope")
    target = Path(raw).expanduser()
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")
    if target.is_file():
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        return [target]
    if target.is_dir():
        files = []
        for child in sorted(target.iterdir(), key=lambda p: p.name):
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                continue
            if child.is_file() and child.suffix.lower() in allowed_exts:
                files.append(child)
                if len(files) >= MAX_DIR_FILES:
                    break
        if not files:
            raise cs.Failure("empty")
        return files
    raise cs.Failure("scope")


_ANY_URI_SCHEME_RE = re.compile(
    r"^(?:[a-zA-Z][a-zA-Z0-9+.\-]*://|(?:file|ftp|gopher|dict|ldap|sftp|smb|data|javascript):)",
    re.IGNORECASE,
)


def _has_uri_scheme(value):
    return bool(_ANY_URI_SCHEME_RE.match(str(value or "").strip()))


def _looks_like_local_path(scope, allowed_exts):
    raw = str(scope or "").strip()
    if not raw or _has_uri_scheme(raw):
        return False
    p = Path(raw).expanduser()
    if p.suffix.lower() in allowed_exts:
        return True
    if raw.startswith(("/", "~", "./", "../")):
        return True
    try:
        return p.exists() or p.is_symlink()
    except OSError:
        return False


def _sanitize_https_url(raw_url):
    s = str(raw_url or "").strip()
    if not s:
        return ""
    p = url.urlsplit(s)
    if p.scheme.lower() != "https" or not p.hostname or p.username or p.password:
        return ""
    return s


def _format_offset_timedelta(offset):
    if offset is None:
        offset = timedelta(hours=8)
    total_min = int(round(offset.total_seconds() / 60))
    sign = "+" if total_min >= 0 else "-"
    hh, mm = divmod(abs(total_min), 60)
    return f"{sign}{hh:02d}:{mm:02d}"


def _parse_tz_offset(raw_tz, default_hours=8, *, default_tz=None):
    if default_tz is not None and default_tz != "":
        def_tz_obj, def_tz_label = _parse_tz_offset(default_tz, default_hours=default_hours, default_tz=None)
    else:
        def_offset = timedelta(hours=default_hours)
        def_tz_obj = timezone(def_offset)
        def_tz_label = _format_offset_timedelta(def_offset)

    if raw_tz is None or raw_tz == "":
        return def_tz_obj, def_tz_label
    if isinstance(raw_tz, (int, float)) and not isinstance(raw_tz, bool):
        secs = int(raw_tz)
        if abs(secs) <= 24:
            secs *= 3600
        if abs(secs) > 14 * 3600:
            return def_tz_obj, def_tz_label
        offset = timedelta(seconds=secs)
        return timezone(offset), _format_offset_timedelta(offset)
    s = str(raw_tz).strip().upper()
    if s in ("Z", "UTC", "GMT"):
        return timezone.utc, "+00:00"
    m = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])\s*(\d{1,2}):?(\d{2})?", s)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hh = int(m.group(2))
        mm = int(m.group(3) or "0")
        if hh <= 14 and mm < 60:
            offset = timedelta(minutes=sign * (hh * 60 + mm))
            return timezone(offset), _format_offset_timedelta(offset)
    return def_tz_obj, def_tz_label


def _format_tz_label(dt):
    return _format_offset_timedelta(dt.utcoffset())


def _parse_local_datetime(raw_value, raw_tz=None, *, default_tz_hours=8, default_tz=None):
    """Parse datetime strictly preserving original local timezone and local natural day."""
    tz_default, tz_default_label = _parse_tz_offset(raw_tz, default_hours=default_tz_hours, default_tz=default_tz)
    if raw_value is None or isinstance(raw_value, bool):
        return None, "", "", tz_default_label

    if isinstance(raw_value, (int, float)):
        num = float(raw_value)
        if num <= 0 or num != num or num == float("inf"):
            return None, "", "", tz_default_label
        if num >= 10**15:
            sec = num / 1_000_000_000.0
        elif num >= 10**12:
            sec = num / 1_000.0
        else:
            sec = num
        dt = datetime.fromtimestamp(sec, tz=tz_default)
        return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d"), _format_tz_label(dt)

    s = str(raw_value).strip()
    if not s:
        return None, "", "", tz_default_label

    if re.fullmatch(r"\d{9,19}(?:\.\d+)?", s):
        return _parse_local_datetime(
            float(s), raw_tz=raw_tz, default_tz_hours=default_tz_hours, default_tz=default_tz
        )

    m = re.fullmatch(
        r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?",
        s,
    )
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = int(m.group(4) or "0")
        mi = int(m.group(5) or "0")
        ss = int(m.group(6) or "0")
        tz_part = m.group(7)
        if tz_part:
            tz_obj, _ = _parse_tz_offset(tz_part, default_hours=default_tz_hours, default_tz=default_tz)
        else:
            tz_obj = tz_default
        try:
            dt = datetime(y, mo, d, hh, mi, ss, tzinfo=tz_obj)
            return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d"), _format_tz_label(dt)
        except ValueError:
            return None, "", "", tz_default_label

    norm = s.replace("Z", "+00:00")
    norm = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", norm)
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        try:
            dt = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None, "", "", tz_default_label
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz_default)
    return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d"), _format_tz_label(dt)


_CN_ID_RE = re.compile(
    r"(?<!\d)([1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?!\d)"
)
_CN_ID_LABELED_RE = re.compile(
    r"((?:身份证号?|证件号?|证件号码|护照号?|Passport\s*(?:No\.?|ID)?|ID\s*No\.?)\s*[:：]?\s*)([A-Za-z0-9]{8,18})",
    re.IGNORECASE,
)
_CN_PHONE_RE = re.compile(r"(?<!\d)((?:\+?86[\s\-]?)?)(1[3-9]\d)\d{4}(\d{4})(?!\d)")
_RAIL_ORDER_RE = re.compile(
    r"(?<![A-Za-z0-9])(E[A-Za-z]?\d{6,13}|E\d[A-Za-z0-9]{5,13})(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_SECRET_CODE_LABELED_RE = re.compile(
    r"((?:取票码|取票号|入住确认码|核销码|验证码|入住码|确认码|"
    r"pickup\s*code|check-?in\s*code|verification\s*code|confirmation\s*code|pin\s*code)\s*[:：#]?\s*)"
    r"([A-Za-z0-9\-]{4,20})",
    re.IGNORECASE,
)


def _mask_cn_id(raw_id):
    s = str(raw_id or "").strip()
    if len(s) >= 12:
        return s[:4] + "*" * (len(s) - 8) + s[-4:]
    if len(s) >= 7:
        return s[:2] + "*" * (len(s) - 4) + s[-2:]
    return "****"


def _mask_rail_order(order_no):
    s = str(order_no or "").strip().upper()
    if not s:
        return ""
    if len(s) <= 5:
        return s[0] + "****"
    return f"{s[0]}****{s[-4:]}"


def _mask_order_tail(order_no):
    s = str(order_no or "").strip()
    if not s:
        return ""
    if len(s) <= 4:
        return "****"
    return "****" + s[-4:]


def _mask_sensitive_text(text, *, mask_rail_orders=False, extra_secrets=(), mask_codes=False):
    out = str(text or "")
    for secret in extra_secrets:
        s = str(secret or "").strip()
        if len(s) >= 6:
            replacement = _mask_rail_order(s) if (mask_rail_orders and s.upper().startswith("E")) else _mask_order_tail(s)
            out = re.sub(re.escape(s), replacement, out, flags=re.IGNORECASE)
    out = _CN_ID_RE.sub(lambda m: _mask_cn_id(m.group(1)), out)
    out = _CN_ID_LABELED_RE.sub(lambda m: m.group(1) + _mask_cn_id(m.group(2)), out)
    out = _CN_PHONE_RE.sub(r"\1\2****\3", out)
    if mask_codes:
        out = _SECRET_CODE_LABELED_RE.sub(r"\1****", out)
    if mask_rail_orders:
        out = _RAIL_ORDER_RE.sub(lambda m: _mask_rail_order(m.group(1)), out)
    return out


def _extract_ofd_or_xml_text_b2(cs, ext, raw_bytes):
    """Extract structured travel/invoice text from .ofd (3-layer GB/T 33190) or .xml safely."""
    ext_low = str(ext or "").lower()
    if ext_low == ".ofd":
        if len(raw_bytes) > MAX_LOCAL_FILE_BYTES:
            raise cs.Failure("size")
        parts = []
        # Layer 1-3 via core _extract_ofd_invoice if available (which checks XXE + zlib + 3 layers)
        if hasattr(cs, "_extract_ofd_invoice"):
            try:
                inv = cs._extract_ofd_invoice(raw_bytes)
                if isinstance(inv, dict):
                    for k, v in inv.items():
                        if v:
                            parts.append(f"{k}: {v}")
            except cs.Failure as err:
                if err.code in ("size", "format"):
                    raise
            except Exception:
                pass
        # Also extract raw text/tags from Attachs/*.xml, OFD.xml CustomData, and visual TextCode lines
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ZIP_MEMBERS:
                    raise cs.Failure("size")
                total_read = 0
                xml_attach = []
                ofd_meta = []
                page_xmls = []
                for info in infos:
                    if info.is_dir():
                        continue
                    if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                        raise cs.Failure("size")
                    name_norm = info.filename.replace("\\", "/")
                    segs = [s for s in name_norm.split("/") if s]
                    if name_norm.startswith("/") or ".." in segs:
                        raise cs.Failure("format")
                    low = name_norm.lower()
                    if not low.endswith(".xml"):
                        continue
                    rem = MAX_LOCAL_FILE_BYTES - total_read
                    if rem <= 0:
                        raise cs.Failure("size")
                    with zf.open(info, "r") as fp:
                        data = fp.read(rem + 1)
                    total_read += len(data)
                    if total_read > MAX_LOCAL_FILE_BYTES:
                        raise cs.Failure("size")
                    if "/attachs/" in low or low.startswith("attachs/") or "original_invoice" in low or "e_ticket" in low or "eticket" in low:
                        xml_attach.append(data)
                    elif low.endswith("ofd.xml"):
                        ofd_meta.append(data)
                    else:
                        page_xmls.append(data)

                def _parse_xml_bytes_b2(xbytes):
                    if hasattr(cs, "_decode_xml_text_safe"):
                        xstr = cs._decode_xml_text_safe(xbytes, allow_doctype=False)
                    else:
                        if hasattr(cs, "_reject_unsafe_xml"):
                            cs._reject_unsafe_xml(xbytes, allow_doctype=False)
                        xstr = _decode_bytes_safe(cs, xbytes)
                    return ET.fromstring(xstr)

                # Layer 1: Doc_*/Attachs/*.xml
                for xbytes in xml_attach:
                    try:
                        root = _parse_xml_bytes_b2(xbytes)
                    except ET.ParseError:
                        continue
                    parts.extend(_extract_travel_xml_lines(root))
                # Layer 2: OFD.xml <CustomData>
                for xbytes in ofd_meta:
                    try:
                        root = _parse_xml_bytes_b2(xbytes)
                    except ET.ParseError:
                        continue
                    for elem in root.iter():
                        tag = elem.tag.rsplit("}", 1)[-1]
                        if tag == "CustomData":
                            cname = str(elem.attrib.get("Name") or "").strip()
                            val = "".join(elem.itertext()).strip()
                            if cname and val:
                                parts.append(f"{cname}: {val}")
                # Layer 3: visual (Y, X) coordinate-sorted <ofd:TextCode> lines
                for xbytes in page_xmls:
                    try:
                        root = _parse_xml_bytes_b2(xbytes)
                    except ET.ParseError:
                        continue
                    spans = []
                    for elem in root.iter():
                        tag = elem.tag.rsplit("}", 1)[-1]
                        if tag == "TextCode":
                            txt = "".join(elem.itertext()).strip()
                            if not txt:
                                continue
                            try:
                                y = float(elem.attrib.get("Y", "0"))
                            except ValueError:
                                y = 0.0
                            try:
                                x = float(elem.attrib.get("X", "0"))
                            except ValueError:
                                x = 0.0
                            spans.append((round(y, 1), round(x, 1), txt))
                    if spans:
                        spans.sort(key=lambda t: (t[0], t[1]))
                        cur_y = None
                        cur_line = []
                        for y, _, txt in spans:
                            if cur_y is None or abs(y - cur_y) <= 1.8:
                                cur_line.append(txt)
                                if cur_y is None:
                                    cur_y = y
                            else:
                                parts.append(" ".join(cur_line))
                                cur_line = [txt]
                                cur_y = y
                        if cur_line:
                            parts.append(" ".join(cur_line))
        except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, RuntimeError, EOFError):
            raise cs.Failure("format") from None
        return "\n".join(p for p in parts if p).strip()

    if ext_low == ".xml":
        if hasattr(cs, "_decode_xml_text_safe"):
            xstr = cs._decode_xml_text_safe(raw_bytes, allow_doctype=False)
        else:
            if hasattr(cs, "_reject_unsafe_xml"):
                cs._reject_unsafe_xml(raw_bytes, allow_doctype=False)
            xstr = _decode_bytes_safe(cs, raw_bytes)
        try:
            root = ET.fromstring(xstr)
        except ET.ParseError:
            raise cs.Failure("format") from None
        lines = _extract_travel_xml_lines(root)
        return "\n".join(lines).strip()
    return ""


def _extract_travel_xml_lines(root):
    """Extract normalized SAT/CAAC aviation & 12306 railway XML tags into parseable lines."""
    tag_map = {}
    flight_segments = []
    lines = []
    # Collect segment-level aviation nodes if multiple flights exist
    for elem in root.iter():
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag.lower() in ("flightsegment", "flight", "segment", "itinerary", "leg", "flightinfo"):
            seg = {}
            for child in elem.iter():
                ctag = child.tag.rsplit("}", 1)[-1]
                val = (child.text or "").strip()
                if val and ctag not in seg:
                    seg[ctag] = val
            if any(k in seg for k in ("FltNo", "FlightNo", "FlightNumber", "TrainNo", "TrainNumber")):
                flight_segments.append(seg)
        val = (elem.text or "").strip()
        if val and tag not in tag_map:
            tag_map[tag] = val

    # Order / ticket numbers
    order_no = (
        tag_map.get("OrderNo")
        or tag_map.get("OrderNumber")
        or tag_map.get("OrderId")
        or tag_map.get("ETicketNo")
        or tag_map.get("ElctrnTktNo")
        or tag_map.get("InvoiceNumber")
        or tag_map.get("Fphm")
        or ""
    )
    if order_no:
        lines.append(f"订单号：{order_no}")

    # Multi-segment aviation/railway blocks
    if flight_segments:
        for seg in flight_segments:
            fno = seg.get("FltNo") or seg.get("FlightNo") or seg.get("FlightNumber") or ""
            tno = seg.get("TrainNo") or seg.get("TrainNumber") or ""
            dep = seg.get("DptAirport") or seg.get("DepartureAirport") or seg.get("DepartureStation") or seg.get("FromStation") or ""
            arr = seg.get("ArrAirport") or seg.get("ArrivalAirport") or seg.get("ArrivalStation") or seg.get("ToStation") or ""
            dt = seg.get("FlightDate") or seg.get("DepartureTime") or seg.get("DptTime") or ""
            if seg.get("FlightDate") and seg.get("DepartureTime") and ":" in seg.get("DepartureTime") and len(seg.get("DepartureTime")) <= 8:
                dt = f"{seg['FlightDate']} {seg['DepartureTime']}"
            if fno:
                lines.append(f"航班：{fno} {dep} → {arr} 起飞时间：{dt}".strip())
            elif tno:
                lines.append(f"车次：{tno} {dep}站 → {arr}站 {dt}".strip())
    else:
        fno = tag_map.get("FltNo") or tag_map.get("FlightNo") or tag_map.get("FlightNumber") or ""
        tno = tag_map.get("TrainNo") or tag_map.get("TrainNumber") or tag_map.get("CC") or ""
        dep = (
            tag_map.get("DptAirport")
            or tag_map.get("DepartureAirport")
            or tag_map.get("DepartureStation")
            or tag_map.get("FromStation")
            or tag_map.get("FZZ")
            or ""
        )
        arr = (
            tag_map.get("ArrAirport")
            or tag_map.get("ArrivalAirport")
            or tag_map.get("ArrivalStation")
            or tag_map.get("ToStation")
            or tag_map.get("DZZ")
            or ""
        )
        dt = (
            tag_map.get("DepartureTime")
            or tag_map.get("DptTime")
            or tag_map.get("RideDate")
            or tag_map.get("FlightDate")
            or tag_map.get("KCSJ")
            or ""
        )
        if tag_map.get("FlightDate") and tag_map.get("DepartureTime") and ":" in tag_map.get("DepartureTime") and len(tag_map.get("DepartureTime")) <= 8:
            dt = f"{tag_map['FlightDate']} {tag_map['DepartureTime']}"
        if fno:
            lines.append(f"航班：{fno} {dep} → {arr} 起飞时间：{dt}".strip())
        if tno:
            seat_cls = tag_map.get("SeatClass") or tag_map.get("XB") or ""
            carriage = tag_map.get("Carriage") or tag_map.get("CX") or ""
            seat = tag_map.get("Seat") or tag_map.get("ZWH") or ""
            lines.append(f"车次：{tno} {dep}站 → {arr}站 {dt} {seat_cls} {carriage} {seat}".strip())

    amt = (
        tag_map.get("TotalTaxIncludedAmount")
        or tag_map.get("TaxInclusiveTotalAmount")
        or tag_map.get("TotalAmount")
        or tag_map.get("Fare")
        or tag_map.get("PJ")
        or ""
    )
    if amt:
        lines.append(f"金额：{amt}")
    ind = tag_map.get("DomesticInternationalIndicator") or ""
    if ind:
        lines.append(f"航线标识：{ind}")
    # Include remaining leaf text lines for generic XML fallbacks
    if not lines:
        for elem in root.iter():
            t = (elem.text or "").strip()
            if t:
                lines.append(t)
    return lines


def _parse_eml_bytes(cs, raw_bytes, *, fallback_ts_ms=None):
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_bytes)
    subject = str(msg.get("Subject") or "").strip()
    sender = str(msg.get("From") or "").strip()
    raw_date = str(msg.get("Date") or "").strip()
    dt, iso_ts, _, _ = _parse_local_datetime(raw_date, default_tz_hours=8)
    ts_ms = int(dt.timestamp() * 1000) if dt is not None else fallback_ts_ms

    plain_parts = []
    html_parts = []
    attachments = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disp = str(part.get_content_disposition() or "").lower()
            fname = str(part.get_filename() or "").strip()
            fext = Path(fname).suffix.lower() if fname else ""
            ctype = (part.get_content_type() or "").lower()

            if disp == "attachment" or (fname and fext in _SAFE_EML_ATTACHMENT_EXTS and ctype not in ("text/plain", "text/html")):
                if fext in _SAFE_EML_ATTACHMENT_EXTS and len(attachments) < MAX_EML_ATTACHMENTS:
                    payload = part.get_payload(decode=True)
                    if payload is not None and 0 < len(payload) <= MAX_EML_ATTACHMENT_BYTES:
                        attachments.append((fname, fext, payload))
                continue
            if ctype not in ("text/plain", "text/html"):
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset()
            decoded = None
            if charset:
                try:
                    decoded = payload.decode(charset, errors="strict")
                except (LookupError, UnicodeDecodeError):
                    decoded = None
            if decoded is None:
                decoded = _decode_bytes_safe(cs, payload)
            if ctype == "text/plain":
                plain_parts.append(decoded)
            else:
                html_parts.append(cs._html_to_text(decoded))
    else:
        payload = msg.get_payload(decode=True)
        if payload is not None:
            charset = msg.get_content_charset()
            decoded = None
            if charset:
                try:
                    decoded = payload.decode(charset, errors="strict")
                except (LookupError, UnicodeDecodeError):
                    decoded = None
            if decoded is None:
                decoded = _decode_bytes_safe(cs, payload)
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(cs._html_to_text(decoded))
            else:
                plain_parts.append(decoded)

    body = "\n".join(p.strip() for p in (plain_parts or html_parts) if p and p.strip()).strip()
    return {
        "subject": subject,
        "sender": sender,
        "date_iso": iso_ts,
        "ts_ms": ts_ms,
        "body": body,
        "attachments": attachments,
    }


# ---------------------------------------------------------------------------
# Adapter 1: smzdm (Official Partner Haina MCP/REST + Local Watchlist Import)
# ---------------------------------------------------------------------------


def _format_price_value(val):
    if val is None or isinstance(val, bool):
        return ""
    if isinstance(val, (int, float)):
        fval = float(val)
        if fval != fval or fval == float("inf") or fval == float("-inf"):
            return ""
        return f"¥{int(fval)}" if fval.is_integer() else f"¥{fval:.2f}"
    s = str(val).strip()
    if not s:
        return ""
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        fval = float(s)
        return f"¥{int(fval)}" if fval.is_integer() else f"¥{fval:.2f}"
    return s


def _normalize_smzdm_item(raw, default_fetched_at):
    if not isinstance(raw, dict):
        return None
    title = str(
        raw.get("title")
        or raw.get("article_title")
        or raw.get("goods_name")
        or raw.get("name")
        or raw.get("商品名称")
        or raw.get("标题")
        or ""
    ).strip()
    if not title:
        return None

    page_price = _format_price_value(
        raw.get("page_price")
        if raw.get("page_price") not in (None, "")
        else (
            raw.get("original_price")
            if raw.get("original_price") not in (None, "")
            else (
                raw.get("list_price")
                if raw.get("list_price") not in (None, "")
                else (raw.get("页面价") or raw.get("页面标价") or raw.get("原价"))
            )
        )
    )
    coupon_terms = str(
        raw.get("coupon_terms")
        or raw.get("coupon")
        or raw.get("discount_terms")
        or raw.get("discount")
        or raw.get("promo")
        or raw.get("优惠券")
        or raw.get("满减条件")
        or raw.get("优惠条件")
        or ""
    ).strip()
    final_price = _format_price_value(
        raw.get("final_price")
        if raw.get("final_price") not in (None, "")
        else (
            raw.get("deal_price")
            if raw.get("deal_price") not in (None, "")
            else (
                raw.get("actual_price")
                if raw.get("actual_price") not in (None, "")
                else (
                    raw.get("article_price")
                    or raw.get("price")
                    or raw.get("到手价")
                    or raw.get("预估到手价")
                    or raw.get("实付价")
                )
            )
        )
    )
    source_url = _sanitize_https_url(
        raw.get("source_url")
        or raw.get("article_url")
        or raw.get("url")
        or raw.get("link")
        or raw.get("来源链接")
        or raw.get("链接")
        or ""
    )
    fetched_raw = (
        raw.get("fetched_at")
        or raw.get("captured_at")
        or raw.get("updated_at")
        or raw.get("timestamp")
        or raw.get("抓取时间")
        or default_fetched_at
    )
    _, fetched_iso, _, _ = _parse_local_datetime(fetched_raw, default_tz_hours=8)
    fetched_at = fetched_iso or default_fetched_at
    mall = str(raw.get("mall") or raw.get("merchant") or raw.get("platform") or raw.get("商城") or "").strip()
    target_price = _format_price_value(raw.get("target_price") or raw.get("期望价") or "")
    item_id = str(raw.get("id") or raw.get("article_id") or raw.get("sku_id") or "").strip()
    if not item_id:
        item_id = hashlib.sha256(f"{title}|{source_url}|{final_price}".encode("utf-8")).hexdigest()[:12]

    return {
        "id": item_id,
        "title": title,
        "mall": mall,
        "page_price": page_price,
        "coupon_terms": coupon_terms,
        "final_price": final_price,
        "target_price": target_price,
        "source_url": source_url,
        "fetched_at": fetched_at,
    }


def _smzdm_item_to_entry(cs, item):
    lines = [f"商品：{item['title']}"]
    if item["mall"]:
        lines.append(f"商城：{item['mall']}")
    lines.append(f"页面标价：{item['page_price'] or '未标注'}")
    lines.append(f"优惠券/折扣条件：{item['coupon_terms'] or '无单独券/满减标注'}")
    lines.append(f"预估到手价：{item['final_price'] or '未标注'}")
    if item["target_price"]:
        lines.append(f"个人期望价：{item['target_price']}")
    lines.append(f"来源链接：{item['source_url'] or '未提供（仅接受 HTTPS 链接）'}")
    lines.append(f"抓取时间：{item['fetched_at']}")
    badge = f" · 到手 {item['final_price']}" if item["final_price"] else ""
    return cs.entry(
        f"smzdm:item:{item['id']}",
        item["fetched_at"],
        f"好价追踪 · {item['title']}{badge}",
        "\n".join(lines),
        mine=1,
    )


def _extract_smzdm_items_from_payload(payload, default_fetched_at):
    parsed = payload
    if isinstance(payload, dict) and isinstance(payload.get("content"), list):
        texts = [
            b.get("text", "").strip()
            for b in payload["content"]
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
        ]
        joined = "\n".join(t for t in texts if t).strip()
        if joined:
            try:
                parsed = json.loads(joined)
            except ValueError:
                parsed = None
    candidates = []
    if isinstance(parsed, list):
        candidates = parsed
    elif isinstance(parsed, dict):
        for key in ("items", "deals", "goods", "results", "list", "rows", "data", "watchlist", "records"):
            val = parsed.get(key)
            if isinstance(val, list):
                candidates = val
                break
            if isinstance(val, dict):
                for subk in ("items", "deals", "goods", "list", "rows", "records"):
                    if isinstance(val.get(subk), list):
                        candidates = val[subk]
                        break
                if candidates:
                    break
        if not candidates:
            candidates = [parsed]
    items = []
    seen = set()
    for raw in candidates[:200]:
        norm = _normalize_smzdm_item(raw, default_fetched_at)
        if not norm:
            continue
        dedup_key = (norm["title"], norm["source_url"], norm["final_price"], norm["page_price"])
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        items.append(norm)
    return items


def _smzdm_search_tool_row(cs):
    return cs._make_tool_row(
        "smzdm_search",
        "通过什么值得买海纳开放平台只读检索好价商品，并分开返回页面标价、优惠券条件、预估到手价与来源链接",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "商品关键词，如 降噪耳机 / 固态硬盘"},
            },
            "required": ["query"],
        },
        risk="read",
    )


_SMZDM_TOOL_PRIORITY = {
    "discount_search": 0,
    "product_search_pro": 1,
    "universal_content_search": 2,
    "product_basic_search": 3,
}


def _smzdm_pick_search_tool(cs, tools):
    candidates = []
    for idx, t in enumerate(tools):
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "").strip()
        if not name:
            continue
        if cs._mcp_tool_risk(t) != "read":
            continue
        low = name.lower()
        # Explicitly exclude image_search (requires image URL/base64, not text keywords)
        if "image" in low or "img_search" in low or "pic_search" in low:
            continue
        if low in _SMZDM_TOOL_PRIORITY:
            candidates.append((_SMZDM_TOOL_PRIORITY[low], idx, t))
        elif "discount" in low and "search" in low:
            candidates.append((0, idx, t))
        elif "product_search_pro" in low:
            candidates.append((1, idx, t))
        elif "universal_content_search" in low:
            candidates.append((2, idx, t))
        elif "product_basic_search" in low:
            candidates.append((3, idx, t))
        elif "search" in low:
            candidates.append((4, idx, t))
        elif "query" in low or "deal" in low or "price" in low or "goods" in low:
            candidates.append((5, idx, t))
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[0][2] if candidates else None


def _smzdm_mcp_handshake(cs, endpoint, headers, *, transport_raw=None):
    _, session_id, neg_ver = _b2_mcp_initialize(
        cs,
        endpoint,
        headers,
        transport_raw=transport_raw,
        allowed_hosts=SMZDM_HOSTS,
    )
    tools = []
    cursor = None
    reinit_done = False
    page_idx = 0
    while page_idx < 5:
        params = {"cursor": cursor} if cursor else {}
        try:
            res, session_id = _b2_mcp_rpc(
                cs,
                endpoint,
                headers,
                "tools/list",
                params=params,
                session_id=session_id,
                protocol_version=neg_ver,
                transport_raw=transport_raw,
                request_id=2 + page_idx,
                allowed_hosts=SMZDM_HOSTS,
            )
        except cs.Failure as err:
            if hasattr(cs, "_MCPSessionExpired") and isinstance(err, cs._MCPSessionExpired) and not reinit_done:
                reinit_done = True
                _, session_id, neg_ver = _b2_mcp_initialize(
                    cs,
                    endpoint,
                    headers,
                    transport_raw=transport_raw,
                    allowed_hosts=SMZDM_HOSTS,
                )
                continue
            raise
        if not isinstance(res, dict) or not isinstance(res.get("tools"), list):
            raise cs.Failure("format")
        tools.extend(res["tools"])
        cursor = res.get("nextCursor")
        page_idx += 1
        if not cursor:
            break

    mcp_tools = []
    seen_names = set()
    for t in tools:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "").strip()
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        desc = str(t.get("description") or "").strip()[:4000]
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        schema_json, digest = cs._mcp_tool_digest(name, desc, schema)
        risk = cs._mcp_tool_risk(t)
        mcp_tools.append((name, desc, schema_json, digest, risk))
    return tools, mcp_tools, session_id, neg_ver


def smzdm_search(cs, token, query, *, transport_raw=None, endpoint=None):
    bare = cs._strip_bearer(token)
    q = str(query or "").strip()
    if not q:
        raise cs.Failure("format")

    target_url = str(endpoint or SMZDM_MCP_URL).strip()
    parsed_url = _validate_b2_https_uri(cs, target_url, SMZDM_HOSTS)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if parsed_url.netloc == "openapi.zhidemai.com":
        headers = {
            "x-api-key": bare,
            "Authorization": "Bearer " + bare,
            "Accept": "application/json",
        }
        query_sep = "&" if parsed_url.query else "?"
        req_uri = f"{target_url}{query_sep}{url.urlencode({'keyword': q, 'limit': 20})}"
        data = _b2_http_json(
            cs, req_uri, headers, method="GET", allowed_hosts=SMZDM_HOSTS, transport_raw=transport_raw
        )
        items = _extract_smzdm_items_from_payload(data, now_iso)
        source_mode = "haina-rest"
    else:
        headers = {
            "x-api-key": bare,
            "Accept": "application/json",
        }
        raw_tools, _, session_id, neg_ver = _smzdm_mcp_handshake(
            cs, target_url, headers, transport_raw=transport_raw
        )
        search_tool = _smzdm_pick_search_tool(cs, raw_tools)
        if not search_tool:
            raise cs.Failure("api")
        tname = str(search_tool["name"]).strip()
        schema = search_tool.get("inputSchema") if isinstance(search_tool.get("inputSchema"), dict) else {}
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        args = {}
        for qkey in ("keyword", "query", "q", "search"):
            if qkey in props:
                args[qkey] = q
                break
        if not args:
            args = {"query": q}
        try:
            call_res, _ = _b2_mcp_rpc(
                cs,
                target_url,
                headers,
                "tools/call",
                params={"name": tname, "arguments": args},
                session_id=session_id,
                protocol_version=neg_ver,
                transport_raw=transport_raw,
                request_id=10,
                allowed_hosts=SMZDM_HOSTS,
            )
        except cs.Failure as err:
            if hasattr(cs, "_MCPSessionExpired") and isinstance(err, cs._MCPSessionExpired):
                _, session_id, neg_ver = _b2_mcp_initialize(
                    cs, target_url, headers, transport_raw=transport_raw, allowed_hosts=SMZDM_HOSTS
                )
                call_res, _ = _b2_mcp_rpc(
                    cs,
                    target_url,
                    headers,
                    "tools/call",
                    params={"name": tname, "arguments": args},
                    session_id=session_id,
                    protocol_version=neg_ver,
                    transport_raw=transport_raw,
                    request_id=11,
                    allowed_hosts=SMZDM_HOSTS,
                )
            else:
                raise
        if isinstance(call_res, dict) and call_res.get("isError"):
            raise cs.Failure("api")
        items = _extract_smzdm_items_from_payload(call_res, now_iso)
        source_mode = "haina-mcp"

    summary_lines = []
    for it in items[:20]:
        summary_lines.append(
            f"- {it['title']} | 页面价: {it['page_price'] or '未标注'} | "
            f"优惠条件: {it['coupon_terms'] or '无'} | 到手价: {it['final_price'] or '未标注'} | "
            f"链接: {it['source_url'] or '无'} | 抓取: {it['fetched_at']}"
        )
    return {
        "ok": True,
        "source": source_mode,
        "query": q,
        "fetched_at": now_iso,
        "items": items[:50],
        "summary": "\n".join(summary_lines),
    }


def smzdm_sync(cs, token="", scope="", *, transport_raw=None):
    raw_scope = str(scope or "").strip()
    raw_token = str(token or "").strip()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # Mode 1: Local Personal Watchlist JSON/JSONL/CSV Import
    if raw_scope and _looks_like_local_path(raw_scope, (".json", ".jsonl", ".ndjson", ".csv")):
        files = _collect_local_files(cs, raw_scope, (".json", ".jsonl", ".ndjson", ".csv"))
        items = []
        seen = set()
        for fpath in files:
            if fpath.suffix.lower() == ".json":
                text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
                try:
                    parsed_obj = json.loads(text)
                except ValueError:
                    raise cs.Failure("format") from None
                batch_items = _extract_smzdm_items_from_payload(parsed_obj, now_iso)
                for norm in batch_items[:500]:
                    dedup_key = (norm["title"], norm["source_url"], norm["final_price"], norm["page_price"])
                    if dedup_key in seen:
                        continue
                    seen.add(dedup_key)
                    items.append(norm)
            else:
                raw_records = cs._load_records_file(fpath, max_bytes=MAX_LOCAL_FILE_BYTES)
                for rec in raw_records[:500]:
                    norm = _normalize_smzdm_item(rec, now_iso)
                    if not norm:
                        continue
                    dedup_key = (norm["title"], norm["source_url"], norm["final_price"], norm["page_price"])
                    if dedup_key in seen:
                        continue
                    seen.add(dedup_key)
                    items.append(norm)
        if not items:
            raise cs.Failure("empty")

        rows = [
            cs.entry(
                "smzdm:watchlist:summary",
                now_iso,
                f"什么值得买 · 本地关注好价清单（{len(items)} 件商品）",
                "\n".join(
                    [
                        "模式：本地个人关注好价清单离线导入（JSON/CSV）",
                        f"商品总数：{len(items)} 条",
                        "价格规范：严格分列页面标价、优惠券/满减条件、预估到手价、来源链接与抓取时间。",
                    ]
                ),
                mine=1,
            )
        ]
        for it in items[:500]:
            rows.append(_smzdm_item_to_entry(cs, it))

        mcp_tools = None
        if raw_token:
            cs._strip_bearer(raw_token)
            mcp_tools = [_smzdm_search_tool_row(cs)]
        return rows, mcp_tools

    # Reject arbitrary non-http(s) URI schemes (file://, ftp://, gopher://, etc.)
    if raw_scope and _has_uri_scheme(raw_scope) and not raw_scope.lower().startswith(("http://", "https://")):
        raise cs.Failure("destination")

    # Mode 2: Official Partner Haina Open Platform (MCP or REST)
    if not raw_token:
        raise cs.Failure("auth")
    bare = cs._strip_bearer(raw_token)
    headers = {"x-api-key": bare, "Accept": "application/json"}

    endpoint = SMZDM_MCP_URL
    query_kw = ""
    use_rest = False
    if raw_scope.lower().startswith(("http://", "https://")):
        parsed = _validate_b2_https_uri(cs, raw_scope, SMZDM_HOSTS)
        endpoint = raw_scope
        use_rest = parsed.netloc == "openapi.zhidemai.com"
    elif raw_scope.lower().startswith("rest:"):
        use_rest = True
        endpoint = SMZDM_REST_URL
        query_kw = raw_scope[5:].strip()
        if _has_uri_scheme(query_kw):
            raise cs.Failure("destination")
    elif raw_scope:
        query_kw = raw_scope

    if use_rest:
        tool = _smzdm_search_tool_row(cs)
        rows = []
        if query_kw:
            res = smzdm_search(cs, bare, query_kw, transport_raw=transport_raw, endpoint=endpoint)
            for it in res["items"]:
                rows.append(_smzdm_item_to_entry(cs, it))
        summary_lines = [
            f"服务：什么值得买海纳开放平台 ({url.urlsplit(endpoint).netloc})",
            "协议：官方合作 HTTPS REST 只读检索",
            f"可用只读工具：smzdm_search [read] (sha256:{tool[3][:12]})",
            "价格规范：严格分列页面标价、优惠券/折扣条件、预估到手价、来源链接与抓取时间。",
        ]
        rows.insert(
            0,
            cs.entry(
                "smzdm:catalog",
                now_iso,
                f"什么值得买海纳 · REST 检索已就绪（{len(rows)} 条初始好价）",
                "\n".join(summary_lines),
            ),
        )
        return rows, [tool]

    raw_tools, mcp_tools, session_id, neg_ver = _smzdm_mcp_handshake(
        cs, endpoint, headers, transport_raw=transport_raw
    )
    host = url.urlsplit(endpoint).netloc
    summary_lines = [
        f"服务：什么值得买海纳开放平台 ({host})",
        f"协议：Streamable HTTP MCP ({neg_ver})",
        f"已发现官方工具：{len(mcp_tools)} 个",
        "价格规范：分列页面标价、优惠券/折扣条件、预估到手价、来源链接与抓取时间。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:40]:
        short_desc = desc.splitlines()[0][:100] if desc else ""
        summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    rows = [
        cs.entry(
            "smzdm:catalog",
            now_iso,
            f"什么值得买海纳 · 已连接（{len(mcp_tools)} 个官方工具）",
            "\n".join(summary_lines),
        )
    ]

    if query_kw:
        search_tool = _smzdm_pick_search_tool(cs, raw_tools)
        if search_tool:
            tname = str(search_tool["name"]).strip()
            schema = search_tool.get("inputSchema") if isinstance(search_tool.get("inputSchema"), dict) else {}
            props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
            args = {}
            for qkey in ("keyword", "query", "q", "search"):
                if qkey in props:
                    args[qkey] = query_kw
                    break
            if not args:
                args = {"query": query_kw}
            call_res, _ = _b2_mcp_rpc(
                cs,
                endpoint,
                headers,
                "tools/call",
                params={"name": tname, "arguments": args},
                session_id=session_id,
                protocol_version=neg_ver,
                transport_raw=transport_raw,
                request_id=10,
                allowed_hosts=SMZDM_HOSTS,
            )
            for it in _extract_smzdm_items_from_payload(call_res, now_iso):
                rows.append(_smzdm_item_to_entry(cs, it))

    return rows, mcp_tools


# ---------------------------------------------------------------------------
# Adapter 2: huawei-health (Local Privacy Export JSON/CSV/ZIP + HMS REST)
# ---------------------------------------------------------------------------

_HUAWEI_NON_MEDICAL_NOTICE = (
    "隐私与非医疗诊断声明：数据严格私密留存本机，仅供个人运动与作息趋势整理参考，"
    "不构成任何医疗诊断、用药指导或治疗建议；如有身体异常请咨询专业医生。"
)


def _humanize_huawei_device(raw_device):
    s = str(raw_device or "").strip()
    if not s:
        return "华为运动健康默认设备"
    if ":" in s and "com.huawei" in s.lower():
        parts = [p for p in s.split(":") if p and not p.lower().startswith("com.huawei")]
        if parts:
            return parts[-1][:64]
    return s[:64]


_HUAWEI_SPORT_TYPE_MAP = {
    257: "户外步行",
    258: "户外跑步",
    259: "户外骑行",
    260: "登山",
    261: "越野跑",
    262: "泳池游泳",
    263: "开放水域游泳",
    264: "室内跑步",
    265: "室内单车",
    266: "椭圆机",
    267: "划船机",
    271: "高强度间歇训练",
    273: "自由训练",
    274: "力量训练",
    279: "徒步",
    280: "铁人三项",
    281: "室内步行",
    282: "跳绳",
    283: "瑜伽",
}


def _map_huawei_sport_type(raw_val):
    if raw_val is None or isinstance(raw_val, bool):
        return ""
    if isinstance(raw_val, (int, float)):
        code = int(raw_val)
        return _HUAWEI_SPORT_TYPE_MAP.get(code, f"运动({code})")
    s = str(raw_val).strip()
    if s.isdigit():
        code = int(s)
        return _HUAWEI_SPORT_TYPE_MAP.get(code, f"运动({code})")
    return s


def _strip_huawei_lbs(val):
    """Strip Huawei Health Privacy Center tp=lbs GPS track payloads."""
    if isinstance(val, list):
        cleaned = []
        for elem in val:
            if isinstance(elem, dict) and str(elem.get("tp") or elem.get("type") or "").strip().lower() == "lbs":
                continue
            cleaned.append(_strip_huawei_lbs(elem))
        return cleaned
    if isinstance(val, dict):
        if str(val.get("tp") or val.get("type") or "").strip().lower() == "lbs":
            return {}
        out = {}
        for k, v in val.items():
            kl = str(k).lower()
            if kl in ("lbs", "gps", "location", "track", "lat", "lon", "lng", "latitude", "longitude", "coordinates"):
                continue
            out[k] = _strip_huawei_lbs(v)
        return out
    return val


def _normalize_huawei_activity_rec(rec):
    """Normalize Huawei Health Privacy Center activityList / sportRecords fields."""
    if not isinstance(rec, dict):
        return rec
    item = dict(rec)
    if item.get("sportType") not in (None, "") and not item.get("workout_type"):
        item["workout_type"] = _map_huawei_sport_type(item.get("sportType"))
    if item.get("totalDistance") not in (None, "") and item.get("distance_km") in (None, ""):
        try:
            dist_m = float(str(item["totalDistance"]).strip())
            if dist_m >= 0:
                item["distance_km"] = f"{dist_m / 1000.0:.2f}"
        except (TypeError, ValueError):
            pass
    if item.get("totalTime") not in (None, "") and item.get("duration_min") in (None, ""):
        try:
            dur_ms = float(str(item["totalTime"]).strip())
            if dur_ms >= 0:
                item["duration_min"] = f"{dur_ms / 60000.0:.1f}"
        except (TypeError, ValueError):
            pass
    if item.get("totalCalories") not in (None, "") and item.get("calories_kcal") in (None, ""):
        try:
            cal = float(str(item["totalCalories"]).strip())
            if cal >= 0:
                kcal = cal / 1000.0 if cal >= 10000 else cal
                item["calories_kcal"] = f"{kcal:.1f}" if not kcal.is_integer() else str(int(kcal))
        except (TypeError, ValueError):
            pass
    return item


def _parse_huawei_sample_points(sample_points, *, default_tz="+08:00", default_device="华为运动健康", grp_start=None, grp_end=None):
    emitted = []
    for pt in sample_points or []:
        if not isinstance(pt, dict):
            continue
        pt_start = pt.get("startTime") or pt.get("start_time") or grp_start
        pt_end = pt.get("endTime") or pt.get("end_time") or grp_end
        pt_tz = pt.get("timeZone") or pt.get("timezone") or default_tz
        pt_dev = pt.get("originalDataCollectorId") or pt.get("device") or default_device
        pt_key = str(pt.get("key") or pt.get("dataTypeName") or "").lower()
        raw_val = pt.get("value")

        # Privacy Center JSON-string samplePoints.value (may contain tp=lbs GPS data to strip!)
        if isinstance(raw_val, str):
            s_val = raw_val.strip()
            if not s_val:
                continue
            parsed_val = None
            if s_val.startswith(("{", "[")):
                try:
                    parsed_val = json.loads(s_val)
                except ValueError:
                    parsed_val = None
            if parsed_val is not None:
                sanitized = _strip_huawei_lbs(parsed_val)
                entries = sanitized if isinstance(sanitized, list) else ([sanitized] if isinstance(sanitized, dict) and sanitized else [])
                for ent in entries:
                    if not isinstance(ent, dict) or not ent:
                        continue
                    ent_tp = str(ent.get("tp") or "").strip().lower()
                    if ent_tp == "lbs":
                        continue
                    if any(k in ent for k in ("sportType", "totalDistance", "totalTime", "workout_type")):
                        w = _normalize_huawei_activity_rec(ent)
                        w.setdefault("start_time", pt_start)
                        w.setdefault("end_time", pt_end)
                        w.setdefault("timezone", pt_tz)
                        w.setdefault("device", pt_dev)
                        w["_kind"] = "workout"
                        emitted.append(w)
                    elif any(k in ent for k in ("sleep_minutes", "deep_sleep_min", "light_sleep_min", "totalSleepTime")):
                        sl = dict(ent)
                        if sl.get("totalSleepTime") not in (None, "") and sl.get("sleep_minutes") in (None, ""):
                            sl["sleep_minutes"] = sl["totalSleepTime"]
                        sl.setdefault("start_time", pt_start)
                        sl.setdefault("end_time", pt_end)
                        sl.setdefault("timezone", pt_tz)
                        sl.setdefault("device", pt_dev)
                        sl["_kind"] = "sleep"
                        emitted.append(sl)
                    else:
                        step_candidate = (
                            ent.get("steps")
                            if ent.get("steps") not in (None, "")
                            else (
                                ent.get("step")
                                if ent.get("step") not in (None, "")
                                else (
                                    ent.get("totalSteps")
                                    if ent.get("totalSteps") not in (None, "")
                                    else (ent.get("v") if ent_tp in ("step", "steps") or "step" in pt_key else None)
                                )
                            )
                        )
                        if step_candidate not in (None, ""):
                            emitted.append(
                                {
                                    "_kind": "steps",
                                    "start_time": ent.get("startTime") or pt_start,
                                    "end_time": ent.get("endTime") or pt_end,
                                    "timezone": ent.get("timeZone") or pt_tz,
                                    "device": ent.get("device") or pt_dev,
                                    "steps": step_candidate,
                                }
                            )
            elif "step" in pt_key and re.fullmatch(r"\d+(?:\.\d+)?", s_val):
                emitted.append(
                    {
                        "_kind": "steps",
                        "start_time": pt_start,
                        "end_time": pt_end,
                        "timezone": pt_tz,
                        "device": pt_dev,
                        "steps": int(round(float(s_val))),
                    }
                )
            continue

        if isinstance(raw_val, list):
            step_val = 0
            has_step = False
            for v in raw_val:
                if not isinstance(v, dict):
                    continue
                if str(v.get("tp") or "").strip().lower() == "lbs":
                    continue
                try:
                    if v.get("integerValue") is not None and not isinstance(v.get("integerValue"), bool):
                        step_val += int(v["integerValue"])
                        has_step = True
                    elif v.get("intValue") is not None and not isinstance(v.get("intValue"), bool):
                        step_val += int(v["intValue"])
                        has_step = True
                    elif v.get("fpValue") is not None and not isinstance(v.get("fpValue"), bool):
                        fnum = float(v["fpValue"])
                        if fnum == fnum and fnum != float("inf") and fnum != float("-inf"):
                            step_val += int(round(fnum))
                            has_step = True
                except (TypeError, ValueError):
                    continue
            if has_step or "step" in pt_key or not pt_key:
                emitted.append(
                    {
                        "_kind": "steps",
                        "start_time": pt_start,
                        "end_time": pt_end,
                        "timezone": pt_tz,
                        "device": pt_dev,
                        "steps": step_val,
                    }
                )
    return emitted


def _extract_huawei_records_from_obj(obj, default_kind="", default_tz="+08:00"):
    """Normalize diverse Huawei Health export & HMS polymerize JSON structures into typed items."""
    out = []

    def emit(kind, rec):
        if isinstance(rec, dict):
            item = _normalize_huawei_activity_rec(rec) if kind == "workout" or rec.get("sportType") is not None or rec.get("totalDistance") is not None else dict(rec)
            if kind and not item.get("_kind"):
                item["_kind"] = kind
            out.append(item)

    if isinstance(obj, list):
        for elem in obj:
            if isinstance(elem, dict):
                out.extend(_extract_huawei_records_from_obj(elem, default_kind=default_kind, default_tz=default_tz))
        return out

    if not isinstance(obj, dict):
        return out

    # HMS Health Kit polymerize response: {"group": [{"startTime":..., "sampleSet":[{"samplePoints":[...]}]}]}
    if isinstance(obj.get("group"), list):
        for grp in obj["group"]:
            if not isinstance(grp, dict):
                continue
            grp_tz = grp.get("timeZone") or grp.get("timezone") or obj.get("timeZone") or default_tz
            for sset in grp.get("sampleSet") or []:
                if not isinstance(sset, dict):
                    continue
                collector = sset.get("dataCollectorId") or "HMS Health Kit"
                out.extend(
                    _parse_huawei_sample_points(
                        sset.get("samplePoints") or [],
                        default_tz=grp_tz,
                        default_device=collector,
                        grp_start=grp.get("startTime"),
                        grp_end=grp.get("endTime"),
                    )
                )
        return out

    matched_section = False
    # Huawei Privacy Center health detail data: {"startTime":..., "samplePoints":[...]}
    if isinstance(obj.get("samplePoints"), list):
        pts = _parse_huawei_sample_points(
            obj.get("samplePoints"),
            default_tz=obj.get("timeZone") or obj.get("timezone") or default_tz,
            default_device=obj.get("device") or obj.get("dataCollectorId") or "华为运动健康",
            grp_start=obj.get("startTime") or obj.get("start_time"),
            grp_end=obj.get("endTime") or obj.get("end_time"),
        )
        if pts:
            out.extend(pts)
            matched_section = True

    section_map = (
        ("steps", ("steps", "step_records", "daily_steps", "stepData", "步数记录")),
        ("sleep", ("sleep", "sleep_records", "sleepData", "睡眠记录")),
        (
            "workout",
            (
                "activityList",
                "sportRecords",
                "workouts",
                "workout_records",
                "exercises",
                "sport_records",
                "motion_data",
                "运动记录",
            ),
        ),
    )
    for kind, keys in section_map:
        for key in keys:
            if isinstance(obj.get(key), list):
                matched_section = True
                for elem in obj[key]:
                    emit(kind, elem)
    for container_key in ("records", "items", "data", "health_data", "list"):
        if isinstance(obj.get(container_key), list):
            matched_section = True
            for elem in obj[container_key]:
                out.extend(_extract_huawei_records_from_obj(elem, default_kind=default_kind, default_tz=default_tz))
    if matched_section:
        return out

    emit(default_kind, obj)
    return out


def _classify_huawei_record(rec):
    explicit = str(
        rec.get("_kind") or rec.get("record_type") or rec.get("type") or rec.get("dataTypeName") or rec.get("类别") or ""
    ).strip().lower()
    if any(k in explicit for k in ("step", "步数")):
        return "steps"
    if any(k in explicit for k in ("sleep", "睡眠")):
        return "sleep"
    if any(k in explicit for k in ("workout", "sport", "exercise", "run", "cycle", "swim", "walk_workout", "运动")):
        return "workout"
    if any(rec.get(k) not in (None, "") for k in ("steps", "step_count", "stepCount", "totalSteps", "步数")):
        return "steps"
    if any(
        rec.get(k) not in (None, "")
        for k in ("sleep_minutes", "sleep_duration_min", "deep_sleep_min", "light_sleep_min", "睡眠时长")
    ):
        return "sleep"
    if any(
        rec.get(k) not in (None, "")
        for k in (
            "workout_type",
            "sport_type",
            "sportType",
            "activity_type",
            "运动类型",
            "distance_km",
            "totalDistance",
            "totalTime",
            "calories_kcal",
            "totalCalories",
        )
    ):
        return "workout"
    return ""


def _read_huawei_local_source(cs, scope, *, password=""):
    raw_scope = str(scope or "").strip()
    target = Path(raw_scope).expanduser()
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")

    pwd_bytes = str(password or "").strip().encode("utf-8") if str(password or "").strip() else None
    records = []

    def parse_bytes(name, raw_bytes):
        suffix = Path(name).suffix.lower()
        text = _decode_bytes_safe(cs, raw_bytes)
        hint = ""
        low = name.lower()
        if "sleep" in low:
            hint = "sleep"
        elif "workout" in low or "sport" in low or "motion" in low or "activity" in low:
            hint = "workout"
        elif "step" in low:
            hint = "steps"

        if suffix == ".csv":
            for row in csv.DictReader(io.StringIO(text)):
                clean = {
                    str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                    for k, v in row.items()
                    if k is not None
                }
                if clean:
                    if hint and not clean.get("_kind"):
                        clean["_kind"] = hint
                    records.append(clean)
            return
        if suffix in (".jsonl", ".ndjson"):
            for line in text.splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except ValueError:
                    raise cs.Failure("format") from None
                records.extend(_extract_huawei_records_from_obj(obj, default_kind=hint))
            return
        try:
            obj = json.loads(text)
        except ValueError:
            raise cs.Failure("format") from None
        records.extend(_extract_huawei_records_from_obj(obj, default_kind=hint))

    def parse_zip(zip_path):
        if zip_path.stat().st_size > MAX_LOCAL_FILE_BYTES:
            raise cs.Failure("size")
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ZIP_MEMBERS:
                    raise cs.Failure("size")
                actual_total = 0
                for info in infos:
                    if info.is_dir():
                        continue
                    # Reject symlinks inside zip archives
                    if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                        raise cs.Failure("size")
                    # Reject Zip Slip paths
                    member_name = info.filename.replace("\\", "/")
                    parts = [p for p in member_name.split("/") if p]
                    if member_name.startswith("/") or ".." in parts:
                        raise cs.Failure("format")
                    if any(p == "__MACOSX" or p.startswith(".") for p in parts):
                        continue
                    if Path(member_name).suffix.lower() not in (".json", ".jsonl", ".ndjson", ".csv"):
                        continue
                    remaining = MAX_LOCAL_FILE_BYTES - actual_total
                    if remaining <= 0:
                        raise cs.Failure("size")
                    is_encrypted = bool(info.flag_bits & 0x1)
                    if is_encrypted and not pwd_bytes:
                        raise cs.Failure("zip_encrypted")
                    # Do NOT trust info.file_size header; cap by actual decompressed bytes!
                    try:
                        cm = zf.open(info, "r", pwd=pwd_bytes) if is_encrypted else zf.open(info, "r")
                        with cm as fp:
                            data = fp.read(remaining + 1)
                    except RuntimeError as err:
                        low_err = str(err).lower()
                        if is_encrypted or "encrypted" in low_err or "password" in low_err:
                            raise cs.Failure("zip_encrypted") from None
                        raise cs.Failure("format") from None
                    except (zlib.error, zipfile.BadZipFile, EOFError):
                        if is_encrypted:
                            raise cs.Failure("zip_encrypted") from None
                        raise cs.Failure("format") from None
                    actual_total += len(data)
                    if actual_total > MAX_LOCAL_FILE_BYTES:
                        raise cs.Failure("size")
                    parse_bytes(member_name, data)
        except cs.Failure:
            raise
        except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, RuntimeError, EOFError):
            raise cs.Failure("format") from None

    if target.is_file():
        suffix = target.suffix.lower()
        if suffix == ".zip":
            parse_zip(target)
        elif suffix in (".json", ".jsonl", ".ndjson", ".csv"):
            parse_bytes(target.name, _read_bytes_safe(cs, target))
        else:
            raise cs.Failure("format")
    elif target.is_dir():
        files = _collect_local_files(cs, raw_scope, (".zip", ".json", ".jsonl", ".ndjson", ".csv"))
        for fpath in files:
            if fpath.suffix.lower() == ".zip":
                parse_zip(fpath)
            else:
                parse_bytes(fpath.name, _read_bytes_safe(cs, fpath))
    else:
        raise cs.Failure("scope")

    return records


def _build_huawei_health_rows(cs, raw_records, *, mode_label, default_tz="+08:00"):
    steps_by_day_device = {}  # (local_date, device) -> {steps, tz_label, last_ms, intervals}
    seen_step_intervals = set()
    sleep_items = {}
    workout_items = {}

    for rec in raw_records:
        if not isinstance(rec, dict):
            continue
        kind = _classify_huawei_record(rec)
        if not kind:
            continue
        raw_tz = rec.get("timezone") or rec.get("timeZone") or rec.get("tz_offset") or rec.get("时区")
        raw_start = (
            rec.get("start_time")
            or rec.get("startTime")
            or rec.get("timestamp")
            or rec.get("date")
            or rec.get("local_date")
            or rec.get("日期")
            or rec.get("开始时间")
        )
        raw_end = rec.get("end_time") or rec.get("endTime") or rec.get("结束时间")
        dt_s, iso_s, local_day, tz_label = _parse_local_datetime(
            raw_start, raw_tz=raw_tz, default_tz=default_tz
        )
        if dt_s is None or not local_day:
            continue
        _, iso_e, _, _ = _parse_local_datetime(raw_end, raw_tz=raw_tz or tz_label, default_tz=default_tz)
        ts_ms = int(dt_s.timestamp() * 1000)
        device = _humanize_huawei_device(
            rec.get("device") or rec.get("device_name") or rec.get("source") or rec.get("设备")
        )

        if kind == "steps":
            raw_steps = (
                rec.get("steps")
                if rec.get("steps") not in (None, "")
                else (
                    rec.get("step_count")
                    if rec.get("step_count") not in (None, "")
                    else (
                        rec.get("stepCount")
                        if rec.get("stepCount") not in (None, "")
                        else (rec.get("value") or rec.get("步数"))
                    )
                )
            )
            try:
                step_num = int(round(float(str(raw_steps).strip())))
            except (TypeError, ValueError):
                continue
            if step_num < 0:
                continue
            # Exact interval deduplication within same device to avoid duplicate re-exports
            interval_sig = (local_day, device, iso_s, iso_e, step_num)
            if interval_sig in seen_step_intervals:
                continue
            seen_step_intervals.add(interval_sig)

            bucket_key = (local_day, device)
            bucket = steps_by_day_device.get(bucket_key)
            if bucket is None:
                bucket = {
                    "day": local_day,
                    "device": device,
                    "steps": 0,
                    "tz_label": tz_label,
                    "last_ms": ts_ms,
                    "segments": 0,
                }
                steps_by_day_device[bucket_key] = bucket
            bucket["steps"] += step_num
            bucket["segments"] += 1
            if ts_ms >= bucket["last_ms"]:
                bucket["last_ms"] = ts_ms
                bucket["tz_label"] = tz_label

        elif kind == "sleep":
            dur_raw = (
                rec.get("sleep_minutes")
                or rec.get("sleep_duration_min")
                or rec.get("duration_min")
                or rec.get("duration")
                or rec.get("睡眠时长")
                or 0
            )
            try:
                dur_min = int(round(float(str(dur_raw).strip())))
            except (TypeError, ValueError):
                dur_min = 0
            deep = rec.get("deep_sleep_min") or rec.get("深睡分钟") or ""
            light = rec.get("light_sleep_min") or rec.get("浅睡分钟") or ""
            rem = rec.get("rem_sleep_min") or rec.get("快速眼动分钟") or ""
            score = rec.get("sleep_score") or rec.get("睡眠评分") or ""
            skey = (local_day, iso_s, device)
            sleep_items[skey] = {
                "day": local_day,
                "start_iso": iso_s,
                "end_iso": iso_e,
                "tz_label": tz_label,
                "ts_ms": ts_ms,
                "device": device,
                "duration_min": dur_min,
                "deep": deep,
                "light": light,
                "rem": rem,
                "score": score,
            }

        elif kind == "workout":
            wtype = str(
                rec.get("workout_type")
                or rec.get("sport_type")
                or rec.get("activity_type")
                or rec.get("运动类型")
                or "运动"
            ).strip()
            dur = str(rec.get("duration_min") or rec.get("duration") or rec.get("时长") or "").strip()
            dist = str(rec.get("distance_km") or rec.get("distance") or rec.get("距离") or "").strip()
            kcal = str(rec.get("calories_kcal") or rec.get("calories") or rec.get("热量") or "").strip()
            hr = str(rec.get("avg_hr") or rec.get("avg_heart_rate") or rec.get("平均心率") or "").strip()
            wkey = (local_day, iso_s, wtype, device)
            workout_items[wkey] = {
                "day": local_day,
                "start_iso": iso_s,
                "end_iso": iso_e,
                "tz_label": tz_label,
                "ts_ms": ts_ms,
                "device": device,
                "type": wtype,
                "duration": dur,
                "distance": dist,
                "calories": kcal,
                "avg_hr": hr,
            }

    if not steps_by_day_device and not sleep_items and not workout_items:
        raise cs.Failure("empty")

    # Group per-(local_date, device) step buckets by local_date to prevent multi-device double-counting!
    days_steps = {}
    for (local_day, device), bucket in steps_by_day_device.items():
        dentry = days_steps.setdefault(
            local_day, {"devices": {}, "tz_label": bucket["tz_label"], "last_ms": bucket["last_ms"]}
        )
        dentry["devices"][device] = bucket["steps"]
        if bucket["last_ms"] >= dentry["last_ms"]:
            dentry["last_ms"] = bucket["last_ms"]
            dentry["tz_label"] = bucket["tz_label"]

    rows = []
    total_dedup_steps = 0
    all_ts = []

    for local_day in sorted(days_steps.keys(), reverse=True)[:400]:
        info = days_steps[local_day]
        dev_map = info["devices"]
        # Take max across devices on the same local natural day to prevent Watch+Phone double-counting.
        primary_device, dedup_steps = max(dev_map.items(), key=lambda kv: (kv[1], kv[0]))
        total_dedup_steps += dedup_steps
        all_ts.append(info["last_ms"])
        breakdown = "；".join(f"{dev}: {cnt} 步" for dev, cnt in sorted(dev_map.items(), key=lambda kv: -kv[1]))
        body_lines = [
            f"本地自然日：{local_day}（原始时区 {info['tz_label']}）",
            f"去重日步数：{dedup_steps} 步（主设备：{primary_device}）",
            f"按 (本地日期, 设备) 分设备统计：{breakdown}",
        ]
        if len(dev_map) > 1:
            body_lines.append("防双计说明：同一本地日期检测到多台设备，日步数已取单设备最高覆盖值而非直接叠加。")
        body_lines.append(_HUAWEI_NON_MEDICAL_NOTICE)
        rows.append(
            cs.entry(
                f"huawei-health:steps:{local_day}",
                str(info["last_ms"]),
                f"华为运动健康 · {local_day} · 步数 {dedup_steps}",
                "\n".join(body_lines),
                mine=1,
            )
        )

    for s in sorted(sleep_items.values(), key=lambda x: x["ts_ms"], reverse=True)[:200]:
        all_ts.append(s["ts_ms"])
        hours_str = f"{s['duration_min'] / 60:.1f} 小时（{s['duration_min']} 分钟）" if s["duration_min"] else "未标注"
        lines = [
            f"本地日期：{s['day']}（原始时区 {s['tz_label']}）",
            f"入睡时间：{s['start_iso']}",
        ]
        if s["end_iso"]:
            lines.append(f"醒来时间：{s['end_iso']}")
        lines.append(f"睡眠总时长：{hours_str}")
        stages = []
        if s["deep"] != "":
            stages.append(f"深睡 {s['deep']} 分钟")
        if s["light"] != "":
            stages.append(f"浅睡 {s['light']} 分钟")
        if s["rem"] != "":
            stages.append(f"REM {s['rem']} 分钟")
        if stages:
            lines.append("阶段分布：" + " / ".join(stages))
        if s["score"] != "":
            lines.append(f"睡眠评分：{s['score']}")
        lines.append(f"记录设备：{s['device']}")
        lines.append(_HUAWEI_NON_MEDICAL_NOTICE)
        digest = hashlib.sha256(f"{s['day']}|{s['start_iso']}|{s['device']}".encode("utf-8")).hexdigest()[:10]
        rows.append(
            cs.entry(
                f"huawei-health:sleep:{s['day']}:{digest}",
                str(s["ts_ms"]),
                f"华为运动健康 · {s['day']} · 睡眠 {hours_str}",
                "\n".join(lines),
                mine=1,
            )
        )

    for w in sorted(workout_items.values(), key=lambda x: x["ts_ms"], reverse=True)[:200]:
        all_ts.append(w["ts_ms"])
        lines = [
            f"本地日期：{w['day']}（原始时区 {w['tz_label']}）",
            f"运动类型：{w['type']}",
            f"开始时间：{w['start_iso']}",
        ]
        if w["end_iso"]:
            lines.append(f"结束时间：{w['end_iso']}")
        if w["duration"]:
            lines.append(f"运动时长：{w['duration']} 分钟")
        if w["distance"]:
            lines.append(f"运动距离：{w['distance']} km")
        if w["calories"]:
            lines.append(f"消耗热量：{w['calories']} kcal")
        if w["avg_hr"]:
            lines.append(f"平均心率：{w['avg_hr']} bpm")
        lines.append(f"记录设备：{w['device']}")
        lines.append(_HUAWEI_NON_MEDICAL_NOTICE)
        digest = hashlib.sha256(f"{w['day']}|{w['start_iso']}|{w['type']}|{w['device']}".encode("utf-8")).hexdigest()[:10]
        rows.append(
            cs.entry(
                f"huawei-health:workout:{w['day']}:{digest}",
                str(w["ts_ms"]),
                f"华为运动健康 · {w['day']} · {w['type']}",
                "\n".join(lines),
                mine=1,
            )
        )

    latest_ms = max(all_ts)
    summary_lines = [
        f"接入方式：{mode_label}",
        f"去重步数覆盖天数：{len(days_steps)} 天（去重累计 {total_dedup_steps} 步）",
        f"睡眠记录：{len(sleep_items)} 条 · 运动记录：{len(workout_items)} 条",
        "聚合规则：按 (本地自然日, 设备) 分组并保留原始本地时区，防止手表与手机步数重复叠加。",
        _HUAWEI_NON_MEDICAL_NOTICE,
    ]
    rows.insert(
        0,
        cs.entry(
            "huawei-health:summary",
            str(latest_ms),
            f"华为运动健康摘要（{len(days_steps)} 天步数 · {len(sleep_items)} 睡眠 · {len(workout_items)} 运动）",
            "\n".join(summary_lines),
            mine=1,
        ),
    )
    return rows


def _parse_huawei_rest_scope(scope):
    raw = str(scope or "").strip()
    tz_label = "+08:00"
    days = 7
    start_dt = None
    end_dt = None
    if raw:
        m_tz = re.search(r"tz\s*=\s*([+-]\d{2}:?\d{2}|Z)", raw, re.IGNORECASE)
        if m_tz:
            _, tz_label = _parse_tz_offset(m_tz.group(1), default_hours=8)
        m_days = re.search(r"days\s*=\s*(\d{1,3})", raw, re.IGNORECASE)
        if m_days:
            days = max(1, min(90, int(m_days.group(1))))
        m_rng = re.search(r"(\d{4}-\d{2}-\d{2})\s*(?:\.\.|~|to)\s*(\d{4}-\d{2}-\d{2})", raw)
        if m_rng:
            tz_obj, _ = _parse_tz_offset(tz_label, default_hours=8)
            try:
                start_dt = datetime.fromisoformat(m_rng.group(1) + "T00:00:00").replace(tzinfo=tz_obj)
                end_dt = datetime.fromisoformat(m_rng.group(2) + "T23:59:59").replace(tzinfo=tz_obj)
            except ValueError:
                start_dt = end_dt = None
    tz_obj, tz_label = _parse_tz_offset(tz_label, default_hours=8)
    if start_dt is None or end_dt is None:
        end_dt = datetime.now(tz=tz_obj)
        start_dt = (end_dt - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start_dt.timestamp() * 1000), int(end_dt.timestamp() * 1000), tz_label


def huawei_health_sync(cs, token="", scope="", *, transport_raw=None):
    raw_scope = str(scope or "").strip()
    raw_token = str(token or "").strip()

    # Mode 1: Local Privacy Export (JSON/CSV/ZIP or folder) — works immediately without partner approval
    if raw_scope and _looks_like_local_path(raw_scope, (".zip", ".json", ".jsonl", ".ndjson", ".csv")):
        records = _read_huawei_local_source(cs, raw_scope, password=raw_token)
        return _build_huawei_health_rows(
            cs,
            records,
            mode_label="本地华为运动健康隐私导出包离线解析（JSON/CSV/ZIP）",
        )

    # Reject non-http(s) URI schemes
    if raw_scope and _has_uri_scheme(raw_scope) and not raw_scope.lower().startswith(("http://", "https://")):
        raise cs.Failure("destination")

    # Mode 2: Official HMS Health Kit REST (strictly read-only steps polymerize)
    if raw_scope.lower().startswith(("http://", "https://")):
        endpoint = raw_scope
        _validate_b2_https_uri(cs, endpoint, HUAWEI_HEALTH_HOSTS)
    else:
        endpoint = HUAWEI_HEALTH_POLYMERIZE_URL

    if not raw_token:
        raise cs.Failure("scope" if not raw_scope else "auth")
    bare = cs._strip_bearer(raw_token)
    start_ms, end_ms, tz_label = _parse_huawei_rest_scope(raw_scope if endpoint == HUAWEI_HEALTH_POLYMERIZE_URL else "")
    tz_obj, _ = _parse_tz_offset(tz_label, default_tz="+08:00")
    offset = tz_obj.utcoffset(None)
    if offset is None:
        offset = timedelta(hours=8)
    exact_tz = _format_offset_timedelta(offset)

    req_body = {
        "polymerizeWith": [{"dataTypeName": "com.huawei.continuous.steps.delta"}],
        "startTime": start_ms,
        "endTime": end_ms,
        "groupByTime": {"duration": 86400000, "timeZone": exact_tz},
    }
    headers = {
        "Authorization": "Bearer " + bare,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    resp = _b2_http_json(
        cs,
        endpoint,
        headers,
        body=json.dumps(req_body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        allowed_hosts=HUAWEI_HEALTH_HOSTS,
        transport_raw=transport_raw,
    )
    records = _extract_huawei_records_from_obj(resp, default_kind="steps", default_tz=exact_tz)
    return _build_huawei_health_rows(
        cs,
        records,
        mode_label="官方 HMS Health Kit REST 只读步数聚合 (health-api.cloud.huawei.com)",
        default_tz=exact_tz,
    )


# ---------------------------------------------------------------------------
# Adapter 3: rail-12306-trips (12306 Notification Import + Community MCP Bridge)
# ---------------------------------------------------------------------------

_RAIL_STATUS_RANK = {"booked": 1, "changed": 2, "refunded": 3}
_RAIL_STATUS_ZH = {
    "booked": "已出票",
    "changed": "已改签",
    "refunded": "已退票",
}
_RAIL_TRAIN_RE = re.compile(r"(?<![A-Za-z0-9])([GDCZTKYLCS]\d{1,4})(?![A-Za-z0-9])")


_RAIL_BOILERPLATE_RE = re.compile(
    r"(?:"
    r"温馨提示\s*[:：]?[^\n]*|"
    r"如需(?:办理)?(?:退票|改签|退改)[^\n。；;]*|"
    r"(?:若|如果)需(?:要)?(?:办理)?(?:退票|改签|退改)[^\n。；;]*|"
    r"(?:可|可以|请)(?:登录|前往|在|通过)[^\n。；;]{0,30}(?:办理)?(?:退票|改签|退改)[^\n。；;]*|"
    r"(?:退票费|改签费|退改规则|退改政策|退改签说明|退票说明|改签说明)[^\n。；;]*|"
    r"(?:不可退票|不支持退票|不可改签|不可退改)[^\n。；;]*|"
    r"(?:non[- ]?refundable|cannot\s+be\s+refunded|can\s+not\s+be\s+refunded|not\s+refundable|no\s+refund|refund\s+policy|change\s+policy)[^\n.;]*"
    r")",
    re.IGNORECASE,
)


def _parse_explicit_rail_status(raw_status):
    s = str(raw_status or "").strip().lower()
    if not s:
        return None
    if s in ("refunded", "refund", "cancelled", "canceled", "已退票", "退票", "退票成功", "已退款"):
        return "refunded"
    if s in ("changed", "rescheduled", "modified", "已改签", "改签", "改签成功", "变更到站"):
        return "changed"
    if s in (
        "booked",
        "paid",
        "ticketed",
        "confirmed",
        "issued",
        "active",
        "valid",
        "normal",
        "正常",
        "已支付",
        "已购票",
        "已出票",
        "购票成功",
        "出票成功",
        "订票成功",
        "待出行",
    ):
        return "booked"
    return None


def _normalize_rail_status(raw_status, full_text="", *, subject=""):
    # 1. Explicit structured status ALWAYS wins (never overridden by policy notes like "Non-refundable")
    explicit = _parse_explicit_rail_status(raw_status)
    if explicit is not None:
        return explicit

    # 2. Prioritize email Subject for affirmative action classification
    subj = _RAIL_BOILERPLATE_RE.sub(" ", str(subject or "")).lower()
    if subj.strip():
        if any(
            k in subj
            for k in (
                "用户退票通知",
                "退票通知",
                "退票成功",
                "已退票",
                "退票确认",
                "refund confirmed",
                "ticket refunded",
                "refund notice",
                "refunded",
            )
        ):
            return "refunded"
        if any(
            k in subj
            for k in (
                "用户改签通知",
                "改签通知",
                "改签成功",
                "已改签",
                "改签确认",
                "变更到站",
                "ticket changed",
                "rescheduled",
                "change notice",
            )
        ):
            return "changed"
        if any(
            k in subj
            for k in (
                "用户购票通知",
                "购票通知",
                "购票成功",
                "出票成功",
                "订票成功",
                "booking confirmed",
                "ticket booked",
                "purchase notice",
            )
        ):
            return "booked"

    # 3. Strip conditional/policy boilerplate from body, then match affirmative completed actions only
    cleaned = _RAIL_BOILERPLATE_RE.sub(" ", f"{raw_status or ''} {full_text or ''}").lower()
    if any(
        k in cleaned
        for k in (
            "退票成功",
            "已退票",
            "已办理退票",
            "办理退票成功",
            "用户退票通知",
            "退票通知",
            "退票确认",
            "退票业务已办理",
            "退款成功",
            "退票款项",
            "successfully refunded",
            "has been refunded",
            "refund completed",
            "ticket refunded",
        )
    ):
        return "refunded"
    if any(
        k in cleaned
        for k in (
            "改签成功",
            "已改签",
            "已办理改签",
            "办理改签成功",
            "用户改签通知",
            "改签通知",
            "改签确认",
            "变更到站成功",
            "successfully changed",
            "has been rescheduled",
            "ticket changed",
        )
    ):
        return "changed"
    if any(
        k in cleaned
        for k in (
            "购票成功",
            "出票成功",
            "订票成功",
            "所购车票",
            "购票通知",
            "booking confirmed",
            "ticketed",
        )
    ):
        return "booked"
    return "booked"


def _extract_rail_event_from_text(text, *, subject="", fallback_ts_ms=None, source_file=""):
    combined = f"{subject}\n{text}".strip()
    if not combined:
        return None

    m_order = _RAIL_ORDER_RE.search(combined)
    order_no = m_order.group(1).upper() if m_order else ""

    trains = _RAIL_TRAIN_RE.findall(combined)
    # If text mentions "原G123改签为G125", pick the new train as primary and record original train.
    orig_train = ""
    train_no = ""
    m_change_train = re.search(r"原(?:车次)?\s*([GDCZTKYLCS]\d{1,4}).{0,25}?(?:改签为|变更为|新(?:车次)?)\s*([GDCZTKYLCS]\d{1,4})", combined, re.DOTALL)
    if m_change_train:
        orig_train = m_change_train.group(1).upper()
        train_no = m_change_train.group(2).upper()
    elif trains:
        train_no = trains[0].upper()

    from_station = ""
    to_station = ""
    route_patterns = (
        re.compile(r"出发站\s*[:：]\s*([\u4e00-\u9fff]{2,8})站?.{0,30}?到达站\s*[:：]\s*([\u4e00-\u9fff]{2,8})站?", re.DOTALL),
        re.compile(r"([\u4e00-\u9fff]{2,8})站\s*(?:开往|至|到|—|–|->|→|-)\s*([\u4e00-\u9fff]{2,8})站"),
        re.compile(r"([\u4e00-\u9fff]{2,8})站?\s*(?:开往|→|->|—|–)\s*([\u4e00-\u9fff]{2,8})站?"),
        re.compile(r"([\u4e00-\u9fff]{2,8})站?\s*-\s*([\u4e00-\u9fff]{2,8})站?"),
    )
    for pat in route_patterns:
        m_rt = pat.search(combined)
        if m_rt:
            from_station = re.sub(r"^(?:从|由|次|乘|于|车次)", "", m_rt.group(1)).rstrip("站")
            to_station = m_rt.group(2).rstrip("站")
            break

    depart_time = ""
    m_dep = re.search(
        r"(\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日\s*\d{1,2}:\d{2}|\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2})\s*(?:开|出发)?",
        combined,
    )
    if m_dep:
        dep_norm = re.sub(r"\s+", " ", m_dep.group(1)).replace("年", "-").replace("月", "-").replace("日", " ")
        dt_dep, iso_dep, _, _ = _parse_local_datetime(dep_norm, default_tz_hours=8)
        depart_time = dt_dep.strftime("%Y-%m-%d %H:%M") if dt_dep else m_dep.group(1).strip()

    carriage = ""
    seat = ""
    m_seat = re.search(r"(\d{1,2}车(?:厢)?)\s*(\d{1,3}[A-Fa-f号座上中下铺]{1,2})", combined)
    if m_seat:
        carriage = m_seat.group(1)
        seat = m_seat.group(2)
    else:
        m_car = re.search(r"(\d{1,2}车(?:厢)?)", combined)
        if m_car:
            carriage = m_car.group(1)
        m_s = re.search(r"((?:商务座|特等座|一等座|二等座|软卧|硬卧|软座|硬座|无座)(?:\s*\d{1,3}[A-Fa-f号座]?)?)", combined)
        if m_s:
            seat = m_s.group(1).strip()

    seat_class = ""
    m_cls = re.search(r"(商务座|特等座|一等座|二等座|软卧|硬卧|软座|硬座|无座)", combined)
    if m_cls:
        seat_class = m_cls.group(1)

    status = _normalize_rail_status("", text, subject=subject)
    if not order_no and not train_no:
        return None

    # Notification timestamp from explicit header/body time or fallback
    event_ts_ms = fallback_ts_ms
    event_iso = ""
    m_nt = re.search(
        r"(?:通知时间|发送时间|退票时间|改签时间|购票时间|操作时间)\s*[:：]\s*([0-9T:\-/ +年 月日]+)",
        combined,
    )
    if m_nt:
        dt_n, iso_n, _, _ = _parse_local_datetime(m_nt.group(1).strip(), default_tz_hours=8)
        if dt_n is not None:
            event_ts_ms = int(dt_n.timestamp() * 1000)
            event_iso = iso_n
    if event_ts_ms is None:
        event_ts_ms = int(time.time() * 1000)
    if not event_iso:
        event_iso = datetime.fromtimestamp(event_ts_ms / 1000.0, tz=timezone(timedelta(hours=8))).isoformat(
            timespec="seconds"
        )

    return {
        "order_no": order_no,
        "train_no": train_no,
        "orig_train_no": orig_train,
        "from_station": from_station,
        "to_station": to_station,
        "depart_time": depart_time,
        "carriage": carriage,
        "seat": seat,
        "seat_class": seat_class,
        "status": status,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
        "raw_snippet": _mask_sensitive_text(combined[:400], mask_rail_orders=True, extra_secrets=(order_no,)),
    }


def _extract_rail_event_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    if rec.get("raw_text") or rec.get("body"):
        parsed_text = _extract_rail_event_from_text(
            str(rec.get("raw_text") or rec.get("body") or ""),
            subject=str(rec.get("subject") or rec.get("title") or ""),
            fallback_ts_ms=fallback_ts_ms,
            source_file=source_file,
        )
    else:
        parsed_text = None

    order_no = str(rec.get("order_no") or rec.get("order_id") or rec.get("订单号") or "").strip().upper()
    if not order_no and parsed_text:
        order_no = parsed_text["order_no"]
    train_no = str(rec.get("train_no") or rec.get("train_code") or rec.get("train") or rec.get("车次") or "").strip().upper()
    if not train_no and parsed_text:
        train_no = parsed_text["train_no"]
    orig_train = str(rec.get("orig_train_no") or rec.get("original_train") or rec.get("原车次") or "").strip().upper()
    if not orig_train and parsed_text:
        orig_train = parsed_text["orig_train_no"]
    if not order_no and not train_no:
        return None

    from_st = str(rec.get("from_station") or rec.get("departure_station") or rec.get("出发站") or "").strip().rstrip("站")
    to_st = str(rec.get("to_station") or rec.get("arrival_station") or rec.get("到达站") or "").strip().rstrip("站")
    if not from_st and parsed_text:
        from_st = parsed_text["from_station"]
    if not to_st and parsed_text:
        to_st = parsed_text["to_station"]

    dep_raw = rec.get("depart_time") or rec.get("departure_time") or rec.get("发车时间") or rec.get("出发时间") or ""
    depart_time = str(dep_raw).strip()
    if not depart_time and parsed_text:
        depart_time = parsed_text["depart_time"]

    carriage = str(rec.get("carriage") or rec.get("coach") or rec.get("车厢") or "").strip()
    seat = str(rec.get("seat") or rec.get("seat_no") or rec.get("座位") or "").strip()
    seat_class = str(rec.get("seat_class") or rec.get("席别") or "").strip()
    if not carriage and parsed_text:
        carriage = parsed_text["carriage"]
    if not seat and parsed_text:
        seat = parsed_text["seat"]
    if not seat_class and parsed_text:
        seat_class = parsed_text["seat_class"]

    raw_st = rec.get("status") or rec.get("state") or rec.get("状态") or ""
    status = _normalize_rail_status(
        raw_st,
        f"{rec.get('note') or ''} {rec.get('body') or ''}",
        subject=str(rec.get("subject") or rec.get("title") or ""),
    )

    nt_raw = (
        rec.get("notified_at")
        or rec.get("sent_at")
        or rec.get("updated_at")
        or rec.get("event_time")
        or rec.get("timestamp")
        or rec.get("通知时间")
    )
    dt_n, iso_n, _, _ = _parse_local_datetime(nt_raw, default_tz_hours=8)
    if dt_n is not None:
        event_ts_ms = int(dt_n.timestamp() * 1000)
        event_iso = iso_n
    elif parsed_text:
        event_ts_ms = parsed_text["event_ts_ms"]
        event_iso = parsed_text["event_iso"]
    else:
        event_ts_ms = fallback_ts_ms if fallback_ts_ms is not None else int(time.time() * 1000)
        event_iso = datetime.fromtimestamp(event_ts_ms / 1000.0, tz=timezone(timedelta(hours=8))).isoformat(
            timespec="seconds"
        )

    note_raw = str(rec.get("note") or rec.get("remark") or rec.get("备注") or "")
    snippet = _mask_sensitive_text(note_raw, mask_rail_orders=True, extra_secrets=(order_no,))
    return {
        "order_no": order_no,
        "train_no": train_no,
        "orig_train_no": orig_train,
        "from_station": from_st,
        "to_station": to_st,
        "depart_time": depart_time,
        "carriage": carriage,
        "seat": seat,
        "seat_class": seat_class,
        "status": status,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
        "raw_snippet": snippet,
    }


def _merge_rail_events(events):
    """Merge 12306 ticket events chronologically with strict terminal refund precedence.

    Invariant: If a leg has ANY `refunded` notification, an older `booked` (or `changed`)
    email imported later MUST NEVER resurrect the refunded trip.
    """
    # Step 1: Assign each event to a normalized (order_no, leg_bucket)
    # Sort preliminary order so order-level legs establish stable slots, then merge chronologically inside each slot.
    by_order = {}
    for seq, ev in enumerate(events):
        ev_copy = dict(ev)
        ev_copy["_seq"] = seq
        order_key = ev_copy["order_no"] or f"NOORDER:{ev_copy['train_no']}:{ev_copy['depart_time'][:10]}"
        by_order.setdefault(order_key, []).append(ev_copy)

    merged_trips = []
    for order_key, order_events in by_order.items():
        # Cluster events within the same order into legs
        leg_clusters = []  # each cluster: {"trains": set(), "routes": set(), "events": []}
        # Process booked events first to establish distinct legs if an order has multiple trains,
        # then attach changed/refunded events to matching train/orig_train or single-leg order.
        ordered_for_cluster = sorted(
            order_events,
            key=lambda e: (_RAIL_STATUS_RANK.get(e["status"], 1), e["event_ts_ms"], e["_seq"]),
        )
        for ev in ordered_for_cluster:
            matched = None
            t = ev["train_no"]
            orig_t = ev["orig_train_no"]
            route = (ev["from_station"], ev["to_station"]) if (ev["from_station"] and ev["to_station"]) else None

            for cl in leg_clusters:
                if t and t in cl["trains"]:
                    matched = cl
                    break
                if orig_t and orig_t in cl["trains"]:
                    matched = cl
                    break
                if route and route in cl["routes"]:
                    matched = cl
                    break
            if matched is None and ev["status"] in ("changed", "refunded") and len(leg_clusters) == 1:
                matched = leg_clusters[0]
            if matched is None:
                matched = {"trains": set(), "routes": set(), "events": []}
                leg_clusters.append(matched)
            if t:
                matched["trains"].add(t)
            if orig_t:
                matched["trains"].add(orig_t)
            if route:
                matched["routes"].add(route)
            matched["events"].append(ev)

        # Step 2: Merge each leg cluster strictly chronologically with monotonic refund lock
        for leg_idx, cl in enumerate(leg_clusters):
            evs_chrono = sorted(
                cl["events"],
                key=lambda e: (e["event_ts_ms"], _RAIL_STATUS_RANK.get(e["status"], 1), e["_seq"]),
            )
            state = {
                "order_no": order_key if not order_key.startswith("NOORDER:") else "",
                "train_no": "",
                "from_station": "",
                "to_station": "",
                "depart_time": "",
                "carriage": "",
                "seat": "",
                "seat_class": "",
                "status": "booked",
                "last_ts_ms": evs_chrono[0]["event_ts_ms"],
                "last_iso": evs_chrono[0]["event_iso"],
                "history": [],
                "merge_key": f"{order_key}#{leg_idx}",
            }
            has_refund = False
            has_change = False

            for ev in evs_chrono:
                st = ev["status"]
                state["history"].append(f"{ev['event_iso']} {_RAIL_STATUS_ZH.get(st, st)} ({ev['train_no'] or '-'})")
                if ev["event_ts_ms"] >= state["last_ts_ms"]:
                    state["last_ts_ms"] = ev["event_ts_ms"]
                    state["last_iso"] = ev["event_iso"]

                if st == "refunded":
                    has_refund = True
                    state["status"] = "refunded"
                    for fld in ("train_no", "from_station", "to_station", "depart_time", "carriage", "seat", "seat_class"):
                        if not state[fld] and ev[fld]:
                            state[fld] = ev[fld]
                elif st == "changed":
                    has_change = True
                    if not has_refund:
                        state["status"] = "changed"
                        for fld in ("train_no", "from_station", "to_station", "depart_time", "carriage", "seat", "seat_class"):
                            if ev[fld]:
                                state[fld] = ev[fld]
                    else:
                        for fld in ("train_no", "from_station", "to_station", "depart_time", "carriage", "seat", "seat_class"):
                            if not state[fld] and ev[fld]:
                                state[fld] = ev[fld]
                else:  # booked
                    if has_refund or has_change:
                        # Older/late-imported booking NEVER overwrites refunded/changed status or newer train details!
                        for fld in ("train_no", "from_station", "to_station", "depart_time", "carriage", "seat", "seat_class"):
                            if not state[fld] and ev[fld]:
                                state[fld] = ev[fld]
                    else:
                        state["status"] = "booked"
                        for fld in ("train_no", "from_station", "to_station", "depart_time", "carriage", "seat", "seat_class"):
                            if ev[fld]:
                                state[fld] = ev[fld]

            if has_refund:
                state["status"] = "refunded"
            merged_trips.append(state)

    merged_trips.sort(key=lambda t: (t["depart_time"] or "", t["last_ts_ms"]), reverse=True)
    return merged_trips


def _extract_rail_events_from_text(text, *, subject="", fallback_ts_ms=None, source_file=""):
    combined = f"{subject}\n{text}".strip()
    if not combined:
        return []
    # Check if this is a "原G123改签为G125" change notice (single leg transition)
    if re.search(r"原(?:车次)?\s*[GDCZTKYLCS]\d{1,4}.{0,25}?(?:改签为|变更为|新(?:车次)?)\s*[GDCZTKYLCS]\d{1,4}", combined, re.DOTALL):
        ev = _extract_rail_event_from_text(text, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=source_file)
        return [ev] if ev else []

    # Detect multi-train booking/confirmation (e.g. outbound + return in one email/OFD/XML)
    matches = list(_RAIL_TRAIN_RE.finditer(combined))
    distinct_trains = []
    for m in matches:
        tno = m.group(1).upper()
        if tno not in distinct_trains:
            distinct_trains.append(tno)
    if len(distinct_trains) <= 1:
        ev = _extract_rail_event_from_text(text, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=source_file)
        return [ev] if ev else []

    base_ev = _extract_rail_event_from_text(text, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=source_file)
    if not base_ev:
        return []
    out = []
    seen = set()
    for m in matches:
        tno = m.group(1).upper()
        if tno in seen:
            continue
        seen.add(tno)
        win_start = max(0, m.start() - 60)
        win_end = min(len(combined), m.end() + 140)
        snippet = combined[win_start:win_end]
        seg_ev = _extract_rail_event_from_text(
            snippet,
            subject=subject,
            fallback_ts_ms=fallback_ts_ms,
            source_file=source_file,
        )
        if not seg_ev:
            seg_ev = dict(base_ev)
            seg_ev["train_no"] = tno
        else:
            seg_ev["train_no"] = tno
            if not seg_ev["order_no"]:
                seg_ev["order_no"] = base_ev["order_no"]
            if not seg_ev["depart_time"]:
                seg_ev["depart_time"] = base_ev["depart_time"]
            seg_ev["status"] = base_ev["status"]
        out.append(seg_ev)
    return out


def _ingest_rail_attachment(cs, fname, ext, payload, *, fallback_ts_ms, subject=""):
    out = []
    ext_low = ext.lower()
    if ext_low in (".ofd", ".xml"):
        extracted = _extract_ofd_or_xml_text_b2(cs, ext_low, payload)
        if extracted:
            out.extend(_extract_rail_events_from_text(extracted, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low in (".html", ".htm"):
        txt = cs._html_to_text(_decode_bytes_safe(cs, payload))
        out.extend(_extract_rail_events_from_text(txt, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low == ".txt":
        txt = _decode_bytes_safe(cs, payload)
        out.extend(_extract_rail_events_from_text(txt, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low in (".json", ".jsonl", ".ndjson"):
        txt = _decode_bytes_safe(cs, payload)
        if ext_low == ".json":
            try:
                obj = json.loads(txt)
            except ValueError:
                return out
            recs = obj if isinstance(obj, list) else (obj.get("records") or obj.get("trips") or obj.get("items") or [obj] if isinstance(obj, dict) else [])
        else:
            recs = []
            for line in txt.splitlines():
                if line.strip():
                    try:
                        recs.append(json.loads(line))
                    except ValueError:
                        continue
        for rec in recs[:500]:
            ev = _extract_rail_event_from_dict(rec, fallback_ts_ms=fallback_ts_ms, source_file=fname)
            if ev:
                out.append(ev)
    elif ext_low == ".csv":
        txt = _decode_bytes_safe(cs, payload)
        for row in csv.DictReader(io.StringIO(txt)):
            ev = _extract_rail_event_from_dict(row, fallback_ts_ms=fallback_ts_ms, source_file=fname)
            if ev:
                out.append(ev)
    return out


def rail_12306_trips_sync(cs, token="", scope="", *, transport_raw=None):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if _has_uri_scheme(raw_scope) and not raw_scope.lower().startswith(("http://", "https://")):
        raise cs.Failure("destination")

    # Mode 2: Optional Local/LAN Community MCP Bridge (Joooook/12306-mcp)
    if raw_scope.lower().startswith(("http://", "https://")):
        cs._validate_local_or_lan_uri(raw_scope, allow_public_https=False)
        headers = cs._optional_bearer_headers(token)
        cat_row, mcp_tools = cs._mcp_local_handshake_and_catalog(
            "rail-12306-trips",
            raw_scope,
            headers,
            "12306 社区 MCP (Joooook/12306-mcp)",
            transport_raw=transport_raw,
        )
        notice_lines = [
            "",
            "来源说明：用户自运行第三方社区桥接（Joooook/12306-mcp），仅支持本机/局域网只读中转、经停与车次筛选查询。",
            "校验提示：若返回空结果、缺席别或接口报错，请务必前往铁路 12306 官方渠道重新核验。",
        ]
        enhanced_row = cs.entry(
            cat_row[0],
            str(cat_row[1]),
            cat_row[3],
            cat_row[4] + "\n".join(notice_lines),
        )
        return [enhanced_row], mcp_tools

    # Mode 1: Official 12306 Notification Email / OFD / XML / File Import
    files = _collect_local_files(cs, raw_scope, (".eml", ".txt", ".ofd", ".xml", ".json", ".jsonl", ".ndjson", ".csv"))
    events = []
    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".eml":
            raw_bytes = _read_bytes_safe(cs, fpath)
            parsed = _parse_eml_bytes(cs, raw_bytes, fallback_ts_ms=mtime_ms)
            body_evs = _extract_rail_events_from_text(
                parsed["body"],
                subject=parsed["subject"],
                fallback_ts_ms=parsed["ts_ms"],
                source_file=fpath.name,
            )
            events.extend(body_evs)
            for att_name, att_ext, att_bytes in parsed.get("attachments") or []:
                try:
                    att_evs = _ingest_rail_attachment(
                        cs,
                        f"{fpath.name}:{att_name}",
                        att_ext,
                        att_bytes,
                        fallback_ts_ms=parsed["ts_ms"],
                        subject=parsed["subject"],
                    )
                    events.extend(att_evs)
                except cs.Failure:
                    continue
        elif suffix in (".ofd", ".xml"):
            extracted = _extract_ofd_or_xml_text_b2(cs, suffix, _read_bytes_safe(cs, fpath))
            events.extend(_extract_rail_events_from_text(extracted, fallback_ts_ms=mtime_ms, source_file=fpath.name))
        elif suffix == ".txt":
            text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            events.extend(_extract_rail_events_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name))
        else:
            records = cs._load_records_file(fpath, max_bytes=MAX_LOCAL_FILE_BYTES)
            for rec in records[:1000]:
                ev = _extract_rail_event_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if ev:
                    events.append(ev)

    if not events:
        raise cs.Failure("empty")

    merged = _merge_rail_events(events)
    active_count = sum(1 for t in merged if t["status"] in ("booked", "changed"))
    refunded_count = sum(1 for t in merged if t["status"] == "refunded")
    latest_ms = max(t["last_ts_ms"] for t in merged)

    rows = [
        cs.entry(
            "rail-12306-trips:summary",
            str(latest_ms),
            f"12306 我的铁路行程（有效 {active_count} · 已退票 {refunded_count}）",
            "\n".join(
                [
                    "模式：12306 通知邮件与本地文件离线合并（与匿名查票 rail-12306 互补）",
                    f"解析通知数：{len(events)} 份 · 合并后行程：{len(merged)} 段",
                    f"当前有效行程：{active_count} 段 · 已退票行程：{refunded_count} 段",
                    "合并规则：按通知时间合并同订单状态，已退票记录不可被旧购票邮件覆盖恢复；订单号与身份证号已强制脱敏。",
                ]
            ),
            mine=1,
        )
    ]

    for trip in merged[:500]:
        raw_order = trip["order_no"]
        masked_order = _mask_rail_order(raw_order) if raw_order else "未提供"
        status_zh = _RAIL_STATUS_ZH.get(trip["status"], trip["status"])
        route = (
            f"{trip['from_station']} → {trip['to_station']}"
            if (trip["from_station"] and trip["to_station"])
            else (trip["from_station"] or trip["to_station"] or "区间未标注")
        )
        seat_desc = " ".join(p for p in (trip["seat_class"], trip["carriage"], trip["seat"]) if p).strip()
        lines = [
            f"状态：{status_zh} ({trip['status']})",
            f"订单号（脱敏）：{masked_order}",
            f"车次：{trip['train_no'] or '未标注'}",
            f"区间：{route}",
            f"发车时间：{trip['depart_time'] or '未标注'}",
        ]
        if seat_desc:
            lines.append(f"车厢与席位：{seat_desc}")
        lines.append("状态流转：" + " -> ".join(trip["history"][:10]))
        body = _mask_sensitive_text(
            "\n".join(lines), mask_rail_orders=True, extra_secrets=(raw_order,), mask_codes=True
        )
        title = _mask_sensitive_text(
            f"12306 [{status_zh}] · {trip['train_no'] or '车次'} · {route}",
            mask_rail_orders=True,
            extra_secrets=(raw_order,),
            mask_codes=True,
        )
        key_hash = hashlib.sha256(trip["merge_key"].encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"rail-12306-trips:trip:{key_hash}",
                str(trip["last_ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows, None


# ---------------------------------------------------------------------------
# Adapter 4: ctrip-trips (Offline Ctrip Booking Confirmations & Status Merge)
# ---------------------------------------------------------------------------

_CTRIP_STATUS_RANK = {"confirmed": 1, "ticketed": 2, "changed": 3, "cancelled": 4}
_CTRIP_STATUS_ZH = {
    "confirmed": "已确认",
    "ticketed": "已出票",
    "changed": "已改签",
    "cancelled": "已取消",
}
_CTRIP_CAT_ZH = {"flight": "机票", "hotel": "酒店", "train": "火车票", "other": "行程"}
_FLIGHT_NO_RE = re.compile(
    r"(?<![A-Za-z0-9])((?:CA|MU|CZ|HU|ZH|MF|3U|SC|FM|HO|9C|GS|KN|EU|TV|GJ|JD|PN|OQ|8L|G5|QW|UQ|DR|NS|DZ|JR|RY|Y8|LT|CX|HX|KA|SQ|NH|JL|KE|OZ|TG|LH|AF|BA|UA|AA|DL)[0-9]{3,4})(?![A-Za-z0-9])"
)
_CTRIP_ORDER_RE = re.compile(r"(?:订单号|订单编号|Order\s*(?:ID|No\.?))\s*[:：#]?\s*([A-Za-z0-9\-]{6,24})", re.IGNORECASE)


_CTRIP_POLICY_LINE_RE = re.compile(
    r"(?:"
    r"(?:退改规则|退改政策|退改签说明|退改条件|取消政策|Cancellation\s*Policy|Refund\s*Policy|Change\s*Policy)\s*[:：][^\n\r]*|"
    r"cannot\s+be\s+cancell?ed(?:\s+or\s+refunded)?|"
    r"can\s*not\s+be\s+cancell?ed(?:\s+or\s+refunded)?|"
    r"non[- ]?refundable|"
    r"not\s+refundable|"
    r"no\s+refund|"
    r"non[- ]?cancell?able|"
    r"不可取消|"
    r"不可退(?:改|款|票)?|"
    r"不支持(?:取消|退改|退款)|"
    r"(?:可)?免费(?:取消|退改|退票|改签)"
    r")",
    re.IGNORECASE,
)


def _parse_explicit_ctrip_status(raw_status):
    s = str(raw_status or "").strip().lower()
    if not s:
        return None
    if s in ("cancelled", "canceled", "refunded", "已取消", "取消成功", "已退订", "退订成功", "已退票", "退款成功"):
        return "cancelled"
    if s in ("changed", "modified", "rescheduled", "已改签", "改签成功", "已变更", "已修改"):
        return "changed"
    if s in ("ticketed", "issued", "已出票", "出票成功"):
        return "ticketed"
    if s in (
        "confirmed",
        "booked",
        "paid",
        "ok",
        "active",
        "valid",
        "已确认",
        "预订成功",
        "下单成功",
        "待入住",
        "待出行",
    ):
        return "confirmed"
    return None


def _normalize_ctrip_status(raw_status, full_text="", *, subject=""):
    # 1. Explicit structured status ALWAYS wins (never overridden by refund/cancellation policy text)
    explicit = _parse_explicit_ctrip_status(raw_status)
    if explicit is not None:
        return explicit

    # 2. Check email/HTML Subject first for affirmative status cues
    subj = _CTRIP_POLICY_LINE_RE.sub(" ", str(subject or "")).lower()
    if subj.strip():
        if any(
            k in subj
            for k in (
                "取消通知",
                "取消成功",
                "已取消",
                "退订通知",
                "退订成功",
                "退票通知",
                "退票成功",
                "退款通知",
                "booking cancelled",
                "booking canceled",
                "order cancelled",
                "order canceled",
                "cancellation confirmation",
            )
        ):
            return "cancelled"
        if any(k in subj for k in ("改签通知", "改签成功", "已改签", "行程变更", "订单修改", "rescheduled", "itinerary changed")):
            return "changed"
        if any(k in subj for k in ("出票成功", "出票通知", "已出票", "ticketed", "e-ticket")):
            return "ticketed"
        if any(k in subj for k in ("预订确认单", "确认单", "预订成功", "booking confirmed", "booking confirmation")):
            return "confirmed"

    # 3. Strip policy lines & negated clauses before scanning body for affirmative actions
    cleaned = _CTRIP_POLICY_LINE_RE.sub(" ", f"{raw_status or ''} {full_text or ''}").lower()
    if re.search(
        r"(?:订单已取消|状态\s*[:：]\s*已取消|已取消|取消成功|退订成功|已退订|已退票|退票成功|退款成功|"
        r"(?:booking|order|reservation)\s+has\s+been\s+cancell?ed|"
        r"successfully\s+cancell?ed|refund\s+completed|status\s*[:：]\s*cancell?ed)",
        cleaned,
        re.IGNORECASE,
    ):
        return "cancelled"
    if re.search(
        r"(?:订单已改签|状态\s*[:：]\s*已改签|已改签|改签成功|已变更|订单修改成功|行程已变更|"
        r"(?:booking|order|flight)\s+has\s+been\s+(?:changed|rescheduled)|status\s*[:：]\s*(?:changed|rescheduled))",
        cleaned,
        re.IGNORECASE,
    ):
        return "changed"
    if any(k in cleaned for k in ("已出票", "出票成功", "ticket issued", "status: ticketed", "status:ticketed")):
        return "ticketed"
    if any(k in cleaned for k in ("已确认", "预订成功", "下单成功", "确认单", "booking confirmed", "status: confirmed")):
        return "confirmed"
    return "confirmed"


def _detect_ctrip_category(raw_cat, text):
    c = str(raw_cat or "").strip().lower()
    if c in ("flight", "air", "机票", "航班"):
        return "flight"
    if c in ("hotel", "stay", "酒店", "住宿"):
        return "hotel"
    if c in ("train", "rail", "火车", "火车票", "高铁"):
        return "train"
    low = str(text or "").lower()
    if any(k in low for k in ("航班", "机票", "起飞", "航站楼", "flight")) or _FLIGHT_NO_RE.search(text or ""):
        return "flight"
    if any(k in low for k in ("酒店", "入住", "离店", "退房", "房型", "hotel", "check-in")):
        return "hotel"
    if any(k in low for k in ("火车", "高铁", "动车", "车次", "train")) or _RAIL_TRAIN_RE.search(text or ""):
        return "train"
    return "other"


def _extract_ctrip_event_from_text(text, *, subject="", fallback_ts_ms=None, source_file=""):
    combined = f"{subject}\n{text}".strip()
    if not combined:
        return None

    m_ord = _CTRIP_ORDER_RE.search(combined)
    order_id = m_ord.group(1).strip() if m_ord else ""
    cat = _detect_ctrip_category("", combined)
    status = _normalize_ctrip_status("", text, subject=subject)

    flight_no = ""
    train_no = ""
    dep = ""
    arr = ""
    depart_time = ""
    hotel_name = ""
    check_in = ""
    check_out = ""
    room_type = ""

    if cat == "flight":
        m_fl = _FLIGHT_NO_RE.search(combined)
        if m_fl:
            flight_no = m_fl.group(1).upper()
        m_rt = re.search(
            r"(?:航程|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,14})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9]{2,14})",
            combined,
        ) or re.search(
            r"([\u4e00-\u9fffA-Za-z0-9]{2,14})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9]{2,14})",
            combined,
        )
        if m_rt:
            dep, arr = m_rt.group(1).strip(), m_rt.group(2).strip()
        m_tm = re.search(r"(?:起飞时间|出发时间|日期)?\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", combined)
        if m_tm:
            dt_t, _, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
            depart_time = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else m_tm.group(1).strip()
    elif cat == "hotel":
        m_hn = re.search(r"(?:酒店名称|入住酒店|酒店)\s*[:：]\s*([^\n\r，,；;]{2,60})", combined)
        if m_hn:
            hotel_name = m_hn.group(1).strip()
        m_ci = re.search(r"(?:入住日期|入住)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)", combined)
        if m_ci:
            dt_ci, _, d_ci, _ = _parse_local_datetime(m_ci.group(1), default_tz_hours=8)
            check_in = d_ci if dt_ci else m_ci.group(1).strip()
        m_co = re.search(r"(?:离店日期|退房日期|离店|退房)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)", combined)
        if m_co:
            dt_co, _, d_co, _ = _parse_local_datetime(m_co.group(1), default_tz_hours=8)
            check_out = d_co if dt_co else m_co.group(1).strip()
        m_rm = re.search(r"(?:房型|房间类型)\s*[:：]\s*([^\n\r，,；;]{2,40})", combined)
        if m_rm:
            room_type = m_rm.group(1).strip()
    elif cat == "train":
        m_tr = _RAIL_TRAIN_RE.search(combined)
        if m_tr:
            train_no = m_tr.group(1).upper()
        m_rt = re.search(r"([\u4e00-\u9fff]{2,8})站?\s*(?:→|->|—|–|至|开往|-)\s*([\u4e00-\u9fff]{2,8})站?", combined)
        if m_rt:
            dep, arr = m_rt.group(1).rstrip("站"), m_rt.group(2).rstrip("站")
        m_tm = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", combined)
        if m_tm:
            dt_t, _, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
            depart_time = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else m_tm.group(1).strip()

    refund_policy = ""
    m_pol = re.search(
        r"(?:退改规则|退改政策|退改签说明|取消政策|退改条件|Cancellation\s*Policy|Refund\s*Policy)\s*[:：]\s*([^\n\r]{2,160})",
        combined,
        re.IGNORECASE,
    )
    if m_pol:
        refund_policy = _mask_sensitive_text(m_pol.group(1).strip(), extra_secrets=(order_id,), mask_codes=True)
    room_type = _mask_sensitive_text(room_type, extra_secrets=(order_id,), mask_codes=True)
    hotel_name = _mask_sensitive_text(hotel_name, extra_secrets=(order_id,), mask_codes=True)

    if not any((order_id, flight_no, hotel_name, train_no)):
        return None

    event_ts_ms = fallback_ts_ms
    event_iso = ""
    m_ut = re.search(r"(?:更新时间|通知时间|发送时间|确认时间|取消时间)\s*[:：]\s*([0-9T:\-/ +年月日]+)", combined)
    if m_ut:
        dt_u, iso_u, _, _ = _parse_local_datetime(m_ut.group(1).strip(), default_tz_hours=8)
        if dt_u is not None:
            event_ts_ms = int(dt_u.timestamp() * 1000)
            event_iso = iso_u
    if event_ts_ms is None:
        event_ts_ms = int(time.time() * 1000)
    if not event_iso:
        event_iso = datetime.fromtimestamp(event_ts_ms / 1000.0, tz=timezone(timedelta(hours=8))).isoformat(
            timespec="seconds"
        )

    return {
        "order_id": order_id,
        "category": cat,
        "status": status,
        "flight_no": flight_no,
        "train_no": train_no,
        "departure": dep,
        "arrival": arr,
        "depart_time": depart_time,
        "hotel_name": hotel_name,
        "check_in": check_in,
        "check_out": check_out,
        "room_type": room_type,
        "refund_policy": refund_policy,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
    }


def _extract_ctrip_event_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    order_id = str(rec.get("order_id") or rec.get("order_no") or rec.get("订单号") or "").strip()
    cat = _detect_ctrip_category(
        rec.get("category") or rec.get("type") or rec.get("类型"),
        json.dumps(rec, ensure_ascii=False),
    )
    status = _normalize_ctrip_status(
        rec.get("status") or rec.get("state") or rec.get("状态") or "",
        str(rec.get("note") or rec.get("summary") or ""),
        subject=str(rec.get("subject") or rec.get("title") or ""),
    )
    flight_no = str(rec.get("flight_no") or rec.get("flight") or rec.get("航班号") or "").strip().upper()
    train_no = str(rec.get("train_no") or rec.get("train") or rec.get("车次") or "").strip().upper()
    dep = str(rec.get("departure") or rec.get("from") or rec.get("from_station") or rec.get("出发") or "").strip()
    arr = str(rec.get("arrival") or rec.get("to") or rec.get("to_station") or rec.get("到达") or "").strip()
    depart_time = str(rec.get("depart_time") or rec.get("departure_time") or rec.get("起飞时间") or rec.get("发车时间") or "").strip()
    hotel_name = str(rec.get("hotel_name") or rec.get("hotel") or rec.get("酒店名称") or "").strip()
    check_in = str(rec.get("check_in") or rec.get("checkin") or rec.get("入住日期") or "").strip()
    check_out = str(rec.get("check_out") or rec.get("checkout") or rec.get("离店日期") or "").strip()
    room_type = _mask_sensitive_text(
        str(rec.get("room_type") or rec.get("room") or rec.get("房型") or "").strip(),
        extra_secrets=(order_id,),
        mask_codes=True,
    )
    hotel_name = _mask_sensitive_text(hotel_name, extra_secrets=(order_id,), mask_codes=True)
    refund_policy = _mask_sensitive_text(
        str(
            rec.get("refund_policy")
            or rec.get("change_policy")
            or rec.get("cancellation_policy")
            or rec.get("退改规则")
            or rec.get("取消政策")
            or ""
        ).strip(),
        extra_secrets=(order_id,),
        mask_codes=True,
    )

    if not any((order_id, flight_no, hotel_name, train_no)):
        return None

    ut_raw = (
        rec.get("updated_at")
        or rec.get("notified_at")
        or rec.get("sent_at")
        or rec.get("timestamp")
        or rec.get("更新时间")
    )
    dt_u, iso_u, _, _ = _parse_local_datetime(ut_raw, default_tz_hours=8)
    if dt_u is not None:
        event_ts_ms = int(dt_u.timestamp() * 1000)
        event_iso = iso_u
    else:
        event_ts_ms = fallback_ts_ms if fallback_ts_ms is not None else int(time.time() * 1000)
        event_iso = datetime.fromtimestamp(event_ts_ms / 1000.0, tz=timezone(timedelta(hours=8))).isoformat(
            timespec="seconds"
        )

    return {
        "order_id": order_id,
        "category": cat,
        "status": status,
        "flight_no": flight_no,
        "train_no": train_no,
        "departure": dep,
        "arrival": arr,
        "depart_time": depart_time,
        "hotel_name": hotel_name,
        "check_in": check_in,
        "check_out": check_out,
        "room_type": room_type,
        "refund_policy": refund_policy,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
    }


def _extract_ctrip_events_from_text(text, *, subject="", fallback_ts_ms=None, source_file=""):
    """Extract one or more Ctrip events (including multi-segment round-trip/connecting flights)."""
    combined = f"{subject}\n{text}".strip()
    if not combined:
        return []
    base = _extract_ctrip_event_from_text(text, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=source_file)
    if not base:
        return []
    if base["category"] != "flight":
        return [base]

    # Check if text contains multiple distinct flight segments (outbound + return / connections)
    # Exclude single-segment change notices ("原CA1501改签为CA1503")
    if re.search(r"原(?:航班)?\s*[A-Z0-9]{2}\d{3,4}.{0,25}?(?:改签为|变更为|新(?:航班)?)\s*[A-Z0-9]{2}\d{3,4}", combined, re.DOTALL):
        return [base]

    matches = list(_FLIGHT_NO_RE.finditer(combined))
    distinct_flights = []
    for m in matches:
        fno = m.group(1).upper()
        if fno not in distinct_flights:
            distinct_flights.append(fno)
    if len(distinct_flights) <= 1:
        return [base]

    out = []
    seen = set()
    for idx, m in enumerate(matches):
        fno = m.group(1).upper()
        if fno in seen:
            continue
        seen.add(fno)
        # Bound window cleanly to current flight segment (from this flight or slightly before up to next flight)
        win_start = max(0, m.start() - 40)
        next_start = len(combined)
        for m2 in matches[idx + 1:]:
            if m2.group(1).upper() != fno:
                next_start = m2.start()
                break
        win_end = min(next_start, m.end() + 180)
        snippet = combined[win_start:win_end]
        seg = dict(base)
        seg["flight_no"] = fno
        seg["segment_key"] = fno
        m_rt = re.search(
            r"(?:航程|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,14})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9]{2,14})",
            snippet,
        ) or re.search(
            r"([\u4e00-\u9fffA-Za-z0-9]{2,14})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9]{2,14})",
            snippet,
        )
        if m_rt:
            seg["departure"], seg["arrival"] = m_rt.group(1).strip(), m_rt.group(2).strip()
        m_tm = re.search(r"(?:起飞时间|出发时间|日期)?\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", snippet)
        if m_tm:
            dt_t, _, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
            seg["depart_time"] = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else m_tm.group(1).strip()
        out.append(seg)
    return out


def _extract_ctrip_events_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return []
    seg_list = None
    for skey in ("segments", "flights", "legs", "itineraries"):
        if isinstance(rec.get(skey), list) and len(rec.get(skey)) > 0:
            seg_list = rec.get(skey)
            break
    if seg_list:
        out = []
        for idx, s in enumerate(seg_list):
            if not isinstance(s, dict):
                continue
            merged_rec = dict(rec)
            for k in ("segments", "flights", "legs", "itineraries"):
                merged_rec.pop(k, None)
            merged_rec.update(s)
            ev = _extract_ctrip_event_from_dict(merged_rec, fallback_ts_ms=fallback_ts_ms, source_file=source_file)
            if ev:
                if len(seg_list) > 1:
                    ev["segment_key"] = ev["flight_no"] or ev["train_no"] or f"seg{idx + 1}"
                out.append(ev)
        if out:
            return out
    ev = _extract_ctrip_event_from_dict(rec, fallback_ts_ms=fallback_ts_ms, source_file=source_file)
    return [ev] if ev else []


def _merge_ctrip_orders(events):
    """Merge Ctrip booking confirmations by order_id (and segment when multi-segment) with monotonic cancellation precedence.

    Invariant: Once an order has ANY `cancelled` event, earlier `confirmed`/`ticketed`/`changed`
    confirmations imported later MUST NEVER resurrect the cancelled booking.
    """
    # Track order-level cancellations so a single order-wide cancellation cancels all flight segments of that order.
    cancelled_orders = {}
    for ev in events:
        oid = str(ev.get("order_id") or "").strip().upper()
        if oid and ev.get("status") == "cancelled" and not ev.get("segment_key"):
            prev = cancelled_orders.get(oid)
            if prev is None or ev["event_ts_ms"] >= prev["event_ts_ms"]:
                cancelled_orders[oid] = ev

    # Detect orders that actually contain multi-segment events
    multi_seg_orders = {
        str(ev.get("order_id") or "").strip().upper()
        for ev in events
        if ev.get("order_id") and ev.get("segment_key")
    }

    grouped = {}
    for seq, ev in enumerate(events):
        ev_copy = dict(ev)
        ev_copy["_seq"] = seq
        oid = ev_copy["order_id"].upper() if ev_copy["order_id"] else ""
        seg_key = str(ev_copy.get("segment_key") or "").strip().upper()
        if oid and oid in multi_seg_orders:
            # Skip bare order-level cancel event from creating a phantom extra leg if segments exist;
            # it will be propagated to every segment of `oid` below.
            if not seg_key and ev_copy["status"] == "cancelled":
                continue
            key = f"{oid}#SEG:{seg_key or ev_copy['flight_no'] or 'MAIN'}"
        elif oid:
            key = oid
        else:
            key = (
                f"NOORDER:{ev_copy['category']}:{ev_copy['flight_no'] or ev_copy['hotel_name'] or ev_copy['train_no']}:{ev_copy['depart_time'] or ev_copy['check_in']}"
            )
        grouped.setdefault(key, []).append(ev_copy)

    # Propagate order-level cancellation into every segment of that order
    for key, evs in grouped.items():
        if "#SEG:" in key:
            base_oid = key.split("#SEG:", 1)[0]
            if base_oid in cancelled_orders:
                c_ev = dict(cancelled_orders[base_oid])
                c_ev["_seq"] = len(events) + 1
                evs.append(c_ev)

    merged_orders = []
    detail_fields = (
        "category",
        "flight_no",
        "train_no",
        "departure",
        "arrival",
        "depart_time",
        "hotel_name",
        "check_in",
        "check_out",
        "room_type",
        "refund_policy",
    )

    for order_key, evs in grouped.items():
        evs_chrono = sorted(
            evs,
            key=lambda e: (e["event_ts_ms"], _CTRIP_STATUS_RANK.get(e["status"], 1), e["_seq"]),
        )
        base_order_id = order_key.split("#SEG:", 1)[0] if "#SEG:" in order_key else order_key
        state = {
            "order_id": base_order_id if not base_order_id.startswith("NOORDER:") else "",
            "merge_key": order_key,
            "category": "other",
            "status": "confirmed",
            "flight_no": "",
            "train_no": "",
            "departure": "",
            "arrival": "",
            "depart_time": "",
            "hotel_name": "",
            "check_in": "",
            "check_out": "",
            "room_type": "",
            "refund_policy": "",
            "last_ts_ms": evs_chrono[0]["event_ts_ms"],
            "last_iso": evs_chrono[0]["event_iso"],
            "history": [],
        }
        is_cancelled = False
        max_rank = 0

        for ev in evs_chrono:
            st = ev["status"]
            rank = _CTRIP_STATUS_RANK.get(st, 1)
            state["history"].append(f"{ev['event_iso']} {_CTRIP_STATUS_ZH.get(st, st)}")
            if ev["event_ts_ms"] >= state["last_ts_ms"]:
                state["last_ts_ms"] = ev["event_ts_ms"]
                state["last_iso"] = ev["event_iso"]

            if st == "cancelled":
                is_cancelled = True
                state["status"] = "cancelled"
                max_rank = 4
                for fld in detail_fields:
                    if (not state[fld] or state[fld] == "other") and ev[fld]:
                        state[fld] = ev[fld]
            elif is_cancelled:
                # Never resurrect a cancelled order; only backfill missing descriptive metadata.
                for fld in detail_fields:
                    if (not state[fld] or state[fld] == "other") and ev[fld]:
                        state[fld] = ev[fld]
            else:
                if rank >= max_rank:
                    max_rank = rank
                    state["status"] = st
                    for fld in detail_fields:
                        if ev[fld] and not (fld == "category" and ev[fld] == "other" and state[fld] != "other"):
                            state[fld] = ev[fld]
                else:
                    for fld in detail_fields:
                        if (not state[fld] or state[fld] == "other") and ev[fld]:
                            state[fld] = ev[fld]

        if is_cancelled:
            state["status"] = "cancelled"
        merged_orders.append(state)

    merged_orders.sort(key=lambda o: (o["depart_time"] or o["check_in"] or "", o["last_ts_ms"]), reverse=True)
    return merged_orders


def _ingest_ctrip_attachment(cs, fname, ext, payload, *, fallback_ts_ms, subject=""):
    out = []
    ext_low = ext.lower()
    if ext_low in (".ofd", ".xml"):
        extracted = _extract_ofd_or_xml_text_b2(cs, ext_low, payload)
        if extracted:
            out.extend(_extract_ctrip_events_from_text(extracted, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low in (".html", ".htm"):
        txt = cs._html_to_text(_decode_bytes_safe(cs, payload))
        out.extend(_extract_ctrip_events_from_text(txt, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low == ".txt":
        txt = _decode_bytes_safe(cs, payload)
        out.extend(_extract_ctrip_events_from_text(txt, subject=subject, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low in (".json", ".jsonl", ".ndjson"):
        txt = _decode_bytes_safe(cs, payload)
        if ext_low == ".json":
            try:
                obj = json.loads(txt)
            except ValueError:
                return out
            recs = obj if isinstance(obj, list) else (obj.get("orders") or obj.get("trips") or obj.get("items") or [obj] if isinstance(obj, dict) else [])
        else:
            recs = []
            for line in txt.splitlines():
                if line.strip():
                    try:
                        recs.append(json.loads(line))
                    except ValueError:
                        continue
        for rec in recs[:500]:
            out.extend(_extract_ctrip_events_from_dict(rec, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    elif ext_low == ".csv":
        txt = _decode_bytes_safe(cs, payload)
        for row in csv.DictReader(io.StringIO(txt)):
            out.extend(_extract_ctrip_events_from_dict(row, fallback_ts_ms=fallback_ts_ms, source_file=fname))
    return out


def ctrip_trips_sync(cs, scope=""):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if _has_uri_scheme(raw_scope):
        raise cs.Failure("destination")

    files = _collect_local_files(cs, raw_scope, (".eml", ".html", ".htm", ".ofd", ".xml", ".json", ".jsonl", ".ndjson", ".csv"))
    events = []
    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            events.extend(
                _extract_ctrip_events_from_text(
                    parsed["body"],
                    subject=parsed["subject"],
                    fallback_ts_ms=parsed["ts_ms"],
                    source_file=fpath.name,
                )
            )
            for att_name, att_ext, att_bytes in parsed.get("attachments") or []:
                try:
                    events.extend(
                        _ingest_ctrip_attachment(
                            cs,
                            f"{fpath.name}:{att_name}",
                            att_ext,
                            att_bytes,
                            fallback_ts_ms=parsed["ts_ms"],
                            subject=parsed["subject"],
                        )
                    )
                except cs.Failure:
                    continue
        elif suffix in (".ofd", ".xml"):
            extracted = _extract_ofd_or_xml_text_b2(cs, suffix, _read_bytes_safe(cs, fpath))
            events.extend(_extract_ctrip_events_from_text(extracted, fallback_ts_ms=mtime_ms, source_file=fpath.name))
        elif suffix in (".html", ".htm"):
            raw_html = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            text = cs._html_to_text(raw_html)
            events.extend(_extract_ctrip_events_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name))
        else:
            records = cs._load_records_file(fpath, max_bytes=MAX_LOCAL_FILE_BYTES)
            for rec in records[:1000]:
                events.extend(_extract_ctrip_events_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name))

    if not events:
        raise cs.Failure("empty")

    merged = _merge_ctrip_orders(events)
    active_count = sum(1 for o in merged if o["status"] != "cancelled")
    cancelled_count = sum(1 for o in merged if o["status"] == "cancelled")
    latest_ms = max(o["last_ts_ms"] for o in merged)

    rows = [
        cs.entry(
            "ctrip-trips:summary",
            str(latest_ms),
            f"携程我的行程与确认单（有效 {active_count} · 已取消 {cancelled_count}）",
            "\n".join(
                [
                    "模式：携程机票/酒店/火车确认单离线解析（与攻略检索 ctrip-wendao 互补）",
                    f"解析文件/记录：{len(events)} 条 · 合并订单：{len(merged)} 笔",
                    f"有效行程：{active_count} 笔 · 已取消：{cancelled_count} 笔",
                    "合并规则：按订单号合并最新退改与取消状态，已取消订单不可被旧确认单恢复；订单号仅保留尾号脱敏。",
                ]
            ),
            mine=1,
        )
    ]

    for ord_obj in merged[:500]:
        raw_oid = ord_obj["order_id"]
        masked_oid = _mask_order_tail(raw_oid) if raw_oid else "未提供"
        cat_zh = _CTRIP_CAT_ZH.get(ord_obj["category"], "行程")
        status_zh = _CTRIP_STATUS_ZH.get(ord_obj["status"], ord_obj["status"])
        lines = [
            f"品类：{cat_zh} · 状态：{status_zh} ({ord_obj['status']})",
            f"订单尾号：{masked_oid}",
        ]
        headline = cat_zh
        if ord_obj["category"] == "flight":
            route = (
                f"{ord_obj['departure']} → {ord_obj['arrival']}"
                if (ord_obj["departure"] and ord_obj["arrival"])
                else (ord_obj["departure"] or ord_obj["arrival"] or "")
            )
            headline = " ".join(p for p in (ord_obj["flight_no"], route) if p) or "机票行程"
            if ord_obj["flight_no"]:
                lines.append(f"航班号：{ord_obj['flight_no']}")
            if route:
                lines.append(f"航程：{route}")
            if ord_obj["depart_time"]:
                lines.append(f"起飞时间：{ord_obj['depart_time']}")
        elif ord_obj["category"] == "hotel":
            headline = ord_obj["hotel_name"] or "酒店预订"
            if ord_obj["hotel_name"]:
                lines.append(f"酒店：{ord_obj['hotel_name']}")
            if ord_obj["check_in"] or ord_obj["check_out"]:
                lines.append(f"入离日期：{ord_obj['check_in'] or '?'} 至 {ord_obj['check_out'] or '?'}")
            if ord_obj["room_type"]:
                lines.append(f"房型：{ord_obj['room_type']}")
        elif ord_obj["category"] == "train":
            route = (
                f"{ord_obj['departure']} → {ord_obj['arrival']}"
                if (ord_obj["departure"] and ord_obj["arrival"])
                else (ord_obj["departure"] or ord_obj["arrival"] or "")
            )
            headline = " ".join(p for p in (ord_obj["train_no"], route) if p) or "火车行程"
            if ord_obj["train_no"]:
                lines.append(f"车次：{ord_obj['train_no']}")
            if route:
                lines.append(f"区间：{route}")
            if ord_obj["depart_time"]:
                lines.append(f"发车时间：{ord_obj['depart_time']}")

        if ord_obj["refund_policy"]:
            lines.append(f"退改条件：{ord_obj['refund_policy']}")
        lines.append("状态流转：" + " -> ".join(ord_obj["history"][:10]))

        body = _mask_sensitive_text("\n".join(lines), extra_secrets=(raw_oid,), mask_codes=True)
        title = _mask_sensitive_text(
            f"携程{cat_zh} [{status_zh}] · {headline} ({masked_oid})",
            extra_secrets=(raw_oid,),
            mask_codes=True,
        )
        key_hash = hashlib.sha256(ord_obj["merge_key"].encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"ctrip-trips:order:{key_hash}",
                str(ord_obj["last_ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows

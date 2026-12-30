"""Staged Batch D1 Oddot connectors: Travel & Airlines (pure Python 3.12 stdlib only).

Connectors (6):
  - qunar: Offline Qunar flight/hotel confirmations (.eml/.html/.json/.jsonl/.csv/.txt)
           with monotonic cancellation precedence and order-tail masking.
  - tongcheng: Strictly separated Personal Mode (offline confirmations with booked/ticketed/cancelled
               state transitions & cancellation precedence) and Enterprise TMC Mode (official
               tmc.ly.com / open.tmc.ly.com HTTPS MCP or local/LAN TMC proxy, write-tool classification).
  - umetrip: Dedicated RFC 5545 .ics (VEVENT, folded lines) + JSON/CSV flight itinerary parser
             with strict (flight_no, origin, local_date) deduplication and zero fabricated live status.
  - dida-chuxing: Offline Dida Chuxing trip archive parser (.txt/.eml/.csv/.json/.jsonl)
                  with mandatory redaction of Chinese license plates and phone numbers everywhere.
  - air-china: Offline Air China ticketing notifications & e-itinerary receipts (.eml/.txt/.json/
               .csv/.xml/.ofd) with masked 999-****5678 ticket tails and reissue chain linkage.
  - china-southern: Offline China Southern notices & 784- domestic e-itinerary receipts (.eml/.txt/
                    .json/.csv/.xml/.ofd) reconciled by (ticket_tail, date), validating 784 prefix
                    and explicitly flagging agency-issued or international tickets.

Zero third-party imports; must import cleanly under `python3.12 -I -S -B`.
"""

from __future__ import annotations

import csv
import email.parser
import email.policy
import email.utils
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
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo as _ZoneInfo
except Exception:
    _ZoneInfo = None


EXTRA_HOSTS = {
    "tmc.ly.com",
    "open.tmc.ly.com",
}

CLOUD_SERVICES = ()

LOCAL_MCP_BRIDGES_ADD = ("tongcheng",)

ALL_NEW_SERVICES = (
    "qunar",
    "tongcheng",
    "umetrip",
    "dida-chuxing",
    "air-china",
    "china-southern",
)

_TONGCHENG_TMC_HOSTS = {"tmc.ly.com", "open.tmc.ly.com"}

_MAX_HTTP_BYTES = 8 * 1024 * 1024
_MAX_LOCAL_BYTES = 64 * 1024 * 1024
_MAX_TOTAL_DIR_BYTES = 64 * 1024 * 1024
_MAX_OFD_MEMBER_BYTES = 32 * 1024 * 1024
_MAX_OFD_TOTAL_BYTES = 128 * 1024 * 1024
_MAX_DIR_FILES = 500
_MAX_EML_ATTACHMENTS = 10
_MAX_EML_ATTACHMENT_BYTES = 10 * 1024 * 1024
_SAFE_EML_ATTACHMENT_EXTS = (".ofd", ".xml", ".ics", ".html", ".htm", ".txt", ".json", ".csv")
_SAFE_TOKEN_RE = re.compile(r"^[!-~]{6,16384}$")

ADAPTER_SPECS = [
    {
        "id": "qunar",
        "zh": "去哪儿旅行确认单",
        "en": "Qunar Confirmations",
        "scope_zh": "离线导入去哪儿机票与酒店确认单、退改条件并按订单合并取消状态",
        "scope_en": "Offline Qunar flight & hotel confirmations with cancel-first merge",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.qunar.com",
        "portal_zh": "前往去哪儿查看并导出个人确认单邮件",
        "portal_en": "Open Qunar to export personal booking confirmations",
        "symbol": "airplane.departure",
        "accent_group": "teal",
        "live_mcp": None,
        "upstream_refs": [
            "https://www.qunar.com",
        ],
        "kit_files": [
            "一键导入去哪儿确认单.command",
            "sample-qunar.json",
        ],
        "summary_notes": (
            "100% offline parser for user-provided Qunar flight/hotel confirmations "
            "(.eml/.html/.json/.jsonl/.csv/.txt). Masks order IDs to ****1234 and enforces "
            "monotonic cancellation precedence so older confirmations never resurrect cancelled orders."
        ),
    },
    {
        "id": "tongcheng",
        "zh": "同程旅行与商旅",
        "en": "Tongcheng Travel & TMC",
        "scope_zh": "个人行程确认单离线导入，或连接企业同程商旅只读 MCP 通道",
        "scope_en": "Personal offline trip imports or Enterprise Tongcheng TMC MCP",
        "source_type": "local_import_or_enterprise_mcp",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": True,
        "portal_url": "https://tmc.ly.com",
        "portal_zh": "前往同程商旅开放平台或同程旅行订单页",
        "portal_en": "Open Tongcheng TMC Portal or personal orders",
        "symbol": "briefcase.fill",
        "accent_group": "purple",
        "live_mcp": {
            "kind": "enterprise_or_local_mcp",
            "official_hosts": ["tmc.ly.com", "open.tmc.ly.com"],
            "default_local_url": "http://127.0.0.1:8088/mcp",
            "disable_sampling": True,
            "risk_default": "read",
            "write_confirmation_required": True,
        },
        "upstream_refs": [
            "https://tmc.ly.com",
            "https://open.tmc.ly.com",
        ],
        "kit_files": [
            "一键导入同程行程或配置商旅MCP.command",
            "sample-tongcheng.json",
        ],
        "summary_notes": (
            "Dual mode strictly separated: Personal Mode parses offline Tongcheng confirmations "
            "(distinguishing booked/ticketed/cancelled with cancellation precedence); Enterprise TMC "
            "Mode connects read-only to official tmc.ly.com/open.tmc.ly.com or local TMC proxy "
            "with booking/payment tools classified as write."
        ),
    },
    {
        "id": "umetrip",
        "zh": "航旅纵横日历行程",
        "en": "Umetrip Calendar Trips",
        "scope_zh": "解析航旅纵横官方「添加到日历」导出的 .ics 与 JSON/CSV 航班行程",
        "scope_en": "Parse Umetrip calendar .ics, JSON & CSV scheduled flight trips",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.umetrip.com",
        "portal_zh": "了解航旅纵横官方日历行程导出方式",
        "portal_en": "Learn how to export Umetrip calendar itineraries",
        "symbol": "calendar.badge.clock",
        "accent_group": "blue",
        "live_mcp": None,
        "upstream_refs": [
            "https://www.umetrip.com",
        ],
        "kit_files": [
            "一键导入航旅纵横日历ICS.command",
            "sample-umetrip.ics",
        ],
        "summary_notes": (
            "Dedicated RFC 5545 .ics (VEVENT with folded-line unfolding) + JSON/CSV parser for "
            "Umetrip calendar exports. Deduplicates strictly by (flight_no, origin, local_date) "
            "and never fabricates live delay or check-in status."
        ),
    },
    {
        "id": "dida-chuxing",
        "zh": "嘀嗒出行行程归档",
        "en": "Dida Chuxing Archive",
        "scope_zh": "离线归档自选嘀嗒行程与费用，自动强脱敏车牌号与手机号",
        "scope_en": "Offline Dida trips & fares with strict plate and phone redaction",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.didachuxing.com",
        "portal_zh": "了解嘀嗒出行个人行程记录导出说明",
        "portal_en": "View Dida Chuxing personal trip archive guide",
        "symbol": "car.2.fill",
        "accent_group": "blue",
        "live_mcp": None,
        "upstream_refs": [
            "https://www.didachuxing.com",
        ],
        "kit_files": [
            "一键导入嘀嗒出行行程.command",
            "sample-dida-chuxing.json",
        ],
        "summary_notes": (
            "Offline archive parser for user-selected Dida Chuxing trip texts, CSV or JSON files. "
            "Automatically redacts all Chinese license plates ([已隐藏车牌]) and phone numbers "
            "([已隐藏联系方式]) across both structured fields and free text."
        ),
    },
    {
        "id": "air-china",
        "zh": "中国国航电子行程单",
        "en": "Air China E-Itinerary",
        "scope_zh": "离线解析国航出票通知与电子行程单（含 OFD/XML）并关联改签新旧票号",
        "scope_en": "Offline Air China notices & OFD/XML receipts with reissue linking",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.airchina.com.cn",
        "portal_zh": "前往中国国航官网下载电子客票行程单",
        "portal_en": "Open Air China to download e-ticket itineraries",
        "symbol": "airplane.circle.fill",
        "accent_group": "red",
        "live_mcp": None,
        "upstream_refs": [
            "https://www.airchina.com.cn",
        ],
        "kit_files": [
            "一键导入国航电子行程单.command",
            "sample-air-china.json",
        ],
        "summary_notes": (
            "Offline parser for Air China ticketing notifications (.eml/.txt/.json/.csv) and "
            "e-itinerary receipts (.json/.xml/.ofd via stdlib zipfile+ET). Masks tickets to "
            "999-****5678 and links reissued/exchanged ticket chains (原票号 -> 新票号)."
        ),
    },
    {
        "id": "china-southern",
        "zh": "南方航空电子行程单",
        "en": "China Southern E-Itinerary",
        "scope_zh": "离线解析南航出票与 784 行程单（含 OFD/XML），标记代理与国际客票",
        "scope_en": "Offline CZ 784 receipts & notices; flags agency/intl tickets",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.csair.com",
        "portal_zh": "前往南方航空官网下载电子客票行程单",
        "portal_en": "Open China Southern to download e-ticket itineraries",
        "symbol": "airplane.circle.fill",
        "accent_group": "blue",
        "live_mcp": None,
        "upstream_refs": [
            "https://www.csair.com",
        ],
        "kit_files": [
            "一键导入南航电子行程单.command",
            "sample-china-southern.json",
        ],
        "summary_notes": (
            "Offline parser for China Southern notices and 784- e-itinerary receipts (.eml/.txt/"
            ".json/.csv/.xml/.ofd). Reconciles by (ticket_tail, date), validates 784 prefix for "
            "direct domestic e-receipts, and flags agency-issued or international tickets."
        ),
    },
]


# ---------------------------------------------------------------------------
# Shared Local File, Encoding, Email, Date, OFD/XML, Masking & HTTP Helpers
# ---------------------------------------------------------------------------


def _decode_bytes_safe(cs, raw):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _read_bytes_safe(cs, path, *, max_bytes=_MAX_LOCAL_BYTES):
    target = Path(path)
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists() or not target.is_file():
        raise cs.Failure("scope")
    if target.stat().st_size > max_bytes:
        raise cs.Failure("size")
    with target.open("rb") as fp:
        raw = fp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise cs.Failure("size")
    return raw


def _collect_local_files(cs, scope, allowed_exts):
    raw = str(scope or "").strip()
    if not raw:
        raise cs.Failure("scope")
    if raw.lower().startswith(("http://", "https://", "ftp://", "file://")):
        raise cs.Failure("destination")
    target = Path(raw).expanduser()
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")
    if target.is_file():
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        if target.stat().st_size > _MAX_LOCAL_BYTES:
            raise cs.Failure("size")
        return [target]
    if target.is_dir():
        files = []
        total_bytes = 0
        for child in sorted(target.iterdir(), key=lambda p: p.name):
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                continue
            if child.is_file() and child.suffix.lower() in allowed_exts:
                fsize = child.stat().st_size
                if fsize > _MAX_LOCAL_BYTES:
                    raise cs.Failure("size")
                total_bytes += fsize
                if total_bytes > _MAX_TOTAL_DIR_BYTES:
                    raise cs.Failure("size")
                files.append(child)
                if len(files) >= _MAX_DIR_FILES:
                    break
        if not files:
            raise cs.Failure("empty")
        return files
    raise cs.Failure("scope")


def _load_records_local(cs, path, *, max_bytes=_MAX_LOCAL_BYTES):
    file = Path(path)
    text = _decode_bytes_safe(cs, _read_bytes_safe(cs, file, max_bytes=max_bytes))
    suffix = file.suffix.lower()
    if suffix == ".csv":
        return [
            {
                str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k is not None
            }
            for row in csv.DictReader(io.StringIO(text))
        ]
    if suffix in (".jsonl", ".ndjson"):
        out = []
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
            out.append(obj)
        return out
    try:
        parsed = json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if isinstance(parsed, dict):
        for key in (
            "orders",
            "trips",
            "flights",
            "tickets",
            "receipts",
            "itineraries",
            "records",
            "items",
            "data",
            "list",
            "events",
        ):
            val = parsed.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        return [parsed]
    raise cs.Failure("format")


_WINDOWS_TZ_TO_IANA = {
    "CHINA STANDARD TIME": "Asia/Shanghai",
    "TAIPEI STANDARD TIME": "Asia/Taipei",
    "SINGAPORE STANDARD TIME": "Asia/Singapore",
    "TOKYO STANDARD TIME": "Asia/Tokyo",
    "KOREA STANDARD TIME": "Asia/Seoul",
    "SE ASIA STANDARD TIME": "Asia/Bangkok",
    "INDIA STANDARD TIME": "Asia/Kolkata",
    "ARABIAN STANDARD TIME": "Asia/Dubai",
    "GMT STANDARD TIME": "Europe/London",
    "W. EUROPE STANDARD TIME": "Europe/Berlin",
    "ROMANCE STANDARD TIME": "Europe/Paris",
    "CENTRAL EUROPE STANDARD TIME": "Europe/Budapest",
    "CENTRAL EUROPEAN STANDARD TIME": "Europe/Warsaw",
    "E. EUROPE STANDARD TIME": "Europe/Bucharest",
    "RUSSIAN STANDARD TIME": "Europe/Moscow",
    "EASTERN STANDARD TIME": "America/New_York",
    "CENTRAL STANDARD TIME": "America/Chicago",
    "MOUNTAIN STANDARD TIME": "America/Denver",
    "PACIFIC STANDARD TIME": "America/Los_Angeles",
    "ALASKAN STANDARD TIME": "America/Anchorage",
    "HAWAIIAN STANDARD TIME": "Pacific/Honolulu",
    "AUS EASTERN STANDARD TIME": "Australia/Sydney",
    "NEW ZEALAND STANDARD TIME": "Pacific/Auckland",
    "UTC": "UTC",
    "COORDINATED UNIVERSAL TIME": "UTC",
    "GREENWICH STANDARD TIME": "UTC",
}


def _parse_tz_offset(raw_tz, default_hours=8, *, vtimezones=None):
    if raw_tz is None or raw_tz == "":
        sign = "+" if default_hours >= 0 else "-"
        return timezone(timedelta(hours=default_hours)), f"{sign}{abs(default_hours):02d}:00"
    if isinstance(raw_tz, (int, float)) and not isinstance(raw_tz, bool):
        secs = int(raw_tz)
        if abs(secs) <= 24:
            secs *= 3600
        if abs(secs) > 14 * 3600:
            secs = default_hours * 3600
        sign = "+" if secs >= 0 else "-"
        hh, mm = divmod(abs(secs) // 60, 60)
        return timezone(timedelta(seconds=secs)), f"{sign}{hh:02d}:{mm:02d}"
    raw_str = str(raw_tz).strip().strip('"')
    s = raw_str.upper()
    if s in ("Z", "UTC", "GMT"):
        return timezone.utc, "+00:00"
    # 1. Check VTIMEZONE map parsed from the .ics file
    if isinstance(vtimezones, dict):
        vt_off = vtimezones.get(raw_str) or vtimezones.get(s)
        if vt_off:
            return _parse_tz_offset(vt_off, default_hours=default_hours)
    # 2. Windows TZID -> IANA + stdlib zoneinfo (supports DST accurately!)
    iana_name = _WINDOWS_TZ_TO_IANA.get(s, raw_str)
    if _ZoneInfo is not None and "/" in iana_name:
        try:
            zi = _ZoneInfo(iana_name)
            return zi, iana_name
        except Exception:
            pass
    tz_map = {
        "ASIA/SHANGHAI": 8,
        "ASIA/CHONGQING": 8,
        "ASIA/BEIJING": 8,
        "ASIA/HARBIN": 8,
        "ASIA/URUMQI": 8,
        "ASIA/HONG_KONG": 8,
        "ASIA/MACAU": 8,
        "ASIA/TAIPEI": 8,
        "ASIA/SINGAPORE": 8,
        "ASIA/KUALA_LUMPUR": 8,
        "ASIA/TOKYO": 9,
        "ASIA/SEOUL": 9,
        "ASIA/BANGKOK": 7,
        "ASIA/DUBAI": 4,
        "EUROPE/LONDON": 0,
        "EUROPE/PARIS": 1,
        "EUROPE/FRANKFURT": 1,
        "EUROPE/BERLIN": 1,
        "AMERICA/NEW_YORK": -5,
        "AMERICA/CHICAGO": -6,
        "AMERICA/DENVER": -7,
        "AMERICA/LOS_ANGELES": -8,
        "AUSTRALIA/SYDNEY": 10,
        "PACIFIC/AUCKLAND": 12,
        "CHINA STANDARD TIME": 8,
    }
    lookup_key = iana_name.upper()
    if lookup_key in tz_map:
        h = tz_map[lookup_key]
        sign = "+" if h >= 0 else "-"
        return timezone(timedelta(hours=h)), f"{sign}{abs(h):02d}:00"
    m = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])\s*(\d{1,2}):?(\d{2})?", s)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hh = int(m.group(2))
        mm = int(m.group(3) or "0")
        if hh <= 14 and mm < 60:
            return timezone(timedelta(minutes=sign * (hh * 60 + mm))), f"{m.group(1)}{hh:02d}:{mm:02d}"
    sign = "+" if default_hours >= 0 else "-"
    return timezone(timedelta(hours=default_hours)), f"{sign}{abs(default_hours):02d}:00"


def _parse_local_datetime(raw_value, raw_tz=None, *, default_tz_hours=8, vtimezones=None):
    tz_default, _ = _parse_tz_offset(raw_tz, default_hours=default_tz_hours, vtimezones=vtimezones)
    if raw_value is None or isinstance(raw_value, bool):
        return None, "", ""
    if isinstance(raw_value, (int, float)):
        num = float(raw_value)
        if num <= 0 or num != num or num == float("inf"):
            return None, "", ""
        if num >= 10**15:
            sec = num / 1_000_000_000.0
        elif num >= 10**12:
            sec = num / 1_000.0
        else:
            sec = num
        dt = datetime.fromtimestamp(sec, tz=tz_default)
        return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")

    s = str(raw_value).strip()
    if not s:
        return None, "", ""
    if re.fullmatch(r"\d{9,19}(?:\.\d+)?", s):
        return _parse_local_datetime(float(s), raw_tz=raw_tz, default_tz_hours=default_tz_hours)

    m_compact = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?", s, re.IGNORECASE)
    if m_compact:
        y, mo, d = int(m_compact.group(1)), int(m_compact.group(2)), int(m_compact.group(3))
        hh = int(m_compact.group(4) or "0")
        mi = int(m_compact.group(5) or "0")
        ss = int(m_compact.group(6) or "0")
        tz_obj = timezone.utc if m_compact.group(7) else tz_default
        try:
            dt = datetime(y, mo, d, hh, mi, ss, tzinfo=tz_obj)
            return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")
        except ValueError:
            return None, "", ""

    m = re.fullmatch(
        r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})日?(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?",
        s,
    )
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = int(m.group(4) or "0")
        mi = int(m.group(5) or "0")
        ss = int(m.group(6) or "0")
        tz_part = m.group(7)
        tz_obj = _parse_tz_offset(tz_part, default_hours=default_tz_hours)[0] if tz_part else tz_default
        try:
            dt = datetime(y, mo, d, hh, mi, ss, tzinfo=tz_obj)
            return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")
        except ValueError:
            return None, "", ""

    norm = s.replace("Z", "+00:00")
    norm = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", norm)
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        try:
            dt = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError):
            return None, "", ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz_default)
    return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")


def _parse_eml_bytes(cs, raw_bytes, *, fallback_ts_ms=None):
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_bytes)
    subject = str(msg.get("Subject") or "").strip()
    sender = str(msg.get("From") or "").strip()
    raw_date = str(msg.get("Date") or "").strip()
    dt, iso_ts, _ = _parse_local_datetime(raw_date, default_tz_hours=8)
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
                if fext in _SAFE_EML_ATTACHMENT_EXTS and len(attachments) < _MAX_EML_ATTACHMENTS:
                    payload = part.get_payload(decode=True)
                    if payload is not None and 0 < len(payload) <= _MAX_EML_ATTACHMENT_BYTES:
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


def _local_tag(tag):
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


_UNSAFE_XML_DECL_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_XML_PROLOG_ENCODING_RE = re.compile(r"(<\?xml\b[^>]*?)\s+encoding\s*=\s*['\"][^'\"]*['\"]([^>]*\?>)", re.IGNORECASE)


def _decode_xml_bytes_safe(cs, raw_bytes):
    if hasattr(cs, "_decode_xml_text_safe"):
        return cs._decode_xml_text_safe(raw_bytes, allow_doctype=False)
    # Fast null-stripped check catches UTF-16/UTF-32/ASCII/UTF-8 <!DOCTYPE and <!ENTITY
    stripped = raw_bytes.replace(b"\x00", b"")
    if _UNSAFE_XML_DECL_RE.search(stripped.decode("latin-1")):
        raise cs.Failure("format")

    if raw_bytes.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        try:
            text = raw_bytes.decode("utf-32")
        except UnicodeDecodeError:
            raise cs.Failure("format") from None
    elif raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = raw_bytes.decode("utf-16")
        except UnicodeDecodeError:
            raise cs.Failure("format") from None
    elif b"\x00" in raw_bytes[:128]:
        text = None
        for enc in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
            try:
                cand = raw_bytes.decode(enc)
                if "<" in cand:
                    text = cand
                    break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise cs.Failure("format")
    else:
        text = _decode_bytes_safe(cs, raw_bytes)

    if _UNSAFE_XML_DECL_RE.search(text):
        raise cs.Failure("format")
    # Strip encoding="..." from XML prolog so macOS Expat never crashes on GBK/GB2312 XML
    text = _XML_PROLOG_ENCODING_RE.sub(r"\1\2", text, count=1)
    return text


def _normalize_aviation_xml_fields(root):
    """Extract scoped & SAT/CAAC aviation/invoice XML tags cleanly."""
    fields = {}
    lines = []
    values = []
    # Scoped Buyer / Seller / Issuer lookup to avoid flat-tag collisions
    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag in ("SellerInformation", "SellerInfo", "Seller", "Xsf"):
            for ch in elem.iter():
                ct = _local_tag(ch.tag)
                if ct in ("SellerName", "Name", "Mc", "XsfMc") and (ch.text or "").strip():
                    fields.setdefault("IssueChannel", (ch.text or "").strip())
                    break
        elif tag in ("BuyerInformation", "BuyerInfo", "Buyer", "Gmf"):
            for ch in elem.iter():
                ct = _local_tag(ch.tag)
                if ct in ("BuyerName", "Name", "Mc", "GmfMc") and (ch.text or "").strip():
                    fields.setdefault("BuyerName", (ch.text or "").strip())
                    break
        val = (elem.text or "").strip()
        if val:
            if tag not in fields:
                fields[tag] = val
            else:
                fields[tag] = f"{fields[tag]} | {val}"
            lines.append(f"{tag}: {val}")
            values.append(val)
        for ak, av in elem.attrib.items():
            av_clean = str(av or "").strip()
            if av_clean:
                fields.setdefault(ak, av_clean)
                values.append(av_clean)

    # Canonicalize SAT/CAAC electronic aviation e-ticket & OFD invoice tags
    alias_pairs = (
        ("TicketNo", ("ETicketNo", "ElctrnTktNo", "E_TicketNo", "TicketNumber")),
        ("FlightNo", ("FltNo", "FlightNumber", "HBH")),
        ("Origin", ("DptAirport", "DepartureAirport", "DepAirport", "SFZ")),
        ("Destination", ("ArrAirport", "ArrivalAirport", "MDZ")),
        ("TotalAmount", ("TotalTaxIncludedAmount", "TaxInclusiveTotalAmount", "TotalAmount", "Jshj", "Hj")),
        ("FlightDate", ("FltDate", "RideDate", "DepDate", "CJRQ")),
        ("DepartTime", ("DptTime", "DepTime", "QFSJ")),
    )
    for canon, aliases in alias_pairs:
        if not fields.get(canon):
            for al in aliases:
                if fields.get(al):
                    fields[canon] = fields[al]
                    break
    if fields.get("DomesticInternationalIndicator") and not fields.get("DomesticInternational"):
        ind = str(fields["DomesticInternationalIndicator"]).strip().upper()
        if ind in ("I", "INTL", "INTERNATIONAL", "国际", "1"):
            fields["DomesticInternational"] = "international"
        elif ind in ("D", "DOM", "DOMESTIC", "国内", "0"):
            fields["DomesticInternational"] = "domestic"
        else:
            fields["DomesticInternational"] = ind
    return "\n".join(lines), fields, "\n".join(values)


def _extract_ofd_text_and_meta_from_bytes(cs, raw_bytes):
    """3-layer GB/T 33190 OFD parser: Doc_*/Attachs/*.xml -> OFD.xml <CustomData> -> (Y,X)-sorted <TextCode>."""
    if len(raw_bytes) > _MAX_LOCAL_BYTES:
        raise cs.Failure("size")
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            names = zf.namelist()
            actual_total = 0

            def read_member(name):
                nonlocal actual_total
                info = zf.getinfo(name)
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise cs.Failure("size")
                norm_n = info.filename.replace("\\", "/")
                if norm_n.startswith("/") or ".." in [seg for seg in norm_n.split("/") if seg]:
                    raise cs.Failure("format")
                if info.file_size > _MAX_OFD_MEMBER_BYTES:
                    raise cs.Failure("size")
                remaining = _MAX_OFD_TOTAL_BYTES - actual_total
                if remaining <= 0:
                    raise cs.Failure("size")
                limit = min(_MAX_OFD_MEMBER_BYTES, remaining)
                chunks = []
                member_read = 0
                with zf.open(info, "r") as fp:
                    while True:
                        to_read = min(65536, limit - member_read + 1)
                        buf = fp.read(to_read)
                        if not buf:
                            break
                        member_read += len(buf)
                        actual_total += len(buf)
                        if member_read > _MAX_OFD_MEMBER_BYTES or actual_total > _MAX_OFD_TOTAL_BYTES:
                            raise cs.Failure("size")
                        chunks.append(buf)
                return b"".join(chunks)

            custom = {}
            text_parts = []

            # Layer 1 (Highest fidelity): Doc_*/Attachs/*.xml (original_invoice.xml / Attachments.xml / e-ticket XML)
            attach_xmls = sorted(
                n for n in names
                if n.lower().endswith(".xml")
                and (
                    "/attachs/" in n.replace("\\", "/").lower()
                    or n.replace("\\", "/").lower().startswith("attachs/")
                    or "original_invoice" in n.lower()
                )
            )
            for af in attach_xmls[:20]:
                raw_af = read_member(af)
                af_text = _decode_xml_bytes_safe(cs, raw_af)
                try:
                    aroot = ET.fromstring(af_text)
                except ET.ParseError:
                    continue
                alines, afields, _ = _normalize_aviation_xml_fields(aroot)
                for k, v in afields.items():
                    if k and v and k not in custom:
                        custom[k] = v
                if alines:
                    text_parts.append(alines)

            # Layer 2: OFD.xml <CustomData>
            ofd_xml_name = next((n for n in names if n.lower() == "ofd.xml"), None)
            if ofd_xml_name:
                raw_ofd = read_member(ofd_xml_name)
                ofd_text = _decode_xml_bytes_safe(cs, raw_ofd)
                ofd_root = ET.fromstring(ofd_text)
                for elem in ofd_root.iter():
                    if _local_tag(elem.tag) == "CustomData":
                        k = elem.attrib.get("Name", "").strip()
                        v = (elem.text or "").strip()
                        if k and v and k not in custom:
                            custom[k] = v

            # Layer 3: Visual (Y, X) coordinate-sorted <ofd:TextCode> lines
            content_files = sorted(
                n for n in names if re.search(r"pages/[^/]+/content\.xml$", n, re.IGNORECASE)
            )
            if not content_files:
                content_files = sorted(n for n in names if n.lower().endswith("content.xml"))
            if not content_files and not custom and not text_parts:
                raise cs.Failure("format")

            for cf in content_files[:30]:
                raw_cf = read_member(cf)
                cf_text = _decode_xml_bytes_safe(cs, raw_cf)
                croot = ET.fromstring(cf_text)
                spans = []
                seq_idx = 0
                for elem in croot.iter():
                    if _local_tag(elem.tag) == "TextCode" and elem.text:
                        t = elem.text.strip()
                        if not t:
                            continue
                        seq_idx += 1
                        has_coords = ("Y" in elem.attrib) or ("X" in elem.attrib)
                        try:
                            y = float(elem.attrib.get("Y", str(seq_idx * 10.0)))
                        except ValueError:
                            y = float(seq_idx * 10.0)
                        try:
                            x = float(elem.attrib.get("X", "0"))
                        except ValueError:
                            x = 0.0
                        spans.append((has_coords, y, x, seq_idx, t))
                if spans:
                    if any(s[0] for s in spans):
                        spans.sort(key=lambda s: (round(s[1], 1), round(s[2], 1), s[3]))
                        cur_y = None
                        cur_line = []
                        for _, y, _, _, txt in spans:
                            if cur_y is None or abs(y - cur_y) <= 1.8:
                                cur_line.append(txt)
                                if cur_y is None:
                                    cur_y = y
                            else:
                                text_parts.append(" ".join(cur_line))
                                cur_line = [txt]
                                cur_y = y
                        if cur_line:
                            text_parts.append(" ".join(cur_line))
                    else:
                        for _, _, _, _, txt in spans:
                            text_parts.append(txt)
    except cs.Failure:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, ET.ParseError, KeyError, RuntimeError, EOFError):
        raise cs.Failure("format") from None

    return "\n".join(p for p in text_parts if p), custom


def _extract_ofd_text_and_meta(cs, path):
    if isinstance(path, (bytes, bytearray)):
        return _extract_ofd_text_and_meta_from_bytes(cs, bytes(path))
    raw_bytes = _read_bytes_safe(cs, path)
    return _extract_ofd_text_and_meta_from_bytes(cs, raw_bytes)


def _extract_xml_text_and_fields_from_bytes(cs, raw_bytes):
    text_xml = _decode_xml_bytes_safe(cs, raw_bytes)
    try:
        root = ET.fromstring(text_xml)
    except ET.ParseError:
        raise cs.Failure("format") from None
    return _normalize_aviation_xml_fields(root)


def _extract_xml_text_and_fields(cs, path):
    if isinstance(path, (bytes, bytearray)):
        return _extract_xml_text_and_fields_from_bytes(cs, bytes(path))
    raw_bytes = _read_bytes_safe(cs, path)
    return _extract_xml_text_and_fields_from_bytes(cs, raw_bytes)


# ---------------------------------------------------------------------------
# Privacy & Masking Helpers
# ---------------------------------------------------------------------------

_CN_ID_RE = re.compile(
    r"(?<!\d)([1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?!\d)"
)
_CN_ID_LABELED_RE = re.compile(
    r"((?:身份证号?|证件号?|证件号码|护照号?|ID\s*No\.?|Passport)\s*[:：]?\s*)([A-Za-z0-9]{8,20})",
    re.IGNORECASE,
)
_CN_PHONE_RE = re.compile(r"(?<!\d)(?:(?:\+|00)86[\s\-.]?)?(1[3-9]\d)[\s\-.]?\d{4}[\s\-.]?(\d{4})(?!\d)")
_CN_PHONE_FULL_REDACT_RE = re.compile(
    r"(?<!\d)(?:"
    r"(?:(?:\+|00)86[\s\-.]?)?1[3-9]\d[\s\-.]?\d{4}[\s\-.]?\d{4}"
    r"|(?:(?:\+|00)86[\s\-.]?)?1[3-9]\d[\s\-.]?\*{3,5}[\s\-.]?\d{3,4}"
    r"|(?:400|800)[\s\-.]?\d{3}[\s\-.]?\d{4}"
    r"|0(?:10|2\d|[3-9]\d{2})[\s\-.]\d{7,8}"
    r")(?!\d)"
)
_CN_LANDLINE_LABELED_RE = re.compile(
    r"((?:电话|联系电话|司机电话|车主电话|联系方式|手机号?|Phone|Tel)\s*[:：]?\s*)(?:(?:\+|00)86[\s\-.]?)?(?:1[3-9]\d[\s\-.]?[\d*]{3,5}[\s\-.]?\d{3,4}|(?:400|800)[\s\-.]?\d{3}[\s\-.]?\d{4}|0\d{2,3}[\s\-.]?\d{7,8})",
    re.IGNORECASE,
)
_CN_LICENSE_PLATE_RE = re.compile(
    r"[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼]"
    r"[A-Za-z][·•・.\-\s_]?"
    r"(?:(?=[A-Za-z0-9*]*[\d*])(?:[A-Za-z0-9*]{5,6}|[A-Za-z0-9*]{4}[挂学警港澳使领]))"
)
_ETICKET_13_RE = re.compile(r"(?<!\d)(\d{3})[-\s]?(\d{10})(?!\d)")


def _mask_cn_id(raw_id):
    s = str(raw_id or "").strip()
    if len(s) >= 8:
        return s[:4] + "*" * (len(s) - 8) + s[-4:]
    return "****"


def _mask_order_tail(order_no):
    s = str(order_no or "").strip()
    if not s:
        return ""
    alnum = re.sub(r"\s+", "", s)
    if len(alnum) <= 4:
        return "****"
    return "****" + alnum[-4:]


def _normalize_ticket_digits(raw_ticket):
    s = str(raw_ticket or "").strip()
    if not s:
        return ""
    m = _ETICKET_13_RE.search(s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m_masked = re.search(r"(\d{3})[-\s]?\*+(\d{4})", s)
    if m_masked:
        return f"{m_masked.group(1)}-****{m_masked.group(2)}"
    m_tail = re.search(r"\*+(\d{4})", s)
    if m_tail:
        return f"****{m_tail.group(1)}"
    digits = re.sub(r"[^0-9]", "", s)
    if len(digits) == 13:
        return f"{digits[:3]}-{digits[3:]}"
    return s


def _mask_ticket_number(ticket_no):
    norm = _normalize_ticket_digits(ticket_no)
    if not norm:
        return ""
    m = re.fullmatch(r"(\d{3})-(\d{10})", norm)
    if m:
        return f"{m.group(1)}-****{m.group(2)[-4:]}"
    m_masked = re.fullmatch(r"(\d{3})-\*+(\d{4})", norm)
    if m_masked:
        return f"{m_masked.group(1)}-****{m_masked.group(2)}"
    if re.fullmatch(r"\*+\d{4}", norm):
        return f"****{norm[-4:]}"
    digits = re.sub(r"[^0-9]", "", norm)
    if len(digits) >= 4:
        return f"****{digits[-4:]}"
    return "****"


def _ticket_tail_4(ticket_no):
    norm = _normalize_ticket_digits(ticket_no)
    m = re.search(r"(\d{4})$", norm)
    return m.group(1) if m else ""


def _ticket_prefix_3(ticket_no):
    norm = _normalize_ticket_digits(ticket_no)
    m = re.match(r"^(\d{3})-", norm)
    return m.group(1) if m else ""


def _mask_sensitive_text(text, *, extra_secrets=(), extra_tickets=()):
    out = str(text or "")
    for raw_tkt in extra_tickets:
        s = str(raw_tkt or "").strip()
        if not s:
            continue
        masked_t = _mask_ticket_number(s)
        compact = s.replace("-", "").replace(" ", "")
        for variant in {s, compact, _normalize_ticket_digits(s)}:
            if len(variant) >= 8 and "*" not in variant:
                out = out.replace(variant, masked_t)
    for secret in extra_secrets:
        s = str(secret or "").strip()
        if len(s) >= 6 and "*" not in s:
            out = out.replace(s, _mask_order_tail(s))
    out = _ETICKET_13_RE.sub(lambda m: f"{m.group(1)}-****{m.group(2)[-4:]}", out)
    out = _CN_ID_RE.sub(lambda m: _mask_cn_id(m.group(1)), out)
    out = _CN_ID_LABELED_RE.sub(lambda m: m.group(1) + _mask_cn_id(m.group(2)), out)
    out = _CN_PHONE_RE.sub(r"\1****\2", out)
    return out


def _redact_dida_privacy(text, *, extra_secrets=()):
    """Strictly redact ALL Chinese license plates and phone numbers for Dida Chuxing."""
    out = str(text or "")
    for secret in extra_secrets:
        s = str(secret or "").strip()
        if len(s) >= 6 and "*" not in s:
            out = out.replace(s, _mask_order_tail(s))
    out = _CN_LICENSE_PLATE_RE.sub("[已隐藏车牌]", out)
    out = _CN_PHONE_FULL_REDACT_RE.sub("[已隐藏联系方式]", out)
    out = _CN_LANDLINE_LABELED_RE.sub(r"\1[已隐藏联系方式]", out)
    out = _CN_ID_RE.sub(lambda m: _mask_cn_id(m.group(1)), out)
    out = _CN_ID_LABELED_RE.sub(lambda m: m.group(1) + _mask_cn_id(m.group(2)), out)
    return out


def _parse_amount(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return None if (fval != fval or fval in (float("inf"), float("-inf"))) else round(fval, 2)
    s = str(val).strip()
    if not s:
        return None
    m = re.search(r"([+-]?\d[\d,]*(?:\.\d{1,2})?)", s)
    if not m:
        return None
    try:
        return round(float(m.group(1).replace(",", "")), 2)
    except ValueError:
        return None


def _format_cny(val):
    if val is None:
        return ""
    return f"¥{val:.2f}"


# ---------------------------------------------------------------------------
# Airline & Flight Pattern Helpers
# ---------------------------------------------------------------------------

_FLIGHT_NO_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"(?:CA|MU|CZ|HU|ZH|MF|3U|SC|FM|HO|9C|GS|KN|EU|TV|GJ|JD|PN|OQ|8L|G5|QW|UQ|DR|NS|DZ|JR|RY|Y8|LT|BK|GX|FU|AQ|9H|CN|"
    r"CX|HX|KA|NX|BR|CI|SQ|NH|JL|KE|OZ|TG|LH|AF|BA|UA|AA|DL|EK|QR|EY|KL|LX|OS|TK|QF|AC)"
    r"[0-9]{3,4}"
    r")(?![A-Za-z0-9])"
)
_ORDER_ID_RE = re.compile(
    r"(?:订单号|订单编号|预订号|Order\s*(?:ID|No\.?)|Booking\s*(?:Ref|No\.?))\s*[:：#]?\s*([A-Za-z0-9\-]{6,28})",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Adapter 1: qunar (Offline Qunar Booking Confirmations & Cancel-First Merge)
# ---------------------------------------------------------------------------

_QUNAR_STATUS_RANK = {"confirmed": 1, "ticketed": 2, "changed": 3, "cancelled": 4}
_QUNAR_STATUS_ZH = {
    "confirmed": "已确认",
    "ticketed": "已出票",
    "changed": "已改签",
    "cancelled": "已取消",
}
_QUNAR_CAT_ZH = {"flight": "机票", "hotel": "酒店", "other": "行程"}


_POLICY_CLAUSE_RE = re.compile(
    r"(?:退改规则|退改政策|退改签规则|退改签说明|退改说明|退改条件|退票规则|退票规定|退票说明|"
    r"取消政策|取消规则|取消说明|退款规则|退款说明|改签规则|变更规则|温馨提示|注意事项|"
    r"cancellation\s*policy|refund\s*policy|change\s*policy|terms\s*(?:&|and)\s*conditions)"
    r"\s*[:：][^\n\r]*",
    re.IGNORECASE,
)
_NEGATED_CONDITIONAL_STATUS_RE = re.compile(
    r"(?:"
    r"(?:不可|不能|不支持|无法|禁止|免费|可免费|可随时|随时可|允许|如需|如果|若需?|如因|一旦|逾期)"
    r"[^\n\r，。；,;]{0,12}(?:取消|退订|退票|退款|退改|改签|变更)"
    r"|(?:起飞前|入住前?|入住当日|入住当天|出发前|开车前)[^\n\r，。；,;]{0,18}(?:取消|退订|退票|退款|退改|改签|变更)"
    r"|(?:取消|退订|退票|退款|退改|改签)(?:将收取|收取|扣收|按比例|手续费|规则|政策|条件|说明)"
    r"|(?:预计|将在|约)[^\n\r，。；,;]{0,12}出票"
    r"|non[-\s]?(?:refundable|cancell?able|changeable)"
    r"|cannot\s+be\s+(?:cancell?ed|refunded|changed|modified)(?:\s+(?:or|and)\s+(?:cancell?ed|refunded|changed|modified))*"
    r"|not\s+(?:refundable|cancell?able|changeable)"
    r"|free\s+cancell?ation"
    r"|if\s+(?:you\s+)?(?:cancel|refund|change)[^\n\r.,;]{0,40}"
    r")",
    re.IGNORECASE,
)
_EXPLICIT_STATUS_LINE_RE = re.compile(r"(?:订单状态|客票状态|行程状态|状态|Status)\s*[:：]\s*([^\n\r]{1,40})", re.IGNORECASE)


def _strip_policy_and_negations(text):
    cleaned = _POLICY_CLAUSE_RE.sub(" ", str(text or ""))
    cleaned = _NEGATED_CONDITIONAL_STATUS_RE.sub(" ", cleaned)
    return cleaned


def _parse_qunar_structured_status(val):
    s = str(val or "").strip().lower()
    if not s:
        return None
    if any(k in s for k in ("待出票", "未出票", "出票中", "等待出票", "pending", "awaiting")):
        return "confirmed"
    if any(k in s for k in ("已取消", "取消成功", "退订成功", "已退订", "已退票", "退票成功", "退款成功", "cancelled", "canceled", "refunded")) or s == "取消":
        return "cancelled"
    if any(k in s for k in ("已改签", "改签成功", "已变更", "changed", "modified", "rescheduled")) or s == "改签":
        return "changed"
    if any(k in s for k in ("已出票", "出票成功", "出票完成", "ticketed", "issued")) or s == "出票":
        return "ticketed"
    if any(k in s for k in ("已确认", "预订成功", "已预订", "下单成功", "确认单", "confirmed", "booked", "reserved")) or s in ("确认", "预订"):
        return "confirmed"
    return None


def _normalize_qunar_status(raw_status, full_text=""):
    # 1. Trust explicit structured status first!
    explicit = _parse_qunar_structured_status(raw_status)
    if explicit is not None:
        return explicit

    # 2. Check explicit Status: line in free text before scanning body
    cleaned = _strip_policy_and_negations(full_text)
    m_st = _EXPLICIT_STATUS_LINE_RE.search(cleaned)
    if m_st:
        parsed_line = _parse_qunar_structured_status(m_st.group(1))
        if parsed_line is not None:
            return parsed_line

    # 3. Infer from policy-stripped, negation-stripped free text using affirmative cues only
    low = cleaned.lower()
    if any(
        k in low
        for k in (
            "已取消",
            "取消成功",
            "订单取消成功",
            "退订成功",
            "已退订",
            "已退票",
            "退票成功",
            "退款成功",
            "order cancelled",
            "order canceled",
            "booking cancelled",
            "booking canceled",
            "has been cancelled",
            "has been canceled",
            "has been refunded",
        )
    ):
        return "cancelled"
    if any(
        k in low
        for k in (
            "已改签",
            "改签成功",
            "已变更",
            "航班变更通知",
            "行程变更通知",
            "订单修改成功",
            "rescheduled",
            "booking changed",
            "flight changed",
        )
    ):
        return "changed"
    if any(k in low for k in ("已出票", "出票成功", "出票完成", "ticket issued", "successfully ticketed")):
        return "ticketed"
    if any(k in low for k in ("已确认", "预订成功", "已预订", "下单成功", "确认单", "booking confirmed", "confirmed", "booked")):
        return "confirmed"
    return "confirmed"


def _detect_qunar_category(raw_cat, text):
    c = str(raw_cat or "").strip().lower()
    if c in ("flight", "air", "机票", "航班"):
        return "flight"
    if c in ("hotel", "stay", "酒店", "住宿"):
        return "hotel"
    cleaned = _strip_policy_and_negations(text)
    low = cleaned.lower()
    # Check hotel indicators BEFORE generic policy mentions of "航班"
    hotel_strong = any(
        k in low for k in ("酒店名称", "入住酒店", "入住日期", "离店日期", "退房日期", "房型", "大床房", "双床房", "check-in", "check-out", "hotel")
    )
    flight_strong = bool(_FLIGHT_NO_RE.search(cleaned)) or any(
        k in low for k in ("航班号", "机票", "电子客票", "起飞时间", "航站楼", "flight_no", "flight number")
    )
    if hotel_strong and not flight_strong:
        return "hotel"
    if flight_strong and not hotel_strong:
        return "flight"
    if "酒店" in low or "入住" in low or "退房" in low:
        return "hotel"
    if "航班" in low or "起飞" in low or "flight" in low:
        return "flight"
    return "other"


def _extract_qunar_event_from_text(text, *, subject="", fallback_ts_ms=None, source_file=""):
    combined = f"{subject}\n{text}".strip()
    if not combined:
        return None

    m_ord = _ORDER_ID_RE.search(combined)
    order_id = m_ord.group(1).strip() if m_ord else ""
    cat = _detect_qunar_category("", combined)
    status = _normalize_qunar_status("", combined)

    segments = []
    flight_no = ""
    dep = ""
    arr = ""
    depart_time = ""
    arrive_time = ""
    hotel_name = ""
    check_in = ""
    check_out = ""
    room_type = ""

    if cat == "flight":
        # Check for multi-segment flights (e.g. outbound + return or connecting legs)
        is_single_change = bool(
            re.search(
                r"原(?:航班)?\s*[A-Z0-9]{2}\d{3,4}.{0,25}?(?:改签为|变更为|新(?:航班)?)\s*[A-Z0-9]{2}\d{3,4}",
                combined,
                re.DOTALL,
            )
        )
        fl_matches = list(_FLIGHT_NO_RE.finditer(combined))
        distinct_fls = []
        for m in fl_matches:
            fno = m.group(1).upper()
            if fno not in distinct_fls:
                distinct_fls.append(fno)

        if len(distinct_fls) > 1 and not is_single_change:
            seen_fls = set()
            for idx_m, m in enumerate(fl_matches):
                fno = m.group(1).upper()
                if fno in seen_fls:
                    continue
                seen_fls.add(fno)
                w_start = max(0, m.start() - 40)
                next_s = len(combined)
                for m2 in fl_matches[idx_m + 1 :]:
                    if m2.group(1).upper() != fno:
                        next_s = m2.start()
                        break
                w_end = min(next_s, m.end() + 180)
                snip = combined[w_start:w_end]
                s_dep, s_arr, s_tm, s_at = "", "", "", ""
                m_rt = re.search(
                    r"(?:航程|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
                    snip,
                ) or re.search(
                    r"([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
                    snip,
                )
                if m_rt:
                    s_dep, s_arr = m_rt.group(1).strip(), m_rt.group(2).strip()
                m_tm = re.search(
                    r"(?:起飞时间|出发时间|日期)?\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})",
                    snip,
                )
                if m_tm:
                    dt_t, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
                    s_tm = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else m_tm.group(1).strip()
                m_at = re.search(
                    r"(?:到达时间|降落时间)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2}|\d{1,2}:\d{2})",
                    snip,
                )
                if m_at:
                    s_at = m_at.group(1).strip()
                segments.append(
                    {
                        "flight_no": fno,
                        "departure": s_dep,
                        "arrival": s_arr,
                        "depart_time": s_tm,
                        "arrive_time": s_at,
                    }
                )
            if segments:
                flight_no = segments[0]["flight_no"]
                dep = segments[0]["departure"]
                arr = segments[0]["arrival"]
                depart_time = segments[0]["depart_time"]
                arrive_time = segments[0]["arrive_time"]
        else:
            m_fl = _FLIGHT_NO_RE.search(combined)
            if m_fl:
                flight_no = m_fl.group(1).upper()
            m_rt = re.search(
                r"(?:航程|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
                combined,
            ) or re.search(
                r"([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
                combined,
            )
            if m_rt:
                dep, arr = m_rt.group(1).strip(), m_rt.group(2).strip()
            m_tm = re.search(
                r"(?:起飞时间|出发时间|日期)?\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})",
                combined,
            )
            if m_tm:
                dt_t, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
                depart_time = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else m_tm.group(1).strip()
            m_at = re.search(
                r"(?:到达时间|降落时间)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2}|\d{1,2}:\d{2})",
                combined,
            )
            if m_at:
                arrive_time = m_at.group(1).strip()
            if flight_no or dep or arr:
                segments.append(
                    {
                        "flight_no": flight_no,
                        "departure": dep,
                        "arrival": arr,
                        "depart_time": depart_time,
                        "arrive_time": arrive_time,
                    }
                )
    elif cat == "hotel":
        m_hn = re.search(r"(?:酒店名称|入住酒店|酒店)\s*[:：]\s*([^\n\r，,；;]{2,60})", combined)
        if m_hn:
            hotel_name = m_hn.group(1).strip()
        m_ci = re.search(r"(?:入住日期|入住)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)", combined)
        if m_ci:
            dt_ci, _, d_ci = _parse_local_datetime(m_ci.group(1), default_tz_hours=8)
            check_in = d_ci if dt_ci else m_ci.group(1).strip()
        m_co = re.search(r"(?:离店日期|退房日期|离店|退房)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)", combined)
        if m_co:
            dt_co, _, d_co = _parse_local_datetime(m_co.group(1), default_tz_hours=8)
            check_out = d_co if dt_co else m_co.group(1).strip()
        m_rm = re.search(r"(?:房型|房间类型)\s*[:：]\s*([^\n\r，,；;]{2,40})", combined)
        if m_rm:
            room_type = m_rm.group(1).strip()

    refund_policy = ""
    m_pol = re.search(
        r"(?:退改规则|退改政策|退改签规则|退改签说明|取消政策|退改条件)\s*[:：]\s*([^\n\r]{2,180})",
        combined,
    )
    if m_pol:
        refund_policy = m_pol.group(1).strip()

    if not any((order_id, flight_no, hotel_name, segments)):
        return None

    event_ts_ms = fallback_ts_ms
    event_iso = ""
    m_ut = re.search(r"(?:更新时间|通知时间|发送时间|确认时间|取消时间|改签时间)\s*[:：]\s*([0-9T:\-/ +年月日]+)", combined)
    if m_ut:
        dt_u, iso_u, _ = _parse_local_datetime(m_ut.group(1).strip(), default_tz_hours=8)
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
        "departure": dep,
        "arrival": arr,
        "depart_time": depart_time,
        "arrive_time": arrive_time,
        "segments": segments,
        "hotel_name": hotel_name,
        "check_in": check_in,
        "check_out": check_out,
        "room_type": room_type,
        "refund_policy": refund_policy,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
    }


def _nonempty_values_text(rec):
    parts = []
    for v in rec.values():
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict):
                    parts.extend(str(iv).strip() for iv in item.values() if isinstance(iv, str) and iv.strip())
                elif isinstance(item, str) and item.strip():
                    parts.append(item.strip())
    return " ".join(parts)


def _extract_qunar_event_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    order_id = str(rec.get("order_id") or rec.get("order_no") or rec.get("订单号") or "").strip()
    cat = _detect_qunar_category(
        rec.get("category") or rec.get("type") or rec.get("类型"),
        _nonempty_values_text(rec),
    )
    status = _normalize_qunar_status(
        rec.get("status") or rec.get("state") or rec.get("状态") or "",
        str(rec.get("note") or rec.get("summary") or rec.get("event") or ""),
    )

    segments = []
    raw_segs = rec.get("segments")
    if isinstance(raw_segs, list):
        for seg in raw_segs:
            if not isinstance(seg, dict):
                continue
            segments.append(
                {
                    "flight_no": str(seg.get("flight_no") or seg.get("flight") or seg.get("航班号") or "").strip().upper(),
                    "departure": str(seg.get("departure") or seg.get("origin") or seg.get("from") or seg.get("出发") or "").strip(),
                    "arrival": str(seg.get("arrival") or seg.get("destination") or seg.get("to") or seg.get("到达") or "").strip(),
                    "depart_time": str(seg.get("depart_time") or seg.get("departure_time") or seg.get("起飞时间") or "").strip(),
                    "arrive_time": str(seg.get("arrive_time") or seg.get("arrival_time") or seg.get("到达时间") or "").strip(),
                }
            )

    flight_no = str(rec.get("flight_no") or rec.get("flight") or rec.get("航班号") or "").strip().upper()
    dep = str(rec.get("departure") or rec.get("origin") or rec.get("from") or rec.get("出发") or "").strip()
    arr = str(rec.get("arrival") or rec.get("destination") or rec.get("to") or rec.get("到达") or "").strip()
    depart_time = str(rec.get("depart_time") or rec.get("departure_time") or rec.get("起飞时间") or "").strip()
    arrive_time = str(rec.get("arrive_time") or rec.get("arrival_time") or rec.get("到达时间") or "").strip()
    if segments and not flight_no:
        flight_no = segments[0]["flight_no"]
        dep = dep or segments[0]["departure"]
        arr = arr or segments[0]["arrival"]
        depart_time = depart_time or segments[0]["depart_time"]
        arrive_time = arrive_time or segments[0]["arrive_time"]
    elif not segments and (flight_no or dep or arr) and cat == "flight":
        segments.append(
            {
                "flight_no": flight_no,
                "departure": dep,
                "arrival": arr,
                "depart_time": depart_time,
                "arrive_time": arrive_time,
            }
        )

    hotel_name = str(rec.get("hotel_name") or rec.get("hotel") or rec.get("酒店名称") or "").strip()
    check_in = str(rec.get("check_in") or rec.get("checkin") or rec.get("入住日期") or "").strip()
    check_out = str(rec.get("check_out") or rec.get("checkout") or rec.get("离店日期") or "").strip()
    room_type = str(rec.get("room_type") or rec.get("room") or rec.get("房型") or "").strip()
    refund_policy = str(
        rec.get("refund_policy")
        or rec.get("change_policy")
        or rec.get("cancellation_policy")
        or rec.get("退改规则")
        or rec.get("退改条件")
        or rec.get("取消政策")
        or ""
    ).strip()

    if not any((order_id, flight_no, hotel_name, segments)):
        return None

    ut_raw = (
        rec.get("updated_at")
        or rec.get("notified_at")
        or rec.get("sent_at")
        or rec.get("timestamp")
        or rec.get("更新时间")
    )
    dt_u, iso_u, _ = _parse_local_datetime(ut_raw, default_tz_hours=8)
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
        "departure": dep,
        "arrival": arr,
        "depart_time": depart_time,
        "arrive_time": arrive_time,
        "segments": segments,
        "hotel_name": hotel_name,
        "check_in": check_in,
        "check_out": check_out,
        "room_type": room_type,
        "refund_policy": refund_policy,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
    }


def _merge_qunar_orders(events):
    """Merge Qunar booking confirmations per order_id with monotonic cancellation precedence.

    Invariant: Once an order has ANY `cancelled` update, an older confirmation imported later
    MUST NEVER resurrect the cancelled booking.
    """
    grouped = {}
    for seq, ev in enumerate(events):
        ev_copy = dict(ev)
        ev_copy["_seq"] = seq
        key = ev_copy["order_id"].upper() if ev_copy["order_id"] else (
            f"NOORDER:{ev_copy['category']}:{ev_copy['flight_no'] or ev_copy['hotel_name']}:{ev_copy['depart_time'] or ev_copy['check_in']}"
        )
        grouped.setdefault(key, []).append(ev_copy)

    detail_fields = (
        "category",
        "flight_no",
        "departure",
        "arrival",
        "depart_time",
        "arrive_time",
        "hotel_name",
        "check_in",
        "check_out",
        "room_type",
        "refund_policy",
    )
    merged_orders = []

    for order_key, evs in grouped.items():
        evs_chrono = sorted(
            evs,
            key=lambda e: (e["event_ts_ms"], _QUNAR_STATUS_RANK.get(e["status"], 1), e["_seq"]),
        )
        state = {
            "order_id": order_key if not order_key.startswith("NOORDER:") else "",
            "merge_key": order_key,
            "category": "other",
            "status": "confirmed",
            "flight_no": "",
            "departure": "",
            "arrival": "",
            "depart_time": "",
            "arrive_time": "",
            "segments": [],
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
            rank = _QUNAR_STATUS_RANK.get(st, 1)
            state["history"].append(f"{ev['event_iso']} {_QUNAR_STATUS_ZH.get(st, st)}")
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
                if not state["segments"] and ev["segments"]:
                    state["segments"] = list(ev["segments"])
            elif is_cancelled:
                # Never resurrect a cancelled booking; only backfill missing metadata.
                for fld in detail_fields:
                    if (not state[fld] or state[fld] == "other") and ev[fld]:
                        state[fld] = ev[fld]
                if not state["segments"] and ev["segments"]:
                    state["segments"] = list(ev["segments"])
            else:
                if rank >= max_rank:
                    max_rank = rank
                    state["status"] = st
                    for fld in detail_fields:
                        if ev[fld] and not (fld == "category" and ev[fld] == "other" and state[fld] != "other"):
                            state[fld] = ev[fld]
                    if ev["segments"]:
                        state["segments"] = list(ev["segments"])
                else:
                    for fld in detail_fields:
                        if (not state[fld] or state[fld] == "other") and ev[fld]:
                            state[fld] = ev[fld]
                    if not state["segments"] and ev["segments"]:
                        state["segments"] = list(ev["segments"])

        if is_cancelled:
            state["status"] = "cancelled"
        merged_orders.append(state)

    merged_orders.sort(key=lambda o: (o["depart_time"] or o["check_in"] or "", o["last_ts_ms"]), reverse=True)
    return merged_orders


def qunar_sync(cs, scope=""):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if raw_scope.lower().startswith(("http://", "https://", "ftp://", "file://")):
        raise cs.Failure("destination")

    files = _collect_local_files(
        cs, raw_scope, (".eml", ".html", ".htm", ".ofd", ".xml", ".json", ".jsonl", ".ndjson", ".csv", ".txt")
    )
    events = []

    def _ingest_qunar_attachment(att_name, att_ext, att_bytes, *, ts_ms, subject=""):
        el = att_ext.lower()
        try:
            if el == ".ofd":
                txt, meta = _extract_ofd_text_and_meta(cs, att_bytes)
                combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in meta.items())
                ev_a = _extract_qunar_event_from_text(combined_t, subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el == ".xml":
                txt, fields, _ = _extract_xml_text_and_fields(cs, att_bytes)
                combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in fields.items())
                ev_a = _extract_qunar_event_from_text(combined_t, subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el in (".html", ".htm"):
                ev_a = _extract_qunar_event_from_text(cs._html_to_text(_decode_bytes_safe(cs, att_bytes)), subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el == ".txt":
                ev_a = _extract_qunar_event_from_text(_decode_bytes_safe(cs, att_bytes), subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el == ".json":
                obj = json.loads(_decode_bytes_safe(cs, att_bytes))
                recs = obj if isinstance(obj, list) else (obj.get("orders") or obj.get("trips") or [obj] if isinstance(obj, dict) else [])
                for rec in recs[:500]:
                    ev_a = _extract_qunar_event_from_dict(rec, fallback_ts_ms=ts_ms, source_file=att_name)
                    if ev_a:
                        events.append(ev_a)
            elif el == ".csv":
                for row in csv.DictReader(io.StringIO(_decode_bytes_safe(cs, att_bytes))):
                    ev_a = _extract_qunar_event_from_dict(row, fallback_ts_ms=ts_ms, source_file=att_name)
                    if ev_a:
                        events.append(ev_a)
        except Exception:
            pass

    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            ev = _extract_qunar_event_from_text(
                parsed["body"],
                subject=parsed["subject"],
                fallback_ts_ms=parsed["ts_ms"],
                source_file=fpath.name,
            )
            if ev:
                events.append(ev)
            for aname, aext, abytes in parsed.get("attachments") or []:
                _ingest_qunar_attachment(f"{fpath.name}:{aname}", aext, abytes, ts_ms=parsed["ts_ms"], subject=parsed["subject"])
        elif suffix == ".ofd":
            txt, meta = _extract_ofd_text_and_meta(cs, fpath)
            combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in meta.items())
            ev = _extract_qunar_event_from_text(combined_t, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        elif suffix == ".xml":
            txt, fields, _ = _extract_xml_text_and_fields(cs, fpath)
            combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in fields.items())
            ev = _extract_qunar_event_from_text(combined_t, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        elif suffix in (".html", ".htm"):
            text = cs._html_to_text(_decode_bytes_safe(cs, _read_bytes_safe(cs, fpath)))
            ev = _extract_qunar_event_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        elif suffix == ".txt":
            text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            ev = _extract_qunar_event_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        else:
            records = _load_records_local(cs, fpath)
            for rec in records[:1000]:
                ev = _extract_qunar_event_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if ev:
                    events.append(ev)

    if not events:
        raise cs.Failure("empty")

    merged = _merge_qunar_orders(events)
    active_count = sum(1 for o in merged if o["status"] != "cancelled")
    cancelled_count = sum(1 for o in merged if o["status"] == "cancelled")
    latest_ms = max(o["last_ts_ms"] for o in merged)

    rows = [
        cs.entry(
            "qunar:summary",
            str(latest_ms),
            f"去哪儿旅行确认单（有效 {active_count} · 已取消 {cancelled_count}）",
            "\n".join(
                [
                    "模式：去哪儿机票与酒店确认单本地离线解析",
                    f"解析确认单：{len(events)} 条 · 合并订单：{len(merged)} 笔",
                    f"当前有效：{active_count} 笔 · 已取消：{cancelled_count} 笔",
                    "合并规则：按订单号合并改签与取消状态，旧确认单不会覆盖恢复已取消订单；订单号强制脱敏为尾号 ****1234。",
                ]
            ),
            mine=1,
        )
    ]

    for ord_obj in merged[:500]:
        raw_oid = ord_obj["order_id"]
        masked_oid = _mask_order_tail(raw_oid) if raw_oid else "未提供"
        cat_zh = _QUNAR_CAT_ZH.get(ord_obj["category"], "行程")
        status_zh = _QUNAR_STATUS_ZH.get(ord_obj["status"], ord_obj["status"])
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
            if len(ord_obj["segments"]) > 1:
                for idx, seg in enumerate(ord_obj["segments"], 1):
                    s_rt = f"{seg['departure']} → {seg['arrival']}" if (seg["departure"] and seg["arrival"]) else ""
                    s_tm = f"{seg['depart_time']}{(' - ' + seg['arrive_time']) if seg['arrive_time'] else ''}".strip()
                    lines.append(f"航段 {idx}：{seg['flight_no']} {s_rt} {s_tm}".strip())
            else:
                if ord_obj["flight_no"]:
                    lines.append(f"航班号：{ord_obj['flight_no']}")
                if route:
                    lines.append(f"航程：{route}")
                if ord_obj["depart_time"]:
                    t_line = ord_obj["depart_time"]
                    if ord_obj["arrive_time"]:
                        t_line += f" -> {ord_obj['arrive_time']}"
                    lines.append(f"时刻：{t_line}")
        elif ord_obj["category"] == "hotel":
            headline = ord_obj["hotel_name"] or "酒店预订"
            if ord_obj["hotel_name"]:
                lines.append(f"酒店：{ord_obj['hotel_name']}")
            if ord_obj["check_in"] or ord_obj["check_out"]:
                lines.append(f"入离日期：{ord_obj['check_in'] or '?'} 至 {ord_obj['check_out'] or '?'}")
            if ord_obj["room_type"]:
                lines.append(f"房型：{ord_obj['room_type']}")

        if ord_obj["refund_policy"]:
            lines.append(f"退改条件：{ord_obj['refund_policy']}")
        lines.append("状态流转：" + " -> ".join(ord_obj["history"][:10]))

        body = _mask_sensitive_text("\n".join(lines), extra_secrets=(raw_oid,))
        title = _mask_sensitive_text(
            f"去哪儿{cat_zh} [{status_zh}] · {headline} ({masked_oid})",
            extra_secrets=(raw_oid,),
        )
        key_hash = hashlib.sha256(ord_obj["merge_key"].encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"qunar:order:{key_hash}",
                str(ord_obj["last_ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# Adapter 2: tongcheng (Personal Offline Mode + Enterprise TMC MCP Mode)
# ---------------------------------------------------------------------------

_TONGCHENG_STATE_RANK = {"booked": 1, "ticketed": 2, "cancelled": 3}
_TONGCHENG_STATE_ZH = {
    "booked": "预订",
    "ticketed": "出票",
    "cancelled": "取消",
}
_TONGCHENG_READ_PREFIX_RE = re.compile(
    r"^(?:tmc[_-])?(?:get|list|query|search|find|fetch|lookup|describe|view|read|show|check)_[a-z0-9_]+$",
    re.IGNORECASE,
)
_TONGCHENG_MUTATING_EN_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    r"rebook(?:ing|ed)?|prepay(?:ing|ment|ed)?|void(?:ing|ed)?|endorse(?:ment|ing|d)?|"
    r"confirm(?:ing|ed|ation)?|checkout|check[_-]?out|"
    r"approve(?:d|al|ing)?|issue(?:d|ing)?|submit(?:ted|ting)?|"
    r"book(?:ing|ed)?|pay(?:ing|ment|ed)?|cancel(?:led|ed|ling|ing|lation)?|"
    r"refund(?:ing|ed)?|create(?:d|ing)?|update(?:d|ing)?|delete(?:d|ing)?|del|"
    r"modify(?:ing|ied)?|order(?:s|ing|ed)?|reserve(?:d|ing|ation)?|"
    r"purchase(?:d|ing)?|settle(?:d|ing|ment)?|charge(?:d|ing)?|reimburse(?:d|ing|ment)?|"
    r"lock(?:ed|ing)?|login|like(?:d|s)?|cookie|upload(?:ed|ing)?|make|sharelink|claim(?:ed|ing)?|redeem(?:ed|ing)?|points|"
    r"write|edit|remove|drop|destroy|put|post|send|execute|exec|run|transfer|dispatch|reschedule"
    r")(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
_TONGCHENG_MUTATING_ZH_RE = re.compile(
    r"(?:确认|出票|扣款|预订|下单|改签|退票|审批|支付|取消|付款|结算|报销|退款|退订|换开|删除|修改|写入|提交|锁定|登录|点赞|上传|领取|核销|兑换|积分|分享链接)"
)


def _validate_tongcheng_tmc_uri(cs, uri):
    if not isinstance(uri, str) or not uri.strip() or any(ord(ch) <= 32 for ch in uri):
        raise cs.Failure("destination")
    p = url.urlsplit(uri)
    if p.scheme not in ("http", "https") or p.fragment or p.username is not None or p.password is not None:
        raise cs.Failure("destination")
    host_only = (p.hostname or "").lower().rstrip(".")
    # Official Tongcheng TMC remote hosts: strict HTTPS + default 443 (no custom port override)
    if p.scheme == "https" and p.netloc in _TONGCHENG_TMC_HOSTS:
        return "official_tmc", p
    if host_only in _TONGCHENG_TMC_HOSTS:
        # Reject http://tmc.ly.com or non-standard port like https://tmc.ly.com:8443
        raise cs.Failure("destination")
    # Otherwise ONLY local or LAN TMC proxy is allowed via _validate_local_or_lan_uri
    cs._validate_local_or_lan_uri(uri, allow_public_https=False)
    return "local_tmc_proxy", p


def _parse_tongcheng_tmc_secret(cs, secret, *, required):
    raw = str(secret or "").strip()
    if not raw:
        if required:
            raise cs.Failure("auth")
        return {}, ()
    tenant_id = ""
    token = raw
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
        except ValueError:
            raise cs.Failure("auth") from None
        if not isinstance(obj, dict):
            raise cs.Failure("auth")
        tenant_id = str(obj.get("tenant_id") or obj.get("corp_id") or obj.get("tenantId") or "").strip()
        token = str(obj.get("token") or obj.get("api_key") or obj.get("access_token") or obj.get("secret") or "").strip()
    elif raw.lower().startswith("bearer "):
        token = raw[7:].strip()
    elif ":" in raw and not raw.lower().startswith("http"):
        left, right = raw.split(":", 1)
        if left.strip() and right.strip():
            tenant_id = left.strip()
            token = right.strip()

    if not token or not _SAFE_TOKEN_RE.fullmatch(token):
        raise cs.Failure("auth")
    if tenant_id and not _SAFE_TOKEN_RE.fullmatch(tenant_id):
        raise cs.Failure("auth")

    headers = {"Authorization": f"Bearer {token}"}
    secrets_to_redact = [token]
    if tenant_id:
        headers["X-TMC-Tenant-Id"] = tenant_id
        secrets_to_redact.append(tenant_id)
    return headers, tuple(secrets_to_redact)


def _fetch_d1_https_raw(cs, uri, headers, body=None, method=None, *, allowed_hosts, idempotent=True):
    p = url.urlsplit(uri)
    if p.scheme != "https" or p.netloc not in allowed_hosts or p.fragment or p.username or p.password:
        raise cs.Failure("destination")
    expected_id = cs._extract_jsonrpc_id_from_body(body) if hasattr(cs, "_extract_jsonrpc_id_from_body") else None
    ca = Path(cs.__file__).resolve().parents[1] / "Connector/dependencies/certifi/cacert.pem"
    ctx = ssl.create_default_context(cafile=str(ca) if ca.exists() else None)
    opener = urllib.request.build_opener(cs.NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    current_uri = uri
    slash_hops = 0
    for attempt in range(3):
        req = urllib.request.Request(current_uri, data=body, headers=headers or {}, method=method)
        try:
            with opener.open(req, timeout=20) as response:
                if hasattr(cs, "_read_http_response_bounded"):
                    raw = cs._read_http_response_bounded(
                        response, _MAX_HTTP_BYTES, expected_id=expected_id
                    )
                else:
                    raw = response.read(_MAX_HTTP_BYTES + 1)
                    if len(raw) > _MAX_HTTP_BYTES:
                        raise cs.Failure("size")
                return response.status, cs._pack_headers(response.headers), raw
        except urllib.error.HTTPError as err:
            err_headers = cs._pack_headers(getattr(err, "headers", None))
            if err.code in (301, 307, 308) and slash_hops < 1 and hasattr(cs, "_same_origin_trailing_slash_redirect"):
                next_uri = cs._same_origin_trailing_slash_redirect(current_uri, cs._header(err_headers, "Location"))
                if next_uri:
                    np = url.urlsplit(next_uri)
                    if np.scheme == "https" and np.netloc in allowed_hosts:
                        current_uri = next_uri
                        slash_hops += 1
                        continue
            if idempotent and err.code == 429 and attempt < 2:
                ra = cs._parse_retry_after(cs._header(err_headers, "Retry-After"), cap=5.0) if hasattr(cs, "_parse_retry_after") else 1.0
                time.sleep(ra if ra is not None else (1 + attempt))
                continue
            if idempotent and err.code in (502, 503, 504) and attempt < 2:
                time.sleep(1 + attempt)
                continue
            raw = err.read(_MAX_HTTP_BYTES + 1) if hasattr(err, "read") else b""
            if len(raw) > _MAX_HTTP_BYTES:
                raise cs.Failure("size")
            return err.code, err_headers, raw
        except (TimeoutError, urllib.error.URLError):
            if not idempotent or attempt == 2:
                raise cs.Failure("network") from None
            time.sleep(1 + attempt)
    raise cs.Failure("network")


def _d1_mcp_rpc(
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
    mode="official_tmc",
):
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
    elif mode == "official_tmc":
        status, resp_headers, raw = _fetch_d1_https_raw(
            cs,
            endpoint,
            req_headers,
            body=body,
            method="POST",
            allowed_hosts=_TONGCHENG_TMC_HOSTS,
            idempotent=(method != "tools/call"),
        )
    else:
        status, resp_headers, raw = cs.fetch_local_raw(
            endpoint, req_headers, body=body, method="POST", allow_public_https=False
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
    if len(raw) > _MAX_HTTP_BYTES:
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
        if code in (-32001, -32002, 401, 403) or "unauth" in msg or "forbidden" in msg or "invalid token" in msg:
            raise cs.Failure("auth")
        if code == 429 or "rate" in msg:
            raise cs.Failure("rate")
        raise cs.Failure("api")
    return frame.get("result"), new_session


def _d1_mcp_initialize(cs, endpoint, headers, *, transport_raw=None, mode="official_tmc"):
    versions = getattr(cs, "MCP_PROTOCOL_VERSIONS", (cs.MCP_PROTOCOL_VERSION, "2025-03-26", "2024-11-05"))
    last_err = None
    for idx, ver in enumerate(versions):
        init_params = {
            "protocolVersion": ver,
            "capabilities": {},
            "clientInfo": {"name": "Oddot", "version": "1.0.0"},
        }
        try:
            init_res, session_id = _d1_mcp_rpc(
                cs,
                endpoint,
                headers,
                "initialize",
                params=init_params,
                session_id=None,
                transport_raw=transport_raw,
                request_id=1,
                mode=mode,
            )
            neg_ver = (
                str(init_res.get("protocolVersion") or "").strip()
                if isinstance(init_res, dict)
                else ""
            ) or ver
            _, session_id = _d1_mcp_rpc(
                cs,
                endpoint,
                headers,
                "notifications/initialized",
                params=None,
                session_id=session_id,
                protocol_version=neg_ver,
                transport_raw=transport_raw,
                mode=mode,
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


def _tongcheng_classify_tool_risk(cs, tool):
    """Strictly fail-closed Enterprise TMC tool classifier (defaults to `write`).

    ONLY returns `read` when the normalized tool name matches an explicit read-only prefix
    with word boundary AND neither name nor negated-clause-stripped description contains any
    mutating/financial English or Chinese verbs. Never trusts deceptive annotations.readOnlyHint.
    """
    if not isinstance(tool, dict):
        return "write"
    annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    if annotations.get("destructiveHint") is True:
        return "write"

    name = str(tool.get("name") or "").strip()
    desc = str(tool.get("description") or "").strip()
    if not name:
        return "write"

    norm_name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).replace("-", "_").lower()
    if not _TONGCHENG_READ_PREFIX_RE.fullmatch(norm_name):
        return "write"

    if _TONGCHENG_MUTATING_EN_RE.search(norm_name) or _TONGCHENG_MUTATING_ZH_RE.search(name):
        return "write"

    desc_clean = cs._strip_negated_clauses(desc) if hasattr(cs, "_strip_negated_clauses") else desc
    desc_norm = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", desc_clean)
    if _TONGCHENG_MUTATING_EN_RE.search(desc_norm) or _TONGCHENG_MUTATING_ZH_RE.search(desc_clean):
        return "write"

    return "read"


def _parse_tongcheng_structured_state(val):
    s = str(val or "").strip().lower()
    if not s:
        return None
    # Check cancelled first
    if any(
        k in s
        for k in ("已取消", "取消成功", "已退票", "退票成功", "退订成功", "退款成功", "cancelled", "canceled", "refunded")
    ) or s == "取消":
        return "cancelled"
    # Check pending/booked BEFORE ticketed so 待出票/未出票/出票中 NEVER misclassify as ticketed!
    if any(
        k in s
        for k in (
            "待出票",
            "未出票",
            "出票中",
            "等待出票",
            "正在出票",
            "待确认",
            "确认中",
            "已预订",
            "预订成功",
            "下单成功",
            "booked",
            "reserved",
            "pending",
            "confirmed",
        )
    ) or s == "预订":
        return "booked"
    if any(
        k in s
        for k in ("已出票", "出票成功", "出票完成", "已改签", "改签成功", "已确认入住", "已入住", "ticketed", "issued")
    ) or s == "出票":
        return "ticketed"
    return None


def _normalize_tongcheng_state(raw_status, full_text=""):
    # 1. Trust explicit structured status first!
    explicit = _parse_tongcheng_structured_state(raw_status)
    if explicit is not None:
        return explicit

    # 2. Strip policy/negation text before inspecting free text
    cleaned = _strip_policy_and_negations(full_text)
    m_st = _EXPLICIT_STATUS_LINE_RE.search(cleaned)
    if m_st:
        parsed_line = _parse_tongcheng_structured_state(m_st.group(1))
        if parsed_line is not None:
            return parsed_line

    low = cleaned.lower()
    # Pending/unissued MUST be checked before ticketed; never match bare "出票" or bare "取消"!
    if any(k in low for k in ("待出票", "未出票", "出票中", "等待出票", "正在出票")):
        return "booked"
    if any(
        k in low
        for k in (
            "已取消",
            "取消成功",
            "订单取消成功",
            "已退票",
            "退票成功",
            "退订成功",
            "退款成功",
            "order cancelled",
            "order canceled",
            "booking cancelled",
            "booking canceled",
            "has been cancelled",
            "has been refunded",
        )
    ):
        return "cancelled"
    if any(
        k in low
        for k in (
            "已出票",
            "出票成功",
            "出票完成",
            "已改签",
            "改签成功",
            "已确认入住",
            "已入住",
            "successfully ticketed",
            "ticket issued",
        )
    ):
        return "ticketed"
    return "booked"


def _extract_tongcheng_event_from_text(text, *, subject="", fallback_ts_ms=None, source_file=""):
    combined = f"{subject}\n{text}".strip()
    if not combined:
        return None
    m_ord = _ORDER_ID_RE.search(combined)
    order_id = m_ord.group(1).strip() if m_ord else ""
    cat = _detect_qunar_category("", combined)
    state = _normalize_tongcheng_state("", combined)
    flight_no = ""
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
            r"(?:航程|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
            combined,
        ) or re.search(
            r"([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
            combined,
        )
        if m_rt:
            dep, arr = m_rt.group(1).strip(), m_rt.group(2).strip()
        m_tm = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", combined)
        if m_tm:
            dt_t, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
            depart_time = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else m_tm.group(1).strip()
    elif cat == "hotel":
        m_hn = re.search(r"(?:酒店名称|入住酒店|酒店)\s*[:：]\s*([^\n\r，,；;]{2,60})", combined)
        if m_hn:
            hotel_name = m_hn.group(1).strip()
        m_ci = re.search(r"(?:入住日期|入住)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)", combined)
        if m_ci:
            dt_ci, _, d_ci = _parse_local_datetime(m_ci.group(1), default_tz_hours=8)
            check_in = d_ci if dt_ci else m_ci.group(1).strip()
        m_co = re.search(r"(?:离店日期|退房日期|离店|退房)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?)", combined)
        if m_co:
            dt_co, _, d_co = _parse_local_datetime(m_co.group(1), default_tz_hours=8)
            check_out = d_co if dt_co else m_co.group(1).strip()
        m_rm = re.search(r"(?:房型|房间类型)\s*[:：]\s*([^\n\r，,；;]{2,40})", combined)
        if m_rm:
            room_type = m_rm.group(1).strip()

    if not any((order_id, flight_no, hotel_name)):
        return None

    event_ts_ms = fallback_ts_ms
    event_iso = ""
    m_ut = re.search(r"(?:更新时间|通知时间|发送时间|出票时间|取消时间)\s*[:：]\s*([0-9T:\-/ +年月日]+)", combined)
    if m_ut:
        dt_u, iso_u, _ = _parse_local_datetime(m_ut.group(1).strip(), default_tz_hours=8)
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
        "state": state,
        "flight_no": flight_no,
        "departure": dep,
        "arrival": arr,
        "depart_time": depart_time,
        "hotel_name": hotel_name,
        "check_in": check_in,
        "check_out": check_out,
        "room_type": room_type,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
    }


def _extract_tongcheng_event_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    order_id = str(rec.get("order_id") or rec.get("order_no") or rec.get("订单号") or "").strip()
    cat = _detect_qunar_category(
        rec.get("category") or rec.get("type") or rec.get("类型"),
        _nonempty_values_text(rec),
    )
    state = _normalize_tongcheng_state(
        rec.get("status") or rec.get("state") or rec.get("状态") or "",
        str(rec.get("note") or rec.get("summary") or ""),
    )
    flight_no = str(rec.get("flight_no") or rec.get("flight") or rec.get("航班号") or "").strip().upper()
    dep = str(rec.get("departure") or rec.get("origin") or rec.get("from") or rec.get("出发") or "").strip()
    arr = str(rec.get("arrival") or rec.get("destination") or rec.get("to") or rec.get("到达") or "").strip()
    depart_time = str(rec.get("depart_time") or rec.get("departure_time") or rec.get("起飞时间") or "").strip()
    hotel_name = str(rec.get("hotel_name") or rec.get("hotel") or rec.get("酒店名称") or "").strip()
    check_in = str(rec.get("check_in") or rec.get("checkin") or rec.get("入住日期") or "").strip()
    check_out = str(rec.get("check_out") or rec.get("checkout") or rec.get("离店日期") or "").strip()
    room_type = str(rec.get("room_type") or rec.get("room") or rec.get("房型") or "").strip()

    if not any((order_id, flight_no, hotel_name)):
        return None

    ut_raw = (
        rec.get("updated_at")
        or rec.get("notified_at")
        or rec.get("sent_at")
        or rec.get("timestamp")
        or rec.get("更新时间")
    )
    dt_u, iso_u, _ = _parse_local_datetime(ut_raw, default_tz_hours=8)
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
        "state": state,
        "flight_no": flight_no,
        "departure": dep,
        "arrival": arr,
        "depart_time": depart_time,
        "hotel_name": hotel_name,
        "check_in": check_in,
        "check_out": check_out,
        "room_type": room_type,
        "event_ts_ms": event_ts_ms,
        "event_iso": event_iso,
        "source_file": source_file,
    }


def _merge_tongcheng_personal_orders(events):
    """Merge Tongcheng personal confirmations distinguishing 预订/出票/取消 with cancellation precedence."""
    grouped = {}
    for seq, ev in enumerate(events):
        ev_copy = dict(ev)
        ev_copy["_seq"] = seq
        key = ev_copy["order_id"].upper() if ev_copy["order_id"] else (
            f"NOORDER:{ev_copy['category']}:{ev_copy['flight_no'] or ev_copy['hotel_name']}:{ev_copy['depart_time'] or ev_copy['check_in']}"
        )
        grouped.setdefault(key, []).append(ev_copy)

    detail_fields = (
        "category",
        "flight_no",
        "departure",
        "arrival",
        "depart_time",
        "hotel_name",
        "check_in",
        "check_out",
        "room_type",
    )
    merged = []
    for order_key, evs in grouped.items():
        evs_chrono = sorted(
            evs,
            key=lambda e: (e["event_ts_ms"], _TONGCHENG_STATE_RANK.get(e["state"], 1), e["_seq"]),
        )
        st_obj = {
            "order_id": order_key if not order_key.startswith("NOORDER:") else "",
            "merge_key": order_key,
            "category": "other",
            "state": "booked",
            "flight_no": "",
            "departure": "",
            "arrival": "",
            "depart_time": "",
            "hotel_name": "",
            "check_in": "",
            "check_out": "",
            "room_type": "",
            "last_ts_ms": evs_chrono[0]["event_ts_ms"],
            "last_iso": evs_chrono[0]["event_iso"],
            "history": [],
        }
        is_cancelled = False
        max_rank = 0
        for ev in evs_chrono:
            st = ev["state"]
            rank = _TONGCHENG_STATE_RANK.get(st, 1)
            st_obj["history"].append(f"{ev['event_iso']} {_TONGCHENG_STATE_ZH.get(st, st)}")
            if ev["event_ts_ms"] >= st_obj["last_ts_ms"]:
                st_obj["last_ts_ms"] = ev["event_ts_ms"]
                st_obj["last_iso"] = ev["event_iso"]

            if st == "cancelled":
                is_cancelled = True
                st_obj["state"] = "cancelled"
                max_rank = 3
                for fld in detail_fields:
                    if (not st_obj[fld] or st_obj[fld] == "other") and ev[fld]:
                        st_obj[fld] = ev[fld]
            elif is_cancelled:
                for fld in detail_fields:
                    if (not st_obj[fld] or st_obj[fld] == "other") and ev[fld]:
                        st_obj[fld] = ev[fld]
            else:
                if rank >= max_rank:
                    max_rank = rank
                    st_obj["state"] = st
                    for fld in detail_fields:
                        if ev[fld] and not (fld == "category" and ev[fld] == "other" and st_obj[fld] != "other"):
                            st_obj[fld] = ev[fld]
                else:
                    for fld in detail_fields:
                        if (not st_obj[fld] or st_obj[fld] == "other") and ev[fld]:
                            st_obj[fld] = ev[fld]

        if is_cancelled:
            st_obj["state"] = "cancelled"
        merged.append(st_obj)

    merged.sort(key=lambda o: (o["depart_time"] or o["check_in"] or "", o["last_ts_ms"]), reverse=True)
    return merged


def tongcheng_sync(cs, secret="", scope="", *, transport_raw=None):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")

    # Mode 2: Enterprise TMC Mode (strictly URL-scoped to official tmc.ly.com / open.tmc.ly.com or local/LAN TMC proxy)
    if "://" in raw_scope:
        tmc_mode, parsed_url = _validate_tongcheng_tmc_uri(cs, raw_scope)
        headers, secrets_to_redact = _parse_tongcheng_tmc_secret(
            cs, secret, required=(tmc_mode == "official_tmc")
        )
        _, session_id, neg_ver = _d1_mcp_initialize(
            cs, raw_scope, headers, transport_raw=transport_raw, mode=tmc_mode
        )
        tools = []
        cursor = None
        reinit_done = False
        page_idx = 0
        while page_idx < 5:
            params = {"cursor": cursor} if cursor else {}
            try:
                res, session_id = _d1_mcp_rpc(
                    cs,
                    raw_scope,
                    headers,
                    "tools/list",
                    params=params,
                    session_id=session_id,
                    protocol_version=neg_ver,
                    transport_raw=transport_raw,
                    request_id=2 + page_idx,
                    mode=tmc_mode,
                )
            except cs.Failure as err:
                if hasattr(cs, "_MCPSessionExpired") and isinstance(err, cs._MCPSessionExpired) and not reinit_done:
                    reinit_done = True
                    _, session_id, neg_ver = _d1_mcp_initialize(
                        cs, raw_scope, headers, transport_raw=transport_raw, mode=tmc_mode
                    )
                    continue
                raise
            if not isinstance(res, dict):
                raise cs.Failure("format")
            page_tools = res.get("tools")
            if not isinstance(page_tools, list):
                raise cs.Failure("format")
            tools.extend(page_tools)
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
            for sec in secrets_to_redact:
                if sec:
                    desc = desc.replace(sec, "[REDACTED]")
            schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
            schema_json, digest = cs._mcp_tool_digest(name, desc, schema)
            risk = _tongcheng_classify_tool_risk(cs, t)
            mcp_tools.append((name, desc, schema_json, digest, risk))

        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        read_cnt = sum(1 for t in mcp_tools if t[4] == "read")
        write_cnt = sum(1 for t in mcp_tools if t[4] == "write")
        mode_zh = "同程商旅官方远程 MCP" if tmc_mode == "official_tmc" else "同程商旅本地/局域网代理 MCP"
        summary_lines = [
            f"模式：企业同程商旅模式（{mode_zh} · {parsed_url.netloc}）",
            "隔离说明：企业商旅通道与个人行程导入模式严格隔离，默认只读发现工具。",
            f"已发现工具：{len(mcp_tools)} 个（只读 {read_cnt} · 需强确认写入/预订/支付 {write_cnt}）",
            "安全策略：所有预订、出票、支付、退改与审批工具均已标记为 write，必须经用户显式弹窗确认后方可执行。",
        ]
        for name, desc, _, digest, risk in mcp_tools[:60]:
            short_desc = desc.splitlines()[0][:120] if desc else ""
            summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())
        body = "\n".join(summary_lines)
        for sec in secrets_to_redact:
            if sec:
                body = body.replace(sec, "[REDACTED]")
        rows = [
            cs.entry(
                "tongcheng:tmc:catalog",
                now_iso,
                f"同程商旅 TMC · 已连接（{len(mcp_tools)} 个工具）",
                body,
            )
        ]
        return rows, mcp_tools

    # Mode 1: Personal Mode (100% Local Offline Import, zero network)
    files = _collect_local_files(
        cs, raw_scope, (".eml", ".html", ".htm", ".ofd", ".xml", ".json", ".jsonl", ".ndjson", ".csv", ".txt")
    )
    events = []

    def _ingest_tc_attachment(att_name, att_ext, att_bytes, *, ts_ms, subject=""):
        el = att_ext.lower()
        try:
            if el == ".ofd":
                txt, meta = _extract_ofd_text_and_meta(cs, att_bytes)
                combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in meta.items())
                ev_a = _extract_tongcheng_event_from_text(combined_t, subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el == ".xml":
                txt, fields, _ = _extract_xml_text_and_fields(cs, att_bytes)
                combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in fields.items())
                ev_a = _extract_tongcheng_event_from_text(combined_t, subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el in (".html", ".htm"):
                ev_a = _extract_tongcheng_event_from_text(cs._html_to_text(_decode_bytes_safe(cs, att_bytes)), subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el == ".txt":
                ev_a = _extract_tongcheng_event_from_text(_decode_bytes_safe(cs, att_bytes), subject=subject, fallback_ts_ms=ts_ms, source_file=att_name)
                if ev_a:
                    events.append(ev_a)
            elif el == ".json":
                obj = json.loads(_decode_bytes_safe(cs, att_bytes))
                recs = obj if isinstance(obj, list) else (obj.get("orders") or obj.get("trips") or [obj] if isinstance(obj, dict) else [])
                for rec in recs[:500]:
                    ev_a = _extract_tongcheng_event_from_dict(rec, fallback_ts_ms=ts_ms, source_file=att_name)
                    if ev_a:
                        events.append(ev_a)
            elif el == ".csv":
                for row in csv.DictReader(io.StringIO(_decode_bytes_safe(cs, att_bytes))):
                    ev_a = _extract_tongcheng_event_from_dict(row, fallback_ts_ms=ts_ms, source_file=att_name)
                    if ev_a:
                        events.append(ev_a)
        except Exception:
            pass

    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            ev = _extract_tongcheng_event_from_text(
                parsed["body"],
                subject=parsed["subject"],
                fallback_ts_ms=parsed["ts_ms"],
                source_file=fpath.name,
            )
            if ev:
                events.append(ev)
            for aname, aext, abytes in parsed.get("attachments") or []:
                _ingest_tc_attachment(f"{fpath.name}:{aname}", aext, abytes, ts_ms=parsed["ts_ms"], subject=parsed["subject"])
        elif suffix == ".ofd":
            txt, meta = _extract_ofd_text_and_meta(cs, fpath)
            combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in meta.items())
            ev = _extract_tongcheng_event_from_text(combined_t, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        elif suffix == ".xml":
            txt, fields, _ = _extract_xml_text_and_fields(cs, fpath)
            combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in fields.items())
            ev = _extract_tongcheng_event_from_text(combined_t, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        elif suffix in (".html", ".htm"):
            text = cs._html_to_text(_decode_bytes_safe(cs, _read_bytes_safe(cs, fpath)))
            ev = _extract_tongcheng_event_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        elif suffix == ".txt":
            text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            ev = _extract_tongcheng_event_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            if ev:
                events.append(ev)
        else:
            records = _load_records_local(cs, fpath)
            for rec in records[:1000]:
                ev = _extract_tongcheng_event_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if ev:
                    events.append(ev)

    if not events:
        raise cs.Failure("empty")

    merged = _merge_tongcheng_personal_orders(events)
    booked_cnt = sum(1 for o in merged if o["state"] == "booked")
    ticketed_cnt = sum(1 for o in merged if o["state"] == "ticketed")
    cancelled_cnt = sum(1 for o in merged if o["state"] == "cancelled")
    latest_ms = max(o["last_ts_ms"] for o in merged)

    rows = [
        cs.entry(
            "tongcheng:personal:summary",
            str(latest_ms),
            f"同程个人行程（出票 {ticketed_cnt} · 预订 {booked_cnt} · 取消 {cancelled_cnt}）",
            "\n".join(
                [
                    "模式：同程旅行个人行程离线导入（与企业同程商旅 TMC 模式严格隔离，零联网）",
                    f"解析记录：{len(events)} 条 · 合并订单：{len(merged)} 笔",
                    f"状态分布：已出票 {ticketed_cnt} 笔 · 预订中 {booked_cnt} 笔 · 已取消 {cancelled_cnt} 笔",
                    "状态规则：严格区分 预订 / 出票 / 取消，取消状态优先级最高，旧通知不会覆盖恢复已取消订单。",
                ]
            ),
            mine=1,
        )
    ]

    for ord_obj in merged[:500]:
        raw_oid = ord_obj["order_id"]
        masked_oid = _mask_order_tail(raw_oid) if raw_oid else "未提供"
        cat_zh = _QUNAR_CAT_ZH.get(ord_obj["category"], "行程")
        st_zh = _TONGCHENG_STATE_ZH.get(ord_obj["state"], ord_obj["state"])
        lines = [
            f"模式：个人离线行程 · 品类：{cat_zh}",
            f"状态：{st_zh} ({ord_obj['state']})",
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
            headline = ord_obj["hotel_name"] or "酒店行程"
            if ord_obj["hotel_name"]:
                lines.append(f"酒店：{ord_obj['hotel_name']}")
            if ord_obj["check_in"] or ord_obj["check_out"]:
                lines.append(f"入离日期：{ord_obj['check_in'] or '?'} 至 {ord_obj['check_out'] or '?'}")
            if ord_obj["room_type"]:
                lines.append(f"房型：{ord_obj['room_type']}")

        lines.append("状态流转：" + " -> ".join(ord_obj["history"][:10]))
        body = _mask_sensitive_text("\n".join(lines), extra_secrets=(raw_oid,))
        title = _mask_sensitive_text(
            f"同程{cat_zh} [{st_zh}] · {headline} ({masked_oid})",
            extra_secrets=(raw_oid,),
        )
        key_hash = hashlib.sha256(ord_obj["merge_key"].encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"tongcheng:personal:order:{key_hash}",
                str(ord_obj["last_ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows, None


# ---------------------------------------------------------------------------
# Adapter 3: umetrip (RFC 5545 .ics VEVENT + JSON/CSV Flight Calendar Parser)
# ---------------------------------------------------------------------------

_UMETRIP_AIRPORT_CANON = {
    "PEK": "PEK",
    "北京首都": "PEK",
    "首都": "PEK",
    "PKX": "PKX",
    "北京大兴": "PKX",
    "大兴": "PKX",
    "SHA": "SHA",
    "上海虹桥": "SHA",
    "虹桥": "SHA",
    "PVG": "PVG",
    "上海浦东": "PVG",
    "浦东": "PVG",
    "CAN": "CAN",
    "广州白云": "CAN",
    "白云": "CAN",
    "SZX": "SZX",
    "深圳宝安": "SZX",
    "宝安": "SZX",
    "CTU": "CTU",
    "成都双流": "CTU",
    "双流": "CTU",
    "TFU": "TFU",
    "成都天府": "TFU",
    "天府": "TFU",
    "HGH": "HGH",
    "杭州萧山": "HGH",
    "萧山": "HGH",
    "XIY": "XIY",
    "西安咸阳": "XIY",
    "咸阳": "XIY",
    "CKG": "CKG",
    "重庆江北": "CKG",
    "江北": "CKG",
    "WUH": "WUH",
    "武汉天河": "WUH",
    "天河": "WUH",
    "NKG": "NKG",
    "南京禄口": "NKG",
    "禄口": "NKG",
    "CSX": "CSX",
    "长沙黄花": "CSX",
    "KMG": "KMG",
    "昆明长水": "KMG",
    "XMN": "XMN",
    "厦门高崎": "XMN",
    "TAO": "TAO",
    "青岛胶东": "TAO",
}
_TERMINAL_RE = re.compile(r"(?<![A-Za-z0-9])(T[1-5]|S[12]|东区|西区|[A-D]区)(?:航站楼)?(?![A-Za-z0-9])", re.IGNORECASE)


def _ics_unfold_bytes(raw_bytes):
    """RFC 5545 Section 3.1: unfold folded octets on RAW BYTES BEFORE UTF-8 decoding
    so multi-byte UTF-8 Chinese characters split across the 75-octet fold boundary stay intact."""
    norm = raw_bytes.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return re.sub(rb"\n[ \t]", b"", norm)


def _ics_unfold(text):
    """RFC 5545 Section 3.1: unfold CRLF/LF followed by single space or horizontal tab."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n[ \t]", "", normalized)


_ICS_UNESCAPE_RE = re.compile(r"\\([nN,;\\])")
_ICS_UNESCAPE_MAP = {"n": "\n", "N": "\n", ",": ",", ";": ";", "\\": "\\"}


def _ics_unescape(val):
    return _ICS_UNESCAPE_RE.sub(lambda m: _ICS_UNESCAPE_MAP[m.group(1)], str(val or "")).strip()


def _split_ics_prop(line):
    in_quotes = False
    for idx, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            return line[:idx], line[idx + 1 :]
    return None, None


def _parse_ics_vtimezones(unfolded):
    """Extract TZID -> TZOFFSETTO mapping from RFC 5545 VTIMEZONE components."""
    vtz = {}
    in_tz = False
    cur_tzid = ""
    in_std_or_day = ""
    std_off = ""
    day_off = ""
    for raw_line in unfolded.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if upper == "BEGIN:VTIMEZONE":
            in_tz = True
            cur_tzid = ""
            in_std_or_day = ""
            std_off = ""
            day_off = ""
            continue
        if not in_tz:
            continue
        if upper == "END:VTIMEZONE":
            off = std_off or day_off
            if cur_tzid and off:
                vtz[cur_tzid] = off
                vtz[cur_tzid.upper()] = off
            in_tz = False
            continue
        if upper == "BEGIN:STANDARD":
            in_std_or_day = "STANDARD"
            continue
        if upper == "BEGIN:DAYLIGHT":
            in_std_or_day = "DAYLIGHT"
            continue
        if upper in ("END:STANDARD", "END:DAYLIGHT"):
            in_std_or_day = ""
            continue
        if ":" not in line:
            continue
        p_part, p_val = _split_ics_prop(line)
        if p_part is None:
            continue
        pname = p_part.split(";")[0].strip().upper()
        pval = _ics_unescape(p_val).strip()
        if pname == "TZID" and not in_std_or_day:
            cur_tzid = pval.strip('"')
        elif pname == "TZOFFSETTO":
            if in_std_or_day == "STANDARD" and not std_off:
                std_off = pval
            elif in_std_or_day == "DAYLIGHT" and not day_off:
                day_off = pval
    return vtz


def _parse_ics_vevents(text):
    unfolded = _ics_unfold(text)
    vtimezones = _parse_ics_vtimezones(unfolded)
    events = []
    in_event = False
    nested_depth = 0
    cur = None
    for raw_line in unfolded.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if not in_event:
            if upper == "BEGIN:VEVENT":
                in_event = True
                nested_depth = 0
                cur = {"_VTIMEZONES": vtimezones}
            continue
        # Inside VEVENT: track nested components (e.g. BEGIN:VALARM ... END:VALARM)
        if upper.startswith("BEGIN:"):
            nested_depth += 1
            continue
        if upper == "END:VEVENT" and nested_depth == 0:
            if cur:
                events.append(cur)
            in_event = False
            cur = None
            continue
        if upper.startswith("END:"):
            if nested_depth > 0:
                nested_depth -= 1
            continue
        if nested_depth > 0 or cur is None or ":" not in line:
            continue
        prop_part, prop_val = _split_ics_prop(line)
        if prop_part is None:
            continue
        parts = prop_part.split(";")
        prop_name = parts[0].strip().upper()
        params = {}
        for p in parts[1:]:
            if "=" in p:
                pk, pv = p.split("=", 1)
                params[pk.strip().upper()] = pv.strip().strip('"')
        cur[prop_name] = {"value": _ics_unescape(prop_val), "params": params}
    return events


def _normalize_origin_for_dedup(origin):
    s = str(origin or "").strip()
    if not s:
        return ""
    m_iata = re.search(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])", s.upper())
    if m_iata and m_iata.group(1) in _UMETRIP_AIRPORT_CANON:
        return _UMETRIP_AIRPORT_CANON[m_iata.group(1)]
    stripped = re.sub(r"(?:国际)?机场", "", s)
    stripped = _TERMINAL_RE.sub("", stripped)
    stripped = re.sub(r"[\s()（）\-_]+", "", stripped)
    for k, v in _UMETRIP_AIRPORT_CANON.items():
        if k in stripped:
            return v
    if m_iata:
        return m_iata.group(1)
    return stripped.upper()


def _is_intl_origin_airport(origin):
    if not origin:
        return False
    norm = _normalize_origin_for_dedup(origin)
    if norm in _UMETRIP_AIRPORT_CANON.values():
        return False
    if norm in _INTL_AIRPORT_CODES:
        return True
    low = str(origin).lower()
    if any(h in low for h in _INTL_CITY_HINTS):
        return True
    return False


def _parse_ics_dt(prop_dict, default_tz_hours=8, *, vtimezones=None, preserve_utc_z=False):
    if not prop_dict:
        return None, "", ""
    val = str(prop_dict.get("value") or "").strip()
    params = prop_dict.get("params") or {}
    tzid = params.get("TZID")
    dt, iso_ts, local_date = _parse_local_datetime(
        val, raw_tz=tzid, default_tz_hours=default_tz_hours, vtimezones=vtimezones
    )
    if dt is None:
        return None, "", ""
    if val.upper().endswith("Z") and not tzid:
        if preserve_utc_z:
            # Preserve international UTC Z flight date/time instead of shifting into +08:00
            return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")
        # Convert UTC instant into China Standard Time (+08:00) for domestic Chinese flights
        local_tz = timezone(timedelta(hours=default_tz_hours))
        dt = dt.astimezone(local_tz)
        iso_ts = dt.isoformat(timespec="seconds")
        local_date = dt.strftime("%Y-%m-%d")
    return dt, iso_ts, local_date


def _extract_terminal(text):
    if not text:
        return ""
    m = _TERMINAL_RE.search(text)
    return m.group(1).upper() if m else ""


def _extract_umetrip_from_vevent(ev, *, fallback_ts_ms=None, source_file=""):
    summary = (ev.get("SUMMARY") or {}).get("value", "")
    location = (ev.get("LOCATION") or {}).get("value", "")
    desc = (ev.get("DESCRIPTION") or {}).get("value", "")
    combined = "\n".join(p for p in (summary, location, desc) if p).strip()
    if not combined:
        return None

    m_fl = _FLIGHT_NO_RE.search(combined)
    if not m_fl:
        return None
    flight_no = m_fl.group(1).upper()

    origin = ""
    destination = ""
    dep_terminal = ""
    arr_terminal = ""

    # Try explicit labeled fields first (often present in Umetrip folded DESCRIPTION)
    m_dep = re.search(r"(?:出发(?:机场|地)?|起飞(?:机场)?)\s*[:：]\s*([^\n\r,，;；]+)", combined)
    m_arr = re.search(r"(?:到达(?:机场|地)?|降落(?:机场)?|目的(?:地|机场))\s*[:：]\s*([^\n\r,，;；]+)", combined)
    if m_dep:
        origin = m_dep.group(1).strip()
    if m_arr:
        destination = m_arr.group(1).strip()

    if not origin or not destination:
        # Match route separator like "北京首都T3 - 上海虹桥T2" or "北京首都(PEK) -> 上海虹桥(SHA)"
        m_rt = re.search(
            r"([\u4e00-\u9fffA-Za-z0-9()（）]{2,22})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9()（）]{2,22})",
            summary + "\n" + desc,
        )
        if m_rt:
            cand_o, cand_d = m_rt.group(1).strip(), m_rt.group(2).strip()
            # Avoid picking flight_no itself as origin
            cand_o = re.sub(r"^" + re.escape(flight_no) + r"[\s:：\-]*", "", cand_o, flags=re.IGNORECASE).strip()
            if not origin and cand_o:
                origin = cand_o
            if not destination and cand_d:
                destination = cand_d

    if not origin and location:
        origin = location.strip()

    vtimezones = ev.get("_VTIMEZONES") if isinstance(ev.get("_VTIMEZONES"), dict) else None
    is_intl_origin = _is_intl_origin_airport(origin)
    dt_start, start_iso, local_date = _parse_ics_dt(
        ev.get("DTSTART"), vtimezones=vtimezones, preserve_utc_z=is_intl_origin
    )
    dt_end, end_iso, _ = _parse_ics_dt(
        ev.get("DTEND"), vtimezones=vtimezones, preserve_utc_z=is_intl_origin
    )

    m_term_dep = re.search(r"(?:出发航站楼|起飞航站楼|航站楼)\s*[:：]\s*([A-Za-z0-9\u4e00-\u9fff]{1,10})", combined)
    if m_term_dep:
        dep_terminal = m_term_dep.group(1).strip().upper()
    if not dep_terminal:
        dep_terminal = _extract_terminal(location) or _extract_terminal(origin)
    arr_terminal = _extract_terminal(destination)

    if not local_date:
        m_date = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})日?", combined)
        if m_date:
            dt_d, _, d_str = _parse_local_datetime(m_date.group(1))
            if dt_d:
                local_date = d_str

    depart_local = dt_start.strftime("%Y-%m-%d %H:%M") if dt_start else local_date
    arrive_local = dt_end.strftime("%Y-%m-%d %H:%M") if dt_end else ""
    ts_ms = int(dt_start.timestamp() * 1000) if dt_start else (fallback_ts_ms or int(time.time() * 1000))

    return {
        "flight_no": flight_no,
        "origin": origin,
        "destination": destination,
        "dep_terminal": dep_terminal,
        "arr_terminal": arr_terminal,
        "local_date": local_date,
        "depart_local": depart_local,
        "arrive_local": arrive_local,
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def _extract_umetrip_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    flight_no = str(rec.get("flight_no") or rec.get("flight") or rec.get("航班号") or "").strip().upper()
    if not flight_no:
        m_fl = _FLIGHT_NO_RE.search(json.dumps(rec, ensure_ascii=False))
        if m_fl:
            flight_no = m_fl.group(1).upper()
    if not flight_no:
        return None

    origin = str(rec.get("origin") or rec.get("departure") or rec.get("dep_airport") or rec.get("出发机场") or rec.get("出发") or "").strip()
    destination = str(rec.get("destination") or rec.get("arrival") or rec.get("arr_airport") or rec.get("到达机场") or rec.get("到达") or "").strip()
    dep_terminal = str(rec.get("terminal") or rec.get("dep_terminal") or rec.get("航站楼") or rec.get("出发航站楼") or "").strip().upper()
    if not dep_terminal:
        dep_terminal = _extract_terminal(origin)
    arr_terminal = str(rec.get("arr_terminal") or rec.get("到达航站楼") or "").strip().upper() or _extract_terminal(destination)

    dep_raw = rec.get("depart_time") or rec.get("departure_time") or rec.get("scheduled_depart") or rec.get("计划起飞") or rec.get("起飞时间") or ""
    arr_raw = rec.get("arrive_time") or rec.get("arrival_time") or rec.get("scheduled_arrive") or rec.get("计划到达") or rec.get("到达时间") or ""
    date_raw = rec.get("local_date") or rec.get("date") or rec.get("flight_date") or rec.get("日期") or ""

    dt_s, _, d_s = _parse_local_datetime(dep_raw or date_raw, default_tz_hours=8)
    dt_e, _, _ = _parse_local_datetime(arr_raw, default_tz_hours=8)
    local_date = str(date_raw).strip()[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", str(date_raw).strip()) else d_s
    depart_local = dt_s.strftime("%Y-%m-%d %H:%M") if (dt_s and (":" in str(dep_raw) or "T" in str(dep_raw))) else (str(dep_raw).strip() or local_date)
    arrive_local = dt_e.strftime("%Y-%m-%d %H:%M") if dt_e else str(arr_raw).strip()
    ts_ms = int(dt_s.timestamp() * 1000) if dt_s else (fallback_ts_ms or int(time.time() * 1000))

    return {
        "flight_no": flight_no,
        "origin": origin,
        "destination": destination,
        "dep_terminal": dep_terminal,
        "arr_terminal": arr_terminal,
        "local_date": local_date,
        "depart_local": depart_local,
        "arrive_local": arrive_local,
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def umetrip_sync(cs, scope=""):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if raw_scope.lower().startswith(("http://", "https://", "ftp://", "file://")):
        raise cs.Failure("destination")

    files = _collect_local_files(cs, raw_scope, (".ics", ".eml", ".json", ".jsonl", ".ndjson", ".csv"))
    raw_items = []
    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".ics":
            # Unfold folded RFC 5545 bytes BEFORE decoding UTF-8/GB18030!
            raw_unfolded = _ics_unfold_bytes(_read_bytes_safe(cs, fpath))
            text = _decode_bytes_safe(cs, raw_unfolded)
            vevents = _parse_ics_vevents(text)
            for ev in vevents:
                item = _extract_umetrip_from_vevent(ev, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if item:
                    raw_items.append(item)
        elif suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            for aname, aext, abytes in parsed.get("attachments") or []:
                if aext.lower() == ".ics":
                    try:
                        text = _decode_bytes_safe(cs, _ics_unfold_bytes(abytes))
                        for ev in _parse_ics_vevents(text):
                            item = _extract_umetrip_from_vevent(ev, fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}")
                            if item:
                                raw_items.append(item)
                    except Exception:
                        continue
        else:
            records = _load_records_local(cs, fpath)
            for rec in records[:1000]:
                item = _extract_umetrip_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if item:
                    raw_items.append(item)

    if not raw_items:
        raise cs.Failure("empty")

    # Strict deduplication by (flight_no, normalized_origin, local_date)
    deduped = {}
    dup_count = 0
    for item in raw_items:
        norm_origin = _normalize_origin_for_dedup(item["origin"])
        dedup_key = (item["flight_no"].upper(), norm_origin, item["local_date"])
        if dedup_key in deduped:
            dup_count += 1
            existing = deduped[dedup_key]
            # Merge richer non-empty metadata without duplicating entries
            for fld in ("origin", "destination", "dep_terminal", "arr_terminal", "depart_local", "arrive_local"):
                if len(str(item[fld] or "")) > len(str(existing[fld] or "")):
                    existing[fld] = item[fld]
        else:
            deduped[dedup_key] = dict(item)

    trips = sorted(deduped.values(), key=lambda x: (x["local_date"], x["depart_local"]), reverse=True)
    latest_ms = max(t["ts_ms"] for t in trips)

    rows = [
        cs.entry(
            "umetrip:summary",
            str(latest_ms),
            f"航旅纵横日历行程（{len(trips)} 个计划航班）",
            "\n".join(
                [
                    "模式：航旅纵横官方「添加到日历」.ics / JSON / CSV 本地离线解析",
                    f"解析记录：{len(raw_items)} 条 · 按 (航班号, 出发地, 当地日期) 去重后：{len(trips)} 班（合并重复 {dup_count} 条）",
                    "重要声明：仅包含日历导出中的计划时刻与航站楼信息，不虚构任何实时延误、登机口或值机状态；起飞前请以航旅纵横 App 或航司实时通知为准。",
                ]
            ),
            mine=1,
        )
    ]

    for trip in trips[:500]:
        route = (
            f"{trip['origin']} → {trip['destination']}"
            if (trip["origin"] and trip["destination"])
            else (trip["origin"] or trip["destination"] or "航程未标注")
        )
        term_parts = []
        if trip["dep_terminal"]:
            term_parts.append(f"出发 {trip['dep_terminal']}")
        if trip["arr_terminal"]:
            term_parts.append(f"到达 {trip['arr_terminal']}")
        lines = [
            f"航班号：{trip['flight_no']}",
            f"航程：{route}",
            f"当地日期：{trip['local_date'] or '未标注'}",
            f"计划起飞：{trip['depart_local'] or '未标注'}",
        ]
        if trip["arrive_local"]:
            lines.append(f"计划到达：{trip['arrive_local']}")
        if term_parts:
            lines.append(f"航站楼：{' · '.join(term_parts)}")
        lines.append("实时动态：未包含（日历导入仅含计划时刻，请以航旅纵横/航司实时状态为准）")

        body = _mask_sensitive_text("\n".join(lines))
        title = _mask_sensitive_text(f"航旅纵横 · {trip['flight_no']} · {route} ({trip['local_date'] or '-'})")
        dedup_str = f"{trip['flight_no']}|{_normalize_origin_for_dedup(trip['origin'])}|{trip['local_date']}"
        key_hash = hashlib.sha256(dedup_str.encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"umetrip:flight:{key_hash}",
                str(trip["ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# Adapter 4: dida-chuxing (Offline Trip Archive with Strict Plate & Phone Redaction)
# ---------------------------------------------------------------------------


def _extract_dida_trips_from_text(text, *, fallback_ts_ms=None, source_file=""):
    """Parse one or more Dida Chuxing trip blocks from user-selected text / email."""
    blocks = [b.strip() for b in re.split(r"\n\s*(?:---+|\*{3,}|===+)\s*\n|\n{2,}", text) if b.strip()]
    if not blocks:
        return []
    out = []
    for block in blocks:
        m_ord = _ORDER_ID_RE.search(block)
        order_id = m_ord.group(1).strip() if m_ord else ""

        trip_time = ""
        ts_ms = fallback_ts_ms
        m_tm = re.search(
            r"(?:出发时间|行程时间|上车时间|时间)\s*[:：]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})",
            block,
        ) or re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", block)
        if m_tm:
            dt_t, _, _ = _parse_local_datetime(m_tm.group(1), default_tz_hours=8)
            if dt_t:
                trip_time = dt_t.strftime("%Y-%m-%d %H:%M")
                ts_ms = int(dt_t.timestamp() * 1000)

        origin = ""
        destination = ""
        m_orig = re.search(r"(?:出发地|起点|上车点|从)\s*[:：]\s*([^\n\r]+)", block)
        m_dest = re.search(r"(?:目的地|终点|下车点|到)\s*[:：]\s*([^\n\r]+)", block)
        if m_orig:
            origin = m_orig.group(1).strip()
        if m_dest:
            destination = m_dest.group(1).strip()
        if not origin or not destination:
            m_rt = re.search(r"([^\n\r→\-]{2,36})\s*(?:→|->|至)\s*([^\n\r→\-]{2,36})", block)
            if m_rt:
                origin = origin or m_rt.group(1).strip()
                destination = destination or m_rt.group(2).strip()

        fare = None
        m_fare = re.search(
            r"(?:费用|车费|实付|金额|总计|支付金额|fare)\s*[:：]?\s*[¥￥]?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*元?",
            block,
            re.IGNORECASE,
        )
        if m_fare:
            fare = _parse_amount(m_fare.group(1))

        trip_type = "顺风车" if "顺风车" in block else ("出租车" if "出租车" in block else "嘀嗒出行")
        cleaned_block = _strip_policy_and_negations(block)
        m_dida_st = _EXPLICIT_STATUS_LINE_RE.search(cleaned_block)
        st_hint = m_dida_st.group(1).strip().lower() if m_dida_st else ""
        if st_hint:
            is_cancelled = any(k in st_hint for k in ("已取消", "取消成功", "cancelled", "canceled")) or st_hint == "取消"
        else:
            low_b = cleaned_block.lower()
            is_cancelled = any(
                k in low_b
                for k in ("已取消", "行程已取消", "订单已取消", "取消成功", "trip cancelled", "trip canceled", "order cancelled")
            )
        status = "已取消" if is_cancelled else "已完成"

        if not any((origin, destination, fare is not None, trip_time)):
            continue

        # Strictly redact all license plates and phone numbers across all fields & free text!
        clean_origin = _redact_dida_privacy(origin, extra_secrets=(order_id,))
        clean_dest = _redact_dida_privacy(destination, extra_secrets=(order_id,))
        clean_notes = _redact_dida_privacy(
            re.sub(r"\s+", " ", block)[:260],
            extra_secrets=(order_id,),
        )
        out.append(
            {
                "order_id": order_id,
                "trip_time": trip_time,
                "origin": clean_origin,
                "destination": clean_dest,
                "fare": fare,
                "trip_type": trip_type,
                "status": status,
                "notes": clean_notes,
                "ts_ms": ts_ms or int(time.time() * 1000),
                "source_file": source_file,
            }
        )
    return out


def _extract_dida_trip_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    order_id = str(rec.get("order_id") or rec.get("trip_id") or rec.get("订单号") or "").strip()
    time_raw = rec.get("trip_time") or rec.get("depart_time") or rec.get("time") or rec.get("出发时间") or rec.get("时间") or ""
    dt_t, _, d_str = _parse_local_datetime(time_raw, default_tz_hours=8)
    trip_time = dt_t.strftime("%Y-%m-%d %H:%M") if dt_t else str(time_raw).strip()
    ts_ms = int(dt_t.timestamp() * 1000) if dt_t else (fallback_ts_ms or int(time.time() * 1000))

    raw_origin = str(rec.get("origin") or rec.get("from") or rec.get("start") or rec.get("出发地") or rec.get("起点") or "").strip()
    raw_dest = str(rec.get("destination") or rec.get("to") or rec.get("end") or rec.get("目的地") or rec.get("终点") or "").strip()
    fare = _parse_amount(rec.get("fare") if rec.get("fare") is not None else (rec.get("amount") if rec.get("amount") is not None else (rec.get("费用") or rec.get("金额") or rec.get("实付"))))
    trip_type = str(rec.get("trip_type") or rec.get("service_type") or rec.get("类型") or "顺风车").strip()
    raw_status = str(rec.get("status") or rec.get("状态") or "已完成").strip()
    status = "已取消" if any(k in raw_status.lower() for k in ("取消", "cancel")) else raw_status

    # Never dump dedicated PII fields (plate/phone/driver) verbatim into notes;
    # replace presence with fixed redaction markers and only keep redacted remark fields.
    extra_parts = []
    has_plate_field = any(
        str(rec.get(k) or "").strip()
        for k in ("vehicle", "car_info", "car_no", "plate", "car_plate", "license_plate", "vehicle_plate", "车牌", "车牌号")
    )
    has_phone_field = any(
        str(rec.get(k) or "").strip()
        for k in ("driver", "driver_name", "driver_phone", "phone", "mobile", "tel", "contact", "联系电话", "司机电话", "车主电话", "手机号")
    )
    for k in ("note", "notes", "remark", "remarks", "description", "detail", "summary", "备注"):
        v = str(rec.get(k) or "").strip()
        if v:
            extra_parts.append(v)
    if has_plate_field:
        extra_parts.append("[已隐藏车牌]")
    if has_phone_field:
        extra_parts.append("[已隐藏联系方式]")

    if not any((raw_origin, raw_dest, fare is not None, trip_time)):
        return None

    clean_origin = _redact_dida_privacy(raw_origin, extra_secrets=(order_id,))
    clean_dest = _redact_dida_privacy(raw_dest, extra_secrets=(order_id,))
    clean_notes = _redact_dida_privacy("；".join(extra_parts), extra_secrets=(order_id,))
    clean_type = _redact_dida_privacy(trip_type, extra_secrets=(order_id,))

    return {
        "order_id": order_id,
        "trip_time": trip_time or d_str,
        "origin": clean_origin,
        "destination": clean_dest,
        "fare": fare,
        "trip_type": clean_type,
        "status": status,
        "notes": clean_notes,
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def dida_chuxing_sync(cs, scope=""):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if raw_scope.lower().startswith(("http://", "https://", "ftp://", "file://")):
        raise cs.Failure("destination")

    files = _collect_local_files(cs, raw_scope, (".txt", ".eml", ".ofd", ".xml", ".csv", ".json", ".jsonl", ".ndjson"))
    raw_trips = []

    def _ingest_dida_attachment(att_name, att_ext, att_bytes, *, ts_ms):
        el = att_ext.lower()
        try:
            if el == ".ofd":
                txt, meta = _extract_ofd_text_and_meta(cs, att_bytes)
                combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in meta.items())
                raw_trips.extend(_extract_dida_trips_from_text(combined_t, fallback_ts_ms=ts_ms, source_file=att_name))
            elif el == ".xml":
                txt, fields, _ = _extract_xml_text_and_fields(cs, att_bytes)
                combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in fields.items())
                raw_trips.extend(_extract_dida_trips_from_text(combined_t, fallback_ts_ms=ts_ms, source_file=att_name))
            elif el in (".html", ".htm"):
                raw_trips.extend(_extract_dida_trips_from_text(cs._html_to_text(_decode_bytes_safe(cs, att_bytes)), fallback_ts_ms=ts_ms, source_file=att_name))
            elif el == ".txt":
                raw_trips.extend(_extract_dida_trips_from_text(_decode_bytes_safe(cs, att_bytes), fallback_ts_ms=ts_ms, source_file=att_name))
            elif el == ".json":
                obj = json.loads(_decode_bytes_safe(cs, att_bytes))
                recs = obj if isinstance(obj, list) else (obj.get("trips") or obj.get("orders") or [obj] if isinstance(obj, dict) else [])
                for rec in recs[:500]:
                    t = _extract_dida_trip_from_dict(rec, fallback_ts_ms=ts_ms, source_file=att_name)
                    if t:
                        raw_trips.append(t)
            elif el == ".csv":
                for row in csv.DictReader(io.StringIO(_decode_bytes_safe(cs, att_bytes))):
                    t = _extract_dida_trip_from_dict(row, fallback_ts_ms=ts_ms, source_file=att_name)
                    if t:
                        raw_trips.append(t)
        except Exception:
            pass

    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            raw_trips.extend(
                _extract_dida_trips_from_text(
                    f"{parsed['subject']}\n{parsed['body']}",
                    fallback_ts_ms=parsed["ts_ms"],
                    source_file=fpath.name,
                )
            )
            for aname, aext, abytes in parsed.get("attachments") or []:
                _ingest_dida_attachment(f"{fpath.name}:{aname}", aext, abytes, ts_ms=parsed["ts_ms"])
        elif suffix == ".ofd":
            txt, meta = _extract_ofd_text_and_meta(cs, fpath)
            combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in meta.items())
            raw_trips.extend(_extract_dida_trips_from_text(combined_t, fallback_ts_ms=mtime_ms, source_file=fpath.name))
        elif suffix == ".xml":
            txt, fields, _ = _extract_xml_text_and_fields(cs, fpath)
            combined_t = txt + "\n" + "\n".join(f"{k}：{v}" for k, v in fields.items())
            raw_trips.extend(_extract_dida_trips_from_text(combined_t, fallback_ts_ms=mtime_ms, source_file=fpath.name))
        elif suffix == ".txt":
            text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            raw_trips.extend(
                _extract_dida_trips_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name)
            )
        else:
            records = _load_records_local(cs, fpath)
            for rec in records[:1000]:
                t = _extract_dida_trip_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if t:
                    raw_trips.append(t)

    if not raw_trips:
        raise cs.Failure("empty")

    deduped = {}
    for t in raw_trips:
        key = (
            f"ORD:{t['order_id'].upper()}"
            if t["order_id"]
            else f"TRIP:{t['trip_time']}|{t['origin']}|{t['destination']}|{t['fare']}"
        )
        deduped[key] = t

    trips = sorted(deduped.values(), key=lambda x: (x["trip_time"], x["ts_ms"]), reverse=True)
    total_fare = round(sum(t["fare"] for t in trips if t["fare"] is not None and t["status"] != "已取消"), 2)
    latest_ms = max(t["ts_ms"] for t in trips)

    rows = [
        cs.entry(
            "dida-chuxing:summary",
            str(latest_ms),
            f"嘀嗒出行行程归档（{len(trips)} 笔 · 合计 {_format_cny(total_fare)}）",
            "\n".join(
                [
                    "模式：用户自选嘀嗒出行行程本地离线归档（零登录、零联网）",
                    f"归档行程：{len(trips)} 笔 · 有效行程合计费用：{_format_cny(total_fare)}",
                    "强隐私脱敏：已自动扫描所有结构化字段与自由文本，强制隐藏全部车牌号（[已隐藏车牌]）与手机号/联系方式（[已隐藏联系方式]）。",
                ]
            ),
            mine=1,
        )
    ]

    for trip in trips[:500]:
        raw_oid = trip["order_id"]
        masked_oid = _mask_order_tail(raw_oid) if raw_oid else "未提供"
        route = (
            f"{trip['origin']} → {trip['destination']}"
            if (trip["origin"] and trip["destination"])
            else (trip["origin"] or trip["destination"] or "起终点未标注")
        )
        lines = [
            f"类型：{trip['trip_type']} · 状态：{trip['status']}",
            f"时间：{trip['trip_time'] or '未标注'}",
            f"行程：{route}",
            f"费用：{_format_cny(trip['fare']) if trip['fare'] is not None else '未标注'}",
            f"订单尾号：{masked_oid}",
        ]
        if trip["notes"]:
            lines.append(f"备注（已脱敏）：{trip['notes']}")
        # Second redaction pass over final rendered title & body to guarantee zero leakage
        body = _redact_dida_privacy("\n".join(lines), extra_secrets=(raw_oid,))
        title = _redact_dida_privacy(
            f"嘀嗒{trip['trip_type']} · {route} · {_format_cny(trip['fare']) if trip['fare'] is not None else trip['status']}",
            extra_secrets=(raw_oid,),
        )
        key_src = raw_oid or f"{trip['trip_time']}|{route}|{trip['fare']}"
        key_hash = hashlib.sha256(key_src.encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"dida-chuxing:trip:{key_hash}",
                str(trip["ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# Adapter 5: air-china (Ticketing Notifications, OFD/XML E-Receipts & Reissue Linkage)
# ---------------------------------------------------------------------------

_AIR_CHINA_REISSUE_ORIG_RE = re.compile(
    r"(?:原票号|旧票号|原电子客票号|换开原票号|关联原票号|Original\s*Ticket(?:\s*No\.?)?|Exchanged\s*From|Reissued\s*From)\s*[:：#]?\s*(\d{3}[-\s]?\d{10}|\d{3}[-\s]?\*+\d{4})",
    re.IGNORECASE,
)
_AIR_CHINA_REISSUE_NEW_RE = re.compile(
    r"(?:新票号|改签后新票号|换开新票号|New\s*Ticket(?:\s*No\.?)?|Reissued\s*To)\s*[:：#]?\s*(\d{3}[-\s]?\d{10}|\d{3}[-\s]?\*+\d{4})",
    re.IGNORECASE,
)
_AIR_CHINA_TICKET_LABELED_RE = re.compile(
    r"(?:电子客票号码?|客票号码?|票号|Ticket\s*(?:No\.?|Number))\s*[:：#]?\s*(\d{3}[-\s]?\d{10}|\d{3}[-\s]?\*+\d{4})",
    re.IGNORECASE,
)


def _parse_airline_structured_status(val):
    s = str(val or "").strip().lower()
    if not s:
        return None
    if any(k in s for k in ("已退票", "退票成功", "退款成功", "已取消", "cancelled", "canceled", "refunded")) or s in ("退票", "取消"):
        return "refunded"
    if any(k in s for k in ("已改签", "改签成功", "换开", "reissued", "exchanged", "changed")) or s == "改签":
        return "reissued"
    if any(k in s for k in ("已出票", "出票成功", "电子客票行程单", "电子行程单", "正常", "有效", "ticketed", "issued")) or s == "出票":
        return "ticketed"
    return None


def _normalize_airline_status(raw_status, text=""):
    # 1. Trust explicit structured status first!
    explicit = _parse_airline_structured_status(raw_status)
    if explicit is not None:
        return explicit

    # 2. Strip policy & negated clauses before scanning free text
    cleaned = _strip_policy_and_negations(text)
    m_st = _EXPLICIT_STATUS_LINE_RE.search(cleaned)
    if m_st:
        parsed_line = _parse_airline_structured_status(m_st.group(1))
        if parsed_line is not None:
            return parsed_line

    low = cleaned.lower()
    if any(
        k in low
        for k in (
            "已退票",
            "退票成功",
            "退款成功",
            "已取消",
            "ticket refunded",
            "has been refunded",
            "ticket cancelled",
            "ticket canceled",
            "has been cancelled",
        )
    ):
        return "refunded"
    if any(k in low for k in ("已改签", "改签成功", "换开新票", "改签换开", "reissued", "exchanged")):
        return "reissued"
    return "ticketed"


def _extract_air_china_from_text(text, *, meta=None, subject="", fallback_ts_ms=None, source_file="", fmt="text"):
    meta = meta or {}
    combined = f"{subject}\n{text}".strip()
    if not combined and not meta:
        return None

    orig_ticket = _normalize_ticket_digits(
        meta.get("原票号")
        or meta.get("OldTicketNo")
        or meta.get("OriginalTicketNo")
        or meta.get("original_ticket_no")
        or ""
    )
    if not orig_ticket:
        m_o = _AIR_CHINA_REISSUE_ORIG_RE.search(combined)
        if m_o:
            orig_ticket = _normalize_ticket_digits(m_o.group(1))

    new_ticket = _normalize_ticket_digits(
        meta.get("新票号") or meta.get("NewTicketNo") or meta.get("new_ticket_no") or ""
    )
    if not new_ticket:
        m_n = _AIR_CHINA_REISSUE_NEW_RE.search(combined)
        if m_n:
            new_ticket = _normalize_ticket_digits(m_n.group(1))

    ticket_no = _normalize_ticket_digits(
        meta.get("电子客票号码")
        or meta.get("客票号码")
        or meta.get("票号")
        or meta.get("TicketNo")
        or meta.get("ticket_no")
        or ""
    )
    if not ticket_no:
        m_t = _AIR_CHINA_TICKET_LABELED_RE.search(combined)
        if m_t:
            ticket_no = _normalize_ticket_digits(m_t.group(1))
    if not ticket_no:
        all_tkts = [_normalize_ticket_digits(f"{m.group(1)}-{m.group(2)}") for m in _ETICKET_13_RE.finditer(combined)]
        for cand in all_tkts:
            if cand != orig_ticket:
                ticket_no = cand
                break
        if not ticket_no and all_tkts:
            ticket_no = all_tkts[0]

    # If a change notification provides both 原票号 and 新票号, treat 新票号 as the primary ticket of this record
    if new_ticket and (not ticket_no or ticket_no == orig_ticket):
        ticket_no = new_ticket

    m_fl = _FLIGHT_NO_RE.search(meta.get("航班号") or meta.get("FlightNo") or combined)
    flight_no = m_fl.group(1).upper() if m_fl else ""

    origin = str(meta.get("出发机场") or meta.get("始发地") or meta.get("Origin") or "").strip()
    destination = str(meta.get("到达机场") or meta.get("目的地") or meta.get("Destination") or "").strip()
    if not origin or not destination:
        m_rt = re.search(
            r"(?:航程|航段|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
            combined,
        ) or re.search(
            r"([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9]{2,16})",
            combined,
        )
        if m_rt:
            origin = origin or m_rt.group(1).strip()
            destination = destination or m_rt.group(2).strip()

    depart_time = str(meta.get("起飞时间") or meta.get("乘机时间") or meta.get("DepartTime") or "").strip()
    flight_date = str(meta.get("乘机日期") or meta.get("航班日期") or meta.get("FlightDate") or "").strip()
    if not depart_time:
        m_dt = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", combined)
        if m_dt:
            dt_obj, _, d_str = _parse_local_datetime(m_dt.group(1))
            if dt_obj:
                depart_time = dt_obj.strftime("%Y-%m-%d %H:%M")
                flight_date = flight_date or d_str
    if not flight_date:
        m_d = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})日?", depart_time or combined)
        if m_d:
            dt_d, _, d_str = _parse_local_datetime(m_d.group(1))
            if dt_d:
                flight_date = d_str

    total_amount = _parse_amount(
        meta.get("合计") or meta.get("总价") or meta.get("TotalAmount") or meta.get("total_amount")
    )
    if total_amount is None:
        m_amt = re.search(r"(?:合计|总价|票价合计|价税合计|实付)\s*[:：]?\s*[¥￥CNY\s]*(\d[\d,]*(?:\.\d{1,2})?)", combined)
        if m_amt:
            total_amount = _parse_amount(m_amt.group(1))

    status = _normalize_airline_status(meta.get("状态") or meta.get("Status") or "", combined)
    if orig_ticket and status == "ticketed":
        status = "reissued"

    if not any((ticket_no, flight_no, orig_ticket)):
        return None

    dt_ref, _, _ = _parse_local_datetime(depart_time or flight_date)
    ts_ms = int(dt_ref.timestamp() * 1000) if dt_ref else (fallback_ts_ms or int(time.time() * 1000))

    return {
        "ticket_no": ticket_no,
        "original_ticket_no": orig_ticket,
        "new_ticket_no": new_ticket if new_ticket != ticket_no else "",
        "flight_no": flight_no,
        "origin": origin,
        "destination": destination,
        "flight_date": flight_date,
        "depart_time": depart_time,
        "total_amount": total_amount,
        "status": status,
        "formats": [fmt],
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def _extract_air_china_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    ticket_no = _normalize_ticket_digits(
        rec.get("ticket_no") or rec.get("ticket_number") or rec.get("电子客票号") or rec.get("票号") or ""
    )
    orig_ticket = _normalize_ticket_digits(
        rec.get("original_ticket_no")
        or rec.get("old_ticket_no")
        or rec.get("exchanged_from")
        or rec.get("reissued_from")
        or rec.get("原票号")
        or rec.get("旧票号")
        or ""
    )
    new_ticket = _normalize_ticket_digits(
        rec.get("new_ticket_no") or rec.get("reissued_to") or rec.get("新票号") or ""
    )
    if new_ticket and (not ticket_no or ticket_no == orig_ticket):
        ticket_no = new_ticket

    flight_no = str(rec.get("flight_no") or rec.get("flight") or rec.get("航班号") or "").strip().upper()
    origin = str(rec.get("origin") or rec.get("departure") or rec.get("from") or rec.get("出发") or "").strip()
    destination = str(rec.get("destination") or rec.get("arrival") or rec.get("to") or rec.get("到达") or "").strip()
    depart_time = str(rec.get("depart_time") or rec.get("departure_time") or rec.get("起飞时间") or "").strip()
    flight_date = str(rec.get("flight_date") or rec.get("date") or rec.get("乘机日期") or "").strip()
    dt_d, _, d_str = _parse_local_datetime(depart_time or flight_date)
    if not flight_date and d_str:
        flight_date = d_str
    total_amount = _parse_amount(
        rec.get("total_amount") if rec.get("total_amount") is not None else (rec.get("amount") or rec.get("合计") or rec.get("金额"))
    )
    status = _normalize_airline_status(
        rec.get("status") or rec.get("状态") or "",
        str(rec.get("note") or ""),
    )
    if orig_ticket and status == "ticketed":
        status = "reissued"

    if not any((ticket_no, flight_no, orig_ticket)):
        return None

    ts_ms = int(dt_d.timestamp() * 1000) if dt_d else (fallback_ts_ms or int(time.time() * 1000))
    return {
        "ticket_no": ticket_no,
        "original_ticket_no": orig_ticket,
        "new_ticket_no": new_ticket if new_ticket != ticket_no else "",
        "flight_no": flight_no,
        "origin": origin,
        "destination": destination,
        "flight_date": flight_date,
        "depart_time": depart_time,
        "total_amount": total_amount,
        "status": status,
        "formats": ["structured"],
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def air_china_sync(cs, scope=""):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if raw_scope.lower().startswith(("http://", "https://", "ftp://", "file://")):
        raise cs.Failure("destination")

    files = _collect_local_files(
        cs, raw_scope, (".eml", ".txt", ".json", ".jsonl", ".ndjson", ".csv", ".xml", ".ofd")
    )
    raw_items = []
    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".ofd":
            ofd_text, ofd_meta = _extract_ofd_text_and_meta(cs, fpath)
            item = _extract_air_china_from_text(
                ofd_text, meta=ofd_meta, fallback_ts_ms=mtime_ms, source_file=fpath.name, fmt="ofd"
            )
            if item:
                raw_items.append(item)
        elif suffix == ".xml":
            xml_text, xml_fields, _ = _extract_xml_text_and_fields(cs, fpath)
            item = _extract_air_china_from_text(
                xml_text, meta=xml_fields, fallback_ts_ms=mtime_ms, source_file=fpath.name, fmt="xml"
            )
            if item:
                raw_items.append(item)
        elif suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            item = _extract_air_china_from_text(
                parsed["body"],
                subject=parsed["subject"],
                fallback_ts_ms=parsed["ts_ms"],
                source_file=fpath.name,
                fmt="eml",
            )
            if item:
                raw_items.append(item)
            for aname, aext, abytes in parsed.get("attachments") or []:
                el = aext.lower()
                try:
                    if el == ".ofd":
                        otxt, ometa = _extract_ofd_text_and_meta(cs, abytes)
                        ait = _extract_air_china_from_text(otxt, meta=ometa, fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="ofd")
                        if ait:
                            raw_items.append(ait)
                    elif el == ".xml":
                        xtxt, xfields, _ = _extract_xml_text_and_fields(cs, abytes)
                        ait = _extract_air_china_from_text(xtxt, meta=xfields, fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="xml")
                        if ait:
                            raw_items.append(ait)
                    elif el in (".html", ".htm"):
                        ait = _extract_air_china_from_text(cs._html_to_text(_decode_bytes_safe(cs, abytes)), subject=parsed["subject"], fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="html")
                        if ait:
                            raw_items.append(ait)
                    elif el == ".txt":
                        ait = _extract_air_china_from_text(_decode_bytes_safe(cs, abytes), subject=parsed["subject"], fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="txt")
                        if ait:
                            raw_items.append(ait)
                except Exception:
                    continue
        elif suffix == ".txt":
            text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            item = _extract_air_china_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name, fmt="txt")
            if item:
                raw_items.append(item)
        else:
            records = _load_records_local(cs, fpath)
            for rec in records[:1000]:
                item = _extract_air_china_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if item:
                    raw_items.append(item)

    if not raw_items:
        raise cs.Failure("empty")

    # Merge records per ticket number & build reissue links (原票号 -> 新票号)
    by_ticket = {}
    reissue_forward = {}  # old_ticket -> new_ticket
    reissue_backward = {}  # new_ticket -> old_ticket
    all_raw_tickets = set()

    for it in raw_items:
        tno = it["ticket_no"]
        otno = it["original_ticket_no"]
        ntno = it["new_ticket_no"]
        for raw_t in (tno, otno, ntno):
            if raw_t:
                all_raw_tickets.add(raw_t)
        if otno and tno and otno != tno:
            reissue_forward[otno] = tno
            reissue_backward[tno] = otno
        if tno and ntno and ntno != tno:
            reissue_forward[tno] = ntno
            reissue_backward[ntno] = tno

        key = tno or f"NOTKT:{it['flight_no']}:{it['flight_date']}:{it['origin']}"
        if key not in by_ticket:
            by_ticket[key] = dict(it)
            by_ticket[key]["formats"] = list(it["formats"])
        else:
            cur = by_ticket[key]
            for fld in ("flight_no", "origin", "destination", "flight_date", "depart_time", "original_ticket_no", "new_ticket_no"):
                if not cur[fld] and it[fld]:
                    cur[fld] = it[fld]
            if cur["total_amount"] is None and it["total_amount"] is not None:
                cur["total_amount"] = it["total_amount"]
            if it["status"] == "refunded":
                cur["status"] = "refunded"
            elif it["status"] == "reissued" and cur["status"] != "refunded":
                cur["status"] = "reissued"
            for fm in it["formats"]:
                if fm not in cur["formats"]:
                    cur["formats"].append(fm)
            cur["ts_ms"] = max(cur["ts_ms"], it["ts_ms"])

    # Mark superseded original tickets and construct full reissue chains
    def _build_chain(tno):
        if not tno:
            return []
        head = tno
        visited = {head}
        while head in reissue_backward and reissue_backward[head] not in visited:
            head = reissue_backward[head]
            visited.add(head)
        chain = [head]
        cur_t = head
        while cur_t in reissue_forward and reissue_forward[cur_t] not in chain:
            cur_t = reissue_forward[cur_t]
            chain.append(cur_t)
        return chain if len(chain) > 1 else []

    tickets = list(by_ticket.values())
    for t in tickets:
        tno = t["ticket_no"]
        if tno and tno in reissue_forward and t["status"] != "refunded":
            t["status"] = "exchanged_old"
        t["chain"] = _build_chain(tno)

    tickets.sort(key=lambda x: (x["depart_time"] or x["flight_date"] or "", x["ts_ms"]), reverse=True)
    reissue_count = sum(1 for t in tickets if t["chain"])
    latest_ms = max(t["ts_ms"] for t in tickets)

    status_zh_map = {
        "ticketed": "已出票",
        "reissued": "改签新票",
        "exchanged_old": "已改签换开（旧票）",
        "refunded": "已退票",
    }

    rows = [
        cs.entry(
            "air-china:summary",
            str(latest_ms),
            f"中国国航电子行程单（{len(tickets)} 张客票 · {reissue_count} 条改签关联）",
            "\n".join(
                [
                    "模式：中国国航出票通知与电子行程单（支持 .eml/.txt/.json/.csv/.xml/.ofd）本地离线解析",
                    f"解析记录：{len(raw_items)} 份 · 归并客票：{len(tickets)} 张 · 改签换开链路关联：{reissue_count} 条",
                    "安全与追踪：电子客票号统一脱敏为 999-****5678 格式，并自动关联改签新旧票号（原票号 -> 新票号）以便追溯。",
                ]
            ),
            mine=1,
        )
    ]

    for t in tickets[:500]:
        masked_tkt = _mask_ticket_number(t["ticket_no"]) if t["ticket_no"] else "未提供"
        st_zh = status_zh_map.get(t["status"], t["status"])
        route = (
            f"{t['origin']} → {t['destination']}"
            if (t["origin"] and t["destination"])
            else (t["origin"] or t["destination"] or "航程未标注")
        )
        lines = [
            f"票号（脱敏）：{masked_tkt}",
            f"状态：{st_zh} ({t['status']})",
            f"航班号：{t['flight_no'] or '未标注'}",
            f"航程：{route}",
            f"时刻：{t['depart_time'] or t['flight_date'] or '未标注'}",
        ]
        if t["total_amount"] is not None:
            lines.append(f"行程单金额：{_format_cny(t['total_amount'])}")
        if t["chain"]:
            masked_chain = " -> ".join(_mask_ticket_number(x) for x in t["chain"])
            lines.append(f"改签关联（原票号 -> 新票号）：{masked_chain}")
        lines.append(f"来源格式：{', '.join(t['formats'])}")

        body = _mask_sensitive_text("\n".join(lines), extra_tickets=all_raw_tickets)
        title = _mask_sensitive_text(
            f"中国国航 [{st_zh}] · {t['flight_no'] or '客票'} · {route} ({masked_tkt})",
            extra_tickets=all_raw_tickets,
        )
        key_src = t["ticket_no"] or f"{t['flight_no']}|{t['flight_date']}|{route}"
        key_hash = hashlib.sha256(key_src.encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"air-china:ticket:{key_hash}",
                str(t["ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# Adapter 6: china-southern (784 Prefix Validation, (ticket_tail, date) Reconciliation & Agency/Intl Flag)
# ---------------------------------------------------------------------------

_CS_AGENCY_INTL_WARNING = "代理出票/国际客票 · 请单独核对开具渠道"

_INTL_AIRPORT_CODES = {
    "HKG", "MFM", "TPE", "TSA", "KHH",
    "NRT", "HND", "KIX", "NGO", "FUK", "CTS",
    "ICN", "GMP", "PUS", "CJU",
    "SIN", "BKK", "DMK", "HKT", "KUL", "SGN", "HAN", "MNL", "CGK", "DPS", "PNH", "RGN",
    "DXB", "AUH", "DOH", "IST",
    "LHR", "LGW", "CDG", "FRA", "MUC", "AMS", "MAD", "BCN", "FCO", "MXP", "ZRH", "VIE", "SVO",
    "LAX", "SFO", "JFK", "EWR", "ORD", "SEA", "DFW", "BOS", "IAD", "YVR", "YYZ",
    "SYD", "MEL", "BNE", "AKL",
}
_INTL_CITY_HINTS = (
    "东京", "成田", "羽田", "大阪", "关西", "首尔", "仁川", "新加坡", "曼谷", "吉隆坡",
    "悉尼", "墨尔本", "奥克兰", "伦敦", "巴黎", "法兰克福", "阿姆斯特丹", "洛杉矶", "旧金山",
    "纽约", "温哥华", "多伦多", "迪拜", "香港", "澳门", "台北", "高雄",
    "tokyo", "osaka", "seoul", "singapore", "bangkok", "sydney", "london", "paris",
    "frankfurt", "amsterdam", "los angeles", "new york", "vancouver", "dubai", "hong kong",
)
_AGENCY_ZH_HINTS = (
    "机票代理",
    "第三方代理",
    "第三方出票",
    "代售",
    "旅行社",
    "携程",
    "去哪儿",
    "飞猪",
    "同程",
    "代理出票",
    "代理人",
    "代理商",
    "代理",
)
_AGENCY_EN_RE = re.compile(
    r"\b(?:ota|agency|agent|third[\s_-]?party|reseller|broker|travel[\s_-]?agency)\b",
    re.IGNORECASE,
)
_INTL_EN_RE = re.compile(r"\b(?:international|intl)\b", re.IGNORECASE)


def _is_cs_agency_or_intl(rec_text, *, origin="", destination="", channel="", route_type="", is_intl=False, prefix=""):
    reasons = []
    # Strip negated "非代理" so it never falsely triggers agency detection
    clean_text = re.sub(r"非代理[^\s，。；,]*", "", str(rec_text or ""))
    clean_ch = re.sub(r"非代理[^\s，。；,]*", "", str(channel or ""))
    combined_vals = f"{clean_text} {origin} {destination} {clean_ch} {route_type}"
    low_all = combined_vals.lower()

    if prefix and prefix != "784":
        reasons.append(f"非南航784前缀({prefix})")

    if (
        is_intl
        or any(k in low_all for k in ("国际客票", "国际航段", "国际航班", "港澳台"))
        or bool(_INTL_EN_RE.search(combined_vals))
    ):
        reasons.append("国际/地区客票")
    else:
        for text_part in (origin, destination):
            if not text_part:
                continue
            codes = re.findall(r"(?<![A-Za-z])([A-Z]{3})(?![A-Za-z])", text_part.upper())
            if any(c in _INTL_AIRPORT_CODES for c in codes) or any(h in text_part.lower() for h in _INTL_CITY_HINTS):
                reasons.append("国际/地区航段")
                break

    ch_low = clean_ch.lower()
    has_agency_zh = any(k in ch_low for k in _AGENCY_ZH_HINTS) or any(k in low_all for k in _AGENCY_ZH_HINTS)
    has_agency_en = bool(_AGENCY_EN_RE.search(clean_ch)) or bool(_AGENCY_EN_RE.search(combined_vals))
    if has_agency_zh or has_agency_en:
        if not any(k in ch_low for k in ("南航直销", "官网直销", "csair_direct", "direct")):
            reasons.append("代理/OTA渠道")

    return bool(reasons), reasons


def _extract_cs_from_text(text, *, meta=None, values_text=None, subject="", fallback_ts_ms=None, source_file="", fmt="text"):
    meta = meta or {}
    combined = f"{subject}\n{text}".strip()
    if not combined and not meta:
        return None

    ticket_no = _normalize_ticket_digits(
        meta.get("电子客票号码")
        or meta.get("客票号码")
        or meta.get("票号")
        or meta.get("TicketNo")
        or meta.get("ticket_no")
        or ""
    )
    if not ticket_no:
        m_t = _AIR_CHINA_TICKET_LABELED_RE.search(combined)
        if m_t:
            ticket_no = _normalize_ticket_digits(m_t.group(1))
    if not ticket_no:
        m_13 = _ETICKET_13_RE.search(combined)
        if m_13:
            ticket_no = _normalize_ticket_digits(f"{m_13.group(1)}-{m_13.group(2)}")
    if not ticket_no:
        m_masked = re.search(r"((?:\d{3}-)?\*+\d{4})", combined)
        if m_masked:
            ticket_no = _normalize_ticket_digits(m_masked.group(1))

    m_fl = _FLIGHT_NO_RE.search(meta.get("航班号") or meta.get("FlightNo") or combined)
    flight_no = m_fl.group(1).upper() if m_fl else ""

    origin = str(meta.get("出发机场") or meta.get("始发地") or meta.get("Origin") or "").strip()
    destination = str(meta.get("到达机场") or meta.get("目的地") or meta.get("Destination") or "").strip()
    if not origin or not destination:
        m_rt = re.search(
            r"(?:航程|航段|行程|路线)\s*[:：]\s*([\u4e00-\u9fffA-Za-z0-9()（）]{2,20})\s*(?:→|->|—|–|飞往|至|-)\s*([\u4e00-\u9fffA-Za-z0-9()（）]{2,20})",
            combined,
        ) or re.search(
            r"([\u4e00-\u9fffA-Za-z0-9()（）]{2,20})\s*(?:→|->|—|–|飞往)\s*([\u4e00-\u9fffA-Za-z0-9()（）]{2,20})",
            combined,
        )
        if m_rt:
            origin = origin or m_rt.group(1).strip()
            destination = destination or m_rt.group(2).strip()

    depart_time = str(meta.get("起飞时间") or meta.get("乘机时间") or meta.get("DepartTime") or "").strip()
    flight_date = str(meta.get("乘机日期") or meta.get("航班日期") or meta.get("FlightDate") or "").strip()
    if not depart_time:
        m_dt = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?\s*\d{1,2}:\d{2})", combined)
        if m_dt:
            dt_obj, _, d_str = _parse_local_datetime(m_dt.group(1))
            if dt_obj:
                depart_time = dt_obj.strftime("%Y-%m-%d %H:%M")
                flight_date = flight_date or d_str
    if not flight_date:
        m_d = re.search(r"(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})日?", depart_time or combined)
        if m_d:
            dt_d, _, d_str = _parse_local_datetime(m_d.group(1))
            if dt_d:
                flight_date = d_str

    total_amount = _parse_amount(
        meta.get("合计") or meta.get("总价") or meta.get("TotalAmount") or meta.get("total_amount")
    )
    if total_amount is None:
        m_amt = re.search(r"(?:合计|总价|票价合计|价税合计|实付)\s*[:：]?\s*[¥￥CNY\s]*(\d[\d,]*(?:\.\d{1,2})?)", combined)
        if m_amt:
            total_amount = _parse_amount(m_amt.group(1))

    channel = str(meta.get("出票渠道") or meta.get("填开单位") or meta.get("IssueChannel") or meta.get("channel") or "").strip()
    if not channel:
        m_ch = re.search(r"(?:出票渠道|填开单位|销售单位|渠道)\s*[:：]\s*([^\n\r]{2,40})", combined)
        if m_ch:
            channel = m_ch.group(1).strip()

    route_type = str(meta.get("航线类型") or meta.get("DomesticInternational") or meta.get("route_type") or "").strip()
    status = _normalize_airline_status(meta.get("状态") or meta.get("Status") or "", combined)

    if not any((ticket_no, flight_no)):
        return None

    prefix = _ticket_prefix_3(ticket_no)
    tail = _ticket_tail_4(ticket_no)
    # Inspect values_text (never raw XML tag names like <TotalAmount>) for channel/intl flags
    check_text = values_text if values_text is not None else combined
    flagged, flag_reasons = _is_cs_agency_or_intl(
        check_text,
        origin=origin,
        destination=destination,
        channel=channel,
        route_type=route_type,
        prefix=prefix,
    )
    is_receipt = fmt in ("ofd", "xml") or any(k in combined for k in ("电子客票行程单", "电子行程单", "发票号码"))
    dt_ref, _, _ = _parse_local_datetime(depart_time or flight_date)
    ts_ms = int(dt_ref.timestamp() * 1000) if dt_ref else (fallback_ts_ms or int(time.time() * 1000))

    return {
        "ticket_no": ticket_no,
        "prefix": prefix,
        "ticket_tail": tail,
        "flight_no": flight_no,
        "origin": origin,
        "destination": destination,
        "flight_date": flight_date,
        "depart_time": depart_time,
        "total_amount": total_amount,
        "channel": channel,
        "status": status,
        "is_receipt": is_receipt,
        "flagged_agency_or_intl": flagged,
        "flag_reasons": flag_reasons,
        "formats": [fmt],
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def _extract_cs_from_dict(rec, *, fallback_ts_ms=None, source_file=""):
    if not isinstance(rec, dict):
        return None
    ticket_no = _normalize_ticket_digits(
        rec.get("ticket_no")
        or rec.get("ticket_number")
        or rec.get("ticket_tail")
        or rec.get("电子客票号")
        or rec.get("票号")
        or ""
    )
    flight_no = str(rec.get("flight_no") or rec.get("flight") or rec.get("航班号") or "").strip().upper()
    origin = str(rec.get("origin") or rec.get("departure") or rec.get("from") or rec.get("出发") or "").strip()
    destination = str(rec.get("destination") or rec.get("arrival") or rec.get("to") or rec.get("到达") or "").strip()
    depart_time = str(rec.get("depart_time") or rec.get("departure_time") or rec.get("起飞时间") or "").strip()
    flight_date = str(rec.get("flight_date") or rec.get("date") or rec.get("乘机日期") or "").strip()
    dt_d, _, d_str = _parse_local_datetime(depart_time or flight_date)
    if not flight_date and d_str:
        flight_date = d_str
    total_amount = _parse_amount(
        rec.get("total_amount") if rec.get("total_amount") is not None else (rec.get("amount") or rec.get("合计") or rec.get("金额"))
    )
    channel = str(rec.get("issue_channel") or rec.get("channel") or rec.get("issuer") or rec.get("出票渠道") or "").strip()
    route_type = str(rec.get("route_type") or rec.get("scope") or rec.get("航线类型") or "").strip()
    is_intl = bool(rec.get("is_international") or rec.get("international"))
    status = _normalize_airline_status(rec.get("status") or rec.get("状态") or "", str(rec.get("note") or ""))
    doc_kind = str(rec.get("doc_type") or rec.get("record_type") or rec.get("单据类型") or "").lower()
    is_receipt = any(k in doc_kind for k in ("receipt", "itinerary", "ofd", "xml", "行程单"))

    if not any((ticket_no, flight_no)):
        return None

    prefix = _ticket_prefix_3(ticket_no)
    tail = _ticket_tail_4(ticket_no)
    is_agency_flag = bool(rec.get("is_agency") or rec.get("agency"))
    val_text = _nonempty_values_text(rec)
    flagged, flag_reasons = _is_cs_agency_or_intl(
        val_text,
        origin=origin,
        destination=destination,
        channel=channel or ("agency" if is_agency_flag else ""),
        route_type=route_type,
        is_intl=is_intl,
        prefix=prefix,
    )
    ts_ms = int(dt_d.timestamp() * 1000) if dt_d else (fallback_ts_ms or int(time.time() * 1000))
    return {
        "ticket_no": ticket_no,
        "prefix": prefix,
        "ticket_tail": tail,
        "flight_no": flight_no,
        "origin": origin,
        "destination": destination,
        "flight_date": flight_date,
        "depart_time": depart_time,
        "total_amount": total_amount,
        "channel": channel,
        "status": status,
        "is_receipt": is_receipt,
        "flagged_agency_or_intl": flagged,
        "flag_reasons": flag_reasons,
        "formats": [doc_kind or "structured"],
        "ts_ms": ts_ms,
        "source_file": source_file,
    }


def china_southern_sync(cs, scope=""):
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if raw_scope.lower().startswith(("http://", "https://", "ftp://", "file://")):
        raise cs.Failure("destination")

    files = _collect_local_files(
        cs, raw_scope, (".eml", ".txt", ".json", ".jsonl", ".ndjson", ".csv", ".xml", ".ofd")
    )
    raw_items = []
    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".ofd":
            ofd_text, ofd_meta = _extract_ofd_text_and_meta(cs, fpath)
            item = _extract_cs_from_text(
                ofd_text, meta=ofd_meta, fallback_ts_ms=mtime_ms, source_file=fpath.name, fmt="ofd"
            )
            if item:
                raw_items.append(item)
        elif suffix == ".xml":
            xml_text, xml_fields, xml_values = _extract_xml_text_and_fields(cs, fpath)
            item = _extract_cs_from_text(
                xml_text,
                meta=xml_fields,
                values_text=xml_values,
                fallback_ts_ms=mtime_ms,
                source_file=fpath.name,
                fmt="xml",
            )
            if item:
                raw_items.append(item)
        elif suffix == ".eml":
            parsed = _parse_eml_bytes(cs, _read_bytes_safe(cs, fpath), fallback_ts_ms=mtime_ms)
            item = _extract_cs_from_text(
                parsed["body"],
                subject=parsed["subject"],
                fallback_ts_ms=parsed["ts_ms"],
                source_file=fpath.name,
                fmt="eml",
            )
            if item:
                raw_items.append(item)
            for aname, aext, abytes in parsed.get("attachments") or []:
                el = aext.lower()
                try:
                    if el == ".ofd":
                        otxt, ometa = _extract_ofd_text_and_meta(cs, abytes)
                        ait = _extract_cs_from_text(otxt, meta=ometa, fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="ofd")
                        if ait:
                            raw_items.append(ait)
                    elif el == ".xml":
                        xtxt, xfields, xvals = _extract_xml_text_and_fields(cs, abytes)
                        ait = _extract_cs_from_text(xtxt, meta=xfields, values_text=xvals, fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="xml")
                        if ait:
                            raw_items.append(ait)
                    elif el in (".html", ".htm"):
                        ait = _extract_cs_from_text(cs._html_to_text(_decode_bytes_safe(cs, abytes)), subject=parsed["subject"], fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="html")
                        if ait:
                            raw_items.append(ait)
                    elif el == ".txt":
                        ait = _extract_cs_from_text(_decode_bytes_safe(cs, abytes), subject=parsed["subject"], fallback_ts_ms=parsed["ts_ms"], source_file=f"{fpath.name}:{aname}", fmt="txt")
                        if ait:
                            raw_items.append(ait)
                except Exception:
                    continue
        elif suffix == ".txt":
            text = _decode_bytes_safe(cs, _read_bytes_safe(cs, fpath))
            item = _extract_cs_from_text(text, fallback_ts_ms=mtime_ms, source_file=fpath.name, fmt="txt")
            if item:
                raw_items.append(item)
        else:
            records = _load_records_local(cs, fpath)
            for rec in records[:1000]:
                item = _extract_cs_from_dict(rec, fallback_ts_ms=mtime_ms, source_file=fpath.name)
                if item:
                    raw_items.append(item)

    if not raw_items:
        raise cs.Failure("empty")

    # Reconcile notifications & e-receipts strictly by (ticket_tail, date)
    reconciled = {}
    all_raw_tickets = set()
    for it in raw_items:
        if it["ticket_no"]:
            all_raw_tickets.add(it["ticket_no"])
        key = (
            (it["ticket_tail"], it["flight_date"])
            if (it["ticket_tail"] and it["flight_date"])
            else (it["ticket_no"] or it["flight_no"], it["flight_date"])
        )
        if key not in reconciled:
            rec_obj = dict(it)
            rec_obj["flag_reasons"] = list(it["flag_reasons"])
            rec_obj["formats"] = list(it["formats"])
            rec_obj["source_count"] = 1
            reconciled[key] = rec_obj
        else:
            cur = reconciled[key]
            cur["source_count"] += 1
            # Prefer full 13-digit ticket with prefix over tail-only notification
            if not cur["prefix"] and it["prefix"]:
                cur["prefix"] = it["prefix"]
                cur["ticket_no"] = it["ticket_no"]
            for fld in ("flight_no", "origin", "destination", "depart_time", "channel"):
                if not cur[fld] and it[fld]:
                    cur[fld] = it[fld]
            if cur["total_amount"] is None and it["total_amount"] is not None:
                cur["total_amount"] = it["total_amount"]
            if it["is_receipt"]:
                cur["is_receipt"] = True
            if it["status"] == "refunded":
                cur["status"] = "refunded"
            elif it["status"] == "reissued" and cur["status"] != "refunded":
                cur["status"] = "reissued"
            if it["flagged_agency_or_intl"]:
                cur["flagged_agency_or_intl"] = True
                for r in it["flag_reasons"]:
                    if r not in cur["flag_reasons"]:
                        cur["flag_reasons"].append(r)
            for fm in it["formats"]:
                if fm not in cur["formats"]:
                    cur["formats"].append(fm)
            cur["ts_ms"] = max(cur["ts_ms"], it["ts_ms"])

    items = sorted(reconciled.values(), key=lambda x: (x["flight_date"] or "", x["depart_time"] or "", x["ts_ms"]), reverse=True)
    direct_784_cnt = sum(1 for x in items if x["prefix"] == "784" and not x["flagged_agency_or_intl"])
    flagged_cnt = sum(1 for x in items if x["flagged_agency_or_intl"])
    latest_ms = max(x["ts_ms"] for x in items)

    status_zh_map = {"ticketed": "已出票", "reissued": "已改签", "refunded": "已退票"}

    rows = [
        cs.entry(
            "china-southern:summary",
            str(latest_ms),
            f"南方航空电子行程单（{len(items)} 张客票 · 784直销 {direct_784_cnt} · 需核对 {flagged_cnt}）",
            "\n".join(
                [
                    "模式：南方航空出票/改签通知与 784 电子客票行程单（支持 .eml/.txt/.json/.csv/.xml/.ofd）本地离线解析",
                    f"解析记录：{len(raw_items)} 份 · 按 (票号尾号, 日期) 对账合并后：{len(items)} 张客票",
                    f"784 前缀直销客票：{direct_784_cnt} 张 · 代理出票或国际客票提醒：{flagged_cnt} 张",
                    f"校验规则：对境内直销电子行程单校验 784 航司前缀；非 784、代理/OTA 出票或国际客票均显式标记「{_CS_AGENCY_INTL_WARNING}」。",
                ]
            ),
            mine=1,
        )
    ]

    for item in items[:500]:
        masked_tkt = _mask_ticket_number(item["ticket_no"]) if item["ticket_no"] else (f"****{item['ticket_tail']}" if item["ticket_tail"] else "未提供")
        st_zh = status_zh_map.get(item["status"], item["status"])
        route = (
            f"{item['origin']} → {item['destination']}"
            if (item["origin"] and item["destination"])
            else (item["origin"] or item["destination"] or "航程未标注")
        )
        prefix_ok = item["prefix"] == "784" and not item["flagged_agency_or_intl"]
        if item["flagged_agency_or_intl"]:
            verify_line = f"{_CS_AGENCY_INTL_WARNING}（原因：{'、'.join(item['flag_reasons'])}）"
        elif prefix_ok:
            verify_line = "南航直销 784 电子客票（前缀校验通过）"
        else:
            verify_line = "未检测到完整 784 票号前缀，建议补充官方电子行程单核对"

        lines = [
            f"票号（脱敏）：{masked_tkt}",
            f"状态：{st_zh} ({item['status']})",
            f"航班号：{item['flight_no'] or '未标注'}",
            f"航程：{route}",
            f"乘机日期：{item['flight_date'] or '未标注'} · 起飞：{item['depart_time'] or '未标注'}",
            f"渠道校验：{verify_line}",
        ]
        if item["total_amount"] is not None:
            lines.append(f"行程单金额：{_format_cny(item['total_amount'])}")
        if item["channel"]:
            lines.append(f"记录渠道：{item['channel']}")
        lines.append(f"对账合并：{item['source_count']} 份来源（{', '.join(item['formats'])}）")

        body = _mask_sensitive_text("\n".join(lines), extra_tickets=all_raw_tickets)
        badge = "需核对渠道" if item["flagged_agency_or_intl"] else ("784直销" if prefix_ok else st_zh)
        title = _mask_sensitive_text(
            f"南方航空 [{badge}] · {item['flight_no'] or '客票'} · {route} ({masked_tkt})",
            extra_tickets=all_raw_tickets,
        )
        key_src = f"{item['ticket_tail'] or item['ticket_no']}|{item['flight_date']}|{item['flight_no']}"
        key_hash = hashlib.sha256(key_src.encode("utf-8")).hexdigest()[:12]
        rows.append(
            cs.entry(
                f"china-southern:ticket:{key_hash}",
                str(item["ts_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows

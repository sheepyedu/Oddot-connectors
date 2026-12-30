"""Staged Batch C3 Oddot connectors: Express Logistics (pure Python 3.12 stdlib only).

Connectors (100% offline/local safe parsing, zero network scraping):
  - sf-express: Offline SF Express waybill & shipping/delivery SMS/JSON/CSV/TXT parser
    with 11-digit mobile masking, waybill deduplication, official SF tracking URL,
    Kuaidi100 cross-reference note, and read-only local LiveMCP helper.
  - cainiao: Offline Cainiao Station / Guoguo arrival & pickup notification parser
    with (carrier, tracking_number) deduplication, station/address/arrival/deadline
    extraction, default pickup-code masking, automatic pickup-code clearance upon
    pickup/delivery, and read-only local LiveMCP helper.

Zero third-party imports; must import cleanly under `python3.12 -I -S -B`.
"""

from __future__ import annotations

import csv
import email.utils
import hashlib
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Catalog exports consumed by Exchange / connector_sources integration
# ---------------------------------------------------------------------------

EXTRA_HOSTS = set()
CLOUD_SERVICES = ()
ALL_NEW_SERVICES = ("sf-express", "cainiao")

SF_OFFICIAL_TRACKING_URL = "https://www.sf-express.com/chn/sc/waybill"
CAINIAO_OFFICIAL_URL = "https://www.cainiao.com"

SF_KUAIDI100_NOTE = (
    "实时路由提示：本连接器仅在本机离线解析运单与通知并生成顺丰官网查件链接，不抓包、不绕过验证；"
    "如您同时配置了「快递 100（kuaidi100）」连接器并明确同意提供收/寄件人手机号后 4 位校验，可在快递 100 中查询实时物流轨迹。"
)

MAX_LOCAL_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_DIR_BYTES = 64 * 1024 * 1024
MAX_LOCAL_FILES = 200
MAX_PARCELS = 1000
ALLOWED_LOCAL_EXTS = (".json", ".jsonl", ".ndjson", ".csv", ".txt")

ADAPTER_SPECS = [
    {
        "id": "sf-express",
        "zh": "顺丰速运",
        "en": "SF Express",
        "scope_zh": "离线解析顺丰运单号与通知，手机号脱敏并生成官网查件链接",
        "scope_en": "Offline SF waybill & SMS parser, phone masking & track URL",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": SF_OFFICIAL_TRACKING_URL,
        "portal_zh": "前往顺丰速运官网查件页",
        "portal_en": "Open Official SF Express Tracking",
        "symbol": "shippingbox.fill",
        "accent_group": "red",
        "live_mcp": {
            "enabled": True,
            "mode": "local_python",
            "local_python_action": "sf_express_parse_waybill",
            "read_actions": ["sf_express_parse_waybill"],
            "risk_default": "read",
            "offline_only": True,
        },
        "upstream_refs": [
            SF_OFFICIAL_TRACKING_URL,
        ],
        "kit_files": [
            "一键导入顺丰运单与通知.command",
            "sample-sf-express.json",
        ],
        "summary_notes": (
            "100% offline local parser for user-provided SF Express waybills (SF + 12-15 digits), "
            "SMS notifications, JSON/JSONL, CSV, and TXT files. Deduplicates by waybill number, "
            "masks 11-digit mobile phones (138****8000), tracks status progression, links to official "
            "SF tracking page, and notes optional Kuaidi100 live routing with tail-4 phone consent."
        ),
    },
    {
        "id": "cainiao",
        "zh": "菜鸟裹裹 / 菜鸟驿站",
        "en": "Cainiao Parcel & Station",
        "scope_zh": "离线解析菜鸟到件通知与取件时限，默认脱敏并自动清除已取件码",
        "scope_en": "Offline Cainiao notices, masked pickup codes & auto-clear",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": CAINIAO_OFFICIAL_URL,
        "portal_zh": "前往菜鸟官网了解驿站与包裹服务",
        "portal_en": "Open Official Cainiao Website",
        "symbol": "cube.box.fill",
        "accent_group": "blue",
        "live_mcp": {
            "enabled": True,
            "mode": "local_python",
            "local_python_action": "cainiao_parse_notice",
            "read_actions": ["cainiao_parse_notice"],
            "risk_default": "read",
            "offline_only": True,
        },
        "upstream_refs": [
            CAINIAO_OFFICIAL_URL,
        ],
        "kit_files": [
            "一键导入菜鸟到件通知.command",
            "sample-cainiao.json",
        ],
        "summary_notes": (
            "100% offline local parser for user-shared Cainiao station / Guoguo arrival and pickup "
            "notifications (SMS TXT, CSV, JSON/JSONL). Deduplicates by (carrier, tracking_number), "
            "masks pickup codes by default, and completely wipes pickup codes once picked up or delivered."
        ),
    },
]

# ---------------------------------------------------------------------------
# Regex patterns & normalization tables
# ---------------------------------------------------------------------------

_URL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_SF_WAYBILL_RE = re.compile(r"(?<![A-Za-z0-9])(SF\d{12,15})(?![A-Za-z0-9])", re.IGNORECASE)
_SF_LEGACY_12_RE = re.compile(r"(?<![A-Za-z0-9-])(\d{12})(?![A-Za-z0-9-])")
_SF_CONTEXT_RE = re.compile(r"(?:顺丰|sf[-_\s]?express|丰巢)", re.IGNORECASE)
_SF_DATE12_RE = re.compile(r"^20\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{4}$")
_FENGCHAO_CODE_RE = re.compile(
    r"((?:丰巢[^，。,；;\n]{0,20}?)?(?:取件码|开箱码|取货码|提取码|取件密码|密码|凭码)\s*[:：是为]?\s*[【\[\(（「『\"'“‘]*\s*)"
    r"(\d{6,8})(?![0-9])",
    re.IGNORECASE,
)
_FENGCHAO_CONTEXT_RE = re.compile(r"(?:丰巢|hive\s*box|快递柜|丰巢柜)", re.IGNORECASE)

# 11-digit mainland China mobile phone patterns (carefully bounded so 12-18 digit tracking IDs stay intact)
_MOBILE_INTL_RE = re.compile(
    r"(?<![A-Za-z0-9])(\+86[\s-]?)(1[3-9]\d)[\s-]?(\d{4})[\s-]?(\d{4})(?![A-Za-z0-9])"
)
_MOBILE_86_RE = re.compile(
    r"(?<![A-Za-z0-9+])(86)([\s-]?)(1[3-9]\d)([\s-]?)(\d{4})([\s-]?)(\d{4})(?![A-Za-z0-9])"
)
_MOBILE_SEP_RE = re.compile(
    r"(?<![A-Za-z0-9-])(1[3-9]\d)(?:[\s-]+(\d{4})[\s-]*|(\d{4})[\s-]+)(\d{4})(?![A-Za-z0-9-])"
)
_MOBILE_CONTIG_RE = re.compile(r"(?<![A-Za-z0-9])(1[3-9]\d)(\d{4})(\d{4})(?![A-Za-z0-9])")
_TRACKING_LABEL_PREFIX_RE = re.compile(
    r"(?:运单号|快递单号|快件单号|包裹单号|单号|订单号|waybill|tracking[\s_-]*(?:no|number)?)\s*[:：为#]?\s*$",
    re.IGNORECASE,
)

_SF_STATUS_LABELS = {
    "collected": "已揽收",
    "in_transit": "运输中",
    "out_for_delivery": "派送中",
    "delivered": "已签收",
    "pending": "待查询",
}
_SF_STATUS_RANK = {
    "pending": 0,
    "collected": 1,
    "in_transit": 2,
    "out_for_delivery": 3,
    "delivered": 4,
}

_CAINIAO_STATUS_LABELS = {
    "in_transit": "运输中",
    "awaiting_pickup": "待取件",
    "picked_up": "已取件",
    "delivered": "已签收",
    "returned": "已退回",
}
_CAINIAO_STATUS_RANK = {
    "in_transit": 1,
    "awaiting_pickup": 2,
    "picked_up": 3,
    "delivered": 3,
    "returned": 3,
}
_CAINIAO_TERMINAL_STATUSES = frozenset({"picked_up", "delivered", "returned"})

_CARRIER_CANONICAL_RULES = (
    ("顺丰速运", r"顺丰|sf[-_\s]?express|^sf\d{10,15}$"),
    ("中通快递", r"中通|zto"),
    ("圆通速递", r"圆通|yto|^yt\d{10,16}$"),
    ("韵达快递", r"韵达|yunda|^yd\d{10,16}$"),
    ("申通快递", r"申通|sto"),
    ("京东快递", r"京东(?:快递|物流|包裹)?|^jd[0-9a-z]{10,16}$"),
    ("极兔速递", r"极兔|j&t|jtexpress|^jt\d{10,16}$"),
    ("中国邮政EMS", r"中国邮政|邮政|ems|^e[a-z]\d{9}cn$"),
    ("德邦快递", r"德邦|deppon|^dpk\d{10,15}$"),
    ("跨越速运", r"跨越|^ky\d{10,15}$"),
    ("菜鸟速递", r"菜鸟速递|丹鸟|cainiao\s*express"),
    ("百世快递", r"百世|best\s*express"),
)

_PICKUP_CODE_LABELED_RE = re.compile(
    r"((?:取件码|提货码|取货码|开箱码|取件密码|提取码|货架号|凭码|请凭|pickup[\s_-]*code)\s*[:：是为]?\s*[【\[\(（「『\"'“‘]*\s*)"
    r"([A-Za-z0-9]{1,6}(?:[-—][A-Za-z0-9]{1,6}){1,3}|[A-Za-z]?\d{4,8})(?![0-9])",
    re.IGNORECASE,
)
_DASH_PICKUP_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9-])([A-Za-z]?\d{1,3}-\d{1,3}-\d{2,5})(?![A-Za-z0-9-])"
)
# 2-segment Cainiao shelf codes: letter+digits-digits (e.g. D8-6, A2-105) or 1-2 digits + 3-5 digits (e.g. 12-304)
_TWO_SEG_SHELF_CODE_RE = re.compile(
    r"(?<![+A-Za-z0-9-])([A-Za-z]\d{1,3}-\d{1,5}|\d{1,2}-\d{3,5})(?![A-Za-z0-9-*])"
)
_PROTECTED_DATE_RE = re.compile(
    r"(?:19|20)\d{2}(?:[-/.年]\d{1,2}[-/.月]\d{1,2}日?|年)"
)
_PROTECTED_TRACKING_RE = re.compile(
    r"(?:(?:运单号|快递单号|快件单号|包裹单号|单号)\s*[:：为]?\s*[A-Za-z0-9]{6,22}"
    r"|(?<![A-Za-z0-9])(?:SF|YT|YD|JD|JT|STO|ZTO|DPK|KY|TT|E[A-Z])[A-Za-z0-9]{9,18}(?![A-Za-z0-9]))",
    re.IGNORECASE,
)
_NEGATED_CAINIAO_TERMINAL_RE = re.compile(
    r"(?:\b(?:not(?:\s+yet)?|never|haven['’]?t|hasn['’]?t|didn['’]?t|still\s+not|yet\s+to\s+be)"
    r"\s+(?:been\s+)?(?:picked[\s_-]?up|delivered|signed|collected)\b"
    r"|\bunpicked(?:\s+up)?\b"
    r"|\bundelivered\b"
    r"|\bunsigned\b"
    r"|(?:尚未|还未|暂未|仍未|未)(?:取件|被取件|签收|出库|领取))",
    re.IGNORECASE,
)
_EXPLICIT_TIME_RE = re.compile(
    r"((?:20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)"
    r"|(?:\d{1,2}月\d{1,2}日\s*\d{1,2}:\d{2}))"
)

_BJ_TZ = timezone(timedelta(hours=8))

# ---------------------------------------------------------------------------
# Shared security, file-reading, timestamp, and privacy helpers
# ---------------------------------------------------------------------------


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_import_dir(connector_id):
    return Path.home() / "Documents" / "Oddot-Imports" / connector_id


def _reject_network_scope(cs, scope):
    raw = str(scope or "").strip()
    if not raw:
        return
    if _URL_SCHEME_RE.match(raw):
        raise cs.Failure("destination")
    low = raw.lower()
    if low.startswith(("http:", "https:", "ftp:", "file:", "ws:", "wss:", "//")):
        raise cs.Failure("destination")


def _looks_like_path_string(raw):
    s = str(raw or "").strip()
    if not s or "\n" in s or "\r" in s:
        return False
    if s.startswith(("/", "~", "./", "../")):
        return True
    p = Path(s).expanduser()
    if p.suffix.lower() in (
        ".json",
        ".jsonl",
        ".ndjson",
        ".csv",
        ".txt",
        ".xml",
        ".html",
        ".htm",
        ".zip",
        ".pdf",
        ".exe",
        ".sh",
        ".log",
        ".md",
    ):
        return True
    try:
        return p.is_symlink() or p.exists()
    except OSError:
        return False


def _read_text_safe(cs, path, *, max_bytes=None):
    limit = MAX_LOCAL_FILE_BYTES if max_bytes is None else max_bytes
    target = Path(path)
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists() or not target.is_file():
        raise cs.Failure("scope")
    if target.stat().st_size > limit:
        raise cs.Failure("size")
    raw = target.read_bytes()
    if len(raw) > limit:
        raise cs.Failure("size")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _collect_local_files(cs, scope_path, allowed_exts=ALLOWED_LOCAL_EXTS, *, max_files=MAX_LOCAL_FILES):
    raw = str(scope_path or "").strip()
    if not raw:
        raise cs.Failure("scope")
    _reject_network_scope(cs, raw)
    target = Path(raw).expanduser()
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
    if target.is_dir():
        files = []
        skipped_symlinks = 0
        total_bytes = 0
        for child in sorted(target.iterdir(), key=lambda p: p.name):
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                skipped_symlinks += 1
                continue
            if child.is_file() and child.suffix.lower() in allowed_exts:
                fsize = child.stat().st_size
                if fsize > MAX_LOCAL_FILE_BYTES:
                    raise cs.Failure("size")
                total_bytes += fsize
                if total_bytes > MAX_TOTAL_DIR_BYTES:
                    raise cs.Failure("size")
                files.append(child)
                if len(files) >= max_files:
                    break
        if not files:
            if skipped_symlinks > 0:
                raise cs.Failure("size")
            raise cs.Failure("empty")
        return files
    raise cs.Failure("scope")


def _collect_default_import_files(cs, connector_id):
    default_dir = _default_import_dir(connector_id)
    if default_dir.parent.is_symlink() or default_dir.is_symlink():
        raise cs.Failure("size")
    if not default_dir.exists():
        return []
    if not default_dir.is_dir():
        raise cs.Failure("scope")
    files = []
    skipped_symlinks = 0
    total_bytes = 0
    for child in sorted(default_dir.iterdir(), key=lambda x: x.name):
        if child.name.startswith("."):
            continue
        if child.is_symlink():
            skipped_symlinks += 1
            continue
        if child.is_file() and child.suffix.lower() in ALLOWED_LOCAL_EXTS:
            fsize = child.stat().st_size
            if fsize > MAX_LOCAL_FILE_BYTES:
                raise cs.Failure("size")
            total_bytes += fsize
            if total_bytes > MAX_TOTAL_DIR_BYTES:
                raise cs.Failure("size")
            files.append(child)
            if len(files) >= MAX_LOCAL_FILES:
                break
    if not files and skipped_symlinks > 0:
        raise cs.Failure("size")
    return files


def _load_structured_file(cs, path, *, max_bytes=None):
    """Load JSON / JSONL / CSV file with symlink, size, and encoding guards."""
    text = _read_text_safe(cs, path, max_bytes=max_bytes)
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            return []
        rows = []
        for row in reader:
            if not isinstance(row, dict):
                continue
            cleaned = {
                str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k is not None
            }
            if any(cleaned.values()):
                rows.append(cleaned)
        return rows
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
            if isinstance(obj, dict):
                if obj.get("_type") == "header":
                    continue
                out.append(obj)
            elif isinstance(obj, str) and obj.strip():
                out.append({"text": obj.strip()})
            else:
                raise cs.Failure("format")
        return out
    try:
        parsed = json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None
    return _unwrap_json_records(cs, parsed)


def _unwrap_json_records(cs, parsed):
    if isinstance(parsed, list):
        out = []
        for item in parsed:
            if isinstance(item, dict):
                out.append(item)
            elif isinstance(item, str) and item.strip():
                out.append({"text": item.strip()})
        return out
    if isinstance(parsed, dict):
        for key in (
            "waybills",
            "parcels",
            "shipments",
            "notices",
            "notifications",
            "packages",
            "records",
            "items",
            "data",
            "list",
            "messages",
            "events",
        ):
            val = parsed.get(key)
            if isinstance(val, list):
                return _unwrap_json_records(cs, val)
            if isinstance(val, dict):
                nested = _unwrap_json_records(cs, val)
                if nested:
                    return nested
        return [parsed]
    raise cs.Failure("format")


def _scan_and_mask_phones(text):
    """Mask mainland mobile phones (+86, 86, mixed separators, contiguous 11-digit)
    while preserving SF waybills and 12-18 digit tracking numbers."""
    s = str(text or "")
    if not s:
        return "", []
    found = []

    def _record(masked):
        if masked not in found:
            found.append(masked)

    # 1. Explicit +86 prefix (+8613800138000, +86-138-0013-8000, +86 138 0013 8000, mixed)
    def _repl_intl(m):
        masked = f"{m.group(2)}****{m.group(4)}"
        _record(masked)
        return f"{m.group(1)}{masked}"

    s = _MOBILE_INTL_RE.sub(_repl_intl, s)

    # 2. Standalone 86 prefix (8613800138000, 86-138-0013-8000); skip bare 13-digit tracking IDs
    def _repl_86(m):
        sep1, sep2, sep3 = m.group(2), m.group(4), m.group(6)
        if not (sep1 or sep2 or sep3):
            prefix_window = s[max(0, m.start() - 18) : m.start()]
            if _TRACKING_LABEL_PREFIX_RE.search(prefix_window):
                return m.group(0)
        masked = f"{m.group(3)}****{m.group(7)}"
        _record(masked)
        return f"{m.group(1)}{sep1}{masked}"

    s = _MOBILE_86_RE.sub(_repl_86, s)

    # 3. Separated 11-digit mobile including mixed separators (138-0013 8000, 138 0013-8000)
    def _repl_sep(m):
        masked = f"{m.group(1)}****{m.group(4)}"
        _record(masked)
        return masked

    s = _MOBILE_SEP_RE.sub(_repl_sep, s)

    # 4. Contiguous 11-digit mobile (13800138000)
    def _repl_contig(m):
        masked = f"{m.group(1)}****{m.group(3)}"
        _record(masked)
        return masked

    s = _MOBILE_CONTIG_RE.sub(_repl_contig, s)
    return s, found


def _mask_mobile_phones(text):
    """Mask mainland mobile numbers as 138****8000 without touching waybills."""
    masked, _ = _scan_and_mask_phones(text)
    return masked


def _extract_masked_phones(text):
    _, found = _scan_and_mask_phones(text)
    return found


def _parse_timestamp_ms(cs, raw_value, fallback_ms):
    if raw_value is None or isinstance(raw_value, bool):
        return fallback_ms, _ms_to_iso(fallback_ms)
    s = str(raw_value).strip()
    if not s:
        return fallback_ms, _ms_to_iso(fallback_ms)
    # Numeric epoch seconds or milliseconds
    if re.fullmatch(r"\d{10,13}", s):
        num = int(s)
        ms = num if len(s) >= 13 else num * 1000
        return ms, _ms_to_iso(ms)
    # ISO-8601
    norm = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s.replace("Z", "+00:00"))
    try:
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_BJ_TZ)
        ms = int(dt.timestamp() * 1000)
        return ms, dt.isoformat(timespec="seconds")
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y.%m.%d %H:%M:%S",
        "%Y.%m.%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y年%m月%d日 %H:%M:%S",
        "%Y年%m月%d日 %H:%M",
        "%Y年%m月%d日",
    ):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=_BJ_TZ)
            ms = int(dt.timestamp() * 1000)
            return ms, dt.isoformat(timespec="seconds")
        except ValueError:
            continue
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_BJ_TZ)
            ms = int(dt.timestamp() * 1000)
            return ms, dt.isoformat(timespec="seconds")
    except (TypeError, ValueError, IndexError):
        pass
    try:
        ms = cs.millis(s)
        return ms, _ms_to_iso(ms)
    except Exception:
        return fallback_ms, _ms_to_iso(fallback_ms)


def _ms_to_iso(ms):
    return datetime.fromtimestamp(ms / 1000.0, tz=_BJ_TZ).isoformat(timespec="seconds")


def _make_tool_row(cs, name, description, schema, risk="read"):
    if hasattr(cs, "_make_tool_row"):
        return cs._make_tool_row(name, description, schema, risk=risk)
    schema_json = json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{name}\n{description}\n{schema_json}".encode("utf-8")).hexdigest()
    return (name, description, schema_json, digest, risk)


def _split_text_blocks(raw_text, *, item_pattern):
    """Split raw SMS/notification text into logical message blocks.

    Blank-line separated paragraphs are preserved for multi-line structured notices,
    while dense single-line lists (multiple lines each starting with a notice signature
    or carrying distinct parcel identifiers) are split cleanly line-by-line.
    """
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    blocks = []
    for para in re.split(r"\n\s*\n+", text):
        para = para.strip()
        if not para:
            continue
        lines = [ln.strip() for ln in para.splitlines() if ln.strip()]
        if len(lines) <= 1:
            blocks.append(para)
            continue
        # Count lines that look like independent messages (signature or own tracking ID)
        sig_lines = sum(1 for ln in lines if re.match(r"^[【\[]", ln))
        id_lines = sum(1 for ln in lines if item_pattern.search(ln))
        if sig_lines >= 2 or id_lines >= 2:
            blocks.extend(lines)
        else:
            blocks.append(para)
    return blocks


def _dict_pick(rec, *keys):
    if not isinstance(rec, dict):
        return ""
    lower_map = {str(k).strip().lower(): v for k, v in rec.items() if k is not None}
    for k in keys:
        val = rec.get(k)
        if val is None or val == "":
            val = lower_map.get(str(k).lower())
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


# ---------------------------------------------------------------------------
# Connector 1: sf-express (顺丰速运)
# ---------------------------------------------------------------------------


def _sf_tool_row(cs):
    return _make_tool_row(
        cs,
        "sf_express_parse_waybill",
        "本地离线解析顺丰运单号（SF+12至15位数字）、寄件/派送通知短信并生成官网查件链接（手机号自动脱敏）",
        {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "顺丰运单号或顺丰寄件/运输/派送/签收通知短信文本",
                },
            },
            "required": ["text"],
        },
        risk="read",
    )


def _extract_sf_waybills(text, *, allow_legacy=False):
    raw = str(text or "")
    out = []
    for m in _SF_WAYBILL_RE.finditer(raw):
        wb = m.group(1).upper()
        if wb not in out:
            out.append(wb)
    if allow_legacy or _SF_CONTEXT_RE.search(raw):
        masked_src = _mask_mobile_phones(raw)
        for m in _SF_LEGACY_12_RE.finditer(masked_src):
            cand = m.group(1)
            prefix_win = masked_src[max(0, m.start() - 18) : m.start()]
            explicitly_labeled = bool(_TRACKING_LABEL_PREFIX_RE.search(prefix_win))
            if _SF_DATE12_RE.fullmatch(cand) and not explicitly_labeled:
                continue
            if cand not in out:
                out.append(cand)
    return out


def _extract_fengchao_codes(text):
    raw = str(text or "")
    if not _FENGCHAO_CONTEXT_RE.search(raw):
        return []
    out = []
    for m in _FENGCHAO_CODE_RE.finditer(raw):
        code = m.group(2).strip()
        if code and code not in out:
            out.append(code)
    return out


def _scrub_fengchao_codes(text, codes, *, delivered=False):
    s = str(text or "")
    if not s or not codes:
        return s
    for code in sorted(set(codes), key=len, reverse=True):
        repl = "[已清除]" if delivered else f"[已隐藏，尾号 **{code[-2:]}]"
        s = re.sub(r"(?<![A-Za-z0-9])" + re.escape(code) + r"(?![A-Za-z0-9])", repl, s)
    return s


def _normalize_sf_status(*values):
    combined = " ".join(str(v or "") for v in values if v).strip()
    if not combined:
        return "pending"
    low = combined.lower()
    # Check terminal/latest stage first so phrases like "原派送中已签收" resolve to delivered
    if re.search(
        r"(?<!未)(?<!尚未)(?<!还未)(?:已签收|签收成功|本人签收|已代签|完成派送|已取件|delivered|signed)",
        low,
    ):
        return "delivered"
    if re.search(
        r"(?:派送中|正在派送|正在为您派送|派件中|派件员|快递员.*派|待取件|已存入|已投放|丰巢|out[_\s-]?for[_\s-]?delivery|delivering)",
        low,
    ):
        return "out_for_delivery"
    if re.search(
        r"(?:运输中|已到达.*(?:中转场|集散中心|营业点|分拨)|转运|干线|in[_\s-]?transit|transit)",
        low,
    ):
        return "in_transit"
    if re.search(
        r"(?:已揽收|揽收|已收件|寄件成功|已寄出|已下单|收派员已取件|collected|picked[_\s-]?up)",
        low,
    ):
        return "collected"
    if re.search(r"(?:发往|已发出)", low):
        return "in_transit"
    return "pending"


def _extract_sf_route_and_meta(text):
    raw = str(text or "")
    origin = ""
    dest = ""
    m_route = re.search(
        r"(?:从|由|始发地[:：]?)\s*([\u4e00-\u9fa5A-Za-z]{2,16}?)\s*(?:发往|寄往|->|→|至)\s*([\u4e00-\u9fa5A-Za-z]{2,16})",
        raw,
    )
    if m_route:
        origin = m_route.group(1).strip()
        dest = m_route.group(2).strip()

    courier_name = ""
    m_courier = re.search(
        r"(?:派件员|快递员|收派员|顺丰小哥)\s*[:：]?\s*([\u4e00-\u9fa5]{1,6}(?:师傅|先生|女士)?)",
        raw,
    )
    if m_courier:
        courier_name = m_courier.group(1).strip()

    item_desc = ""
    m_item = re.search(r"(?:托寄物|快件内容|物品|商品)\s*[:：]\s*([^\n，。,；;]{1,40})", raw)
    if m_item:
        item_desc = m_item.group(1).strip()

    eta = ""
    m_eta = re.search(r"(?:预计|将于)\s*([^\n，。,；;]{2,32}?(?:送达|到达|派送))", raw)
    if m_eta:
        eta = m_eta.group(1).strip()

    return {
        "origin": origin,
        "destination": dest,
        "courier_name": courier_name,
        "item_desc": item_desc,
        "eta": eta,
    }


def sf_express_parse_waybill(cs, text):
    """Read-only local LiveMCP helper to extract SF waybills, masked phones, Fengchao locker codes, status & tracking URL."""
    raw = str(text or "").strip()
    if not raw:
        raise cs.Failure("format")

    masked_text, masked_phones = _scan_and_mask_phones(raw)
    sms_parsed = {}
    if hasattr(cs, "parse_parcel_sms"):
        try:
            sms_parsed = cs.parse_parcel_sms(masked_text) or {}
        except Exception:
            sms_parsed = {}

    waybills = _extract_sf_waybills(raw)
    sms_tr = str(sms_parsed.get("tracking_number") or "").strip().upper()
    if sms_tr and (_SF_WAYBILL_RE.fullmatch(sms_tr) or (_SF_CONTEXT_RE.search(raw) and _SF_LEGACY_12_RE.fullmatch(sms_tr))) and sms_tr not in waybills:
        waybills.insert(0, sms_tr)

    status_code = _normalize_sf_status(raw)
    status_zh = _SF_STATUS_LABELS[status_code]
    locker_codes = _extract_fengchao_codes(masked_text)
    delivered = status_code == "delivered"
    masked_locker_codes = [] if delivered else [f"[已隐藏，尾号 **{c[-2:]}]" for c in locker_codes]
    if locker_codes:
        masked_text = _scrub_fengchao_codes(masked_text, locker_codes, delivered=delivered)

    meta = _extract_sf_route_and_meta(masked_text)
    station = _mask_mobile_phones(str(sms_parsed.get("station") or "").strip())
    if not station and _FENGCHAO_CONTEXT_RE.search(raw):
        m_fc = re.search(r"(丰巢[^\n，。,；;！!]{0,24}(?:快递柜|柜|智能柜)?)", masked_text)
        if m_fc:
            station = m_fc.group(1).strip()

    result = {
        "ok": True,
        "courier": "顺丰速运",
        "waybill": waybills[0] if waybills else "",
        "waybills": waybills,
        "status": status_zh,
        "status_code": status_code,
        "tracking_url": SF_OFFICIAL_TRACKING_URL,
        "station": station,
        "origin": meta["origin"],
        "destination": meta["destination"],
        "courier_name": meta["courier_name"],
        "item_desc": meta["item_desc"],
        "eta": meta["eta"],
        "masked_phones": masked_phones,
        "locker_codes_masked": masked_locker_codes,
        "locker_code_cleared": delivered and bool(locker_codes),
        "masked_text": masked_text,
        "kuaidi100_hint": SF_KUAIDI100_NOTE,
        "items": [
            {
                "waybill": wb,
                "status": status_zh,
                "status_code": status_code,
                "tracking_url": SF_OFFICIAL_TRACKING_URL,
            }
            for wb in waybills
        ],
    }
    if not waybills and sms_tr:
        result["other_tracking_number"] = sms_tr
        result["note"] = "未检测到顺丰运单号（SF+12-15位或顺丰12位旧单号），已保留原始识别单号供核对。"
    return result


def _sf_events_from_text(cs, text, *, fallback_ms, source_file=""):
    events = []
    sf_split_re = re.compile(r"(?:SF\d{12,15}|(?:运单号|单号)\s*[:：]?\s*\d{12})", re.IGNORECASE)
    blocks = _split_text_blocks(text, item_pattern=sf_split_re)
    for block in blocks:
        parsed = sf_express_parse_waybill(cs, block)
        if not parsed["waybills"]:
            continue
        m_ts = _EXPLICIT_TIME_RE.search(block)
        ev_ms, ev_iso = _parse_timestamp_ms(cs, m_ts.group(1) if m_ts else None, fallback_ms)
        for wb in parsed["waybills"]:
            events.append(
                {
                    "waybill": wb,
                    "status_code": parsed["status_code"],
                    "status": parsed["status"],
                    "origin": parsed["origin"],
                    "destination": parsed["destination"],
                    "station": parsed["station"],
                    "courier_name": parsed["courier_name"],
                    "item_desc": parsed["item_desc"],
                    "eta": parsed["eta"],
                    "masked_phones": list(parsed["masked_phones"]),
                    "locker_codes_masked": list(parsed.get("locker_codes_masked") or []),
                    "note": parsed["masked_text"][:280],
                    "event_ms": ev_ms,
                    "event_iso": ev_iso,
                    "source_file": source_file,
                }
            )
    return events


def _sf_events_from_record(cs, rec, *, fallback_ms, source_file=""):
    if not isinstance(rec, dict):
        return []
    raw_text = _dict_pick(rec, "text", "sms", "content", "message", "notice", "raw_text", "短信", "通知内容", "通知")
    wb_field = _dict_pick(
        rec,
        "waybill",
        "waybill_no",
        "waybill_number",
        "tracking_number",
        "tracking_no",
        "mail_no",
        "sf_no",
        "运单号",
        "快递单号",
        "顺丰单号",
        "单号",
    )
    waybills = _extract_sf_waybills(wb_field, allow_legacy=bool(wb_field))
    if not waybills and raw_text:
        waybills = _extract_sf_waybills(raw_text)
    if not waybills:
        # Also scan entire dict stringified values in case a custom column holds SF waybill
        joined = " ".join(str(v) for v in rec.values() if isinstance(v, (str, int)))
        waybills = _extract_sf_waybills(joined)
    if not waybills:
        return []

    sms_parsed = {}
    if raw_text and hasattr(cs, "parse_parcel_sms"):
        try:
            sms_parsed = cs.parse_parcel_sms(_mask_mobile_phones(raw_text)) or {}
        except Exception:
            sms_parsed = {}

    status_raw = _dict_pick(rec, "status", "state", "logistics_status", "物流状态", "状态")
    note_raw = _dict_pick(rec, "note", "remark", "summary", "备注", "说明")
    status_code = _normalize_sf_status(status_raw) if status_raw else "pending"
    if status_code == "pending":
        status_code = _normalize_sf_status(raw_text, note_raw)
    status_zh = _SF_STATUS_LABELS[status_code]

    time_raw = _dict_pick(
        rec,
        "updated_at",
        "event_time",
        "time",
        "timestamp",
        "sent_at",
        "created_at",
        "date",
        "更新时间",
        "时间",
        "通知时间",
    )
    if not time_raw and raw_text:
        m_ts = _EXPLICIT_TIME_RE.search(raw_text)
        if m_ts:
            time_raw = m_ts.group(1)
    ev_ms, ev_iso = _parse_timestamp_ms(cs, time_raw, fallback_ms)

    meta = _extract_sf_route_and_meta(raw_text) if raw_text else {}
    origin = _mask_mobile_phones(_dict_pick(rec, "origin", "from", "from_city", "sender_city", "始发地", "寄件地") or meta.get("origin", ""))
    destination = _mask_mobile_phones(_dict_pick(rec, "destination", "to", "to_city", "receiver_city", "目的地", "收件地") or meta.get("destination", ""))
    station = _mask_mobile_phones(_dict_pick(rec, "station", "locker", "驿站", "快递柜") or str(sms_parsed.get("station") or ""))
    courier_name = _mask_mobile_phones(_dict_pick(rec, "courier_name", "courier", "派件员", "收派员", "快递员") or meta.get("courier_name", ""))
    item_desc = _mask_mobile_phones(_dict_pick(rec, "item_desc", "goods", "item", "product", "托寄物", "物品", "商品") or meta.get("item_desc", ""))
    eta = _mask_mobile_phones(_dict_pick(rec, "eta", "expected_time", "预计送达") or meta.get("eta", ""))

    # Collect & mask any phone numbers across dedicated phone fields and free text
    phone_sources = [
        raw_text,
        note_raw,
        _dict_pick(rec, "phone", "mobile", "courier_phone", "sender_phone", "recipient_phone", "contact_phone", "联系电话", "手机号", "派件员电话"),
    ]
    masked_phones = []
    for src in phone_sources:
        for mp in _extract_masked_phones(src):
            if mp not in masked_phones:
                masked_phones.append(mp)

    locker_codes = _extract_fengchao_codes(f"{raw_text} {note_raw}")
    fc_explicit = _dict_pick(rec, "locker_code", "pickup_code", "取件码", "丰巢取件码", "开箱码")
    if fc_explicit and re.fullmatch(r"\d{6,8}", fc_explicit) and fc_explicit not in locker_codes:
        locker_codes.append(fc_explicit)
    delivered = status_code == "delivered"
    locker_codes_masked = [] if delivered else [f"[已隐藏，尾号 **{c[-2:]}]" for c in locker_codes]

    masked_note = _scrub_fengchao_codes(_mask_mobile_phones(note_raw or raw_text), locker_codes, delivered=delivered)[:280]
    events = []
    for wb in waybills:
        events.append(
            {
                "waybill": wb,
                "status_code": status_code,
                "status": status_zh,
                "origin": origin,
                "destination": destination,
                "station": station,
                "courier_name": courier_name,
                "item_desc": item_desc,
                "eta": eta,
                "masked_phones": list(masked_phones),
                "locker_codes_masked": list(locker_codes_masked),
                "note": masked_note,
                "event_ms": ev_ms,
                "event_iso": ev_iso,
                "source_file": source_file,
            }
        )
    return events


def _merge_sf_waybills(events):
    grouped = {}
    for seq, ev in enumerate(events):
        ev_copy = dict(ev)
        ev_copy["_seq"] = seq
        grouped.setdefault(ev_copy["waybill"], []).append(ev_copy)

    merged = []
    duplicates_merged = 0
    for wb, evs in grouped.items():
        if len(evs) > 1:
            duplicates_merged += len(evs) - 1
        evs_sorted = sorted(
            evs,
            key=lambda e: (e["event_ms"], _SF_STATUS_RANK.get(e["status_code"], 0), e["_seq"]),
        )
        state = {
            "waybill": wb,
            "status_code": "pending",
            "status": _SF_STATUS_LABELS["pending"],
            "origin": "",
            "destination": "",
            "station": "",
            "courier_name": "",
            "item_desc": "",
            "eta": "",
            "masked_phones": [],
            "locker_codes_masked": [],
            "note": "",
            "last_ms": evs_sorted[0]["event_ms"],
            "last_iso": evs_sorted[0]["event_iso"],
            "history": [],
            "event_count": len(evs_sorted),
        }
        best_rank = -1
        seen_hist = set()
        for ev in evs_sorted:
            rank = _SF_STATUS_RANK.get(ev["status_code"], 0)
            hist_line = f"{ev['event_iso']} {ev['status']}"
            if hist_line not in seen_hist:
                seen_hist.add(hist_line)
                state["history"].append(hist_line)
            if ev["event_ms"] >= state["last_ms"]:
                state["last_ms"] = ev["event_ms"]
                state["last_iso"] = ev["event_iso"]
            if rank >= best_rank:
                best_rank = rank
                state["status_code"] = ev["status_code"]
                state["status"] = ev["status"]
                if ev["note"]:
                    state["note"] = ev["note"]
            elif not state["note"] and ev["note"]:
                state["note"] = ev["note"]

            for fld in ("origin", "destination", "station", "courier_name", "item_desc", "eta"):
                if ev[fld] and (not state[fld] or rank >= best_rank):
                    state[fld] = ev[fld]
            for mp in ev["masked_phones"]:
                if mp not in state["masked_phones"]:
                    state["masked_phones"].append(mp)
            for lc in ev.get("locker_codes_masked") or []:
                if lc not in state["locker_codes_masked"]:
                    state["locker_codes_masked"].append(lc)
        if state["status_code"] == "delivered":
            state["locker_codes_masked"] = []

        merged.append(state)

    merged.sort(key=lambda x: (x["last_ms"], x["waybill"]), reverse=True)
    return merged, duplicates_merged


def sf_express_sync(cs, scope=""):
    """Pure offline read-only parser for user-provided SF Express waybills & notifications."""
    raw_scope = str(scope or "").strip()
    _reject_network_scope(cs, raw_scope)
    tool = _sf_tool_row(cs)
    now_iso = _now_iso()
    now_ms = int(time.time() * 1000)

    events = []
    files = []

    if not raw_scope:
        files = _collect_default_import_files(cs, "sf-express")
        if not files:
            ready = cs.entry(
                "sf-express:ready",
                now_iso,
                "顺丰速运 · 本地离线解析已就绪",
                "\n".join(
                    [
                        "模式：纯本地离线解析（不抓取顺丰网页、不绕过验证码或手机号后 4 位校验）",
                        f"默认导入目录：{_default_import_dir('sf-express')}",
                        f"官方查件入口：{SF_OFFICIAL_TRACKING_URL}",
                        f"可用只读工具：sf_express_parse_waybill [read] (sha256:{tool[3][:12]})",
                        SF_KUAIDI100_NOTE,
                    ]
                ),
                mine=1,
            )
            return [ready], [tool]
    elif _looks_like_path_string(raw_scope):
        files = _collect_local_files(cs, raw_scope, ALLOWED_LOCAL_EXTS)
    else:
        # Allow direct inline SF waybill(s) or SF SMS text pasted into scope
        events = _sf_events_from_text(cs, raw_scope, fallback_ms=now_ms, source_file="inline")
        if not events:
            raise cs.Failure("scope")

    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".txt":
            text = _read_text_safe(cs, fpath)
            events.extend(_sf_events_from_text(cs, text, fallback_ms=mtime_ms, source_file=fpath.name))
        else:
            records = _load_structured_file(cs, fpath)
            for rec in records[: MAX_PARCELS * 2]:
                events.extend(_sf_events_from_record(cs, rec, fallback_ms=mtime_ms, source_file=fpath.name))

    if not events:
        raise cs.Failure("empty")

    merged, duplicates_merged = _merge_sf_waybills(events)
    merged = merged[:MAX_PARCELS]
    latest_ms = max(item["last_ms"] for item in merged)

    status_counts = {}
    for item in merged:
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
    status_summary = " · ".join(f"{k} {v}" for k, v in status_counts.items())

    summary_lines = [
        "模式：顺丰速运本地离线导入解析（零抓包、手机号自动脱敏）",
        f"扫描文件数：{len(files)} 个 · 原始记录：{len(events)} 条",
        f"去重后运单数：{len(merged)} 笔" + (f"（合并重复/更新 {duplicates_merged} 条）" if duplicates_merged else ""),
        f"状态分布：{status_summary}",
        f"官方查件页：{SF_OFFICIAL_TRACKING_URL}",
        f"可用只读工具：sf_express_parse_waybill [read] (sha256:{tool[3][:12]})",
        SF_KUAIDI100_NOTE,
    ]
    rows = [
        cs.entry(
            "sf-express:summary",
            str(latest_ms),
            f"顺丰速运 · 运单汇总（{len(merged)} 笔）",
            "\n".join(summary_lines),
            mine=1,
        )
    ]

    for item in merged:
        lines = [
            f"运单号：{item['waybill']}",
            f"物流状态：{item['status']} ({item['status_code']})",
            f"官网查件链接：{SF_OFFICIAL_TRACKING_URL}",
        ]
        if item["origin"] or item["destination"]:
            route = f"{item['origin'] or '?'} → {item['destination'] or '?'}"
            lines.append(f"路由方向：{route}")
        if item["item_desc"]:
            lines.append(f"托寄物：{item['item_desc']}")
        if item["station"]:
            lines.append(f"暂存站点/快递柜：{item['station']}")
        if item.get("locker_codes_masked"):
            lines.append("丰巢取件码：" + "、".join(item["locker_codes_masked"]))
        if item["courier_name"]:
            lines.append(f"收派员：{item['courier_name']}")
        if item["masked_phones"]:
            lines.append("联系电话（已脱敏）：" + "、".join(item["masked_phones"]))
        if item["eta"]:
            lines.append(f"预计时效：{item['eta']}")
        if item["note"]:
            lines.append(f"通知摘要：{item['note']}")
        if item["history"]:
            lines.append("状态流转：" + " -> ".join(item["history"][:10]))
        lines.append(SF_KUAIDI100_NOTE)

        body = _mask_mobile_phones("\n".join(lines))
        title = _mask_mobile_phones(f"顺丰速运 [{item['status']}] · {item['waybill']}")
        rows.append(
            cs.entry(
                f"sf-express:waybill:{item['waybill']}",
                str(item["last_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows, [tool]


# ---------------------------------------------------------------------------
# Connector 2: cainiao (菜鸟裹裹 / 菜鸟驿站)
# ---------------------------------------------------------------------------


def _cainiao_tool_row(cs):
    return _make_tool_row(
        cs,
        "cainiao_parse_notice",
        "本地离线解析菜鸟裹裹/菜鸟驿站到件与取件通知，提取驿站地址、取件时限与脱敏取件码（已取件自动彻底清除取件码）",
        {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "菜鸟驿站或菜鸟裹裹到件/取件通知文本",
                },
                "reveal_code": {
                    "type": "boolean",
                    "description": "是否显式展示未取件包裹的完整取件码，默认 false 脱敏隐藏；已取件包裹始终清除取件码",
                },
            },
            "required": ["text"],
        },
        risk="read",
    )


def _canonicalize_carrier(raw_carrier, tracking_number=""):
    cand = str(raw_carrier or "").strip()
    if cand:
        for canon, pat in _CARRIER_CANONICAL_RULES:
            if re.search(pat, cand, re.IGNORECASE):
                return canon
        return cand
    tr = str(tracking_number or "").strip()
    if tr:
        for canon, pat in _CARRIER_CANONICAL_RULES:
            if re.search(pat, tr, re.IGNORECASE):
                return canon
    return ""


def _normalize_cainiao_status(*values):
    combined = " ".join(str(v or "") for v in values if v).strip()
    if not combined:
        return "awaiting_pickup"
    low = combined.lower()
    # Neutralize Chinese & English negated phrases (e.g. "not picked up yet", "unpicked", "尚未取件")
    pos_text = _NEGATED_CAINIAO_TERMINAL_RE.sub(" ", low)
    # CRITICAL: Check terminal pickup/delivered/returned states FIRST
    if re.search(
        r"(?:已取件|取件成功|已完成取件|已出库|出库成功|已领取|\bpicked[\s_-]?up\b)",
        pos_text,
    ):
        return "picked_up"
    if re.search(
        r"(?:已签收|签收成功|本人签收|已送达本人|\bdelivered\b|\bsigned\b)",
        pos_text,
    ):
        return "delivered"
    if re.search(r"(?:已退回|超时退回|已拒收|\breturned\b)", pos_text):
        return "returned"
    if re.search(
        r"(?:待取件|已到达|已送达|已入库|已存放|已存入|已投放|请凭|取件码|提货码|取货码|"
        r"pickup[\s_-]*code|awaiting[_\s-]?pickup|\barrived\b|ready[_\s-]?for[_\s-]?pickup|"
        r"\bunpicked\b|not(?:\s+yet)?\s+picked[\s_-]?up|not(?:\s+yet)?\s+delivered|\bundelivered\b)",
        low,
    ):
        return "awaiting_pickup"
    if re.search(r"(?:运输中|派送中|正在派送|已揽收|in[_\s-]?transit|\btransit\b)", low):
        return "in_transit"
    return "awaiting_pickup"


def _mask_single_pickup_code(code):
    clean = str(code or "").strip()
    if not clean:
        return ""
    alnum_tail = re.sub(r"[^A-Za-z0-9]", "", clean)
    if len(alnum_tail) >= 3:
        tail = alnum_tail[-2:]
        return f"[已隐藏，尾号 **{tail}]"
    return "[已隐藏，尾号 **]"


def _format_pickup_code_display(codes, *, status_code, reveal_code=False):
    """Enforce Cainiao pickup code privacy policy.

    Rule 1: If status is picked_up / delivered / returned -> ALWAYS wipe completely.
    Rule 2: Otherwise mask by default as `取件码：[已隐藏，尾号 **XX]`.
    Rule 3: Only reveal plaintext when reveal_code=True AND status is NOT picked up/delivered.
    """
    if status_code in _CAINIAO_TERMINAL_STATUSES:
        return "取件码：已清除（包裹已取件/签收）"
    valid_codes = [str(c).strip() for c in (codes or []) if str(c).strip()]
    if not valid_codes:
        return "取件码：未提供"
    if reveal_code:
        return "取件码：" + "、".join(valid_codes) + "（已显式开启展示）"
    masked = [_mask_single_pickup_code(c) for c in valid_codes]
    return "取件码：" + "、".join(masked)


def _protected_spans_in_text(text, protected_values=()):
    spans = []
    for m in _PROTECTED_DATE_RE.finditer(text):
        spans.append(m.span())
    for m in _PROTECTED_TRACKING_RE.finditer(text):
        spans.append(m.span())
    for val in protected_values or ():
        v = str(val or "").strip()
        if not v:
            continue
        for m in re.finditer(re.escape(v), text, re.IGNORECASE):
            spans.append(m.span())
    return spans


def _scrub_pickup_codes_from_text(text, codes, *, status_code, reveal_code=False, protected_values=()):
    """Remove or mask all pickup codes in free-form notification text without
    corrupting dates (e.g. 2026-12-29) or tracking numbers (e.g. YT2026001122334)."""
    s = _mask_mobile_phones(text)
    if not s:
        return ""
    cleared = status_code in _CAINIAO_TERMINAL_STATUSES

    if not cleared and reveal_code:
        return s

    # 1. Replace every explicitly known pickup code using boundary-aware regex
    #    while protecting dates and tracking numbers.
    for code in sorted({str(c).strip() for c in (codes or []) if str(c).strip()}, key=len, reverse=True):
        repl = "[已清除]" if cleared else _mask_single_pickup_code(code)
        pat = re.compile(r"(?<![A-Za-z0-9-])" + re.escape(code) + r"(?![A-Za-z0-9-])")
        protected = _protected_spans_in_text(s, protected_values)

        def _repl_exact(m, _repl=repl, _protected=protected):
            start, end = m.span()
            if any(ps <= start and end <= pe for ps, pe in _protected):
                return m.group(0)
            return _repl

        s = pat.sub(_repl_exact, s)

    # 2. Replace any labeled pickup code pattern that might remain (including bracketed codes)
    def _repl_labeled(m):
        prefix, val = m.group(1), m.group(2)
        if cleared:
            return f"{prefix}[已清除]"
        return f"{prefix}{_mask_single_pickup_code(val)}"

    s = _PICKUP_CODE_LABELED_RE.sub(_repl_labeled, s)

    # 3. Replace standalone 3-segment shelf codes like 12-3-1048 (excluding YYYY-MM-DD dates)
    def _repl_dash(m):
        val = m.group(1)
        if re.match(r"^(?:19|20)\d{2}-", val):
            return val
        return "[已清除]" if cleared else _mask_single_pickup_code(val)

    s = _DASH_PICKUP_CODE_RE.sub(_repl_dash, s)

    # 4. Replace standalone 2-segment Cainiao shelf codes (e.g. D8-6, A2-105, 12-304)
    protected_two = _protected_spans_in_text(s, protected_values)

    def _repl_two_seg(m, _protected=protected_two):
        start, end = m.span()
        if any(ps <= start and end <= pe for ps, pe in _protected):
            return m.group(0)
        val = m.group(1)
        return "[已清除]" if cleared else _mask_single_pickup_code(val)

    s = _TWO_SEG_SHELF_CODE_RE.sub(_repl_two_seg, s)
    return s


def _extract_cainiao_fields_from_text(cs, text):
    raw = str(text or "").strip()
    masked_for_sms = _mask_mobile_phones(raw)
    sms_parsed = {}
    if raw and hasattr(cs, "parse_parcel_sms"):
        try:
            sms_parsed = cs.parse_parcel_sms(masked_for_sms) or {}
        except Exception:
            sms_parsed = {}

    tracking_number = str(sms_parsed.get("tracking_number") or "").strip().upper()
    if not tracking_number:
        m_tr = re.search(
            r"(?:运单号|快递单号|包裹单号|单号)\s*[:：为]?\s*([A-Za-z]{0,4}\d{8,18}[A-Za-z]{0,2})",
            masked_for_sms,
        )
        if m_tr:
            tracking_number = m_tr.group(1).strip().upper()

    carrier = _canonicalize_carrier(sms_parsed.get("courier") or "", tracking_number)
    if not carrier:
        m_car = re.search(r"(?:快递公司|承运商|物流公司|快递)\s*[:：]\s*([^\n，。,；;]{2,20})", raw)
        if m_car:
            carrier = _canonicalize_carrier(m_car.group(1).strip(), tracking_number)

    # Station name (prefer explicit labeled line, else parse_parcel_sms station)
    station = ""
    m_st_lbl = re.search(r"(?:驿站名称|取件站点|存放站点|代收点名称|驿站|站点)\s*[:：]\s*([^\n，。,；;!！]{2,60})", raw)
    if m_st_lbl:
        station = m_st_lbl.group(1).strip()
    if not station:
        station = str(sms_parsed.get("station") or "").strip()

    # Address extraction (explicit label or parenthesized address after station)
    address = ""
    m_addr = re.search(r"(?:驿站地址|取件地址|详细地址|站点地址|地址|位置)\s*[:：]\s*([^\n，。,；;!！]{2,80})", raw)
    if m_addr:
        address = m_addr.group(1).strip()
    if not address and station:
        m_paren = re.search(
            re.escape(station) + r"\s*[（(]([^）)\n]{4,60})[）)]",
            raw,
        )
        if m_paren:
            cand_addr = m_paren.group(1).strip()
            if not re.search(r"(?:运单号|取件码|超时|营业时间)", cand_addr):
                address = cand_addr
    if not address:
        m_paren_any = re.search(r"菜鸟驿站\s*[（(]([^）)\n]{4,60})[）)]", raw)
        if m_paren_any:
            cand_addr = m_paren_any.group(1).strip()
            if not re.search(r"(?:运单号|取件码|超时)", cand_addr):
                address = cand_addr

    # Arrival time extraction
    arrival_time = ""
    m_arr = re.search(r"(?:到站时间|到件时间|入库时间|到达时间|存放时间)\s*[:：]\s*([^\n，。,；;!！]{4,40})", raw)
    if m_arr:
        arrival_time = m_arr.group(1).strip()
    if not arrival_time:
        m_arr2 = re.search(
            r"(?:于|在)\s*((?:20\d{2}[-/.年])?\d{1,2}[-/.月]\d{1,2}日?\s*\d{1,2}:\d{2}(?::\d{2})?)\s*(?:到达|入库|送达|存入)",
            raw,
        )
        if m_arr2:
            arrival_time = m_arr2.group(1).strip()

    # Pickup deadline (取件时限) extraction
    pickup_deadline = ""
    m_dl = re.search(
        r"(?:取件时限|保管期限|最晚取件时间|截止取件时间|免费保管期限|免费保管|截至时间|截止时间)\s*[:：为]?\s*([^\n，。,；;!！]{2,56})",
        raw,
    )
    if m_dl:
        pickup_deadline = m_dl.group(1).strip()
    if not pickup_deadline:
        m_dl2 = re.search(
            r"(?:请于|请在|于)\s*([^\n，。,；;!！]{2,36}?(?:前|内))\s*(?:取件|领取|凭码取件|前往取件|完成取件)",
            raw,
        )
        if m_dl2:
            pickup_deadline = m_dl2.group(1).strip()
    if not pickup_deadline:
        m_dl3 = re.search(r"(\d+\s*(?:小时|天|日)内(?:免费保管|取件|领取)?)", raw)
        if m_dl3:
            pickup_deadline = m_dl3.group(1).strip()

    # Pickup codes
    pickup_codes = []
    for c in sms_parsed.get("pickup_codes") or []:
        cs_val = str(c).strip()
        if cs_val and cs_val != tracking_number and cs_val not in pickup_codes:
            pickup_codes.append(cs_val)
    for m_code in _PICKUP_CODE_LABELED_RE.finditer(raw):
        cand = m_code.group(2).replace("—", "-").strip()
        if cand and cand != tracking_number and cand not in pickup_codes:
            pickup_codes.append(cand)
    # Also detect 2-segment Cainiao shelf codes (D8-6, A2-105, 12-304) outside dates/tracking IDs
    prot_spans = _protected_spans_in_text(masked_for_sms, (tracking_number,) if tracking_number else ())
    for m_two in _TWO_SEG_SHELF_CODE_RE.finditer(masked_for_sms):
        st, en = m_two.span()
        if any(ps <= st and en <= pe for ps, pe in prot_spans):
            continue
        cand = m_two.group(1).strip()
        if cand and cand != tracking_number and cand not in pickup_codes:
            pickup_codes.append(cand)

    status_code = _normalize_cainiao_status(raw)
    masked_phones = _extract_masked_phones(raw)

    return {
        "carrier": carrier,
        "tracking_number": tracking_number,
        "station": _mask_mobile_phones(station),
        "address": _mask_mobile_phones(address),
        "arrival_time": arrival_time,
        "pickup_deadline": _mask_mobile_phones(pickup_deadline),
        "pickup_codes": [] if status_code in _CAINIAO_TERMINAL_STATUSES else pickup_codes,
        "raw_pickup_codes_seen": pickup_codes,
        "status_code": status_code,
        "status": _CAINIAO_STATUS_LABELS[status_code],
        "masked_phones": masked_phones,
    }


def cainiao_parse_notice(cs, text, *, reveal_code=False):
    """Read-only local LiveMCP helper to parse a Cainiao station/Guoguo notification safely.

    Enforces privacy rules:
      1. Masks pickup code by default (`取件码：[已隐藏，尾号 **XX]`) so plaintext code is not returned.
      2. If status is picked_up / delivered / returned, completely wipes pickup code even if reveal_code=True.
    """
    raw = str(text or "").strip()
    if not raw:
        raise cs.Failure("format")

    parsed = _extract_cainiao_fields_from_text(cs, raw)
    status_code = parsed["status_code"]
    cleared = status_code in _CAINIAO_TERMINAL_STATUSES
    effective_reveal = bool(reveal_code) and not cleared
    active_codes = [] if cleared else list(parsed["pickup_codes"])

    protected = (parsed["tracking_number"],) if parsed["tracking_number"] else ()
    display = _format_pickup_code_display(active_codes, status_code=status_code, reveal_code=effective_reveal)
    masked_text = _scrub_pickup_codes_from_text(
        raw,
        parsed["raw_pickup_codes_seen"],
        status_code=status_code,
        reveal_code=effective_reveal,
        protected_values=protected,
    )

    masked_list = [] if cleared else [_mask_single_pickup_code(c) for c in active_codes]

    return {
        "ok": True,
        "carrier": parsed["carrier"],
        "tracking_number": parsed["tracking_number"],
        "station": _scrub_pickup_codes_from_text(
            parsed["station"],
            parsed["raw_pickup_codes_seen"],
            status_code=status_code,
            reveal_code=effective_reveal,
            protected_values=protected,
        ),
        "address": _scrub_pickup_codes_from_text(
            parsed["address"],
            parsed["raw_pickup_codes_seen"],
            status_code=status_code,
            reveal_code=effective_reveal,
            protected_values=protected,
        ),
        "arrival_time": parsed["arrival_time"],
        "pickup_deadline": _scrub_pickup_codes_from_text(
            parsed["pickup_deadline"],
            parsed["raw_pickup_codes_seen"],
            status_code=status_code,
            reveal_code=effective_reveal,
            protected_values=protected,
        ),
        "status": parsed["status"],
        "status_code": status_code,
        "pickup_code": active_codes[0] if (effective_reveal and active_codes) else "",
        "pickup_codes": active_codes if effective_reveal else [],
        "masked_pickup_codes": masked_list,
        "pickup_code_display": display,
        "pickup_code_masked": (not cleared) and (not effective_reveal) and bool(active_codes),
        "pickup_code_cleared": cleared,
        "masked_phones": parsed["masked_phones"],
        "masked_text": masked_text,
    }


def _cainiao_events_from_text(cs, text, *, fallback_ms, source_file=""):
    # Only match tracking-number lines (not 取件码) so multi-line structured notices stay grouped
    notice_split_re = re.compile(
        r"(?:运单号|快递单号|包裹单号|(?:SF|YT|YD|JD|JT|STO|ZTO|DPK|KY|E[A-Z])\d{9,16})",
        re.IGNORECASE,
    )
    events = []
    blocks = _split_text_blocks(text, item_pattern=notice_split_re)
    for block in blocks:
        parsed = _extract_cainiao_fields_from_text(cs, block)
        if not any(
            (
                parsed["tracking_number"],
                parsed["raw_pickup_codes_seen"],
                parsed["station"],
                parsed["status_code"] in _CAINIAO_TERMINAL_STATUSES,
            )
        ):
            continue
        ts_cand = parsed["arrival_time"]
        if not ts_cand:
            m_ts = _EXPLICIT_TIME_RE.search(block)
            if m_ts:
                ts_cand = m_ts.group(1)
        ev_ms, ev_iso = _parse_timestamp_ms(cs, ts_cand, fallback_ms)
        if not parsed["arrival_time"] and parsed["status_code"] == "awaiting_pickup":
            parsed["arrival_time"] = ev_iso
        events.append(
            {
                "carrier": parsed["carrier"],
                "tracking_number": parsed["tracking_number"],
                "station": parsed["station"],
                "address": parsed["address"],
                "arrival_time": parsed["arrival_time"],
                "pickup_deadline": parsed["pickup_deadline"],
                "pickup_codes": list(parsed["pickup_codes"]),
                "raw_pickup_codes_seen": list(parsed["raw_pickup_codes_seen"]),
                "status_code": parsed["status_code"],
                "status": parsed["status"],
                "masked_phones": list(parsed["masked_phones"]),
                "raw_note": block[:360],
                "event_ms": ev_ms,
                "event_iso": ev_iso,
                "source_file": source_file,
            }
        )
    return events


def _cainiao_events_from_record(cs, rec, *, fallback_ms, source_file=""):
    if not isinstance(rec, dict):
        return []
    raw_text = _dict_pick(rec, "text", "sms", "content", "message", "notice", "raw_text", "短信", "通知内容", "通知")
    parsed_text = _extract_cainiao_fields_from_text(cs, raw_text) if raw_text else {}

    tracking_number = (
        _dict_pick(
            rec,
            "tracking_number",
            "tracking_no",
            "waybill",
            "waybill_no",
            "mail_no",
            "运单号",
            "快递单号",
            "包裹单号",
            "单号",
        ).upper()
        or str(parsed_text.get("tracking_number") or "").upper()
    )
    carrier_raw = _dict_pick(rec, "carrier", "courier", "company", "express", "快递公司", "承运商", "快递")
    carrier = _canonicalize_carrier(carrier_raw or parsed_text.get("carrier") or "", tracking_number)

    station = _mask_mobile_phones(
        _dict_pick(rec, "station", "station_name", "site", "locker", "驿站", "驿站名称", "站点", "代收点")
        or str(parsed_text.get("station") or "")
    )
    address = _mask_mobile_phones(
        _dict_pick(rec, "address", "station_address", "location", "地址", "驿站地址", "取件地址")
        or str(parsed_text.get("address") or "")
    )
    arrival_time = _dict_pick(
        rec,
        "arrival_time",
        "arrived_at",
        "in_time",
        "到站时间",
        "到件时间",
        "入库时间",
        "到达时间",
    ) or str(parsed_text.get("arrival_time") or "")
    pickup_deadline = _mask_mobile_phones(
        _dict_pick(
            rec,
            "pickup_deadline",
            "deadline",
            "expire_at",
            "expires_at",
            "retention_deadline",
            "取件时限",
            "保管期限",
            "最晚取件时间",
            "截止时间",
        )
        or str(parsed_text.get("pickup_deadline") or "")
    )

    status_raw = _dict_pick(rec, "status", "state", "parcel_status", "包裹状态", "状态")
    note_raw = _dict_pick(rec, "note", "remark", "备注")
    # Explicit status field takes priority when present; otherwise inspect text/note
    if status_raw:
        status_code = _normalize_cainiao_status(status_raw)
    else:
        status_code = _normalize_cainiao_status(raw_text, note_raw)
    status_zh = _CAINIAO_STATUS_LABELS[status_code]

    # Collect pickup codes from structured field + text
    seen_codes = []
    raw_codes_field = rec.get("pickup_codes")
    if isinstance(raw_codes_field, list):
        for c in raw_codes_field:
            cs_val = str(c or "").strip()
            if cs_val and cs_val not in seen_codes:
                seen_codes.append(cs_val)
    single_code = _dict_pick(rec, "pickup_code", "code", "take_code", "取件码", "提货码", "取货码")
    if single_code:
        for part in re.split(r"[、,，/\s]+", single_code):
            p = part.strip()
            if p and p not in seen_codes:
                seen_codes.append(p)
    for c in parsed_text.get("raw_pickup_codes_seen") or []:
        if c not in seen_codes:
            seen_codes.append(c)

    if not any((tracking_number, seen_codes, station, status_code in _CAINIAO_TERMINAL_STATUSES)):
        return []

    time_raw = (
        _dict_pick(
            rec,
            "updated_at",
            "picked_up_at",
            "delivered_at",
            "event_time",
            "notified_at",
            "time",
            "timestamp",
            "sent_at",
            "更新时间",
            "取件时间",
            "时间",
        )
        or arrival_time
    )
    ev_ms, ev_iso = _parse_timestamp_ms(cs, time_raw, fallback_ms)
    if not arrival_time and status_code == "awaiting_pickup":
        arrival_time = ev_iso

    masked_phones = []
    for src in (
        raw_text,
        note_raw,
        _dict_pick(rec, "phone", "mobile", "station_phone", "courier_phone", "联系电话", "手机号"),
    ):
        for mp in _extract_masked_phones(src):
            if mp not in masked_phones:
                masked_phones.append(mp)

    return [
        {
            "carrier": carrier,
            "tracking_number": tracking_number,
            "station": station,
            "address": address,
            "arrival_time": arrival_time,
            "pickup_deadline": pickup_deadline,
            "pickup_codes": [] if status_code in _CAINIAO_TERMINAL_STATUSES else list(seen_codes),
            "raw_pickup_codes_seen": list(seen_codes),
            "status_code": status_code,
            "status": status_zh,
            "masked_phones": masked_phones,
            "raw_note": (note_raw or raw_text)[:360],
            "event_ms": ev_ms,
            "event_iso": ev_iso,
            "source_file": source_file,
        }
    ]


def _merge_cainiao_parcels(events):
    """Deduplicate Cainiao notices by (carrier, tracking_number) and enforce terminal code clearance.

    Invariant:
      - Primary deduplication key is (carrier, tracking_number).
      - If an update notice omits carrier but shares an unambiguous tracking_number with an existing
        parcel, it merges into that parcel so pickup confirmations always clear earlier pickup codes.
      - Once ANY event for a parcel marks it picked_up / delivered / returned, its pickup_codes are
        COMPLETELY cleared and earlier arrival notices can NEVER resurrect the pickup code.
    """
    # Map tracking_number -> known carriers observed across events
    carriers_by_tracking = {}
    for ev in events:
        tr = ev["tracking_number"]
        car = ev["carrier"]
        if tr and car:
            carriers_by_tracking.setdefault(tr, set()).add(car)

    grouped = {}
    for seq, ev in enumerate(events):
        ev_copy = dict(ev)
        ev_copy["_seq"] = seq
        tr = ev_copy["tracking_number"]
        car = ev_copy["carrier"]
        if tr and not car and len(carriers_by_tracking.get(tr, ())) == 1:
            car = next(iter(carriers_by_tracking[tr]))
            ev_copy["carrier"] = car

        if tr:
            dedup_key = (car or "未知快递", tr)
        else:
            fallback_code = ev_copy["raw_pickup_codes_seen"][0] if ev_copy["raw_pickup_codes_seen"] else ""
            dedup_key = (
                car or "未知快递",
                "NOTRACK:" + hashlib.sha256(f"{ev_copy['station']}|{fallback_code}".encode("utf-8")).hexdigest()[:12],
            )
        grouped.setdefault(dedup_key, []).append(ev_copy)

    merged = []
    duplicates_merged = 0
    for (car_key, tr_key), evs in grouped.items():
        if len(evs) > 1:
            duplicates_merged += len(evs) - 1
        evs_sorted = sorted(
            evs,
            key=lambda e: (e["event_ms"], _CAINIAO_STATUS_RANK.get(e["status_code"], 1), e["_seq"]),
        )
        state = {
            "carrier": car_key,
            "tracking_number": "" if tr_key.startswith("NOTRACK:") else tr_key,
            "dedup_key": f"{car_key}:{tr_key}",
            "station": "",
            "address": "",
            "arrival_time": "",
            "pickup_deadline": "",
            "status_code": "in_transit",
            "status": _CAINIAO_STATUS_LABELS["in_transit"],
            "pickup_codes": [],
            "all_codes_seen": [],
            "masked_phones": [],
            "raw_note": "",
            "last_ms": evs_sorted[0]["event_ms"],
            "last_iso": evs_sorted[0]["event_iso"],
            "history": [],
        }

        is_terminal = False
        best_rank = 0
        seen_hist = set()

        for ev in evs_sorted:
            st = ev["status_code"]
            rank = _CAINIAO_STATUS_RANK.get(st, 1)
            hist_line = f"{ev['event_iso']} {ev['status']}"
            if hist_line not in seen_hist:
                seen_hist.add(hist_line)
                state["history"].append(hist_line)
            if ev["event_ms"] >= state["last_ms"]:
                state["last_ms"] = ev["event_ms"]
                state["last_iso"] = ev["event_iso"]

            for c in ev["raw_pickup_codes_seen"]:
                if c not in state["all_codes_seen"]:
                    state["all_codes_seen"].append(c)
            for mp in ev["masked_phones"]:
                if mp not in state["masked_phones"]:
                    state["masked_phones"].append(mp)

            # Backfill descriptive metadata from arrival notices even when terminal arrives
            for fld in ("station", "address", "arrival_time", "pickup_deadline"):
                if ev[fld] and (not state[fld] or (not is_terminal and rank >= best_rank)):
                    state[fld] = ev[fld]

            if st in _CAINIAO_TERMINAL_STATUSES:
                is_terminal = True
                best_rank = 3
                state["status_code"] = st
                state["status"] = ev["status"]
                # CRITICAL PRIVACY INVARIANT: wipe pickup codes immediately & permanently
                state["pickup_codes"] = []
                if ev["raw_note"]:
                    state["raw_note"] = ev["raw_note"]
            elif not is_terminal:
                if rank >= best_rank:
                    best_rank = rank
                    state["status_code"] = st
                    state["status"] = ev["status"]
                    if ev["raw_note"]:
                        state["raw_note"] = ev["raw_note"]
                for c in ev["pickup_codes"]:
                    if c not in state["pickup_codes"]:
                        state["pickup_codes"].append(c)

        # Final belt-and-suspenders enforcement
        if is_terminal or state["status_code"] in _CAINIAO_TERMINAL_STATUSES:
            state["pickup_codes"] = []

        merged.append(state)

    # Sort awaiting pickup first, then newest first
    merged.sort(
        key=lambda p: (
            0 if p["status_code"] == "awaiting_pickup" else 1,
            -p["last_ms"],
            p["dedup_key"],
        )
    )
    return merged, duplicates_merged


def cainiao_sync(cs, scope="", *, reveal_code=False):
    """Pure offline read-only parser for user-shared Cainiao station / Guoguo notifications.

    Privacy invariants:
      - Pickup codes are masked by default (`取件码：[已隐藏，尾号 **XX]`).
      - Plaintext pickup codes are never stored unless `reveal_code=True` AND the parcel is not picked up.
      - Any parcel whose status is `已取件` / `已签收` / `picked_up` / `delivered` / `已退回`
        (including via a later update notice) has its pickup code completely cleared.
    """
    raw_scope = str(scope or "").strip()
    _reject_network_scope(cs, raw_scope)
    tool = _cainiao_tool_row(cs)
    now_iso = _now_iso()
    now_ms = int(time.time() * 1000)

    events = []
    files = []

    if not raw_scope:
        files = _collect_default_import_files(cs, "cainiao")
        if not files:
            ready = cs.entry(
                "cainiao:ready",
                now_iso,
                "菜鸟裹裹 / 菜鸟驿站 · 隐私离线解析已就绪",
                "\n".join(
                    [
                        "模式：纯本地离线解析用户主动提供的到件/取件通知（不抓包、不读取全部短信库）",
                        f"默认导入目录：{_default_import_dir('cainiao')}",
                        "隐私策略：取件码默认脱敏隐藏（仅保留尾号）；包裹已取件/签收后自动彻底清除取件码。",
                        f"可用只读工具：cainiao_parse_notice [read] (sha256:{tool[3][:12]})",
                    ]
                ),
                mine=1,
            )
            return [ready], [tool]
    elif _looks_like_path_string(raw_scope):
        files = _collect_local_files(cs, raw_scope, ALLOWED_LOCAL_EXTS)
    else:
        events = _cainiao_events_from_text(cs, raw_scope, fallback_ms=now_ms, source_file="inline")
        if not events:
            raise cs.Failure("scope")

    for fpath in files:
        mtime_ms = int(fpath.stat().st_mtime * 1000)
        suffix = fpath.suffix.lower()
        if suffix == ".txt":
            text = _read_text_safe(cs, fpath)
            events.extend(_cainiao_events_from_text(cs, text, fallback_ms=mtime_ms, source_file=fpath.name))
        else:
            records = _load_structured_file(cs, fpath)
            for rec in records[: MAX_PARCELS * 2]:
                events.extend(_cainiao_events_from_record(cs, rec, fallback_ms=mtime_ms, source_file=fpath.name))

    if not events:
        raise cs.Failure("empty")

    merged, duplicates_merged = _merge_cainiao_parcels(events)
    merged = merged[:MAX_PARCELS]
    latest_ms = max(item["last_ms"] for item in merged)

    awaiting_cnt = sum(1 for p in merged if p["status_code"] == "awaiting_pickup")
    cleared_cnt = sum(1 for p in merged if p["status_code"] in _CAINIAO_TERMINAL_STATUSES)

    summary_lines = [
        "模式：菜鸟裹裹/菜鸟驿站本地离线解析（按「快递公司 + 运单号」去重合并）",
        f"扫描文件数：{len(files)} 个 · 原始通知：{len(events)} 条",
        f"包裹总数：{len(merged)} 件（待取件 {awaiting_cnt} · 已取件/签收 {cleared_cnt}）"
        + (f" · 合并重复/更新 {duplicates_merged} 条" if duplicates_merged else ""),
        "隐私保护：待取件包裹默认隐藏完整取件码（仅留尾号）；已取件/已签收包裹已彻底清除取件码。",
        f"可用只读工具：cainiao_parse_notice [read] (sha256:{tool[3][:12]})",
    ]
    rows = [
        cs.entry(
            "cainiao:summary",
            str(latest_ms),
            f"菜鸟驿站 · 包裹汇总（待取件 {awaiting_cnt} · 已完成 {cleared_cnt}）",
            "\n".join(summary_lines),
            mine=1,
        )
    ]

    for parcel in merged:
        st_code = parcel["status_code"]
        cleared = st_code in _CAINIAO_TERMINAL_STATUSES
        effective_reveal = bool(reveal_code) and not cleared
        code_line = _format_pickup_code_display(
            parcel["pickup_codes"],
            status_code=st_code,
            reveal_code=effective_reveal,
        )

        lines = [
            f"承运商：{parcel['carrier']}",
            f"运单号：{parcel['tracking_number'] or '未提供'}",
            f"包裹状态：{parcel['status']} ({st_code})",
            code_line,
        ]
        if parcel["station"]:
            lines.append(f"驿站名称：{parcel['station']}")
        if parcel["address"]:
            lines.append(f"驿站地址：{parcel['address']}")
        if parcel["arrival_time"]:
            lines.append(f"到站时间：{parcel['arrival_time']}")
        if parcel["pickup_deadline"]:
            lines.append(f"取件时限：{parcel['pickup_deadline']}")
        if parcel["masked_phones"]:
            lines.append("联系电话（已脱敏）：" + "、".join(parcel["masked_phones"]))
        protected = (parcel["tracking_number"],) if parcel["tracking_number"] else ()
        if parcel["raw_note"]:
            safe_note = _scrub_pickup_codes_from_text(
                parcel["raw_note"],
                parcel["all_codes_seen"],
                status_code=st_code,
                reveal_code=effective_reveal,
                protected_values=protected,
            )
            lines.append(f"通知摘要：{safe_note}")
        if parcel["history"]:
            lines.append("状态流转：" + " -> ".join(parcel["history"][:10]))

        body = _scrub_pickup_codes_from_text(
            "\n".join(lines),
            parcel["all_codes_seen"],
            status_code=st_code,
            reveal_code=effective_reveal,
            protected_values=protected,
        )
        headline_id = parcel["tracking_number"] or parcel["station"] or "包裹"
        title = _scrub_pickup_codes_from_text(
            f"菜鸟 [{parcel['status']}] · {parcel['carrier']} {headline_id}",
            parcel["all_codes_seen"],
            status_code=st_code,
            reveal_code=effective_reveal,
            protected_values=protected,
        )
        key_hash = hashlib.sha256(parcel["dedup_key"].encode("utf-8")).hexdigest()[:16]
        rows.append(
            cs.entry(
                f"cainiao:parcel:{key_hash}",
                str(parcel["last_ms"]),
                title,
                body,
                mine=1,
            )
        )

    return rows, [tool]

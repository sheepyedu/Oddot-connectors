"""Staged Batch C1 connectors: Offline E-commerce Order & Trade Importers.

Connectors (5):
  1. taobao     — Taobao/Tmall offline order & refund import (CSV/XLSX/JSON/JSONL/Reflow)
  2. jd-orders  — JD offline order, split-package, invoice & warranty import
  3. pinduoduo  — Pinduoduo offline group-buy order & conflict-aware refund import
  4. xianyu     — Xianyu strictly offline local listings/quotes/trades & local price comparison
  5. vipshop    — Vipshop offline order, full-refund vs partial-return import

Pure Python 3.12 stdlib only (imports cleanly under ``python3.12 -I -S -B``).
All 5 adapters are 100% offline/local read-only importers: zero network requests,
zero scraping, zero auto-login, zero account-ban risk.
"""

from __future__ import annotations

import csv
import decimal
import hashlib
import io
import json
import os
import re
import urllib.parse as url
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Catalog exports consumed by Exchange / connector_sources integration
# ---------------------------------------------------------------------------

EXTRA_HOSTS: set[str] = set()
CLOUD_SERVICES: tuple[str, ...] = ()
ALL_NEW_SERVICES: tuple[str, ...] = (
    "taobao",
    "jd-orders",
    "pinduoduo",
    "xianyu",
    "vipshop",
)

MAX_LOCAL_FILE_BYTES = 64 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_TOTAL_DIR_BYTES = 128 * 1024 * 1024
MAX_LOCAL_FILES = 200
MAX_RECORDS_PER_CONNECTOR = 5000

_ORDER_EXTS = (".json", ".jsonl", ".ndjson", ".csv", ".xlsx", ".txt")
_XIANYU_EXTS = (".json", ".jsonl", ".ndjson", ".csv", ".xlsx", ".txt", ".md", ".markdown")

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_SYNTHETIC_SUB_ID_RE = re.compile(r"^(?:sub|pkg|item)_\d+$")
_SENSITIVE_QUERY_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "auth",
    "authorization",
    "cookie",
    "cookies",
    "key",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "pwd",
    "secret",
    "session",
    "sessionid",
    "sid",
    "sign",
    "sig",
    "signature",
}

ADAPTER_SPECS = [
    {
        "id": "taobao",
        "zh": "淘宝 / 天猫订单",
        "en": "Taobao / Tmall Orders",
        "scope_zh": "离线导入淘宝订单与退款明细，支持 CSV/XLSX/JSON/Reflow",
        "scope_en": "Offline Taobao order & refund import (CSV/XLSX/JSON/Reflow)",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://buyertrade.taobao.com/trade/itemlist/list_bought_items.htm",
        "portal_zh": "前往淘宝「已买到的宝贝」或使用助手导入",
        "portal_en": "Open Taobao orders page or use local kit",
        "symbol": "bag.fill",
        "accent_group": "orange",
        "live_mcp": False,
        "upstream_refs": [
            "https://buyertrade.taobao.com/trade/itemlist/list_bought_items.htm",
            "https://github.com/FaustDream/Reflow",
        ],
        "kit_files": [
            "一键导入淘宝订单(含Reflow引导).command",
            "sample-taobao.json",
        ],
        "summary_notes": (
            "100% offline local importer for Taobao/Tmall order and refund exports "
            "(CSV, XLSX, JSON/JSONL, and FaustDream/Reflow format). Deduplicates by "
            "(order_id, sub_order_id), links refunds to parent orders without overwriting "
            "originals, and masks order IDs in display."
        ),
    },
    {
        "id": "jd-orders",
        "zh": "京东订单与保修",
        "en": "JD Orders & Warranty",
        "scope_zh": "离线导入京东订单、拆单包裹、电子发票号与保修记录",
        "scope_en": "Offline JD orders, split packages, invoices & warranty lookup",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://order.jd.com/center/list.action",
        "portal_zh": "前往京东订单中心或使用本地导入助手",
        "portal_en": "Open JD Order Center or use local kit",
        "symbol": "shippingbox.fill",
        "accent_group": "red",
        "live_mcp": False,
        "upstream_refs": [
            "https://order.jd.com/center/list.action",
            "https://github.com/FaustDream/Reflow",
        ],
        "kit_files": [
            "一键导入京东订单与保修.command",
            "sample-jd-orders.json",
        ],
        "summary_notes": (
            "100% offline local importer for JD order exports (CSV, XLSX including "
            "jd_order_exporter format, JSON/JSONL including Reflow). Preserves split "
            "parent/child packages and maps refunds, electronic invoice numbers, and "
            "warranty links directly onto each SKU."
        ),
    },
    {
        "id": "pinduoduo",
        "zh": "拼多多订单",
        "en": "Pinduoduo Orders",
        "scope_zh": "离线导入拼多多拼单订单与退款，金额冲突自动保留待核对",
        "scope_en": "Offline Pinduoduo group-buy orders, refunds & conflict check",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://github.com/FaustDream/Reflow",
        "portal_zh": "查看本地导出助手与 Reflow 导出说明",
        "portal_en": "View local helper kit & Reflow export docs",
        "symbol": "cart.fill",
        "accent_group": "red",
        "live_mcp": False,
        "upstream_refs": [
            "https://github.com/FaustDream/Reflow",
        ],
        "kit_files": [
            "一键导入拼多多订单.command",
            "sample-pinduoduo.json",
        ],
        "summary_notes": (
            "100% offline local importer for Pinduoduo orders (CSV, XLSX, JSON/JSONL, "
            "Reflow). Tracks group-buy status, exact cent-level paid amounts, and refunds; "
            "preserves conflicting paid amounts flagged for manual review instead of overwriting."
        ),
    },
    {
        "id": "xianyu",
        "zh": "闲鱼本地记录",
        "en": "Xianyu Local Notes",
        "scope_zh": "纯离线整理闲鱼个人挂单、询价与成交记录及本地比价",
        "scope_en": "Offline Xianyu listings, quotes, trade logs & local price stats",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.goofish.com/",
        "portal_zh": "使用本地助手整理闲鱼挂单与成交笔记",
        "portal_en": "Organize local Xianyu listings & trade logs",
        "symbol": "tag.fill",
        "accent_group": "orange",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.goofish.com/",
        ],
        "kit_files": [
            "一键整理闲鱼本地记录.command",
            "sample-xianyu.json",
        ],
        "summary_notes": (
            "Strictly compliant with Xianyu's 2026-10-07 Community Legal Notice: zero "
            "scraping, zero auto-login, zero auto-reply, zero network requests. Imports "
            "user-provided local listings, price quotes, and trade logs, computing local "
            "min/median/max price comparisons per category/tag."
        ),
    },
    {
        "id": "vipshop",
        "zh": "唯品会订单",
        "en": "Vipshop Orders",
        "scope_zh": "离线导入唯品会订单、整单退款与部分退货记录",
        "scope_en": "Offline Vipshop orders, full refunds & partial returns",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://order.vip.com/order/orderlist",
        "portal_zh": "前往唯品会我的订单或使用本地导入助手",
        "portal_en": "Open Vipshop Orders or use local kit",
        "symbol": "gift.fill",
        "accent_group": "pink",
        "live_mcp": False,
        "upstream_refs": [
            "https://order.vip.com/order/orderlist",
        ],
        "kit_files": [
            "一键导入唯品会订单.command",
            "sample-vipshop.json",
        ],
        "summary_notes": (
            "100% offline local importer for Vipshop order and refund exports (CSV, XLSX, "
            "JSON/JSONL). Clearly distinguishes full-order refunds from partial item returns "
            "and never fabricates return deadlines absent from the source file."
        ),
    },
]


# ---------------------------------------------------------------------------
# Shared Safe File, Encoding, Money (Cent-Exact), Masking & Parsing Helpers
# ---------------------------------------------------------------------------


_CN_PHONE_RE = re.compile(r"(?<!\d)((?:\+?86[\s\-]?)?)(1[3-9]\d)\d{4}(\d{4})(?!\d)")


def _redact_phones(text: str) -> str:
    if not text:
        return ""
    return _CN_PHONE_RE.sub(r"\1\2****\3", str(text))


_PLATFORM_ALIASES: dict[str, tuple[str, ...]] = {
    "taobao": ("taobao", "tmall", "淘宝", "天猫", "淘天", "tb"),
    "jd-orders": ("jd", "jingdong", "京东", "jd-orders"),
    "pinduoduo": ("pdd", "pinduoduo", "拼多多"),
    "xianyu": ("xianyu", "goofish", "闲鱼"),
    "vipshop": ("vip", "vipshop", "唯品会"),
}


def _row_matches_platform(rec: dict, connector_id: str) -> bool:
    """Filter Reflow/multi-platform export rows by `platform`/`平台` column when present."""
    if not isinstance(rec, dict):
        return False
    raw_plat = _pick_str(rec, ("platform", "source_platform", "plat", "平台", "来源平台", "电商平台"))
    if not raw_plat:
        return True
    low = raw_plat.strip().lower()
    allowed = _PLATFORM_ALIASES.get(connector_id, ())
    if any(tok in low for tok in allowed):
        return True
    # Check if raw_plat clearly names a DIFFERENT known platform
    for other_cid, other_toks in _PLATFORM_ALIASES.items():
        if other_cid != connector_id and any(tok in low for tok in other_toks):
            return False
    # Also reject other known non-C1 Reflow platforms (meituan/eleme/dewu/douyin/xiaohongshu/amazon/etc.)
    for foreign in ("meituan", "美团", "eleme", "饿了么", "dewu", "poizon", "得物", "douyin", "抖音", "amazon", "亚马逊", "kuaishou", "快手", "suning", "苏宁"):
        if foreign in low:
            return False
    return True
def _stable_hash(text: str, length: int = 16) -> str:
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:length]


def _mask_order_id(cs, oid) -> str:
    s = str(oid or "").strip()
    if not s:
        return ""
    if "*" in s:
        return s
    if len(s) >= 8:
        if hasattr(cs, "_mask_order_id"):
            return cs._mask_order_id(s)
        return s[:3] + "****" + s[-4:]
    if len(s) >= 4:
        return s[:2] + "****" + s[-2:]
    return "****"


def _display_sub_id(cs, sid) -> str:
    """Mask real sub-order/package IDs, but leave synthetic local indices (e.g. ``sub_1``) unmasked."""
    s = str(sid or "").strip()
    if not s:
        return ""
    if _SYNTHETIC_SUB_ID_RE.fullmatch(s):
        return s
    return _mask_order_id(cs, s)


def _parse_money_cents(value, *, already_cents: bool = False) -> int | None:
    """Parse monetary value accurately to exact integer cents ``int(round(yuan * 100))``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, dict):
        if "cents" in value and value.get("cents") is not None:
            return _parse_money_cents(value.get("cents"), already_cents=True)
        for key in ("yuan", "amount", "value", "price", "paid"):
            if key in value and value.get(key) is not None:
                return _parse_money_cents(value.get(key), already_cents=False)
        return None
    if already_cents:
        if isinstance(value, int):
            return value
        s = re.sub(r"[,，\s分]", "", str(value).strip())
        if not s:
            return None
        try:
            d = decimal.Decimal(s)
        except decimal.InvalidOperation:
            return None
        if not d.is_finite():
            return None
        return int(d.quantize(decimal.Decimal("1"), rounding=decimal.ROUND_HALF_UP))

    s = str(value).strip()
    if not s:
        return None
    # Strip common currency markers and thousand separators
    s = re.sub(r"(?i)(?:rmb|cny|usd|hkd)", "", s)
    s = re.sub(r"[¥￥$,，元块\s]", "", s)
    if not s:
        return None
    try:
        dec = decimal.Decimal(s)
    except decimal.InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    cents_dec = (dec * decimal.Decimal("100")).quantize(
        decimal.Decimal("1"),
        rounding=decimal.ROUND_HALF_UP,
    )
    return int(cents_dec)


def _format_cents(cents: int | None) -> str:
    if cents is None:
        return "—"
    sign = "-" if cents < 0 else ""
    abs_c = abs(int(cents))
    return f"{sign}¥{abs_c // 100}.{abs_c % 100:02d}"


def _parse_int(value, default: int | None = None) -> int | None:
    if value is None or isinstance(value, bool):
        return default
    s = str(value).strip()
    if not s:
        return default
    m = re.search(r"-?\d+", s)
    if not m:
        return default
    try:
        return int(m.group(0))
    except ValueError:
        return default


def _clean_str(value) -> str:
    if value is None or isinstance(value, (bool, dict, list, tuple, set)):
        return ""
    s = str(value).strip()
    if s.lower() in ("none", "null", "nan", "n/a", "-", "--"):
        return ""
    return re.sub(r"[ \t]+", " ", s).strip()


def _pick_field(rec: dict, aliases: tuple[str, ...]) -> object:
    if not isinstance(rec, dict):
        return None
    for alias in aliases:
        if alias in rec and rec[alias] is not None and str(rec[alias]).strip() != "":
            return rec[alias]
    lower_map = {str(k).strip().lstrip("\ufeff").lower(): v for k, v in rec.items() if k is not None}
    for alias in aliases:
        v = lower_map.get(alias.lower())
        if v is not None and str(v).strip() != "":
            return v
    return None


def _pick_str(rec: dict, aliases: tuple[str, ...]) -> str:
    if not isinstance(rec, dict):
        return ""
    for alias in aliases:
        if alias in rec:
            s = _clean_str(rec[alias])
            if s:
                return s
    lower_map = {str(k).strip().lstrip("\ufeff").lower(): v for k, v in rec.items() if k is not None}
    for alias in aliases:
        if alias.lower() in lower_map:
            s = _clean_str(lower_map[alias.lower()])
            if s:
                return s
    return ""


def _pick_money_cents(
    rec: dict,
    yuan_aliases: tuple[str, ...],
    cents_aliases: tuple[str, ...] = (),
) -> int | None:
    if cents_aliases:
        raw_c = _pick_field(rec, cents_aliases)
        if raw_c is not None:
            parsed = _parse_money_cents(raw_c, already_cents=True)
            if parsed is not None:
                return parsed
    raw_y = _pick_field(rec, yuan_aliases)
    if raw_y is not None:
        return _parse_money_cents(raw_y, already_cents=False)
    return None


def _normalize_timestamp(cs, value, fallback_iso: str) -> str:
    if value is None or isinstance(value, bool):
        return fallback_iso
    s = str(value).strip()
    if not s or s == "0":
        return fallback_iso

    # Excel serial date (e.g. 46000.5)
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        num = float(s)
        if 25569 <= num <= 73050:
            dt = datetime(1899, 12, 30, tzinfo=timezone.utc) + timedelta(days=num)
            return dt.isoformat(timespec="seconds")

    # Unix epoch seconds or milliseconds
    if re.fullmatch(r"\d{10}(?:\.\d+)?", s):
        try:
            dt = datetime.fromtimestamp(float(s), tz=timezone.utc)
            return dt.isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            return fallback_iso
    if re.fullmatch(r"\d{13}", s):
        try:
            dt = datetime.fromtimestamp(int(s) / 1000.0, tz=timezone.utc)
            return dt.isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            return fallback_iso

    # Chinese date format: 2026年12月20日 14:30(:00)
    m_cn = re.fullmatch(
        r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?",
        s,
    )
    if m_cn:
        y, mo, d = int(m_cn.group(1)), int(m_cn.group(2)), int(m_cn.group(3))
        hh = int(m_cn.group(4) or 0)
        mm = int(m_cn.group(5) or 0)
        ss = int(m_cn.group(6) or 0)
        try:
            dt = datetime(y, mo, d, hh, mm, ss, tzinfo=timezone(timedelta(hours=8)))
            return dt.isoformat(timespec="seconds")
        except ValueError:
            return fallback_iso

    # Dotted or slashed dates: 2026.12.20 14:30:00 or 2026/12/20 14:30
    norm = s.replace("Z", "+00:00")
    m_sep = re.fullmatch(
        r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?(?:([+-]\d{2}:?\d{2}))?)?",
        norm,
    )
    if m_sep:
        y, mo, d = int(m_sep.group(1)), int(m_sep.group(2)), int(m_sep.group(3))
        if m_sep.group(4) is not None:
            hh = int(m_sep.group(4))
            mm = int(m_sep.group(5))
            ss = int(m_sep.group(6) or 0)
            tz_s = m_sep.group(7) or ""
            if tz_s and ":" not in tz_s:
                tz_s = tz_s[:3] + ":" + tz_s[3:]
            cand = f"{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mm:02d}:{ss:02d}{tz_s}"
        else:
            cand = f"{y:04d}-{mo:02d}-{d:02d}T00:00:00"
        try:
            cs.millis(cand)
            return cand
        except cs.Failure:
            return fallback_iso

    try:
        cs.millis(norm)
        return norm
    except cs.Failure:
        return fallback_iso


def _sanitize_ref_url(raw_url: str) -> str:
    s = _clean_str(raw_url)
    if not s or any(ord(ch) <= 32 for ch in s):
        return ""
    parsed = url.urlsplit(s)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    if parsed.username is not None or parsed.password is not None:
        return ""
    clean_query = ""
    if parsed.query:
        pairs = url.parse_qsl(parsed.query, keep_blank_values=False)
        kept = [(k, v) for k, v in pairs if k.lower() not in _SENSITIVE_QUERY_KEYS]
        clean_query = url.urlencode(kept)
    return url.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, clean_query, ""))


def _collect_local_files(cs, scope: str, allowed_exts: tuple[str, ...], connector_id: str) -> list[Path]:
    raw_scope = str(scope or "").strip()
    if raw_scope:
        if _SCHEME_RE.match(raw_scope):
            raise cs.Failure("destination")
        target = Path(raw_scope).expanduser()
    else:
        default_dir = Path.home() / "Documents" / "Oddot-Imports" / connector_id
        if default_dir.is_symlink():
            raise cs.Failure("size")
        if not default_dir.exists():
            raise cs.Failure("scope")
        target = default_dir

    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")

    if target.is_file():
        if target.stat().st_size > MAX_LOCAL_FILE_BYTES:
            raise cs.Failure("size")
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        return [target]

    if not target.is_dir():
        raise cs.Failure("scope")

    collected: list[Path] = []
    total_bytes = 0
    saw_symlink = False

    base_depth = len(target.parts)
    for root_dir, dirs, files in os.walk(target):
        cur = Path(root_dir)
        cur_depth = len(cur.parts) - base_depth
        valid_dirs = []
        for d in sorted(dirs):
            if d.startswith("."):
                continue
            dp = cur / d
            if dp.is_symlink():
                saw_symlink = True
                continue
            if cur_depth < 3:
                valid_dirs.append(d)
        dirs[:] = valid_dirs

        for fname in sorted(files):
            if fname.startswith("."):
                continue
            fpath = cur / fname
            if fpath.is_symlink():
                saw_symlink = True
                continue
            if not fpath.is_file():
                continue
            if fpath.suffix.lower() not in allowed_exts:
                continue
            sz = fpath.stat().st_size
            if sz > MAX_LOCAL_FILE_BYTES:
                raise cs.Failure("size")
            total_bytes += sz
            if total_bytes > MAX_TOTAL_DIR_BYTES:
                raise cs.Failure("size")
            collected.append(fpath)
            if len(collected) >= MAX_LOCAL_FILES:
                return collected

    if not collected:
        if saw_symlink:
            raise cs.Failure("size")
        raise cs.Failure("empty")
    return collected


def _read_text_safe(cs, path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise cs.Failure("size")
    if path.stat().st_size > MAX_LOCAL_FILE_BYTES:
        raise cs.Failure("size")
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _xlsx_local_tag(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _xlsx_col_index(cell_ref: str) -> int | None:
    m = re.match(r"([A-Za-z]+)", cell_ref or "")
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _xlsx_si_text(elem) -> str:
    """Extract text from an XLSX <si> or <is> element while skipping <rPh> phonetic runs."""
    parts: list[str] = []

    def _walk(node):
        tag = _xlsx_local_tag(node.tag)
        if tag == "rPh":
            return
        if tag == "t" and node.text:
            parts.append(node.text)
        for ch in node:
            _walk(ch)

    _walk(elem)
    return "".join(parts)


def _read_xlsx_sheets_safe(cs, path: Path) -> list[tuple[str, list[list[str]]]]:
    """Bounded pure-stdlib multi-sheet XLSX reader with XXE guard, <rPh> skip & zip-bomb cap."""
    if path.is_symlink() or not path.is_file():
        raise cs.Failure("size")
    if path.stat().st_size > MAX_LOCAL_FILE_BYTES:
        raise cs.Failure("size")
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            name_map = {n.lower(): n for n in names}
            total_uncompressed = 0

            def read_member_bounded(name: str) -> bytes:
                nonlocal total_uncompressed
                info = zf.getinfo(name)
                if info.file_size > MAX_LOCAL_FILE_BYTES:
                    raise cs.Failure("size")
                remaining = MAX_XLSX_UNCOMPRESSED_BYTES - total_uncompressed
                if remaining <= 0:
                    raise cs.Failure("size")
                limit = min(MAX_LOCAL_FILE_BYTES, remaining)
                with zf.open(info, "r") as fh:
                    data = fh.read(limit + 1)
                if len(data) > limit:
                    raise cs.Failure("size")
                total_uncompressed += len(data)
                return data

            def parse_xml_member(name: str):
                raw_xml = read_member_bounded(name)
                if hasattr(cs, "_reject_unsafe_xml"):
                    cs._reject_unsafe_xml(raw_xml, allow_doctype=False)
                return ET.fromstring(raw_xml)

            shared: list[str] = []
            shared_name = name_map.get("xl/sharedstrings.xml")
            if shared_name:
                root = parse_xml_member(shared_name)
                for elem in root:
                    if _xlsx_local_tag(elem.tag) == "si":
                        shared.append(_xlsx_si_text(elem))

            # Discover ALL worksheets in workbook order via xl/workbook.xml + xl/_rels/workbook.xml.rels
            ordered_sheets: list[tuple[str, str]] = []
            wb_name = name_map.get("xl/workbook.xml")
            rels_name = name_map.get("xl/_rels/workbook.xml.rels")
            rel_targets: dict[str, str] = {}
            if rels_name:
                rels_root = parse_xml_member(rels_name)
                for rel in rels_root.iter():
                    if _xlsx_local_tag(rel.tag) == "Relationship":
                        rid = rel.attrib.get("Id", "")
                        target = rel.attrib.get("Target", "").replace("\\", "/")
                        if rid and target:
                            if target.startswith("/"):
                                norm_t = target.lstrip("/")
                            elif target.lower().startswith("xl/"):
                                norm_t = target
                            else:
                                norm_t = "xl/" + target.lstrip("./")
                            rel_targets[rid] = norm_t
            if wb_name:
                wb_root = parse_xml_member(wb_name)
                for elem in wb_root.iter():
                    if _xlsx_local_tag(elem.tag) == "sheet":
                        sname = str(elem.attrib.get("name") or "").strip()
                        rid = ""
                        for k, v in elem.attrib.items():
                            if k.endswith("}id") or k == "r:id":
                                rid = v
                                break
                        target = rel_targets.get(rid, "")
                        actual = name_map.get(target.lower()) if target else None
                        if actual:
                            ordered_sheets.append((sname, actual))

            if not ordered_sheets:
                fallback_sheets = sorted(
                    n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n, re.IGNORECASE)
                )
                for idx_s, s_path in enumerate(fallback_sheets):
                    ordered_sheets.append((f"Sheet{idx_s + 1}", s_path))

            if not ordered_sheets:
                raise cs.Failure("format")

            all_sheets: list[tuple[str, list[list[str]]]] = []
            for sname, s_path in ordered_sheets[:32]:
                sheet_root = parse_xml_member(s_path)
                rows: list[list[str]] = []
                for elem in sheet_root.iter():
                    if _xlsx_local_tag(elem.tag) != "row":
                        continue
                    cells: dict[int, str] = {}
                    next_col = 0
                    for c in elem:
                        if _xlsx_local_tag(c.tag) != "c":
                            continue
                        col = _xlsx_col_index(c.attrib.get("r", ""))
                        if col is None:
                            col = next_col
                        next_col = col + 1
                        ctype = c.attrib.get("t", "")
                        val = ""
                        if ctype == "s":
                            v_el = next((ch for ch in c if _xlsx_local_tag(ch.tag) == "v"), None)
                            if v_el is not None and v_el.text is not None:
                                try:
                                    sidx = int(v_el.text.strip())
                                    if 0 <= sidx < len(shared):
                                        val = shared[sidx]
                                except ValueError:
                                    val = ""
                        elif ctype == "inlineStr":
                            val = _xlsx_si_text(c)
                        else:
                            is_el = next((ch for ch in c if _xlsx_local_tag(ch.tag) == "is"), None)
                            if is_el is not None:
                                val = _xlsx_si_text(is_el)
                            else:
                                v_el = next((ch for ch in c if _xlsx_local_tag(ch.tag) == "v"), None)
                                if v_el is not None and v_el.text is not None:
                                    raw_v = v_el.text.strip()
                                    if ctype == "b":
                                        val = "TRUE" if raw_v == "1" else "FALSE"
                                    else:
                                        val = raw_v
                        cells[col] = val
                    if not cells or not any(str(v).strip() for v in cells.values()):
                        continue
                    width = max(cells.keys()) + 1
                    rows.append([cells.get(i, "") for i in range(width)])
                if rows:
                    all_sheets.append((sname, rows))
            return all_sheets
    except cs.Failure:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ET.ParseError, KeyError, zlib.error, RuntimeError, EOFError, OSError):
        raise cs.Failure("format") from None


def _read_xlsx_safe(cs, path: Path) -> list[list[str]]:
    """Bounded pure-stdlib XLSX reader returning rows across all workbook sheets."""
    sheets = _read_xlsx_sheets_safe(cs, path)
    if not sheets:
        return []
    if len(sheets) == 1:
        return sheets[0][1]
    out: list[list[str]] = []
    for _, rows in sheets:
        out.extend(rows)
    return out


def _is_footer_summary_row(cells: list[str]) -> bool:
    joined = " ".join(c for c in cells if c).strip()
    if not joined:
        return True
    first = (cells[0] if cells else "").strip()
    if re.match(r"^(?:合计|总计|小计|汇总|共\s*\d+\s*(?:条|笔)|total\b)", first, re.IGNORECASE):
        return True
    return False


def _table_rows_to_dicts(rows: list[list[str]], header_hints: tuple[str, ...]) -> list[dict[str, str]]:
    cleaned = [
        [str(c or "").strip().lstrip("\ufeff") for c in row]
        for row in rows
        if any(str(c or "").strip() for c in row)
    ]
    if not cleaned:
        return []

    best_idx = 0
    best_score = -1
    for idx, row in enumerate(cleaned[:15]):
        non_empty = [c for c in row if c]
        if len(non_empty) < 2:
            continue
        low = [c.lower() for c in non_empty]
        score = 0
        for hint in header_hints:
            hl = hint.lower()
            if any(hl in cell for cell in low):
                score += 1
        if score > best_score:
            best_score = score
            best_idx = idx

    headers = [c.strip().lstrip("\ufeff") for c in cleaned[best_idx]]
    if not any(headers):
        return []

    out: list[dict[str, str]] = []
    for row in cleaned[best_idx + 1 :]:
        if _is_footer_summary_row(row):
            continue
        rec: dict[str, str] = {}
        for i, h in enumerate(headers):
            if not h:
                continue
            rec[h] = row[i].strip() if i < len(row) else ""
        if any(rec.values()):
            out.append(rec)
    return out


def _read_csv_dicts(cs, path: Path, header_hints: tuple[str, ...]) -> list[dict[str, str]]:
    text = _read_text_safe(cs, path)
    if not text.strip():
        return []
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text))]
    return _table_rows_to_dicts(rows, header_hints)


def _read_xlsx_dicts(cs, path: Path, header_hints: tuple[str, ...]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for sname, rows in _read_xlsx_sheets_safe(cs, path):
        sheet_dicts = _table_rows_to_dicts(rows, header_hints)
        low_s = str(sname or "").lower()
        inferred_type = ""
        if any(k in low_s for k in ("refund", "after_sale", "aftersale", "return", "退款", "退货", "售后")):
            inferred_type = "refund"
        elif any(k in low_s for k in ("invoice", "发票")):
            inferred_type = "invoice"
        elif any(k in low_s for k in ("warranty", "保修", "质保")):
            inferred_type = "warranty"
        for d in sheet_dicts:
            if sname:
                d.setdefault("_sheet_name", sname)
            if inferred_type and not _pick_str(d, ("record_type", "recordType", "type", "row_type", "记录类型", "类型")):
                d["record_type"] = inferred_type
            out.append(d)
    return out


def _parse_kv_text_records(text: str) -> list[dict[str, str]]:
    """Parse key-value text blocks separated by blank lines or ``---`` / ``===`` dividers."""
    stripped = text.strip()
    if not stripped:
        return []

    # Check if text is actually JSON or JSONL
    if stripped.startswith(("{", "[")):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, list):
                return [x for x in obj if isinstance(x, dict)]
            if isinstance(obj, dict):
                return [obj]
        except ValueError:
            pass

    # Check if text is TSV/CSV table with header
    lines = [ln for ln in stripped.splitlines() if ln.strip()]
    if len(lines) >= 2 and ("\t" in lines[0] or lines[0].count(",") >= 2):
        delim = "\t" if "\t" in lines[0] else ","
        rows = [[c.strip() for c in row] for row in csv.reader(io.StringIO(stripped), delimiter=delim)]
        if len(rows) >= 2 and len(rows[0]) >= 3:
            headers = rows[0]
            out = []
            for r in rows[1:]:
                if _is_footer_summary_row(r):
                    continue
                d = {headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers)) if headers[i]}
                if any(d.values()):
                    out.append(d)
            if out:
                return out

    # Otherwise parse block key-value pairs
    blocks = re.split(r"\n\s*(?:---+|\*\*\*+|===+)\s*\n|\n\s*\n", stripped)
    out = []
    for blk in blocks:
        rec: dict[str, str] = {}
        extra_lines: list[str] = []
        for raw_ln in blk.splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            if ln.startswith("#"):
                heading = ln.lstrip("#").strip()
                if heading and "title" not in rec:
                    rec["title"] = heading
                continue
            ln_clean = re.sub(r"^[-*•]\s+", "", ln)
            m = re.match(r"^([^:：\n]{1,24})[:：]\s*(.+)$", ln_clean)
            if m and not m.group(1).lower().startswith(("http", "https")):
                k = m.group(1).strip()
                v = m.group(2).strip()
                rec[k] = v
            else:
                extra_lines.append(ln_clean)
        if extra_lines:
            existing_desc = rec.get("description") or rec.get("备注") or ""
            joined = "\n".join(extra_lines)
            rec["description"] = (existing_desc + "\n" + joined).strip() if existing_desc else joined
        if rec:
            out.append(rec)
    return out


def _read_json_payload(cs, path: Path):
    text = _read_text_safe(cs, path)
    if not text.strip():
        return []
    suffix = path.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        objs = []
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
            objs.append(obj)
        return objs
    try:
        return json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None


def _extract_envelope_lists(payload, extra_keys: tuple[str, ...] = ()) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    """Extract (orders/items, refunds, invoices, warranties) from flat or nested JSON/Reflow envelopes."""
    orders: list[dict] = []
    refunds: list[dict] = []
    invoices: list[dict] = []
    warranties: list[dict] = []

    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                orders.append(item)
        return orders, refunds, invoices, warranties

    if not isinstance(payload, dict):
        return orders, refunds, invoices, warranties

    # Unwrap common {"data": {...}} wrapper (e.g. Reflow exports)
    containers = [payload]
    if isinstance(payload.get("data"), dict):
        containers.append(payload["data"])

    order_keys = (
        "orders",
        "trades",
        "records",
        "items",
        "list",
        "rows",
        "listings",
        "quotes",
    ) + extra_keys

    found_collection = False
    for box in containers:
        if isinstance(box.get("refunds"), list):
            refunds.extend(x for x in box["refunds"] if isinstance(x, dict))
            found_collection = True
        if isinstance(box.get("after_sales"), list):
            refunds.extend(x for x in box["after_sales"] if isinstance(x, dict))
            found_collection = True
        if isinstance(box.get("invoices"), list):
            invoices.extend(x for x in box["invoices"] if isinstance(x, dict))
            found_collection = True
        if isinstance(box.get("warranties"), list):
            warranties.extend(x for x in box["warranties"] if isinstance(x, dict))
            found_collection = True
        for key in order_keys:
            val = box.get(key)
            if isinstance(val, list):
                orders.extend(x for x in val if isinstance(x, dict))
                found_collection = True
        if isinstance(box.get("data"), list):
            orders.extend(x for x in box["data"] if isinstance(x, dict))
            found_collection = True

    if not found_collection and payload:
        orders.append(payload)

    return orders, refunds, invoices, warranties


def _is_refund_row(rec: dict) -> bool:
    rtype = _pick_str(rec, ("record_type", "recordType", "type", "row_type", "记录类型", "类型")).lower()
    if rtype in ("refund", "after_sale", "aftersale", "return", "退款", "退货", "售后", "退款单", "退货单"):
        return True
    if rtype in ("order", "trade", "sub_order", "订单", "主订单", "子订单"):
        return False

    refund_cents = _pick_money_cents(
        rec,
        ("refund_amount", "refundAmount", "退款金额", "退还金额"),
        ("refund_cents",),
    )
    has_refund_id = bool(
        _pick_str(
            rec,
            ("refund_id", "refundId", "after_sale_id", "return_id", "退款编号", "退款单号", "退货单号", "售后单号"),
        )
    )
    has_refund_status = bool(
        _pick_str(rec, ("refund_status", "refundStatus", "退款状态", "退货状态"))
    )
    has_refund_signal = (refund_cents is not None and refund_cents > 0) or has_refund_id or has_refund_status
    if not has_refund_signal:
        return False

    paid_cents = _pick_money_cents(
        rec,
        (
            "actual_paid",
            "actualPaid",
            "paid_amount",
            "pay_amount",
            "payAmount",
            "real_pay",
            "total_paid",
            "实付款",
            "实付金额",
            "买家实际支付金额",
            "用户实付",
            "支付金额",
            "订单金额",
        ),
        ("actual_paid_cents", "paid_cents", "pay_amount_cents"),
    )
    has_positive_paid = paid_cents is not None and paid_cents > 0
    return not has_positive_paid


# ---------------------------------------------------------------------------
# 1. Taobao / Tmall Offline Order & Refund Adapter (taobao)
# ---------------------------------------------------------------------------

_TAOBAO_HINTS = (
    "订单编号",
    "主订单编号",
    "主订单号",
    "子订单编号",
    "店铺",
    "宝贝标题",
    "商品名称",
    "实付款",
    "买家实际支付金额",
    "实际支付金额",
    "订单状态",
    "物流单号",
    "order_id",
    "sub_order_id",
    "actual_paid",
)


def _expand_taobao_order_obj(obj: dict, fallback_iso: str, source_name: str, cs) -> tuple[list[dict], list[dict]]:
    """Expand a Taobao/Reflow order object (possibly with nested subOrders/items/refunds)."""
    orders_out: list[dict] = []
    refunds_out: list[dict] = []

    if _is_refund_row(obj):
        refunds_out.append(_normalize_taobao_refund(obj, fallback_iso, source_name, cs))
        return orders_out, refunds_out

    order_id = _pick_str(
        obj,
        ("order_id", "orderId", "main_order_id", "mainOrderId", "tid", "订单编号", "主订单编号", "主订单号", "订单号"),
    )
    shop = _pick_str(obj, ("shop", "shop_name", "shopName", "seller", "sellerName", "店铺名称", "店铺", "卖家名称", "卖家昵称", "商家"))
    status = _pick_str(obj, ("status", "order_status", "orderStatus", "tradeStatus", "订单状态", "交易状态"))
    order_time = _normalize_timestamp(
        cs,
        _pick_field(
            obj,
            (
                "order_time",
                "orderTime",
                "created_at",
                "createTime",
                "pay_time",
                "payTime",
                "订单创建时间",
                "订单付款时间",
                "下单时间",
                "付款时间",
                "创建时间",
                "时间",
            ),
        ),
        fallback_iso,
    )

    # Tracking info may be flat or nested {"logistics": {"trackingNo": ..., "company": ...}}
    logistics = obj.get("logistics") if isinstance(obj.get("logistics"), dict) else {}
    tracking_no = _pick_str(
        obj,
        ("tracking_number", "trackingNumber", "tracking_no", "trackingNo", "logistics_no", "waybill", "物流单号", "运单号", "快递单号"),
    ) or _pick_str(logistics, ("tracking_number", "trackingNumber", "trackingNo", "waybill", "no", "number", "物流单号"))
    carrier = _pick_str(obj, ("carrier", "logistics_company", "express", "物流公司", "物流公司名称", "快递公司")) or _pick_str(
        logistics, ("company", "carrier", "name", "express", "物流公司")
    )

    # Nested refunds inside order
    nested_refunds = obj.get("refunds")
    if isinstance(nested_refunds, list):
        for rf in nested_refunds:
            if isinstance(rf, dict):
                merged_rf = dict(rf)
                merged_rf.setdefault("order_id", order_id)
                refunds_out.append(_normalize_taobao_refund(merged_rf, order_time, source_name, cs))

    nested_subs = None
    for k in ("sub_orders", "subOrders", "items", "products", "goods"):
        if isinstance(obj.get(k), list) and obj[k]:
            nested_subs = obj[k]
            break

    parent_paid_cents = _pick_money_cents(
        obj,
        (
            "actual_paid",
            "actualPaid",
            "paid_amount",
            "pay_amount",
            "payAmount",
            "total_paid",
            "amount",
            "price",
            "实付款",
            "买家实际支付金额",
            "实际支付金额",
            "实付金额",
            "订单总价",
            "总金额",
        ),
        ("actual_paid_cents", "paid_cents", "pay_amount_cents"),
    )

    if nested_subs:
        for idx, sub in enumerate(nested_subs):
            if not isinstance(sub, dict):
                continue
            sub_id = _pick_str(sub, ("sub_order_id", "subOrderId", "oid", "item_id", "id", "子订单编号", "子订单号"))
            title = _pick_str(sub, ("title", "item_title", "itemTitle", "name", "sku_name", "宝贝标题", "商品名称", "商品标题"))
            spec = _pick_str(sub, ("spec", "sku", "skuText", "sku_text", "attrs", "宝贝属性", "商品规格", "规格"))
            qty = _parse_int(_pick_field(sub, ("quantity", "qty", "num", "count", "数量", "商品数量", "宝贝总数量")), 1) or 1
            sub_paid = _pick_money_cents(
                sub,
                ("actual_paid", "actualPaid", "paid_amount", "payAmount", "price", "amount", "实付款", "实付金额", "商品单价", "单价"),
                ("actual_paid_cents", "paid_cents"),
            )
            if sub_paid is None and len(nested_subs) == 1:
                sub_paid = parent_paid_cents
            sub_status = _pick_str(sub, ("status", "order_status", "订单状态", "状态")) or status
            sub_track = _pick_str(sub, ("tracking_number", "trackingNumber", "tracking_no", "物流单号", "运单号")) or tracking_no
            sub_carrier = _pick_str(sub, ("carrier", "物流公司", "快递公司")) or carrier
            if not title and not order_id:
                continue
            orders_out.append(
                {
                    "order_id": order_id or f"anon_{_stable_hash(f'{source_name}:{title}:{idx}', 12)}",
                    "sub_order_id": sub_id or f"sub_{idx + 1}",
                    "shop": _pick_str(sub, ("shop", "shop_name", "店铺名称")) or shop,
                    "title": title,
                    "spec": spec,
                    "quantity": qty,
                    "actual_paid_cents": sub_paid,
                    "status": sub_status,
                    "tracking_number": sub_track,
                    "carrier": sub_carrier,
                    "order_time": order_time,
                    "source_file": source_name,
                }
            )
            # Inline refund info on sub-order
            rf_cents = _pick_money_cents(sub, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
            rf_status = _pick_str(sub, ("refund_status", "refundStatus", "退款状态"))
            if rf_cents is not None or rf_status:
                refunds_out.append(
                    {
                        "order_id": order_id,
                        "sub_order_id": sub_id or f"sub_{idx + 1}",
                        "refund_id": _pick_str(sub, ("refund_id", "refundId", "退款单号", "退款编号")),
                        "refund_cents": rf_cents,
                        "refund_status": rf_status or "已申请退款",
                        "reason": _pick_str(sub, ("refund_reason", "reason", "退款原因")),
                        "refund_time": _normalize_timestamp(
                            cs, _pick_field(sub, ("refund_time", "refundTime", "退款时间")), order_time
                        ),
                    }
                )
        return orders_out, refunds_out

    # Flat single order/sub-order row
    sub_id = _pick_str(obj, ("sub_order_id", "subOrderId", "oid", "子订单编号", "子订单号"))
    title = _pick_str(obj, ("title", "item_title", "itemTitle", "name", "product", "宝贝标题", "商品名称", "商品标题"))
    spec = _pick_str(obj, ("spec", "sku", "skuText", "sku_text", "attrs", "宝贝属性", "商品规格", "规格"))
    qty = _parse_int(_pick_field(obj, ("quantity", "qty", "num", "count", "数量", "商品数量", "宝贝总数量")), 1) or 1

    if not order_id and not title:
        return orders_out, refunds_out

    eff_order_id = order_id or f"anon_{_stable_hash(f'{source_name}:{title}:{order_time}', 12)}"
    orders_out.append(
        {
            "order_id": eff_order_id,
            "sub_order_id": sub_id,
            "shop": shop,
            "title": title,
            "spec": spec,
            "quantity": qty,
            "actual_paid_cents": parent_paid_cents,
            "status": status,
            "tracking_number": tracking_no,
            "carrier": carrier,
            "order_time": order_time,
            "source_file": source_name,
        }
    )

    rf_cents = _pick_money_cents(obj, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
    rf_status = _pick_str(obj, ("refund_status", "refundStatus", "退款状态"))
    if rf_cents is not None or rf_status:
        refunds_out.append(
            {
                "order_id": eff_order_id,
                "sub_order_id": sub_id,
                "refund_id": _pick_str(obj, ("refund_id", "refundId", "退款单号", "退款编号")),
                "refund_cents": rf_cents,
                "refund_status": rf_status or "已申请退款",
                "reason": _pick_str(obj, ("refund_reason", "reason", "退款原因")),
                "refund_time": _normalize_timestamp(
                    cs, _pick_field(obj, ("refund_time", "refundTime", "退款时间")), order_time
                ),
            }
        )

    return orders_out, refunds_out


def _normalize_taobao_refund(obj: dict, fallback_iso: str, source_name: str, cs) -> dict:
    order_id = _pick_str(
        obj,
        ("order_id", "orderId", "parent_order_id", "main_order_id", "tid", "订单编号", "主订单号", "原订单号", "订单号"),
    )
    sub_id = _pick_str(obj, ("sub_order_id", "subOrderId", "oid", "子订单编号", "子订单号"))
    refund_id = _pick_str(obj, ("refund_id", "refundId", "after_sale_id", "退款编号", "退款单号", "售后单号"))
    rf_cents = _pick_money_cents(
        obj,
        ("refund_amount", "refundAmount", "amount", "退款金额", "退还金额", "金额"),
        ("refund_cents", "amount_cents"),
    )
    rf_status = _pick_str(obj, ("refund_status", "refundStatus", "status", "退款状态", "状态")) or "退款记录"
    reason = _pick_str(obj, ("refund_reason", "reason", "note", "退款原因", "原因", "备注"))
    rf_time = _normalize_timestamp(
        cs,
        _pick_field(obj, ("refund_time", "refundTime", "updated_at", "created_at", "time", "退款时间", "时间")),
        fallback_iso,
    )
    return {
        "order_id": order_id,
        "sub_order_id": sub_id,
        "refund_id": refund_id,
        "refund_cents": rf_cents,
        "refund_status": rf_status,
        "reason": reason,
        "refund_time": rf_time,
        "source_file": source_name,
    }


def taobao_sync(cs, scope=""):
    """Offline read-only importer for Taobao/Tmall orders & refunds (CSV/XLSX/JSON/JSONL/Reflow)."""
    files = _collect_local_files(cs, scope, _ORDER_EXTS, "taobao")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    dedup_orders: dict[tuple[str, str], dict] = {}
    refunds: list[dict] = []
    duplicates_skipped = 0

    for fpath in files:
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        suf = fpath.suffix.lower()
        if suf == ".xlsx":
            raw_objs = _read_xlsx_dicts(cs, fpath, _TAOBAO_HINTS)
            extra_refunds = []
        elif suf == ".csv":
            raw_objs = _read_csv_dicts(cs, fpath, _TAOBAO_HINTS)
            extra_refunds = []
        elif suf == ".txt":
            raw_objs = _parse_kv_text_records(_read_text_safe(cs, fpath))
            extra_refunds = []
        else:
            payload = _read_json_payload(cs, fpath)
            raw_objs, extra_refunds, _, _ = _extract_envelope_lists(payload)

        for rf in extra_refunds:
            if not _row_matches_platform(rf, "taobao"):
                continue
            refunds.append(_normalize_taobao_refund(rf, mtime_iso, fpath.name, cs))

        for obj in raw_objs:
            if not isinstance(obj, dict) or not _row_matches_platform(obj, "taobao"):
                continue
            exp_orders, exp_refunds = _expand_taobao_order_obj(obj, mtime_iso, fpath.name, cs)
            refunds.extend(exp_refunds)
            for item in exp_orders:
                key = (item["order_id"], item["sub_order_id"])
                if key in dedup_orders:
                    duplicates_skipped += 1
                    existing = dedup_orders[key]
                    # Non-destructively enrich missing fields on duplicate row
                    for fld in ("shop", "title", "spec", "status", "tracking_number", "carrier"):
                        if not existing.get(fld) and item.get(fld):
                            existing[fld] = item[fld]
                    if existing.get("actual_paid_cents") is None and item.get("actual_paid_cents") is not None:
                        existing["actual_paid_cents"] = item["actual_paid_cents"]
                    continue
                if len(dedup_orders) >= MAX_RECORDS_PER_CONNECTOR:
                    continue
                item["linked_refunds"] = []
                dedup_orders[key] = item

    # Link refunds to parent (order_id, sub_order_id) or parent order_id without overwriting original order
    orders_by_parent: dict[str, list[dict]] = defaultdict(list)
    for item in dedup_orders.values():
        orders_by_parent[item["order_id"]].append(item)

    linked_refund_count = 0
    orphan_refunds: list[dict] = []
    seen_refund_sigs: set[tuple] = set()

    for rf in refunds:
        sig = (
            rf.get("order_id", ""),
            rf.get("sub_order_id", ""),
            rf.get("refund_id", ""),
            rf.get("refund_cents"),
            rf.get("refund_status", ""),
        )
        if sig in seen_refund_sigs:
            continue
        seen_refund_sigs.add(sig)

        oid = rf.get("order_id", "")
        sid = rf.get("sub_order_id", "")
        exact = dedup_orders.get((oid, sid)) if oid else None
        if exact is not None:
            exact["linked_refunds"].append(rf)
            linked_refund_count += 1
        elif oid and oid in orders_by_parent:
            # Attach to first sub-order (or all if single) while keeping parent linkage explicit
            targets = orders_by_parent[oid]
            targets[0]["linked_refunds"].append(rf)
            linked_refund_count += 1
        elif rf.get("refund_cents") is not None or rf.get("refund_id"):
            orphan_refunds.append(rf)

    if not dedup_orders and not orphan_refunds:
        raise cs.Failure("empty")

    total_paid_cents = sum(
        o["actual_paid_cents"] for o in dedup_orders.values() if o.get("actual_paid_cents") is not None
    )
    total_refund_cents = 0
    for o in dedup_orders.values():
        for rf in o["linked_refunds"]:
            if rf.get("refund_cents") is not None:
                total_refund_cents += rf["refund_cents"]
    for rf in orphan_refunds:
        if rf.get("refund_cents") is not None:
            total_refund_cents += rf["refund_cents"]

    order_rows: list[tuple] = []
    sorted_items = sorted(dedup_orders.values(), key=lambda x: x["order_time"], reverse=True)
    for item in sorted_items:
        masked_oid = _mask_order_id(cs, item["order_id"])
        masked_sid = _display_sub_id(cs, item["sub_order_id"]) if item["sub_order_id"] else ""
        dedup_hash = _stable_hash(f"taobao|{item['order_id']}|{item['sub_order_id']}", 16)

        lines = [
            f"脱敏订单号：{masked_oid}" + (f"（子单：{masked_sid}）" if masked_sid else ""),
        ]
        if item["shop"]:
            lines.append(f"店铺：{item['shop']}")
        if item["title"]:
            lines.append(f"商品：{item['title']}")
        if item["spec"]:
            lines.append(f"规格：{item['spec']}")
        lines.append(f"数量：{item['quantity']}")
        if item["actual_paid_cents"] is not None:
            lines.append(f"实付：{_format_cents(item['actual_paid_cents'])}")
        if item["status"]:
            lines.append(f"状态：{item['status']}")
        if item["tracking_number"]:
            track_line = f"物流单号：{item['tracking_number']}"
            if item["carrier"]:
                track_line += f"（{item['carrier']}）"
            lines.append(track_line)
        lines.append(f"下单时间：{item['order_time']}")

        if item["linked_refunds"]:
            lines.append("关联退款记录（保留原订单明细）：")
            for rf in item["linked_refunds"]:
                rf_parts = [rf.get("refund_status") or "退款"]
                if rf.get("refund_cents") is not None:
                    rf_parts.append(f"退款金额 {_format_cents(rf['refund_cents'])}")
                if rf.get("refund_id"):
                    rf_parts.append(f"单号 {_mask_order_id(cs, rf['refund_id'])}")
                if rf.get("reason"):
                    rf_parts.append(f"原因：{rf['reason']}")
                if rf.get("refund_time"):
                    rf_parts.append(f"时间：{rf['refund_time']}")
                lines.append("  - " + " · ".join(rf_parts))

        headline = item["title"] or masked_oid
        if item["shop"]:
            display_title = f"淘宝 · {item['shop']} · {headline}"
        else:
            display_title = f"淘宝 · {headline}"

        order_rows.append(
            cs.entry(
                f"taobao:order:{dedup_hash}",
                item["order_time"],
                display_title,
                "\n".join(lines),
                mine=1,
            )
        )

    for rf in orphan_refunds:
        masked_oid = _mask_order_id(cs, rf.get("order_id") or rf.get("refund_id") or "unknown")
        rkey = _stable_hash(f"taobao_rf|{rf.get('order_id')}|{rf.get('refund_id')}|{rf.get('refund_cents')}", 16)
        lines = [
            f"脱敏关联订单号：{masked_oid}",
            f"退款状态：{rf.get('refund_status') or '退款记录'}",
        ]
        if rf.get("refund_cents") is not None:
            lines.append(f"退款金额：{_format_cents(rf['refund_cents'])}")
        if rf.get("reason"):
            lines.append(f"退款原因：{rf['reason']}")
        lines.append(f"退款时间：{rf['refund_time']}")
        order_rows.append(
            cs.entry(
                f"taobao:refund:{rkey}",
                rf["refund_time"],
                f"淘宝退款 · {masked_oid}",
                "\n".join(lines),
                mine=1,
            )
        )

    net_cents = total_paid_cents - total_refund_cents
    summary_lines = [
        "模式：纯本地离线导入（零登录、零抓取、零封号风险，兼容 CSV/XLSX/JSON/Reflow）",
        f"扫描文件数：{len(files)} 个",
        f"唯一订单/子单数：{len(dedup_orders)} 条" + (f"（按主/子单去重跳过 {duplicates_skipped} 条）" if duplicates_skipped else ""),
        f"实付累计：{_format_cents(total_paid_cents)}",
        f"关联退款：{linked_refund_count} 笔（独立退款 {len(orphan_refunds)} 笔），退款累计：{_format_cents(total_refund_cents)}",
        f"扣除退款净消费：{_format_cents(net_cents)}",
        "隐私保护：展示文本中的订单号均已脱敏（123****5678），去重键基于本地摘要保持稳定。",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry(
        "taobao:summary",
        now_iso,
        f"淘宝 / 天猫订单 · 本地汇总（{len(dedup_orders)} 条）",
        "\n".join(summary_lines),
        mine=1,
    )
    return [summary] + order_rows


# ---------------------------------------------------------------------------
# 2. JD Orders, Split Packages, Invoices & Warranty Adapter (jd-orders)
# ---------------------------------------------------------------------------

_JD_HINTS = (
    "订单号",
    "父订单号",
    "父订单编号",
    "子订单号",
    "商品名称",
    "商品数量",
    "sku",
    "实付金额",
    "订单金额",
    "下单时间",
    "付款时间",
    "快递单号",
    "发票号",
    "发票入口",
    "售后入口",
    "保修",
    "order_id",
    "parent_order_id",
    "invoice_no",
)


def _normalize_jd_invoice(obj: dict) -> dict:
    return {
        "order_id": _pick_str(obj, ("order_id", "orderId", "parent_order_id", "订单号", "父订单号", "父订单编号")),
        "sub_order_id": _pick_str(obj, ("sub_order_id", "subOrderId", "package_id", "子订单号", "包裹号")),
        "sku_id": _pick_str(obj, ("sku_id", "skuId", "sku", "商品编号", "SKU编号")),
        "invoice_no": _pick_str(obj, ("invoice_no", "invoiceNo", "invoice_number", "电子发票号", "发票号码", "发票号")),
        "invoice_code": _pick_str(obj, ("invoice_code", "invoiceCode", "发票代码")),
        "invoice_url": _sanitize_ref_url(
            _pick_str(obj, ("invoice_url", "invoiceUrl", "pdf_url", "发票入口", "发票链接", "电子发票链接"))
        ),
        "invoice_title": _pick_str(obj, ("invoice_title", "invoiceTitle", "发票抬头")),
    }


def _normalize_jd_warranty(obj: dict) -> dict:
    return {
        "order_id": _pick_str(obj, ("order_id", "orderId", "parent_order_id", "订单号", "父订单号", "父订单编号")),
        "sku_id": _pick_str(obj, ("sku_id", "skuId", "sku", "商品编号", "SKU编号")),
        "warranty_period": _pick_str(obj, ("warranty_period", "warrantyPeriod", "warranty", "保修期", "质保期")),
        "warranty_until": _pick_str(obj, ("warranty_until", "warrantyUntil", "warranty_expire", "质保到期", "保修截止")),
        "warranty_url": _sanitize_ref_url(
            _pick_str(obj, ("warranty_url", "warrantyUrl", "after_sale_url", "售后入口", "保修链接", "售后链接", "质保入口"))
        ),
        "service_note": _pick_str(obj, ("service_note", "note", "保修说明", "延保服务")),
    }


def _normalize_jd_refund(obj: dict, fallback_iso: str, cs) -> dict:
    return {
        "order_id": _pick_str(obj, ("order_id", "orderId", "parent_order_id", "订单号", "父订单号", "父订单编号", "原订单号")),
        "sub_order_id": _pick_str(obj, ("sub_order_id", "subOrderId", "package_id", "子订单号", "包裹号")),
        "sku_id": _pick_str(obj, ("sku_id", "skuId", "sku", "商品编号", "SKU编号")),
        "refund_id": _pick_str(obj, ("refund_id", "refundId", "after_sale_id", "退款单号", "售后单号")),
        "refund_cents": _pick_money_cents(
            obj,
            ("refund_amount", "refundAmount", "amount", "退款金额", "退还金额"),
            ("refund_cents", "amount_cents"),
        ),
        "refund_status": _pick_str(obj, ("refund_status", "refundStatus", "status", "退款状态", "售后状态")) or "退款记录",
        "reason": _pick_str(obj, ("refund_reason", "reason", "退款原因", "原因")),
        "refund_time": _normalize_timestamp(
            cs, _pick_field(obj, ("refund_time", "refundTime", "time", "退款时间")), fallback_iso
        ),
    }


def _expand_jd_order_obj(obj: dict, fallback_iso: str, source_name: str, cs):
    skus_out: list[dict] = []
    refunds_out: list[dict] = []
    invoices_out: list[dict] = []
    warranties_out: list[dict] = []

    if _is_refund_row(obj):
        refunds_out.append(_normalize_jd_refund(obj, fallback_iso, cs))
        return skus_out, refunds_out, invoices_out, warranties_out

    rtype = _pick_str(obj, ("record_type", "recordType", "type", "记录类型", "类型")).lower()
    if rtype in ("invoice", "发票", "电子发票"):
        invoices_out.append(_normalize_jd_invoice(obj))
        return skus_out, refunds_out, invoices_out, warranties_out
    if rtype in ("warranty", "保修", "质保"):
        warranties_out.append(_normalize_jd_warranty(obj))
        return skus_out, refunds_out, invoices_out, warranties_out

    parent_id = _pick_str(obj, ("parent_order_id", "parentOrderId", "parentId", "父订单号", "父订单编号", "主订单号"))
    order_id = _pick_str(obj, ("order_id", "orderId", "id", "订单号", "订单编号"))
    sub_id = _pick_str(obj, ("sub_order_id", "subOrderId", "package_id", "packageId", "子订单号", "子包裹号", "包裹号"))

    if not parent_id:
        parent_id = order_id
    elif not sub_id and order_id and order_id != parent_id:
        sub_id = order_id

    order_time = _normalize_timestamp(
        cs,
        _pick_field(obj, ("order_time", "orderTime", "created_at", "createTime", "pay_time", "payTime", "下单时间", "付款时间", "提交时间", "时间")),
        fallback_iso,
    )
    shop = _pick_str(obj, ("shop", "shop_name", "shopName", "vendor", "店铺名称", "店铺", "商家"))
    status = _pick_str(obj, ("status", "order_status", "orderStatus", "订单状态", "状态"))
    tracking = _pick_str(obj, ("tracking_number", "trackingNumber", "waybill", "logistics_no", "快递单号", "物流单号", "运单号"))
    carrier = _pick_str(obj, ("carrier", "express", "物流公司", "快递公司", "承运商"))

    # Order-level invoice & warranty info
    base_inv = _normalize_jd_invoice(obj)
    if isinstance(obj.get("invoice"), dict):
        nested_inv = _normalize_jd_invoice(obj["invoice"])
        for k, v in nested_inv.items():
            if v and not base_inv.get(k):
                base_inv[k] = v
    base_war = _normalize_jd_warranty(obj)
    if isinstance(obj.get("warranty"), dict):
        nested_war = _normalize_jd_warranty(obj["warranty"])
        for k, v in nested_war.items():
            if v and not base_war.get(k):
                base_war[k] = v

    if isinstance(obj.get("refunds"), list):
        for rf in obj["refunds"]:
            if isinstance(rf, dict):
                m = dict(rf)
                m.setdefault("order_id", parent_id)
                refunds_out.append(_normalize_jd_refund(m, order_time, cs))

    parent_paid_cents = _pick_money_cents(
        obj,
        ("actual_paid", "actualPaid", "paid_amount", "payAmount", "total_price", "实付金额", "实付款", "订单金额", "应付总额", "订单总额"),
        ("actual_paid_cents", "paid_cents"),
    )

    def make_sku_record(
        src: dict,
        pkg_id: str,
        pkg_track: str,
        pkg_carrier: str,
        pkg_status: str,
        idx_fallback: int,
        siblings_count: int,
        pkg_paid_cents: int | None,
    ) -> dict | None:
        sku_id = _pick_str(src, ("sku_id", "skuId", "sku", "wareId", "商品编号", "SKU编号"))
        sku_name = _pick_str(src, ("sku_name", "skuName", "title", "name", "product", "商品名称", "商品标题", "SKU名称"))
        spec = _pick_str(src, ("spec", "attrs", "color_size", "规格", "型号"))
        qty = _parse_int(_pick_field(src, ("quantity", "qty", "num", "count", "商品数量", "数量")), 1) or 1
        paid = _pick_money_cents(
            src,
            ("actual_paid", "actualPaid", "paid_amount", "payAmount", "price", "amount", "实付金额", "实付款", "订单金额", "单价", "金额"),
            ("actual_paid_cents", "paid_cents"),
        )
        if paid is None and siblings_count == 1:
            paid = pkg_paid_cents if pkg_paid_cents is not None else parent_paid_cents
        if not sku_name and not sku_id and not parent_id:
            return None

        eff_parent = parent_id or f"jd_{_stable_hash(f'{source_name}:{sku_name}:{idx_fallback}', 12)}"
        item_inv = _normalize_jd_invoice(src)
        if isinstance(src.get("invoice"), dict):
            n_inv = _normalize_jd_invoice(src["invoice"])
            for k, v in n_inv.items():
                if v and not item_inv.get(k):
                    item_inv[k] = v
        for k in ("invoice_no", "invoice_code", "invoice_url", "invoice_title"):
            if not item_inv.get(k) and base_inv.get(k):
                item_inv[k] = base_inv[k]

        item_war = _normalize_jd_warranty(src)
        if isinstance(src.get("warranty"), dict):
            n_war = _normalize_jd_warranty(src["warranty"])
            for k, v in n_war.items():
                if v and not item_war.get(k):
                    item_war[k] = v
        for k in ("warranty_period", "warranty_until", "warranty_url", "service_note"):
            if not item_war.get(k) and base_war.get(k):
                item_war[k] = base_war[k]

        rf_cents = _pick_money_cents(src, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
        rf_status = _pick_str(src, ("refund_status", "refundStatus", "退款状态"))
        if rf_cents is not None or rf_status:
            refunds_out.append(
                {
                    "order_id": eff_parent,
                    "sub_order_id": pkg_id,
                    "sku_id": sku_id,
                    "refund_id": _pick_str(src, ("refund_id", "refundId", "退款单号", "售后单号")),
                    "refund_cents": rf_cents,
                    "refund_status": rf_status or "已申请退款",
                    "reason": _pick_str(src, ("refund_reason", "reason", "退款原因")),
                    "refund_time": _normalize_timestamp(
                        cs, _pick_field(src, ("refund_time", "refundTime", "退款时间")), order_time
                    ),
                }
            )

        return {
            "parent_order_id": eff_parent,
            "package_id": pkg_id,
            "is_split": bool(pkg_id and pkg_id != eff_parent),
            "sku_id": sku_id,
            "sku_name": sku_name,
            "spec": spec,
            "quantity": qty,
            "actual_paid_cents": paid,
            "shop": _pick_str(src, ("shop", "shop_name", "店铺名称")) or shop,
            "status": _pick_str(src, ("status", "订单状态", "状态")) or pkg_status or status,
            "tracking_number": _pick_str(src, ("tracking_number", "trackingNumber", "快递单号", "物流单号", "运单号")) or pkg_track or tracking,
            "carrier": _pick_str(src, ("carrier", "物流公司", "承运商")) or pkg_carrier or carrier,
            "order_time": order_time,
            "invoice_no": item_inv.get("invoice_no", ""),
            "invoice_code": item_inv.get("invoice_code", ""),
            "invoice_url": item_inv.get("invoice_url", ""),
            "invoice_title": item_inv.get("invoice_title", ""),
            "warranty_period": item_war.get("warranty_period", ""),
            "warranty_until": item_war.get("warranty_until", ""),
            "warranty_url": item_war.get("warranty_url", ""),
            "service_note": item_war.get("service_note", ""),
        }

    # Case A: Split packages (packages / split_packages / sub_orders)
    pkg_list = None
    for pk in ("packages", "split_packages", "splitPackages", "sub_orders", "subOrders"):
        if isinstance(obj.get(pk), list) and obj[pk]:
            pkg_list = obj[pk]
            break

    if pkg_list:
        for p_idx, pkg in enumerate(pkg_list):
            if not isinstance(pkg, dict):
                continue
            pkg_id = _pick_str(
                pkg, ("package_id", "packageId", "sub_order_id", "subOrderId", "order_id", "orderId", "子订单号", "包裹号")
            ) or f"pkg_{p_idx + 1}"
            pkg_track = _pick_str(pkg, ("tracking_number", "trackingNumber", "waybill", "快递单号", "物流单号", "运单号")) or tracking
            pkg_carrier = _pick_str(pkg, ("carrier", "express", "物流公司", "承运商")) or carrier
            pkg_status = _pick_str(pkg, ("status", "订单状态", "包裹状态")) or status
            pkg_paid = _pick_money_cents(
                pkg, ("actual_paid", "actualPaid", "paid_amount", "实付金额"), ("actual_paid_cents", "paid_cents")
            )

            pkg_items = None
            for ik in ("items", "skus", "products", "goods"):
                if isinstance(pkg.get(ik), list) and pkg[ik]:
                    pkg_items = pkg[ik]
                    break
            if pkg_items:
                for i_idx, it in enumerate(pkg_items):
                    if isinstance(it, dict):
                        rec = make_sku_record(it, pkg_id, pkg_track, pkg_carrier, pkg_status, i_idx, len(pkg_items), pkg_paid)
                        if rec:
                            rec["is_split"] = True
                            skus_out.append(rec)
            else:
                rec = make_sku_record(pkg, pkg_id, pkg_track, pkg_carrier, pkg_status, p_idx, len(pkg_list), pkg_paid)
                if rec:
                    rec["is_split"] = True
                    skus_out.append(rec)
        return skus_out, refunds_out, invoices_out, warranties_out

    # Case B: Nested items/skus directly under order
    items_list = None
    for ik in ("items", "skus", "products", "goods"):
        if isinstance(obj.get(ik), list) and obj[ik]:
            items_list = obj[ik]
            break

    if items_list:
        for i_idx, it in enumerate(items_list):
            if isinstance(it, dict):
                rec = make_sku_record(it, sub_id, tracking, carrier, status, i_idx, len(items_list), parent_paid_cents)
                if rec:
                    skus_out.append(rec)
        return skus_out, refunds_out, invoices_out, warranties_out

    # Case C: Flat CSV/XLSX/JSON row
    rec = make_sku_record(obj, sub_id, tracking, carrier, status, 0, 1, parent_paid_cents)
    if rec:
        skus_out.append(rec)
    return skus_out, refunds_out, invoices_out, warranties_out


def jd_orders_sync(cs, scope=""):
    """Offline read-only importer for JD orders, split packages, refunds, invoices & warranty links."""
    files = _collect_local_files(cs, scope, _ORDER_EXTS, "jd-orders")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    dedup_skus: dict[tuple[str, str, str], dict] = {}
    refunds: list[dict] = []
    invoices: list[dict] = []
    warranties: list[dict] = []
    duplicates_skipped = 0

    for fpath in files:
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        suf = fpath.suffix.lower()
        if suf == ".xlsx":
            raw_objs = _read_xlsx_dicts(cs, fpath, _JD_HINTS)
            ext_rf, ext_inv, ext_war = [], [], []
        elif suf == ".csv":
            raw_objs = _read_csv_dicts(cs, fpath, _JD_HINTS)
            ext_rf, ext_inv, ext_war = [], [], []
        elif suf == ".txt":
            raw_objs = _parse_kv_text_records(_read_text_safe(cs, fpath))
            ext_rf, ext_inv, ext_war = [], [], []
        else:
            payload = _read_json_payload(cs, fpath)
            raw_objs, ext_rf, ext_inv, ext_war = _extract_envelope_lists(payload)

        for rf in ext_rf:
            if not _row_matches_platform(rf, "jd-orders"):
                continue
            refunds.append(_normalize_jd_refund(rf, mtime_iso, cs))
        for inv in ext_inv:
            if not _row_matches_platform(inv, "jd-orders"):
                continue
            invoices.append(_normalize_jd_invoice(inv))
        for war in ext_war:
            if not _row_matches_platform(war, "jd-orders"):
                continue
            warranties.append(_normalize_jd_warranty(war))

        for obj in raw_objs:
            if not isinstance(obj, dict) or not _row_matches_platform(obj, "jd-orders"):
                continue
            exp_skus, exp_rf, exp_inv, exp_war = _expand_jd_order_obj(obj, mtime_iso, fpath.name, cs)
            refunds.extend(exp_rf)
            invoices.extend(exp_inv)
            warranties.extend(exp_war)

            for item in exp_skus:
                sku_token = item["sku_id"] or _stable_hash(item["sku_name"], 12)
                key = (item["parent_order_id"], item["package_id"], sku_token)
                if key in dedup_skus:
                    duplicates_skipped += 1
                    existing = dedup_skus[key]
                    for fld in (
                        "sku_name",
                        "spec",
                        "shop",
                        "status",
                        "tracking_number",
                        "carrier",
                        "invoice_no",
                        "invoice_code",
                        "invoice_url",
                        "invoice_title",
                        "warranty_period",
                        "warranty_until",
                        "warranty_url",
                        "service_note",
                    ):
                        if not existing.get(fld) and item.get(fld):
                            existing[fld] = item[fld]
                    if existing.get("actual_paid_cents") is None and item.get("actual_paid_cents") is not None:
                        existing["actual_paid_cents"] = item["actual_paid_cents"]
                    continue
                if len(dedup_skus) >= MAX_RECORDS_PER_CONNECTOR:
                    continue
                item["linked_refunds"] = []
                dedup_skus[key] = item

    if not dedup_skus:
        raise cs.Failure("empty")

    # Detect split parent orders (multiple distinct child packages under one parent)
    parent_packages: dict[str, set[str]] = defaultdict(set)
    for item in dedup_skus.values():
        if item["package_id"]:
            parent_packages[item["parent_order_id"]].add(item["package_id"])
    for item in dedup_skus.values():
        if len(parent_packages.get(item["parent_order_id"], set())) >= 2:
            item["is_split"] = True

    def match_skus(oid: str, sub_id: str, sku_id: str) -> list[dict]:
        matched = []
        for item in dedup_skus.values():
            order_ok = (not oid) or (item["parent_order_id"] == oid) or (item["package_id"] == oid)
            if not order_ok:
                continue
            if sub_id and item["package_id"] and item["package_id"] != sub_id:
                continue
            if sku_id and item["sku_id"] and item["sku_id"] != sku_id:
                continue
            if sku_id and not item["sku_id"]:
                continue
            matched.append(item)
        return matched

    # Map top-level invoices onto matching SKUs
    for inv in invoices:
        if not inv.get("invoice_no") and not inv.get("invoice_url"):
            continue
        targets = match_skus(inv.get("order_id", ""), inv.get("sub_order_id", ""), inv.get("sku_id", ""))
        for t in targets:
            for fld in ("invoice_no", "invoice_code", "invoice_url", "invoice_title"):
                if inv.get(fld) and not t.get(fld):
                    t[fld] = inv[fld]

    # Map top-level warranties onto matching SKUs
    for war in warranties:
        if not any(war.get(k) for k in ("warranty_period", "warranty_until", "warranty_url", "service_note")):
            continue
        targets = match_skus(war.get("order_id", ""), "", war.get("sku_id", ""))
        for t in targets:
            for fld in ("warranty_period", "warranty_until", "warranty_url", "service_note"):
                if war.get(fld) and not t.get(fld):
                    t[fld] = war[fld]

    # Map refunds onto matching SKUs without overwriting originals
    seen_rf: set[tuple] = set()
    linked_rf_count = 0
    total_refund_cents = 0
    for rf in refunds:
        sig = (
            rf.get("order_id", ""),
            rf.get("sub_order_id", ""),
            rf.get("sku_id", ""),
            rf.get("refund_id", ""),
            rf.get("refund_cents"),
        )
        if sig in seen_rf:
            continue
        seen_rf.add(sig)
        targets = match_skus(rf.get("order_id", ""), rf.get("sub_order_id", ""), rf.get("sku_id", ""))
        if targets:
            targets[0]["linked_refunds"].append(rf)
            linked_rf_count += 1
            if rf.get("refund_cents") is not None:
                total_refund_cents += rf["refund_cents"]

    parent_order_ids = {item["parent_order_id"] for item in dedup_skus.values()}
    split_parent_count = sum(1 for pid, pkgs in parent_packages.items() if len(pkgs) >= 2)
    split_pkg_total = sum(len(pkgs) for pkgs in parent_packages.values() if len(pkgs) >= 2)
    invoiced_skus = sum(1 for item in dedup_skus.values() if item["invoice_no"] or item["invoice_url"])
    warranty_skus = sum(
        1 for item in dedup_skus.values() if item["warranty_period"] or item["warranty_until"] or item["warranty_url"]
    )
    total_paid_cents = sum(
        item["actual_paid_cents"] for item in dedup_skus.values() if item.get("actual_paid_cents") is not None
    )

    sku_rows: list[tuple] = []
    sorted_skus = sorted(dedup_skus.values(), key=lambda x: x["order_time"], reverse=True)
    for item in sorted_skus:
        masked_parent = _mask_order_id(cs, item["parent_order_id"])
        masked_pkg = _display_sub_id(cs, item["package_id"]) if item["package_id"] else ""
        dedup_hash = _stable_hash(
            f"jd|{item['parent_order_id']}|{item['package_id']}|{item['sku_id'] or item['sku_name']}", 16
        )

        lines = []
        if item["is_split"] and masked_pkg and item["package_id"] != item["parent_order_id"]:
            lines.append(f"拆单父单号：{masked_parent} · 子包裹号：{masked_pkg}")
        else:
            lines.append(f"脱敏订单号：{masked_parent}")
        if item["shop"]:
            lines.append(f"店铺：{item['shop']}")
        if item["sku_name"]:
            lines.append(f"商品：{item['sku_name']}")
        if item["sku_id"]:
            lines.append(f"SKU编号：{item['sku_id']}")
        if item["spec"]:
            lines.append(f"规格：{item['spec']}")
        lines.append(f"数量：{item['quantity']}")
        if item["actual_paid_cents"] is not None:
            lines.append(f"实付：{_format_cents(item['actual_paid_cents'])}")
        if item["status"]:
            lines.append(f"状态：{item['status']}")
        if item["tracking_number"]:
            tline = f"物流单号：{item['tracking_number']}"
            if item["carrier"]:
                tline += f"（{item['carrier']}）"
            lines.append(tline)
        lines.append(f"下单时间：{item['order_time']}")

        # Electronic invoice & warranty section for fast warranty lookup
        if item["invoice_no"] or item["invoice_url"]:
            inv_parts = []
            if item["invoice_no"]:
                inv_parts.append(f"电子发票号：{item['invoice_no']}")
            if item["invoice_code"]:
                inv_parts.append(f"代码：{item['invoice_code']}")
            if item["invoice_title"]:
                inv_parts.append(f"抬头：{item['invoice_title']}")
            if inv_parts:
                lines.append(" · ".join(inv_parts))
            if item["invoice_url"]:
                lines.append(f"发票链接：{item['invoice_url']}")

        if item["warranty_period"] or item["warranty_until"] or item["warranty_url"] or item["service_note"]:
            w_parts = []
            if item["warranty_period"]:
                w_parts.append(f"保修期：{item['warranty_period']}")
            if item["warranty_until"]:
                w_parts.append(f"质保至：{item['warranty_until']}")
            if item["service_note"]:
                w_parts.append(item["service_note"])
            if w_parts:
                lines.append("保修信息：" + " · ".join(w_parts))
            if item["warranty_url"]:
                lines.append(f"保修链接：{item['warranty_url']}")

        if item["linked_refunds"]:
            lines.append("关联退款记录：")
            for rf in item["linked_refunds"]:
                r_parts = [rf.get("refund_status") or "退款"]
                if rf.get("refund_cents") is not None:
                    r_parts.append(f"退款金额 {_format_cents(rf['refund_cents'])}")
                if rf.get("refund_id"):
                    r_parts.append(f"售后单 {_mask_order_id(cs, rf['refund_id'])}")
                if rf.get("reason"):
                    r_parts.append(f"原因：{rf['reason']}")
                lines.append("  - " + " · ".join(r_parts))

        title_head = item["sku_name"] or item["sku_id"] or masked_parent
        pkg_tag = " [拆单包裹]" if item["is_split"] else ""
        sku_rows.append(
            cs.entry(
                f"jd-orders:sku:{dedup_hash}",
                item["order_time"],
                f"京东订单{pkg_tag} · {title_head}",
                "\n".join(lines),
                mine=1,
            )
        )

    summary_lines = [
        "模式：纯本地离线导入（零登录、零抓取、零封号风险，兼容 CSV/XLSX/jd_order_exporter/Reflow）",
        f"扫描文件数：{len(files)} 个",
        f"父订单数：{len(parent_order_ids)} 笔 · 唯一 SKU 条目：{len(dedup_skus)} 条"
        + (f"（去重跳过 {duplicates_skipped} 条）" if duplicates_skipped else ""),
        f"拆单包裹：{split_parent_count} 笔父单拆分为 {split_pkg_total} 个子包裹",
        f"发票与保修映射：含电子发票 {invoiced_skus} 条 · 含保修信息 {warranty_skus} 条",
        f"实付累计：{_format_cents(total_paid_cents)} · 关联退款 {linked_rf_count} 笔（{_format_cents(total_refund_cents)}）",
        "隐私保护：父/子订单号已脱敏（123****5678），电子发票与保修链接仅保留清洗后的可点击参考地址。",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry(
        "jd-orders:summary",
        now_iso,
        f"京东订单与保修 · 本地汇总（{len(dedup_skus)} 条 SKU）",
        "\n".join(summary_lines),
        mine=1,
    )
    return [summary] + sku_rows


# ---------------------------------------------------------------------------
# 3. Pinduoduo Offline Group-Buy Order & Conflict-Aware Adapter (pinduoduo)
# ---------------------------------------------------------------------------

_PDD_HINTS = (
    "订单号",
    "订单编号",
    "拼单状态",
    "商品名称",
    "商品标题",
    "实付金额",
    "实付款",
    "商家实收",
    "订单状态",
    "退款金额",
    "order_id",
    "group_buy_status",
    "actual_paid",
)

CONFLICT_FLAG_ZH = "待核对（金额冲突）"


def _normalize_pdd_refund(obj: dict, fallback_iso: str, cs) -> dict:
    return {
        "order_id": _pick_str(obj, ("order_id", "orderId", "order_sn", "orderSn", "订单号", "订单编号", "原订单号")),
        "sub_order_id": _pick_str(obj, ("sub_order_id", "subOrderId", "子订单号")),
        "refund_id": _pick_str(obj, ("refund_id", "refundId", "after_sale_id", "退款单号", "售后单号")),
        "refund_cents": _pick_money_cents(
            obj,
            ("refund_amount", "refundAmount", "amount", "退款金额", "退还金额"),
            ("refund_cents", "amount_cents"),
        ),
        "refund_status": _pick_str(obj, ("refund_status", "refundStatus", "status", "退款状态", "售后状态")) or "退款记录",
        "reason": _pick_str(obj, ("refund_reason", "reason", "退款原因", "原因")),
        "refund_time": _normalize_timestamp(
            cs, _pick_field(obj, ("refund_time", "refundTime", "time", "退款时间")), fallback_iso
        ),
    }


def _expand_pdd_order_obj(obj: dict, fallback_iso: str, source_name: str, cs):
    orders_out: list[dict] = []
    refunds_out: list[dict] = []

    if _is_refund_row(obj):
        refunds_out.append(_normalize_pdd_refund(obj, fallback_iso, cs))
        return orders_out, refunds_out

    order_id = _pick_str(obj, ("order_id", "orderId", "order_sn", "orderSn", "订单号", "订单编号"))
    sub_id = _pick_str(obj, ("sub_order_id", "subOrderId", "子订单号"))
    shop = _pick_str(obj, ("shop", "shop_name", "shopName", "mall_name", "mallName", "店铺名称", "商家名称", "店铺", "商家"))
    group_status = _pick_str(
        obj,
        ("group_buy_status", "groupBuyStatus", "group_status", "groupStatus", "拼单状态", "拼团状态", "团购状态"),
    )
    group_size = _parse_int(_pick_field(obj, ("group_size", "groupSize", "拼单人数", "几人团")))
    status = _pick_str(obj, ("status", "order_status", "orderStatus", "订单状态", "交易状态", "售后状态"))
    order_time = _normalize_timestamp(
        cs,
        _pick_field(obj, ("order_time", "orderTime", "created_at", "createTime", "pay_time", "下单时间", "拼单时间", "成团时间", "支付时间", "付款时间", "时间")),
        fallback_iso,
    )
    tracking = _pick_str(obj, ("tracking_number", "trackingNumber", "tracking_no", "waybill", "物流单号", "运单号", "快递单号"))
    carrier = _pick_str(obj, ("carrier", "express", "物流公司", "快递公司"))

    if isinstance(obj.get("refunds"), list):
        for rf in obj["refunds"]:
            if isinstance(rf, dict):
                m = dict(rf)
                m.setdefault("order_id", order_id)
                refunds_out.append(_normalize_pdd_refund(m, order_time, cs))

    parent_paid = _pick_money_cents(
        obj,
        ("actual_paid", "actualPaid", "paid_amount", "pay_amount", "payAmount", "real_pay", "实付金额", "实付款", "实收金额", "用户实付", "支付金额", "商品总价"),
        ("actual_paid_cents", "paid_cents", "pay_amount_cents"),
    )

    nested_items = None
    for k in ("items", "goods", "products", "sub_orders", "subOrders"):
        if isinstance(obj.get(k), list) and obj[k]:
            nested_items = obj[k]
            break

    if nested_items:
        for idx, it in enumerate(nested_items):
            if not isinstance(it, dict):
                continue
            item_sub = _pick_str(it, ("sub_order_id", "subOrderId", "id", "子订单号")) or ("" if len(nested_items) == 1 else f"sub_{idx + 1}")
            title = _pick_str(it, ("title", "goods_name", "goodsName", "name", "商品名称", "商品标题"))
            spec = _pick_str(it, ("spec", "sku", "sku_spec", "规格", "商品规格"))
            qty = _parse_int(_pick_field(it, ("quantity", "qty", "num", "count", "数量")), 1) or 1
            paid = _pick_money_cents(
                it,
                ("actual_paid", "actualPaid", "paid_amount", "payAmount", "price", "实付金额", "实付款"),
                ("actual_paid_cents", "paid_cents"),
            )
            if paid is None and len(nested_items) == 1:
                paid = parent_paid
            if not title and not order_id:
                continue
            eff_oid = order_id or f"pdd_{_stable_hash(f'{source_name}:{title}:{idx}', 12)}"
            orders_out.append(
                {
                    "order_id": eff_oid,
                    "sub_order_id": item_sub,
                    "shop": _pick_str(it, ("shop", "shop_name", "mall_name", "店铺名称")) or shop,
                    "title": title,
                    "spec": spec,
                    "quantity": qty,
                    "paid_cents": paid,
                    "group_status": _pick_str(it, ("group_buy_status", "group_status", "拼单状态")) or group_status,
                    "group_size": _parse_int(_pick_field(it, ("group_size", "拼单人数")), group_size),
                    "status": _pick_str(it, ("status", "订单状态")) or status,
                    "tracking_number": _pick_str(it, ("tracking_number", "trackingNo", "物流单号")) or tracking,
                    "carrier": _pick_str(it, ("carrier", "物流公司")) or carrier,
                    "order_time": order_time,
                    "source_file": source_name,
                }
            )
            it_rf_cents = _pick_money_cents(it, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
            it_rf_status = _pick_str(it, ("refund_status", "refundStatus", "退款状态"))
            if it_rf_cents is not None or it_rf_status:
                refunds_out.append(
                    {
                        "order_id": eff_oid,
                        "sub_order_id": item_sub,
                        "refund_id": _pick_str(it, ("refund_id", "refundId", "退款单号", "售后单号")),
                        "refund_cents": it_rf_cents,
                        "refund_status": it_rf_status or "已申请退款",
                        "reason": _pick_str(it, ("refund_reason", "reason", "退款原因")),
                        "refund_time": _normalize_timestamp(
                            cs, _pick_field(it, ("refund_time", "refundTime", "退款时间")), order_time
                        ),
                    }
                )
        parent_rf_cents = _pick_money_cents(obj, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
        parent_rf_status = _pick_str(obj, ("refund_status", "refundStatus", "退款状态"))
        if parent_rf_cents is not None or parent_rf_status:
            refunds_out.append(
                {
                    "order_id": order_id or (orders_out[0]["order_id"] if orders_out else ""),
                    "sub_order_id": sub_id,
                    "refund_id": _pick_str(obj, ("refund_id", "refundId", "退款单号", "售后单号")),
                    "refund_cents": parent_rf_cents,
                    "refund_status": parent_rf_status or "已申请退款",
                    "reason": _pick_str(obj, ("refund_reason", "reason", "退款原因")),
                    "refund_time": _normalize_timestamp(
                        cs, _pick_field(obj, ("refund_time", "refundTime", "退款时间")), order_time
                    ),
                }
            )
        return orders_out, refunds_out

    title = _pick_str(obj, ("title", "goods_name", "goodsName", "name", "product", "商品名称", "商品标题"))
    spec = _pick_str(obj, ("spec", "sku", "sku_spec", "规格", "商品规格"))
    qty = _parse_int(_pick_field(obj, ("quantity", "qty", "num", "count", "数量")), 1) or 1
    if not order_id and not title:
        return orders_out, refunds_out

    eff_oid = order_id or f"pdd_{_stable_hash(f'{source_name}:{title}:{order_time}', 12)}"
    orders_out.append(
        {
            "order_id": eff_oid,
            "sub_order_id": sub_id,
            "shop": shop,
            "title": title,
            "spec": spec,
            "quantity": qty,
            "paid_cents": parent_paid,
            "group_status": group_status,
            "group_size": group_size,
            "status": status,
            "tracking_number": tracking,
            "carrier": carrier,
            "order_time": order_time,
            "source_file": source_name,
        }
    )

    rf_cents = _pick_money_cents(obj, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
    rf_status = _pick_str(obj, ("refund_status", "refundStatus", "退款状态"))
    if rf_cents is not None or rf_status:
        refunds_out.append(
            {
                "order_id": eff_oid,
                "sub_order_id": sub_id,
                "refund_id": _pick_str(obj, ("refund_id", "refundId", "退款单号", "售后单号")),
                "refund_cents": rf_cents,
                "refund_status": rf_status or "已申请退款",
                "reason": _pick_str(obj, ("refund_reason", "reason", "退款原因")),
                "refund_time": _normalize_timestamp(
                    cs, _pick_field(obj, ("refund_time", "refundTime", "退款时间")), order_time
                ),
            }
        )
    return orders_out, refunds_out


def pinduoduo_sync(cs, scope=""):
    """Offline read-only importer for Pinduoduo orders with exact cents & amount-conflict preservation."""
    files = _collect_local_files(cs, scope, _ORDER_EXTS, "pinduoduo")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    merged_orders: dict[tuple[str, str], dict] = {}
    refunds: list[dict] = []
    exact_dups_skipped = 0

    for fpath in files:
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        suf = fpath.suffix.lower()
        if suf == ".xlsx":
            raw_objs = _read_xlsx_dicts(cs, fpath, _PDD_HINTS)
            ext_rf = []
        elif suf == ".csv":
            raw_objs = _read_csv_dicts(cs, fpath, _PDD_HINTS)
            ext_rf = []
        elif suf == ".txt":
            raw_objs = _parse_kv_text_records(_read_text_safe(cs, fpath))
            ext_rf = []
        else:
            payload = _read_json_payload(cs, fpath)
            raw_objs, ext_rf, _, _ = _extract_envelope_lists(payload)

        for rf in ext_rf:
            if not _row_matches_platform(rf, "pinduoduo"):
                continue
            refunds.append(_normalize_pdd_refund(rf, mtime_iso, cs))

        for obj in raw_objs:
            if not isinstance(obj, dict) or not _row_matches_platform(obj, "pinduoduo"):
                continue
            exp_orders, exp_rf = _expand_pdd_order_obj(obj, mtime_iso, fpath.name, cs)
            refunds.extend(exp_rf)
            for item in exp_orders:
                key = (item["order_id"], item["sub_order_id"])
                paid_c = item["paid_cents"]
                if key not in merged_orders:
                    if len(merged_orders) >= MAX_RECORDS_PER_CONNECTOR:
                        continue
                    rec = dict(item)
                    rec["observed_paid_cents"] = [paid_c] if paid_c is not None else []
                    rec["observed_sources"] = [(paid_c, item["source_file"])] if paid_c is not None else []
                    rec["amount_conflict"] = False
                    rec["linked_refunds"] = []
                    merged_orders[key] = rec
                    continue

                existing = merged_orders[key]
                # Enrich blank metadata
                for fld in ("shop", "title", "spec", "group_status", "status", "tracking_number", "carrier"):
                    if not existing.get(fld) and item.get(fld):
                        existing[fld] = item[fld]
                if existing.get("group_size") is None and item.get("group_size") is not None:
                    existing["group_size"] = item["group_size"]

                # Exact cent-level comparison for paid amounts: NEVER silently overwrite on conflict!
                if paid_c is not None:
                    if paid_c not in existing["observed_paid_cents"]:
                        existing["observed_paid_cents"].append(paid_c)
                        existing["observed_sources"].append((paid_c, item["source_file"]))
                        if len(existing["observed_paid_cents"]) > 1:
                            existing["amount_conflict"] = True
                    else:
                        exact_dups_skipped += 1
                else:
                    exact_dups_skipped += 1

    if not merged_orders:
        raise cs.Failure("empty")

    orders_by_parent: dict[str, list[dict]] = defaultdict(list)
    for rec in merged_orders.values():
        orders_by_parent[rec["order_id"]].append(rec)

    seen_rf: set[tuple] = set()
    linked_rf_count = 0
    total_refund_cents = 0
    for rf in refunds:
        sig = (
            rf.get("order_id", ""),
            rf.get("sub_order_id", ""),
            rf.get("refund_id", ""),
            rf.get("refund_cents"),
            rf.get("refund_status", ""),
        )
        if sig in seen_rf:
            continue
        seen_rf.add(sig)
        oid = rf.get("order_id", "")
        sid = rf.get("sub_order_id", "")
        target = merged_orders.get((oid, sid))
        if target is None and oid in orders_by_parent:
            target = orders_by_parent[oid][0]
        if target is not None:
            target["linked_refunds"].append(rf)
            linked_rf_count += 1
            if rf.get("refund_cents") is not None:
                total_refund_cents += rf["refund_cents"]

    confirmed_paid_cents = 0
    conflict_count = 0
    order_rows: list[tuple] = []

    sorted_orders = sorted(merged_orders.values(), key=lambda x: x["order_time"], reverse=True)
    for rec in sorted_orders:
        masked_oid = _mask_order_id(cs, rec["order_id"])
        masked_sid = _display_sub_id(cs, rec["sub_order_id"]) if rec["sub_order_id"] else ""
        dedup_hash = _stable_hash(f"pdd|{rec['order_id']}|{rec['sub_order_id']}", 16)

        observed = rec["observed_paid_cents"]
        is_conflict = rec["amount_conflict"] or len(observed) > 1
        if is_conflict:
            conflict_count += 1
        elif len(observed) == 1:
            confirmed_paid_cents += observed[0]

        lines = [
            f"脱敏订单号：{masked_oid}" + (f"（子单：{masked_sid}）" if masked_sid else ""),
        ]
        if rec["shop"]:
            lines.append(f"店铺：{rec['shop']}")
        if rec["title"]:
            lines.append(f"商品：{rec['title']}")
        if rec["spec"]:
            lines.append(f"规格：{rec['spec']}")
        lines.append(f"数量：{rec['quantity']}")

        if rec["group_status"]:
            g_str = rec["group_status"]
            if rec["group_size"]:
                g_str += f"（{rec['group_size']}人团）"
            lines.append(f"拼单状态：{g_str}")

        if is_conflict:
            vals_str = " / ".join(_format_cents(c) for c in observed)
            detail_parts = [f"{_format_cents(c)}（来源：{src}）" for c, src in rec["observed_sources"]]
            lines.append(f"核对标记：{CONFLICT_FLAG_ZH}")
            lines.append(f"实付金额冲突（已全部保留，未静默覆盖）：{vals_str}")
            lines.append("冲突明细：" + "；".join(detail_parts))
        elif len(observed) == 1:
            lines.append(f"实付：{_format_cents(observed[0])}")

        if rec["status"]:
            lines.append(f"订单状态：{rec['status']}")
        if rec["tracking_number"]:
            tline = f"物流单号：{rec['tracking_number']}"
            if rec["carrier"]:
                tline += f"（{rec['carrier']}）"
            lines.append(tline)
        lines.append(f"下单时间：{rec['order_time']}")

        if rec["linked_refunds"]:
            lines.append("关联退款记录：")
            for rf in rec["linked_refunds"]:
                parts = [rf.get("refund_status") or "退款"]
                if rf.get("refund_cents") is not None:
                    parts.append(f"退款金额 {_format_cents(rf['refund_cents'])}")
                if rf.get("refund_id"):
                    parts.append(f"单号 {_mask_order_id(cs, rf['refund_id'])}")
                if rf.get("reason"):
                    parts.append(f"原因：{rf['reason']}")
                lines.append("  - " + " · ".join(parts))

        title_base = rec["title"] or masked_oid
        prefix = f"拼多多 [{CONFLICT_FLAG_ZH}]" if is_conflict else "拼多多"
        order_rows.append(
            cs.entry(
                f"pinduoduo:order:{dedup_hash}",
                rec["order_time"],
                f"{prefix} · {title_base}",
                "\n".join(lines),
                mine=1,
            )
        )

    summary_lines = [
        "模式：纯本地离线导入（零登录、零抓取、零封号风险，精确到分校验金额）",
        f"扫描文件数：{len(files)} 个",
        f"唯一订单数：{len(merged_orders)} 笔" + (f"（一致重复跳过 {exact_dups_skipped} 条）" if exact_dups_skipped else ""),
        f"已确认无冲突实付累计：{_format_cents(confirmed_paid_cents)}",
        f"金额冲突待核对订单：{conflict_count} 笔"
        + (f"（已保留全部冲突金额并标记「{CONFLICT_FLAG_ZH}」，未计入无冲突累计）" if conflict_count else "（全部金额一致）"),
        f"关联退款：{linked_rf_count} 笔（退款累计：{_format_cents(total_refund_cents)}）",
        "隐私保护：订单号均已脱敏（123****5678）。",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry(
        "pinduoduo:summary",
        now_iso,
        f"拼多多订单 · 本地汇总（{len(merged_orders)} 笔" + (f" · {conflict_count} 笔待核对" if conflict_count else "") + "）",
        "\n".join(summary_lines),
        mine=1,
    )
    return [summary] + order_rows


# ---------------------------------------------------------------------------
# 4. Xianyu Strictly Offline Local Notes & Price Compare Adapter (xianyu)
# ---------------------------------------------------------------------------

_XIANYU_HINTS = (
    "标题",
    "商品",
    "分类",
    "品类",
    "标签",
    "价格",
    "报价",
    "成交价",
    "成色",
    "类型",
    "状态",
    "链接",
    "title",
    "category",
    "price",
    "quote",
)

_XIANYU_TYPE_MAP = {
    "listing": "挂单出售",
    "sell": "挂单出售",
    "sale": "挂单出售",
    "挂单": "挂单出售",
    "出售": "挂单出售",
    "在售": "挂单出售",
    "quote": "询价参考",
    "inquiry": "询价参考",
    "ask": "询价参考",
    "compare": "询价参考",
    "询价": "询价参考",
    "报价": "询价参考",
    "比价": "询价参考",
    "trade": "成交记录",
    "deal": "成交记录",
    "bought": "买入成交",
    "buy": "买入成交",
    "sold": "卖出成交",
    "成交": "成交记录",
    "买入": "买入成交",
    "卖出": "卖出成交",
    "交易": "成交记录",
    "note": "本地笔记",
    "笔记": "本地笔记",
}

_URL_IN_TEXT_RE = re.compile(r"https?://[^\s，。,；;】\]）)\"'<>]+")
_PRICE_IN_TEXT_RE = re.compile(r"(?:[¥￥]\s*(\d+(?:\.\d{1,2})?))|(?:(\d+(?:\.\d{1,2})?)\s*元)")


def _parse_tags(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        out = []
        for x in raw:
            s = _clean_str(x).lstrip("#")
            if s and s not in out:
                out.append(s)
        return out
    s = _clean_str(raw)
    if not s:
        return []
    out = []
    for tok in re.split(r"[,，;/、\s#]+", s):
        t = tok.strip()
        if t and t not in out:
            out.append(t)
    return out


def _median_cents(sorted_cents: list[int]) -> int:
    n = len(sorted_cents)
    mid = n // 2
    if n % 2 == 1:
        return sorted_cents[mid]
    # Exact half-up average of two middle integer cent values
    total = sorted_cents[mid - 1] + sorted_cents[mid]
    return (total + 1) // 2 if total >= 0 else -((-total + 1) // 2)


def _normalize_xianyu_record(obj: dict, fallback_iso: str, source_name: str, idx: int, cs) -> dict | None:
    title = _redact_phones(_pick_str(obj, ("title", "item", "name", "subject", "商品", "宝贝名称", "标题", "宝贝", "物品")))
    desc = _redact_phones(_pick_str(obj, ("description", "desc", "content", "note", "memo", "宝贝描述", "描述", "详情", "我的备注", "笔记内容", "备注", "正文")))
    category = _pick_str(obj, ("category", "cat", "group", "品类", "分类", "类目"))
    tags = _parse_tags(_pick_field(obj, ("tags", "tag", "labels", "标签")))

    raw_type = _pick_str(obj, ("record_type", "type", "kind", "role", "类型", "记录类型")).lower()
    rec_type_label = _XIANYU_TYPE_MAP.get(raw_type, raw_type or "本地记录")

    price_cents = _pick_money_cents(
        obj,
        ("price", "quote_price", "quote", "deal_price", "amount", "成交价", "卖出价", "买入价", "出售价格", "报价", "价格", "标价", "心理价位"),
        ("price_cents", "amount_cents"),
    )
    if price_cents is None and (title or desc):
        m_p = _PRICE_IN_TEXT_RE.search(f"{title} {desc}")
        if m_p:
            price_cents = _parse_money_cents(m_p.group(1) or m_p.group(2))

    raw_url = _pick_str(obj, ("url", "link", "ref_url", "reference_url", "链接", "商品链接", "参考链接", "宝贝链接"))
    if not raw_url and desc:
        m_u = _URL_IN_TEXT_RE.search(desc)
        if m_u:
            raw_url = m_u.group(0)
    ref_url = _sanitize_ref_url(raw_url)

    condition = _pick_str(obj, ("condition", "quality", "成色", "新旧程度"))
    status = _pick_str(obj, ("status", "状态"))
    counterparty = _redact_phones(_pick_str(obj, ("counterparty", "seller", "buyer", "闲鱼号", "对方", "卖家", "买家")))
    stamp = _normalize_timestamp(
        cs,
        _pick_field(obj, ("time", "date", "created_at", "updated_at", "trade_time", "日期", "时间", "交易时间", "发布时间", "成交时间", "记录时间")),
        fallback_iso,
    )
    rec_id = _pick_str(obj, ("id", "record_id", "item_id", "编号"))

    if not title and not desc and price_cents is None:
        return None
    if not title:
        first_line = (desc.splitlines()[0] if desc else "").strip()
        title = first_line[:48] or f"闲鱼记录 #{idx + 1}"

    stable_id = rec_id or _stable_hash(f"xy|{source_name}|{title}|{price_cents}|{stamp}|{ref_url}", 16)
    return {
        "id": stable_id,
        "type_label": rec_type_label,
        "title": title,
        "category": category,
        "tags": tags,
        "price_cents": price_cents,
        "condition": condition,
        "status": status,
        "counterparty": counterparty,
        "description": desc,
        "ref_url": ref_url,
        "stamp": stamp,
        "source_file": source_name,
    }


def xianyu_sync(cs, scope=""):
    """Strictly offline Xianyu importer compliant with 2026-10-07 Community Legal Notice.

    Zero scraping, zero auto-login, zero auto-reply, zero network requests.
    Imports user-provided listings, quotes, and trade logs and computes local
    min/median/max price statistics per category or tag.
    """
    files = _collect_local_files(cs, scope, _XIANYU_EXTS, "xianyu")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    dedup_records: dict[str, dict] = {}
    duplicates_skipped = 0

    for fpath in files:
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        suf = fpath.suffix.lower()
        if suf == ".xlsx":
            raw_objs = _read_xlsx_dicts(cs, fpath, _XIANYU_HINTS)
        elif suf == ".csv":
            raw_objs = _read_csv_dicts(cs, fpath, _XIANYU_HINTS)
        elif suf in (".txt", ".md", ".markdown"):
            raw_objs = _parse_kv_text_records(_read_text_safe(cs, fpath))
        else:
            payload = _read_json_payload(cs, fpath)
            raw_objs, _, _, _ = _extract_envelope_lists(payload, extra_keys=("notes", "deals", "entries"))

        for idx, obj in enumerate(raw_objs):
            if not isinstance(obj, dict) or not _row_matches_platform(obj, "xianyu"):
                continue
            rec = _normalize_xianyu_record(obj, mtime_iso, fpath.name, idx, cs)
            if rec is None:
                continue
            key = rec["id"]
            if key in dedup_records:
                duplicates_skipped += 1
                continue
            if len(dedup_records) >= MAX_RECORDS_PER_CONNECTOR:
                continue
            dedup_records[key] = rec

    if not dedup_records:
        raise cs.Failure("empty")

    # Compute local price comparisons (min / median / max) per category or tag when >= 2 priced records exist
    price_buckets: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for rec in dedup_records.values():
        p = rec["price_cents"]
        if p is None or p <= 0:
            continue
        bucket_names: list[str] = []
        if rec["category"]:
            bucket_names.append(f"品类:{rec['category']}")
        for tg in rec["tags"]:
            tlabel = f"标签:#{tg}"
            if tg != rec["category"] and tlabel not in bucket_names:
                bucket_names.append(tlabel)
        for bname in bucket_names:
            price_buckets[bname].append((p, rec["title"]))

    compare_stats: list[dict] = []
    for bname in sorted(price_buckets.keys()):
        items = price_buckets[bname]
        if len(items) < 2:
            continue
        prices = sorted(p for p, _ in items)
        compare_stats.append(
            {
                "bucket": bname,
                "count": len(prices),
                "min_cents": prices[0],
                "median_cents": _median_cents(prices),
                "max_cents": prices[-1],
            }
        )

    rows: list[tuple] = []

    # Dedicated local price comparison entries for buckets with >= 2 quotes
    for st in compare_stats:
        bhash = _stable_hash(f"xy_cmp|{st['bucket']}", 14)
        c_lines = [
            f"分组：{st['bucket']}（共 {st['count']} 条本地报价/成交样本）",
            f"最低价：{_format_cents(st['min_cents'])}",
            f"中位价：{_format_cents(st['median_cents'])}",
            f"最高价：{_format_cents(st['max_cents'])}",
            "计算方式：完全基于你提供的本地离线记录统计，未发起任何联网抓取。",
        ]
        rows.append(
            cs.entry(
                f"xianyu:price-compare:{bhash}",
                now_iso,
                f"闲鱼本地比价 · {st['bucket']}（{_format_cents(st['min_cents'])} ~ {_format_cents(st['max_cents'])}）",
                "\n".join(c_lines),
                mine=1,
            )
        )

    # Individual user records
    sorted_recs = sorted(dedup_records.values(), key=lambda x: x["stamp"], reverse=True)
    for rec in sorted_recs:
        rhash = _stable_hash(f"xy_rec|{rec['id']}", 16)
        lines = [
            f"记录类型：{rec['type_label']}",
            f"商品/主题：{rec['title']}",
        ]
        if rec["category"]:
            lines.append(f"品类：{rec['category']}")
        if rec["tags"]:
            lines.append("标签：" + " ".join(f"#{t}" for t in rec["tags"]))
        if rec["price_cents"] is not None:
            lines.append(f"价格/报价：{_format_cents(rec['price_cents'])}")
        if rec["condition"]:
            lines.append(f"成色：{rec['condition']}")
        if rec["status"]:
            lines.append(f"状态：{rec['status']}")
        if rec["counterparty"]:
            lines.append(f"交易对象：{rec['counterparty']}")
        if rec["ref_url"]:
            lines.append(f"参考链接（仅作本地书签，不自动访问）：{rec['ref_url']}")
        if rec["description"]:
            lines.append(f"描述与笔记：{rec['description']}")
        lines.append(f"记录时间：{rec['stamp']}")

        price_suffix = f" · {_format_cents(rec['price_cents'])}" if rec["price_cents"] is not None else ""
        rows.append(
            cs.entry(
                f"xianyu:item:{rhash}",
                rec["stamp"],
                f"闲鱼[{rec['type_label']}] · {rec['title']}{price_suffix}",
                "\n".join(lines),
                mine=1,
            )
        )

    summary_lines = [
        "合规声明：严格遵守闲鱼 2026-10-07 社区法律声明 — 零抓取、零自动登录、零自动回复、零联网请求。",
        "模式：纯离线导入用户自备的挂单描述、比价记录与个人成交日志。",
        f"扫描文件数：{len(files)} 个",
        f"本地记录数：{len(dedup_records)} 条" + (f"（去重跳过 {duplicates_skipped} 条）" if duplicates_skipped else ""),
        f"本地比价分组：{len(compare_stats)} 组（仅对同品类/标签 >=2 条报价计算最低/中位/最高价）",
    ]
    for st in compare_stats[:8]:
        summary_lines.append(
            f"  - {st['bucket']}（{st['count']} 条）：最低 {_format_cents(st['min_cents'])} · "
            f"中位 {_format_cents(st['median_cents'])} · 最高 {_format_cents(st['max_cents'])}"
        )
    summary_lines.append(f"导入时间：{now_iso}")

    summary = cs.entry(
        "xianyu:summary",
        now_iso,
        f"闲鱼本地记录 · 离线汇总（{len(dedup_records)} 条 · {len(compare_stats)} 组比价）",
        "\n".join(summary_lines),
        mine=1,
    )
    return [summary] + rows


# ---------------------------------------------------------------------------
# 5. Vipshop Offline Orders & Full/Partial Refund Adapter (vipshop)
# ---------------------------------------------------------------------------

_VIPSHOP_HINTS = (
    "订单号",
    "订单编号",
    "品牌",
    "商品名称",
    "尺码",
    "实付金额",
    "实付款",
    "订单状态",
    "退款类型",
    "退款金额",
    "退货截止日",
    "order_id",
    "return_deadline",
    "refund_type",
)

_FULL_REFUND_TOKENS = ("整单退款", "整单退货", "全额退款", "全部退款", "full", "full_refund", "full_order")
_PARTIAL_RETURN_TOKENS = ("部分退货", "部分退款", "单件退货", "partial", "partial_return", "partial_refund")


def _classify_vipshop_refund_kind(raw_kind: str) -> str:
    low = _clean_str(raw_kind).lower()
    if not low:
        return ""
    if any(tok in low for tok in _PARTIAL_RETURN_TOKENS):
        return "部分退货"
    if any(tok in low for tok in _FULL_REFUND_TOKENS):
        return "整单退款"
    return ""


def _normalize_vipshop_refund(obj: dict, fallback_iso: str, cs) -> dict:
    return {
        "order_id": _pick_str(obj, ("order_id", "orderId", "order_sn", "订单号", "订单编号", "原订单号")),
        "sub_order_id": _pick_str(obj, ("sub_order_id", "subOrderId", "item_id", "子订单号")),
        "refund_id": _pick_str(obj, ("refund_id", "refundId", "return_id", "退款单号", "退货单号", "售后单号")),
        "refund_type": _classify_vipshop_refund_kind(
            _pick_str(obj, ("refund_type", "refundType", "return_type", "退款类型", "退货类型", "售后类型"))
        ),
        "refund_cents": _pick_money_cents(
            obj,
            ("refund_amount", "refundAmount", "amount", "退款金额", "退还金额"),
            ("refund_cents", "amount_cents"),
        ),
        "refund_quantity": _parse_int(_pick_field(obj, ("refund_quantity", "refundQty", "return_quantity", "退货件数", "退货数量"))),
        "returned_item": _pick_str(obj, ("returned_item", "title", "item_title", "退货商品", "商品名称")),
        "refund_status": _pick_str(obj, ("refund_status", "refundStatus", "status", "退款状态", "退货状态")) or "已退货退款",
        "reason": _pick_str(obj, ("refund_reason", "reason", "退货原因", "退款原因", "原因")),
        "refund_time": _normalize_timestamp(
            cs, _pick_field(obj, ("refund_time", "refundTime", "time", "退款时间", "退货时间")), fallback_iso
        ),
    }


def _normalize_vipshop_order(obj: dict, fallback_iso: str, source_name: str, cs):
    orders_out: list[dict] = []
    refunds_out: list[dict] = []

    if _is_refund_row(obj):
        refunds_out.append(_normalize_vipshop_refund(obj, fallback_iso, cs))
        return orders_out, refunds_out

    order_id = _pick_str(obj, ("order_id", "orderId", "order_sn", "订单号", "订单编号"))
    order_time = _normalize_timestamp(
        cs,
        _pick_field(obj, ("order_time", "orderTime", "created_at", "createTime", "下单时间", "付款时间", "时间")),
        fallback_iso,
    )
    status = _pick_str(obj, ("status", "order_status", "orderStatus", "订单状态", "状态"))
    brand = _pick_str(obj, ("brand", "brand_name", "brandName", "品牌", "品牌名称"))
    shop = _pick_str(obj, ("shop", "shop_name", "shopName", "店铺", "专场"))
    tracking = _pick_str(obj, ("tracking_number", "trackingNumber", "tracking_no", "waybill", "物流单号", "运单号"))
    carrier = _pick_str(obj, ("carrier", "express", "物流公司", "快递公司"))

    # CRITICAL: Only accept an EXPLICIT return_deadline from the source order; NEVER compute/fabricate!
    return_deadline = _pick_str(
        obj,
        ("return_deadline", "returnDeadline", "after_sale_deadline", "退货截止日", "退货截止时间", "售后截止日"),
    )

    if isinstance(obj.get("refunds"), list):
        for rf in obj["refunds"]:
            if isinstance(rf, dict):
                m = dict(rf)
                m.setdefault("order_id", order_id)
                refunds_out.append(_normalize_vipshop_refund(m, order_time, cs))

    order_paid_cents = _pick_money_cents(
        obj,
        ("actual_paid", "actualPaid", "paid_amount", "payAmount", "实付金额", "实付款", "支付金额", "订单金额"),
        ("actual_paid_cents", "paid_cents"),
    )
    discount_cents = _pick_money_cents(obj, ("discount", "discount_amount", "优惠金额", "满减优惠"), ("discount_cents",))

    # Collect items (nested or flat)
    items_raw = None
    for k in ("items", "goods", "products", "sub_orders", "subOrders"):
        if isinstance(obj.get(k), list) and obj[k]:
            items_raw = obj[k]
            break

    items_norm: list[dict] = []
    if items_raw:
        for idx, it in enumerate(items_raw):
            if not isinstance(it, dict):
                continue
            it_title = _pick_str(it, ("title", "name", "product", "商品名称", "商品标题"))
            it_brand = _pick_str(it, ("brand", "brand_name", "品牌")) or brand
            it_spec = _pick_str(it, ("spec", "size", "color_size", "sku", "尺码", "规格"))
            it_qty = _parse_int(_pick_field(it, ("quantity", "qty", "num", "count", "数量")), 1) or 1
            it_paid = _pick_money_cents(
                it,
                ("actual_paid", "actualPaid", "paid_amount", "price", "实付金额", "实付款", "单价"),
                ("actual_paid_cents", "paid_cents"),
            )
            it_sub = _pick_str(it, ("sub_order_id", "subOrderId", "id", "子订单号")) or f"item_{idx + 1}"
            it_deadline = _pick_str(
                it, ("return_deadline", "returnDeadline", "after_sale_deadline", "退货截止日", "退货截止时间")
            )
            if it_deadline and not return_deadline:
                return_deadline = it_deadline

            items_norm.append(
                {
                    "sub_order_id": it_sub,
                    "brand": it_brand,
                    "title": it_title,
                    "spec": it_spec,
                    "quantity": it_qty,
                    "paid_cents": it_paid,
                }
            )
            # Inline item-level refund
            rf_c = _pick_money_cents(it, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
            rf_st = _pick_str(it, ("refund_status", "refundStatus", "退货状态", "退款状态"))
            rf_tp = _classify_vipshop_refund_kind(_pick_str(it, ("refund_type", "return_type", "退款类型", "退货类型")))
            if rf_c is not None or rf_st or rf_tp:
                refunds_out.append(
                    {
                        "order_id": order_id,
                        "sub_order_id": it_sub,
                        "refund_id": _pick_str(it, ("refund_id", "return_id", "退款单号", "退货单号")),
                        "refund_type": rf_tp,
                        "refund_cents": rf_c,
                        "refund_quantity": _parse_int(_pick_field(it, ("refund_quantity", "return_quantity", "退货件数")), it_qty),
                        "returned_item": it_title,
                        "refund_status": rf_st or "已退货退款",
                        "reason": _pick_str(it, ("refund_reason", "reason", "退货原因")),
                        "refund_time": _normalize_timestamp(
                            cs, _pick_field(it, ("refund_time", "退款时间", "退货时间")), order_time
                        ),
                    }
                )
    else:
        it_title = _pick_str(obj, ("title", "name", "product", "商品名称", "商品标题"))
        it_spec = _pick_str(obj, ("spec", "size", "color_size", "sku", "尺码", "规格"))
        it_qty = _parse_int(_pick_field(obj, ("quantity", "qty", "num", "count", "数量")), 1) or 1
        it_sub = _pick_str(obj, ("sub_order_id", "subOrderId", "子订单号"))
        if it_title or order_id:
            items_norm.append(
                {
                    "sub_order_id": it_sub,
                    "brand": brand,
                    "title": it_title,
                    "spec": it_spec,
                    "quantity": it_qty,
                    "paid_cents": order_paid_cents,
                }
            )
        # Inline order-level refund
        rf_c = _pick_money_cents(obj, ("refund_amount", "refundAmount", "退款金额"), ("refund_cents",))
        rf_st = _pick_str(obj, ("refund_status", "refundStatus", "退货状态", "退款状态"))
        rf_tp = _classify_vipshop_refund_kind(
            _pick_str(obj, ("refund_type", "refundType", "return_type", "退款类型", "退货类型"))
        )
        if rf_c is not None or rf_st or rf_tp:
            refunds_out.append(
                {
                    "order_id": order_id,
                    "sub_order_id": it_sub,
                    "refund_id": _pick_str(obj, ("refund_id", "return_id", "退款单号", "退货单号")),
                    "refund_type": rf_tp,
                    "refund_cents": rf_c,
                    "refund_quantity": _parse_int(_pick_field(obj, ("refund_quantity", "return_quantity", "退货件数"))),
                    "returned_item": _pick_str(obj, ("returned_item", "退货商品")) or it_title,
                    "refund_status": rf_st or "已退货退款",
                    "reason": _pick_str(obj, ("refund_reason", "reason", "退货原因", "退款原因")),
                    "refund_time": _normalize_timestamp(
                        cs, _pick_field(obj, ("refund_time", "退款时间", "退货时间")), order_time
                    ),
                }
            )

    if not order_id and not items_norm:
        return orders_out, refunds_out

    first_it_title = items_norm[0].get("title", "") if items_norm else ""
    eff_oid = order_id or f"vip_{_stable_hash(f'{source_name}:{order_time}:{first_it_title}', 12)}"
    for rf in refunds_out:
        if not rf["order_id"]:
            rf["order_id"] = eff_oid

    if order_paid_cents is None and items_norm:
        item_paids = [it["paid_cents"] for it in items_norm if it.get("paid_cents") is not None]
        if item_paids:
            order_paid_cents = sum(item_paids)

    orders_out.append(
        {
            "order_id": eff_oid,
            "brand": brand or (items_norm[0]["brand"] if items_norm else ""),
            "shop": shop,
            "items": items_norm,
            "actual_paid_cents": order_paid_cents,
            "discount_cents": discount_cents,
            "status": status,
            "tracking_number": tracking,
            "carrier": carrier,
            "order_time": order_time,
            "return_deadline": return_deadline,  # Strictly empty string unless explicitly in source!
        }
    )
    return orders_out, refunds_out


def vipshop_sync(cs, scope=""):
    """Offline read-only importer for Vipshop orders with full-refund vs partial-return distinction."""
    files = _collect_local_files(cs, scope, _ORDER_EXTS, "vipshop")
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    dedup_orders: dict[str, dict] = {}
    refunds: list[dict] = []
    duplicates_skipped = 0

    for fpath in files:
        mtime_iso = datetime.fromtimestamp(fpath.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        suf = fpath.suffix.lower()
        if suf == ".xlsx":
            raw_objs = _read_xlsx_dicts(cs, fpath, _VIPSHOP_HINTS)
            ext_rf = []
        elif suf == ".csv":
            raw_objs = _read_csv_dicts(cs, fpath, _VIPSHOP_HINTS)
            ext_rf = []
        elif suf == ".txt":
            raw_objs = _parse_kv_text_records(_read_text_safe(cs, fpath))
            ext_rf = []
        else:
            payload = _read_json_payload(cs, fpath)
            raw_objs, ext_rf, _, _ = _extract_envelope_lists(payload)

        for rf in ext_rf:
            if not _row_matches_platform(rf, "vipshop"):
                continue
            refunds.append(_normalize_vipshop_refund(rf, mtime_iso, cs))

        for obj in raw_objs:
            if not isinstance(obj, dict) or not _row_matches_platform(obj, "vipshop"):
                continue
            exp_orders, exp_rf = _normalize_vipshop_order(obj, mtime_iso, fpath.name, cs)
            refunds.extend(exp_rf)
            for ord_rec in exp_orders:
                oid = ord_rec["order_id"]
                if oid not in dedup_orders:
                    if len(dedup_orders) >= MAX_RECORDS_PER_CONNECTOR:
                        continue
                    ord_rec["linked_refunds"] = []
                    dedup_orders[oid] = ord_rec
                    continue

                existing = dedup_orders[oid]
                # Merge additional items belonging to the same flat-exported order_id
                existing_item_keys = {
                    (it.get("sub_order_id", ""), it.get("title", ""), it.get("spec", ""))
                    for it in existing["items"]
                }
                added_new_item = False
                for it in ord_rec["items"]:
                    ik = (it.get("sub_order_id", ""), it.get("title", ""), it.get("spec", ""))
                    if ik not in existing_item_keys:
                        existing["items"].append(it)
                        existing_item_keys.add(ik)
                        added_new_item = True
                        if it.get("paid_cents") is not None:
                            existing["actual_paid_cents"] = (existing.get("actual_paid_cents") or 0) + it["paid_cents"]
                if not added_new_item:
                    duplicates_skipped += 1
                for fld in ("brand", "shop", "status", "tracking_number", "carrier", "return_deadline"):
                    if not existing.get(fld) and ord_rec.get(fld):
                        existing[fld] = ord_rec[fld]
                if existing.get("actual_paid_cents") is None and ord_rec.get("actual_paid_cents") is not None:
                    existing["actual_paid_cents"] = ord_rec["actual_paid_cents"]

    seen_rf: set[tuple] = set()
    orphan_refunds: list[dict] = []
    for rf in refunds:
        sig = (
            rf.get("order_id", ""),
            rf.get("sub_order_id", ""),
            rf.get("refund_id", ""),
            rf.get("refund_cents"),
            rf.get("returned_item", ""),
        )
        if sig in seen_rf:
            continue
        seen_rf.add(sig)
        oid = rf.get("order_id", "")
        if oid and oid in dedup_orders:
            dedup_orders[oid]["linked_refunds"].append(rf)
        elif (
            rf.get("refund_cents") is not None
            or rf.get("refund_id")
            or rf.get("refund_type")
            or rf.get("returned_item")
        ):
            orphan_refunds.append(rf)

    if not dedup_orders and not orphan_refunds:
        raise cs.Failure("empty")

    full_refund_count = 0
    partial_return_count = 0
    total_paid_cents = 0
    total_refund_cents = 0
    deadline_present_count = 0

    order_rows: list[tuple] = []
    sorted_orders = sorted(dedup_orders.values(), key=lambda x: x["order_time"], reverse=True)
    for ord_rec in sorted_orders:
        masked_oid = _mask_order_id(cs, ord_rec["order_id"])
        dedup_hash = _stable_hash(f"vipshop|{ord_rec['order_id']}", 16)

        paid_c = ord_rec.get("actual_paid_cents")
        if paid_c is not None:
            total_paid_cents += paid_c

        ord_refunds = ord_rec["linked_refunds"]
        ord_refund_cents = sum(rf["refund_cents"] for rf in ord_refunds if rf.get("refund_cents") is not None)
        total_refund_cents += ord_refund_cents

        # Determine full-order refund (整单退款) vs partial item return (部分退货)
        refund_class = ""
        if ord_refunds:
            explicit_types = {rf["refund_type"] for rf in ord_refunds if rf.get("refund_type")}
            total_qty = sum(it.get("quantity", 1) for it in ord_rec["items"]) or 1
            refund_qty = sum(rf["refund_quantity"] for rf in ord_refunds if rf.get("refund_quantity") is not None)
            has_partial_qty = refund_qty > 0 and refund_qty < total_qty

            if "部分退货" in explicit_types and "整单退款" not in explicit_types:
                refund_class = "部分退货"
            elif "整单退款" in explicit_types and not has_partial_qty and (
                paid_c is None or ord_refund_cents == 0 or ord_refund_cents >= paid_c
            ):
                refund_class = "整单退款"
            elif paid_c is not None and ord_refund_cents > 0:
                if ord_refund_cents >= paid_c and not has_partial_qty:
                    refund_class = "整单退款"
                else:
                    refund_class = "部分退货"
            elif has_partial_qty or (len(ord_rec["items"]) > 1 and len(ord_refunds) < len(ord_rec["items"])):
                refund_class = "部分退货"
            else:
                # Fall back to status hint if amounts absent
                st_cls = _classify_vipshop_refund_kind(ord_rec.get("status", ""))
                refund_class = st_cls or "整单退款"

            if refund_class == "整单退款":
                full_refund_count += 1
            elif refund_class == "部分退货":
                partial_return_count += 1

        lines = [f"脱敏订单号：{masked_oid}"]
        if ord_rec["brand"]:
            lines.append(f"品牌：{ord_rec['brand']}")
        if ord_rec["shop"]:
            lines.append(f"专场/店铺：{ord_rec['shop']}")

        if len(ord_rec["items"]) == 1:
            it = ord_rec["items"][0]
            if it["title"]:
                lines.append(f"商品：{it['title']}")
            if it["spec"]:
                lines.append(f"尺码/规格：{it['spec']}")
            lines.append(f"数量：{it['quantity']}")
        elif len(ord_rec["items"]) > 1:
            lines.append(f"商品明细（共 {len(ord_rec['items'])} 项）：")
            for it in ord_rec["items"]:
                seg = [it["title"] or "商品"]
                if it["spec"]:
                    seg.append(it["spec"])
                seg.append(f"x{it['quantity']}")
                if it.get("paid_cents") is not None:
                    seg.append(_format_cents(it["paid_cents"]))
                lines.append("  - " + " · ".join(seg))

        if paid_c is not None:
            lines.append(f"实付：{_format_cents(paid_c)}")
        if ord_rec.get("discount_cents") is not None:
            lines.append(f"优惠：{_format_cents(ord_rec['discount_cents'])}")
        if ord_rec["status"]:
            lines.append(f"订单状态：{ord_rec['status']}")
        if ord_rec["tracking_number"]:
            tline = f"物流单号：{ord_rec['tracking_number']}"
            if ord_rec["carrier"]:
                tline += f"（{ord_rec['carrier']}）"
            lines.append(tline)
        lines.append(f"下单时间：{ord_rec['order_time']}")

        # STRICTLY only output return deadline if explicitly provided in source!
        if ord_rec["return_deadline"]:
            deadline_present_count += 1
            lines.append(f"退货截止日：{ord_rec['return_deadline']}")

        if ord_refunds:
            lines.append(f"退款类型：{refund_class}")
            if ord_refund_cents > 0:
                lines.append(f"退款合计：{_format_cents(ord_refund_cents)}")
                if paid_c is not None:
                    lines.append(f"退后净实付：{_format_cents(paid_c - ord_refund_cents)}")
            for rf in ord_refunds:
                rparts = [rf.get("refund_status") or refund_class]
                if rf.get("returned_item"):
                    rparts.append(f"商品：{rf['returned_item']}")
                if rf.get("refund_quantity") is not None:
                    rparts.append(f"退货 {rf['refund_quantity']} 件")
                if rf.get("refund_cents") is not None:
                    rparts.append(f"退款 {_format_cents(rf['refund_cents'])}")
                if rf.get("reason"):
                    rparts.append(f"原因：{rf['reason']}")
                lines.append("  - " + " · ".join(rparts))

        first_title = ord_rec["items"][0]["title"] if ord_rec["items"] else masked_oid
        brand_prefix = f"{ord_rec['brand']} · " if ord_rec["brand"] else ""
        rf_tag = f" [{refund_class}]" if refund_class else ""
        order_rows.append(
            cs.entry(
                f"vipshop:order:{dedup_hash}",
                ord_rec["order_time"],
                f"唯品会{rf_tag} · {brand_prefix}{first_title}",
                "\n".join(lines),
                mine=1,
            )
        )

    for rf in orphan_refunds:
        if rf.get("refund_cents") is not None:
            total_refund_cents += rf["refund_cents"]
        rf_kind = rf.get("refund_type") or ""
        if rf_kind == "整单退款":
            full_refund_count += 1
        elif rf_kind == "部分退货":
            partial_return_count += 1

        masked_oid = _mask_order_id(cs, rf.get("order_id") or rf.get("refund_id") or "unknown")
        rkey = _stable_hash(
            f"vipshop_rf|{rf.get('order_id')}|{rf.get('refund_id')}|{rf.get('refund_cents')}|{rf.get('returned_item')}",
            16,
        )
        rlines = [f"脱敏关联订单号：{masked_oid}"]
        if rf.get("refund_id"):
            rlines.append(f"脱敏退款单号：{_mask_order_id(cs, rf['refund_id'])}")
        if rf_kind:
            rlines.append(f"退款类型：{rf_kind}")
        if rf.get("returned_item"):
            rlines.append(f"退货商品：{rf['returned_item']}")
        if rf.get("refund_quantity") is not None:
            rlines.append(f"退货件数：{rf['refund_quantity']} 件")
        if rf.get("refund_cents") is not None:
            rlines.append(f"退款金额：{_format_cents(rf['refund_cents'])}")
        if rf.get("refund_status"):
            rlines.append(f"退款状态：{rf['refund_status']}")
        if rf.get("reason"):
            rlines.append(f"退款原因：{rf['reason']}")
        rlines.append(f"退款时间：{rf['refund_time']}")
        kind_tag = f" [{rf_kind}]" if rf_kind else ""
        head_label = rf.get("returned_item") or masked_oid
        order_rows.append(
            cs.entry(
                f"vipshop:refund:{rkey}",
                rf["refund_time"],
                f"唯品会独立退款{kind_tag} · {head_label}",
                "\n".join(rlines),
                mine=1,
            )
        )

    summary_lines = [
        "模式：纯本地离线导入（零登录、零抓取、零封号风险，精确到分校验金额）",
        f"扫描文件数：{len(files)} 个",
        f"唯一订单数：{len(dedup_orders)} 笔"
        + (f"（去重跳过 {duplicates_skipped} 条）" if duplicates_skipped else "")
        + (f" · 独立退款记录：{len(orphan_refunds)} 笔" if orphan_refunds else ""),
        f"实付累计：{_format_cents(total_paid_cents)} · 退款累计：{_format_cents(total_refund_cents)}",
        f"售后分类：整单退款 {full_refund_count} 笔 · 部分退货 {partial_return_count} 笔",
        f"含显式退货截止日订单：{deadline_present_count} 笔（源数据未提供时绝不推算编造）",
        "隐私保护：订单号均已脱敏（123****5678）。",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry(
        "vipshop:summary",
        now_iso,
        f"唯品会订单 · 本地汇总（{len(dedup_orders)} 笔）",
        "\n".join(summary_lines),
        mine=1,
    )
    return [summary] + order_rows

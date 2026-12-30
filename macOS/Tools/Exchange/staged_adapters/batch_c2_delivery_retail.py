"""Staged Batch C2 Oddot connectors: Food Delivery, Local Life & Retail (pure Python 3.12 stdlib).

Connectors (all 100% local/offline safe importers — zero scraping, zero ban risk):
  1. meituan   — Takeout receipts, group-buy vouchers & invoices with strict voucher-code masking
                 and order/voucher status update merging.
  2. eleme     — Ele.me vs Taobao Flash order importer with exact order_id deduplication and
                 non-destructive near-duplicate warning (within ¥1 & 10 min).
  3. dianping  — Personal shared store recommendations, addresses, original URLs & tasting notes
                 deduplicated by normalized (city, store_branch_name); zero review scraping.
  4. dewu      — Dewu orders & authentication certificates linked by (sku_code, size, purchase_time)
                 with strictly verbatim authentication verdict quoting.
  5. freshippo — Freshippo (盒马) receipts/orders with automatic unified unit-price calculation
                 (元/500g for mass, 元/L for volume).
  6. suning    — Suning appliance orders, invoices & warranty certificates linked by
                 (model, order_id), explicitly marking missing warranty/installation fields as
                 「缺项（待补充凭证）」.

Pure Python 3.12 stdlib only: must import cleanly under ``python3.12 -I -S -B``.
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
import urllib.parse as url
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

# ---------------------------------------------------------------------------
# Catalog exports consumed by Exchange / connector_sources integration
# ---------------------------------------------------------------------------

EXTRA_HOSTS: set[str] = set()
CLOUD_SERVICES: tuple[str, ...] = ()
ALL_NEW_SERVICES: tuple[str, ...] = (
    "meituan",
    "eleme",
    "dianping",
    "dewu",
    "freshippo",
    "suning",
)

MAX_LOCAL_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_DIR_BYTES = 64 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_DIR_FILES = 200
MAX_RECORDS = 5000
MAX_EML_ATTACHMENTS = 10
MAX_EML_ATTACHMENT_BYTES = 10 * 1024 * 1024
SUPPORTED_EXTS = frozenset({".json", ".jsonl", ".ndjson", ".csv", ".xlsx", ".txt", ".md", ".markdown"})
_RECEIPT_EXTRA_EXTS = frozenset({".ofd", ".xml", ".eml"})
_SAFE_EML_ATTACHMENT_EXTS = frozenset({".ofd", ".xml", ".ics", ".html", ".htm", ".txt", ".json", ".csv"})

_CN_PHONE_RE = re.compile(r"(?<!\d)((?:\+?86[\s\-]?)?)(1[3-9]\d)\d{4}(\d{4})(?!\d)")


def _redact_phones(text: str) -> str:
    if not text:
        return ""
    return _CN_PHONE_RE.sub(r"\1\2****\3", str(text))

_CST = timezone(timedelta(hours=8))
_REDACTED_VOUCHER = "[已隐藏核销码]"
_MISSING_FIELD_MARK = "缺项（待补充凭证）"
_ELEME_NEAR_DUP_WARN = "待确认：疑似与淘宝闪购/饿了么重复订单"

ADAPTER_SPECS = [
    {
        "id": "meituan",
        "zh": "美团外卖与团购",
        "en": "Meituan Delivery & Deals",
        "scope_zh": "离线导入美团外卖小票、团购券与发票，自动脱敏隐藏核销码",
        "scope_en": "Offline Meituan receipts, vouchers & invoices with code masking",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.meituan.com",
        "portal_zh": "打开美团官网或从 App 整理小票与电子发票",
        "portal_en": "Open Meituan or export receipts & invoices locally",
        "symbol": "takeoutbag.and.cup.and.straw.fill",
        "accent_group": "orange",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.meituan.com",
        ],
        "kit_files": [
            "一键导入美团小票与团购.command",
            "sample-meituan.json",
        ],
        "summary_notes": (
            "100% offline local importer for user-exported Meituan takeout receipts, group-buy "
            "vouchers, and invoices (JSON/JSONL/CSV/XLSX/TXT/MD). Strictly masks redemption and "
            "voucher codes in structured fields and free text, and cleanly merges order/voucher "
            "status updates without network access or scraping."
        ),
    },
    {
        "id": "eleme",
        "zh": "饿了么与淘宝闪购",
        "en": "Ele.me & Taobao Flash",
        "scope_zh": "离线导入外卖与闪购订单，区分渠道并标记跨渠道疑似重复单",
        "scope_en": "Offline Ele.me & Taobao Flash orders with near-duplicate alerts",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.ele.me",
        "portal_zh": "打开饿了么官网或从 App 整理外卖与闪购订单",
        "portal_en": "Open Ele.me or export delivery & flash-buy orders locally",
        "symbol": "bicycle",
        "accent_group": "blue",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.ele.me",
        ],
        "kit_files": [
            "一键导入饿了么与淘宝闪购.command",
            "sample-eleme.json",
        ],
        "summary_notes": (
            "100% offline local importer for Ele.me and Taobao Flash orders. Explicitly labels "
            "channel (饿了么 vs 淘宝闪购), deduplicates exact order_id matches, and preserves both "
            "entries with an explicit confirmation warning whenever two records lack a matching "
            "order_id (or come from different channels) yet match within ¥1 and 10 minutes."
        ),
    },
    {
        "id": "dianping",
        "zh": "大众点评探店收藏",
        "en": "Dianping Saved Spots",
        "scope_zh": "离线整理个人分享的探店门店、地址、原始链接与品鉴笔记",
        "scope_en": "Offline store shares, addresses, links & personal tasting notes",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.dianping.com",
        "portal_zh": "打开大众点评或整理个人分享的探店清单",
        "portal_en": "Open Dianping or organize your shared store recommendations",
        "symbol": "fork.knife.circle.fill",
        "accent_group": "orange",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.dianping.com",
        ],
        "kit_files": [
            "一键整理大众点评探店收藏.command",
            "sample-dianping.json",
        ],
        "summary_notes": (
            "100% offline local importer for user-shared Dianping store recommendations, addresses, "
            "original links, and personal tasting notes (JSON/JSONL/CSV/XLSX/TXT/MD). Deduplicates "
            "by normalized (city, store_branch_name), keeps original URLs for manual verification, "
            "and performs zero review scraping."
        ),
    },
    {
        "id": "dewu",
        "zh": "得物订单与鉴别",
        "en": "Dewu Orders & Auth",
        "scope_zh": "离线归档得物潮品订单与原版鉴别证书，按货号尺码自动关联",
        "scope_en": "Offline Dewu orders & verbatim authentication certificates",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.dewu.com",
        "portal_zh": "打开得物官网或整理个人订单与鉴别证书文件",
        "portal_en": "Open Dewu or prepare personal orders & auth certificates",
        "symbol": "checkmark.seal.fill",
        "accent_group": "teal",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.dewu.com",
        ],
        "kit_files": [
            "一键导入得物订单与鉴别.command",
            "sample-dewu.json",
        ],
        "summary_notes": (
            "100% offline local importer for Dewu order details and authentication certificates. "
            "Links price and certificate strictly by (sku_code, size, purchase_time) and quotes "
            "authentication verdicts verbatim from the user's original certificate without ever "
            "fabricating verdicts."
        ),
    },
    {
        "id": "freshippo",
        "zh": "盒马电子小票",
        "en": "Freshippo Receipts",
        "scope_zh": "离线解析盒马电子小票与称重商品，自动换算元/500g 与元/L 单价",
        "scope_en": "Offline Freshippo receipts with unified per-500g / per-L pricing",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.freshippo.com",
        "portal_zh": "打开盒马官网或整理个人电子小票与订单文件",
        "portal_en": "Open Freshippo or export personal digital receipts locally",
        "symbol": "cart.fill",
        "accent_group": "blue",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.freshippo.com",
        ],
        "kit_files": [
            "一键导入盒马电子小票.command",
            "sample-freshippo.json",
        ],
        "summary_notes": (
            "100% offline local importer for Freshippo digital receipts and grocery orders. "
            "Extracts store, date, item name, weight/volume, unit (g/kg/斤/两/ml/L), and actual "
            "paid price, and automatically computes unified unit prices (元/500g or 元/L) for "
            "cross-order price comparison."
        ),
    },
    {
        "id": "suning",
        "zh": "苏宁家电与保修单",
        "en": "Suning Appliances & Warranty",
        "scope_zh": "离线归档苏宁家电订单、发票与保修凭证，明确标出缺失保修项",
        "scope_en": "Offline Suning appliance orders, invoices & warranty tracking",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.suning.com",
        "portal_zh": "打开苏宁易购官网或整理家电订单与发票凭证",
        "portal_en": "Open Suning or organize appliance invoices & warranty docs",
        "symbol": "wrench.and.screwdriver.fill",
        "accent_group": "orange",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.suning.com",
        ],
        "kit_files": [
            "一键导入苏宁家电保修单.command",
            "sample-suning.json",
        ],
        "summary_notes": (
            "100% offline local importer for Suning appliance orders, invoices, and warranty "
            "certificates. Links records by (model, order_id), extracts warranty period and "
            "installation date solely from source documents, and explicitly marks missing fields "
            "as 缺项（待补充凭证）."
        ),
    },
]


# ---------------------------------------------------------------------------
# Shared Safe File I/O, XLSX/CSV/JSON/TXT Parsing, Time & Privacy Helpers
# ---------------------------------------------------------------------------

_SENSITIVE_QUERY_KEYS = frozenset(
    {
        "token",
        "access_token",
        "refresh_token",
        "auth",
        "authorization",
        "cookie",
        "cookies",
        "session",
        "sessionid",
        "sid",
        "secret",
        "password",
        "pwd",
        "apikey",
        "api_key",
        "key",
        "sig",
        "sign",
        "signature",
    }
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_import_dir(connector_id: str) -> Path:
    return Path.home() / "Documents" / "Oddot-Imports" / connector_id


_URL_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


def _collect_local_files(cs, scope: str, connector_id: str, *, extra_exts: frozenset[str] = frozenset()) -> list[Path]:
    allowed_exts = SUPPORTED_EXTS | extra_exts
    raw_scope = str(scope or "").strip()
    if raw_scope:
        if _URL_SCHEME_RE.match(raw_scope):
            raise cs.Failure("destination")
        target = Path(raw_scope).expanduser()
    else:
        target = _default_import_dir(connector_id)
        if target.parent.is_symlink():
            raise cs.Failure("size")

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

    files: list[Path] = []
    total_bytes = 0
    saw_symlink = False

    def _walk(directory: Path, depth: int) -> None:
        nonlocal total_bytes, saw_symlink
        if depth > 3 or len(files) >= MAX_DIR_FILES:
            return
        try:
            children = sorted(directory.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for child in children:
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                saw_symlink = True
                continue
            if child.is_dir():
                _walk(child, depth + 1)
                continue
            if not child.is_file():
                continue
            if child.suffix.lower() not in allowed_exts:
                continue
            size = child.stat().st_size
            if size > MAX_LOCAL_FILE_BYTES:
                raise cs.Failure("size")
            total_bytes += size
            if total_bytes > MAX_TOTAL_DIR_BYTES:
                raise cs.Failure("size")
            files.append(child)
            if len(files) >= MAX_DIR_FILES:
                return

    _walk(target, 0)
    if not files:
        if saw_symlink:
            raise cs.Failure("size")
        raise cs.Failure("empty")
    return files


def _read_bytes_safe(cs, path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise cs.Failure("size")
    if path.stat().st_size > MAX_LOCAL_FILE_BYTES:
        raise cs.Failure("size")
    raw = path.read_bytes()
    if len(raw) > MAX_LOCAL_FILE_BYTES:
        raise cs.Failure("size")
    return raw


def _read_text_safe(cs, path: Path) -> str:
    raw = _read_bytes_safe(cs, path)
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _local_tag(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _col_index(cell_ref: str):
    m = re.match(r"([A-Za-z]+)", cell_ref or "")
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _xlsx_si_text(elem) -> str:
    parts: list[str] = []

    def _walk(node):
        tag = _local_tag(node.tag)
        if tag == "rPh":
            return
        if tag == "t" and node.text:
            parts.append(node.text)
        for ch in node:
            _walk(ch)

    _walk(elem)
    return "".join(parts)


def _read_xlsx_sheets(cs, path: Path) -> list[tuple[str, list[list[str]]]]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_LOCAL_FILE_BYTES:
        raise cs.Failure("size")
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            name_map = {n.lower(): n for n in names}
            total_uncompressed = 0

            def _read_member(name: str) -> bytes:
                nonlocal total_uncompressed
                info = zf.getinfo(name)
                if info.file_size > MAX_LOCAL_FILE_BYTES:
                    raise cs.Failure("size")
                remaining = MAX_XLSX_UNCOMPRESSED_BYTES - total_uncompressed
                limit = min(MAX_LOCAL_FILE_BYTES, remaining)
                if limit < 0:
                    raise cs.Failure("size")
                with zf.open(name, "r") as stream:
                    data = stream.read(limit + 1)
                if len(data) > limit:
                    raise cs.Failure("size")
                total_uncompressed += len(data)
                return data

            def _parse_xml_member(name: str):
                raw_xml = _read_member(name)
                if hasattr(cs, "_reject_unsafe_xml"):
                    cs._reject_unsafe_xml(raw_xml, allow_doctype=False)
                return ET.fromstring(raw_xml)

            shared: list[str] = []
            shared_name = name_map.get("xl/sharedstrings.xml")
            if shared_name:
                root = _parse_xml_member(shared_name)
                for elem in root:
                    if _local_tag(elem.tag) == "si":
                        shared.append(_xlsx_si_text(elem))

            ordered_sheets: list[tuple[str, str]] = []
            wb_name = name_map.get("xl/workbook.xml")
            rels_name = name_map.get("xl/_rels/workbook.xml.rels")
            rel_targets: dict[str, str] = {}
            if rels_name:
                rels_root = _parse_xml_member(rels_name)
                for rel in rels_root.iter():
                    if _local_tag(rel.tag) == "Relationship":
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
                wb_root = _parse_xml_member(wb_name)
                for elem in wb_root.iter():
                    if _local_tag(elem.tag) == "sheet":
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
                fallback = sorted(
                    n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n, re.IGNORECASE)
                )
                for idx_s, s_path in enumerate(fallback):
                    ordered_sheets.append((f"Sheet{idx_s + 1}", s_path))

            if not ordered_sheets:
                raise cs.Failure("format")

            all_sheets: list[tuple[str, list[list[str]]]] = []
            for sname, s_path in ordered_sheets[:32]:
                sheet_root = _parse_xml_member(s_path)
                rows: list[list[str]] = []
                for elem in sheet_root.iter():
                    if _local_tag(elem.tag) != "row":
                        continue
                    cells: dict[int, str] = {}
                    next_col = 0
                    for c in elem:
                        if _local_tag(c.tag) != "c":
                            continue
                        col = _col_index(c.attrib.get("r", ""))
                        if col is None:
                            col = next_col
                        next_col = col + 1
                        ctype = c.attrib.get("t", "")
                        val = ""
                        if ctype == "s":
                            v_el = next((ch for ch in c if _local_tag(ch.tag) == "v"), None)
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
                            is_el = next((ch for ch in c if _local_tag(ch.tag) == "is"), None)
                            if is_el is not None:
                                val = _xlsx_si_text(is_el)
                            else:
                                v_el = next((ch for ch in c if _local_tag(ch.tag) == "v"), None)
                                if v_el is not None and v_el.text is not None:
                                    raw_v = v_el.text.strip()
                                    val = ("TRUE" if raw_v == "1" else "FALSE") if ctype == "b" else raw_v
                        cells[col] = val.strip()
                    if not cells or not any(v for v in cells.values()):
                        continue
                    width = max(cells.keys()) + 1
                    rows.append([cells.get(i, "") for i in range(width)])
                if rows:
                    all_sheets.append((sname, rows))
            return all_sheets
    except cs.Failure:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ET.ParseError, KeyError, OSError, zlib.error, RuntimeError, EOFError):
        raise cs.Failure("format") from None


def _read_xlsx_rows(cs, path: Path) -> list[list[str]]:
    sheets = _read_xlsx_sheets(cs, path)
    if not sheets:
        return []
    if len(sheets) == 1:
        return sheets[0][1]
    out: list[list[str]] = []
    for _, rows in sheets:
        out.extend(rows)
    return out


def _read_xlsx_dicts_with_sheet(cs, path: Path) -> list[tuple[dict[str, str], str]]:
    out: list[tuple[dict[str, str], str]] = []
    for sname, rows in _read_xlsx_sheets(cs, path):
        for d in _rows_to_dicts(rows):
            out.append((d, sname))
    return out


def _decode_bytes_c2(cs, raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _parse_c2_ofd_or_xml_record(cs, ext: str, raw_bytes: bytes, fallback_ts: str) -> list[dict]:
    """Parse .ofd (3-layer GB/T 33190) or .xml invoice/receipt into normalized receipt dicts."""
    ext_low = ext.lower()
    if ext_low == ".ofd":
        if hasattr(cs, "_extract_ofd_invoice"):
            inv = cs._extract_ofd_invoice(raw_bytes)
            if isinstance(inv, dict) and any(inv.get(k) not in (None, "") for k in ("invoice_no", "seller", "amount", "total_amount", "items", "text")):
                amt_val = inv.get("amount") if inv.get("amount") not in (None, "") else (inv.get("total_amount") or "")
                dt_val = inv.get("date") or inv.get("issue_date") or fallback_ts
                return [
                    {
                        "type": "invoice",
                        "invoice_no": inv.get("invoice_no") or "",
                        "order_id": inv.get("invoice_no") or "",
                        "store": inv.get("seller") or "",
                        "items": inv.get("items") or "",
                        "paid_amount": amt_val,
                        "invoice_date": dt_val,
                        "order_time": dt_val,
                        "notes": inv.get("text") or "",
                    }
                ]
        return []
    if ext_low == ".xml":
        if hasattr(cs, "_decode_xml_text_safe"):
            xstr = cs._decode_xml_text_safe(raw_bytes, allow_doctype=False)
        else:
            if hasattr(cs, "_reject_unsafe_xml"):
                cs._reject_unsafe_xml(raw_bytes, allow_doctype=False)
            xstr = _decode_bytes_c2(cs, raw_bytes)
        try:
            root = ET.fromstring(xstr)
        except ET.ParseError:
            raise cs.Failure("format") from None
        tag_map: dict[str, str] = {}
        seller = ""
        for elem in root.iter():
            tag = _local_tag(elem.tag)
            if tag in ("SellerInformation", "SellerInfo", "Seller", "Xsf"):
                for ch in elem.iter():
                    ct = _local_tag(ch.tag)
                    if ct in ("SellerName", "Name", "Mc", "XsfMc") and (ch.text or "").strip():
                        seller = (ch.text or "").strip()
                        break
            val = (elem.text or "").strip()
            if val and tag not in tag_map:
                tag_map[tag] = val
        inv_no = tag_map.get("InvoiceNumber") or tag_map.get("Fphm") or tag_map.get("OrderNo") or tag_map.get("OrderId") or ""
        seller = seller or tag_map.get("SellerName") or tag_map.get("XsfMc") or tag_map.get("MerchantName") or tag_map.get("StoreName") or ""
        amt = (
            tag_map.get("TaxInclusiveTotalAmount")
            or tag_map.get("TotalTaxIncludedAmount")
            or tag_map.get("TotalAmount")
            or tag_map.get("Jshj")
            or tag_map.get("PaidAmount")
            or ""
        )
        issue_dt = tag_map.get("IssueTime") or tag_map.get("IssueDate") or tag_map.get("Kprq") or tag_map.get("OrderTime") or fallback_ts
        item_name = tag_map.get("ItemName") or tag_map.get("GoodsName") or tag_map.get("SpMc") or ""
        if any((inv_no, seller, amt, item_name)):
            return [
                {
                    "type": "invoice" if inv_no else "takeout",
                    "invoice_no": inv_no,
                    "order_id": inv_no,
                    "store": seller,
                    "items": item_name,
                    "paid_amount": amt,
                    "invoice_date": issue_dt,
                    "order_time": issue_dt,
                }
            ]
    return []


def _parse_c2_eml_bytes(cs, raw_bytes: bytes, fallback_ts: str) -> tuple[dict, list[tuple[str, str, bytes]]]:
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_bytes)
    subject = str(msg.get("Subject") or "").strip()
    raw_date = str(msg.get("Date") or "").strip()
    date_iso = fallback_ts
    if raw_date:
        try:
            dt = email.utils.parsedate_to_datetime(raw_date)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_CST)
            date_iso = dt.isoformat(timespec="seconds")
        except (TypeError, ValueError):
            pass

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[tuple[str, str, bytes]] = []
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
                decoded = _decode_bytes_c2(cs, payload)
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
                decoded = _decode_bytes_c2(cs, payload)
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(cs._html_to_text(decoded))
            else:
                plain_parts.append(decoded)

    body = "\n".join(p.strip() for p in (plain_parts or html_parts) if p and p.strip()).strip()
    kv = _parse_kv_block(f"{subject}\n{body}".strip()) if (subject or body) else {}
    if subject and not kv.get("_heading"):
        kv["_heading"] = subject
    kv.setdefault("order_time", date_iso)
    return kv, attachments


def _ingest_c2_eml_attachments(cs, attachments: list[tuple[str, str, bytes]], fallback_ts: str, json_extractor) -> list[tuple[dict, str]]:
    out: list[tuple[dict, str]] = []
    for _, ext, payload in attachments:
        ext_low = ext.lower()
        try:
            if ext_low in (".ofd", ".xml"):
                for rec in _parse_c2_ofd_or_xml_record(cs, ext_low, payload, fallback_ts):
                    out.append((rec, "电子发票" if rec.get("type") == "invoice" else ""))
            elif ext_low in (".json", ".jsonl", ".ndjson"):
                txt = _decode_bytes_c2(cs, payload).strip()
                if not txt:
                    continue
                if ext_low == ".json":
                    obj = json.loads(txt)
                else:
                    obj = [json.loads(ln) for ln in txt.splitlines() if ln.strip()]
                out.extend(json_extractor(obj))
            elif ext_low == ".csv":
                txt = _decode_bytes_c2(cs, payload)
                rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(txt))]
                for rec in _rows_to_dicts(rows):
                    out.append((rec, ""))
            elif ext_low in (".html", ".htm"):
                txt = cs._html_to_text(_decode_bytes_c2(cs, payload))
                for blk in _split_text_blocks(txt):
                    out.append((_parse_kv_block(blk), ""))
            elif ext_low == ".txt":
                txt = _decode_bytes_c2(cs, payload)
                for blk in _split_text_blocks(txt):
                    out.append((_parse_kv_block(blk), ""))
        except Exception:
            continue
    return out


def _read_csv_rows(cs, path: Path) -> list[list[str]]:
    text = _read_text_safe(cs, path)
    return [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text))]


def _rows_to_dicts(rows: list[list[str]]) -> list[dict[str, str]]:
    header_idx = None
    headers: list[str] = []
    for idx, row in enumerate(rows):
        cleaned = [str(c or "").strip().lstrip("\ufeff") for c in row]
        non_empty = [c for c in cleaned if c]
        if len(non_empty) >= 2:
            header_idx = idx
            headers = cleaned
            break
    if header_idx is None:
        return []

    out: list[dict[str, str]] = []
    for row in rows[header_idx + 1 :]:
        if not any(str(c or "").strip() for c in row):
            continue
        item: dict[str, str] = {}
        for col_i, h in enumerate(headers):
            key = h.strip()
            if not key:
                continue
            val = str(row[col_i]).strip() if col_i < len(row) else ""
            if key in item and item[key] and val:
                item[key] = item[key] + " " + val
            else:
                item[key] = val
        if any(v for v in item.values()):
            out.append(item)
    return out


def _load_json_or_jsonl(cs, path: Path):
    text = _read_text_safe(cs, path).strip()
    if not text:
        return []
    suffix = path.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        items = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                raise cs.Failure("format") from None
        return items
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Fallback: try JSONL if multi-line JSON objects were saved with .json suffix
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if len(lines) > 1:
            items = []
            try:
                for ln in lines:
                    items.append(json.loads(ln))
                return items
            except json.JSONDecodeError:
                pass
        raise cs.Failure("format") from None


_KV_LINE_RE = re.compile(r"^\s*(?:[-*•]\s*)?([^:：\n]{1,32}?)\s*[:：]\s*(.+?)\s*$")
_MD_HEADING_RE = re.compile(r"^\s*#{1,4}\s+(.+?)\s*$")


def _split_text_blocks(text: str) -> list[str]:
    norm = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not norm:
        return []
    # Split on horizontal rules first
    hr_parts = re.split(r"\n[ \t]*(?:---+|===+|\*\*\*+)[ \t]*\n", norm)
    blocks: list[str] = []
    for part in hr_parts:
        part = part.strip()
        if not part:
            continue
        # Split on markdown headings (## or ###) if multiple sections exist
        heading_splits = re.split(r"(?m)(?=^#{2,4}\s+)", part)
        if len(heading_splits) > 1:
            for hs in heading_splits:
                hs = hs.strip()
                if hs:
                    blocks.append(hs)
            continue
        # Otherwise split on blank lines
        para_parts = re.split(r"\n{2,}", part)
        for p in para_parts:
            p = p.strip()
            if p:
                blocks.append(p)
    return blocks


def _parse_kv_block(block: str) -> dict[str, str]:
    rec: dict[str, str] = {}
    free_lines: list[str] = []
    for idx, raw_line in enumerate(block.splitlines()):
        line = raw_line.strip()
        if not line:
            continue
        m_head = _MD_HEADING_RE.match(line)
        if m_head and idx == 0:
            rec["_heading"] = m_head.group(1).strip()
            continue
        # Don't treat a bare URL line like "https://..." as key="https"
        if re.match(r"^https?://", line, re.IGNORECASE):
            free_lines.append(line)
            continue
        m_kv = _KV_LINE_RE.match(line)
        if m_kv:
            k = m_kv.group(1).strip().strip("*`_ ")
            v = m_kv.group(2).strip()
            if k.lower() not in ("http", "https"):
                if k in rec and rec[k]:
                    rec[k] = rec[k] + "\n" + v
                else:
                    rec[k] = v
                continue
        free_lines.append(line)
    if free_lines:
        rec["_free_text"] = "\n".join(free_lines)
    rec["_raw_block"] = block
    return rec


def _pick(record: dict, *aliases: str, default=""):
    if not isinstance(record, dict):
        return default
    # Direct hit first
    for alias in aliases:
        if alias in record and record[alias] not in (None, ""):
            return record[alias]
    # Case-insensitive & normalized key hit
    norm_map = {}
    for k, v in record.items():
        if v in (None, ""):
            continue
        nk = re.sub(r"[\s_\-()（）]+", "", str(k).strip().lower())
        if nk not in norm_map:
            norm_map[nk] = v
    for alias in aliases:
        na = re.sub(r"[\s_\-()（）]+", "", alias.strip().lower())
        if na in norm_map:
            return norm_map[na]
    return default


def _parse_cents(value) -> int | None:
    """Parse monetary value strictly to exact integer cents using Decimal."""
    if value is None or isinstance(value, bool):
        return None
    dec: Decimal | None = None
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        try:
            dec = Decimal(str(value))
        except InvalidOperation:
            return None
    else:
        s = str(value).strip()
        if not s:
            return None
        s = re.sub(r"(?:RMB|CNY|人民币|[¥￥$,，元块\s])", "", s, flags=re.IGNORECASE)
        m = re.search(r"(-?\d+(?:\.\d{1,6})?)", s)
        if not m:
            return None
        try:
            dec = Decimal(m.group(1))
        except InvalidOperation:
            return None
    if dec is None or not dec.is_finite() or dec < 0:
        return None
    cents = (dec * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cents)


def _format_cents(cents: int | None) -> str:
    if cents is None:
        return ""
    return f"¥{cents // 100}.{cents % 100:02d}"


def _mask_order_id(oid: str) -> str:
    s = str(oid or "").strip()
    if not s:
        return ""
    if "*" in s:
        return s
    if len(s) >= 8:
        return s[:3] + "****" + s[-4:]
    if len(s) >= 5:
        return s[:2] + "****" + s[-2:]
    if len(s) >= 3:
        return s[0] + "****" + s[-1]
    return "****"


def _sanitize_url(raw_url: str) -> str:
    s = str(raw_url or "").strip().strip("<>()[]【】\"'，。;；")
    if not s:
        return ""
    try:
        parsed = url.urlsplit(s)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return ""
    if parsed.query:
        pairs = url.parse_qsl(parsed.query, keep_blank_values=True)
        filtered = [(k, v) for k, v in pairs if k.strip().lower() not in _SENSITIVE_QUERY_KEYS]
        clean_query = url.urlencode(filtered)
    else:
        clean_query = ""
    return url.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, clean_query, ""))


_CN_DATETIME_RE = re.compile(
    r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?"
    r"(?:[\sT]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?"
)
_STD_DATETIME_RE = re.compile(
    r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})"
    r"(?:[\sT]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?"
    r"(Z|[+-]\d{2}:?\d{2})?)?"
)


def _normalize_timestamp(cs, raw_val, fallback_iso: str) -> tuple[str, int, bool]:
    """Normalize diverse date/time strings into (iso_str, ts_ms, is_explicit)."""
    def _fallback() -> tuple[str, int, bool]:
        if not fallback_iso:
            return "", 0, False
        return fallback_iso, cs.millis(fallback_iso), False

    if raw_val is None or isinstance(raw_val, bool):
        return _fallback()
    s = str(raw_val).strip()
    if not s or s == "0":
        return _fallback()

    # Epoch seconds / milliseconds
    if re.fullmatch(r"\d{9,13}(?:\.\d+)?", s):
        num = float(s)
        if num > 0:
            sec = num / 1000.0 if num >= 10**12 else num
            dt = datetime.fromtimestamp(sec, tz=_CST)
            iso = dt.isoformat(timespec="seconds")
            return iso, cs.millis(iso), True

    # Excel serial date number
    if re.fullmatch(r"\d{5}(?:\.\d+)?", s):
        num = float(s)
        if 25569 <= num <= 73050:
            dt = datetime(1899, 12, 30, tzinfo=_CST) + timedelta(days=num)
            iso = dt.isoformat(timespec="seconds")
            return iso, cs.millis(iso), True

    # Chinese date format: 2026年12月28日 12:30:00
    m_cn = _CN_DATETIME_RE.search(s)
    if m_cn:
        y, mo, d = int(m_cn.group(1)), int(m_cn.group(2)), int(m_cn.group(3))
        hh = int(m_cn.group(4) or 0)
        mm = int(m_cn.group(5) or 0)
        ss = int(m_cn.group(6) or 0)
        try:
            dt = datetime(y, mo, d, hh, mm, ss, tzinfo=_CST)
            iso = dt.isoformat(timespec="seconds")
            return iso, cs.millis(iso), True
        except ValueError:
            pass

    # Standard YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD with optional time & tz
    m_std = _STD_DATETIME_RE.search(s)
    if m_std:
        y, mo, d = int(m_std.group(1)), int(m_std.group(2)), int(m_std.group(3))
        hh = int(m_std.group(4) or 0)
        mm = int(m_std.group(5) or 0)
        ss = int(m_std.group(6) or 0)
        tz_raw = m_std.group(7)
        try:
            if tz_raw:
                tz_norm = "+00:00" if tz_raw == "Z" else re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", tz_raw)
                iso_cand = f"{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mm:02d}:{ss:02d}{tz_norm}"
                dt = datetime.fromisoformat(iso_cand)
            else:
                dt = datetime(y, mo, d, hh, mm, ss, tzinfo=_CST)
            iso = dt.isoformat(timespec="seconds")
            return iso, cs.millis(iso), True
        except ValueError:
            pass

    try:
        ms = cs.millis(s)
        return s, ms, True
    except Exception:
        return _fallback()


def _short_hash(text: str, length: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def _file_mtime_iso(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=_CST).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 1. Meituan (美团外卖与团购) — Voucher-Code Masking & Status Update Merge
# ---------------------------------------------------------------------------

_MEITUAN_CODE_KEY_EXACT = frozenset(
    {
        "code",
        "codes",
        "voucher_code",
        "voucher_codes",
        "vouchercode",
        "redemption_code",
        "redemption_codes",
        "redemptioncode",
        "redeem_code",
        "redeem_codes",
        "redeemcode",
        "verify_code",
        "verify_codes",
        "verifycode",
        "verification_code",
        "verification_codes",
        "verificationcode",
        "coupon_code",
        "coupon_codes",
        "couponcode",
        "exchange_code",
        "exchange_codes",
        "exchangecode",
        "consume_code",
        "consume_codes",
        "consumecode",
        "pickup_code",
        "pickup_codes",
        "pickupcode",
        "qr_code",
        "qrcode",
        "voucher_password",
        "voucherpassword",
        "voucher_pin",
        "voucherpin",
        "核销码",
        "券码",
        "兑换码",
        "消费码",
        "团购码",
        "团购券码",
        "美团券码",
        "美团券密码",
        "团购密码",
        "美团密码",
        "券密码",
        "验证码",
        "核销密码",
        "取餐码",
    }
)

_MEITUAN_CODE_TOKEN_PAT = (
    r"[A-Za-z0-9]{1,24}(?:(?:[\-_][A-Za-z0-9]{1,12})|(?:[ \t]+(?=[A-Z0-9]*\d)[A-Z0-9]{1,8})){0,6}"
)
_MEITUAN_OPEN_BR = r"[【\[\(（「『\"'<]?"
_MEITUAN_CLOSE_BR = r"[】\]\)）」』\"'>]?"
_MEITUAN_LABELED_CODE_RE = re.compile(
    r"(?:"
    r"(?P<cn_label>美团券密码|美团券码|团购券码|团购密码|美团密码|团购码|核销密码|核销码|券密码|券码|兑换码|消费码|验证码|取餐码)"
    r"(?:\s*(?:[:：=#]|是为|为|是)\s*|\s*)"
    r"|(?P<en_label>"
    r"redemption[\s_-]*codes?|voucher[\s_-]*codes?|redeem[\s_-]*codes?|"
    r"verify[\s_-]*codes?|verification[\s_-]*codes?|coupon[\s_-]*codes?|"
    r"exchange[\s_-]*codes?|consume[\s_-]*codes?|pickup[\s_-]*codes?|"
    r"voucher[\s_-]*password|voucher[\s_-]*pin"
    r")"
    r"(?:\s*(?:[:：=#]|is)\s*|\s+)"
    r")"
    r"(?P<open>"
    + _MEITUAN_OPEN_BR
    + r")\s*"
    r"(?P<val>"
    + _MEITUAN_CODE_TOKEN_PAT
    + r"(?:\s*[,，、;/]\s*"
    + _MEITUAN_CODE_TOKEN_PAT
    + r")*)"
    r"\s*(?P<close>"
    + _MEITUAN_CLOSE_BR
    + r")",
    re.IGNORECASE,
)

# Standalone grouped voucher digits (e.g., "1234 5678 9012" or "1234-5678-9012") on voucher lines
_MEITUAN_GROUPED_VOUCHER_RE = re.compile(
    r"(?<![A-Za-z0-9\-])\d{4}(?:[ \-]\d{4}){2,3}(?![A-Za-z0-9\-])"
)

_MEITUAN_STATUS_RANK = (
    (("待付款", "待支付", "unpaid", "pending_payment"), 10),
    (("已付款", "待接单", "待使用", "未使用", "生效中", "可用", "unused", "valid", "active"), 20),
    (("制作中", "配餐中", "配送中", "派送中", "骑手已接单", "delivering", "preparing"), 30),
    (("已送达", "已核销", "已使用", "已完成", "已开票", "已消费", "redeemed", "used", "completed", "delivered"), 40),
    (("退款中", "售后中", "refunding"), 50),
    (("已退款", "已取消", "已关闭", "已过期", "已作废", "refunded", "cancelled", "canceled", "expired"), 60),
)


def _meituan_status_rank(status: str) -> int:
    low = str(status or "").strip().lower()
    if not low:
        return 0
    for tokens, rank in _MEITUAN_STATUS_RANK:
        if any(tok in low for tok in tokens):
            return rank
    return 25


def _is_meituan_code_key(key: str) -> bool:
    camel_split = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key or "").strip())
    norm = re.sub(r"[\s\-]+", "_", camel_split.lower())
    if norm in _MEITUAN_CODE_KEY_EXACT:
        return True
    if any(
        w in norm
        for w in (
            "核销码",
            "券码",
            "兑换码",
            "消费码",
            "团购码",
            "团购密码",
            "美团密码",
            "券密码",
            "核销密码",
            "取餐码",
        )
    ):
        return True
    if any(
        w in norm
        for w in (
            "voucher_code",
            "redemption_code",
            "redeem_code",
            "coupon_code",
            "verify_code",
            "verification_code",
            "exchange_code",
            "consume_code",
            "pickup_code",
            "voucher_password",
            "voucher_pin",
        )
    ):
        return True
    return False


def _collect_meituan_explicit_codes(obj) -> list[str]:
    found: list[str] = []

    def _walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if _is_meituan_code_key(str(k)):
                    if isinstance(v, list):
                        for item in v:
                            if isinstance(item, dict):
                                _walk(item)
                            else:
                                s = str(item or "").strip()
                                if s and s != _REDACTED_VOUCHER:
                                    found.append(s)
                    elif isinstance(v, dict):
                        _walk(v)
                    else:
                        s = str(v or "").strip()
                        if s and s != _REDACTED_VOUCHER:
                            found.append(s)
                elif isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    _walk(item)

    _walk(obj)
    return found


def _redact_meituan_text(text: str, explicit_codes: list[str] | tuple[str, ...] = (), *, is_voucher_ctx: bool = False) -> tuple[str, int]:
    """Strictly mask all redemption/voucher codes in free text, returning (masked_text, redactions)."""
    if not text:
        return "", 0
    redactions = 0

    def _repl(match: re.Match) -> str:
        nonlocal redactions
        val = match.group("val").strip()
        if not val or val == _REDACTED_VOUCHER:
            return match.group(0)
        # Ensure value contains at least 4 alphanumeric chars (avoid redacting plain Chinese prose)
        alnum = re.sub(r"[^A-Za-z0-9]", "", val)
        if len(alnum) < 4:
            return match.group(0)
        redactions += 1
        label = match.group("cn_label") or match.group("en_label")
        open_br = match.group("open") or ""
        close_br = match.group("close") or ""
        trailing = "" if open_br else close_br
        return f"{label}：{_REDACTED_VOUCHER}{trailing}"

    out = _MEITUAN_LABELED_CODE_RE.sub(_repl, text)

    # Also scrub any explicit structured code value with boundary-aware regex
    for raw_code in explicit_codes:
        code_s = str(raw_code or "").strip()
        alnum_only = re.sub(r"[^A-Za-z0-9]", "", code_s)
        if len(alnum_only) < 4:
            continue
        parts = [p for p in re.split(r"[\s\-_]+", code_s) if p]
        patterns: list[str] = [re.escape(code_s)]
        if len(parts) > 1:
            patterns.append(r"[\s\-_]*".join(re.escape(p) for p in parts))
        if alnum_only != code_s:
            patterns.append(re.escape(alnum_only))
        for pat_str in dict.fromkeys(patterns):
            bound_re = re.compile(r"(?<![A-Za-z0-9])" + pat_str + r"(?![A-Za-z0-9])", re.IGNORECASE)
            out, cnt = bound_re.subn(_REDACTED_VOUCHER, out)
            redactions += cnt

    if is_voucher_ctx:
        def _repl_grouped(m: re.Match) -> str:
            nonlocal redactions
            redactions += 1
            return _REDACTED_VOUCHER

        out = _MEITUAN_GROUPED_VOUCHER_RE.sub(_repl_grouped, out)

    return out, redactions


def _extract_meituan_records_from_json(payload, default_type: str = "") -> list[tuple[dict, str]]:
    records: list[tuple[dict, str]] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                records.append((item, default_type))
        return records
    if isinstance(payload, dict):
        section_map = (
            ("takeout_orders", "外卖小票"),
            ("delivery_orders", "外卖小票"),
            ("receipts", "外卖小票"),
            ("vouchers", "团购券"),
            ("coupons", "团购券"),
            ("deals", "团购券"),
            ("group_buys", "团购券"),
            ("invoices", "电子发票"),
            ("orders", default_type),
            ("records", default_type),
            ("items", default_type),
            ("data", default_type),
            ("list", default_type),
        )
        matched_section = False
        for key, sec_type in section_map:
            val = payload.get(key)
            if isinstance(val, list):
                matched_section = True
                for item in val:
                    if isinstance(item, dict):
                        records.append((item, sec_type))
            elif isinstance(val, dict) and key == "data":
                nested = _extract_meituan_records_from_json(val, sec_type)
                if nested:
                    matched_section = True
                    records.extend(nested)
        if not matched_section:
            records.append((payload, default_type))
    return records


def _classify_meituan_type(rec: dict, hint: str = "") -> str:
    raw = str(_pick(rec, "type", "record_type", "order_type", "category", "类型", "业务类型") or hint).strip().lower()
    if any(k in raw for k in ("invoice", "发票", "开票")):
        return "电子发票"
    if any(k in raw for k in ("voucher", "coupon", "deal", "group", "团购", "到店", "代金券")):
        return "团购券"
    if any(k in raw for k in ("takeout", "delivery", "外卖", "小票", "闪送")):
        return "外卖小票"
    if _pick(rec, "invoice_no", "发票号", "发票号码", "开票日期"):
        return "电子发票"
    if _pick(rec, "voucher_id", "expiry_date", "valid_until", "有效期", "过期时间", "到期日") or _collect_meituan_explicit_codes(rec):
        return "团购券"
    return "外卖小票"


def _format_meituan_items(raw_items) -> str:
    if raw_items is None:
        return ""
    if isinstance(raw_items, str):
        return raw_items.strip()
    if isinstance(raw_items, list):
        parts = []
        for it in raw_items:
            if isinstance(it, dict):
                name = str(_pick(it, "name", "title", "dish", "item_name", "商品", "菜品") or "").strip()
                qty = _pick(it, "qty", "quantity", "count", "数量")
                price_cents = _parse_cents(_pick(it, "price", "paid_price", "amount", "金额", "单价"))
                seg = name
                if qty not in ("", None) and str(qty) != "1":
                    seg = f"{seg} x{qty}" if seg else f"x{qty}"
                if price_cents is not None:
                    seg = f"{seg} ({_format_cents(price_cents)})" if seg else _format_cents(price_cents)
                if seg:
                    parts.append(seg)
            else:
                s = str(it or "").strip()
                if s:
                    parts.append(s)
        return "、".join(parts)
    return str(raw_items).strip()


def meituan_sync(cs, scope: str = ""):
    """Offline importer for Meituan takeout receipts, group-buy vouchers & invoices."""
    files = _collect_local_files(cs, scope, "meituan", extra_exts=_RECEIPT_EXTRA_EXTS)
    now_iso = _now_iso()

    raw_records: list[tuple[dict, str, str]] = []
    for fpath in files:
        mtime = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson"):
            payload = _load_json_or_jsonl(cs, fpath)
            for rec, hint in _extract_meituan_records_from_json(payload):
                raw_records.append((rec, hint, mtime))
        elif suf == ".csv":
            for rec in _rows_to_dicts(_read_csv_rows(cs, fpath)):
                raw_records.append((rec, "", mtime))
        elif suf == ".xlsx":
            for rec, sname in _read_xlsx_dicts_with_sheet(cs, fpath):
                low_s = sname.lower()
                hint = "电子发票" if ("发票" in low_s or "invoice" in low_s) else ("团购券" if ("团购" in low_s or "voucher" in low_s or "coupon" in low_s) else "")
                raw_records.append((rec, hint, mtime))
        elif suf in (".ofd", ".xml"):
            for rec in _parse_c2_ofd_or_xml_record(cs, suf, _read_bytes_safe(cs, fpath), mtime):
                raw_records.append((rec, "电子发票" if rec.get("type") == "invoice" else "", mtime))
        elif suf == ".eml":
            kv, atts = _parse_c2_eml_bytes(cs, _read_bytes_safe(cs, fpath), mtime)
            att_recs = _ingest_c2_eml_attachments(cs, atts, kv.get("order_time") or mtime, _extract_meituan_records_from_json)
            for rec, hint in att_recs:
                raw_records.append((rec, hint, kv.get("order_time") or mtime))
            if kv and (not att_recs or _parse_cents(_pick(kv, "paid_amount", "实付", "实付金额", "金额")) is not None or _pick(kv, "order_id", "订单号", "券码", "核销码")):
                raw_records.append((kv, "", mtime))
        else:
            text = _read_text_safe(cs, fpath)
            for blk in _split_text_blocks(text):
                raw_records.append((_parse_kv_block(blk), "", mtime))

    merged: dict[str, dict] = {}
    merge_count = 0
    total_redactions = 0

    for seq, (rec, hint, fallback_ts) in enumerate(raw_records[:MAX_RECORDS]):
        if not isinstance(rec, dict):
            continue

        explicit_codes = _collect_meituan_explicit_codes(rec)
        rec_type = _classify_meituan_type(rec, hint)
        is_voucher = rec_type == "团购券"

        order_id = str(
            _pick(rec, "order_id", "voucher_id", "invoice_no", "id", "订单号", "团购单号", "券单号", "发票号", "发票号码")
            or ""
        ).strip()
        store = str(
            _pick(rec, "store", "store_name", "shop", "shop_name", "merchant", "seller", "门店", "商家", "店铺", "商户", "销方名称", "_heading")
            or ""
        ).strip()
        items_str = _format_meituan_items(
            _pick(rec, "items", "dishes", "package_name", "deal_title", "title", "product", "商品", "菜品", "套餐", "项目名称")
        )
        paid_cents = _parse_cents(
            _pick(rec, "paid_amount", "actual_paid", "pay_amount", "real_pay", "amount", "total_paid", "实付金额", "实付", "支付金额", "价税合计", "金额")
        )
        orig_cents = _parse_cents(_pick(rec, "original_amount", "original_price", "total_amount", "原价", "应付金额"))

        order_time_raw = _pick(rec, "order_time", "pay_time", "created_at", "time", "date", "下单时间", "支付时间", "购买时间")
        fulfill_raw = _pick(rec, "fulfillment_date", "fulfillment_time", "use_time", "used_at", "redeemed_at", "delivered_at", "completed_at", "invoice_date", "核销时间", "履约时间", "送达时间", "使用时间", "开票日期")
        expiry_raw = _pick(rec, "expiry_date", "valid_until", "expire_at", "expires_at", "有效期", "有效期至", "过期时间", "到期日")
        updated_raw = _pick(rec, "updated_at", "status_time", "event_time", "更新时间", "状态时间")
        status = str(_pick(rec, "status", "state", "订单状态", "券状态", "状态") or "").strip()

        notes_raw = str(
            _pick(rec, "notes", "remark", "memo", "body", "description", "detail", "raw_text", "备注", "详情", "说明", "_free_text")
            or ""
        ).strip()

        # Parse inline store/amount/dates if TXT free text only
        if not store and not items_str and not order_id and notes_raw:
            first_line = notes_raw.splitlines()[0].strip()
            store = first_line[:40]
        if paid_cents is None and notes_raw:
            m_amt = re.search(r"(?:实付|支付|合计|金额|价税合计)\s*[:：]?\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)", notes_raw)
            if m_amt:
                paid_cents = _parse_cents(m_amt.group(1))

        if not any((order_id, store, items_str, paid_cents is not None, notes_raw)):
            continue

        # Redact voucher/redemption codes from EVERY text field
        store_clean, r1 = _redact_meituan_text(store, explicit_codes, is_voucher_ctx=is_voucher)
        items_clean, r2 = _redact_meituan_text(items_str, explicit_codes, is_voucher_ctx=is_voucher)
        notes_clean, r3 = _redact_meituan_text(notes_raw, explicit_codes, is_voucher_ctx=is_voucher)
        has_redacted = bool(explicit_codes) or (r1 + r2 + r3 > 0)
        total_redactions += len(explicit_codes) + r1 + r2 + r3

        order_iso, order_ms, has_order_ts = _normalize_timestamp(cs, order_time_raw, fallback_ts)
        fulfill_iso, fulfill_ms, has_fulfill_ts = _normalize_timestamp(cs, fulfill_raw, "") if fulfill_raw else ("", 0, False)
        upd_source = updated_raw or (fulfill_iso if has_fulfill_ts else "") or order_time_raw
        upd_iso, upd_ms, has_upd_ts = _normalize_timestamp(cs, upd_source, order_iso)
        expiry_str = str(expiry_raw or "").strip()

        # Canonical merge key for status updates of same order/voucher
        norm_id = re.sub(r"\s+", "", order_id).upper()
        if norm_id:
            mkey = f"id:{norm_id}"
        else:
            day_key = order_iso[:10]
            amt_key = str(paid_cents) if paid_cents is not None else "na"
            mkey = f"fp:{_short_hash(f'{rec_type}|{store_clean.lower()}|{amt_key}|{day_key}|{items_clean.lower()}')}"

        status_rank = _meituan_status_rank(status)
        status_event = (upd_ms if has_upd_ts else order_ms, status_rank, seq, status)

        if mkey not in merged:
            merged[mkey] = {
                "mkey": mkey,
                "order_id": order_id,
                "rec_type": rec_type,
                "store": store_clean,
                "items": items_clean,
                "paid_cents": paid_cents,
                "orig_cents": orig_cents,
                "order_iso": order_iso,
                "order_ms": order_ms,
                "has_order_ts": has_order_ts,
                "fulfill_iso": fulfill_iso if has_fulfill_ts else "",
                "expiry_str": expiry_str,
                "latest_event": status_event,
                "status_events": [status_event] if status else [],
                "notes": [notes_clean] if notes_clean else [],
                "explicit_codes": list(dict.fromkeys(explicit_codes)),
                "has_redacted_code": has_redacted,
                "entry_iso": upd_iso if has_upd_ts else order_iso,
                "entry_ms": upd_ms if has_upd_ts else order_ms,
            }
        else:
            merge_count += 1
            cur = merged[mkey]
            if not cur["store"] and store_clean:
                cur["store"] = store_clean
            if len(items_clean) > len(cur["items"]):
                cur["items"] = items_clean
            if paid_cents is not None and (cur["paid_cents"] is None or paid_cents > 0):
                cur["paid_cents"] = paid_cents
            if orig_cents is not None and cur["orig_cents"] is None:
                cur["orig_cents"] = orig_cents
            if has_order_ts and (not cur["has_order_ts"] or order_ms < cur["order_ms"]):
                cur["order_iso"] = order_iso
                cur["order_ms"] = order_ms
                cur["has_order_ts"] = True
            if has_fulfill_ts and fulfill_iso:
                cur["fulfill_iso"] = fulfill_iso
            if expiry_str and not cur["expiry_str"]:
                cur["expiry_str"] = expiry_str
            if has_redacted:
                cur["has_redacted_code"] = True
            for ec in explicit_codes:
                if ec not in cur["explicit_codes"]:
                    cur["explicit_codes"].append(ec)
            if notes_clean and notes_clean not in cur["notes"]:
                cur["notes"].append(notes_clean)
            if status:
                cur["status_events"].append(status_event)

            # Determine newer status update cleanly by (timestamp, stage_rank, seq)
            prev_ms, prev_rank, prev_seq, _ = cur["latest_event"]
            new_ms, new_rank, new_seq, _ = status_event
            if (new_ms, new_rank, new_seq) >= (prev_ms, prev_rank, prev_seq):
                if status:
                    cur["latest_event"] = status_event
                if (upd_ms if has_upd_ts else order_ms) >= cur["entry_ms"]:
                    cur["entry_iso"] = upd_iso if has_upd_ts else order_iso
                    cur["entry_ms"] = upd_ms if has_upd_ts else order_ms

    if not merged:
        raise cs.Failure("empty")

    all_explicit_codes: list[str] = []
    for item in merged.values():
        for ec in item["explicit_codes"]:
            if ec not in all_explicit_codes:
                all_explicit_codes.append(ec)

    rows = []
    type_counts: dict[str, int] = defaultdict(int)
    total_paid_cents = 0

    for item in merged.values():
        type_counts[item["rec_type"]] += 1
        if item["paid_cents"] is not None:
            total_paid_cents += item["paid_cents"]

        sorted_events = sorted(item["status_events"], key=lambda ev: (ev[0], ev[1], ev[2]))
        ordered_statuses: list[str] = []
        for _, _, _, st in sorted_events:
            if st and (not ordered_statuses or ordered_statuses[-1] != st):
                ordered_statuses.append(st)
        cur_status = ordered_statuses[-1] if ordered_statuses else item["latest_event"][3]
        lines = [
            "来源：美团本地离线导入（零联网、零爬虫）",
            f"单据类型：{item['rec_type']}",
        ]
        if item["order_id"]:
            lines.append(f"脱敏单号：{_mask_order_id(item['order_id'])}")
        if item["store"]:
            lines.append(f"门店/商家：{item['store']}")
        if item["items"]:
            lines.append(f"商品/套餐：{item['items']}")
        if item["paid_cents"] is not None:
            amt_line = f"实付金额：{_format_cents(item['paid_cents'])}"
            if item["orig_cents"] is not None and item["orig_cents"] > item["paid_cents"]:
                amt_line += f"（原价 {_format_cents(item['orig_cents'])}）"
            lines.append(amt_line)
        lines.append(f"下单/支付时间：{item['order_iso']}")
        if item["fulfill_iso"]:
            lines.append(f"履约/核销/开票时间：{item['fulfill_iso']}")
        if item["expiry_str"]:
            lines.append(f"有效期：{item['expiry_str']}")
        if cur_status:
            lines.append(f"当前状态：{cur_status}")
        if len(ordered_statuses) > 1:
            lines.append("状态变更记录：" + " -> ".join(ordered_statuses))
        if item["has_redacted_code"]:
            lines.append(f"核销码/券码：{_REDACTED_VOUCHER}")
        if item["notes"]:
            lines.append("备注/详情：\n" + "\n".join(item["notes"]))

        # Final defense-in-depth redaction pass across assembled title and body,
        # passing accumulated explicit_codes across ALL merged records!
        scrub_codes = list(item["explicit_codes"])
        for ec in all_explicit_codes:
            alnum_ec = re.sub(r"[^A-Za-z0-9]", "", ec)
            if ec not in scrub_codes and not re.fullmatch(r"(?:19|20)\d{2}", alnum_ec):
                scrub_codes.append(ec)
        raw_title = f"美团{item['rec_type']} · {item['store'] or item['items'] or _mask_order_id(item['order_id'])}"
        if item["paid_cents"] is not None:
            raw_title += f" ({_format_cents(item['paid_cents'])})"
        safe_title, extra_r1 = _redact_meituan_text(
            raw_title,
            scrub_codes,
            is_voucher_ctx=(item["rec_type"] == "团购券"),
        )
        safe_body, extra_r2 = _redact_meituan_text(
            "\n".join(lines),
            scrub_codes,
            is_voucher_ctx=(item["rec_type"] == "团购券"),
        )
        total_redactions += extra_r1 + extra_r2

        entry_key = f"meituan:rec:{_short_hash(item['mkey'])}"
        rows.append(cs.entry(entry_key, item["entry_iso"], safe_title, safe_body, mine=1))

    breakdown = "、".join(f"{k} {v} 条" for k, v in sorted(type_counts.items()))
    summary_lines = [
        "来源模式：美团本地离线导入（纯本地解析，零账号登录、零抓取）",
        f"扫描文件数：{len(files)} 个",
        f"归档记录数：{len(rows)} 条（{breakdown}）",
        f"累计实付金额：{_format_cents(total_paid_cents)}",
        f"状态更新合并：{merge_count} 次",
        f"核销码安全脱敏：已隐藏 {total_redactions} 处敏感券码（统一替换为 {_REDACTED_VOUCHER}）",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry("meituan:summary", now_iso, "美团外卖与团购 · 本地导入汇总", "\n".join(summary_lines), mine=1)
    return [summary] + rows


# ---------------------------------------------------------------------------
# 2. Ele.me & Taobao Flash (饿了么与淘宝闪购) — Channel Labeling & Near-Dup Guard
# ---------------------------------------------------------------------------

_ELEME_CHANNEL_TAOBAO_HINTS = (
    "淘宝闪购",
    "闪购",
    "小时达",
    "淘宝小时达",
    "taobao_flash",
    "taobao-flash",
    "taobao flash",
    "tb_flash",
    "tbflash",
    "taobao",
)
_ELEME_CHANNEL_ELEME_HINTS = (
    "饿了么",
    "eleme",
    "ele.me",
    "蜂鸟",
)


def _detect_eleme_channel(rec: dict, container_hint: str = "", filename_hint: str = "") -> str:
    raw = " ".join(
        str(x or "")
        for x in (
            _pick(rec, "channel", "source_channel", "source", "platform", "app", "渠道", "来源", "平台", "订单来源"),
            container_hint,
        )
    ).strip().lower()
    if any(tok in raw for tok in _ELEME_CHANNEL_TAOBAO_HINTS):
        return "淘宝闪购"
    if any(tok in raw for tok in _ELEME_CHANNEL_ELEME_HINTS):
        return "饿了么"

    # Secondary hint from order_id prefix, notes, or filename
    sec_blob = " ".join(
        str(x or "").strip()
        for x in (
            _pick(rec, "order_id", "订单号"),
            _pick(rec, "notes", "remark", "备注", "_free_text", "_heading"),
            filename_hint,
        )
        if str(x or "").strip()
    ).strip().lower()
    if any(tok in sec_blob for tok in _ELEME_CHANNEL_TAOBAO_HINTS) or sec_blob.startswith("tb"):
        return "淘宝闪购"
    return "饿了么"


def _extract_eleme_records_from_json(payload) -> list[tuple[dict, str]]:
    out: list[tuple[dict, str]] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                out.append((item, ""))
        return out
    if isinstance(payload, dict):
        sec_map = (
            ("eleme_orders", "饿了么"),
            ("eleme", "饿了么"),
            ("taobao_flash_orders", "淘宝闪购"),
            ("taobao_flash", "淘宝闪购"),
            ("flash_orders", "淘宝闪购"),
            ("orders", ""),
            ("records", ""),
            ("items", ""),
            ("list", ""),
            ("data", ""),
        )
        matched = False
        for k, hint in sec_map:
            val = payload.get(k)
            if isinstance(val, list):
                matched = True
                for item in val:
                    if isinstance(item, dict):
                        out.append((item, hint))
            elif isinstance(val, dict) and k == "data":
                nested = _extract_eleme_records_from_json(val)
                if nested:
                    matched = True
                    out.extend(nested)
        if not matched:
            out.append((payload, ""))
    return out


def eleme_sync(cs, scope: str = ""):
    """Offline importer for Ele.me & Taobao Flash orders with near-duplicate alerting."""
    files = _collect_local_files(cs, scope, "eleme", extra_exts=_RECEIPT_EXTRA_EXTS)
    now_iso = _now_iso()

    raw_items: list[tuple[dict, str, str, str]] = []
    for fpath in files:
        mtime = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson"):
            payload = _load_json_or_jsonl(cs, fpath)
            for rec, hint in _extract_eleme_records_from_json(payload):
                raw_items.append((rec, hint, fpath.name, mtime))
        elif suf == ".csv":
            for rec in _rows_to_dicts(_read_csv_rows(cs, fpath)):
                raw_items.append((rec, "", fpath.name, mtime))
        elif suf == ".xlsx":
            for rec, sname in _read_xlsx_dicts_with_sheet(cs, fpath):
                raw_items.append((rec, sname, fpath.name, mtime))
        elif suf in (".ofd", ".xml"):
            for rec in _parse_c2_ofd_or_xml_record(cs, suf, _read_bytes_safe(cs, fpath), mtime):
                raw_items.append((rec, "", fpath.name, mtime))
        elif suf == ".eml":
            kv, atts = _parse_c2_eml_bytes(cs, _read_bytes_safe(cs, fpath), mtime)
            att_recs = _ingest_c2_eml_attachments(cs, atts, kv.get("order_time") or mtime, _extract_eleme_records_from_json)
            for rec, hint in att_recs:
                raw_items.append((rec, hint, fpath.name, kv.get("order_time") or mtime))
            if kv and (not att_recs or _parse_cents(_pick(kv, "paid_amount", "实付", "实付金额", "金额")) is not None or _pick(kv, "order_id", "订单号")):
                raw_items.append((kv, "", fpath.name, mtime))
        else:
            for blk in _split_text_blocks(_read_text_safe(cs, fpath)):
                raw_items.append((_parse_kv_block(blk), "", fpath.name, mtime))

    # Step 1: Parse and deduplicate EXACT (channel, order_id) matches
    exact_by_id: dict[tuple[str, str], dict] = {}
    records: list[dict] = []
    exact_dups_skipped = 0

    for seq, (rec, c_hint, fname, fallback_ts) in enumerate(raw_items[:MAX_RECORDS]):
        if not isinstance(rec, dict):
            continue
        channel = _detect_eleme_channel(rec, c_hint, fname)
        order_id = str(_pick(rec, "order_id", "id", "trade_no", "订单号", "交易单号") or "").strip()
        store = str(_pick(rec, "store", "store_name", "shop", "shop_name", "merchant", "门店", "商家", "店铺", "_heading") or "").strip()
        items_str = _format_meituan_items(_pick(rec, "items", "dishes", "products", "title", "商品", "菜品", "订单内容"))
        paid_cents = _parse_cents(
            _pick(rec, "paid_amount", "actual_paid", "pay_amount", "amount", "total_paid", "实付金额", "实付", "支付金额", "金额")
        )
        time_raw = _pick(rec, "order_time", "pay_time", "created_at", "time", "date", "下单时间", "支付时间", "交易时间")
        status = str(_pick(rec, "status", "state", "订单状态", "状态") or "").strip()
        notes = str(_pick(rec, "notes", "remark", "备注", "_free_text") or "").strip()

        if paid_cents is None and notes:
            m_amt = re.search(r"(?:实付|支付|金额|合计)\s*[:：]?\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)", notes)
            if m_amt:
                paid_cents = _parse_cents(m_amt.group(1))
        if not store and not items_str and not order_id and notes:
            store = notes.splitlines()[0].strip()[:40]
        if not any((order_id, store, items_str, paid_cents is not None, notes)):
            continue

        order_iso, order_ms, has_ts = _normalize_timestamp(cs, time_raw, fallback_ts)
        norm_oid = re.sub(r"\s+", "", order_id).upper()

        parsed = {
            "seq": seq,
            "channel": channel,
            "order_id": order_id,
            "norm_oid": norm_oid,
            "store": store,
            "items": items_str,
            "paid_cents": paid_cents,
            "order_iso": order_iso,
            "order_ms": order_ms,
            "has_ts": has_ts,
            "status": status,
            "notes": [notes] if notes else [],
            "near_dup_refs": [],
        }

        if norm_oid:
            dedup_key = (channel, norm_oid)
            if dedup_key in exact_by_id:
                exact_dups_skipped += 1
                existing = exact_by_id[dedup_key]
                if not existing["store"] and store:
                    existing["store"] = store
                if len(items_str) > len(existing["items"]):
                    existing["items"] = items_str
                if paid_cents is not None and existing["paid_cents"] is None:
                    existing["paid_cents"] = paid_cents
                if status:
                    existing["status"] = status
                if notes and notes not in existing["notes"]:
                    existing["notes"].append(notes)
                continue
            exact_by_id[dedup_key] = parsed
            records.append(parsed)
        else:
            records.append(parsed)

    if not records:
        raise cs.Failure("empty")

    # Step 2: Detect near-duplicates (no matching order_id OR different source channel,
    # amount within ¥1.00 (100 cents exact!) AND timestamp within 10 minutes). Keep BOTH entries & warn!
    near_dup_pairs = 0
    ten_min_ms = 10 * 60 * 1000
    for i in range(len(records)):
        a = records[i]
        if a["paid_cents"] is None or not a["has_ts"]:
            continue
        for j in range(i + 1, len(records)):
            b = records[j]
            if b["paid_cents"] is None or not b["has_ts"]:
                continue
            # If they already had identical (channel, norm_oid), Step 1 merged them.
            # So here either order_id doesn't match (or missing) OR channels differ.
            cents_diff = abs(a["paid_cents"] - b["paid_cents"])
            time_diff = abs(a["order_ms"] - b["order_ms"])
            if cents_diff <= 100 and time_diff <= ten_min_ms:
                near_dup_pairs += 1
                ref_b = f"{b['channel']} · {b['store'] or '未知门店'} · {_format_cents(b['paid_cents'])} · {b['order_iso']}"
                ref_a = f"{a['channel']} · {a['store'] or '未知门店'} · {_format_cents(a['paid_cents'])} · {a['order_iso']}"
                if ref_b not in a["near_dup_refs"]:
                    a["near_dup_refs"].append(ref_b)
                if ref_a not in b["near_dup_refs"]:
                    b["near_dup_refs"].append(ref_a)

    rows = []
    ch_counts: dict[str, int] = defaultdict(int)
    ch_totals_cents: dict[str, int] = defaultdict(int)

    for idx, rec in enumerate(records):
        ch = rec["channel"]
        ch_counts[ch] += 1
        if rec["paid_cents"] is not None:
            ch_totals_cents[ch] += rec["paid_cents"]

        lines = [
            "来源：外卖与闪购本地离线导入（零联网、零爬虫）",
            f"来源渠道：{ch}",
        ]
        if rec["order_id"]:
            lines.append(f"脱敏订单号：{_mask_order_id(rec['order_id'])}")
        else:
            lines.append("脱敏订单号：未提供订单号")
        if rec["store"]:
            lines.append(f"门店：{rec['store']}")
        if rec["items"]:
            lines.append(f"商品：{rec['items']}")
        if rec["paid_cents"] is not None:
            lines.append(f"实付金额：{_format_cents(rec['paid_cents'])}")
        lines.append(f"下单时间：{rec['order_iso']}")
        if rec["status"]:
            lines.append(f"状态：{rec['status']}")
        if rec["notes"]:
            lines.append("备注：" + " | ".join(rec["notes"]))
        if rec["near_dup_refs"]:
            for ref in rec["near_dup_refs"]:
                lines.append(f"风险提示：{_ELEME_NEAR_DUP_WARN}（关联记录：{ref}）")

        title = f"[{ch}] {rec['store'] or rec['items'] or _mask_order_id(rec['order_id']) or '外卖订单'}"
        if rec["paid_cents"] is not None:
            title += f" · {_format_cents(rec['paid_cents'])}"
        if rec["near_dup_refs"]:
            title += " [待确认疑似重复]"

        if rec["norm_oid"]:
            oid_key = "{}:{}".format(ch, rec["norm_oid"])
            ekey = f"eleme:ord:{_short_hash(oid_key)}"
        else:
            noid_key = "{}:noid:{}:{}:{}:{}".format(
                ch, idx, rec["order_iso"], rec["paid_cents"], rec["store"]
            )
            ekey = f"eleme:ord:{_short_hash(noid_key)}"
        rows.append(cs.entry(ekey, rec["order_iso"], title, "\n".join(lines), mine=1))

    summary_lines = [
        "来源模式：饿了么 / 淘宝闪购本地离线导入（纯本地解析，零登录）",
        f"扫描文件数：{len(files)} 个",
        f"饿了么订单：{ch_counts['饿了么']} 单（合计 {_format_cents(ch_totals_cents['饿了么'])}）",
        f"淘宝闪购订单：{ch_counts['淘宝闪购']} 单（合计 {_format_cents(ch_totals_cents['淘宝闪购'])}）",
        f"同渠道精确订单号去重：{exact_dups_skipped} 条",
    ]
    if near_dup_pairs:
        summary_lines.append(
            f"防重复记账提醒：发现 {near_dup_pairs} 组疑似跨渠道/无单号近时重复订单"
            f"（金额差≤¥1 且时间差≤10分钟），已全部保留并标记「{_ELEME_NEAR_DUP_WARN}」，"
            "请人工核对后再计入总消费。"
        )
    else:
        summary_lines.append("防重复记账提醒：未发现跨渠道/无单号近时疑似重复订单。")
    summary_lines.append(f"导入时间：{now_iso}")

    summary = cs.entry("eleme:summary", now_iso, "饿了么与淘宝闪购 · 本地导入汇总", "\n".join(summary_lines), mine=1)
    return [summary] + rows


# ---------------------------------------------------------------------------
# 3. Dianping (大众点评探店收藏) — Normalized (city, store_branch_name) Dedup
# ---------------------------------------------------------------------------

_DP_URL_RE = re.compile(r"https?://[^\s，。,；;】\]）)\"'<>]+", re.IGNORECASE)
_DP_CITY_FROM_ADDR_RE = re.compile(r"^([\u4e00-\u9fa5]{2,6}?)(?:市|特别行政区)")
_DP_BRACKET_TITLE_RE = re.compile(r"[【\[]([^】\]]{2,80})[】\]]")


def _normalize_city(city: str, address: str = "") -> tuple[str, str]:
    """Return (display_city, norm_city_key)."""
    raw = str(city or "").strip()
    if not raw and address:
        m = _DP_CITY_FROM_ADDR_RE.match(str(address).strip())
        if m:
            raw = m.group(1)
    if not raw:
        return "未知城市", "unknown"
    display = raw.strip()
    norm = re.sub(r"[\s]+", "", display).lower()
    if len(norm) >= 3 and norm.endswith("市"):
        norm = norm[:-1]
    elif norm.endswith("特别行政区"):
        norm = norm[:-5]
    if display.endswith("市") and len(display) >= 3:
        display = display[:-1]
    return display, norm


def _normalize_branch_name(store_name: str, branch_name: str = "") -> tuple[str, str]:
    """Return (display_store_branch, norm_store_branch_key)."""
    s = str(store_name or "").strip()
    b = str(branch_name or "").strip()
    if b and b.lower() not in s.lower():
        display = f"{s}({b})" if s else b
    else:
        display = s or b
    # Normalize full-width parens, spaces, middle dots, hyphens, case
    norm = display.replace("（", "(").replace("）", ")").replace("【", "(").replace("】", ")")
    norm = re.sub(r"[\s·•・\-—_]+", "", norm).lower()
    return display, norm


def _extract_dianping_records_from_json(payload) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for k in ("stores", "shops", "places", "bookmarks", "favorites", "recommendations", "records", "items", "list", "data"):
            val = payload.get(k)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
            if isinstance(val, dict) and k == "data":
                nested = _extract_dianping_records_from_json(val)
                if nested:
                    return nested
        return [payload]
    return []


def _parse_dianping_text_block(block: str) -> dict:
    rec = _parse_kv_block(block)
    raw = block.strip()
    # Extract URLs anywhere in block
    urls = [_sanitize_url(u) for u in _DP_URL_RE.findall(raw)]
    urls = [u for u in urls if u]
    if urls and not _pick(rec, "url", "link", "share_url", "链接", "分享链接"):
        rec["url"] = urls[0]
    if len(urls) > 1:
        rec["_extra_urls"] = urls[1:]

    # Extract 【店名(分店)】 pattern commonly found in Dianping share text
    if not _pick(rec, "store_branch_name", "store_name", "shop_name", "name", "门店", "店名", "_heading"):
        m_br = _DP_BRACKET_TITLE_RE.search(raw)
        if m_br:
            rec["store_name"] = m_br.group(1).strip()
        else:
            first_line = _DP_URL_RE.sub("", raw.splitlines()[0]).strip(" -•*·:：")
            if first_line:
                rec["store_name"] = first_line[:60]

    # Extract inline 地址：...
    if not _pick(rec, "address", "addr", "地址"):
        m_addr = re.search(r"地址\s*[:：]\s*([^\n]+)", raw)
        if m_addr:
            addr_clean = _DP_URL_RE.sub("", m_addr.group(1)).strip()
            if addr_clean:
                rec["address"] = addr_clean

    # Extract inline 人均
    if not _pick(rec, "avg_price", "per_capita", "人均"):
        m_avg = re.search(r"人均\s*[:：]?\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)", raw)
        if m_avg:
            rec["avg_price"] = m_avg.group(1)

    return rec


def dianping_sync(cs, scope: str = ""):
    """Offline importer for personal Dianping store recommendations & tasting notes."""
    files = _collect_local_files(cs, scope, "dianping")
    now_iso = _now_iso()

    raw_items: list[tuple[dict, str]] = []
    for fpath in files:
        mtime = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson"):
            payload = _load_json_or_jsonl(cs, fpath)
            for rec in _extract_dianping_records_from_json(payload):
                raw_items.append((rec, mtime))
        elif suf == ".csv":
            for rec in _rows_to_dicts(_read_csv_rows(cs, fpath)):
                raw_items.append((rec, mtime))
        elif suf == ".xlsx":
            for rec, _ in _read_xlsx_dicts_with_sheet(cs, fpath):
                raw_items.append((rec, mtime))
        else:
            for blk in _split_text_blocks(_read_text_safe(cs, fpath)):
                raw_items.append((_parse_dianping_text_block(blk), mtime))

    dedup_map: dict[tuple[str, str], dict] = {}
    dups_merged = 0

    for rec, fallback_ts in raw_items[:MAX_RECORDS]:
        if not isinstance(rec, dict):
            continue
        store_raw = str(
            _pick(rec, "store_branch_name", "store_name", "shop_name", "store", "shop", "name", "title", "门店", "店名", "商户名", "_heading")
            or ""
        ).strip()
        branch_raw = str(_pick(rec, "branch_name", "branch", "分店", "分店名") or "").strip()
        address = str(_pick(rec, "address", "addr", "location", "地址", "门店地址") or "").strip()
        city_raw = str(_pick(rec, "city", "城市") or "").strip()

        display_store, norm_store = _normalize_branch_name(store_raw, branch_raw)
        if not norm_store:
            continue
        display_city, norm_city = _normalize_city(city_raw, address)

        category = str(_pick(rec, "category", "cuisine", "tag", "品类", "菜系", "分类") or "").strip()
        avg_price_cents = _parse_cents(_pick(rec, "avg_price", "per_capita", "price", "人均", "人均消费"))
        my_rating = str(_pick(rec, "my_rating", "rating", "score", "个人评分", "评分") or "").strip()
        visit_status = str(_pick(rec, "status", "visit_status", "打卡状态", "状态") or "").strip()

        raw_dishes = _pick(rec, "recommended_dishes", "dishes", "must_try", "推荐菜", "必点菜")
        dishes: list[str] = []
        if isinstance(raw_dishes, list):
            dishes = [str(d).strip() for d in raw_dishes if str(d).strip()]
        elif isinstance(raw_dishes, str) and raw_dishes.strip():
            dishes = [d.strip() for d in re.split(r"[,，、;；/]+", raw_dishes) if d.strip()]

        note = str(
            _pick(rec, "tasting_notes", "notes", "personal_notes", "comment", "review", "note", "探店笔记", "品鉴笔记", "我的笔记", "个人备注", "备注")
            or ""
        ).strip()
        if not note and rec.get("_free_text"):
            cleaned_free = _DP_URL_RE.sub("", str(rec["_free_text"])).strip()
            cleaned_free = _DP_BRACKET_TITLE_RE.sub("", cleaned_free).strip()
            if cleaned_free and cleaned_free != display_store:
                note = cleaned_free

        # Security P2: Redact +86 / 11-digit phones in note/address/store
        note = _redact_phones(note)
        address = _redact_phones(address)
        display_store = _redact_phones(display_store)

        urls: list[str] = []
        primary_u = _sanitize_url(str(_pick(rec, "url", "link", "share_url", "shop_url", "链接", "分享链接", "原始链接") or ""))
        if primary_u:
            urls.append(primary_u)
        for eu in rec.get("_extra_urls") or []:
            cu = _sanitize_url(str(eu))
            if cu and cu not in urls:
                urls.append(cu)
        for found_u in _DP_URL_RE.findall(note):
            cu = _sanitize_url(found_u)
            if cu and cu not in urls:
                urls.append(cu)

        ts_raw = _pick(rec, "visited_at", "saved_at", "created_at", "date", "time", "打卡日期", "收藏时间", "时间")
        ts_iso, ts_ms, _ = _normalize_timestamp(cs, ts_raw, fallback_ts)

        dkey = (norm_city, norm_store)
        if dkey not in dedup_map:
            dedup_map[dkey] = {
                "city": display_city,
                "store": display_store,
                "address": address,
                "category": category,
                "avg_price_cents": avg_price_cents,
                "my_rating": my_rating,
                "visit_status": visit_status,
                "dishes": list(dict.fromkeys(dishes)),
                "notes": [note] if note else [],
                "urls": urls,
                "ts_iso": ts_iso,
                "ts_ms": ts_ms,
            }
        else:
            dups_merged += 1
            cur = dedup_map[dkey]
            if len(address) > len(cur["address"]):
                cur["address"] = address
            if not cur["category"] and category:
                cur["category"] = category
            if cur["avg_price_cents"] is None and avg_price_cents is not None:
                cur["avg_price_cents"] = avg_price_cents
            if not cur["my_rating"] and my_rating:
                cur["my_rating"] = my_rating
            if not cur["visit_status"] and visit_status:
                cur["visit_status"] = visit_status
            for d in dishes:
                if d not in cur["dishes"]:
                    cur["dishes"].append(d)
            if note and note not in cur["notes"]:
                cur["notes"].append(note)
            for u in urls:
                if u not in cur["urls"]:
                    cur["urls"].append(u)
            if ts_ms > cur["ts_ms"]:
                cur["ts_iso"] = ts_iso
                cur["ts_ms"] = ts_ms

    if not dedup_map:
        raise cs.Failure("empty")

    rows = []
    cities = set()
    for (ncity, nstore), item in dedup_map.items():
        cities.add(item["city"])
        lines = [
            "来源：个人本地探店分享/收藏归档（零评论抓取，仅保存用户本人整理记录）",
            f"城市：{item['city']}",
            f"门店：{item['store']}",
        ]
        if item["category"]:
            lines.append(f"品类：{item['category']}")
        if item["address"]:
            lines.append(f"地址：{item['address']}")
        if item["avg_price_cents"] is not None:
            lines.append(f"人均：{_format_cents(item['avg_price_cents'])}")
        if item["visit_status"]:
            lines.append(f"状态：{item['visit_status']}")
        if item["my_rating"]:
            lines.append(f"个人评分：{item['my_rating']}")
        if item["dishes"]:
            lines.append("推荐菜：" + "、".join(item["dishes"]))
        if item["notes"]:
            lines.append("个人品鉴笔记：\n" + "\n".join(item["notes"]))
        if item["urls"]:
            lines.append(f"原始链接（供手动核验）：{item['urls'][0]}")
            for extra_u in item["urls"][1:]:
                lines.append(f"附加链接：{extra_u}")
        lines.append(f"记录时间：{item['ts_iso']}")

        title = f"大众点评 · [{item['city']}] {item['store']}"
        ekey = f"dianping:spot:{_short_hash(f'{ncity}|{nstore}')}"
        rows.append(cs.entry(ekey, item["ts_iso"], title, "\n".join(lines), mine=1))

    summary_lines = [
        "来源模式：大众点评探店收藏本地离线整理（零爬虫、零登录、保留原始链接供手动核验）",
        f"扫描文件数：{len(files)} 个",
        f"覆盖城市：{len(cities)} 个（{'、'.join(sorted(cities)[:12])}）",
        f"唯一门店数：{len(rows)} 家（按标准化城市+门店分店名合并重复 {dups_merged} 条）",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry("dianping:summary", now_iso, "大众点评探店收藏 · 本地整理汇总", "\n".join(summary_lines), mine=1)
    return [summary] + rows


# ---------------------------------------------------------------------------
# 4. Dewu (得物订单与鉴别) — (sku_code, size, purchase_time) Cert Linkage
# ---------------------------------------------------------------------------

def _norm_dewu_sku(sku: str) -> str:
    return re.sub(r"[\s]+", "", str(sku or "").strip()).upper()


def _norm_dewu_size(size: str) -> str:
    s = str(size or "").strip()
    if not s:
        return ""
    s_clean = re.sub(r"^(?:EU|EUR|FR|CN|CHN|码数|尺码)\s*[:：]?\s*", "", s, flags=re.IGNORECASE)
    s_clean = re.sub(r"(?:码|号)$", "", s_clean).strip()
    # Normalize trailing .0 on numeric shoe sizes (e.g. 42.0 -> 42)
    m_num = re.fullmatch(r"(\d+(?:\.\d+)?)", s_clean)
    if m_num:
        val = float(m_num.group(1))
        return str(int(val)) if val.is_integer() else f"{val:g}"
    return re.sub(r"\s+", "", s_clean).upper()


def _extract_dewu_records_from_json(payload) -> list[tuple[dict, str]]:
    out: list[tuple[dict, str]] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                out.append((item, ""))
        return out
    if isinstance(payload, dict):
        sec_map = (
            ("orders", "order"),
            ("purchases", "order"),
            ("certificates", "certificate"),
            ("authentications", "certificate"),
            ("certs", "certificate"),
            ("auth_certificates", "certificate"),
            ("records", ""),
            ("items", ""),
            ("list", ""),
            ("data", ""),
        )
        matched = False
        for k, kind_hint in sec_map:
            val = payload.get(k)
            if isinstance(val, list):
                matched = True
                for item in val:
                    if isinstance(item, dict):
                        out.append((item, kind_hint))
            elif isinstance(val, dict) and k == "data":
                nested = _extract_dewu_records_from_json(val)
                if nested:
                    matched = True
                    out.extend(nested)
        if not matched:
            out.append((payload, ""))
    return out


def _dewu_cert_fields(rec: dict) -> dict:
    """Extract inline certificate fields from either flat keys or nested certificate dict."""
    nested = None
    for nk in ("certificate", "auth_certificate", "auth", "authentication", "鉴别证书"):
        val = rec.get(nk)
        if isinstance(val, dict):
            nested = val
            break
    src = nested if nested is not None else rec
    cert_id = str(_pick(src, "cert_id", "certificate_no", "auth_id", "鉴别编号", "鉴定编号", "证书编号", "鉴别单号", "鉴定单号") or "").strip()
    if not cert_id and nested is not None:
        cert_id = str(_pick(rec, "cert_id", "certificate_no", "auth_id", "鉴别编号", "鉴定编号", "证书编号", "鉴别单号", "鉴定单号") or "").strip()
    verdict_raw = _pick(
        src,
        "verdict",
        "auth_result",
        "certificate_result",
        "auth_verdict",
        "result",
        "鉴别结果",
        "鉴定结果",
        "鉴别结论",
        "鉴定结论",
        "原版结论",
        "结论",
    )
    if verdict_raw in (None, "") and nested is not None:
        verdict_raw = _pick(
            rec,
            "verdict",
            "auth_result",
            "certificate_result",
            "auth_verdict",
            "result",
            "鉴别结果",
            "鉴定结果",
            "鉴别结论",
            "鉴定结论",
            "原版结论",
            "结论",
        )
    verdict = str(verdict_raw).strip() if verdict_raw not in (None, "") else ""
    auth_time_raw = _pick(src, "auth_time", "verified_at", "issued_at", "鉴别时间", "鉴定时间", "签发时间")
    if not auth_time_raw and nested is not None:
        auth_time_raw = _pick(rec, "auth_time", "verified_at", "issued_at", "鉴别时间", "鉴定时间", "签发时间")
    authenticator = str(_pick(src, "authenticator", "agency", "鉴别师", "鉴别机构") or "").strip()
    if not authenticator and nested is not None:
        authenticator = str(_pick(rec, "authenticator", "agency", "鉴别师", "鉴别机构") or "").strip()
    has_cert = bool(cert_id or verdict or auth_time_raw or authenticator or nested is not None)
    return {
        "has_cert": has_cert,
        "cert_id": cert_id,
        "verdict": verdict,
        "auth_time_raw": auth_time_raw,
        "authenticator": authenticator,
    }


def _classify_dewu_record(rec: dict, hint: str = "") -> str:
    cert_info = _dewu_cert_fields(rec)
    has_cert = cert_info["has_cert"]
    if hint == "certificate":
        return "certificate"
    if hint == "order":
        return "combined" if has_cert else "order"

    raw = str(_pick(rec, "record_type", "type", "类型", "单据类型") or "").strip().lower()
    if any(t in raw for t in ("cert", "auth", "鉴别", "证书")):
        return "certificate"
    if any(t in raw for t in ("order", "purchase", "订单")):
        return "combined" if has_cert else "order"

    has_price = _parse_cents(_pick(rec, "paid_amount", "price", "actual_paid", "成交价", "实付金额", "价格")) is not None
    if has_price and has_cert:
        return "combined"
    if has_cert and not has_price:
        return "certificate"
    return "order"


def _dewu_matches_platform(rec: dict) -> bool:
    raw_p = str(_pick(rec, "platform", "source_platform", "平台", "来源平台") or "").strip().lower()
    if not raw_p:
        return True
    if any(t in raw_p for t in ("dewu", "poizon", "得物", "毒")):
        return True
    for foreign in ("taobao", "tmall", "淘宝", "天猫", "jd", "京东", "pdd", "pinduoduo", "拼多多", "xianyu", "闲鱼", "vipshop", "唯品会", "meituan", "美团", "eleme", "饿了么"):
        if foreign in raw_p:
            return False
    return True


def dewu_sync(cs, scope: str = ""):
    """Offline importer for Dewu orders & verbatim authentication certificates."""
    files = _collect_local_files(cs, scope, "dewu")
    now_iso = _now_iso()

    raw_items: list[tuple[dict, str, str]] = []
    for fpath in files:
        mtime = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson"):
            payload = _load_json_or_jsonl(cs, fpath)
            for rec, hint in _extract_dewu_records_from_json(payload):
                raw_items.append((rec, hint, mtime))
        elif suf == ".csv":
            for rec in _rows_to_dicts(_read_csv_rows(cs, fpath)):
                raw_items.append((rec, "", mtime))
        elif suf == ".xlsx":
            for rec, sname in _read_xlsx_dicts_with_sheet(cs, fpath):
                low_s = sname.lower()
                hint = "certificate" if any(k in low_s for k in ("cert", "auth", "鉴别", "鉴定", "证书")) else ("order" if ("order" in low_s or "订单" in low_s) else "")
                raw_items.append((rec, hint, mtime))
        else:
            for blk in _split_text_blocks(_read_text_safe(cs, fpath)):
                raw_items.append((_parse_kv_block(blk), "", mtime))

    orders: list[dict] = []
    certs: list[dict] = []
    seen_order_keys: set[str] = set()
    seen_cert_keys: set[str] = set()

    for seq, (rec, hint, fallback_ts) in enumerate(raw_items[:MAX_RECORDS]):
        if not isinstance(rec, dict) or not _dewu_matches_platform(rec):
            continue
        kind = _classify_dewu_record(rec, hint)

        order_id = str(_pick(rec, "order_id", "order_no", "订单号", "订单编号") or "").strip()
        product_name = str(_pick(rec, "product_name", "title", "item_name", "name", "商品名称", "商品标题", "商品名", "商品", "_heading") or "").strip()
        brand = str(_pick(rec, "brand", "品牌") or "").strip()
        sku_raw = str(_pick(rec, "sku_code", "sku", "style_code", "article_no", "商品货号", "货号", "款号") or "").strip()
        size_raw = str(_pick(rec, "size", "spec", "鞋码", "尺码", "规格", "码数") or "").strip()
        price_cents = _parse_cents(_pick(rec, "paid_amount", "price", "actual_paid", "amount", "到手价", "出价/成交价", "成交价", "实付金额", "实付", "价格"))
        purchase_raw = _pick(rec, "purchase_time", "order_time", "paid_at", "time", "date", "购买时间", "下单时间", "交易时间", "发货时间")
        status = str(_pick(rec, "status", "订单状态", "状态") or "").strip()

        # Certificate fields — preserve verdict STRICTLY VERBATIM!
        cinfo = _dewu_cert_fields(rec)
        cert_id = cinfo["cert_id"]
        verdict = cinfo["verdict"]
        auth_time_raw = cinfo["auth_time_raw"]
        authenticator = cinfo["authenticator"]
        notes = str(_pick(rec, "notes", "remark", "备注") or "").strip()

        norm_sku = _norm_dewu_sku(sku_raw)
        norm_size = _norm_dewu_size(size_raw)
        purch_iso, purch_ms, has_purch_ts = _normalize_timestamp(cs, purchase_raw, fallback_ts)
        auth_iso, auth_ms, has_auth_ts = _normalize_timestamp(cs, auth_time_raw, "") if auth_time_raw else ("", 0, False)

        if not any((order_id, product_name, norm_sku, cert_id, verdict, price_cents is not None)):
            continue

        if kind in ("order", "combined"):
            okey = f"{order_id.upper()}" if order_id else f"{norm_sku}|{norm_size}|{purch_iso}|{price_cents}"
            if okey not in seen_order_keys:
                seen_order_keys.add(okey)
                ord_obj = {
                    "seq": seq,
                    "order_id": order_id,
                    "product_name": product_name,
                    "brand": brand,
                    "sku_raw": sku_raw,
                    "norm_sku": norm_sku,
                    "size_raw": size_raw,
                    "norm_size": norm_size,
                    "price_cents": price_cents,
                    "purch_iso": purch_iso,
                    "purch_ms": purch_ms,
                    "has_purch_ts": has_purch_ts,
                    "status": status,
                    "notes": notes,
                    "linked_cert": None,
                }
                if kind == "combined" and cinfo["has_cert"]:
                    ord_obj["linked_cert"] = {
                        "cert_id": cert_id,
                        "verdict": verdict,
                        "auth_iso": auth_iso,
                        "authenticator": authenticator,
                        "sku_raw": sku_raw,
                        "size_raw": size_raw,
                        "purch_iso": purch_iso,
                    }
                orders.append(ord_obj)

        if kind == "certificate":
            ckey = cert_id.upper() if cert_id else f"{norm_sku}|{norm_size}|{purch_iso}|{auth_iso}|{verdict}"
            if ckey not in seen_cert_keys:
                seen_cert_keys.add(ckey)
                certs.append(
                    {
                        "seq": seq,
                        "cert_id": cert_id,
                        "order_id": order_id,
                        "product_name": product_name,
                        "brand": brand,
                        "sku_raw": sku_raw,
                        "norm_sku": norm_sku,
                        "size_raw": size_raw,
                        "norm_size": norm_size,
                        "verdict": verdict,
                        "purch_iso": purch_iso,
                        "purch_ms": purch_ms,
                        "has_purch_ts": has_purch_ts,
                        "auth_iso": auth_iso,
                        "auth_ms": auth_ms,
                        "has_auth_ts": has_auth_ts,
                        "authenticator": authenticator,
                        "notes": notes,
                        "matched": False,
                    }
                )

    if not orders and not certs:
        raise cs.Failure("empty")

    # Link certificates to orders strictly by (sku_code, size, purchase_time)
    # 1-to-1 matching: exact purchase_time match preferred, else closest within safe window
    # (certificate purchase_time within 24h of order purchase_time, or auth_time within [-2d, +30d]).
    linked_count = 0
    candidate_pairs: list[tuple[int, int, int, int]] = []  # (priority, time_diff_ms, cert_idx, ord_idx)
    day_ms = 24 * 60 * 60 * 1000

    for ci, cert in enumerate(certs):
        if not cert["norm_sku"] or not cert["norm_size"]:
            continue
        for oi, ord_obj in enumerate(orders):
            if ord_obj["linked_cert"] is not None:
                continue
            if ord_obj["norm_sku"] != cert["norm_sku"] or ord_obj["norm_size"] != cert["norm_size"]:
                continue
            # Check purchase_time linkage
            if cert["has_purch_ts"] and ord_obj["has_purch_ts"]:
                diff = abs(cert["purch_ms"] - ord_obj["purch_ms"])
                if diff == 0:
                    candidate_pairs.append((0, 0, ci, oi))
                elif diff <= day_ms:
                    candidate_pairs.append((1, diff, ci, oi))
            elif cert["has_auth_ts"] and ord_obj["has_purch_ts"]:
                delta = cert["auth_ms"] - ord_obj["purch_ms"]
                if -2 * day_ms <= delta <= 30 * day_ms:
                    candidate_pairs.append((2, abs(delta), ci, oi))
            elif not cert["has_purch_ts"] and not cert["has_auth_ts"]:
                # Only match if order_id explicitly matches or single candidate
                if cert["order_id"] and ord_obj["order_id"] and cert["order_id"].upper() == ord_obj["order_id"].upper():
                    candidate_pairs.append((1, 0, ci, oi))

    candidate_pairs.sort(key=lambda t: (t[0], t[1], t[2], t[3]))
    used_certs: set[int] = set()
    used_orders: set[int] = set()
    for _, _, ci, oi in candidate_pairs:
        if ci in used_certs or oi in used_orders:
            continue
        used_certs.add(ci)
        used_orders.add(oi)
        certs[ci]["matched"] = True
        orders[oi]["linked_cert"] = certs[ci]
        linked_count += 1

    rows = []
    for idx, ord_obj in enumerate(orders):
        cert = ord_obj["linked_cert"]
        if cert is not None and cert.get("verdict") is not None:
            # Count combined records as linked too
            pass
        lines = [
            "来源：得物本地离线归档（零联网、零爬虫）",
        ]
        if ord_obj["order_id"]:
            lines.append(f"脱敏订单号：{_mask_order_id(ord_obj['order_id'])}")
        if ord_obj["brand"]:
            lines.append(f"品牌：{ord_obj['brand']}")
        if ord_obj["product_name"]:
            lines.append(f"商品：{ord_obj['product_name']}")
        lines.append(f"货号（SKU）：{ord_obj['sku_raw'] or '未提供'}")
        lines.append(f"尺码：{ord_obj['size_raw'] or '未提供'}")
        if ord_obj["price_cents"] is not None:
            lines.append(f"实付/成交价：{_format_cents(ord_obj['price_cents'])}")
        lines.append(f"购买时间：{ord_obj['purch_iso']}")
        if ord_obj["status"]:
            lines.append(f"订单状态：{ord_obj['status']}")

        if cert is not None:
            if cert.get("cert_id"):
                lines.append(f"鉴别证书编号：{cert['cert_id']}")
            if cert.get("auth_iso"):
                lines.append(f"鉴别时间：{cert['auth_iso']}")
            if cert.get("authenticator"):
                lines.append(f"鉴别师/机构：{cert['authenticator']}")
            if cert.get("verdict"):
                # STRICTLY VERBATIM quote from user's original certificate
                lines.append(f"鉴别结论（原证逐字引用）：「{cert['verdict']}」")
            else:
                lines.append("鉴别结论：证书中未提供结论原文（拒绝自动补全）")
        else:
            lines.append("鉴别结论：无原版鉴别证书记录（未自动推断真伪）")

        if ord_obj["notes"]:
            lines.append(f"备注：{ord_obj['notes']}")

        title_head = ord_obj["product_name"] or ord_obj["sku_raw"] or _mask_order_id(ord_obj["order_id"]) or "潮品订单"
        size_badge = f" [{ord_obj['size_raw']}]" if ord_obj["size_raw"] else ""
        price_badge = f" · {_format_cents(ord_obj['price_cents'])}" if ord_obj["price_cents"] is not None else ""
        title = f"得物 · {title_head}{size_badge}{price_badge}"

        ekey_src = ord_obj["order_id"] or f"{ord_obj['norm_sku']}|{ord_obj['norm_size']}|{ord_obj['purch_iso']}|{idx}"
        rows.append(cs.entry(f"dewu:ord:{_short_hash(ekey_src)}", ord_obj["purch_iso"], title, "\n".join(lines), mine=1))

    standalone_certs = 0
    for idx, cert in enumerate(certs):
        if cert["matched"]:
            continue
        standalone_certs += 1
        ts_iso = cert["auth_iso"] or cert["purch_iso"]
        lines = [
            "来源：得物本地离线归档（独立鉴别证书，未匹配到对应订单）",
        ]
        if cert["cert_id"]:
            lines.append(f"鉴别证书编号：{cert['cert_id']}")
        if cert["product_name"]:
            lines.append(f"商品：{cert['product_name']}")
        lines.append(f"货号（SKU）：{cert['sku_raw'] or '未提供'}")
        lines.append(f"尺码：{cert['size_raw'] or '未提供'}")
        if cert["has_purch_ts"]:
            lines.append(f"证书标注购买时间：{cert['purch_iso']}")
        if cert["auth_iso"]:
            lines.append(f"鉴别时间：{cert['auth_iso']}")
        if cert["authenticator"]:
            lines.append(f"鉴别师/机构：{cert['authenticator']}")
        if cert["verdict"]:
            lines.append(f"鉴别结论（原证逐字引用）：「{cert['verdict']}」")
        else:
            lines.append("鉴别结论：证书中未提供结论原文（拒绝自动补全）")
        if cert["notes"]:
            lines.append(f"备注：{cert['notes']}")

        title = f"得物鉴别证书 · {cert['sku_raw'] or cert['product_name'] or cert['cert_id'] or '证书'}"
        if cert["size_raw"]:
            title += f" [{cert['size_raw']}]"
        ckey_src = cert["cert_id"] or f"{cert['norm_sku']}|{cert['norm_size']}|{ts_iso}|{idx}"
        rows.append(cs.entry(f"dewu:cert:{_short_hash(ckey_src)}", ts_iso, title, "\n".join(lines), mine=1))

    total_linked = sum(1 for o in orders if o["linked_cert"] is not None)
    summary_lines = [
        "来源模式：得物订单与鉴别证书本地离线归档（零联网、原证结论逐字引用、不臆测真伪）",
        f"扫描文件数：{len(files)} 个",
        f"订单数：{len(orders)} 单（已按货号+尺码+购买时间关联鉴别证书 {total_linked} 单）",
        f"未关联独立鉴别证书：{standalone_certs} 份",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry("dewu:summary", now_iso, "得物订单与鉴别 · 本地导入汇总", "\n".join(summary_lines), mine=1)
    return [summary] + rows


# ---------------------------------------------------------------------------
# 5. Freshippo (盒马电子小票) — Weight/Volume Unified Unit Price Calculator
# ---------------------------------------------------------------------------

_UNIT_SPEC_RE = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(?:(?P<pre_mult>\d{1,3})\s*[*×xX]\s*)?"
    r"(?P<val>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>kg|KG|Kg|千克|公斤|g|克|市斤|斤|两|ml|mL|ML|Ml|毫升|L|l|升)"
    r"(?![A-Za-z])"
    r"(?:\s*[*×xX]\s*(?P<post_mult>\d{1,3}))?"
)

_MASS_TO_GRAMS = {
    "g": Decimal("1"),
    "克": Decimal("1"),
    "kg": Decimal("1000"),
    "千克": Decimal("1000"),
    "公斤": Decimal("1000"),
    "斤": Decimal("500"),
    "市斤": Decimal("500"),
    "两": Decimal("50"),
}
_VOL_TO_LITERS = {
    "ml": Decimal("0.001"),
    "毫升": Decimal("0.001"),
    "l": Decimal("1"),
    "升": Decimal("1"),
}


def _fmt_dec(d: Decimal) -> str:
    norm = d.normalize()
    s = format(norm, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def _parse_freshippo_measure(weight_raw, unit_raw, spec_text: str = "", item_name: str = "") -> tuple[str | None, Decimal | None, str]:
    """Return (measure_kind: 'mass'|'volume'|None, base_qty: Decimal grams_or_liters, display_spec)."""
    # 1. Explicit numeric weight + unit fields
    if weight_raw not in (None, "") and unit_raw not in (None, ""):
        u_norm = str(unit_raw).strip().lower()
        # Check prefix or suffix multiplier like "2*250" or "250*2"
        m_val = re.fullmatch(
            r"\s*(?:(\d{1,3})\s*[*×xX]\s*)?(\d+(?:\.\d+)?)(?:\s*[*×xX]\s*(\d{1,3}))?\s*",
            str(weight_raw),
        )
        if m_val:
            pre_m = int(m_val.group(1)) if m_val.group(1) else 1
            val = Decimal(m_val.group(2))
            post_m = int(m_val.group(3)) if m_val.group(3) else 1
            total_val = val * Decimal(pre_m * post_m)
            if total_val > 0:
                disp = (f"{pre_m}×" if pre_m > 1 else "") + f"{_fmt_dec(val)}{unit_raw}" + (f"×{post_m}" if post_m > 1 else "")
                if u_norm in _MASS_TO_GRAMS:
                    return "mass", total_val * _MASS_TO_GRAMS[u_norm], disp
                if u_norm in _VOL_TO_LITERS:
                    return "volume", total_val * _VOL_TO_LITERS[u_norm], disp

    # 2. Combined spec string (use finditer so "0g糖苏打水 500ml" skips 0g and finds 500ml)
    for text_src in (str(weight_raw or ""), str(spec_text or ""), str(item_name or "")):
        if not text_src:
            continue
        for m in _UNIT_SPEC_RE.finditer(text_src):
            val = Decimal(m.group("val"))
            unit_s = m.group("unit")
            u_norm = unit_s.lower()
            pre_m = int(m.group("pre_mult")) if m.group("pre_mult") else 1
            post_m = int(m.group("post_mult")) if m.group("post_mult") else 1
            total_val = val * Decimal(pre_m * post_m)
            if total_val <= 0:
                continue
            disp = (f"{pre_m}×" if pre_m > 1 else "") + f"{_fmt_dec(val)}{unit_s}" + (f"×{post_m}" if post_m > 1 else "")
            if u_norm in _MASS_TO_GRAMS:
                return "mass", total_val * _MASS_TO_GRAMS[u_norm], disp
            if u_norm in _VOL_TO_LITERS:
                return "volume", total_val * _VOL_TO_LITERS[u_norm], disp

    return None, None, ""


def _compute_unified_unit_price(measure_kind: str | None, base_qty: Decimal | None, paid_cents: int | None) -> tuple[int | None, str]:
    """Compute exact unified unit price in cents: 元/500g for mass, 元/L for volume."""
    if not measure_kind or base_qty is None or base_qty <= 0 or paid_cents is None or paid_cents <= 0:
        return None, ""
    paid_yuan = Decimal(paid_cents) / Decimal(100)
    if measure_kind == "mass":
        unit_yuan = (paid_yuan / (base_qty / Decimal(500))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        unit_cents = int((unit_yuan * Decimal(100)).to_integral_value())
        return unit_cents, f"{unit_yuan:.2f} 元/500g"
    if measure_kind == "volume":
        unit_yuan = (paid_yuan / base_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        unit_cents = int((unit_yuan * Decimal(100)).to_integral_value())
        return unit_cents, f"{unit_yuan:.2f} 元/L"
    return None, ""


def _flatten_freshippo_json(payload) -> list[dict]:
    flat: list[dict] = []

    def _expand_receipt(obj: dict):
        store = _pick(obj, "store", "store_name", "shop", "门店", "店铺")
        date = _pick(obj, "date", "order_time", "pay_time", "time", "created_at", "购买日期", "下单时间", "小票日期")
        order_id = _pick(obj, "order_id", "receipt_id", "订单号", "小票号")
        items = None
        for k in ("items", "goods", "products", "lines", "商品列表", "商品"):
            if isinstance(obj.get(k), list):
                items = obj[k]
                break
        if items is not None:
            for it in items:
                if not isinstance(it, dict):
                    continue
                merged_row = dict(it)
                if store and not _pick(merged_row, "store", "store_name", "shop", "门店"):
                    merged_row["store"] = store
                if date and not _pick(merged_row, "date", "order_time", "pay_time", "time", "购买日期", "下单时间"):
                    merged_row["date"] = date
                if order_id and not _pick(merged_row, "order_id", "receipt_id", "订单号", "小票号"):
                    merged_row["order_id"] = order_id
                flat.append(merged_row)
        else:
            flat.append(obj)

    if isinstance(payload, list):
        for elem in payload:
            if isinstance(elem, dict):
                _expand_receipt(elem)
        return flat
    if isinstance(payload, dict):
        for k in ("receipts", "orders", "records", "list", "data"):
            val = payload.get(k)
            if isinstance(val, list):
                for elem in val:
                    if isinstance(elem, dict):
                        _expand_receipt(elem)
                return flat
            if isinstance(val, dict) and k == "data":
                return _flatten_freshippo_json(val)
        _expand_receipt(payload)
    return flat


_FRESHIPPO_TXT_LINE_RE = re.compile(
    r"^(?:[-*•]\s*)?(?P<name>.+?)\s+"
    r"(?P<spec>(?:\d{1,3}\s*[*×xX]\s*)?\d+(?:\.\d+)?\s*(?:kg|KG|Kg|千克|公斤|g|克|市斤|斤|两|ml|mL|ML|Ml|毫升|L|l|升)(?![A-Za-z])(?:\s*[*×xX]\s*\d{1,3})?)\s+"
    r"(?:实付\s*)?[¥￥]?\s*(?P<price>\d+(?:\.\d{1,2})?)\s*元?$"
)


def _parse_freshippo_text(text: str) -> list[dict]:
    records: list[dict] = []
    for blk in _split_text_blocks(text):
        kv = _parse_kv_block(blk)
        store = str(_pick(kv, "store", "store_name", "门店", "店铺", "_heading") or "").strip()
        date = str(_pick(kv, "date", "order_time", "time", "日期", "下单时间", "购买日期") or "").strip()
        order_id = str(_pick(kv, "order_id", "receipt_id", "订单号", "小票号") or "").strip()

        # Check if free_text contains receipt item lines ("挪威三文鱼 300g ¥59.90")
        free_text = str(kv.get("_free_text") or "")
        line_hits = []
        for ln in free_text.splitlines():
            m = _FRESHIPPO_TXT_LINE_RE.match(ln.strip())
            if m:
                line_hits.append(
                    {
                        "store": store,
                        "date": date,
                        "order_id": order_id,
                        "item_name": m.group("name").strip(),
                        "spec": m.group("spec").strip(),
                        "paid_price": m.group("price").strip(),
                    }
                )
        if line_hits:
            records.extend(line_hits)
        elif _pick(kv, "item_name", "name", "product", "商品", "品名"):
            records.append(kv)
    return records


def freshippo_sync(cs, scope: str = ""):
    """Offline importer for Freshippo (盒马) receipts with unified 元/500g & 元/L pricing."""
    files = _collect_local_files(cs, scope, "freshippo")
    now_iso = _now_iso()

    raw_rows: list[tuple[dict, str]] = []
    for fpath in files:
        mtime = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson"):
            payload = _load_json_or_jsonl(cs, fpath)
            for rec in _flatten_freshippo_json(payload):
                raw_rows.append((rec, mtime))
        elif suf == ".csv":
            for rec in _rows_to_dicts(_read_csv_rows(cs, fpath)):
                raw_rows.append((rec, mtime))
        elif suf == ".xlsx":
            for rec, _ in _read_xlsx_dicts_with_sheet(cs, fpath):
                raw_rows.append((rec, mtime))
        else:
            for rec in _parse_freshippo_text(_read_text_safe(cs, fpath)):
                raw_rows.append((rec, mtime))

    rows = []
    seen_keys: set[str] = set()
    dups_skipped = 0
    weighted_count = 0
    total_paid_cents = 0
    price_history: dict[str, list[tuple[str, int, str]]] = defaultdict(list)

    for idx, (rec, fallback_ts) in enumerate(raw_rows[:MAX_RECORDS]):
        if not isinstance(rec, dict):
            continue
        store = str(_pick(rec, "store", "store_name", "shop", "门店", "店铺") or "").strip()
        order_id = str(_pick(rec, "order_id", "receipt_id", "订单号", "小票号") or "").strip()
        item_name = str(_pick(rec, "item_name", "product_name", "name", "title", "goods_name", "商品", "品名", "商品名称") or "").strip()
        if not item_name:
            continue

        weight_raw = _pick(
            rec,
            "weight",
            "volume",
            "net_weight",
            "net_content",
            "pack_weight",
            "unit_weight",
            "重量",
            "净含量",
            "分量",
            "容量",
            "单包重量",
            "单件重量",
        )
        unit_raw = _pick(rec, "unit", "weight_unit", "单位")
        spec_raw = str(_pick(rec, "spec", "specification", "规格") or "").strip()
        paid_cents = _parse_cents(
            _pick(rec, "paid_price", "actual_paid", "paid_amount", "pay_amount", "price", "amount", "实付价", "实付金额", "实付", "金额", "价格")
        )
        date_raw = _pick(rec, "date", "order_time", "pay_time", "time", "created_at", "购买日期", "下单时间", "小票日期", "日期")
        ts_iso, _, _ = _normalize_timestamp(cs, date_raw, fallback_ts)

        measure_kind, base_qty, disp_spec = _parse_freshippo_measure(weight_raw, unit_raw, spec_raw, item_name)
        # Handle optional pack count when unit_weight/pack_weight was explicitly given
        has_pack_w = bool(_pick(rec, "pack_weight", "unit_weight", "单包重量", "单件重量"))
        pack_cnt_raw = _pick(rec, "pack_count", "count", "quantity", "件数", "份数", "数量")
        if measure_kind and base_qty is not None and has_pack_w and pack_cnt_raw not in ("", None):
            try:
                pc = Decimal(str(pack_cnt_raw).strip())
                if pc > 1:
                    base_qty *= pc
                    disp_spec = f"{disp_spec}×{_fmt_dec(pc)}"
            except InvalidOperation:
                pass

        unit_price_cents, unit_price_str = _compute_unified_unit_price(measure_kind, base_qty, paid_cents)

        dedup_fp = _short_hash(
            f"{order_id.upper()}|{store.lower()}|{ts_iso[:10]}|{item_name.lower()}|{disp_spec.lower()}|{paid_cents}"
        )
        if dedup_fp in seen_keys:
            dups_skipped += 1
            continue
        seen_keys.add(dedup_fp)

        if paid_cents is not None:
            total_paid_cents += paid_cents
        if unit_price_cents is not None:
            weighted_count += 1
            # Normalize item base name (without trailing weight spec) for cross-order price comparison
            base_item_name = _UNIT_SPEC_RE.sub("", item_name).strip(" ()（）-·") or item_name
            price_history[base_item_name].append((ts_iso[:10], unit_price_cents, unit_price_str))

        lines = [
            "来源：盒马电子小票本地离线解析（零联网、零爬虫）",
        ]
        if store:
            lines.append(f"门店：{store}")
        if order_id:
            lines.append(f"脱敏单号：{_mask_order_id(order_id)}")
        lines.append(f"购买日期：{ts_iso}")
        lines.append(f"商品名称：{item_name}")
        if disp_spec:
            if measure_kind == "mass" and base_qty is not None:
                lines.append(f"重量/规格：{disp_spec}（折合 {_fmt_dec(base_qty)}g）")
            elif measure_kind == "volume" and base_qty is not None:
                lines.append(f"容积/规格：{disp_spec}（折合 {_fmt_dec(base_qty)}L）")
            else:
                lines.append(f"规格：{disp_spec}")
        else:
            lines.append("重量/规格：按件计价（无重量/容积标注）")

        if paid_cents is not None:
            lines.append(f"实付金额：{_format_cents(paid_cents)}")
        if unit_price_str:
            lines.append(f"统一单价：{unit_price_str}")
        elif paid_cents == 0:
            lines.append("统一单价：赠品/¥0.00（不参与单价换算）")
        else:
            lines.append("统一单价：按件计价（无重量/容积规格）")

        title = f"盒马 · {item_name}"
        if unit_price_str:
            title += f" ({unit_price_str})"
        elif paid_cents is not None:
            title += f" ({_format_cents(paid_cents)})"

        rows.append(cs.entry(f"freshippo:item:{dedup_fp}", ts_iso, title, "\n".join(lines), mine=1))

    if not rows:
        raise cs.Failure("empty")

    summary_lines = [
        "来源模式：盒马电子小票本地离线解析（自动换算 元/500g 与 元/L 统一单价）",
        f"扫描文件数：{len(files)} 个",
        f"解析商品条目：{len(rows)} 条（去重跳过 {dups_skipped} 条）",
        f"已换算统一单价商品：{weighted_count} 条",
        f"累计实付金额：{_format_cents(total_paid_cents)}",
    ]
    # Add cross-order comparison for items bought multiple times
    comparisons = []
    for bname, pts in sorted(price_history.items()):
        if len(pts) >= 2:
            pts_sorted = sorted(pts, key=lambda x: x[0])
            trail = " -> ".join(f"{d}: {s}" for d, _, s in pts_sorted[:5])
            comparisons.append(f"  - {bname}：{trail}")
    if comparisons:
        summary_lines.append("跨订单统一单价对比：")
        summary_lines.extend(comparisons[:15])
    summary_lines.append(f"导入时间：{now_iso}")

    summary = cs.entry("freshippo:summary", now_iso, "盒马电子小票 · 本地导入汇总", "\n".join(summary_lines), mine=1)
    return [summary] + rows


# ---------------------------------------------------------------------------
# 6. Suning (苏宁家电与保修单) — (model, order_id) Linkage & Explicit Missing Marks
# ---------------------------------------------------------------------------

def _norm_suning_token(val: str) -> str:
    return re.sub(r"\s+", "", str(val or "").strip()).upper()


def _extract_suning_records_from_json(payload) -> list[tuple[dict, str]]:
    out: list[tuple[dict, str]] = []
    if isinstance(payload, list):
        for elem in payload:
            if isinstance(elem, dict):
                out.append((elem, ""))
        return out
    if isinstance(payload, dict):
        sec_map = (
            ("orders", "order"),
            ("appliances", "order"),
            ("invoices", "invoice"),
            ("warranties", "warranty"),
            ("warranty_cards", "warranty"),
            ("certificates", "warranty"),
            ("records", ""),
            ("items", ""),
            ("list", ""),
            ("data", ""),
        )
        matched = False
        for k, hint in sec_map:
            val = payload.get(k)
            if isinstance(val, list):
                matched = True
                for elem in val:
                    if isinstance(elem, dict):
                        out.append((elem, hint))
            elif isinstance(val, dict) and k == "data":
                nested = _extract_suning_records_from_json(val)
                if nested:
                    matched = True
                    out.extend(nested)
        if not matched:
            out.append((payload, ""))
    return out


def _classify_suning_doc(rec: dict, hint: str = "") -> str:
    if hint in ("order", "invoice", "warranty"):
        return hint
    raw = str(_pick(rec, "doc_type", "record_type", "type", "凭证类型", "单据类型", "类型") or "").strip().lower()
    if any(t in raw for t in ("warranty", "保修", "质保", "安装")):
        return "warranty"
    if any(t in raw for t in ("invoice", "发票")):
        return "invoice"
    if _pick(rec, "warranty_period", "warranty", "installation_date", "install_date", "保修期", "质保期", "安装日期") and not _pick(rec, "paid_amount", "实付金额"):
        return "warranty"
    if _pick(rec, "invoice_no", "发票号", "发票号码") and not _pick(rec, "warranty_period", "保修期"):
        return "invoice"
    return "order"


_SUNING_DOC_LABEL = {
    "order": "订单",
    "invoice": "电子发票",
    "warranty": "保修/安装凭证",
}


def suning_sync(cs, scope: str = ""):
    """Offline importer for Suning appliance orders, invoices & warranty certificates."""
    files = _collect_local_files(cs, scope, "suning")
    now_iso = _now_iso()

    raw_items: list[tuple[dict, str, str]] = []
    for fpath in files:
        mtime = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson"):
            payload = _load_json_or_jsonl(cs, fpath)
            for rec, hint in _extract_suning_records_from_json(payload):
                raw_items.append((rec, hint, mtime))
        elif suf == ".csv":
            for rec in _rows_to_dicts(_read_csv_rows(cs, fpath)):
                raw_items.append((rec, "", mtime))
        elif suf == ".xlsx":
            for rec, sname in _read_xlsx_dicts_with_sheet(cs, fpath):
                low_s = sname.lower()
                hint = "warranty" if any(k in low_s for k in ("warranty", "保修", "质保", "安装")) else ("invoice" if ("invoice" in low_s or "发票" in low_s) else "")
                raw_items.append((rec, hint, mtime))
        else:
            for blk in _split_text_blocks(_read_text_safe(cs, fpath)):
                raw_items.append((_parse_kv_block(blk), "", mtime))

    parsed_docs: list[dict] = []
    for seq, (rec, hint, fallback_ts) in enumerate(raw_items[:MAX_RECORDS]):
        if not isinstance(rec, dict):
            continue
        doc_kind = _classify_suning_doc(rec, hint)
        order_id = str(_pick(rec, "order_id", "suning_order_id", "订单号", "苏宁订单号") or "").strip()
        model = str(_pick(rec, "model", "model_no", "appliance_model", "sku_model", "型号", "产品型号", "规格型号") or "").strip()
        product_name = str(_pick(rec, "product_name", "appliance_name", "name", "title", "商品名称", "品名", "家电名称", "_heading") or "").strip()
        brand = str(_pick(rec, "brand", "品牌") or "").strip()
        serial_no = str(_pick(rec, "serial_no", "sn", "序列号", "机身码") or "").strip()
        paid_cents = _parse_cents(_pick(rec, "paid_amount", "amount", "invoice_amount", "price", "实付金额", "金额", "价税合计"))
        purchase_raw = _pick(rec, "purchase_date", "order_date", "order_time", "pay_time", "下单日期", "购买日期", "下单时间")
        invoice_no = str(_pick(rec, "invoice_no", "invoice_number", "发票号", "发票号码") or "").strip()
        invoice_date = str(_pick(rec, "invoice_date", "开票日期") or "").strip()

        # Extract warranty_period and installation_date STRICTLY from explicit source fields only!
        warranty_period = str(
            _pick(rec, "warranty_period", "warranty", "warranty_terms", "保修期", "质保期", "整机保修", "保修期限")
            or ""
        ).strip()
        installation_date = str(
            _pick(rec, "installation_date", "install_date", "installed_at", "安装日期", "安装时间", "上门安装日期")
            or ""
        ).strip()
        service_phone = str(_pick(rec, "service_phone", "after_sales_phone", "售后电话", "客服电话") or "").strip()
        notes = str(_pick(rec, "notes", "remark", "备注") or "").strip()

        if not any((order_id, model, product_name, invoice_no, warranty_period, installation_date)):
            continue

        purch_iso, purch_ms, has_purch_ts = _normalize_timestamp(cs, purchase_raw, fallback_ts)
        inv_iso, inv_ms, has_inv_ts = _normalize_timestamp(cs, invoice_date, "") if invoice_date else ("", 0, False)
        inst_iso, _, has_inst_ts = _normalize_timestamp(cs, installation_date, "") if installation_date else ("", 0, False)

        parsed_docs.append(
            {
                "seq": seq,
                "doc_kind": doc_kind,
                "order_id": order_id,
                "norm_oid": _norm_suning_token(order_id),
                "model": model,
                "norm_model": _norm_suning_token(model),
                "product_name": product_name,
                "brand": brand,
                "serial_no": serial_no,
                "paid_cents": paid_cents,
                "purch_iso": purch_iso,
                "purch_ms": purch_ms,
                "has_purch_ts": has_purch_ts,
                "invoice_no": invoice_no,
                "invoice_date": inv_iso[:10] if has_inv_ts else invoice_date,
                "warranty_period": warranty_period,
                "installation_date": inst_iso[:10] if has_inst_ts else installation_date,
                "service_phone": service_phone,
                "notes": notes,
                "fallback_ts": fallback_ts,
            }
        )

    if not parsed_docs:
        raise cs.Failure("empty")

    # Link by (norm_model, norm_oid) primarily.
    # Pass 1: Build primary buckets for records that have both model and order_id (or orders first).
    appliances: list[dict] = []
    by_pair: dict[tuple[str, str], dict] = {}
    deferred: list[dict] = []

    def _new_appliance(doc: dict) -> dict:
        return {
            "order_id": doc["order_id"],
            "norm_oid": doc["norm_oid"],
            "model": doc["model"],
            "norm_model": doc["norm_model"],
            "product_name": doc["product_name"],
            "brand": doc["brand"],
            "serial_no": doc["serial_no"],
            "paid_cents": doc["paid_cents"],
            "purch_iso": doc["purch_iso"],
            "has_purch_ts": doc["has_purch_ts"],
            "invoice_no": doc["invoice_no"],
            "invoice_date": doc["invoice_date"],
            "warranty_period": doc["warranty_period"],
            "installation_date": doc["installation_date"],
            "service_phone": doc["service_phone"],
            "notes": [doc["notes"]] if doc["notes"] else [],
            "doc_kinds": [_SUNING_DOC_LABEL.get(doc["doc_kind"], doc["doc_kind"])],
            "fallback_ts": doc["fallback_ts"],
        }

    def _merge_into(target: dict, doc: dict) -> None:
        if not target["order_id"] and doc["order_id"]:
            target["order_id"] = doc["order_id"]
            target["norm_oid"] = doc["norm_oid"]
        if not target["model"] and doc["model"]:
            target["model"] = doc["model"]
            target["norm_model"] = doc["norm_model"]
        if not target["product_name"] and doc["product_name"]:
            target["product_name"] = doc["product_name"]
        if not target["brand"] and doc["brand"]:
            target["brand"] = doc["brand"]
        if not target["serial_no"] and doc["serial_no"]:
            target["serial_no"] = doc["serial_no"]
        if target["paid_cents"] is None and doc["paid_cents"] is not None:
            target["paid_cents"] = doc["paid_cents"]
        if not target["has_purch_ts"] and doc["has_purch_ts"]:
            target["purch_iso"] = doc["purch_iso"]
            target["has_purch_ts"] = True
        if not target["invoice_no"] and doc["invoice_no"]:
            target["invoice_no"] = doc["invoice_no"]
        if not target["invoice_date"] and doc["invoice_date"]:
            target["invoice_date"] = doc["invoice_date"]
        if not target["warranty_period"] and doc["warranty_period"]:
            target["warranty_period"] = doc["warranty_period"]
        if not target["installation_date"] and doc["installation_date"]:
            target["installation_date"] = doc["installation_date"]
        if not target["service_phone"] and doc["service_phone"]:
            target["service_phone"] = doc["service_phone"]
        if doc["notes"] and doc["notes"] not in target["notes"]:
            target["notes"].append(doc["notes"])
        lbl = _SUNING_DOC_LABEL.get(doc["doc_kind"], doc["doc_kind"])
        if lbl not in target["doc_kinds"]:
            target["doc_kinds"].append(lbl)

    for doc in parsed_docs:
        if doc["norm_model"] and doc["norm_oid"]:
            pair = (doc["norm_model"], doc["norm_oid"])
            if pair in by_pair:
                _merge_into(by_pair[pair], doc)
            else:
                app = _new_appliance(doc)
                by_pair[pair] = app
                appliances.append(app)
        else:
            deferred.append(doc)

    # Pass 2: Safely link partial documents (only order_id OR only model) ONLY when unambiguous
    for doc in deferred:
        matched_target = None
        if doc["norm_oid"] and not doc["norm_model"]:
            cands = [a for a in appliances if a["norm_oid"] == doc["norm_oid"]]
            if len(cands) == 1:
                matched_target = cands[0]
        elif doc["norm_model"] and not doc["norm_oid"]:
            cands = [a for a in appliances if a["norm_model"] == doc["norm_model"]]
            if len(cands) == 1:
                matched_target = cands[0]

        if matched_target is not None:
            _merge_into(matched_target, doc)
        else:
            appliances.append(_new_appliance(doc))

    rows = []
    missing_warranty_count = 0
    missing_install_count = 0

    for idx, app in enumerate(appliances):
        warranty_disp = app["warranty_period"] if app["warranty_period"] else _MISSING_FIELD_MARK
        install_disp = app["installation_date"] if app["installation_date"] else _MISSING_FIELD_MARK
        invoice_disp = app["invoice_no"] if app["invoice_no"] else _MISSING_FIELD_MARK

        if not app["warranty_period"]:
            missing_warranty_count += 1
        if not app["installation_date"]:
            missing_install_count += 1

        missing_tags = []
        if not app["warranty_period"]:
            missing_tags.append("保修期")
        if not app["installation_date"]:
            missing_tags.append("安装日期")
        if not app["invoice_no"]:
            missing_tags.append("发票号")

        lines = [
            "来源：苏宁家电订单/发票/保修凭证本地离线归档（严格仅提取原件字段，不臆测保修与安装日期）",
            "已关联凭证：" + " + ".join(app["doc_kinds"]),
        ]
        if app["order_id"]:
            lines.append(f"脱敏订单号：{_mask_order_id(app['order_id'])}")
        else:
            lines.append(f"脱敏订单号：{_MISSING_FIELD_MARK}")
        if app["brand"]:
            lines.append(f"品牌：{app['brand']}")
        if app["product_name"]:
            lines.append(f"家电名称：{app['product_name']}")
        lines.append(f"型号：{app['model'] or _MISSING_FIELD_MARK}")
        if app["serial_no"]:
            lines.append(f"序列号/机身码：{app['serial_no']}")
        if app["paid_cents"] is not None:
            lines.append(f"金额：{_format_cents(app['paid_cents'])}")
        if app["has_purch_ts"]:
            lines.append(f"购买/下单日期：{app['purch_iso'][:10]}")
        lines.append(f"发票号：{invoice_disp}" + (f"（开票日期：{app['invoice_date']}）" if app["invoice_date"] else ""))
        lines.append(f"保修期：{warranty_disp}")
        lines.append(f"安装日期：{install_disp}")
        if app["service_phone"]:
            lines.append(f"售后电话：{app['service_phone']}")
        if missing_tags:
            lines.append(f"待补全提醒：以下关键保修字段缺失（{'、'.join(missing_tags)}），状态为「{_MISSING_FIELD_MARK}」")
        if app["notes"]:
            lines.append("备注：" + " | ".join(app["notes"]))

        name_part = app["product_name"] or app["model"] or "家电"
        model_part = f" ({app['model']})" if app["model"] and app["model"] not in name_part else ""
        miss_badge = " [待补充保修凭证]" if (not app["warranty_period"] or not app["installation_date"]) else ""
        title = f"苏宁家电 · {name_part}{model_part}{miss_badge}"

        stamp = app["purch_iso"] if app["has_purch_ts"] else app["fallback_ts"]
        ekey_src = f"{app['norm_model']}|{app['norm_oid']}" if (app["norm_model"] or app["norm_oid"]) else f"suning:{idx}:{name_part}"
        rows.append(cs.entry(f"suning:app:{_short_hash(ekey_src)}", stamp, title, "\n".join(lines), mine=1))

    summary_lines = [
        "来源模式：苏宁家电订单、电子发票与保修单本地离线归档（零联网、零爬虫）",
        f"扫描文件数：{len(files)} 个",
        f"归档家电台数：{len(rows)} 台（按型号+订单号自动合并关联凭证）",
        f"保修期缺项台数：{missing_warranty_count} 台（已标为「{_MISSING_FIELD_MARK}」）",
        f"安装日期缺项台数：{missing_install_count} 台（已标为「{_MISSING_FIELD_MARK}」）",
        f"导入时间：{now_iso}",
    ]
    summary = cs.entry("suning:summary", now_iso, "苏宁家电与保修单 · 本地导入汇总", "\n".join(summary_lines), mine=1)
    return [summary] + rows

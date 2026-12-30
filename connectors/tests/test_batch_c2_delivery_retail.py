"""Comprehensive offline unit tests for Batch C2 connectors.

Connectors covered:
  - meituan   (takeout receipts, group-buy vouchers & invoices; strict voucher-code masking & status merge)
  - eleme     (Ele.me vs Taobao Flash channel tagging, exact order_id dedup, near-duplicate warning)
  - dianping  (personal store shares & tasting notes, normalized (city, branch) dedup, zero scraping)
  - dewu      (orders & verbatim authentication certificates linked by (sku_code, size, purchase_time))
  - freshippo (receipts & automatic unified unit price: 元/500g and 元/L)
  - suning    (appliance orders, invoices & warranties linked by (model, order_id), explicit missing marks)
"""

from __future__ import annotations

import importlib.util
import json
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
BATCH_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_c2_delivery_retail.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

ALL_IDS = ("meituan", "eleme", "dianping", "dewu", "freshippo", "suning")

KIT_MAP = (
    ("meituan", "一键导入美团小票与团购.command", "sample-meituan.json"),
    ("eleme", "一键导入饿了么与淘宝闪购.command", "sample-eleme.json"),
    ("dianping", "一键整理大众点评探店收藏.command", "sample-dianping.json"),
    ("dewu", "一键导入得物订单与鉴别.command", "sample-dewu.json"),
    ("freshippo", "一键导入盒马电子小票.command", "sample-freshippo.json"),
    ("suning", "一键导入苏宁家电保修单.command", "sample-suning.json"),
)

FORBIDDEN_EDITION_WORDS = (
    "国内版",
    "国际版",
    "海外版",
    "DeepSeek版",
    "Codex版",
    "CN Edition",
    "Global Edition",
)

LOCAL_CONNECTOR_SECRET_RE = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}|"
    r'(?:password|token|api[_-]?key)\s*[:=]\s*["\']?[A-Za-z0-9_\-]{10,}'
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("batch_c2_cs", CS_PATH)
c2 = _load_module("batch_c2_delivery_retail", BATCH_PATH)


def _xml_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _col_letter(idx: int) -> str:
    res = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(ord("A") + rem) + res
    return res


def _write_minimal_xlsx(path: Path, rows: list[list[str]]) -> None:
    """Create a valid minimal .xlsx workbook using pure Python stdlib."""
    shared: list[str] = []
    shared_index: dict[str, int] = {}

    def _sidx(val: str) -> int:
        if val not in shared_index:
            shared_index[val] = len(shared)
            shared.append(val)
        return shared_index[val]

    row_xml_parts = []
    for r_i, row in enumerate(rows, start=1):
        cell_parts = []
        for c_i, cell in enumerate(row):
            ref = f"{_col_letter(c_i)}{r_i}"
            idx = _sidx(str(cell))
            cell_parts.append(f'<c r="{ref}" t="s"><v>{idx}</v></c>')
        row_xml_parts.append(f'<row r="{r_i}">{"".join(cell_parts)}</row>')

    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        + "".join(f"<si><t>{_xml_escape(s)}</t></si>" for s in shared)
        + "</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        "</worksheet>"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", shared_xml.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))


# ---------------------------------------------------------------------------
# 1. Isolated stdlib import & catalog specification checks
# ---------------------------------------------------------------------------


def test_isolated_stdlib_import_and_exports():
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(BATCH_PATH.parent)!r}); "
                "import batch_c2_delivery_retail as m; "
                "assert m.EXTRA_HOSTS == set(); "
                "assert m.CLOUD_SERVICES == (); "
                "assert m.ALL_NEW_SERVICES == ('meituan', 'eleme', 'dianping', 'dewu', 'freshippo', 'suning'); "
                "assert len(m.ADAPTER_SPECS) == 6; "
                "print('BATCH_C2_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_C2_STDLIB_OK" in proc.stdout


def test_adapter_specs_schema_lengths_and_no_forbidden_words():
    required_keys = {
        "id",
        "zh",
        "en",
        "scope_zh",
        "scope_en",
        "source_type",
        "requires_secret",
        "optional_secret",
        "needs_scope",
        "portal_url",
        "portal_zh",
        "portal_en",
        "symbol",
        "accent_group",
        "live_mcp",
        "upstream_refs",
        "kit_files",
        "summary_notes",
    }
    ids = []
    for spec in c2.ADAPTER_SPECS:
        assert set(spec.keys()) == required_keys
        ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        assert spec["source_type"] == "local_import"
        assert spec["requires_secret"] is False
        assert spec["optional_secret"] is False
        assert spec["needs_scope"] is True
        assert spec["live_mcp"] is False
        assert spec["portal_url"].startswith("https://")
        assert isinstance(spec["kit_files"], list) and len(spec["kit_files"]) == 2
        for fname in spec["kit_files"]:
            assert (KITS_ROOT / spec["id"] / fname).exists(), f"Missing kit file: {spec['id']}/{fname}"
        blob = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in blob, f"Forbidden word {bad!r} in ADAPTER_SPECS[{spec['id']}]"
    assert tuple(ids) == c2.ALL_NEW_SERVICES


def test_adapter_is_100_percent_offline_no_network_imports():
    src = BATCH_PATH.read_text(encoding="utf-8")
    assert "urllib.request" not in src
    assert "import socket" not in src
    assert "import ssl" not in src
    assert "http.client" not in src
    assert LOCAL_CONNECTOR_SECRET_RE.search(src) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in src


# ---------------------------------------------------------------------------
# 2. Meituan tests: voucher-code masking (structured + free text) & status merge
# ---------------------------------------------------------------------------


def test_meituan_sample_masking_and_status_merge():
    sample = KITS_ROOT / "meituan" / "sample-meituan.json"
    rows = c2.meituan_sync(cs, str(sample))
    # Summary + 1 takeout + 1 merged voucher (from 2 updates) + 1 invoice = 4 entries
    assert len(rows) == 4
    full_blob = "\n".join(r[0] + "\n" + r[3] + "\n" + r[4] for r in rows)

    # STRICT check: raw voucher code must NEVER appear anywhere
    assert "DEMO-1122-3344" not in full_blob
    assert "1122-3344" not in full_blob
    assert "[已隐藏核销码]" in full_blob

    # Find the merged group-buy voucher entry
    voucher_row = next(r for r in rows if "海底捞火锅" in r[3])
    assert "当前状态：已核销" in voucher_row[4]
    assert "状态变更记录：待使用 -> 已核销" in voucher_row[4]
    assert "实付金额：¥188.00（原价 ¥268.00）" in voucher_row[4]
    assert "有效期：2027-01-31" in voucher_row[4]
    assert "履约/核销/开票时间：2026-12-27" in voucher_row[4]
    assert "核销码/券码：[已隐藏核销码]" in voucher_row[4]

    summary = rows[0]
    assert summary[0] == "meituan:summary"
    assert "状态更新合并：1 次" in summary[4]


def test_meituan_free_text_redaction_out_of_order_merge_and_multiformat(tmp_path):
    # Test out-of-order status merge + multiple free-text code styles + GB18030 CSV + XLSX + TXT
    folder = tmp_path / "mt_mix"
    folder.mkdir()

    # 1. TXT with inline codes (grouped digits, dashed, English voucher_code)
    (folder / "note.txt").write_text(
        "\n".join(
            [
                "类型：团购券",
                "团购单号：MTV-9001",
                "门店：星巴克（静安嘉里店）",
                "套餐：中杯拿铁双次券",
                "实付金额：¥49.90",
                "下单时间：2026-12-20 09:00:00",
                "更新时间：2026-12-22 14:10:00",
                "状态：已核销",
                "核销码：9182 7364 5512",
                "备注：到店出示券码: 8821-4432-9910 或兑换码 MT9988776655，Show voucher_code: ABCD-1234-EFGH at store 独立码 5566 7788 9900",
            ]
        ),
        encoding="utf-8",
    )

    # 2. GB18030 CSV containing the EARLIER status update for the SAME MTV-9001 (out-of-order arrival!)
    csv_text = (
        "订单号,门店,商品,实付金额,下单时间,更新时间,状态,券码,备注\n"
        "MTV-9001,星巴克（静安嘉里店）,中杯拿铁双次券,49.9,2026-12-20 09:00:00,2026-12-20 09:01:00,待使用,7766 5544 3322,初始购买\n"
    )
    (folder / "earlier.csv").write_bytes(csv_text.encode("gb18030"))

    # 3. XLSX invoice record
    _write_minimal_xlsx(
        folder / "invoice.xlsx",
        [
            ["类型", "发票号", "商家", "项目名称", "价税合计", "开票日期", "状态"],
            ["电子发票", "INV-2026-889900", "上海星巴克咖啡经营有限公司", "餐饮服务", "49.90", "2026-12-23", "已开票"],
        ],
    )

    rows = c2.meituan_sync(cs, str(folder))
    assert len(rows) == 3  # summary + 1 merged Starbucks voucher + 1 XLSX invoice

    blob = "\n".join(r[3] + "\n" + r[4] for r in rows)
    for secret_code in (
        "9182 7364 5512",
        "918273645512",
        "8821-4432-9910",
        "MT9988776655",
        "ABCD-1234-EFGH",
        "5566 7788 9900",
        "7766 5544 3322",
    ):
        assert secret_code not in blob, f"Unredacted code leaked: {secret_code}"

    sbux = next(r for r in rows if "星巴克" in r[3] and "团购券" in r[3])
    assert "当前状态：已核销" in sbux[4]
    assert "状态变更记录：待使用 -> 已核销" in sbux[4]
    # English trailing words after voucher_code should NOT be eaten by regex
    assert "at store" in sbux[4]


# ---------------------------------------------------------------------------
# 3. Ele.me & Taobao Flash tests: source tagging, exact dedup & near-dup warning
# ---------------------------------------------------------------------------


def test_eleme_sample_channel_tagging_exact_dedup_and_near_dup_warning():
    sample = KITS_ROOT / "eleme" / "sample-eleme.json"
    rows = c2.eleme_sync(cs, str(sample))
    # 5 raw orders -> 1 exact same-channel order_id dup skipped -> 4 unique orders + 1 summary = 5
    assert len(rows) == 5

    summary = rows[0]
    assert summary[0] == "eleme:summary"
    assert "饿了么订单：2 单" in summary[4]
    assert "淘宝闪购订单：2 单" in summary[4]
    assert "同渠道精确订单号去重：1 条" in summary[4]
    assert "待确认：疑似与淘宝闪购/饿了么重复订单" in summary[4]

    # Verify Heytea pair (饿了么 ¥19.00 @ 14:30 vs 淘宝闪购 ¥18.50 @ 14:34 -> ¥0.50 & 4 min apart)
    heytea_rows = [r for r in rows[1:] if "喜茶" in r[3]]
    assert len(heytea_rows) == 2
    channels = {("淘宝闪购" if "[淘宝闪购]" in r[3] else "饿了么") for r in heytea_rows}
    assert channels == {"饿了么", "淘宝闪购"}
    for hr in heytea_rows:
        assert "待确认：疑似与淘宝闪购/饿了么重复订单" in hr[4]
        assert "[待确认疑似重复]" in hr[3]

    # Verify non-duplicate orders (Luckin & Lawson) do NOT get the warning
    luckin = next(r for r in rows[1:] if "瑞幸咖啡" in r[3])
    assert "来源渠道：饿了么" in luckin[4]
    assert "待确认：疑似与淘宝闪购/饿了么重复订单" not in luckin[4]

    lawson = next(r for r in rows[1:] if "罗森便利店" in r[3])
    assert "来源渠道：淘宝闪购" in lawson[4]
    assert "待确认：疑似与淘宝闪购/饿了么重复订单" not in lawson[4]


def test_eleme_boundary_conditions_no_order_id_and_non_duplicates(tmp_path):
    data = [
        # Pair 1: NO order_id, exact boundary ¥1.00 diff and exact 10-minute diff -> KEEP BOTH & WARN
        {"channel": "饿了么", "store": "肯德基", "paid_amount": 32.00, "order_time": "2026-12-28 12:00:00"},
        {"channel": "饿了么", "store": "肯德基", "paid_amount": 33.00, "order_time": "2026-12-28 12:10:00"},
        # Pair 2: SAME order_id string across DIFFERENT channels -> KEEP BOTH & WARN
        {"channel": "饿了么", "order_id": "SHARED-778899", "store": "霸王茶姬", "paid_amount": 20.00, "order_time": "2026-12-28 15:00:00"},
        {"channel": "淘宝闪购", "order_id": "SHARED-778899", "store": "霸王茶姬", "paid_amount": 20.00, "order_time": "2026-12-28 15:02:00"},
        # Pair 3: Exceeds ¥1 threshold (¥1.01 diff, 2 min apart) -> NO warning
        {"channel": "饿了么", "order_id": "ELM-A1", "store": "麦当劳", "paid_amount": 40.00, "order_time": "2026-12-28 18:00:00"},
        {"channel": "淘宝闪购", "order_id": "TB-A2", "store": "麦当劳", "paid_amount": 41.01, "order_time": "2026-12-28 18:02:00"},
        # Pair 4: Exceeds 10-min threshold (same amount, 11 min apart) -> NO warning
        {"channel": "饿了么", "order_id": "ELM-B1", "store": "萨莉亚", "paid_amount": 55.00, "order_time": "2026-12-28 20:00:00"},
        {"channel": "淘宝闪购", "order_id": "TB-B2", "store": "萨莉亚", "paid_amount": 55.00, "order_time": "2026-12-28 20:11:00"},
    ]
    p = tmp_path / "eleme_edge.jsonl"
    p.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in data), encoding="utf-8")

    rows = c2.eleme_sync(cs, str(p))
    assert len(rows) == 9  # summary + all 8 kept!

    kfc = [r for r in rows[1:] if "肯德基" in r[3]]
    assert len(kfc) == 2 and all("待确认：疑似与淘宝闪购/饿了么重复订单" in r[4] for r in kfc)

    chagee = [r for r in rows[1:] if "霸王茶姬" in r[3]]
    assert len(chagee) == 2 and all("待确认：疑似与淘宝闪购/饿了么重复订单" in r[4] for r in chagee)

    mcd = [r for r in rows[1:] if "麦当劳" in r[3]]
    assert len(mcd) == 2 and all("待确认：疑似与淘宝闪购/饿了么重复订单" not in r[4] for r in mcd)

    saizeriya = [r for r in rows[1:] if "萨莉亚" in r[3]]
    assert len(saizeriya) == 2 and all("待确认：疑似与淘宝闪购/饿了么重复订单" not in r[4] for r in saizeriya)


# ---------------------------------------------------------------------------
# 4. Dianping tests: normalized (city, store_branch_name) dedup & URL preservation
# ---------------------------------------------------------------------------


def test_dianping_sample_dedup_and_url_preservation():
    sample = KITS_ROOT / "dianping" / "sample-dianping.json"
    rows = c2.dianping_sync(cs, str(sample))
    # 3 input items -> 2 Shanghai Nanxiang entries merge into 1 -> 2 unique spots + 1 summary = 3
    assert len(rows) == 3

    summary = rows[0]
    assert summary[0] == "dianping:summary"
    assert "唯一门店数：2 家" in summary[4]
    assert "合并重复 1 条" in summary[4]

    nanxiang = next(r for r in rows[1:] if "南翔馒头殿" in r[3])
    assert "[上海]" in nanxiang[3]
    assert "蟹粉小笼包" in nanxiang[4]
    assert "蟹黄灌汤包" in nanxiang[4]
    assert "工作日上午十点前基本不排队" in nanxiang[4]
    assert "二楼靠窗位视野更好" in nanxiang[4]
    assert "https://m.dianping.com/shopshare/demo-nanxiang-yuyuan" in nanxiang[4]


def test_dianping_markdown_share_text_sanitization_and_gb18030_csv(tmp_path):
    folder = tmp_path / "dp_mix"
    folder.mkdir()

    # Share snippet in Markdown with full-width parens and a sensitive query token in URL
    (folder / "shares.md").write_text(
        "\n".join(
            [
                "【阿大葱油饼（茂名南路店）】",
                "地址：上海市黄浦区茂名南路159弄2号",
                "https://m.dianping.com/shopshare/ada123?from=app&token=SHOULD_BE_STRIPPED_999",
                "我的笔记：刚出锅酥脆，记得提前预约。",
                "",
                "---",
                "",
                "## 坏链接过滤测试",
                "城市：北京",
                "链接：javascript:alert(1)",
                "探店笔记：仅保留笔记不保留危险协议",
            ]
        ),
        encoding="utf-8",
    )

    # Duplicate of Ada Scallion Pancake in GB18030 CSV with half-width parens & space
    csv_text = (
        "城市,门店,地址,推荐菜,探店笔记,链接\n"
        "上海,阿大葱油饼 (茂名南路店),上海市黄浦区茂名南路159弄2号,葱油饼,第二次来依然很香,https://m.dianping.com/shopshare/ada123\n"
    )
    (folder / "more.csv").write_bytes(csv_text.encode("gb18030"))

    rows = c2.dianping_sync(cs, str(folder))
    assert len(rows) == 3  # summary + 1 deduplicated Ada + 1 Beijing test spot

    ada = next(r for r in rows[1:] if "阿大葱油饼" in r[3])
    assert "刚出锅酥脆" in ada[4]
    assert "第二次来依然很香" in ada[4]
    assert "https://m.dianping.com/shopshare/ada123?from=app" in ada[4]
    assert "SHOULD_BE_STRIPPED_999" not in ada[4]

    bad_proto = next(r for r in rows[1:] if "坏链接过滤测试" in r[3])
    assert "javascript:" not in bad_proto[4]


# ---------------------------------------------------------------------------
# 5. Dewu tests: (sku_code, size, purchase_time) cert linkage & verbatim quote
# ---------------------------------------------------------------------------


def test_dewu_sample_linkage_and_verbatim_verdict():
    sample = KITS_ROOT / "dewu" / "sample-dewu.json"
    rows = c2.dewu_sync(cs, str(sample))
    # Summary + 2 orders (1 linked to cert, 1 without cert) = 3
    assert len(rows) == 3

    aj1 = next(r for r in rows[1:] if "Air Jordan 1" in r[3])
    assert "货号（SKU）：DZ5485-612" in aj1[4]
    assert "实付/成交价：¥1699.00" in aj1[4]
    assert "鉴别证书编号：DWCERT2026121700088" in aj1[4]
    assert "鉴别结论（原证逐字引用）：「鉴别为真（符合正品工艺标准，鞋标、中底走线与鞋盒钢印查验一致）」" in aj1[4]

    nb = next(r for r in rows[1:] if "990v6" in r[3])
    assert "无原版鉴别证书记录（未自动推断真伪）" in nb[4]
    assert "鉴别为真" not in nb[4]
    assert "正品" not in nb[4]


def test_dewu_disambiguates_same_sku_size_by_purchase_time_and_never_fabricates(tmp_path):
    payload = {
        "orders": [
            {
                "order_id": "DW-JAN-01",
                "product_name": "Dunk Low Panda",
                "sku_code": "DD1391-100",
                "size": "42码",
                "paid_amount": 799.0,
                "purchase_time": "2026-01-10 10:00:00",
            },
            {
                "order_id": "DW-DEC-02",
                "product_name": "Dunk Low Panda",
                "sku_code": "DD1391-100",
                "size": "EU 42.0",
                "paid_amount": 649.0,
                "purchase_time": "2026-12-10 10:00:00",
            },
            {
                "order_id": "DW-SIZE-DIFF",
                "product_name": "Dunk Low Panda",
                "sku_code": "DD1391-100",
                "size": "44",
                "paid_amount": 699.0,
                "purchase_time": "2026-12-10 10:00:00",
            },
        ],
        "certificates": [
            {
                "cert_id": "CERT-JAN",
                "sku_code": "dd1391-100",
                "size": "42",
                "purchase_time": "2026-01-10 10:00:00",
                "verdict": "鉴别为真（一月批次原证结论）",
            },
            {
                "cert_id": "CERT-DEC",
                "sku_code": "DD1391-100",
                "size": "42",
                "purchase_time": "2026-12-10 10:00:00",
                "verdict": "无法鉴别（鞋垫背面刷胶图缺失）",
            },
            {
                "cert_id": "CERT-ORPHAN",
                "sku_code": "OTHER-SKU-999",
                "size": "41",
                "purchase_time": "2026-12-15 12:00:00",
                "verdict": "",
            },
        ],
    }
    p = tmp_path / "dewu_multi.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    rows = c2.dewu_sync(cs, str(p))
    # Summary + 3 orders + 1 unmatched standalone cert = 5
    assert len(rows) == 5

    jan_row = next(r for r in rows[1:] if "¥799.00" in r[3])
    assert "CERT-JAN" in jan_row[4]
    assert "「鉴别为真（一月批次原证结论）」" in jan_row[4]

    dec_row = next(r for r in rows[1:] if "¥649.00" in r[3])
    assert "CERT-DEC" in dec_row[4]
    assert "「无法鉴别（鞋垫背面刷胶图缺失）」" in dec_row[4]
    assert "鉴别为真" not in dec_row[4]

    diff_size_row = next(r for r in rows[1:] if "¥699.00" in r[3])
    assert "无原版鉴别证书记录（未自动推断真伪）" in diff_size_row[4]

    orphan = next(r for r in rows[1:] if "OTHER-SKU-999" in r[3])
    assert "独立鉴别证书" in orphan[4]
    assert "证书中未提供结论原文（拒绝自动补全）" in orphan[4]


# ---------------------------------------------------------------------------
# 6. Freshippo tests: mass/volume unit normalization -> 元/500g & 元/L
# ---------------------------------------------------------------------------


def test_freshippo_sample_unified_unit_prices_and_comparison():
    sample = KITS_ROOT / "freshippo" / "sample-freshippo.json"
    rows = c2.freshippo_sync(cs, str(sample))
    # Summary + 8 items across 2 receipts = 9
    assert len(rows) == 9

    by_body = {r[3]: r[4] for r in rows[1:]}
    all_titles = "\n".join(by_body.keys())

    # 250g @ ¥49.90 -> 99.80 元/500g
    assert "99.80 元/500g" in all_titles
    # 300g @ ¥54.00 -> 90.00 元/500g
    assert "90.00 元/500g" in all_titles
    # 1.2kg @ ¥96.00 -> 40.00 元/500g
    assert "澳洲谷饲肥牛卷 (40.00 元/500g)" in all_titles
    # 1.5斤 (750g) @ ¥12.00 -> 8.00 元/500g
    assert "崇明霜打青菜 (8.00 元/500g)" in all_titles
    # 8两 (400g) @ ¥32.00 -> 40.00 元/500g
    assert "鲜活基围虾 (40.00 元/500g)" in all_titles
    # 950ml @ ¥19.00 -> 20.00 元/L
    assert "盒马日日鲜鲜牛奶 (20.00 元/L)" in all_titles
    # 1.5L @ ¥27.00 -> 18.00 元/L
    assert "HPP 鲜榨橙汁 (18.00 元/L)" in all_titles

    # Count-only shopping bag must NOT have fake 元/500g
    bag_row = next(r for r in rows[1:] if "购物袋" in r[3])
    assert "按件计价" in bag_row[4]
    assert "元/500g" not in bag_row[4]

    # Cross-order price comparison in summary
    summary = rows[0]
    assert summary[0] == "freshippo:summary"
    assert "跨订单统一单价对比" in summary[4]
    assert "99.80 元/500g -> 2026-12-27: 90.00 元/500g" in summary[4]


def test_freshippo_cn_units_multipliers_txt_and_xlsx(tmp_path):
    folder = tmp_path / "hm_units"
    folder.mkdir()

    # Plain TXT receipt with Chinese units & multiplier specs
    (folder / "receipt.txt").write_text(
        "\n".join(
            [
                "门店：盒马鲜生（北京十里堡店）",
                "日期：2026-12-28 19:00:00",
                "有机五常大米 5公斤 ¥65.00",
                "散装圣女果 500克 ¥14.50",
                "冷冻鸡胸肉 250g*2 ¥19.80",
                "鲜榨椰子水 500毫升 ¥12.00",
                "矿泉水 2升 ¥6.00",
            ]
        ),
        encoding="utf-8",
    )

    # XLSX receipt with 千克 and zero-price freebie
    _write_minimal_xlsx(
        folder / "extra.xlsx",
        [
            ["门店", "购买日期", "品名", "重量", "单位", "实付金额"],
            ["盒马鲜生（北京十里堡店）", "2026-12-28", "宁夏滩羊卷", "0.5", "千克", "48.00"],
            ["盒马鲜生（北京十里堡店）", "2026-12-28", "赠品冰袋", "200", "g", "0"],
        ],
    )

    rows = c2.freshippo_sync(cs, str(folder))
    assert len(rows) == 8  # summary + 5 TXT + 2 XLSX

    titles = {r[3]: r[4] for r in rows[1:]}
    assert any("6.50 元/500g" in t for t in titles)   # 5公斤 @ 65 -> 6.50/500g
    assert any("14.50 元/500g" in t for t in titles)  # 500克 @ 14.5 -> 14.50/500g
    assert any("19.80 元/500g" in t for t in titles)  # 250g*2 (500g) @ 19.8 -> 19.80/500g
    assert any("24.00 元/L" in t for t in titles)     # 500毫升 @ 12 -> 24.00/L
    assert any("3.00 元/L" in t for t in titles)      # 2升 @ 6 -> 3.00/L
    assert any("48.00 元/500g" in t for t in titles)  # 0.5千克 @ 48 -> 48.00/500g

    freebie = next(r for r in rows[1:] if "赠品冰袋" in r[3])
    assert "赠品/¥0.00" in freebie[4]


# ---------------------------------------------------------------------------
# 7. Suning tests: (model, order_id) linkage & explicit missing warranty flagging
# ---------------------------------------------------------------------------


def test_suning_sample_linkage_and_missing_field_flagging():
    sample = KITS_ROOT / "suning" / "sample-suning.json"
    rows = c2.suning_sync(cs, str(sample))
    # Summary + 2 appliances (Midea AC linked across 3 docs + Haier washer with missing warranty/install/invoice) = 3
    assert len(rows) == 3

    summary = rows[0]
    assert summary[0] == "suning:summary"
    assert "归档家电台数：2 台" in summary[4]
    assert "保修期缺项台数：1 台" in summary[4]
    assert "安装日期缺项台数：1 台" in summary[4]

    ac = next(r for r in rows[1:] if "KFR-35GW/N8KS1-1" in r[3])
    assert "已关联凭证：订单 + 电子发票 + 保修/安装凭证" in ac[4]
    assert "发票号：26321000000887766554（开票日期：2026-11-12）" in ac[4]
    assert "保修期：整机6年免费包修" in ac[4]
    assert "安装日期：2026-11-15" in ac[4]
    assert "缺项（待补充凭证）" not in ac[4]

    washer = next(r for r in rows[1:] if "EG100MATE29S" in r[3])
    assert "[待补充保修凭证]" in washer[3]
    assert "发票号：缺项（待补充凭证）" in washer[4]
    assert "保修期：缺项（待补充凭证）" in washer[4]
    assert "安装日期：缺项（待补充凭证）" in washer[4]
    # Ensure purchase_date is NEVER copied into installation_date
    assert "安装日期：2026-12-12" not in washer[4]


def test_suning_never_guesses_install_from_invoice_and_handles_ambiguous_model(tmp_path):
    folder = tmp_path / "sn_edge"
    folder.mkdir()

    # Two separate orders of the SAME fridge model + one invoice with invoice_date only + one warranty with NO order_id
    (folder / "orders.csv").write_bytes(
        (
            "订单号,品牌,商品名称,型号,实付金额,购买日期\n"
            "SN-1001,西门子,无霜冰箱,BCD-502W,5999,2026-10-01\n"
            "SN-1002,西门子,无霜冰箱,BCD-502W,5899,2026-10-05\n"
        ).encode("gb18030")
    )
    (folder / "invoice.txt").write_text(
        "\n".join(
            [
                "凭证类型：电子发票",
                "订单号：SN-1001",
                "型号：BCD-502W",
                "发票号：INV-88990011",
                "开票日期：2026-10-02",
            ]
        ),
        encoding="utf-8",
    )
    # Ambiguous warranty card lacking order_id while 2 orders share BCD-502W -> must NOT guess which order!
    (folder / "ambiguous_warranty.txt").write_text(
        "\n".join(
            [
                "凭证类型：保修凭证",
                "型号：BCD-502W",
                "保修期：压缩机10年保修",
            ]
        ),
        encoding="utf-8",
    )

    rows = c2.suning_sync(cs, str(folder))
    # Summary + SN-1001 + SN-1002 + standalone ambiguous warranty = 4
    assert len(rows) == 4

    ord1 = next(r for r in rows[1:] if "INV-88990011" in r[4])
    assert "开票日期：2026-10-02" in ord1[4]
    # Crucial: invoice_date (2026-10-02) MUST NOT be copied into 安装日期!
    assert "安装日期：缺项（待补充凭证）" in ord1[4]
    assert "保修期：缺项（待补充凭证）" in ord1[4]


# ---------------------------------------------------------------------------
# 8. Security & Error Guards: symlinks, size cap, default dir, malformed files
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cid,fn_name",
    [
        ("meituan", "meituan_sync"),
        ("eleme", "eleme_sync"),
        ("dianping", "dianping_sync"),
        ("dewu", "dewu_sync"),
        ("freshippo", "freshippo_sync"),
        ("suning", "suning_sync"),
    ],
)
def test_security_guards_symlink_oversize_format_scope_and_default_dir(cid, fn_name, tmp_path, monkeypatch):
    sync_fn = getattr(c2, fn_name)

    # 1. Non-existent path -> scope error
    with pytest.raises(cs.Failure, match="^scope$"):
        sync_fn(cs, str(tmp_path / "does_not_exist.json"))

    # 2. Direct symlink rejected -> size error
    real_file = tmp_path / "real.json"
    real_file.write_text("[]", encoding="utf-8")
    link_file = tmp_path / "link.json"
    link_file.symlink_to(real_file)
    with pytest.raises(cs.Failure, match="^size$"):
        sync_fn(cs, str(link_file))

    # 3. Directory containing ONLY a symlink rejected -> size error
    sym_dir = tmp_path / f"symdir_{cid}"
    sym_dir.mkdir()
    (sym_dir / "linked.json").symlink_to(real_file)
    with pytest.raises(cs.Failure, match="^size$"):
        sync_fn(cs, str(sym_dir))

    # 4. Unsupported extension -> format error
    bad_ext = tmp_path / f"bad_{cid}.exe"
    bad_ext.write_text("binary", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        sync_fn(cs, str(bad_ext))

    # 5. Corrupted JSON -> format error
    bad_json = tmp_path / f"broken_{cid}.json"
    bad_json.write_text("{broken json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        sync_fn(cs, str(bad_json))

    # 6. Corrupted XLSX -> format error
    bad_xlsx = tmp_path / f"broken_{cid}.xlsx"
    bad_xlsx.write_bytes(b"not a zip file")
    with pytest.raises(cs.Failure, match="^format$"):
        sync_fn(cs, str(bad_xlsx))

    # 7. Empty directory -> empty error
    empty_dir = tmp_path / f"empty_{cid}"
    empty_dir.mkdir()
    with pytest.raises(cs.Failure, match="^empty$"):
        sync_fn(cs, str(empty_dir))

    # 8. Oversized file (> MAX_LOCAL_FILE_BYTES) -> size error
    big_file = tmp_path / f"big_{cid}.json"
    big_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(c2, "MAX_LOCAL_FILE_BYTES", 1)
    with pytest.raises(cs.Failure, match="^size$"):
        sync_fn(cs, str(big_file))
    monkeypatch.undo()

    # 9. Default ~/Documents/Oddot-Imports/<cid>/ fallback when scope=""
    monkeypatch.setenv("HOME", str(tmp_path))
    default_dir = tmp_path / "Documents" / "Oddot-Imports" / cid
    default_dir.mkdir(parents=True, exist_ok=True)
    sample_name = dict((k[0], k[2]) for k in KIT_MAP)[cid]
    (default_dir / sample_name).write_text(
        (KITS_ROOT / cid / sample_name).read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    rows = sync_fn(cs, "")
    assert len(rows) >= 2
    assert rows[0][0] == f"{cid}:summary"


# ---------------------------------------------------------------------------
# 9. Guides, SVGs, .command scripts & sample files compliance checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", ALL_IDS)
def test_bilingual_guides_format_headers_secrets_and_edition_rules(cid):
    for lang, notice, step_hdr, priv_hdr in (
        (
            "zh-Hans",
            "来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。",
            "## 操作步骤",
            "## 隐私与安全",
        ),
        (
            "en",
            "Third-party connector. Verify the publisher and permissions to protect your privacy.",
            "## Setup steps",
            "## Privacy & security",
        ),
    ):
        gpath = GUIDES_ROOT / cid / f"{lang}-human.md"
        assert gpath.is_file(), f"Missing guide: {gpath}"
        text = gpath.read_text(encoding="utf-8")
        parts = text.split("\n\n", 2)
        assert len(parts) == 3
        title_line, scope_line, rest = parts
        assert title_line.startswith("# ")
        title = title_line[2:]
        assert 1 <= len(title) <= 60
        assert 1 <= len(scope_line) <= 90
        assert "\n" not in title and "\n" not in scope_line
        assert not any(ord(c) < 32 for c in title + scope_line)
        assert rest.startswith(notice), f"Bad notice in {gpath}"
        assert step_hdr in rest
        assert priv_hdr in rest
        assert f"../../GuideImages/{cid}/{lang}.svg" in rest
        for n in ("1. ", "2. ", "3. ", "4. "):
            assert n in rest, f"Missing step {n} in {gpath}"
        assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None, f"Secret regex matched in {gpath}"
        assert "Official Local Export" not in text, f"Overstated 'Official Local Export' in {gpath}"
        assert "官方本地导入" not in text, f"Overstated '官方本地导入' in {gpath}"
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in text, f"Forbidden word {bad!r} in {gpath}"


@pytest.mark.parametrize("cid", ALL_IDS)
@pytest.mark.parametrize("lang", ["zh-Hans", "en"])
def test_svgs_valid_xml_dimensions_and_3_steps(cid, lang):
    spath = IMAGES_ROOT / cid / f"{lang}.svg"
    assert spath.is_file(), f"Missing SVG: {spath}"
    raw = spath.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    assert root.tag.endswith("svg")
    assert root.attrib.get("width") == "940"
    assert root.attrib.get("height") in ("202", "206")
    assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
    circles = [el for el in root.iter() if el.tag.endswith("circle")]
    assert len(circles) == 3
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in raw


@pytest.mark.parametrize("cid,script_name,sample_name", KIT_MAP)
def test_kit_command_scripts_syntax_perms_help_and_samples(cid, script_name, sample_name, tmp_path):
    script = KITS_ROOT / cid / script_name
    assert script.is_file(), f"Missing .command script: {script}"
    mode = stat.S_IMODE(script.stat().st_mode)
    assert mode == 0o755, f"Expected 0755 on {script}, got {oct(mode)}"

    content = script.read_text(encoding="utf-8")
    assert content.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in content
    assert f'CONNECTOR_ID="{cid}"' in content
    assert "Oddot-Imports" in content
    assert LOCAL_CONNECTOR_SECRET_RE.search(content) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in content

    # bash -n syntax check
    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, f"bash -n failed for {script}: {proc.stderr}"

    # --help smoke check
    help_proc = subprocess.run(["bash", str(script), "--help"], capture_output=True, text=True)
    assert help_proc.returncode == 0
    assert cid in help_proc.stdout

    # Functional staging test into isolated temp HOME
    sample = KITS_ROOT / cid / sample_name
    assert sample.is_file(), f"Missing sample file: {sample}"
    sample_text = sample.read_text(encoding="utf-8")
    json.loads(sample_text)  # valid JSON
    assert LOCAL_CONNECTOR_SECRET_RE.search(sample_text) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in sample_text

    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    run_proc = subprocess.run(
        ["bash", str(script), str(sample)],
        input="\n",
        capture_output=True,
        text=True,
        env=env,
    )
    assert run_proc.returncode == 0, f"Script failed: {run_proc.stdout}\n{run_proc.stderr}"
    staged = tmp_path / "Documents" / "Oddot-Imports" / cid / sample_name
    assert staged.is_file()
    assert stat.S_IMODE(staged.stat().st_mode) == 0o600

    # Symlink rejected by .command script
    sym = tmp_path / f"link_{sample_name}"
    sym.symlink_to(sample)
    sym_proc = subprocess.run(
        ["bash", str(script), str(sym)],
        input="\n",
        capture_output=True,
        text=True,
        env=env,
    )
    assert sym_proc.returncode != 0


# ---------------------------------------------------------------------------
# 10. Neon XHigh Security & QA Audit Regression Tests
# ---------------------------------------------------------------------------


def test_audit_shared_cents_math_and_short_order_id_masking(tmp_path):
    # Exact Decimal -> integer cents math: 0.10 + 0.20 == 30 cents (no float drift)
    assert c2._parse_cents("0.10") == 10
    assert c2._parse_cents("0.20") == 20
    assert c2._parse_cents(0.10) + c2._parse_cents(0.20) == 30
    assert c2._format_cents(30) == "¥0.30"
    assert c2._parse_cents("¥1,234.565") == 123457

    # Short <8-char order IDs MUST be masked too (never returned raw)
    for short_id in ("SN-1001", "DW-01", "1234", "AB"):
        masked = c2._mask_order_id(short_id)
        assert masked != short_id
        assert "****" in masked

    # Verify exact cent arithmetic in eleme_sync summary (0.10 + 0.20 == ¥0.30)
    p = tmp_path / "cents.json"
    p.write_text(
        json.dumps(
            [
                {"channel": "饿了么", "order_id": "E1001", "store": "店A", "paid_amount": 0.10, "order_time": "2026-12-28 10:00:00"},
                {"channel": "饿了么", "order_id": "E1002", "store": "店B", "paid_amount": 0.20, "order_time": "2026-12-28 12:00:00"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c2.eleme_sync(cs, str(p))
    assert "合计 ¥0.30" in rows[0][4]
    # Short order ID E1001 must be masked in entry body
    assert "E1001" not in rows[1][4]
    assert "E1****01" in rows[1][4]


@pytest.mark.parametrize(
    "fn_name",
    ["meituan_sync", "eleme_sync", "dianping_sync", "dewu_sync", "freshippo_sync", "suning_sync"],
)
def test_audit_url_schemes_and_broken_symlink_guards(fn_name, tmp_path, monkeypatch):
    sync_fn = getattr(c2, fn_name)
    # 1. URL schemes MUST raise Failure("destination")
    for uri in (
        "http://example.com/a.json",
        "https://example.com/a.json",
        "file:///etc/passwd",
        "ftp://example.com/a.csv",
        "gopher://127.0.0.1:70/",
    ):
        with pytest.raises(cs.Failure, match="^destination$"):
            sync_fn(cs, uri)

    # 2. Broken symlink MUST raise Failure("size"), NOT Failure("scope")!
    broken = tmp_path / f"broken_{fn_name}.json"
    broken.symlink_to(tmp_path / "nonexistent_target.json")
    assert broken.is_symlink() and not broken.exists()
    with pytest.raises(cs.Failure, match="^size$"):
        sync_fn(cs, str(broken))

    # 3. Symlinked ~/Documents/Oddot-Imports MUST raise Failure("size") when scope=""
    home_dir = tmp_path / f"home_{fn_name}"
    (home_dir / "Documents").mkdir(parents=True)
    real_target = tmp_path / f"outside_{fn_name}"
    real_target.mkdir()
    (home_dir / "Documents" / "Oddot-Imports").symlink_to(real_target)
    monkeypatch.setenv("HOME", str(home_dir))
    with pytest.raises(cs.Failure, match="^size$"):
        sync_fn(cs, "")


def test_audit_xlsx_bounded_decompression_and_corrupt_zlib(tmp_path, monkeypatch):
    # 1. Bounded decompressed byte limit enforced via streaming read
    xlsx = tmp_path / "bounded.xlsx"
    _write_minimal_xlsx(
        xlsx,
        [
            ["门店", "购买日期", "品名", "重量", "单位", "实付金额"],
            ["盒马测试店", "2026-12-28", "三文鱼" + ("A" * 2000), "500", "g", "50.00"],
        ],
    )
    monkeypatch.setattr(c2, "MAX_XLSX_UNCOMPRESSED_BYTES", 512)
    with pytest.raises(cs.Failure, match="^size$"):
        c2._read_xlsx_rows(cs, xlsx)
    monkeypatch.undo()

    # 2. Corrupted deflate payload inside valid ZIP structure raises Failure("format")
    bad_deflate = tmp_path / "bad_deflate.xlsx"
    with zipfile.ZipFile(bad_deflate, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/worksheets/sheet1.xml", b"<worksheet><sheetData/></worksheet>")
    raw = bytearray(bad_deflate.read_bytes())
    # Corrupt compressed payload bytes right after local file header (filename len = 24, header = 30+24 = 54)
    for i in range(56, min(len(raw), 64)):
        raw[i] ^= 0xFF
    bad_deflate.write_bytes(bytes(raw))
    with pytest.raises(cs.Failure, match="^format$"):
        c2._read_xlsx_rows(cs, bad_deflate)


def test_audit_meituan_all_5_redaction_bypasses_and_unparseable_fulfillment_date(tmp_path):
    records = [
        {
            "voucher_id": "MTV-AUDIT-01",
            "store": "测试团购门店",
            "package_name": "双人餐",
            "paid_amount": 99.0,
            "order_time": "2026-12-20 10:00:00",
            "fulfillment_date": "待定",  # Unparseable optional date MUST NOT crash!
            "status": "待使用",
            # camelCase + Chinese password keys
            "verificationCode": "CAMEL-VER-1111",
            "exchangeCode": "CAMEL-EXC-2222",
            "consumeCode": "CAMEL-CON-3333",
            "pickupCode": "CAMEL-PCK-4444",
            "voucherPassword": "CAMEL-PWD-5555",
            "voucherPin": "CAMEL-PIN-6666",
            "redeemCode": "CAMEL-RDM-7777",
            "团购密码": "CN-TG-8888",
            "美团密码": "CN-MT-9999",
            "voucher_code": "CROSS-4321-8765",
            "notes": (
                "凭券码123456789012核销；"
                "核销码【9876543210】；"
                "核销码[1122334455]；"
                "券码(6677889900)；"
                "兑换码「4455667788」；"
                "核销码：A-1234-5678"
            ),
        },
        {
            # Second status update for the SAME voucher echoes record 1's code WITHOUT any label!
            "voucher_id": "MTV-AUDIT-01",
            "store": "测试团购门店",
            "paid_amount": 99.0,
            "order_time": "2026-12-20 10:00:00",
            "updated_at": "2026-12-21 18:00:00",
            "status": "已核销",
            "notes": "门店扫码完成，原始编号 CROSS-4321-8765 与 CAMEL-VER-1111 已作废",
        },
    ]
    p = tmp_path / "mt_audit.json"
    p.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

    rows = c2.meituan_sync(cs, str(p))
    assert len(rows) == 2  # summary + 1 merged voucher
    blob = "\n".join(r[0] + "\n" + r[3] + "\n" + r[4] for r in rows)

    leaked_candidates = (
        "123456789012",
        "9876543210",
        "1122334455",
        "6677889900",
        "4455667788",
        "A-1234-5678",
        "CAMEL-VER-1111",
        "CAMEL-EXC-2222",
        "CAMEL-CON-3333",
        "CAMEL-PCK-4444",
        "CAMEL-PWD-5555",
        "CAMEL-PIN-6666",
        "CAMEL-RDM-7777",
        "CN-TG-8888",
        "CN-MT-9999",
        "CROSS-4321-8765",
    )
    for code in leaked_candidates:
        assert code not in blob, f"Meituan redaction bypass leaked: {code}"
    assert "[已隐藏核销码]" in blob


def test_audit_dianping_rejects_userinfo_in_urls(tmp_path):
    assert c2._sanitize_url("https://user:secretpass@m.dianping.com/shopshare/abc") == ""
    assert c2._sanitize_url("https://alice@m.dianping.com/shopshare/abc") == ""
    assert c2._sanitize_url("https://m.dianping.com/shopshare/abc") == "https://m.dianping.com/shopshare/abc"

    p = tmp_path / "dp_userinfo.json"
    p.write_text(
        json.dumps(
            [
                {
                    "city": "上海",
                    "store_name": "测试门店（徐汇店）",
                    "url": "https://alice:hunter2@m.dianping.com/shopshare/secret",
                    "tasting_notes": "不错",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c2.dianping_sync(cs, str(p))
    blob = "\n".join(r[4] for r in rows)
    assert "alice" not in blob
    assert "hunter2" not in blob
    assert "shopshare/secret" not in blob


def test_audit_dewu_inline_certificate_inside_orders_array(tmp_path):
    payload = {
        "orders": [
            {
                "order_id": "DW-INLINE-1",
                "product_name": "Yeezy Boost 350 V2",
                "sku_code": "CP9654",
                "size": "42",
                "paid_amount": 1599.0,
                "purchase_time": "2026-12-20 12:00:00",
                "cert_id": "CERT-INLINE-FLAT",
                "verdict": "鉴别为真（内联平铺原证结论）",
                "auth_time": "2026-12-21 10:00:00",
            },
            {
                "order_id": "DW-INLINE-2",
                "type": "order",
                "product_name": "NB 2002R",
                "sku_code": "M2002RDA",
                "size": "43",
                "paid_amount": 899.0,
                "purchase_time": "2026-12-22 12:00:00",
                "certificate": {
                    "cert_id": "CERT-INLINE-NESTED",
                    "auth_result": "鉴别为真（内联嵌套证书结论）",
                },
            },
        ]
    }
    p = tmp_path / "dewu_inline.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    rows = c2.dewu_sync(cs, str(p))
    assert len(rows) == 3
    r1 = next(r for r in rows[1:] if "CP9654" in r[4])
    assert "CERT-INLINE-FLAT" in r1[4]
    assert "「鉴别为真（内联平铺原证结论）」" in r1[4]

    r2 = next(r for r in rows[1:] if "M2002RDA" in r[4])
    assert "CERT-INLINE-NESTED" in r2[4]
    assert "「鉴别为真（内联嵌套证书结论）」" in r2[4]
    assert "关联鉴别证书 2 单" in rows[0][4]


def test_audit_freshippo_all_4_unit_parsing_fixes(tmp_path):
    items = [
        # 1. "12lb" must NOT match "12l"; "5G" must NOT match "5g"
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "澳洲12lb精选礼盒", "paid_price": 240.0},
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "5G智选礼盒装", "paid_price": 50.0},
        # 2. "0g糖苏打水 500ml" must skip 0g and match 500ml -> 10.00 元/L
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "0g糖苏打水 500ml", "paid_price": 5.0},
        # 3. Prefix multipliers: 2*250g (500g @ 25.50 -> 25.50 元/500g) & 6×330ml (1.98L @ 19.80 -> 10.00 元/L)
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "精选牛排 2*250g", "paid_price": 25.50},
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "精酿啤酒 6×330ml", "paid_price": 19.80},
        # 4. pack_weight & unit_weight fields with pack_count/count
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "冷鲜鸡翅", "pack_weight": 250, "unit": "g", "count": 2, "paid_price": 20.0},
        {"store": "盒马测试店", "date": "2026-12-28", "item_name": "气泡水整箱", "unit_weight": "330ml", "pack_count": 6, "paid_price": 19.80},
    ]
    p = tmp_path / "hm_audit.json"
    p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    rows = c2.freshippo_sync(cs, str(p))
    assert len(rows) == 8  # summary + 7 items

    lb_row = next(r for r in rows[1:] if "12lb" in r[3])
    assert "按件计价" in lb_row[4]
    assert "元/L" not in lb_row[4]

    g5_row = next(r for r in rows[1:] if "5G智选" in r[3])
    assert "按件计价" in g5_row[4]
    assert "元/500g" not in g5_row[4]

    soda_row = next(r for r in rows[1:] if "0g糖苏打水" in r[3])
    assert "10.00 元/L" in soda_row[4]

    steak_row = next(r for r in rows[1:] if "精选牛排" in r[3])
    assert "25.50 元/500g" in steak_row[4]

    beer_row = next(r for r in rows[1:] if "精酿啤酒" in r[3])
    assert "10.00 元/L" in beer_row[4]

    wings_row = next(r for r in rows[1:] if "冷鲜鸡翅" in r[3])
    assert "20.00 元/500g" in wings_row[4]

    sparkling_row = next(r for r in rows[1:] if "气泡水整箱" in r[3])
    assert "10.00 元/L" in sparkling_row[4]


def test_audit_suning_unparseable_invoice_and_installation_dates(tmp_path):
    payload = {
        "orders": [
            {
                "order_id": "SN-DATE-001",
                "product_name": "格力立式空调",
                "model": "KFR-72LW/TEST",
                "paid_amount": 5999.0,
                "purchase_date": "2026-12-01",
                "invoice_no": "INV-99887766",
                "invoice_date": "待开票",
                "warranty_period": "整机10年包修",
                "installation_date": "待预约安装",
            }
        ]
    }
    p = tmp_path / "sn_dates.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    rows = c2.suning_sync(cs, str(p))
    assert len(rows) == 2
    assert "开票日期：待开票" in rows[1][4]
    assert "安装日期：待预约安装" in rows[1][4]


def test_audit_eleme_tb_filename_detection_with_empty_order_id_and_notes(tmp_path):
    p = tmp_path / "tb_orders.json"
    p.write_text(
        json.dumps(
            [{"store": "便利蜂（中关村店）", "paid_amount": 15.6, "order_time": "2026-12-28 11:00:00"}],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c2.eleme_sync(cs, str(p))
    assert len(rows) == 2
    assert "[淘宝闪购]" in rows[1][3]
    assert "来源渠道：淘宝闪购" in rows[1][4]


@pytest.mark.parametrize("cid,script_name,sample_name", KIT_MAP)
def test_audit_command_scripts_symlink_dest_unescape_and_collision(cid, script_name, sample_name, tmp_path):
    script = KITS_ROOT / cid / script_name
    sample = KITS_ROOT / cid / sample_name

    # 1. Symlinked ~/Documents/Oddot-Imports MUST be rejected before mkdir/chmod
    h1 = tmp_path / "h1"
    (h1 / "Documents").mkdir(parents=True)
    outside = tmp_path / "outside1"
    outside.mkdir()
    (h1 / "Documents" / "Oddot-Imports").symlink_to(outside)
    env1 = {"HOME": str(h1), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    p1 = subprocess.run(["bash", str(script), str(sample)], input="\n", capture_output=True, text=True, env=env1)
    assert p1.returncode != 0

    # 2. Symlinked $DEST_DIR MUST be rejected before mkdir/chmod
    h2 = tmp_path / "h2"
    (h2 / "Documents" / "Oddot-Imports").mkdir(parents=True)
    outside2 = tmp_path / "outside2"
    outside2.mkdir()
    (h2 / "Documents" / "Oddot-Imports" / cid).symlink_to(outside2)
    env2 = {"HOME": str(h2), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    p2 = subprocess.run(["bash", str(script), str(sample)], input="\n", capture_output=True, text=True, env=env2)
    assert p2.returncode != 0

    # 3. Terminal escaped path with spaces, parens & brackets AND basename collision disambiguation + same-file -ef skip
    h3 = tmp_path / "h3"
    h3.mkdir()
    env3 = {"HOME": str(h3), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    src_a = tmp_path / "dir_a" / "my (receipt) [1].json"
    src_b = tmp_path / "dir_b" / "my (receipt) [1].json"
    src_a.parent.mkdir(parents=True)
    src_b.parent.mkdir(parents=True)
    src_a.write_text('{"ver": "A"}', encoding="utf-8")
    src_b.write_text('{"ver": "B"}', encoding="utf-8")

    escaped_a = str(src_a).replace(" ", r"\ ").replace("(", r"\(").replace(")", r"\)").replace("[", r"\[").replace("]", r"\]")
    p3 = subprocess.run(["bash", str(script), escaped_a], input="\n", capture_output=True, text=True, env=env3)
    assert p3.returncode == 0, f"{p3.stdout}\n{p3.stderr}"
    staged_a = h3 / "Documents" / "Oddot-Imports" / cid / "my (receipt) [1].json"
    assert staged_a.is_file() and json.loads(staged_a.read_text(encoding="utf-8")) == {"ver": "A"}

    # Re-staging exact same file (-ef) must succeed without creating duplicate
    p_same = subprocess.run(["bash", str(script), str(staged_a)], input="\n", capture_output=True, text=True, env=env3)
    assert p_same.returncode == 0
    assert not (h3 / "Documents" / "Oddot-Imports" / cid / "my (receipt) [1]-2.json").exists()

    # Staging DIFFERENT file with identical basename must disambiguate instead of overwriting A!
    p_coll = subprocess.run(["bash", str(script), str(src_b)], input="\n", capture_output=True, text=True, env=env3)
    assert p_coll.returncode == 0
    staged_b = h3 / "Documents" / "Oddot-Imports" / cid / "my (receipt) [1]-2.json"
    assert staged_b.is_file()
    assert json.loads(staged_a.read_text(encoding="utf-8")) == {"ver": "A"}
    assert json.loads(staged_b.read_text(encoding="utf-8")) == {"ver": "B"}


def test_audit_dianping_command_rejects_symlink_note_file(tmp_path):
    script = KITS_ROOT / "dianping" / "一键整理大众点评探店收藏.command"
    home = tmp_path / "dp_home"
    dest = home / "Documents" / "Oddot-Imports" / "dianping"
    dest.mkdir(parents=True)
    target = tmp_path / "victim.txt"
    target.write_text("DO_NOT_TOUCH", encoding="utf-8")
    (dest / "my-dianping-notes.md").symlink_to(target)

    env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    # Choose option 2 (interactive note), enter city/store/addr/url/note
    proc = subprocess.run(
        ["bash", str(script)],
        input="2\n上海\n测试店\n测试地址\nhttps://m.dianping.com/1\n好吃\n\n",
        capture_output=True,
        text=True,
        env=env,
    )
    assert proc.returncode != 0
    assert target.read_text(encoding="utf-8") == "DO_NOT_TOUCH"

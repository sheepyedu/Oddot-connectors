"""Comprehensive offline unit tests for Batch C1 e-commerce connectors.

Connectors covered:
  - taobao
  - jd-orders
  - pinduoduo
  - xianyu
  - vipshop
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import socket
import stat
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import pytest

ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
BATCH_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_c1_ecommerce.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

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


cs = _load_module("batch_c1_cs", CS_PATH)
c1 = _load_module("batch_c1_ecommerce", BATCH_PATH)


def _write_minimal_xlsx(path: Path, rows: list[list[str]]) -> Path:
    """Create a valid minimal .xlsx workbook using pure Python stdlib zipfile."""
    shared_strings: list[str] = []
    shared_index: dict[str, int] = {}

    def get_si(val: str) -> int:
        if val not in shared_index:
            shared_index[val] = len(shared_strings)
            shared_strings.append(val)
        return shared_index[val]

    def col_letter(idx: int) -> str:
        out = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            out = chr(ord("A") + rem) + out
        return out

    sheet_rows_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells_xml = []
        for c_idx, cell_val in enumerate(row):
            ref = f"{col_letter(c_idx)}{r_idx}"
            si = get_si(str(cell_val))
            cells_xml.append(f'<c r="{ref}" t="s"><v>{si}</v></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    ss_items = "".join(f"<si><t>{xml_escape(s)}</t></si>" for s in shared_strings)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{ss_items}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(sheet_rows_xml)}</sheetData></worksheet>"
    )

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", shared_xml.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))
    return path


# ---------------------------------------------------------------------------
# 1. Isolated stdlib import, zero-network module audit & ADAPTER_SPECS checks
# ---------------------------------------------------------------------------


def test_isolated_stdlib_import_exports_and_zero_network_imports():
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(BATCH_PATH.parent)!r}); "
                "import batch_c1_ecommerce as m; "
                "assert m.EXTRA_HOSTS == set(); "
                "assert m.CLOUD_SERVICES == (); "
                "assert m.ALL_NEW_SERVICES == ('taobao', 'jd-orders', 'pinduoduo', 'xianyu', 'vipshop'); "
                "assert len(m.ADAPTER_SPECS) == 5; "
                "assert 'urllib.request' not in sys.modules; "
                "assert 'http.client' not in sys.modules; "
                "assert 'socket' not in sys.modules; "
                "print('BATCH_C1_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_C1_STDLIB_OK" in proc.stdout


def test_adapter_specs_schema_lengths_kits_and_no_forbidden_words():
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
    for spec in c1.ADAPTER_SPECS:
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
            assert bad not in blob
        assert LOCAL_CONNECTOR_SECRET_RE.search(blob) is None
    assert tuple(ids) == c1.ALL_NEW_SERVICES


def test_exact_cent_money_parsing_and_formatting():
    assert c1._parse_money_cents("¥19.99") == 1999
    assert c1._parse_money_cents("￥1,299.50元") == 129950
    assert c1._parse_money_cents("RMB 0.10") + c1._parse_money_cents("0.20") == 30
    assert c1._parse_money_cents(29.9) == 2990
    assert c1._parse_money_cents(-25.05) == -2505
    assert c1._parse_money_cents({"cents": 45800}) == 45800
    assert c1._parse_money_cents("NaN") is None
    assert c1._parse_money_cents(True) is None
    assert c1._format_cents(1999) == "¥19.99"
    assert c1._format_cents(-2505) == "-¥25.05"
    assert c1._format_cents(0) == "¥0.00"


# ---------------------------------------------------------------------------
# 2. Taobao adapter tests (Reflow JSON, GB18030 CSV, XLSX, dedup, refund link)
# ---------------------------------------------------------------------------


def test_taobao_sample_reflow_json_masking_and_refund_linkage():
    sample = KITS_ROOT / "taobao/sample-taobao.json"
    rows = c1.taobao_sync(cs, str(sample))
    assert len(rows) == 4  # summary + 3 sub-orders
    by_id = {r[0]: r for r in rows}
    summary = by_id["taobao:summary"]
    assert "唯一订单/子单数：3 条" in summary[4]
    assert "实付累计：¥764.90" in summary[4]
    assert "退款累计：¥79.90" in summary[4]
    assert "扣除退款净消费：¥685.00" in summary[4]

    # Raw full order IDs MUST NOT appear in display; masked 246****1234 MUST appear
    full_text = "\n".join(r[3] + "\n" + r[4] for r in rows)
    assert "246813579024681234" not in full_text
    assert "246****1234" in full_text
    assert "SF1608923456789" in full_text
    assert "极客外设官方旗舰店" in full_text

    # Sub-order 2 keeps original order fields AND linked refund without losing original data
    wrist_rest = next(r for r in rows if "胡桃木人体工学键盘手托" in r[3])
    assert "实付：¥79.90" in wrist_rest[4]
    assert "规格：75配列 / 315mm" in wrist_rest[4]
    assert "关联退款记录（保留原订单明细）" in wrist_rest[4]
    assert "退款金额 ¥79.90" in wrist_rest[4]


def test_taobao_gb18030_csv_xlsx_suborder_dedup_and_parent_refund(tmp_path):
    tb_dir = tmp_path / "tb_exports"
    tb_dir.mkdir()

    # GB18030 CSV with preamble line, duplicate (order_id, sub_order_id), refund row, and footer total
    csv_text = "\n".join(
        [
            "淘宝订单导出清单（2026年12月）",
            "订单编号,子订单编号,店铺名称,宝贝标题,宝贝属性,数量,实付款,订单状态,物流单号,下单时间",
            "123456789012345678,12345678901234567801,清风文具店,日本中性笔 0.5mm,黑色 10支装,1,¥28.50,交易成功,,2026-12-10 09:00:00",
            "123456789012345678,12345678901234567801,清风文具店,日本中性笔 0.5mm,黑色 10支装,1,28.5,交易成功,YT9988776655,2026-12-10 09:00:00",
            "合计,,,,,2,57.00,,,",
        ]
    )
    (tb_dir / "orders_gb18030.csv").write_bytes(csv_text.encode("gb18030"))

    # XLSX containing a second sub-order under the same parent + separate refund row linked to parent order_id
    _write_minimal_xlsx(
        tb_dir / "extra.xlsx",
        [
            ["订单编号", "子订单编号", "店铺名称", "宝贝标题", "规格", "实付款", "订单状态", "记录类型", "退款金额", "退款状态", "下单时间"],
            ["123456789012345678", "12345678901234567802", "清风文具店", "活页笔记本 B5", "米白护眼纸", "32.00", "交易成功", "order", "", "", "2026-12-10 09:00:00"],
            ["123456789012345678", "12345678901234567801", "", "", "", "", "", "refund", "8.50", "部分退款成功", "2026-12-12 10:00:00"],
        ],
    )

    rows = c1.taobao_sync(cs, str(tb_dir))
    assert len(rows) == 3  # summary + 2 unique sub-orders (duplicate skipped & enriched!)
    summary = rows[0]
    assert "按主/子单去重跳过 1 条" in summary[4]
    assert "实付累计：¥60.50" in summary[4]
    assert "退款累计：¥8.50" in summary[4]

    pen_row = next(r for r in rows if "日本中性笔" in r[3])
    assert "123****5678" in pen_row[4]
    assert "123456789012345678" not in pen_row[4]
    assert "物流单号：YT9988776655" in pen_row[4]  # Enriched from duplicate row!
    assert "实付：¥28.50" in pen_row[4]  # Original paid preserved after refund!
    assert "退款金额 ¥8.50" in pen_row[4]

    # Stable dedup key check across repeated runs
    rows_again = c1.taobao_sync(cs, str(tb_dir))
    assert [r[0] for r in rows_again[1:]] == [r[0] for r in rows[1:]]


def test_taobao_default_oddot_imports_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    dest = tmp_path / "Documents/Oddot-Imports/taobao"
    dest.mkdir(parents=True)
    (dest / "sample.json").write_text(
        (KITS_ROOT / "taobao/sample-taobao.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    rows = c1.taobao_sync(cs, "")
    assert len(rows) == 4


# ---------------------------------------------------------------------------
# 3. JD Orders adapter tests (split packages, invoices, warranty, XLSX, URL clean)
# ---------------------------------------------------------------------------


def test_jd_sample_split_packages_invoices_warranty_and_refund():
    sample = KITS_ROOT / "jd-orders/sample-jd-orders.json"
    rows = c1.jd_orders_sync(cs, str(sample))
    assert len(rows) == 3  # summary + 2 SKUs across 2 split child packages
    summary = rows[0]
    assert "拆单包裹：1 笔父单拆分为 2 个子包裹" in summary[4]
    assert "含电子发票 2 条 · 含保修信息 2 条" in summary[4]
    assert "实付累计：¥2068.00" in summary[4]
    assert "关联退款 1 笔（¥20.00）" in summary[4]

    full_text = "\n".join(r[3] + "\n" + r[4] for r in rows)
    assert "298765432101" not in full_text
    assert "298765432102" not in full_text
    assert "298****2101" in full_text
    assert "298****2102" in full_text
    assert "298****2103" in full_text

    monitor = next(r for r in rows if "4K IPS 护眼显示器" in r[3])
    assert "[拆单包裹]" in monitor[3]
    assert "电子发票号：26312000000188994411" in monitor[4]
    assert "保修期：3年上门换新质保" in monitor[4]
    assert "质保至：2029-12-15" in monitor[4]
    assert "保修链接：https://myjd.jd.com/afs/example/100088123456" in monitor[4]

    arm = next(r for r in rows if "显示器支架" in r[3])
    assert "价保退差成功" in arm[4]
    assert "退款金额 ¥20.00" in arm[4]


def test_jd_xlsx_exporter_plus_external_invoice_warranty_and_url_sanitization(tmp_path):
    jd_dir = tmp_path / "jd_folder"
    jd_dir.mkdir()

    _write_minimal_xlsx(
        jd_dir / "jd_order_exporter.xlsx",
        [
            ["父订单号", "子订单号", "SKU编号", "商品名称", "店铺名称", "数量", "实付金额", "订单状态", "物流单号", "下单时间"],
            ["310099887700", "310099887701", "SKU8801", "降噪蓝牙耳机 Pro", "京东自营音频", "1", "1299.00", "已完成", "JD00112233", "2026-12-01 10:00:00"],
            ["310099887700", "310099887702", "SKU8802", "耳机硅胶保护壳", "京东自营音频", "1", "39.00", "已完成", "JD00112234", "2026-12-01 10:00:00"],
        ],
    )
    (jd_dir / "invoices_warranty.json").write_text(
        json.dumps(
            {
                "invoices": [
                    {
                        "order_id": "310099887700",
                        "sku_id": "SKU8801",
                        "invoice_no": "26440011223344",
                        "invoice_url": "https://invoice.jd.com/view?id=99&token=LEAKEDSECRET9999",
                    }
                ],
                "warranties": [
                    {
                        "order_id": "310099887700",
                        "sku_id": "SKU8801",
                        "warranty_period": "2年官方延保",
                        "warranty_url": "https://myjd.jd.com/afs?sku=SKU8801&cookie=BADCOOKIE123456",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = c1.jd_orders_sync(cs, str(jd_dir))
    assert len(rows) == 3
    earphone = next(r for r in rows if "降噪蓝牙耳机 Pro" in r[3])
    assert "电子发票号：26440011223344" in earphone[4]
    assert "保修期：2年官方延保" in earphone[4]
    assert "LEAKEDSECRET9999" not in earphone[4]
    assert "BADCOOKIE123456" not in earphone[4]
    assert "https://invoice.jd.com/view?id=99" in earphone[4]
    assert "https://myjd.jd.com/afs?sku=SKU8801" in earphone[4]


# ---------------------------------------------------------------------------
# 4. Pinduoduo adapter tests (group-buy, exact cents, amount-conflict preservation)
# ---------------------------------------------------------------------------


def test_pinduoduo_sample_group_buy_and_refund():
    sample = KITS_ROOT / "pinduoduo/sample-pinduoduo.json"
    rows = c1.pinduoduo_sync(cs, str(sample))
    assert len(rows) == 3  # summary + 2 orders
    summary = rows[0]
    assert "已确认无冲突实付累计：¥93.70" in summary[4]
    assert "金额冲突待核对订单：0 笔" in summary[4]
    assert "退款累计：¥5.00" in summary[4]

    charger = next(r for r in rows if "氮化镓 65W" in r[3])
    assert "拼单状态：拼单成功（2人团）" in charger[4]
    assert "实付：¥68.90" in charger[4]
    assert "261****2334" in charger[4]
    assert "261219-884422001122334" not in charger[4]


def test_pinduoduo_amount_conflict_keeps_both_values_and_flags_review(tmp_path):
    pdd_dir = tmp_path / "pdd_conflict"
    pdd_dir.mkdir()

    # Export A has order 261201-111122223333 with ¥29.90 and order 261201-444455556666 with ¥15.00
    (pdd_dir / "export_a.csv").write_bytes(
        "\n".join(
            [
                "订单号,店铺,商品名称,拼单状态,实付金额,订单状态,下单时间",
                "261201-111122223333,生活百货店,抽纸整箱 24包,拼单成功,¥29.90,已签收,2026-12-01 12:00:00",
                "261201-444455556666,数码配件店,Type-C 数据线,拼单成功,15.00,已签收,2026-12-02 12:00:00",
            ]
        ).encode("gb18030")
    )

    # Export B has:
    #   - SAME order 261201-111122223333 with CONFLICTING paid amount ¥34.90 (must NOT overwrite!)
    #   - SAME order 261201-444455556666 with EQUIVALENT paid amount 15.0 (same 1500 cents -> NOT conflict!)
    #   - Refund row for 261201-444455556666 (must NOT trigger false paid conflict!)
    (pdd_dir / "export_b.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "order_id": "261201-111122223333",
                        "title": "抽纸整箱 24包",
                        "group_buy_status": "拼单成功",
                        "actual_paid": "34.90",
                        "status": "已签收",
                        "order_time": "2026-12-01 12:00:00",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "order_id": "261201-444455556666",
                        "title": "Type-C 数据线",
                        "actual_paid": 15.0,
                        "order_time": "2026-12-02 12:00:00",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "record_type": "refund",
                        "order_id": "261201-444455556666",
                        "refund_amount": "3.00",
                        "refund_status": "部分退款成功",
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )

    rows = c1.pinduoduo_sync(cs, str(pdd_dir))
    assert len(rows) == 3  # summary + 2 unique orders
    summary = rows[0]
    assert "金额冲突待核对订单：1 笔" in summary[4]
    assert "待核对（金额冲突）" in summary[4]
    assert "已确认无冲突实付累计：¥15.00" in summary[4]

    tissue = next(r for r in rows if "抽纸整箱" in r[3])
    assert "待核对（金额冲突）" in tissue[3]
    assert "待核对（金额冲突）" in tissue[4]
    assert "¥29.90" in tissue[4]
    assert "¥34.90" in tissue[4]
    assert "export_a.csv" in tissue[4] and "export_b.jsonl" in tissue[4]

    cable = next(r for r in rows if "Type-C 数据线" in r[3])
    assert "待核对（金额冲突）" not in cable[3]
    assert "实付：¥15.00" in cable[4]
    assert "退款金额 ¥3.00" in cable[4]


# ---------------------------------------------------------------------------
# 5. Xianyu adapter tests (compliance, local price compare, zero-network guarantee)
# ---------------------------------------------------------------------------


def test_xianyu_sample_price_compare_and_zero_network_guarantee(monkeypatch):
    def forbid_network(*args, **kwargs):
        raise AssertionError("Xianyu adapter must NEVER make network calls!")

    monkeypatch.setattr(urllib.request, "urlopen", forbid_network)
    monkeypatch.setattr(socket, "create_connection", forbid_network)

    sample = KITS_ROOT / "xianyu/sample-xianyu.json"
    rows = c1.xianyu_sync(cs, str(sample))
    summary = rows[0]
    assert "2026-10-07" in summary[4]
    assert "零抓取、零自动登录、零自动回复、零联网请求" in summary[4]

    # Sample has 3 items in 品类:数码主机 (3480, 3520, 3650) and 1 item in 摄影器材 (no compare bucket)
    cmp_rows = [r for r in rows if r[0].startswith("xianyu:price-compare:")]
    cat_cmp = next(r for r in cmp_rows if "品类:数码主机" in r[3])
    assert "最低价：¥3480.00" in cat_cmp[4]
    assert "中位价：¥3520.00" in cat_cmp[4]
    assert "最高价：¥3650.00" in cat_cmp[4]
    assert not any("摄影器材" in r[3] for r in cmp_rows)

    # User-provided URL preserved strictly as clickable reference
    first_item = next(r for r in rows if "自用几乎全新" in r[3])
    assert "参考链接（仅作本地书签，不自动访问）：https://www.goofish.com/item?id=example1001" in first_item[4]


def test_xianyu_markdown_txt_even_median_and_url_security(tmp_path):
    xy_dir = tmp_path / "xy_notes"
    xy_dir.mkdir()

    # 4 quotes in same category to verify even-count exact median: [100, 120, 140, 200] -> median 130.00
    (xy_dir / "quotes.md").write_text(
        """## 机械键盘报价 1
类型：询价
品类：外设
价格：¥100.00
链接：https://www.goofish.com/item?id=1&token=SECRETTOKEN99999
成色：9新

---

## 机械键盘报价 2
类型：询价
品类：外设
价格：120元
链接：javascript:alert(1)

---

## 机械键盘报价 3
类型：报价
品类：外设
价格：140.00

---

## 机械键盘报价 4
类型：成交
品类：外设
价格：200.00
""",
        encoding="utf-8",
    )

    rows = c1.xianyu_sync(cs, str(xy_dir))
    cmp_row = next(r for r in rows if r[0].startswith("xianyu:price-compare:") and "品类:外设" in r[3])
    assert "最低价：¥100.00" in cmp_row[4]
    assert "中位价：¥130.00" in cmp_row[4]
    assert "最高价：¥200.00" in cmp_row[4]

    all_text = "\n".join(r[4] for r in rows)
    assert "SECRETTOKEN99999" not in all_text
    assert "javascript:" not in all_text
    assert "https://www.goofish.com/item?id=1" in all_text


# ---------------------------------------------------------------------------
# 6. Vipshop adapter tests (full vs partial refund, NO fabricated return deadlines)
# ---------------------------------------------------------------------------


def test_vipshop_sample_full_vs_partial_and_explicit_deadline_only():
    sample = KITS_ROOT / "vipshop/sample-vipshop.json"
    rows = c1.vipshop_sync(cs, str(sample))
    assert len(rows) == 3  # summary + 2 orders

    summary = rows[0]
    assert "整单退款 1 笔 · 部分退货 1 笔" in summary[4]
    assert "含显式退货截止日订单：1 笔（源数据未提供时绝不推算编造）" in summary[4]

    # Order 1: partial item return + explicit return_deadline
    anta = next(r for r in rows if "安踏" in r[3])
    assert "[部分退货]" in anta[3]
    assert "退款类型：部分退货" in anta[4]
    assert "实付：¥458.00" in anta[4]
    assert "退款合计：¥159.00" in anta[4]
    assert "退后净实付：¥299.00" in anta[4]
    assert "退货截止日：2026-12-30" in anta[4]
    assert "261****4321" in anta[4]
    assert "2612169087654321" not in anta[4]

    # Order 2: full-order refund + NO return_deadline in source -> NEVER fabricated!
    erdos = next(r for r in rows if "鄂尔多斯" in r[3])
    assert "[整单退款]" in erdos[3]
    assert "退款类型：整单退款" in erdos[4]
    assert "退款合计：¥680.00" in erdos[4]
    assert "退后净实付：¥0.00" in erdos[4]
    assert "退货截止日" not in erdos[4]


def test_vipshop_inferred_full_vs_partial_and_xlsx_gb18030_no_invented_deadline(tmp_path):
    vip_dir = tmp_path / "vip_exports"
    vip_dir.mkdir()

    # CSV without explicit refund_type: infer partial vs full by exact cent comparison, and NO return_deadline
    (vip_dir / "vip.csv").write_bytes(
        "\n".join(
            [
                "订单号,品牌,商品名称,尺码,数量,实付金额,订单状态,退款金额,退货件数,下单时间",
                "880011223344,耐克,运动卫衣两件套,L,2,398.00,已签收,199.00,1,2026-12-10 10:00:00",
                "880011223355,优衣库,羽绒背心,M,1,249.00,已退款,249.00,1,2026-12-11 11:00:00",
            ]
        ).encode("gb18030")
    )

    # XLSX order WITH explicit 退货截止日
    _write_minimal_xlsx(
        vip_dir / "vip_deadline.xlsx",
        [
            ["订单号", "品牌", "商品名称", "实付金额", "订单状态", "退货截止日", "下单时间"],
            ["880011223366", "波司登", "轻薄羽绒服", "799.00", "已签收", "2026-12-31", "2026-12-18 09:00:00"],
        ],
    )

    rows = c1.vipshop_sync(cs, str(vip_dir))
    assert len(rows) == 4
    nike = next(r for r in rows if "耐克" in r[3])
    assert "退款类型：部分退货" in nike[4]
    assert "退货截止日" not in nike[4]

    uniqlo = next(r for r in rows if "优衣库" in r[3])
    assert "退款类型：整单退款" in uniqlo[4]
    assert "退货截止日" not in uniqlo[4]

    bosideng = next(r for r in rows if "波司登" in r[3])
    assert "退货截止日：2026-12-31" in bosideng[4]


# ---------------------------------------------------------------------------
# 7. Security guards across ALL 5 adapters (SSRF/URL, symlink, size, malformed)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fn",
    [
        c1.taobao_sync,
        c1.jd_orders_sync,
        c1.pinduoduo_sync,
        c1.xianyu_sync,
        c1.vipshop_sync,
    ],
)
def test_all_adapters_block_urls_symlinks_oversize_and_malformed(fn, tmp_path, monkeypatch):
    # Remote URLs / file:// schemes always rejected
    for bad_uri in (
        "https://buyertrade.taobao.com/orders",
        "http://169.254.169.254/latest/meta-data/",
        "https://www.goofish.com/item?id=123",
        "file:///etc/passwd",
    ):
        with pytest.raises(cs.Failure, match="^destination$"):
            fn(cs, bad_uri)

    # Missing file
    with pytest.raises(cs.Failure, match="^scope$"):
        fn(cs, str(tmp_path / "does_not_exist.json"))

    # Direct symlink rejected
    real = tmp_path / "real.json"
    real.write_text('{"orders": []}', encoding="utf-8")
    link = tmp_path / "link.json"
    link.symlink_to(real)
    with pytest.raises(cs.Failure, match="^size$"):
        fn(cs, str(link))

    # Directory containing only symlink rejected
    sym_dir = tmp_path / "sym_only"
    sym_dir.mkdir(exist_ok=True)
    sl = sym_dir / "only.json"
    if not sl.exists() and not sl.is_symlink():
        sl.symlink_to(real)
    with pytest.raises(cs.Failure, match="^size$"):
        fn(cs, str(sym_dir))

    # Unsupported extension rejected
    bad_ext = tmp_path / "binary.exe"
    bad_ext.write_bytes(b"MZ")
    with pytest.raises(cs.Failure, match="^format$"):
        fn(cs, str(bad_ext))

    # Corrupt JSON rejected
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        fn(cs, str(corrupt))

    # Empty valid JSON rejected
    empty_json = tmp_path / "empty.json"
    empty_json.write_text("[]", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^empty$"):
        fn(cs, str(empty_json))

    # Oversized file (> MAX_LOCAL_FILE_BYTES) rejected
    big = tmp_path / "big.json"
    big.write_text('{"orders": []}', encoding="utf-8")
    monkeypatch.setattr(c1, "MAX_LOCAL_FILE_BYTES", 4)
    with pytest.raises(cs.Failure, match="^size$"):
        fn(cs, str(big))


# ---------------------------------------------------------------------------
# 8. Guides, SVGs, .command scripts & sample files compliance checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", ["taobao", "jd-orders", "pinduoduo", "xianyu", "vipshop"])
def test_bilingual_guides_format_headers_disclaimers_secrets_and_edition_rules(cid):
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
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in text, f"Forbidden word {bad!r} in {gpath}"

    zh_text = (GUIDES_ROOT / cid / "zh-Hans-human.md").read_text(encoding="utf-8")
    en_text = (GUIDES_ROOT / cid / "en-human.md").read_text(encoding="utf-8")
    if cid in ("taobao", "jd-orders", "pinduoduo"):
        assert "Reflow" in zh_text and "Reflow" in en_text
    if cid == "jd-orders":
        assert "jd_order_exporter" in zh_text and "jd_order_exporter" in en_text
    if cid == "xianyu":
        assert "2026-10-07" in zh_text and "2026-10-07" in en_text
        assert "零抓取" in zh_text and "zero scraping" in en_text.lower()


@pytest.mark.parametrize("cid", ["taobao", "jd-orders", "pinduoduo", "xianyu", "vipshop"])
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


@pytest.mark.parametrize(
    "cid,script_name,sample_name",
    [
        ("taobao", "一键导入淘宝订单(含Reflow引导).command", "sample-taobao.json"),
        ("jd-orders", "一键导入京东订单与保修.command", "sample-jd-orders.json"),
        ("pinduoduo", "一键导入拼多多订单.command", "sample-pinduoduo.json"),
        ("xianyu", "一键整理闲鱼本地记录.command", "sample-xianyu.json"),
        ("vipshop", "一键导入唯品会订单.command", "sample-vipshop.json"),
    ],
)
def test_kit_command_scripts_syntax_perms_help_and_samples(cid, script_name, sample_name):
    script = KITS_ROOT / cid / script_name
    assert script.is_file(), f"Missing .command script: {script}"
    mode = stat.S_IMODE(script.stat().st_mode)
    assert mode == 0o755, f"Expected 0755 on {script}, got {oct(mode)}"
    content = script.read_text(encoding="utf-8")
    assert content.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in content
    assert f'CONNECTOR_ID="{cid}"' in content or f"Oddot-Imports/{cid}" in content
    assert LOCAL_CONNECTOR_SECRET_RE.search(content) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in content

    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, f"bash -n failed for {script}: {proc.stderr}"

    help_proc = subprocess.run([str(script), "--help"], capture_output=True, text=True)
    assert help_proc.returncode == 0, f"--help failed for {script}: {help_proc.stderr}"

    sample = KITS_ROOT / cid / sample_name
    assert sample.is_file(), f"Missing sample file: {sample}"
    sample_text = sample.read_text(encoding="utf-8")
    json.loads(sample_text)
    assert LOCAL_CONNECTOR_SECRET_RE.search(sample_text) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in sample_text


def test_adapter_source_has_no_forbidden_words_or_secrets():
    src = BATCH_PATH.read_text(encoding="utf-8")
    assert LOCAL_CONNECTOR_SECRET_RE.search(src) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in src


# ---------------------------------------------------------------------------
# 9. Security & QA audit regression tests
# ---------------------------------------------------------------------------


def test_is_refund_row_with_title_column_not_misclassified_as_order(tmp_path):
    # Refund row carrying 宝贝标题/title + refund_amount > 0 + blank/0 actual_paid MUST be treated as refund
    assert c1._is_refund_row(
        {
            "订单编号": "123456789012345678",
            "宝贝标题": "机械键盘",
            "实付款": "",
            "退款金额": "99.00",
            "退款状态": "退款成功",
        }
    )
    assert c1._is_refund_row(
        {
            "order_id": "123456789012345678",
            "title": "机械键盘",
            "actual_paid": "0.00",
            "refund_amount": "45.50",
        }
    )
    # Normal order row with positive actual_paid AND inline refund_amount MUST remain an order
    assert not c1._is_refund_row(
        {
            "订单编号": "123456789012345678",
            "宝贝标题": "机械键盘",
            "实付款": "299.00",
            "退款金额": "50.00",
            "退款状态": "部分退款",
        }
    )

    # End-to-end CSV test: refund row with 宝贝标题 attaches to parent order without overwriting or duplicating
    csv_path = tmp_path / "tb_with_titled_refund.csv"
    csv_path.write_text(
        "\n".join(
            [
                "订单编号,子订单编号,店铺名称,宝贝标题,实付款,订单状态,退款金额,退款状态,下单时间",
                "998877665544332211,99887766554433221101,极客外设店,静音鼠标,199.00,交易成功,,,2026-12-10 10:00:00",
                "998877665544332211,99887766554433221101,极客外设店,静音鼠标,,退款中,30.00,部分退款成功,2026-12-11 10:00:00",
            ]
        ),
        encoding="utf-8",
    )
    rows = c1.taobao_sync(cs, str(csv_path))
    assert len(rows) == 2  # summary + 1 order (NOT 2 orders!)
    assert "实付累计：¥199.00" in rows[0][4]
    assert "退款累计：¥30.00" in rows[0][4]
    assert "实付：¥199.00" in rows[1][4]
    assert "退款金额 ¥30.00" in rows[1][4]


def test_taobao_synthetic_sub_order_id_not_masked(tmp_path):
    p = tmp_path / "tb_synth.json"
    p.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "orderId": "246813579024681234",
                        "shopName": "书店",
                        "createTime": "2026-12-18 14:00:00",
                        "subOrders": [
                            {"title": "书籍甲", "actualPaid": "45.00"},
                            {"subOrderId": "24681357902468123402", "title": "书籍乙", "actualPaid": "55.00"},
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c1.taobao_sync(cs, str(p))
    book1 = next(r for r in rows if "书籍甲" in r[3])
    book2 = next(r for r in rows if "书籍乙" in r[3])
    assert "su****_1" not in book1[4]
    assert "（子单：sub_1）" in book1[4]
    assert "246****3402" in book2[4]
    assert "24681357902468123402" not in book2[4]


def test_jd_strips_refresh_token_query_param(tmp_path):
    p = tmp_path / "jd_refresh.json"
    p.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "310011223344",
                        "sku_id": "SKU100",
                        "sku_name": "固态硬盘 2TB",
                        "actual_paid": "899.00",
                        "order_time": "2026-12-15 10:00:00",
                        "invoice_no": "2699887766",
                        "invoice_url": "https://invoice.jd.com/pdf?doc=1&refresh_token=REFRESHSECRET9999",
                        "warranty_url": "https://myjd.jd.com/afs?sku=SKU100&refresh_token=REFRESHSECRET8888",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c1.jd_orders_sync(cs, str(p))
    body = rows[1][4]
    assert "REFRESHSECRET9999" not in body
    assert "REFRESHSECRET8888" not in body
    assert "https://invoice.jd.com/pdf?doc=1" in body
    assert "https://myjd.jd.com/afs?sku=SKU100" in body


def test_pinduoduo_nested_items_extract_inline_refunds(tmp_path):
    p = tmp_path / "pdd_nested_refund.json"
    p.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "261220-776655443322110",
                        "shop": "百货优选店",
                        "group_buy_status": "拼单成功",
                        "order_time": "2026-12-20 11:00:00",
                        "items": [
                            {
                                "sub_order_id": "PDDSUB001",
                                "title": "保温杯 500ml",
                                "actual_paid": "59.90",
                                "refund_amount": "10.00",
                                "refund_status": "部分退款成功",
                                "refund_reason": "杯盖轻微划痕补偿",
                            },
                            {
                                "title": "替换杯套",
                                "actual_paid": "12.00",
                                "refund_amount": "12.00",
                                "refund_status": "全额退款成功",
                            },
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c1.pinduoduo_sync(cs, str(p))
    assert len(rows) == 3  # summary + 2 nested items
    assert "关联退款：2 笔（退款累计：¥22.00）" in rows[0][4]

    cup = next(r for r in rows if "保温杯" in r[3])
    sleeve = next(r for r in rows if "替换杯套" in r[3])
    assert "退款金额 ¥10.00" in cup[4]
    assert "杯盖轻微划痕补偿" in cup[4]
    assert "退款金额 ¥12.00" in sleeve[4]
    assert "su****_2" not in sleeve[4]
    assert "（子单：sub_2）" in sleeve[4]


def test_vipshop_preserves_orphan_refund_rows(tmp_path):
    p = tmp_path / "vip_orphan.json"
    p.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "2612019087650001",
                        "brand": "优衣库",
                        "title": "摇粒绒外套",
                        "actual_paid": "199.00",
                        "order_time": "2026-12-01 09:00:00",
                    }
                ],
                "refunds": [
                    {
                        "order_id": "2611159087658888",
                        "refund_id": "VIPRF99887766",
                        "refund_type": "部分退货",
                        "refund_amount": "129.00",
                        "refund_quantity": 1,
                        "returned_item": "针织开衫",
                        "refund_status": "退货退款成功",
                        "reason": "尺码偏大",
                        "refund_time": "2026-12-05 15:00:00",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = c1.vipshop_sync(cs, str(p))
    assert len(rows) == 3  # summary + 1 order + 1 preserved orphan refund!
    assert "独立退款记录：1 笔" in rows[0][4]
    assert "退款累计：¥129.00" in rows[0][4]
    assert "部分退货 1 笔" in rows[0][4]

    orphan = next(r for r in rows if r[0].startswith("vipshop:refund:"))
    assert "261****8888" in orphan[4]
    assert "2611159087658888" not in orphan[4]
    assert "针织开衫" in orphan[4]
    assert "退款金额：¥129.00" in orphan[4]
    assert "退货截止日" not in orphan[4]

    # Refund-only Vipshop file also succeeds without raising empty
    rf_only = tmp_path / "vip_rf_only.json"
    rf_only.write_text(
        json.dumps(
            {
                "refunds": [
                    {
                        "order_id": "2611159087657777",
                        "refund_type": "整单退款",
                        "refund_amount": "320.00",
                        "returned_item": "羊毛大衣",
                        "refund_time": "2026-12-06 10:00:00",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rf_rows = c1.vipshop_sync(cs, str(rf_only))
    assert len(rf_rows) == 2
    assert "整单退款 1 笔" in rf_rows[0][4]


def test_xlsx_bounded_reads_zip_bomb_and_corrupt_deflate(tmp_path, monkeypatch):
    # 1. Deceptive/oversized uncompressed member caught by bounded zf.open().read(limit + 1)
    xlsx_path = _write_minimal_xlsx(
        tmp_path / "bomb.xlsx",
        [
            ["订单编号", "宝贝标题", "实付款", "下单时间"],
            ["1234567890", "A" * 4000, "10.00", "2026-12-01 10:00:00"],
        ],
    )
    # Patch MAX_XLSX_UNCOMPRESSED_BYTES below uncompressed sheet size while keeping file size under MAX_LOCAL_FILE_BYTES
    monkeypatch.setattr(c1, "MAX_XLSX_UNCOMPRESSED_BYTES", 256)
    with pytest.raises(cs.Failure, match="^size$"):
        c1.taobao_sync(cs, str(xlsx_path))
    monkeypatch.undo()

    # 2. Corrupted deflate payload inside valid ZIP structure raises Failure("format") instead of zlib.error/EOFError
    corrupt_xlsx = _write_minimal_xlsx(
        tmp_path / "corrupt_deflate.xlsx",
        [
            ["订单编号", "宝贝标题", "实付款", "下单时间"],
            ["1234567890", "测试商品" * 50, "10.00", "2026-12-01 10:00:00"],
        ],
    )
    raw = bytearray(corrupt_xlsx.read_bytes())
    # Corrupt compressed stream bytes inside the first local file entry while preserving central directory framing
    with zipfile.ZipFile(corrupt_xlsx, "r") as zf:
        info = zf.getinfo("xl/worksheets/sheet1.xml")
        hdr_off = info.header_offset
        # Local header is 30 bytes + filename len + extra len; flip bytes inside compressed data
        fname_len = int.from_bytes(raw[hdr_off + 26 : hdr_off + 28], "little")
        extra_len = int.from_bytes(raw[hdr_off + 28 : hdr_off + 30], "little")
        data_off = hdr_off + 30 + fname_len + extra_len
        for i in range(data_off, min(data_off + 16, len(raw))):
            raw[i] ^= 0xFF
    corrupt_xlsx.write_bytes(bytes(raw))
    with pytest.raises(cs.Failure, match="^format$"):
        c1.taobao_sync(cs, str(corrupt_xlsx))


@pytest.mark.parametrize(
    "cid,script_name,sample_name",
    [
        ("taobao", "一键导入淘宝订单(含Reflow引导).command", "sample-taobao.json"),
        ("jd-orders", "一键导入京东订单与保修.command", "sample-jd-orders.json"),
        ("pinduoduo", "一键导入拼多多订单.command", "sample-pinduoduo.json"),
        ("xianyu", "一键整理闲鱼本地记录.command", "sample-xianyu.json"),
        ("vipshop", "一键导入唯品会订单.command", "sample-vipshop.json"),
    ],
)
def test_kit_command_scripts_security_and_ux_regressions(cid, script_name, sample_name, tmp_path):
    script = KITS_ROOT / cid / script_name
    sample = KITS_ROOT / cid / sample_name

    # 1. Symlink at ~/Documents/Oddot-Imports MUST abort non-zero BEFORE mkdir/chmod
    home1 = tmp_path / f"home_root_sym_{cid}"
    (home1 / "Documents").mkdir(parents=True)
    decoy_dir = tmp_path / f"decoy_root_{cid}"
    decoy_dir.mkdir()
    (home1 / "Documents/Oddot-Imports").symlink_to(decoy_dir)
    env1 = {**os.environ, "HOME": str(home1)}
    r1 = subprocess.run([str(script), str(sample)], env=env1, capture_output=True, text=True)
    assert r1.returncode != 0
    assert not (decoy_dir / cid).exists()

    # 2. Symlink at ~/Documents/Oddot-Imports/<id> MUST abort non-zero BEFORE mkdir/chmod
    home2 = tmp_path / f"home_dest_sym_{cid}"
    (home2 / "Documents/Oddot-Imports").mkdir(parents=True)
    decoy_dest = tmp_path / f"decoy_dest_{cid}"
    decoy_dest.mkdir()
    (home2 / f"Documents/Oddot-Imports/{cid}").symlink_to(decoy_dest)
    env2 = {**os.environ, "HOME": str(home2)}
    r2 = subprocess.run([str(script), str(sample)], env=env2, capture_output=True, text=True)
    assert r2.returncode != 0
    assert list(decoy_dest.iterdir()) == []

    # 3. Terminal-escaped punctuation (\ , \(, \), \[, \]) unescapes cleanly + skips duplicate copy when re-staged
    home3 = tmp_path / f"home_ok_{cid}"
    home3.mkdir()
    env3 = {**os.environ, "HOME": str(home3)}
    tricky_dir = tmp_path / f"export ({cid}) [2026]"
    tricky_dir.mkdir()
    tricky_file = tricky_dir / "my orders (1) [final].json"
    tricky_file.write_text(sample.read_text(encoding="utf-8"), encoding="utf-8")
    escaped_arg = (
        str(tricky_file)
        .replace(" ", r"\ ")
        .replace("(", r"\(")
        .replace(")", r"\)")
        .replace("[", r"\[")
        .replace("]", r"\]")
    )
    r3 = subprocess.run([str(script), escaped_arg], env=env3, capture_output=True, text=True)
    assert r3.returncode == 0, f"Escaped path import failed: {r3.stderr}\n{r3.stdout}"
    dest_dir = home3 / f"Documents/Oddot-Imports/{cid}"
    staged_file = dest_dir / "my orders (1) [final].json"
    assert staged_file.is_file()

    # Re-staging the file already inside $DEST_DIR MUST NOT create a timestamped duplicate
    r_dup_file = subprocess.run([str(script), str(staged_file)], env=env3, capture_output=True, text=True)
    assert r_dup_file.returncode == 0
    assert sorted(p.name for p in dest_dir.iterdir()) == ["my orders (1) [final].json"]

    # Re-staging $DEST_DIR itself MUST NOT create timestamped duplicates
    r_dup_dir = subprocess.run([str(script), str(dest_dir)], env=env3, capture_output=True, text=True)
    assert r_dup_dir.returncode == 0
    assert sorted(p.name for p in dest_dir.iterdir()) == ["my orders (1) [final].json"]

    # 4. Directory with 0 supported files MUST return non-zero with friendly message
    empty_dir = tmp_path / f"empty_unsupported_{cid}"
    empty_dir.mkdir()
    (empty_dir / "ignore.bin").write_bytes(b"\x00\x01")
    r_empty = subprocess.run([str(script), str(empty_dir)], env=env3, capture_output=True, text=True)
    assert r_empty.returncode != 0
    assert "No supported files" in (r_empty.stderr + r_empty.stdout)

    # 5. Xianyu directory import MUST also match *.markdown files
    if cid == "xianyu":
        md_dir = tmp_path / "xianyu_markdown_dir"
        md_dir.mkdir()
        (md_dir / "notes.markdown").write_text("## 耳机\n价格：200元\n", encoding="utf-8")
        r_md = subprocess.run([str(script), str(md_dir)], env=env3, capture_output=True, text=True)
        assert r_md.returncode == 0, f"Xianyu .markdown dir import failed: {r_md.stderr}"
        assert (dest_dir / "notes.markdown").is_file()

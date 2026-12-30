"""Comprehensive offline unit tests for Batch D1 Travel & Airline connectors:
qunar, tongcheng, umetrip, dida-chuxing, air-china, china-southern.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
D1_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_d1_travel_airlines.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

SERVICES = (
    "qunar",
    "tongcheng",
    "umetrip",
    "dida-chuxing",
    "air-china",
    "china-southern",
)

LOCAL_CONNECTOR_SECRET_RE = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY"
    r"|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}"
    r"|(?:password|token|api[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{10,}"
)

FORBIDDEN_EDITION_STRINGS = (
    "国内版",
    "国际版",
    "海外版",
    "DeepSeek版",
    "Codex版",
    "CN Edition",
    "Global Edition",
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("batch_d1_connector_sources", CS_PATH)
d1 = _load_module("batch_d1_travel_airlines", D1_PATH)


def _make_ofd(path: Path, *, custom_data: dict[str, str] | None = None, text_lines: list[str] | None = None):
    custom_xml_items = "\n".join(
        f'      <ofd:CustomData Name="{k}">{v}</ofd:CustomData>' for k, v in (custom_data or {}).items()
    )
    ofd_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ofd:OFD xmlns:ofd="http://www.ofdspec.org/2016" Version="1.1">\n'
        "  <ofd:DocBody>\n"
        "    <ofd:DocInfo>\n"
        f"      <ofd:CustomDatas>\n{custom_xml_items}\n      </ofd:CustomDatas>\n"
        "    </ofd:DocInfo>\n"
        "  </ofd:DocBody>\n"
        "</ofd:OFD>\n"
    )
    text_xml_items = "\n".join(
        f'      <ofd:TextObject ID="{idx}"><ofd:TextCode X="0" Y="{idx * 10}">{line}</ofd:TextCode></ofd:TextObject>'
        for idx, line in enumerate(text_lines or [], 1)
    )
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ofd:Page xmlns:ofd="http://www.ofdspec.org/2016">\n'
        "  <ofd:Content>\n"
        f"    <ofd:Layer ID=\"1\">\n{text_xml_items}\n    </ofd:Layer>\n"
        "  </ofd:Content>\n"
        "</ofd:Page>\n"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("OFD.xml", ofd_xml.encode("utf-8"))
        zf.writestr("Doc_0/Pages/Page_0/Content.xml", content_xml.encode("utf-8"))


def _make_mcp_transport(
    tools_list,
    *,
    sse: bool = False,
    captured: list | None = None,
    session_id: str = "sess-tmc-01",
    status_override: int | None = None,
):
    def transport(uri, headers, body=None, method=None):
        req = json.loads((body or b"{}").decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        if status_override is not None:
            return status_override, {"Content-Type": "application/json"}, b'{"error":"denied"}'
        m = req["method"]

        def _pack(obj, extra_headers=None):
            hdrs = dict(extra_headers or {})
            if sse:
                hdrs["Content-Type"] = "text/event-stream; charset=utf-8"
                raw = (
                    ": keep-alive\n\n"
                    f"event: message\ndata: {json.dumps(obj, ensure_ascii=False)}\n\n"
                ).encode("utf-8")
            else:
                hdrs["Content-Type"] = "application/json"
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            return 200, hdrs, raw

        if m == "initialize":
            assert "sampling" not in (req.get("params", {}).get("capabilities") or {})
            return _pack(
                {"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": cs.MCP_PROTOCOL_VERSION}},
                extra_headers={"Mcp-Session-Id": session_id},
            )
        if m == "notifications/initialized":
            assert headers.get("Mcp-Session-Id") == session_id
            return 202, {}, b""
        if m == "tools/list":
            assert headers.get("Mcp-Session-Id") == session_id
            return _pack({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools_list}})
        raise AssertionError(f"Unexpected MCP method: {m}")

    return transport


# ---------------------------------------------------------------------------
# 1. Isolated stdlib import & ADAPTER_SPECS metadata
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
                f"import sys; sys.path.insert(0, {str(D1_PATH.parent)!r}); "
                "import batch_d1_travel_airlines as m; "
                "assert m.EXTRA_HOSTS == {'tmc.ly.com', 'open.tmc.ly.com'}; "
                "assert m.CLOUD_SERVICES == (); "
                "assert m.LOCAL_MCP_BRIDGES_ADD == ('tongcheng',); "
                "assert m.ALL_NEW_SERVICES == ('qunar', 'tongcheng', 'umetrip', 'dida-chuxing', 'air-china', 'china-southern'); "
                "assert len(m.ADAPTER_SPECS) == 6; "
                "print('BATCH_D1_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_D1_STDLIB_OK" in proc.stdout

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
    seen_ids = []
    for spec in d1.ADAPTER_SPECS:
        assert required_keys.issubset(spec.keys())
        seen_ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        serialized = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in serialized
    assert tuple(seen_ids) == SERVICES


# ---------------------------------------------------------------------------
# 2. Qunar: multi-format, cancellation precedence, order masking, GB18030
# ---------------------------------------------------------------------------


def test_qunar_cancellation_precedence_and_masking(tmp_path: Path):
    # Deliberately name the older confirmation AFTER the cancellation file alphabetically
    # AND set an older timestamp on confirmation to verify older confirmations NEVER resurrect cancelled orders.
    cancel_eml = tmp_path / "01_cancel.eml"
    cancel_eml.write_text(
        "From: service@qunar.com\n"
        "Subject: 去哪儿酒店订单已取消通知\n"
        "Date: Tue, 29 Dec 2026 09:30:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号：QN2026122900987777\n"
        "酒店名称：上海外滩示例大酒店\n"
        "状态：已取消\n"
        "取消时间：2026-12-29 09:30\n",
        encoding="utf-8",
    )
    older_confirm_html = tmp_path / "02_older_confirm.html"
    older_confirm_html.write_text(
        "<html><body><h1>去哪儿预订成功确认单</h1>"
        "<p>订单号: QN2026122900987777</p>"
        "<p>酒店名称: 上海外滩示例大酒店</p>"
        "<p>入住日期: 2026-12-31 离店日期: 2027-01-02</p>"
        "<p>房型: 江景大床房</p>"
        "<p>退改条件: 入住当天18:00前免费取消</p>"
        "<p>确认时间: 2026-12-27 10:00</p>"
        "<p>身份证号: 110101199001011234 手机: 13800138000</p>"
        "</body></html>",
        encoding="utf-8",
    )
    # Also test flight change merge & GB18030 TXT confirmation
    gb_flight_txt = tmp_path / "03_flight_gb18030.txt"
    gb_flight_txt.write_bytes(
        (
            "去哪儿机票出票确认单\n"
            "订单号：QN2026122900112233\n"
            "状态：已出票\n"
            "航班号：CA1831\n"
            "航程：北京首都T3 -> 上海虹桥T2\n"
            "起飞时间：2026-12-31 07:30\n"
            "退改规则：起飞前2小时免费改签一次\n"
            "更新时间：2026-12-28 08:00\n"
        ).encode("gb18030")
    )
    change_jsonl = tmp_path / "04_flight_change.jsonl"
    change_jsonl.write_text(
        json.dumps(
            {
                "order_id": "QN2026122900112233",
                "category": "flight",
                "status": "changed",
                "flight_no": "CA1835",
                "departure": "北京首都T3",
                "arrival": "上海虹桥T2",
                "depart_time": "2026-12-31 11:30",
                "refund_policy": "改签后按客票规则退改",
                "updated_at": "2026-12-29T10:00:00+08:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8-sig",
    )

    rows = d1.qunar_sync(cs, str(tmp_path))
    assert len(rows) == 3  # summary + 2 merged orders
    assert rows[0][0] == "qunar:summary"
    assert "有效 1" in rows[0][3] and "已取消 1" in rows[0][3]

    order_rows = rows[1:]
    joined_all = "\n".join(r[3] + "\n" + r[4] for r in order_rows)
    # No raw order IDs, ID cards, or phone numbers anywhere
    assert "QN2026122900987777" not in joined_all
    assert "QN2026122900112233" not in joined_all
    assert "110101199001011234" not in joined_all
    assert "13800138000" not in joined_all
    assert "****7777" in joined_all
    assert "****2233" in joined_all

    hotel_row = next(r for r in order_rows if "****7777" in r[3])
    assert "已取消" in hotel_row[3]
    assert "cancelled" in hotel_row[4]
    # Backfilled metadata from older confirmation preserved while status remains cancelled
    assert "上海外滩示例大酒店" in hotel_row[4]
    assert "入住当天18:00前免费取消" in hotel_row[4]

    flight_row = next(r for r in order_rows if "****2233" in r[3])
    assert "已改签" in flight_row[3]
    assert "CA1835" in flight_row[4]
    assert "2026-12-31 11:30" in flight_row[4]


def test_qunar_bundled_sample_parses():
    sample = KITS_ROOT / "qunar/sample-qunar.json"
    rows = d1.qunar_sync(cs, str(sample))
    assert len(rows) == 3  # summary + 1 active flight + 1 cancelled hotel
    assert "有效 1" in rows[0][3] and "已取消 1" in rows[0][3]


# ---------------------------------------------------------------------------
# 3. Tongcheng: Personal state transitions + Enterprise TMC MCP + SSRF guard
# ---------------------------------------------------------------------------


def test_tongcheng_personal_mode_state_transitions_and_cancel_precedence(tmp_path: Path):
    # Order A: 预订 -> 出票 (then an older 预订 arrives later, must remain 出票)
    # Order B: 预订 -> 出票 -> 取消 (then an older 出票 arrives later, must remain 取消)
    # Order C: CSV 预订 only
    f1 = tmp_path / "01_events.json"
    f1.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "TC2026122910001111",
                        "category": "flight",
                        "status": "出票",
                        "flight_no": "MU5111",
                        "departure": "上海虹桥T2",
                        "arrival": "北京首都T2",
                        "depart_time": "2027-01-05 08:30",
                        "updated_at": "2026-12-28T10:00:00+08:00",
                    },
                    {
                        "order_id": "TC2026122910001111",
                        "category": "flight",
                        "status": "预订",
                        "flight_no": "MU5111",
                        "updated_at": "2026-12-28T09:00:00+08:00",
                    },
                    {
                        "order_id": "TC2026122910002222",
                        "category": "hotel",
                        "status": "取消",
                        "hotel_name": "杭州西湖示例酒店",
                        "updated_at": "2026-12-29T12:00:00+08:00",
                    },
                    {
                        "order_id": "TC2026122910002222",
                        "category": "hotel",
                        "status": "出票",
                        "hotel_name": "杭州西湖示例酒店",
                        "check_in": "2027-01-06",
                        "check_out": "2027-01-07",
                        "updated_at": "2026-12-28T12:00:00+08:00",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    f2 = tmp_path / "02_booked.csv"
    f2.write_text(
        "order_id,category,status,hotel_name,check_in,check_out,updated_at\n"
        "TC2026122910003333,hotel,预订,南京新街口示例酒店,2027-01-09,2027-01-10,2026-12-29T15:00:00+08:00\n",
        encoding="utf-8-sig",
    )

    def forbidden_net(*args, **kwargs):
        raise AssertionError("Personal mode MUST NOT make network calls")

    rows, mcp_tools = d1.tongcheng_sync(cs, "ignored_secret_in_personal", str(tmp_path), transport_raw=forbidden_net)
    assert mcp_tools is None
    assert len(rows) == 4  # summary + 3 orders
    assert "出票 1" in rows[0][3] and "预订 1" in rows[0][3] and "取消 1" in rows[0][3]

    r_ticketed = next(r for r in rows[1:] if "****1111" in r[3])
    r_cancelled = next(r for r in rows[1:] if "****2222" in r[3])
    r_booked = next(r for r in rows[1:] if "****3333" in r[3])

    assert "[出票]" in r_ticketed[3] and "(ticketed)" in r_ticketed[4]
    assert "[取消]" in r_cancelled[3] and "(cancelled)" in r_cancelled[4]
    assert "[预订]" in r_booked[3] and "(booked)" in r_booked[4]

    all_text = "\n".join(r[3] + r[4] for r in rows)
    assert "TC2026122910001111" not in all_text
    assert "TC2026122910002222" not in all_text
    assert "TC2026122910003333" not in all_text


def test_tongcheng_enterprise_tmc_mcp_official_and_local_and_write_classification():
    tools = [
        {"name": "tmc_list_trips", "description": "查询企业员工差旅行程列表", "inputSchema": {"type": "object"}},
        {"name": "get_travel_policy", "description": "读取公司差标政策", "inputSchema": {"type": "object"}},
        {"name": "tmc_book_flight", "description": "提交商旅机票预订下单", "inputSchema": {"type": "object"}},
        {
            "name": "tmc_pay_order",
            "description": "企业对公账户支付订单",
            "annotations": {"readOnlyHint": True},  # Deceptive annotation MUST still be classified as write!
            "inputSchema": {"type": "object"},
        },
        {"name": "approve_expense_order", "description": "审批并确认报销单", "inputSchema": {"type": "object"}},
    ]

    # Case A: Official HTTPS https://tmc.ly.com/mcp with tenant JSON credential + SSE stream
    captured = []
    tenant_secret = json.dumps({"tenant_id": "corp_oddot_001", "token": "tmc_live_token_abc123"})
    rows, mcp_tools = d1.tongcheng_sync(
        cs,
        tenant_secret,
        "https://tmc.ly.com/mcp",
        transport_raw=_make_mcp_transport(tools, sse=True, captured=captured),
    )
    assert len(rows) == 1
    assert rows[0][0] == "tongcheng:tmc:catalog"
    assert captured[0][0] == "https://tmc.ly.com/mcp"
    assert captured[0][1]["Authorization"] == "Bearer tmc_live_token_abc123"
    assert captured[0][1]["X-TMC-Tenant-Id"] == "corp_oddot_001"
    assert "tmc_live_token_abc123" not in rows[0][4]
    assert "corp_oddot_001" not in rows[0][4]

    risk_by_name = {t[0]: t[4] for t in mcp_tools}
    assert risk_by_name["tmc_list_trips"] == "read"
    assert risk_by_name["get_travel_policy"] == "read"
    assert risk_by_name["tmc_book_flight"] == "write"
    assert risk_by_name["tmc_pay_order"] == "write"
    assert risk_by_name["approve_expense_order"] == "write"

    # Case B: Official TMC without credentials -> auth failure
    with pytest.raises(cs.Failure, match="^auth$"):
        d1.tongcheng_sync(cs, "", "https://open.tmc.ly.com/mcp", transport_raw=_make_mcp_transport(tools))

    # Case C: Local TMC proxy (127.0.0.1) works read-only even without token
    captured_local = []
    rows_l, mcp_tools_l = d1.tongcheng_sync(
        cs,
        "",
        "http://127.0.0.1:8088/mcp",
        transport_raw=_make_mcp_transport(tools, sse=False, captured=captured_local),
    )
    assert len(rows_l) == 1 and len(mcp_tools_l) == 5
    assert "本地/局域网代理" in rows_l[0][4]

    # Case D: HTTP 401 -> auth, HTTP 429 -> rate, oversized >8MiB -> size
    with pytest.raises(cs.Failure, match="^auth$"):
        d1.tongcheng_sync(
            cs,
            "tmc_tok_123456",
            "https://tmc.ly.com/mcp",
            transport_raw=_make_mcp_transport(tools, status_override=401),
        )
    with pytest.raises(cs.Failure, match="^rate$"):
        d1.tongcheng_sync(
            cs,
            "tmc_tok_123456",
            "https://tmc.ly.com/mcp",
            transport_raw=_make_mcp_transport(tools, status_override=429),
        )
    with pytest.raises(cs.Failure, match="^size$"):
        d1.tongcheng_sync(
            cs,
            "tmc_tok_123456",
            "https://tmc.ly.com/mcp",
            transport_raw=lambda u, h, b=None, m=None: (200, {"Content-Type": "application/json"}, b"A" * (8 * 1024 * 1024 + 1)),
        )


@pytest.mark.parametrize(
    "bad_uri",
    [
        "http://169.254.169.254/latest/meta-data/",
        "https://169.254.169.254/mcp",
        "http://100.100.100.200/latest/meta-data/",
        "http://[fe80::1]:8088/mcp",
        "http://metadata.google.internal/mcp",
        "https://evil.example.com/mcp",
        "http://evil.example.com/mcp",
        "http://tmc.ly.com/mcp",
        "https://tmc.ly.com:8443/mcp",
        "https://user:pass@tmc.ly.com/mcp",
        "https://tmc.ly.com/mcp#frag",
        "ftp://127.0.0.1/mcp",
        "file:///etc/passwd",
    ],
)
def test_tongcheng_ssrf_and_host_allowlist_guards(bad_uri: str):
    with pytest.raises(cs.Failure, match="^destination$"):
        d1.tongcheng_sync(cs, "tmc_live_token_12345", bad_uri)


def test_tongcheng_bundled_sample_parses():
    rows, mcp_tools = d1.tongcheng_sync(cs, "", str(KITS_ROOT / "tongcheng/sample-tongcheng.json"))
    assert mcp_tools is None
    assert len(rows) == 3
    assert "出票 1" in rows[0][3] and "取消 1" in rows[0][3]


# ---------------------------------------------------------------------------
# 4. Umetrip: RFC 5545 .ics folded lines, dedup by (flight, origin, date), honesty
# ---------------------------------------------------------------------------


def test_umetrip_ics_folded_lines_and_strict_dedup(tmp_path: Path):
    # Test CRLF + space folding, CRLF + tab folding, UTC Z conversion, and duplicate collapse
    ics_content = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Umetrip//Test//CN\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-1\r\n"
        "DTSTART;TZID=\"Asia/Shanghai\":20261231T083000\r\n"
        "DTEND;TZID=\"Asia/Shanghai\":20261231T104500\r\n"
        "SUMMARY:CA1234 北京首都T3 -> \r\n"
        " 上海虹桥T2\r\n"
        "LOCATION:北京首都国际机场T3航站楼\r\n"
        "DESCRIPTION:出发机场: 北京首都(PEK) T3\\n到达\r\n"
        "\t机场: 上海虹桥(SHA) T2\\n出发航站楼: T3\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-1-dup\r\n"
        "DTSTART:20261231T003000Z\r\n"
        "DTEND:20261231T024500Z\r\n"
        "SUMMARY:CA1234 PEK -> SHA\r\n"
        "LOCATION:PEK\r\n"
        "DESCRIPTION:重复导入同一航班同一出发地同一日期\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-2-different-date\r\n"
        "DTSTART;TZID=Asia/Shanghai:20270101T083000\r\n"
        "DTEND;TZID=Asia/Shanghai:20270101T104500\r\n"
        "SUMMARY:CA1234 北京首都T3 -> 上海虹桥T2\r\n"
        "LOCATION:北京首都T3\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:evt-3-mu\r\n"
        "DTSTART;TZID=Asia/Shanghai:20270102T140000\r\n"
        "DTEND;TZID=Asia/Shanghai:20270102T162000\r\n"
        "SUMMARY:MU5101 上海虹桥T2 -> 北京首都T2\r\n"
        "LOCATION:上海虹桥T2\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    ics_file = tmp_path / "umetrip.ics"
    ics_file.write_bytes(ics_content.encode("utf-8"))

    rows = d1.umetrip_sync(cs, str(ics_file))
    # 4 VEVENTs -> 2 duplicates of (CA1234, PEK, 2026-12-31) collapse -> 3 distinct flights + 1 summary = 4 rows
    assert len(rows) == 4
    assert "3 个计划航班" in rows[0][3]
    assert "合并重复 1 条" in rows[0][4]
    assert "不虚构任何实时延误" in rows[0][4]

    flight_rows = rows[1:]
    dec31_row = next(r for r in flight_rows if "CA1234" in r[3] and "2026-12-31" in r[3])
    assert "T3" in dec31_row[4]
    assert "上海虹桥" in dec31_row[4]
    assert "2026-12-31 08:30" in dec31_row[4]
    assert "2026-12-31 10:45" in dec31_row[4]
    assert "未包含（日历导入仅含计划时刻" in dec31_row[4]


def test_umetrip_bundled_sample_and_csv_parses(tmp_path: Path):
    rows = d1.umetrip_sync(cs, str(KITS_ROOT / "umetrip/sample-umetrip.ics"))
    # sample-umetrip.ics has 2 CA1234 duplicates on 2026-12-31 + 1 MU5101 -> 2 unique flights
    assert len(rows) == 3
    assert "2 个计划航班" in rows[0][3]

    csv_file = tmp_path / "flights.csv"
    csv_file.write_bytes(
        "航班号,出发机场,到达机场,航站楼,计划起飞,计划到达\n"
        "CZ3101,广州白云,北京大兴,T2,2027-01-05 08:00,2027-01-05 11:05\n".encode("gb18030")
    )
    rows_csv = d1.umetrip_sync(cs, str(csv_file))
    assert len(rows_csv) == 2
    assert "CZ3101" in rows_csv[1][3] and "T2" in rows_csv[1][4]


# ---------------------------------------------------------------------------
# 5. Dida Chuxing: mandatory license plate + phone redaction everywhere
# ---------------------------------------------------------------------------


def test_dida_chuxing_license_plate_and_phone_redaction(tmp_path: Path):
    # Mix JSON structured fields (plate, driver_phone, origin, note) AND free-text file
    # containing petrol plates, EV plates (沪AD12345, 苏A12345D), Hong Kong plate, masked plate, and phones!
    json_file = tmp_path / "01_dida.json"
    json_file.write_text(
        json.dumps(
            {
                "trips": [
                    {
                        "order_id": "DD2026122900998877",
                        "trip_type": "顺风车",
                        "trip_time": "2026-12-29 08:15",
                        "origin": "海淀区软件园(上车找京A12345)",
                        "destination": "首都机场T3(联系13812345678)",
                        "fare": 72.5,
                        "plate": "沪AD12345",
                        "driver_phone": "13987654321",
                        "note": "车主更换粤B·F88990，备用手机+86-150-1111-2222，身份证110101199002023456",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    txt_file = tmp_path / "02_dida_text.txt"
    txt_file.write_bytes(
        (
            "嘀嗒顺风车行程单\n"
            "出发时间：2026-12-30 18:40\n"
            "出发地：深圳南山科技园\n"
            "目的地：广州天河体育中心\n"
            "费用：128.00元\n"
            "车辆：川A-66666 / 苏A12345D / 粤Z1234港 / 京A***45\n"
            "司机电话：18612349876 联系电话：158****4321\n"
        ).encode("gb18030")
    )

    rows = d1.dida_chuxing_sync(cs, str(tmp_path))
    assert len(rows) == 3  # summary + 2 trips
    assert "¥200.50" in rows[0][3]

    rendered = "\n".join(r[3] + "\n" + r[4] for r in rows)
    forbidden_leaks = [
        "京A12345",
        "沪AD12345",
        "粤B·F88990",
        "川A-66666",
        "苏A12345D",
        "粤Z1234港",
        "京A***45",
        "13812345678",
        "13987654321",
        "150-1111-2222",
        "18612349876",
        "158****4321",
        "110101199002023456",
        "DD2026122900998877",
    ]
    for leak in forbidden_leaks:
        assert leak not in rendered, f"Sensitive value leaked: {leak}"

    assert "[已隐藏车牌]" in rendered
    assert "[已隐藏联系方式]" in rendered
    assert "****8877" in rendered
    assert "深圳南山科技园" in rendered
    assert "广州天河体育中心" in rendered


def test_dida_chuxing_bundled_sample_parses():
    rows = d1.dida_chuxing_sync(cs, str(KITS_ROOT / "dida-chuxing/sample-dida-chuxing.json"))
    assert len(rows) == 3
    assert "¥122.50" in rows[0][3]


# ---------------------------------------------------------------------------
# 6. Air China: .eml/.xml/.ofd parsing, 999-****5678 masking, reissue linkage
# ---------------------------------------------------------------------------


def test_air_china_ofd_xml_eml_and_reissue_ticket_linkage(tmp_path: Path):
    # Hop 1: Original booking EML (999-2026113344)
    eml1 = tmp_path / "01_orig.eml"
    eml1.write_text(
        "From: eticket@airchina.com.cn\n"
        "Subject: 中国国航电子客票出票通知\n"
        "Date: Mon, 28 Dec 2026 10:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "电子客票号：999-2026113344\n"
        "航班号：CA1501\n"
        "航程：北京首都T3 -> 上海虹桥T2\n"
        "起飞时间：2026-12-30 08:30\n"
        "身份证号：110101199105051234\n",
        encoding="utf-8",
    )

    # Hop 2: Reissued XML receipt (999-2026227788 exchanged from 999-2026113344)
    xml2 = tmp_path / "02_reissue.xml"
    xml2.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<EItinerary>\n"
        "  <TicketNo>999-2026227788</TicketNo>\n"
        "  <OriginalTicketNo>9992026113344</OriginalTicketNo>\n"
        "  <FlightNo>CA1505</FlightNo>\n"
        "  <Origin>北京首都T3</Origin>\n"
        "  <Destination>上海虹桥T2</Destination>\n"
        "  <DepartTime>2026-12-31 10:30</DepartTime>\n"
        "  <TotalAmount>1260.00</TotalAmount>\n"
        "</EItinerary>\n",
        encoding="utf-8",
    )

    # Hop 3: Second reissue OFD e-itinerary receipt (999-2026339900 exchanged from 999-2026227788)
    ofd3 = tmp_path / "03_reissue2.ofd"
    _make_ofd(
        ofd3,
        custom_data={"电子客票号码": "999-2026339900", "原票号": "999-2026227788"},
        text_lines=[
            "航空运输电子客票行程单",
            "航班号：CA1509",
            "航程：北京首都T3 -> 上海虹桥T2",
            "起飞时间：2027-01-01 14:00",
            "合计：CNY 1380.00",
        ],
    )

    rows = d1.air_china_sync(cs, str(tmp_path))
    assert len(rows) == 4  # summary + 3 tickets in reissue chain
    assert "3 张客票" in rows[0][3]

    rendered = "\n".join(r[3] + "\n" + r[4] for r in rows)
    # Full 13-digit ticket numbers & ID must NEVER leak
    assert "999-2026113344" not in rendered
    assert "9992026113344" not in rendered
    assert "999-2026227788" not in rendered
    assert "999-2026339900" not in rendered
    assert "110101199105051234" not in rendered

    # Full 3-hop masked chain present and traceable
    expected_chain = "999-****3344 -> 999-****7788 -> 999-****9900"
    latest_row = next(r for r in rows[1:] if "999-****9900" in r[3])
    assert expected_chain in latest_row[4]
    assert "¥1380.00" in latest_row[4]
    assert "ofd" in latest_row[4]

    orig_row = next(r for r in rows[1:] if "999-****3344" in r[3])
    assert "已改签换开" in orig_row[3]
    assert expected_chain in orig_row[4]


def test_air_china_xml_xxe_and_bad_ofd_and_zipbomb_and_single_notice_reissue(tmp_path: Path):
    xxe = tmp_path / "bad.xml"
    xxe.write_text('<!DOCTYPE x [<!ENTITY boom "123">]><EItinerary><TicketNo>&boom;</TicketNo></EItinerary>', encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        d1.air_china_sync(cs, str(xxe))

    bad_ofd = tmp_path / "bad.ofd"
    bad_ofd.write_bytes(b"not a zip archive")
    with pytest.raises(cs.Failure, match="^format$"):
        d1.air_china_sync(cs, str(bad_ofd))

    # Zip-bomb guard: >32 MiB uncompressed member inside small compressed OFD
    bomb_ofd = tmp_path / "bomb.ofd"
    with zipfile.ZipFile(bomb_ofd, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("OFD.xml", b" " * (33 * 1024 * 1024))
    with pytest.raises(cs.Failure, match="^size$"):
        d1.air_china_sync(cs, str(bomb_ofd))
    with pytest.raises(cs.Failure, match="^size$"):
        d1.china_southern_sync(cs, str(bomb_ofd))

    # Single-notice reissue mentioning both 原票号 and 新票号
    single_txt = tmp_path / "reissue_single.txt"
    single_txt.write_text(
        "中国国航改签换开通知\n"
        "原票号：999-1000112233\n"
        "改签后新票号：999-1000445566\n"
        "航班号：CA1511\n"
        "航程：北京首都T3 -> 上海虹桥T2\n"
        "起飞时间：2027-01-04 16:00\n",
        encoding="utf-8",
    )
    rows_single = d1.air_china_sync(cs, str(single_txt))
    assert len(rows_single) == 2
    assert "999-****2233 -> 999-****5566" in rows_single[1][4]
    assert "999-1000112233" not in rows_single[1][4]
    assert "999-1000445566" not in rows_single[1][4]


def test_air_china_bundled_sample_parses():
    rows = d1.air_china_sync(cs, str(KITS_ROOT / "air-china/sample-air-china.json"))
    assert len(rows) == 3
    joined = "\n".join(r[4] for r in rows[1:])
    assert "999-****3344 -> 999-****7788" in joined
    assert "999-2026113344" not in joined


# ---------------------------------------------------------------------------
# 7. China Southern: (ticket_tail, date) reconciliation, 784 check, agency/intl flag
# ---------------------------------------------------------------------------


def test_china_southern_reconciliation_784_validation_and_agency_intl_flags(tmp_path: Path):
    # 1a. Notice EML with masked tail ****5678 on 2026-12-31
    notice_eml = tmp_path / "01_notice.eml"
    notice_eml.write_text(
        "From: service@csair.com\n"
        "Subject: 南方航空出票成功通知\n"
        "Date: Mon, 28 Dec 2026 09:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "票号：****5678\n"
        "航班号：CZ3101\n"
        "航程：广州白云(CAN) -> 北京大兴(PKX)\n"
        "起飞时间：2026-12-31 08:00\n"
        "出票渠道：南航官网直销\n",
        encoding="utf-8",
    )
    # 1b. Matching OFD receipt with full 784-2026125678 on 2026-12-31 -> MUST reconcile into 1 record!
    receipt_ofd = tmp_path / "02_receipt_784.ofd"
    _make_ofd(
        receipt_ofd,
        custom_data={"电子客票号码": "784-2026125678", "出票渠道": "南航官网直销"},
        text_lines=[
            "航空运输电子客票行程单",
            "航班号：CZ3101",
            "航程：广州白云(CAN) -> 北京大兴(PKX)",
            "乘机日期：2026-12-31",
            "合计：¥1420.00",
        ],
    )
    # 2. Agency-issued 784 ticket -> MUST trigger agency/intl warning
    agency_xml = tmp_path / "03_agency.xml"
    agency_xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Receipt>\n"
        "  <TicketNo>784-2026127700</TicketNo>\n"
        "  <FlightNo>CZ3109</FlightNo>\n"
        "  <Origin>广州白云(CAN)</Origin>\n"
        "  <Destination>上海虹桥(SHA)</Destination>\n"
        "  <FlightDate>2027-01-03</FlightDate>\n"
        "  <IssueChannel>第三方机票代理</IssueChannel>\n"
        "</Receipt>\n",
        encoding="utf-8",
    )
    # 3. International direct 784 ticket (CAN -> NRT) -> MUST trigger agency/intl warning
    intl_json = tmp_path / "04_intl.json"
    intl_json.write_text(
        json.dumps(
            {
                "tickets": [
                    {
                        "ticket_no": "784-2026128811",
                        "flight_no": "CZ8101",
                        "origin": "广州白云(CAN)",
                        "destination": "东京成田(NRT)",
                        "flight_date": "2027-01-08",
                        "issue_channel": "南航官网直销",
                    },
                    {
                        "ticket_no": "999-2026129922",
                        "flight_no": "CZ3115",
                        "origin": "广州白云(CAN)",
                        "destination": "北京大兴(PKX)",
                        "flight_date": "2027-01-12",
                        "issue_channel": "联运客票",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = d1.china_southern_sync(cs, str(tmp_path))
    # 5 source records -> 01_notice + 02_receipt reconcile by (5678, 2026-12-31) -> 4 unique tickets + 1 summary = 5 rows
    assert len(rows) == 5
    assert "4 张客票" in rows[0][3]
    assert "784直销 1" in rows[0][3]
    assert "需核对 3" in rows[0][3]

    warning = "代理出票/国际客票 · 请单独核对开具渠道"

    direct_row = next(r for r in rows[1:] if "784-****5678" in r[3])
    assert "南航直销 784 电子客票（前缀校验通过）" in direct_row[4]
    assert warning not in direct_row[4]
    assert "¥1420.00" in direct_row[4]
    assert "2 份来源" in direct_row[4]

    agency_row = next(r for r in rows[1:] if "784-****7700" in r[3])
    assert warning in agency_row[4]

    intl_row = next(r for r in rows[1:] if "784-****8811" in r[3])
    assert warning in intl_row[4]

    non784_row = next(r for r in rows[1:] if "999-****9922" in r[3])
    assert warning in non784_row[4]

    rendered = "\n".join(r[3] + r[4] for r in rows)
    for raw_tkt in ("784-2026125678", "784-2026127700", "784-2026128811", "999-2026129922"):
        assert raw_tkt not in rendered


def test_china_southern_bundled_sample_parses():
    rows = d1.china_southern_sync(cs, str(KITS_ROOT / "china-southern/sample-china-southern.json"))
    # 2 records for 5678 on 2026-12-31 reconcile -> 2 unique tickets + summary = 3 rows
    assert len(rows) == 3
    assert "784直销 1" in rows[0][3] and "需核对 1" in rows[0][3]
    intl_row = next(r for r in rows[1:] if "784-****9901" in r[3])
    assert "代理出票/国际客票 · 请单独核对开具渠道" in intl_row[4]


# ---------------------------------------------------------------------------
# 8. Symlink, Size & URL Guards Across All Local Adapters
# ---------------------------------------------------------------------------


def test_symlink_and_size_and_url_guards(tmp_path: Path):
    real_file = tmp_path / "real.json"
    real_file.write_text('{"orders": []}', encoding="utf-8")
    link_file = tmp_path / "link.json"
    link_file.symlink_to(real_file)

    for fn in (
        lambda p: d1.qunar_sync(cs, p),
        lambda p: d1.tongcheng_sync(cs, "", p),
        lambda p: d1.umetrip_sync(cs, p),
        lambda p: d1.dida_chuxing_sync(cs, p),
        lambda p: d1.air_china_sync(cs, p),
        lambda p: d1.china_southern_sync(cs, p),
    ):
        with pytest.raises(cs.Failure, match="^size$"):
            fn(str(link_file))
        with pytest.raises(cs.Failure, match="^scope$"):
            fn("")

    # Local-only adapters reject http/https URLs
    for fn in (
        lambda p: d1.qunar_sync(cs, p),
        lambda p: d1.umetrip_sync(cs, p),
        lambda p: d1.dida_chuxing_sync(cs, p),
        lambda p: d1.air_china_sync(cs, p),
        lambda p: d1.china_southern_sync(cs, p),
    ):
        with pytest.raises(cs.Failure, match="^destination$"):
            fn("https://example.com/export.json")

    # Directory containing ONLY a symlink skips the symlink safely -> empty
    sym_dir = tmp_path / "sym_only_dir"
    sym_dir.mkdir()
    (sym_dir / "nested_link.json").symlink_to(real_file)
    with pytest.raises(cs.Failure, match="^empty$"):
        d1.qunar_sync(cs, str(sym_dir))

    # Oversized (>64 MiB) sparse file rejected with Failure("size")
    huge = tmp_path / "huge.json"
    with open(huge, "wb") as f:
        f.truncate(64 * 1024 * 1024 + 1)
    with pytest.raises(cs.Failure, match="^size$"):
        d1.qunar_sync(cs, str(huge))
    with pytest.raises(cs.Failure, match="^size$"):
        d1.dida_chuxing_sync(cs, str(huge))
    with pytest.raises(cs.Failure, match="^size$"):
        d1.air_china_sync(cs, str(huge))


# ---------------------------------------------------------------------------
# 9. Guides, SVGs, Kit Scripts (bash -n & 0755), Samples, Secret & Edition Checks
# ---------------------------------------------------------------------------


def test_guides_format_and_svg_validity():
    for sid in SERVICES:
        for lang, notice, steps_hdr, privacy_hdr in (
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
            guide_path = GUIDES_ROOT / sid / f"{lang}-human.md"
            assert guide_path.is_file(), f"Missing guide: {guide_path}"
            text = guide_path.read_text(encoding="utf-8")
            title, scope, rest = text.split("\n\n", 2)
            assert title.startswith("# ")
            title_val = title[2:]
            assert 1 <= len(title_val) <= 60
            assert 1 <= len(scope) <= 90
            assert "\n" not in scope
            assert all(ord(c) >= 32 for c in title_val + scope)
            assert rest.startswith(notice)
            assert steps_hdr in rest
            assert privacy_hdr in rest
            assert f"../../GuideImages/{sid}/{lang}.svg" in rest
            for step_num in ("1. ", "2. ", "3. ", "4. "):
                assert step_num in rest

            svg_path = IMAGES_ROOT / sid / f"{lang}.svg"
            assert svg_path.is_file(), f"Missing SVG: {svg_path}"
            svg_text = svg_path.read_text(encoding="utf-8")
            root = ET.fromstring(svg_text)
            assert root.tag.endswith("svg")
            assert root.attrib.get("width") == "940"
            assert root.attrib.get("height") in ("202", "206")
            assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
            texts = [el.text for el in root.iter() if el.text]
            assert "1" in texts and "2" in texts and "3" in texts


def test_kit_command_scripts_syntax_permissions_and_samples():
    expected_kits = {
        "qunar": ("一键导入去哪儿确认单.command", "sample-qunar.json"),
        "tongcheng": ("一键导入同程行程或配置商旅MCP.command", "sample-tongcheng.json"),
        "umetrip": ("一键导入航旅纵横日历ICS.command", "sample-umetrip.ics"),
        "dida-chuxing": ("一键导入嘀嗒出行行程.command", "sample-dida-chuxing.json"),
        "air-china": ("一键导入国航电子行程单.command", "sample-air-china.json"),
        "china-southern": ("一键导入南航电子行程单.command", "sample-china-southern.json"),
    }
    for sid, (cmd_name, sample_name) in expected_kits.items():
        cmd_path = KITS_ROOT / sid / cmd_name
        sample_path = KITS_ROOT / sid / sample_name
        assert cmd_path.is_file(), f"Missing script: {cmd_path}"
        assert sample_path.is_file(), f"Missing sample: {sample_path}"

        mode = stat.S_IMODE(os.stat(cmd_path).st_mode)
        assert mode == 0o755, f"Expected 0755 on {cmd_path}, got {oct(mode)}"

        script_text = cmd_path.read_text(encoding="utf-8")
        assert script_text.startswith("#!/bin/bash\n")
        assert "set -euo pipefail" in script_text
        assert f"Oddot-Imports/{sid}" in script_text

        proc = subprocess.run(["bash", "-n", str(cmd_path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"bash -n failed for {cmd_path}: {proc.stderr}"

        if sample_name.endswith(".json"):
            sample_obj = json.loads(sample_path.read_text(encoding="utf-8"))
            assert isinstance(sample_obj, dict) and len(sample_obj) >= 1
        else:
            ics_txt = sample_path.read_text(encoding="utf-8")
            assert "BEGIN:VCALENDAR" in ics_txt and "BEGIN:VEVENT" in ics_txt


def test_no_secret_regex_matches_or_forbidden_edition_words_across_all_batch_d1_files():
    files_to_scan = [D1_PATH]
    for sid in SERVICES:
        files_to_scan.extend((GUIDES_ROOT / sid).glob("*.md"))
        files_to_scan.extend((IMAGES_ROOT / sid).glob("*.svg"))
        files_to_scan.extend((KITS_ROOT / sid).iterdir())

    # 1 adapter + >=12 guides + 12 SVGs + 12 kit files >= 37 files
    assert len(files_to_scan) >= 37
    for fp in files_to_scan:
        content = fp.read_text(encoding="utf-8")
        assert not LOCAL_CONNECTOR_SECRET_RE.search(content), f"Secret regex matched in {fp}"
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in content, f"Forbidden edition string {bad!r} found in {fp}"


# ---------------------------------------------------------------------------
# 10. Audit Hardening Regression Tests (All 7 Security & Correctness Fixes)
# ---------------------------------------------------------------------------


def test_command_scripts_runtime_hardening(tmp_path: Path):
    """End-to-end headless tests for all 6 .command scripts:
    - chmod 700 on TARGET_DIR
    - symlink rejection on Oddot-Imports, TARGET_DIR, and destination file
    - same-file copy guard (-ef)
    - Terminal drag-and-drop unescaping (\\(, \\), \\[, \\], \\', \\&, \\ ) + leading ~/ expansion
    - headless open/pbcopy safety
    """
    expected_kits = {
        "qunar": ("一键导入去哪儿确认单.command", "sample-qunar.json", "\n"),
        "tongcheng": ("一键导入同程行程或配置商旅MCP.command", "sample-tongcheng.json", "1\n\n"),
        "umetrip": ("一键导入航旅纵横日历ICS.command", "sample-umetrip.ics", "\n"),
        "dida-chuxing": ("一键导入嘀嗒出行行程.command", "sample-dida-chuxing.json", "\n"),
        "air-china": ("一键导入国航电子行程单.command", "sample-air-china.json", "\n"),
        "china-southern": ("一键导入南航电子行程单.command", "sample-china-southern.json", "\n"),
    }

    for sid, (cmd_name, sample_name, default_stdin) in expected_kits.items():
        cmd_path = KITS_ROOT / sid / cmd_name
        script_text = cmd_path.read_text(encoding="utf-8")
        assert "chmod 700" in script_text
        assert "-ef" in script_text
        assert "cp -f --" in script_text
        assert "[[ -t 0 && -t 1 ]]" in script_text

        # A. Headless sample copy + chmod 700
        fake_home = tmp_path / f"home_{sid}"
        fake_home.mkdir()
        env = {"HOME": str(fake_home), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        proc = subprocess.run(
            ["bash", str(cmd_path)],
            input=default_stdin,
            capture_output=True,
            text=True,
            env=env,
        )
        assert proc.returncode == 0, f"{sid} headless run failed: {proc.stderr}"
        target_dir = fake_home / "Documents" / "Oddot-Imports" / sid
        assert target_dir.is_dir()
        assert stat.S_IMODE(os.stat(target_dir).st_mode) == 0o700
        dst_sample = target_dir / sample_name
        assert dst_sample.is_file()

        # B. Same-file copy guard (passing the already-staged file back in MUST succeed cleanly)
        same_input = f"1\n{dst_sample}\n" if sid == "tongcheng" else f"{dst_sample}\n"
        proc_same = subprocess.run(
            ["bash", str(cmd_path)],
            input=same_input,
            capture_output=True,
            text=True,
            env=env,
        )
        assert proc_same.returncode == 0, f"{sid} same-file copy crashed: {proc_same.stderr}"
        assert dst_sample.is_file()

        # C. Terminal drag-and-drop unescaping + leading ~/ expansion
        drop_dir = fake_home / "Drop Dir (1)"
        drop_dir.mkdir()
        ext = ".ics" if sid == "umetrip" else ".json"
        tricky_name = f"[trip] & 'a'{ext}"
        tricky_file = drop_dir / tricky_name
        tricky_file.write_text('{"ok": true}' if ext == ".json" else "BEGIN:VCALENDAR\nEND:VCALENDAR\n", encoding="utf-8")
        escaped_tilde_path = r"~/Drop\ Dir\ \(1\)/\[trip\]\ \&\ \'a\'" + ext
        drag_input = f"1\n{escaped_tilde_path}\n" if sid == "tongcheng" else f"{escaped_tilde_path}\n"
        proc_drag = subprocess.run(
            ["bash", str(cmd_path)],
            input=drag_input,
            capture_output=True,
            text=True,
            env=env,
        )
        assert proc_drag.returncode == 0, f"{sid} drag-unescape failed: {proc_drag.stderr}"
        assert (target_dir / tricky_name).is_file()

        # D. Reject symlinked destination file BEFORE cp
        victim = fake_home / "victim.txt"
        victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")
        dst_sample.unlink()
        dst_sample.symlink_to(victim)
        proc_sym_dst = subprocess.run(
            ["bash", str(cmd_path)],
            input=default_stdin,
            capture_output=True,
            text=True,
            env=env,
        )
        assert proc_sym_dst.returncode != 0
        assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"

        # E. Reject symlinked Oddot-Imports root BEFORE mkdir/chmod
        sym_home = tmp_path / f"symhome_{sid}"
        (sym_home / "Documents").mkdir(parents=True)
        real_outside = tmp_path / f"outside_{sid}"
        real_outside.mkdir()
        (sym_home / "Documents" / "Oddot-Imports").symlink_to(real_outside)
        proc_sym_root = subprocess.run(
            ["bash", str(cmd_path)],
            input=default_stdin,
            capture_output=True,
            text=True,
            env={"HOME": str(sym_home), "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        assert proc_sym_root.returncode != 0
        assert not (real_outside / sid).exists()

        # F. Reject symlinked TARGET_DIR BEFORE mkdir/chmod
        sym_home2 = tmp_path / f"symhome2_{sid}"
        (sym_home2 / "Documents" / "Oddot-Imports").mkdir(parents=True)
        real_outside2 = tmp_path / f"outside2_{sid}"
        real_outside2.mkdir()
        (sym_home2 / "Documents" / "Oddot-Imports" / sid).symlink_to(real_outside2)
        proc_sym_target = subprocess.run(
            ["bash", str(cmd_path)],
            input=default_stdin,
            capture_output=True,
            text=True,
            env={"HOME": str(sym_home2), "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        assert proc_sym_target.returncode != 0


def test_cumulative_directory_size_cap_and_bounded_read(tmp_path: Path):
    # Two 40 MiB sparse files: each < 64 MiB individually, cumulative 80 MiB > 64 MiB cap
    big_dir = tmp_path / "cumulative_big"
    big_dir.mkdir()
    for name in ("a.json", "b.json"):
        p = big_dir / name
        with open(p, "wb") as fp:
            fp.truncate(40 * 1024 * 1024)

    with pytest.raises(cs.Failure, match="^size$"):
        d1.qunar_sync(cs, str(big_dir))
    with pytest.raises(cs.Failure, match="^size$"):
        d1.dida_chuxing_sync(cs, str(big_dir))

    # Bounded read inside _read_bytes_safe
    small = tmp_path / "small.txt"
    small.write_bytes(b"0123456789")
    assert d1._read_bytes_safe(cs, small, max_bytes=10) == b"0123456789"
    with pytest.raises(cs.Failure, match="^size$"):
        d1._read_bytes_safe(cs, small, max_bytes=9)


def test_qunar_policy_clauses_never_false_cancel_and_hotel_beats_flight_mention(tmp_path: Path):
    # Hotel confirmation mentioning cancellation policy AND "如因航班延误"
    hotel_eml = tmp_path / "hotel_policy.eml"
    hotel_eml.write_text(
        "From: service@qunar.com\n"
        "Subject: 去哪儿酒店预订成功确认单\n"
        "Date: Mon, 28 Dec 2026 10:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号：QN2026122900994411\n"
        "酒店名称：北京首都机场示例酒店\n"
        "入住日期：2026-12-31\n"
        "离店日期：2027-01-01\n"
        "房型：商务大床房\n"
        "取消政策：入住前可免费取消，逾期不可取消，如取消或若退票将收取全额房费\n"
        "说明：如因航班延误晚到请联系前台保留房间\n",
        encoding="utf-8",
    )
    en_txt = tmp_path / "en_nonref.txt"
    en_txt.write_text(
        "Qunar Hotel Booking Confirmed\n"
        "Order ID: QN2026122900994422\n"
        "酒店名称：Shanghai Example Hotel\n"
        "入住日期：2027-01-02\n"
        "离店日期：2027-01-03\n"
        "Cancellation Policy: Non-refundable rate, cannot be cancelled or refunded.\n",
        encoding="utf-8",
    )
    struct_json = tmp_path / "structured.json"
    struct_json.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "QN2026122900994433",
                        "category": "hotel",
                        "status": "confirmed",
                        "hotel_name": "深圳湾示例酒店",
                        "check_in": "2027-01-05",
                        "check_out": "2027-01-06",
                        "note": "退改规则：不可取消，若退票不退款",
                        "updated_at": "2026-12-28T11:00:00+08:00",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = d1.qunar_sync(cs, str(tmp_path))
    assert len(rows) == 4  # summary + 3 active hotels
    assert "有效 3 · 已取消 0" in rows[0][3]
    for r in rows[1:]:
        assert "去哪儿酒店" in r[3]
        assert "[已确认]" in r[3]
        assert "cancelled" not in r[4]


def test_tongcheng_pending_ticket_policy_and_fail_closed_mcp_classifier(tmp_path: Path):
    # Personal mode: 待出票/未出票/出票中 & policy line "可免费取消" MUST stay booked (预订)
    pending_eml = tmp_path / "pending.eml"
    pending_eml.write_text(
        "From: service@ly.com\n"
        "Subject: 同程机票预订通知（待出票）\n"
        "Date: Mon, 28 Dec 2026 09:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号：TC2026122900551100\n"
        "状态：待出票\n"
        "航班号：MU5101\n"
        "航程：上海虹桥T2 -> 北京首都T2\n"
        "起飞时间：2027-01-10 08:00\n"
        "温馨提示：预计30分钟内出票，退改规则：起飞前4小时可免费取消\n",
        encoding="utf-8",
    )
    pending_json = tmp_path / "pending.json"
    pending_json.write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "TC2026122900552200",
                        "category": "flight",
                        "status": "出票中",
                        "flight_no": "CA1501",
                        "departure": "北京首都T3",
                        "arrival": "上海虹桥T2",
                        "depart_time": "2027-01-11 09:00",
                        "note": "起飞前可免费取消",
                    },
                    {
                        "order_id": "TC2026122900553300",
                        "category": "flight",
                        "status": "未出票",
                        "flight_no": "CZ3101",
                        "departure": "广州白云",
                        "arrival": "北京大兴",
                        "depart_time": "2027-01-12 10:00",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows, mcp_tools = d1.tongcheng_sync(cs, "", str(tmp_path))
    assert mcp_tools is None
    assert "出票 0 · 预订 3 · 取消 0" in rows[0][3]
    for r in rows[1:]:
        assert "[预订]" in r[3] and "(booked)" in r[4]

    # Enterprise TMC fail-closed classifier regression
    read_cases = [
        {"name": "list_trips", "description": "List corporate employee itineraries"},
        {"name": "tmc_list_trips", "description": "查询企业员工差旅行程列表"},
        {"name": "get_travel_policy", "description": "读取公司差标政策"},
        {"name": "query_flight_schedule", "description": "Search available flight timetable"},
        {"name": "search_hotels", "description": "Find compliant hotels by city"},
        {"name": "check_policy", "description": "Verify travel budget tier"},
    ]
    for t in read_cases:
        assert d1._tongcheng_classify_tool_risk(cs, t) == "read", f"Expected read for {t}"

    write_cases = [
        # Fail-closed unknown / non-read prefix
        {"name": "unknown_tool", "description": "Harmless looking helper"},
        {"name": "ping", "description": "Health check"},
        {"name": "tmc_mystery_tool", "description": "Unknown TMC endpoint"},
        {"name": "flight_status", "description": "No read prefix -> fail closed"},
        {"name": "process_trip", "description": "Process trip", "annotations": {"readOnlyHint": True}},
        # Explicit mutating / financial verbs (with or without read prefix / deceptive readOnlyHint)
        {"name": "rebook_flight", "description": "Rebook itinerary"},
        {"name": "prepay_hotel", "description": "Prepay room"},
        {"name": "void_ticket", "description": "Void issued ticket"},
        {"name": "endorse_ticket", "description": "Endorse ticket to partner airline"},
        {"name": "confirm_trip", "description": "Confirm trip"},
        {"name": "check_out_hotel", "description": "Check out from hotel", "annotations": {"readOnlyHint": True}},
        {"name": "checkout_room", "description": "Checkout"},
        {"name": "get_and_pay_order", "description": "Fetch and pay", "annotations": {"readOnlyHint": True}},
        {"name": "get_order_detail", "description": "Read order"},
        {"name": "list_flights", "description": "查询航班并直接出票扣款", "annotations": {"readOnlyHint": True}},
        {"name": "search_hotels", "description": "Search and confirm booking", "annotations": {"readOnlyHint": True}},
        {"name": "view_trip", "description": "查看并提交审批"},
        {"name": "read_ticket", "description": "Read and void ticket"},
        {"name": "get_policy", "description": "Safe desc", "annotations": {"destructiveHint": True}},
    ]
    for t in write_cases:
        assert d1._tongcheng_classify_tool_risk(cs, t) == "write", f"Expected fail-closed write for {t}"


def test_umetrip_valarm_isolation_and_single_pass_unescape(tmp_path: Path):
    # Single-pass RFC 5545 unescape: \\n MUST become literal backslash + n, NOT a newline!
    assert d1._ics_unescape(r"Path\\name\nLine2\,Item\;End") == "Path\\name\nLine2,Item;End"

    # Nested BEGIN:VALARM ... END:VALARM MUST NOT overwrite parent VEVENT SUMMARY/DESCRIPTION
    ics_with_alarm = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:valarm-test-1\r\n"
        "DTSTART;TZID=Asia/Shanghai:20270115T090000\r\n"
        "DTEND;TZID=Asia/Shanghai:20270115T112000\r\n"
        "SUMMARY:CA1831 北京首都T3 -> 上海虹桥T2\r\n"
        "LOCATION:北京首都国际机场T3\r\n"
        "DESCRIPTION:出发机场: 北京首都(PEK) T3\\n到达机场: 上海虹桥(SHA) T2\\n出发航站楼: T3\r\n"
        "BEGIN:VALARM\r\n"
        "ACTION:DISPLAY\r\n"
        "TRIGGER:-PT2H\r\n"
        "SUMMARY:值机提醒 Reminder\r\n"
        "DESCRIPTION:您的行程即将开始，请提前到达机场\r\n"
        "END:VALARM\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    ics_file = tmp_path / "valarm.ics"
    ics_file.write_bytes(ics_with_alarm.encode("utf-8"))
    rows = d1.umetrip_sync(cs, str(ics_file))
    assert len(rows) == 2
    assert "CA1831" in rows[1][3]
    assert "北京首都" in rows[1][4] and "上海虹桥" in rows[1][4]
    assert "T3" in rows[1][4]
    assert "值机提醒" not in rows[1][3] and "值机提醒" not in rows[1][4]


def test_dida_dedicated_pii_omission_broad_redaction_and_policy_status(tmp_path: Path):
    # Dedicated PII columns with non-standard strings MUST NEVER be dumped verbatim
    json_file = tmp_path / "pii_fields.json"
    json_file.write_text(
        json.dumps(
            {
                "trips": [
                    {
                        "order_id": "DD2026123000112233",
                        "trip_type": "顺风车",
                        "trip_time": "2026-12-30 09:00",
                        "origin": "中关村(接驾京A.88888)",
                        "destination": "大兴机场(呼008613812345678)",
                        "fare": 95.0,
                        "plate": "UNUSUAL-PLATE-SECRET-1",
                        "driver_phone": "EXT-PHONE-SECRET-2",
                        "contact": "张师傅微信号Secret3",
                        "note": (
                            "换乘沪A•D12345和粤B・66666及浙A_12345，"
                            "电话138.1234.5678 / 138***5678 / 138*****678 / "
                            "400-888-1234 / 010-82345678 / 0755-88889999"
                        ),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    txt_policy = tmp_path / "completed_with_policy.txt"
    txt_policy.write_text(
        "嘀嗒顺风车行程单\n"
        "出发时间：2026-12-31 08:00\n"
        "出发地：望京SOHO\n"
        "目的地：国贸大厦\n"
        "费用：35.00元\n"
        "取消政策：出发前1小时可免费取消，逾期取消收取违约金\n",
        encoding="utf-8",
    )

    rows = d1.dida_chuxing_sync(cs, str(tmp_path))
    assert len(rows) == 3  # summary + 2 trips
    # Completed trip with cancellation policy MUST remain 已完成 and count toward total fare (95 + 35 = 130)
    assert "¥130.00" in rows[0][3]
    policy_row = next(r for r in rows[1:] if "望京SOHO" in r[3])
    assert "状态：已完成" in policy_row[4]

    rendered = "\n".join(r[3] + "\n" + r[4] for r in rows)
    for forbidden in (
        "UNUSUAL-PLATE-SECRET-1",
        "EXT-PHONE-SECRET-2",
        "张师傅微信号Secret3",
        "京A.88888",
        "沪A•D12345",
        "粤B・66666",
        "浙A_12345",
        "008613812345678",
        "138.1234.5678",
        "138***5678",
        "138*****678",
        "400-888-1234",
        "010-82345678",
        "0755-88889999",
    ):
        assert forbidden not in rendered, f"PII leaked in Dida output: {forbidden}"


def test_air_china_and_china_southern_utf16_xxe_forged_zipbomb_policy_and_totalamount(
    tmp_path: Path, monkeypatch
):
    # 1. UTF-16LE & UTF-16BE BOM XXE and DOCTYPE-only XML rejected (both direct XML and inside OFD)
    xxe_payload = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY boom "1">]><Receipt><TicketNo>784-2026125678</TicketNo></Receipt>'
    doctype_only = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE Receipt><Receipt><TicketNo>784-2026125678</TicketNo></Receipt>'
    for idx, (enc, xml_str) in enumerate(
        [("utf-16-le", xxe_payload), ("utf-16-be", xxe_payload), ("utf-16", doctype_only)]
    ):
        bom = b"\xff\xfe" if enc == "utf-16-le" else (b"\xfe\xff" if enc == "utf-16-be" else b"")
        bad_xml = tmp_path / f"utf16_xxe_{idx}.xml"
        bad_xml.write_bytes(bom + xml_str.encode(enc))
        with pytest.raises(cs.Failure, match="^format$"):
            d1.air_china_sync(cs, str(bad_xml))
        with pytest.raises(cs.Failure, match="^format$"):
            d1.china_southern_sync(cs, str(bad_xml))

        bad_ofd = tmp_path / f"utf16_xxe_{idx}.ofd"
        with zipfile.ZipFile(bad_ofd, "w") as zf:
            zf.writestr("OFD.xml", bom + xml_str.encode(enc))
        with pytest.raises(cs.Failure, match="^format$"):
            d1.air_china_sync(cs, str(bad_ofd))

    # 2a. Cumulative multi-member OFD zip-bomb: 5 pages x 28 MiB = 140 MiB > 128 MiB total cap
    #     (each member < 32 MiB individually, proving bounded cumulative actual_total enforcement!)
    cum_ofd = tmp_path / "cumulative_bomb.ofd"
    page_blob = b"<ofd:Page xmlns:ofd='http://www.ofdspec.org/2016'>" + (b" " * (28 * 1024 * 1024)) + b"</ofd:Page>"
    with zipfile.ZipFile(cum_ofd, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("OFD.xml", b'<ofd:OFD xmlns:ofd="http://www.ofdspec.org/2016"/>')
        for i in range(5):
            zf.writestr(f"Doc_0/Pages/Page_{i}/Content.xml", page_blob)
    with pytest.raises(cs.Failure, match="^size$"):
        d1.air_china_sync(cs, str(cum_ofd))
    with pytest.raises(cs.Failure, match="^size$"):
        d1.china_southern_sync(cs, str(cum_ofd))

    # 2b. Forged-header streaming OFD bomb: info.file_size lies (10 bytes) while open() yields > limit
    #     Proves read_member never trusts ZIP header file_size and caps actual streamed bytes!
    import io as _io

    class _LyingZipFile:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def namelist(self):
            return ["OFD.xml"]

        def getinfo(self, name):
            zi = zipfile.ZipInfo(name)
            zi.file_size = 10  # Lied in ZIP header!
            return zi

        def open(self, info, mode="r"):
            return _io.BytesIO(b"X" * 4096)

    dummy_ofd = tmp_path / "lying_header.ofd"
    dummy_ofd.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    with monkeypatch.context() as mp:
        mp.setattr(d1, "_MAX_OFD_MEMBER_BYTES", 1024)
        mp.setattr(d1.zipfile, "ZipFile", _LyingZipFile)
        with pytest.raises(cs.Failure, match="^size$"):
            d1.air_china_sync(cs, str(dummy_ofd))
        with pytest.raises(cs.Failure, match="^size$"):
            d1.china_southern_sync(cs, str(dummy_ofd))

    # 3. Airline valid tickets with refund/change policy text MUST remain ticketed (never refunded!)
    ac_policy_eml = tmp_path / "ac_policy.eml"
    ac_policy_eml.write_text(
        "From: eticket@airchina.com.cn\n"
        "Subject: 中国国航出票成功通知\n"
        "Date: Mon, 28 Dec 2026 10:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "电子客票号：999-2026118899\n"
        "航班号：CA1501\n"
        "航程：北京首都T3 -> 上海虹桥T2\n"
        "起飞时间：2027-01-20 08:30\n"
        "退改规则：特价客票不可退票、不可改签。Ticket is non-refundable and cannot be refunded or changed.\n",
        encoding="utf-8",
    )
    ac_rows = d1.air_china_sync(cs, str(ac_policy_eml))
    assert len(ac_rows) == 2
    assert "[已出票]" in ac_rows[1][3] and "(ticketed)" in ac_rows[1][4]

    # 4. China Southern <TotalAmount> XML MUST NOT trigger "ota" substring false positive!
    cs_direct_xml = tmp_path / "cs_direct_totalamount.xml"
    cs_direct_xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Receipt>\n"
        "  <TicketNo>784-2026124321</TicketNo>\n"
        "  <FlightNo>CZ3101</FlightNo>\n"
        "  <Origin>广州白云(CAN)</Origin>\n"
        "  <Destination>北京大兴(PKX)</Destination>\n"
        "  <FlightDate>2027-01-22</FlightDate>\n"
        "  <TotalAmount>1420.00</TotalAmount>\n"
        "  <RefundPolicy>Non-refundable; cannot be refunded or changed.</RefundPolicy>\n"
        "</Receipt>\n",
        encoding="utf-8",
    )
    cs_rows = d1.china_southern_sync(cs, str(cs_direct_xml))
    assert len(cs_rows) == 2
    assert "784直销 1 · 需核对 0" in cs_rows[0][3]
    assert "南航直销 784 电子客票（前缀校验通过）" in cs_rows[1][4]
    assert "代理出票/国际客票 · 请单独核对开具渠道" not in cs_rows[1][4]
    assert "(ticketed)" in cs_rows[1][4]

    # Genuine word-boundary OTA value STILL triggers the agency warning
    cs_ota_xml = tmp_path / "cs_genuine_ota.xml"
    cs_ota_xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Receipt>\n"
        "  <TicketNo>784-2026126543</TicketNo>\n"
        "  <FlightNo>CZ3103</FlightNo>\n"
        "  <Origin>广州白云(CAN)</Origin>\n"
        "  <Destination>北京大兴(PKX)</Destination>\n"
        "  <FlightDate>2027-01-23</FlightDate>\n"
        "  <IssueChannel>External OTA Partner</IssueChannel>\n"
        "  <TotalAmount>1420.00</TotalAmount>\n"
        "</Receipt>\n",
        encoding="utf-8",
    )
    cs_ota_rows = d1.china_southern_sync(cs, str(cs_ota_xml))
    assert "需核对 1" in cs_ota_rows[0][3]
    assert "代理出票/国际客票 · 请单独核对开具渠道" in cs_ota_rows[1][4]

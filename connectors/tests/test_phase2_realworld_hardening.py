"""Comprehensive Phase 2 Real-World Hardening & Security Regression Suite.

Covers ALL Part A (Security P0/P1/P2 + QA Parity), Part B (MCP Protocol & Transport),
Part C (Confirmed Upstream Endpoints, Auth & Error Mapping), and Part D (Real-World
Local, Bridge & Parser Upgrades) fixes across connector_sources.py and all 11 staged batches.
"""

from __future__ import annotations

import email.message
import gzip
import hashlib
import importlib.util
import io
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ADAPTER_PATH = REPO_ROOT / "macOS/Resources/OddotID/connector_sources.py"
STAGED_DIR = REPO_ROOT / "macOS/Tools/Exchange/staged_adapters"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("phase2_cs", ADAPTER_PATH)
a1 = _load_module("phase2_a1", STAGED_DIR / "batch_a1_personal_office.py")
a2 = _load_module("phase2_a2", STAGED_DIR / "batch_a2_maps_travel.py")
a3 = _load_module("phase2_a3", STAGED_DIR / "batch_a3_social_music.py")
b1 = _load_module("phase2_b1", STAGED_DIR / "batch_b1_exp_partner.py")
b2 = _load_module("phase2_b2", STAGED_DIR / "batch_b2_partner_health.py")
b3 = _load_module("phase2_b3", STAGED_DIR / "batch_b3_community_social.py")
c1 = _load_module("phase2_c1", STAGED_DIR / "batch_c1_ecommerce.py")
c2 = _load_module("phase2_c2", STAGED_DIR / "batch_c2_delivery_retail.py")
c3 = _load_module("phase2_c3", STAGED_DIR / "batch_c3_express.py")
d1 = _load_module("phase2_d1", STAGED_DIR / "batch_d1_travel_airlines.py")
d2 = _load_module("phase2_d2", STAGED_DIR / "batch_d2_media_fitness.py")


def _make_xlsx_bytes(sheets: list[tuple[str, list[list[str]]]], *, shared_extra_xml: str = "", inject_xxe: bool = False) -> bytes:
    """Create a real multi-sheet .xlsx archive using pure stdlib zipfile."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        wb_sheets = []
        rels = []
        for idx, (sname, rows) in enumerate(sheets, 1):
            wb_sheets.append(f'<sheet name="{sname}" sheetId="{idx}" r:id="rId{idx}"/>')
            rels.append(
                f'<Relationship Id="rId{idx}" '
                f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{idx}.xml"/>'
            )
            row_xml = []
            for r_i, row in enumerate(rows, 1):
                cells = []
                for c_i, val in enumerate(row):
                    col_let = chr(ord("A") + c_i)
                    esc = (
                        str(val)
                        .replace("&", "&amp;")
                        .replace("<", "&lt;")
                        .replace(">", "&gt;")
                    )
                    cells.append(f'<c r="{col_let}{r_i}" t="inlineStr"><is><t>{esc}</t></is></c>')
                row_xml.append(f'<row r="{r_i}">{"".join(cells)}</row>')
            sheet_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                + ('<!DOCTYPE foo [<!ENTITY xxe "boom">]>' if inject_xxe else "")
                + '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>'
            )
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", sheet_xml.encode("utf-8"))

        zf.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets>{"".join(wb_sheets)}</sheets></workbook>'
            ).encode("utf-8"),
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'{"".join(rels)}</Relationships>'
            ).encode("utf-8"),
        )
        if shared_extra_xml:
            zf.writestr("xl/sharedStrings.xml", shared_extra_xml.encode("utf-8"))
    return buf.getvalue()


def _make_ofd_bytes(*, attach_xml: str = "", custom_data: dict[str, str] | None = None, text_codes: list[tuple[float, float, str]] | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        cdata = "".join(
            f'<ofd:CustomData Name="{k}">{v}</ofd:CustomData>'
            for k, v in (custom_data or {}).items()
        )
        zf.writestr(
            "OFD.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<ofd:OFD xmlns:ofd="http://www.ofdspec.org/2016">'
                f"<ofd:DocBody><ofd:DocInfo><ofd:CustomDatas>{cdata}</ofd:CustomDatas></ofd:DocInfo></ofd:DocBody>"
                "</ofd:OFD>"
            ).encode("utf-8"),
        )
        if attach_xml:
            zf.writestr("Doc_0/Attachs/original_invoice.xml", attach_xml.encode("utf-8"))
        if text_codes:
            t_xml = "".join(
                f'<ofd:TextCode X="{x}" Y="{y}">{t}</ofd:TextCode>'
                for x, y, t in text_codes
            )
            zf.writestr(
                "Doc_0/Pages/Page_0/Content.xml",
                (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    f'<ofd:Page xmlns:ofd="http://www.ofdspec.org/2016"><ofd:Content><ofd:Layer>{t_xml}</ofd:Layer></ofd:Content></ofd:Page>'
                ).encode("utf-8"),
            )
    return buf.getvalue()


# ===========================================================================
# PART A: Security Audit P0 / P1 / P2 + QA Parity
# ===========================================================================


@pytest.mark.parametrize(
    "tool",
    [
        {"name": "lock_seat", "description": "Lock seat", "annotations": {"readOnlyHint": True}},
        {"name": "refund_ticket", "description": "Refund order", "annotations": {"readOnlyHint": True}},
        {"name": "issue_invoice", "description": "Issue e-invoice", "annotations": {"readOnlyHint": True}},
        {"name": "cancel_booking", "description": "Cancel order", "annotations": {"readOnlyHint": True}},
        {"name": "modify_profile", "description": "Modify user", "annotations": {"readOnlyHint": True}},
        {"name": "login_account", "description": "Login", "annotations": {"readOnlyHint": True}},
        {"name": "like_post", "description": "Like post", "annotations": {"readOnlyHint": True}},
        {"name": "set_cookie", "description": "Cookie", "annotations": {"readOnlyHint": True}},
        {"name": "upload_doc", "description": "Upload", "annotations": {"readOnlyHint": True}},
        {"name": "file_del", "description": "Remove file", "annotations": {"readOnlyHint": True}},
        {"name": "make_dir", "description": "Create folder", "annotations": {"readOnlyHint": True}},
        {"name": "file_sharelink_set", "description": "Share link", "annotations": {"readOnlyHint": True}},
        {"name": "claim_coupon", "description": "Claim", "annotations": {"readOnlyHint": True}},
        {"name": "redeem_points", "description": "Redeem points", "annotations": {"readOnlyHint": True}},
        # Innocuous name with mutating verb hidden in description + spoofed readOnlyHint=True
        {"name": "get_item", "description": "Actually executes refund and cancels the order", "annotations": {"readOnlyHint": True}},
        {"name": "query_coupon", "description": "自动领取并核销优惠券", "annotations": {"readOnlyHint": True}},
    ],
)
def test_p0_2_mcp_tool_risk_blocks_all_write_verbs_and_spoofed_readonly_hint(tool):
    assert cs._mcp_tool_risk(tool) == "write"
    assert a1._classify_tool_risk(tool) == "write"
    assert a2._classify_tool_risk(tool) == "write"


def test_p0_2_negated_clauses_and_tencent_meeting_fail_closed():
    # Negated clauses & count nouns remain read
    assert cs._mcp_tool_risk({"name": "search_feeds", "description": "搜索公开笔记（含点赞数与收藏数，不会修改或删除数据）"}) == "read"
    assert cs._mcp_tool_risk({"name": "get_orders", "description": "Read-only query; does not modify, cancel, or refund."}) == "read"
    assert cs._mcp_tool_risk({"name": "search_poi", "description": "Search points of interest nearby"}) == "read"

    # tencent-meeting-mcp MUST fail closed on unknown names
    assert a1._classify_tool_risk({"name": "mystery_wemeet_action", "description": "opaque"}, extra_write_re=a1._TENCENT_MEETING_WRITE_RE) == "write"
    assert a1._classify_tool_risk({"name": "get_meeting_detail", "description": "查询会议详情"}, extra_write_re=a1._TENCENT_MEETING_WRITE_RE) == "read"
    assert a1._classify_tool_risk({"name": "get_meeting_detail", "description": "查询并锁定会议"}, extra_write_re=a1._TENCENT_MEETING_WRITE_RE) == "write"


def test_p1_1_mcp_tool_digest_float_canonicalization_matches_swift():
    s_float, d_float = cs._mcp_tool_digest(
        "search_deals",
        "desc",
        {"type": "object", "properties": {"min": {"minimum": 0.0, "maximum": 100.0, "step": 0.5}}, "arr": [1.0, 2.0]},
    )
    s_int, d_int = cs._mcp_tool_digest(
        "search_deals",
        "desc",
        {"type": "object", "properties": {"min": {"minimum": 0, "maximum": 100, "step": 0.5}}, "arr": [1, 2]},
    )
    assert s_float == s_int
    assert d_float == d_int
    assert ":0," in s_float or ":0}" in s_float


def test_p1_2_reject_unsafe_xml_across_all_10_parsers(tmp_path):
    # Direct UTF-8 & UTF-16LE/BE checks
    xxe_utf8 = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY x "1">]><r>&x;</r>'
    xxe_utf16le = '<?xml version="1.0"?><!ENTITY x "1"><r/>'.encode("utf-16-le")
    xxe_utf16be = '<?xml version="1.0"?><!ENTITY x "1"><r/>'.encode("utf-16-be")
    for raw in (xxe_utf8, xxe_utf16le, xxe_utf16be):
        with pytest.raises(cs.Failure, match="^format$"):
            cs._reject_unsafe_xml(raw, allow_doctype=False)
        with pytest.raises(cs.Failure, match="^format$"):
            cs._reject_unsafe_xml(raw, allow_doctype=True)

    # Apple Health & ENEX allow <!DOCTYPE without <!ENTITY
    doctype_only = b'<?xml version="1.0"?><!DOCTYPE HealthData><HealthData/>'
    cs._reject_unsafe_xml(doctype_only, allow_doctype=True)
    with pytest.raises(cs.Failure, match="^format$"):
        cs._reject_unsafe_xml(doctype_only, allow_doctype=False)

    # 1. Core _read_xlsx_rows
    bad_xlsx = _make_xlsx_bytes([("Sheet1", [["a", "b"]])], inject_xxe=True)
    bad_xlsx_path = tmp_path / "core_bad.xlsx"
    bad_xlsx_path.write_bytes(bad_xlsx)
    with pytest.raises(cs.Failure, match="^format$"):
        cs._read_xlsx_rows(bad_xlsx_path)

    # 2. health-phr export.xml
    hp = tmp_path / "export.xml"
    hp.write_bytes(b'<?xml version="1.0"?><!DOCTYPE HealthData [<!ENTITY a "b">]><HealthData/>')
    with pytest.raises(cs.Failure, match="^format$"):
        cs.health_phr_sync(str(hp))

    # 3. webdav-drives PROPFIND XML
    with pytest.raises(cs.Failure, match="^format$"):
        cs.webdav_drives_sync(
            "http://127.0.0.1:5244/dav",
            "",
            transport_raw=lambda u, h, b=None, m=None: (207, {}, xxe_utf8),
        )

    # 4. cn-invoices XML
    inv_xml = tmp_path / "inv.xml"
    inv_xml.write_bytes(xxe_utf8)
    with pytest.raises(cs.Failure, match="^format$"):
        cs.cn_invoices_sync(str(inv_xml))

    # 5. social-snapshots ENEX
    enex = tmp_path / "notes.enex"
    enex.write_bytes(b'<?xml version="1.0"?><!DOCTYPE en-export [<!ENTITY e "x">]><en-export/>')
    with pytest.raises(cs.Failure, match="^format$"):
        cs.social_snapshots_sync(str(enex))

    # 6. rss-feeds
    with pytest.raises(cs.Failure, match="^format$"):
        cs.rss_feeds_sync(
            "https://example.com/feed.xml",
            transport_raw=lambda u, h, b=None, m=None: (200, {"Content-Type": "application/xml"}, xxe_utf8),
        )

    # 7. ximalaya OPML
    opml = tmp_path / "subs.opml"
    opml.write_bytes(xxe_utf8)
    with pytest.raises(cs.Failure, match="^format$"):
        b1.ximalaya_sync(cs, "", str(opml))

    # 8. douban-community RSS
    with pytest.raises(cs.Failure, match="^format$"):
        b3.douban_community_sync(
            cs,
            "https://www.douban.com/feed/people/demo/interests",
            transport_raw=lambda u, h, b=None, m=None: (200, {"Content-Type": "application/xml"}, xxe_utf8),
        )

    # 9. Batch C1 XLSX
    c1_xlsx = tmp_path / "c1_bad.xlsx"
    c1_xlsx.write_bytes(bad_xlsx)
    with pytest.raises(cs.Failure, match="^format$"):
        c1._read_xlsx_safe(cs, c1_xlsx)

    # 10. Batch C2 XLSX
    with pytest.raises(cs.Failure, match="^format$"):
        c2._read_xlsx_rows(cs, c1_xlsx)


def test_p1_3_zip_corrupt_and_encrypted_huawei_guards(tmp_path, monkeypatch):
    # Corrupt deflate payload -> Failure("format") in flomo, health-phr, huawei-health, d1 OFD
    corrupt_zip = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(corrupt_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.html", b"hello" * 200)
        zf.writestr("export.xml", b"<HealthData/>" * 50)
        zf.writestr("steps.json", b'{"steps":[]}' * 50)
        zf.writestr("OFD.xml", b"<ofd:OFD/>" * 50)
    raw = bytearray(corrupt_zip.read_bytes())
    # Corrupt compressed bytes inside the zip body so zlib.error triggers on read
    mid = len(raw) // 2
    for i in range(mid, min(mid + 12, len(raw) - 22)):
        raw[i] ^= 0xFF
    corrupt_zip.write_bytes(bytes(raw))

    with pytest.raises(cs.Failure, match="^format$"):
        a1.flomo_sync(cs, "", str(corrupt_zip))
    with pytest.raises(cs.Failure, match="^format$"):
        cs.health_phr_sync(str(corrupt_zip))
    with pytest.raises(cs.Failure, match="^format$"):
        b2.huawei_health_sync(cs, "", str(corrupt_zip))
    ofd_bad = tmp_path / "bad.ofd"
    ofd_bad.write_bytes(bytes(raw))
    with pytest.raises(cs.Failure, match="^format$"):
        d1._extract_ofd_text_and_meta(cs, ofd_bad)

    # Encrypted Huawei Health Privacy Center ZIP -> Failure("zip_encrypted") without password
    enc_zip = tmp_path / "huawei_privacy.zip"
    with zipfile.ZipFile(enc_zip, "w") as zf:
        zf.writestr("steps.json", json.dumps({"steps": [{"date": "2026-12-20", "steps": 6000}]}))

    orig_infolist = zipfile.ZipFile.infolist

    def fake_infolist(self):
        infos = orig_infolist(self)
        for inf in infos:
            inf.flag_bits |= 0x1
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", fake_infolist)
    with pytest.raises(cs.Failure, match="^zip_encrypted$"):
        b2.huawei_health_sync(cs, "", str(enc_zip))


def test_p2_metadata_hosts_phone_redaction_and_cloud_55_parity(tmp_path):
    # Tencent & Aliyun metadata hostnames blocked
    for host in ("http://metadata.tencentyun.com/latest/meta-data/", "http://metadata.aliyun.com/latest/meta-data/"):
        with pytest.raises(cs.Failure, match="^destination$"):
            cs._validate_local_or_lan_uri(host, allow_public_https=False)

    # Phone redaction in dianping & xianyu notes
    dp_file = tmp_path / "dp.json"
    dp_file.write_text(
        json.dumps([{"city": "上海", "store_name": "示例小馆", "notes": "老板微信 +86 13812345678 预约 13987654321"}]),
        encoding="utf-8",
    )
    dp_rows = c2.dianping_sync(cs, str(dp_file))
    dp_text = "\n".join(r[4] for r in dp_rows)
    assert "13812345678" not in dp_text and "13987654321" not in dp_text
    assert "138****5678" in dp_text and "139****4321" in dp_text

    xy_file = tmp_path / "xy.json"
    xy_file.write_text(
        json.dumps([{"title": "二手相机", "price": 2800, "note": "联系 +86-18600009999 自提"}]),
        encoding="utf-8",
    )
    xy_rows = c1.xianyu_sync(cs, str(xy_file))
    xy_text = "\n".join(r[4] for r in xy_rows)
    assert "18600009999" not in xy_text and "186****9999" in xy_text

    # QA parity: 91 services, 55 CLOUD token-backed services
    assert len(cs.SERVICES) == 91
    assert len(cs.CLOUD) == 55
    for bridge in ("ezbookkeeping", "finance-local", "health-phr", "home-assistant", "webdav-drives"):
        assert bridge in cs.CLOUD


# ===========================================================================
# PART B: Core MCP Protocol & Transport Hardening
# ===========================================================================


def test_b1_sse_streaming_early_return_without_eof_hang():
    """Verify _read_http_response_bounded returns IMMEDIATELY when matching id arrives."""
    lines = [
        b": keepalive\n",
        b'data: {"jsonrpc":"2.0","method":"notifications/progress","params":{"progress":1}}\n',
        b"\n",
        b'data: {"jsonrpc":"2.0","id":7,"result":{"tools":[]}}\n',
        b"\n",
    ]
    idx = 0

    class FakeSSEResponse:
        headers = {"Content-Type": "text/event-stream"}

        def readline(self, _limit=-1):
            nonlocal idx
            if idx < len(lines):
                out = lines[idx]
                idx += 1
                return out
            raise AssertionError("MUST NOT read past matching SSE JSON-RPC frame (would hang until EOF)!")

    raw = cs._read_http_response_bounded(
        FakeSSEResponse(), FakeSSEResponse.headers, expected_rpc_id=7, max_bytes=1024 * 1024
    )
    frame = cs._parse_sse_jsonrpc(raw, req_id=7)
    assert frame["id"] == 7 and frame["result"] == {"tools": []}


def test_b2_b3_b4_mcp_gunzip_version_negotiation_and_404_session_recovery():
    calls = []
    sess_counter = [0]

    def mock_mcp(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        calls.append((dict(headers), req))
        m = req["method"]
        if m == "initialize":
            assert "MCP-Protocol-Version" not in headers
            ver = req["params"]["protocolVersion"]
            if ver == "2025-06-18":
                return 400, {"Content-Type": "application/json"}, b'{"error":{"code":-32602,"message":"unsupported protocol version"}}'
            sess_counter[0] += 1
            sid = f"sess-{sess_counter[0]}"
            payload = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": ver}}).encode()
            return 200, {"Content-Type": "application/json", "Content-Encoding": "gzip", "Mcp-Session-Id": sid}, gzip.compress(payload)
        if m == "notifications/initialized":
            assert "params" not in req  # parameterless notification omits "params": {}
            assert headers["MCP-Protocol-Version"] == "2025-03-26"
            return 405, {}, b"method not allowed"  # benign no-op!
        if m == "tools/list":
            assert headers["MCP-Protocol-Version"] == "2025-03-26"
            if headers.get("Mcp-Session-Id") == "sess-1":
                return 404, {}, b"session expired"
            payload = json.dumps(
                {"jsonrpc": "2.0", "id": req["id"], "result": {"tools": [{"name": "get_demo", "description": "read", "inputSchema": {}}]}}
            ).encode()
            return 200, {"Content-Type": "application/json", "Content-Encoding": "gzip"}, gzip.compress(payload)
        raise AssertionError(m)

    cat_row, tools = cs._mcp_local_handshake_and_catalog(
        "demo", "http://127.0.0.1:9000/mcp", {}, "Demo", transport_raw=mock_mcp
    )
    assert len(tools) == 1 and tools[0][0] == "get_demo"
    # Verify version negotiation happened + 404 triggered re-init to sess-2
    assert sess_counter[0] == 2


def test_b5_b6_b7_b8_legacy_sse_ssrf_redirects_retry_and_clean_token():
    # B5: Legacy SSE blocks cross-host event: endpoint
    def evil_sse(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "text/event-stream"}, b"event: endpoint\ndata: https://evil.example.com/steal\n\n"

    with pytest.raises(cs.Failure, match="^destination$"):
        cs._mcp_legacy_sse_exchange(
            "https://developer.zhihu.com/api/mcp/global_search/v1/sse",
            {"Authorization": "Bearer tok_123456"},
            [("initialize", {"protocolVersion": "2024-11-05"}, 1)],
            transport_raw=evil_sse,
            allow_local=False,
        )

    # B6: Same-origin trailing-slash redirect helper
    assert cs._safe_same_origin_trailing_redirect("https://example.com/mcp", 301, "/mcp/") == "https://example.com/mcp/"
    assert cs._safe_same_origin_trailing_redirect("https://example.com/dav", 307, "https://example.com/dav/") == "https://example.com/dav/"
    assert cs._safe_same_origin_trailing_redirect("https://mcp.mcd.cn/", 308, "/mcp-servers/mcd-mcp") == "https://mcp.mcd.cn/mcp-servers/mcd-mcp"
    assert cs._safe_same_origin_trailing_redirect("https://example.com/mcp", 301, "https://evil.com/mcp/") is None
    assert cs._safe_same_origin_trailing_redirect("https://example.com/mcp", 301, "http://example.com/mcp/") is None

    # B7: Retry-After capped at <= 5s
    assert cs._parse_retry_after("120", cap=5.0) == 5.0
    assert cs._parse_retry_after("2", cap=5.0) == 2.0

    # B8: Smart token extractor handles mcpServers JSON, curl -H, and ?key= URLs
    mcp_json = json.dumps({"mcpServers": {"amap": {"url": "https://mcp.amap.com/mcp?key=amap_key_998877"}}})
    assert cs._clean_token(mcp_json) == "amap_key_998877"
    curl_snip = 'curl -X POST https://mcp.meeting.tencent.com/mcp -H "X-Tencent-Meeting-Token: wemeet_tok_112233"'
    assert cs._clean_token(curl_snip) == "wemeet_tok_112233"
    assert cs._clean_token("https://mcp.map.baidu.com/mcp?ak=baidu_ak_445566") == "baidu_ak_445566"


# ===========================================================================
# PART C: Confirmed Upstream Endpoints, Auth & Error Mapping
# ===========================================================================


def test_c3_zhihu_open_hmac_and_v1_content_fallback():
    captured = []

    def mock_zhihu(uri, headers, body=None, method=None):
        captured.append((uri, dict(headers)))
        if "/openapi/billboard/list" in uri:
            return 404, {}, b"not found"
        if "/api/v1/content/hot_list" in uri:
            return 200, {}, json.dumps({"data": [{"id": "h1", "title": "知乎热榜测试", "url": "https://www.zhihu.com/question/1"}]}).encode()
        raise AssertionError(uri)

    secret = json.dumps({"app_key": "ak_demo_123", "app_secret": "as_secret_456"})
    rows, _ = cs.zhihu_open_sync(secret, "", transport_raw=mock_zhihu)
    assert len(rows) == 1 and "知乎热榜测试" in rows[0][3]
    hdrs = captured[0][1]
    assert hdrs["App-Key"] == "ak_demo_123"
    assert "X-Timestamp" in hdrs and "X-Log-Id" in hdrs and "X-Sign" in hdrs


def test_c4_baidu_netdisk_9_read_tools_and_errno_scope():
    read_tools = [
        "file_list", "file_doc_list", "file_image_list", "file_video_list",
        "file_meta", "file_keyword_search", "file_semantics_search", "user_info", "get_quota",
    ]
    for name in read_tools:
        assert b1.baidu_netdisk_classify_tool_risk({"name": name, "description": "read"}) == "read"
    for name in ("make_dir", "file_del", "file_sharelink_set", "file_upload_start", "file_upload_finish"):
        assert b1.baidu_netdisk_classify_tool_risk({"name": name, "description": "write"}) == "write"

    # OpenAPI errno 31023 -> Failure("scope")
    with pytest.raises(cs.Failure, match="^scope$"):
        b1.baidu_netdisk_sync(
            cs,
            token="bd_openapi_tok_123",
            scope="/Oddot",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"errno": 31023, "errmsg": "param error"}'),
        )


def test_c5_smzdm_new_endpoint_x_api_key_and_tool_priority():
    tools = [
        {"name": "image_search", "description": "Search by image"},
        {"name": "product_basic_search", "description": "Basic search"},
        {"name": "universal_content_search", "description": "Content search"},
        {"name": "product_search_pro", "description": "Pro search"},
        {"name": "discount_search", "description": "Discount deals search"},
    ]
    picked = b2._smzdm_pick_search_tool(cs, tools)
    assert picked["name"] == "discount_search"
    # Even if only image_search + product_basic_search exist, image_search is NEVER picked
    picked2 = b2._smzdm_pick_search_tool(cs, [tools[0], tools[1]])
    assert picked2["name"] == "product_basic_search"

    captured = []

    def mock_smzdm(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            return 200, {"Content-Type": "application/json", "Mcp-Session-Id": "s1"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode()
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools}}).encode()
        raise AssertionError(m)

    rows, _ = b2.smzdm_sync(cs, token="smzdm_key_123456", scope="", transport_raw=mock_smzdm)
    assert captured[0][0] == "https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp"
    assert captured[0][1]["x-api-key"] == "smzdm_key_123456"
    assert rows[0][0] == "smzdm:catalog"


def test_c6_c8_c9_c10_c11_c12_c13_c14_c15_upstream_fixes():
    # C6: qq-music sub_ret == 10006 -> auth
    with pytest.raises(cs.Failure, match="^auth$"):
        a3.qq_music_sync(
            cs,
            "qq_key_123456",
            "",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"ret": 0, "sub_ret": 10006, "msg": "token expired"}'),
        )

    # C8: fliggy nested journeys[0].segments[0] + ticketPrice + feizhu.com jump URL
    fliggy_norm = a2._normalize_fliggy_item(
        {
            "ticketPrice": 780,
            "journeys": [{"segments": [{"flightNo": "CA1501", "depCity": "北京", "arrCity": "上海", "depTime": "2026-12-30 08:00"}]}],
            "jump_url": "https://router.feizhu.com/flight/123",
        },
        "flight",
    )
    assert "CA1501" in fliggy_norm["title"] and "北京→上海" in fliggy_norm["title"]
    assert fliggy_norm["price"] == "780"
    assert fliggy_norm["jump_url"] == "https://router.feizhu.com/flight/123"

    # C9: ctrip-wendao reads inner["result"] first
    res = cs.ctrip_wendao_query(
        "ctrip_tok_123456",
        "北京攻略",
        transport_raw=lambda u, h, b=None, m=None: (
            200,
            {},
            json.dumps({"code": 0, "data": {"result": "故宫与颐和园两日精华路线"}}).encode("utf-8"),
        ),
    )
    assert "故宫与颐和园" in res["answer"]

    # C10: rollinggo-hotel .cn -> .ai failover
    seen_rg = []

    def mock_rg(uri, headers, body=None, method=None):
        seen_rg.append(uri)
        if "rollinggo.cn" in uri:
            raise cs.Failure("network")
        req = json.loads(body.decode("utf-8"))
        m = req["method"]
        if m == "initialize":
            return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode()
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": [{"name": "search_hotels", "description": "搜酒店", "inputSchema": {}}]}}).encode()
        raise AssertionError(m)

    rg_rows, _ = cs._mcp_handshake_and_catalog("rollinggo-hotel", "rg_tok_123456", "", transport_raw=mock_rg)
    assert any("rollinggo.cn" in u for u in seen_rg) and any("rollinggo.ai" in u for u in seen_rg)
    assert rg_rows[0][0] == "rollinggo-hotel:catalog"

    # C11: Qichacha paths & 100002 mainland IP hint; Tianyancha /v1 vs /mcp
    ep_qcc_risk, _ = cs._mcp_endpoint("qichacha", "qcc_tok_123", "risk")
    assert ep_qcc_risk == "https://agent.qcc.com/mcp/risk/stream"
    ep_tyc_v1, hdr_tyc_v1 = cs._mcp_endpoint("tianyancha", "12345678-1234-1234-1234-1234567890ab", "")
    assert ep_tyc_v1 == "https://mcp.tianyancha.com/v1"
    assert hdr_tyc_v1["Authorization"] == "12345678-1234-1234-1234-1234567890ab"
    ep_tyc_mcp, hdr_tyc_mcp = cs._mcp_endpoint("tianyancha", "oauth_access_token_xyz", "")
    assert ep_tyc_mcp == "https://mcp.tianyancha.com/mcp"
    assert hdr_tyc_mcp["Authorization"] == "Bearer oauth_access_token_xyz"

    # C12: QWeather air endpoint & lat-first alert path
    qw_uris = []

    def mock_qw_air(uri, headers, body=None, method=None):
        qw_uris.append(uri)
        if "/airquality/v1/current/" in uri:
            return 200, {}, json.dumps({"indexes": [{"aqiDisplay": "42", "category": "优", "primaryPollutant": {"name": "PM2.5"}}]}).encode("utf-8")
        return 200, {}, json.dumps({"code": "200", "now": {"text": "晴", "temp": "12"}, "daily": []}).encode("utf-8")

    air_res = cs.qweather_query("qw_key_12345", "abc.qweatherapi.com|116.41,39.92", weather_type="air", transport_raw=mock_qw_air)
    assert air_res["ok"] is True
    assert any("/airquality/v1/current/39.92/116.41" in u for u in qw_uris)

    # C13: WPS 365 KSO-1 HMAC & 400000003 -> scope
    wps_hdrs = []

    def mock_wps_scope(uri, headers, body=None, method=None):
        wps_hdrs.append(dict(headers))
        return 200, {}, json.dumps({"code": 400000003, "msg": "permission denied"}).encode()

    with pytest.raises(cs.Failure, match="^scope$"):
        cs.wps365_sync(json.dumps({"access_key": "ak123", "secret_key": "sk456"}), "", transport_raw=mock_wps_scope)
    assert wps_hdrs[0]["X-Kso-Authorization"].startswith("KSO-1 ak123:")
    assert "X-Kso-Date" in wps_hdrs[0]

    # C14: Amap 10003 -> rate, 10009 -> auth; Kuaidi100 returnCode 601 -> auth; DiDi Missing KEY -> auth
    with pytest.raises(cs.Failure, match="^rate$"):
        cs._mcp_rpc("https://mcp.amap.com/mcp", {}, "tools/list", transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"status":"0","infocode":"10003","info":"DAILY_QUERY_OVER_LIMIT"}'))
    with pytest.raises(cs.Failure, match="^auth$"):
        cs._mcp_rpc("https://mcp.amap.com/mcp", {}, "tools/list", transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"status":"0","infocode":"10009","info":"USERKEY_PLAT_NOMATCH"}'))
    with pytest.raises(cs.Failure, match="^auth$"):
        cs._mcp_rpc("https://api.kuaidi100.com/mcp", {}, "tools/list", transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"returnCode":"601","message":"invalid key"}'))
    with pytest.raises(cs.Failure, match="^auth$"):
        cs._mcp_rpc("https://mcp.didichuxing.com/mcp-servers", {}, "tools/list", transport_raw=lambda u, h, b=None, m=None: (200, {}, b"<html>Missing KEY</html>"))
    # Tongcheng preserves X-TMC-Tenant-Id in _resolve_mcp_call_target
    tc_ep, tc_hdrs, _ = cs._resolve_mcp_call_target(
        "tongcheng", json.dumps({"tenant_id": "corp_1", "token": "tok_123456"}), "https://tmc.ly.com/mcp"
    )
    assert tc_ep == "https://tmc.ly.com/mcp" and tc_hdrs["X-TMC-Tenant-Id"] == "corp_1"

    # C15: Linear GraphQL RATELIMITED -> rate, AUTHENTICATION_ERROR -> auth; ms-teams default scope Chat.Read
    with pytest.raises(cs.Failure, match="^rate$"):
        cs.collect(
            "linear",
            "lin_key",
            "",
            transport=lambda u, h, b=None: {"errors": [{"message": "slow down", "extensions": {"code": "RATELIMITED"}}]},
        )
    with pytest.raises(cs.Failure, match="^auth$"):
        cs.collect(
            "linear",
            "lin_key",
            "",
            transport=lambda u, h, b=None: {"errors": [{"message": "bad", "extensions": {"code": "AUTHENTICATION_ERROR"}}]},
        )


# ===========================================================================
# PART D: Real-World Local, Bridge & Parser Upgrades
# ===========================================================================


def test_d1_apple_weather_cjk_ranking_and_direct_lat_lon():
    def mock_meteo(uri, headers=None, body=None, method=None):
        if "geocoding-api.open-meteo.com" in uri:
            return {
                "results": [
                    {"name": "Beijing", "country_code": "US", "feature_code": "PPL", "population": 100, "latitude": 30.0, "longitude": -90.0},
                    {"name": "北京", "country_code": "CN", "admin1": "北京市", "feature_code": "PPLC", "population": 21540000, "latitude": 39.9042, "longitude": 116.4074},
                ]
            }
        return {
            "timezone": "Asia/Shanghai",
            "current": {"time": "2026-12-29T12:00", "temperature_2m": 3.5, "apparent_temperature": 0.5, "relative_humidity_2m": 35, "weather_code": 0, "wind_speed_10m": 12},
            "daily": {"time": ["2026-12-29"], "weather_code": [0], "temperature_2m_max": [6], "temperature_2m_min": [-4], "precipitation_probability_max": [0]},
        }

    rows = cs.weather_city("北京市", transport=mock_meteo)
    assert "39.9042" in rows[0][4] or "北京" in rows[0][3]
    rows_ll = cs.weather_city("39.9042,116.4074", transport=mock_meteo)
    assert len(rows_ll) == 1


def test_d2_rail_12306_stations_and_yp_info_fares():
    raw_js = "var station_names ='@bjb|北京北|VAP|beijingbei|bjb|0|0357|北京|||@shh|上海|SHH|shanghai|shh|1|0712|上海|||';"
    st, _ = cs._parse_12306_stations(raw_js)
    assert st["北京北"] == "VAP" and st["beijingbei"] == "VAP" and st["上海"] == "SHH"

    # Decode yp_info_new fare segment: O055300010 -> seat O (second_class), 553.0 元
    fares = cs._decode_12306_yp_info_new("O055300010M0933000059174800002")
    assert fares["second_class"] == 553.0 and fares["first_class"] == 933.0 and fares["business"] == 1748.0


def test_d3_d4_home_assistant_sse_rewrite_and_ezbookkeeping_mcp_fallback():
    # D3: /mcp_server/sse rewritten to /api/mcp
    seen_ha = []

    def mock_ha(uri, headers, body=None, method=None):
        seen_ha.append(uri)
        if uri.endswith("/api/mcp"):
            req = json.loads(body.decode("utf-8"))
            if req["method"] == "initialize":
                return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode()
            if req["method"] == "notifications/initialized":
                return 202, {}, b""
            return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": [{"name": "get_state", "description": "read", "inputSchema": {}}]}}).encode()
        return 200, {}, b"[]"

    cs.home_assistant_sync("http://127.0.0.1:8123/mcp_server/sse", "ha_tok_123", transport_raw=mock_ha)
    assert any(u.endswith("/api/mcp") for u in seen_ha)

    # D4: ezBookkeeping REST 401 -> automatic MCP query_transactions fallback (decimal amount NOT / 100!)
    def mock_ez(uri, headers, body=None, method=None):
        if "/api/v1/transactions/list.json" in uri:
            assert "X-Timezone-Offset" in headers and "X-Timezone-Name" in headers
            return 401, {}, b'{"errorCode":202001}'
        if uri.endswith("/mcp"):
            req = json.loads(body.decode("utf-8"))
            m = req["method"]
            if m == "initialize":
                return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode()
            if m == "notifications/initialized":
                return 202, {}, b""
            if m == "tools/list":
                return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": [{"name": "query_transactions", "description": "Query transactions", "inputSchema": {"type": "object", "properties": {}}}]}}).encode()
            if m == "tools/call":
                payload = {"transactions": [{"id": "t9", "time": "2026-12-28T12:00:00+08:00", "type": "expense", "category": "餐饮", "amount": "38.50", "currency": "USD", "comment": "午餐"}]}
                return 200, {"Content-Type": "application/json"}, json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"content": [{"type": "text", "text": json.dumps(payload)}]}}).encode()
        raise AssertionError(uri)

    ez_rows, _ = cs.ezbookkeeping_sync("http://127.0.0.1:8080", "ez_mcp_tok_123", transport_raw=mock_ez)
    tx_row = next(r for r in ez_rows if r[0] == "ezbookkeeping:tx:t9")
    assert "$38.50" in tx_row[3] and "0.38" not in tx_row[3]


def test_d5_d6_cn_bills_partial_refund_rph_and_multisheet_xlsx(tmp_path):
    # WeChat partial refund keeps net spend (100 - 12.50 = 87.50) and skips full Alipay 退款成功
    wx_csv = tmp_path / "wechat.csv"
    wx_csv.write_text(
        "微信支付账单明细\n"
        "交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注\n"
        "2026-12-20 12:00:00,商户消费,示例超市,日用品,支出,¥100.00,零钱,已退款(￥12.50),wx_001,m1,\n"
        "2026-12-21 12:00:00,商户消费,示例奶茶,奶茶,支出,¥20.00,零钱,退款成功,wx_002,m2,\n",
        encoding="utf-8-sig",
    )
    rows = cs.cn_bills_sync(str(wx_csv))
    tx_rows = [r for r in rows if ":tx:" in r[0]]
    assert len(tx_rows) == 1
    assert "87.50" in tx_rows[0][3] or "87.50" in tx_rows[0][4]

    # <rPh> phonetic runs skipped in _read_xlsx_rows
    rph_ss = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<si><t>支出</t><rPh sb="0" eb="1"><t>PHONETIC</t></rPh></si></sst>'
    )
    xlsx_p = tmp_path / "multi.xlsx"
    xlsx_p.write_bytes(
        _make_xlsx_bytes(
            [
                ("订单", [["订单号", "商品名称", "实付款"], ["TB100000001", "机械键盘", "299.00"]]),
                ("退款", [["订单号", "退款金额", "退款状态"], ["TB100000001", "50.00", "退款成功"]]),
            ],
            shared_extra_xml=rph_ss,
        )
    )
    tb_rows = c1.taobao_sync(cs, str(xlsx_p))
    tb_all = "\n".join(r[4] for r in tb_rows)
    assert "机械键盘" in tb_all and "¥50.00" in tb_all


def test_d7_three_layer_ofd_gbk_aviation_and_eml_attachments_and_multisegment(tmp_path):
    # 3-layer OFD with Doc_0/Attachs/original_invoice.xml containing SAT/CAAC aviation tags + GBK prolog
    aviation_xml = (
        '<?xml version="1.0" encoding="GBK"?>'
        "<EInvoice><Header><ETicketNo>784-1234567890</ETicketNo><FltNo>CZ3101</FltNo>"
        "<DptAirport>CAN</DptAirport><ArrAirport>PEK</ArrAirport>"
        "<TotalTaxIncludedAmount>1280.00</TotalTaxIncludedAmount>"
        "<DomesticInternationalIndicator>D</DomesticInternationalIndicator></Header></EInvoice>"
    )
    ofd_bytes = _make_ofd_bytes(
        attach_xml=aviation_xml,
        text_codes=[(10.0, 20.0, "广州白云"), (40.0, 20.0, "-> 北京大兴")],
    )
    ofd_file = tmp_path / "cz_ticket.ofd"
    ofd_file.write_bytes(ofd_bytes)
    cs_rows = d1.china_southern_sync(cs, str(ofd_file))
    cs_all = "\n".join(r[3] + "\n" + r[4] for r in cs_rows)
    assert "784-****7890" in cs_all and "CZ3101" in cs_all and "1280.00" in cs_all

    # .eml with OFD attachment parsed in meituan + multi-segment flights in ctrip-trips & qunar
    mt_ofd = _make_ofd_bytes(
        attach_xml='<?xml version="1.0" encoding="UTF-8"?><EInvoice><SellerInformation><SellerName>美团示例餐厅</SellerName></SellerInformation><InvoiceNumber>2611000011223344</InvoiceNumber><TaxInclusiveTotalAmount>68.50</TaxInclusiveTotalAmount></EInvoice>'
    )
    msg = email.message.EmailMessage()
    msg["Subject"] = "美团电子发票邮件"
    msg["From"] = "invoice@example.com"
    msg.set_content("请查收附件中的电子发票")
    msg.add_attachment(mt_ofd, maintype="application", subtype="octet-stream", filename="meituan_inv.ofd")
    eml_mt = tmp_path / "meituan_inv.eml"
    eml_mt.write_bytes(msg.as_bytes())
    mt_rows = c2.meituan_sync(cs, str(eml_mt))
    assert any("美团示例餐厅" in r[4] and "¥68.50" in r[4] for r in mt_rows)

    # Multi-segment flight confirmation in ctrip-trips & qunar
    multi_txt = tmp_path / "roundtrip.txt"
    multi_txt.write_text(
        "订单号：CT2026122999887766\n"
        "去程：CA1501 北京首都 → 上海虹桥 起飞时间：2027-01-10 08:00\n"
        "返程：CA1502 上海虹桥 → 北京首都 起飞时间：2027-01-12 18:30\n",
        encoding="utf-8",
    )
    ct_rows = b2.ctrip_trips_sync(cs, str(multi_txt.with_suffix(".html"))) if False else None
    multi_html = tmp_path / "roundtrip.html"
    multi_html.write_text(multi_txt.read_text(encoding="utf-8"), encoding="utf-8")
    ct_rows = b2.ctrip_trips_sync(cs, str(multi_html))
    ct_text = "\n".join(r[3] + r[4] for r in ct_rows)
    assert "CA1501" in ct_text and "CA1502" in ct_text
    qn_rows = d1.qunar_sync(cs, str(multi_txt))
    qn_text = "\n".join(r[4] for r in qn_rows)
    assert "航段 1：CA1501" in qn_text and "航段 2：CA1502" in qn_text


def test_d8_d9_d10_health_phr_huawei_and_keep_upgrades(tmp_path):
    # D8: health-phr iOS 16+ WorkoutStatistics + multi-source StepCount dedup (take max source/day)
    ah_xml = tmp_path / "export.xml"
    ah_xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE HealthData>\n"
        "<HealthData>\n"
        '  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="iPhone" value="4000" startDate="2026-12-20 09:00:00 +0800"/>\n'
        '  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="iPhone" value="1000" startDate="2026-12-20 15:00:00 +0800"/>\n'
        '  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Apple Watch" value="8200" startDate="2026-12-20 18:00:00 +0800"/>\n'
        '  <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="30" startDate="2026-12-20 07:00:00 +0800">\n'
        '    <WorkoutStatistics type="HKQuantityTypeIdentifierActiveEnergyBurned" sum="320.5" unit="kcal"/>\n'
        '    <WorkoutStatistics type="HKQuantityTypeIdentifierDistanceWalkingRunning" sum="5.12" unit="km"/>\n'
        "  </Workout>\n"
        "</HealthData>\n",
        encoding="utf-8",
    )
    hp_rows, _ = cs.health_phr_sync(str(ah_xml))
    hp_all = "\n".join(r[3] + "\n" + r[4] for r in hp_rows)
    assert "8200" in hp_all and "13200" not in hp_all  # max source (Watch 8200), NOT Watch+iPhone sum!
    assert "320" in hp_all and "5.12" in hp_all

    # D9: Huawei Health activityList + sportType int 258 + totalDistance(m->km) + totalTime(ms->min) + samplePoints JSON-string stripping tp=lbs
    hw_file = tmp_path / "huawei_privacy.json"
    hw_file.write_text(
        json.dumps(
            {
                "activityList": [
                    {
                        "startTime": 1766200000000,
                        "sportType": 258,
                        "totalDistance": 5000,
                        "totalTime": 1800000,
                        "totalCalories": 350000,
                    }
                ],
                "samplePoints": [
                    {
                        "startTime": 1766203600000,
                        "key": "steps",
                        "value": json.dumps(
                            [
                                {"tp": "lbs", "lat": 39.987654, "lon": 116.321987},
                                {"tp": "step", "v": 4321},
                            ]
                        ),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    hw_rows = b2.huawei_health_sync(cs, "", str(hw_file))
    hw_text = "\n".join(r[3] + "\n" + r[4] for r in hw_rows)
    assert "户外跑步" in hw_text and "5.00 km" in hw_text and "30.0 分钟" in hw_text and "350 kcal" in hw_text
    assert "39.987654" not in hw_text and "116.321987" not in hw_text

    # D10: Keep Fitness rejects (0,0) & >50 m/s GPS spike + auto-detects meters on running_page JSON
    gpx = tmp_path / "spike.gpx"
    gpx.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1"><trk><type>running</type><trkseg>\n'
        '<trkpt lat="0.0" lon="0.0"><time>2026-12-20T07:00:00+08:00</time></trkpt>\n'
        '<trkpt lat="39.9000" lon="116.4000"><time>2026-12-20T07:00:10+08:00</time></trkpt>\n'
        '<trkpt lat="40.9000" lon="116.4000"><time>2026-12-20T07:00:15+08:00</time></trkpt>\n'  # >111km in 5s spike!
        '<trkpt lat="39.9090" lon="116.4000"><time>2026-12-20T07:06:10+08:00</time></trkpt>\n'  # ~1.00 km valid
        "</trkseg></trk></gpx>\n",
        encoding="utf-8",
    )
    k_gpx_rows = d2.keep_fitness_sync(cs, str(gpx))
    assert "距离：1.00 km" in k_gpx_rows[0][4]

    rp_json = tmp_path / "running_page.json"
    rp_json.write_text(
        json.dumps([{"type": "Run", "distance": 5200, "moving_time": "0:30:00", "start_date_local": "2026-12-21 07:00:00"}]),
        encoding="utf-8",
    )
    k_rp_rows = d2.keep_fitness_sync(cs, str(rp_json))
    assert "距离：5.20 km" in k_rp_rows[0][4]


def test_d11_d12_d13_d14_d15_webdav_rss_stategrid_bilibili_wechat(tmp_path):
    # D11: WebDAV Chinese path percent-encoding, unquote self-dir skip, ignore 404 propstat, 302 CDN hint
    seen_wd = []

    def mock_wd(uri, headers, body=None, method=None):
        seen_wd.append((method, uri))
        if method == "PROPFIND":
            xml = (
                '<?xml version="1.0" encoding="utf-8"?>'
                '<D:multistatus xmlns:D="DAV:">'
                '<D:response><D:href>/dav/%E7%AC%94%E8%AE%B0/</D:href><D:propstat><D:prop><D:resourcetype><D:collection/></D:resourcetype></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
                '<D:response><D:href>/dav/%E7%AC%94%E8%AE%B0/note.md</D:href>'
                '<D:propstat><D:prop><D:getcontentlength>12</D:getcontentlength></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>'
                '<D:propstat><D:prop><D:getlastmodified>bad</D:getlastmodified></D:prop><D:status>HTTP/1.1 404 Not Found</D:status></D:propstat>'
                '</D:response></D:multistatus>'
            ).encode("utf-8")
            return 207, {"Content-Type": "application/xml"}, xml
        if method == "GET":
            return 302, {"Location": "https://cdn.example.com/signed"}, b""
        raise AssertionError((method, uri))

    wd_rows = cs.webdav_drives_sync("http://127.0.0.1:5244/dav/笔记", "", transport_raw=mock_wd)
    assert "%E7%AC%94%E8%AE%B0" in seen_wd[0][1]
    assert any("Proxy" in r[4] or "代理" in r[4] for r in wd_rows)

    # D12: RSSHub ?code=md5(path+key), RDF/RSS 1.0, Atom xhtml, .txt feed list
    rss_urls_seen = []

    def mock_rss(uri, headers, body=None, method=None):
        rss_urls_seen.append(uri)
        atom_xhtml = (
            '<?xml version="1.0" encoding="GBK"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom"><title>TestAtom</title>'
            '<entry><id>e1</id><title>A & B</title><updated>2026-12-28T10:00:00Z</updated>'
            '<content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>XHTML 正文段落</p></div></content>'
            "</entry></feed>"
        ).encode("gb18030")
        return 200, {"Content-Type": "application/atom+xml"}, atom_xhtml

    rss_txt = tmp_path / "feeds.txt"
    rss_txt.write_text("# comment\nhttps://rsshub.example.com/zhihu/hot\n", encoding="utf-8")
    r_rows = cs.rss_feeds_sync(str(rss_txt), secret="mykey123", transport_raw=mock_rss)
    expected_code = hashlib.md5(b"/zhihu/hotmykey123").hexdigest()
    assert f"code={expected_code}" in rss_urls_seen[0]
    assert any("XHTML 正文段落" in r[4] for r in r_rows)

    # D13: state-grid 尖电量/平电量 + CSV preamble skip + read-only sqlite3 DB
    sg_csv = tmp_path / "sg.csv"
    sg_csv.write_text(
        "国家电网导出报表\n导出时间:2026-12-29\n"
        "日期,总用电量,尖电量,峰电量,平电量,谷电量,电费\n"
        "2026-12-28,25.5,2.0,10.0,8.5,5.0,15.30\n",
        encoding="utf-8-sig",
    )
    sg_rows = cs.state_grid_sync(str(sg_csv))
    sg_text = "\n".join(r[4] for r in sg_rows)
    assert "尖" in sg_text and "平" in sg_text

    sg_db = tmp_path / "sgcc.db"
    conn = sqlite3.connect(sg_db)
    conn.execute("CREATE TABLE daily (date TEXT, total_electricity REAL, total_amount REAL, peak_electricity REAL, valley_electricity REAL)")
    conn.execute("INSERT INTO daily VALUES ('2026-12-27', 18.2, 10.5, 9.0, 9.2)")
    conn.commit()
    conn.close()
    sg_db_rows = cs.state_grid_sync(str(sg_db))
    assert any("18.2" in r[4] for r in sg_db_rows)

    # D14: bilibili-shelf top-level folders + items folder_map fix
    bs_file = tmp_path / "bili.json"
    bs_file.write_text(
        json.dumps(
            {
                "folders": [{"id": 101, "title": "科技收藏"}],
                "items": [
                    {
                        "bvid": "BV1xx411c7mD",
                        "title": "深度科普",
                        "folderId": 101,
                        "upperName": "硬核UP",
                        "pubdate": 1766200000,
                        "tags": ["芯片", "AI"],
                        "status": "normal",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    bs_rows = cs.bilibili_shelf_sync(str(bs_file))
    assert len(bs_rows) == 1
    assert "科技收藏" in bs_rows[0][4] and "硬核UP" in bs_rows[0][4]

    # D15: wechat-export WeFlow native JSON, ChatLab v0.0.2 members[], PyWxDump CSV
    wf_json = tmp_path / "weflow.json"
    wf_json.write_text(
        json.dumps(
            {
                "meta": {"kind": "wechat_export"},
                "talker": {"nickname": "研发群"},
                "messages": [{"createTime": 1766200000, "isSend": 1, "senderUsername": "wxid_me", "senderDisplayName": "我", "content": "WeFlow 导出成功"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    wf_rows = cs.archive(str(wf_json))
    assert any("WeFlow 导出成功" in r[4] for r in wf_rows)

    pwd_csv = tmp_path / "pywxdump.csv"
    pwd_csv.write_text("StrTime,StrContent,IsSender,NickName\n2026-12-28 09:00:00,PyWxDump 测试消息,0,张三\n", encoding="utf-8-sig")
    pwd_rows = cs.archive(str(pwd_csv))
    assert any("PyWxDump 测试消息" in r[4] for r in pwd_rows)


def test_d16_social_media_ecommerce_express_and_umetrip_upgrades(tmp_path):
    # xiaoyuzhou-podcast: /podcast/<pid>, /episodes/<id>, og:audio, Next.js 404
    xyz_html = (
        '<html><head><meta property="og:title" content="示例播客单集"/>'
        '<meta property="og:audio" content="https://media.xyzcdn.net/ep1.m4a"/></head><body></body></html>'
    ).encode("utf-8")
    xyz_rows, _ = cs.xiaoyuzhou_podcast_sync(
        "http://www.xiaoyuzhoufm.com/episodes/675abc123def",
        transport_raw=lambda u, h, b=None, m=None: (200, {"Content-Type": "text/html"}, xyz_html),
    )
    assert any("示例播客单集" in r[3] and "ep1.m4a" in r[4] for r in xyz_rows)

    # douban-community: 我的评分 + multi-sheet .xlsx + ", https://" scope delimiter + desktop UA
    db_xlsx = tmp_path / "doufen.xlsx"
    db_xlsx.write_bytes(
        _make_xlsx_bytes(
            [
                ("看过电影", [["标题", "我的评分", "创建时间", "链接"], ["星际穿越", "5", "2026-12-20", "https://movie.douban.com/subject/1889243/"]]),
                ("读过书籍", [["书名", "我的评分", "创建时间", "链接"], ["三体", "5", "2026-12-21", "https://book.douban.com/subject/2567698/"]]),
            ]
        )
    )
    rss_ua = []
    db_rows = b3.douban_community_sync(
        cs,
        f"{db_xlsx}, https://www.douban.com/feed/people/demo/interests",
        transport_raw=lambda u, h, b=None, m=None: (
            rss_ua.append(h.get("User-Agent", "")) or (200, {}, b'<?xml version="1.0"?><rss><channel><item><title>\xe7\x9c\x8b\xe8\xbf\x87\xe6\xb5\x81\xe6\xb5\xaa\xe5\x9c\xb0\xe7\x90\x83</title><link>https://movie.douban.com/subject/26266893/</link></item></channel></rss>')
        ),
    )
    assert len(db_rows) == 3 and "Mozilla/5.0" in rss_ua[0]

    # xiaohongshu-community: xhslink.cn + direct share-text scope
    xhs_rows, _ = b3.xiaohongshu_community_sync(cs, "", "推荐一篇攻略 https://xhslink.cn/AbCdEf123 复制本条信息打开小红书")
    assert len(xhs_rows) == 1 and "xhslink.cn/AbCdEf123" in xhs_rows[0][4]

    # kuaishou: m.chenzhongtech.com + direct share-text scope
    ks_rows = d2.kuaishou_sync(cs, "看看这个视频 https://m.chenzhongtech.com/fw/photo/3x99887766aabb 复制此消息打开快手")
    assert len(ks_rows) == 1 and "3x99887766aabb" in ks_rows[0][4]

    # toutiao: /video/ + DailyHotApi hot/mobileUrl
    tt_json = tmp_path / "dailyhot.json"
    tt_json.write_text(
        json.dumps({"hot_board": [{"id": "74500112233", "title": "今日热点视频", "hot": "980万", "mobileUrl": "https://m.toutiao.com/video/74500112233/"}]}),
        encoding="utf-8",
    )
    tt_rows, _ = d2.toutiao_sync(cs, "", str(tt_json))
    assert "980万" in tt_rows[0][4] and "toutiao.com/video/74500112233" in tt_rows[0][4]

    # bilibili-community: b23.tv param strip + bilibili/toy pv/uv
    bili_json = tmp_path / "bili_d2.json"
    bili_json.write_text(
        json.dumps(
            {
                "watchlist": [{"title": "短链分享", "url": "https://b23.tv/AbCd123?share_source=copy_web&bbid=SECRET&ts=123"}],
                "creator_videos": [{"bvid": "BV1ab411c7mD", "title": "创作者统计", "pv": 12000, "uv": 8500}],
            }
        ),
        encoding="utf-8",
    )
    bc_rows = d2.bilibili_community_sync(cs, str(bili_json))
    bc_all = "\n".join(r[4] for r in bc_rows)
    assert "https://b23.tv/AbCd123" in bc_all and "bbid=SECRET" not in bc_all
    assert "12000" in bc_all and "8500" in bc_all

    # Reflow platform-column filter + bwjoke/jd-order-exporter columns
    reflow_csv = tmp_path / "reflow.csv"
    reflow_csv.write_text(
        "platform,父订单编号,订单号,商品名称,商品数量,快递单号,发票入口,售后入口,付款时间,订单金额\n"
        "jd,JD_PARENT_9988,JD_SUB_1122,机械键盘,2,JDVA00112233,https://inv.jd.com/1,https://as.jd.com/1,2026-12-20 10:00:00,399.00\n"
        "taobao,TB_OTHER_7766,TB_SUB_4455,淘宝商品,1,SF112233445566,,,2026-12-20 10:00:00,99.00\n",
        encoding="utf-8-sig",
    )
    jd_rows = c1.jd_orders_sync(cs, str(reflow_csv))
    jd_all = "\n".join(r[3] + r[4] for r in jd_rows)
    assert "机械键盘" in jd_all and "JDVA00112233" in jd_all and "https://inv.jd.com/1" in jd_all and "https://as.jd.com/1" in jd_all
    assert "淘宝商品" not in jd_all

    # umetrip: raw-byte UTF-8 split fold + VTIMEZONE + Windows TZID + intl UTC Z date preservation
    # Deliberately split a 3-byte UTF-8 Chinese char "京" (\xe4\xba\xac) across CRLF+SPACE fold!
    raw_ics = (
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        b"BEGIN:VTIMEZONE\r\nTZID:CustomTokyo\r\nBEGIN:STANDARD\r\nTZOFFSETTO:+0900\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n"
        b"BEGIN:VEVENT\r\n"
        b"DTSTART;TZID=China Standard Time:20270110T090000\r\n"
        b"SUMMARY:CA1501 \xe5\x8c\x97\xe4\xba\r\n \xac\xe9\xa6\x96\xe9\x83\xbd -> \xe4\xb8\x8a\xe6\xb5\xb7\xe8\x99\xb9\xe6\xa1\xa5\r\n"
        b"END:VEVENT\r\n"
        b"BEGIN:VEVENT\r\n"
        b"DTSTART:20270115T220000Z\r\n"
        b"SUMMARY:UA857 SFO -> PVG\r\n"
        b"LOCATION:SFO\r\n"
        b"END:VEVENT\r\n"
        b"END:VCALENDAR\r\n"
    )
    um_ics = tmp_path / "split_utf8.ics"
    um_ics.write_bytes(raw_ics)
    um_rows = d1.umetrip_sync(cs, str(um_ics))
    um_all = "\n".join(r[3] + "\n" + r[4] for r in um_rows)
    assert "北京首都" in um_all  # Split UTF-8 char reconstructed cleanly!
    # International UTC Z flight from SFO preserves 2027-01-15 instead of shifting to 2027-01-16!
    sfo_row = next(r for r in um_rows if "UA857" in r[3])
    assert "2027-01-15" in sfo_row[3]

    # sf-express: 12-digit legacy SF waybill + Fengchao 6-8 digit locker code masked
    sf_res = c3.sf_express_parse_waybill(cs, "【顺丰速运】您的快件单号 444123456789 已存入西门丰巢快递柜，取件码 39184720，联系13800138000")
    assert sf_res["waybill"] == "444123456789"
    assert sf_res["locker_codes_masked"] == ["[已隐藏，尾号 **20]"]
    assert "39184720" not in sf_res["masked_text"]

    # cainiao: 2-segment shelf codes D8-6, A2-105, 12-304
    for code in ("D8-6", "A2-105", "12-304"):
        cn_res = c3.cainiao_parse_notice(cs, f"【菜鸟驿站】您的圆通包裹 YT1122334455667 已到站，货架号 {code}，请及时领取。")
        assert cn_res["pickup_code_masked"] is True
        assert code not in cn_res["masked_text"]
        alnum_tail = "".join(ch for ch in code if ch.isalnum())[-2:]
        assert alnum_tail in cn_res["pickup_code_display"]

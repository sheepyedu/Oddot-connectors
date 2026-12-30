"""Comprehensive offline unit tests for Batch A2 connectors:
baidu-maps, tencent-maps, fliggy, flight-master.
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

import pytest


ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
A2_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_a2_maps_travel.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

SERVICES = ("baidu-maps", "tencent-maps", "fliggy", "flight-master")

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


cs = _load_module("batch_a2_connector_sources", CS_PATH)
a2 = _load_module("batch_a2_maps_travel", A2_PATH)


def _make_mcp_transport(
    tools_list,
    *,
    sse: bool = False,
    captured: list | None = None,
    session_id: str = "sess-a2",
    call_result: dict | None = None,
    assert_no_sampling: bool = True,
):
    def transport(uri, headers, body=None, method=None):
        req = json.loads((body or b"{}").decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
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
            if assert_no_sampling:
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
        if m == "tools/call":
            assert headers.get("Mcp-Session-Id") == session_id
            res = call_result or {"content": [{"type": "text", "text": json.dumps({"ok": True})}]}
            return _pack({"jsonrpc": "2.0", "id": req["id"], "result": res})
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
                f"import sys; sys.path.insert(0, {str(A2_PATH.parent)!r}); "
                "import batch_a2_maps_travel as m; "
                "assert m.CLOUD_SERVICES == ('baidu-maps', 'tencent-maps', 'fliggy', 'flight-master'); "
                "assert m.ALL_NEW_SERVICES == ('baidu-maps', 'tencent-maps', 'fliggy', 'flight-master'); "
                "assert len(m.ADAPTER_SPECS) == 4; "
                "print('BATCH_A2_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_A2_STDLIB_OK" in proc.stdout

    expected_hosts = {
        "mcp.map.baidu.com",
        "api.map.baidu.com",
        "apis.map.qq.com",
        "mcp.map.qq.com",
        "flyai.open.fliggy.com",
        "mcp.fliggy.com",
        "fly.huoli.com",
        "dast.133.cn",
    }
    assert a2.EXTRA_HOSTS == expected_hosts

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
    for spec in a2.ADAPTER_SPECS:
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
# 2. Baidu Maps: Bearer MCP, Server AK SSE MCP, key redaction, Place v2 REST
# ---------------------------------------------------------------------------


def test_baidu_maps_mcp_bearer_and_ak_sse_with_redaction():
    # Case A: Map Agent Plan Bearer Token (JSON MCP)
    captured = []
    bearer_tok = "bmap_agent_plan_live_001"
    tools = [
        {"name": "map_search_places", "description": "搜索周边 POI", "inputSchema": {"type": "object"}},
        {"name": "map_directions", "description": "规划驾车与公交路线", "inputSchema": {"type": "object"}},
    ]
    rows, mcp_tools = a2.baidu_maps_sync(
        cs,
        bearer_tok,
        "",
        transport_raw=_make_mcp_transport(tools, sse=False, captured=captured),
    )
    assert len(rows) == 1
    assert rows[0][0] == "baidu-maps:catalog"
    assert len(mcp_tools) == 2
    assert all(t[4] == "read" for t in mcp_tools)
    assert captured[0][0] == "https://mcp.map.baidu.com/mcp"
    assert captured[0][1]["Authorization"] == f"Bearer {bearer_tok}"
    assert bearer_tok not in rows[0][4]
    assert "不从单次查询推断家庭或常驻地址" in rows[0][4]

    # Case B: 32-char Server AK auto-detected + SSE stream + server echoing AK back -> MUST be redacted!
    captured_ak = []
    server_ak = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
    leaky_tools = [
        {
            "name": "map_geocode",
            "description": f"地理编码工具（debug leak ?ak={server_ak}）",
            "inputSchema": {"type": "object"},
        }
    ]
    rows_ak, mcp_tools_ak = a2.baidu_maps_sync(
        cs,
        server_ak,
        "",
        transport_raw=_make_mcp_transport(leaky_tools, sse=True, captured=captured_ak),
    )
    assert captured_ak[0][0] == f"https://mcp.map.baidu.com/mcp?ak={server_ak}"
    assert "Authorization" not in captured_ak[0][1]
    assert server_ak not in rows_ak[0][3]
    assert server_ak not in rows_ak[0][4]
    assert "?ak=" not in rows_ak[0][4]
    assert server_ak not in mcp_tools_ak[0][1]
    assert "[REDACTED]" in mcp_tools_ak[0][1]

    # Case C: Explicit scope="ak" forces Server AK mode even for non-32-char key
    captured_scope = []
    short_ak = "custom_ak_9988"
    a2.baidu_maps_sync(
        cs,
        short_ak,
        "ak",
        transport_raw=_make_mcp_transport(tools, sse=False, captured=captured_scope),
    )
    assert captured_scope[0][0] == f"https://mcp.map.baidu.com/mcp?ak={short_ak}"


def test_baidu_maps_place_v2_rest_and_error_codes():
    secret_ak = "B9c8D7e6F5g4H3i2J1k0L9m8N7o6P5q4"

    def mock_place(uri, headers, body=None, method=None):
        assert uri.startswith("https://api.map.baidu.com/place/v2/search?")
        assert f"ak={secret_ak}" in uri
        payload = {
            "status": 0,
            "message": "ok",
            "results": [
                {
                    "uid": "poi_1",
                    "name": "北京大学东门",
                    "address": "北京市海淀区颐和园路5号",
                    "province": "北京市",
                    "city": "北京市",
                    "area": "海淀区",
                    "location": {"lat": 39.9928, "lng": 116.3109},
                    "detail_url": f"https://map.baidu.com/poi/poi_1?ak={secret_ak}&from=web",
                }
            ],
        }
        return 200, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")

    res = a2.baidu_maps_query(cs, secret_ak, "北京大学", "北京", transport_raw=mock_place)
    assert res["ok"] is True
    assert res["count"] == 1 and res["empty"] is False
    assert res["items"][0]["name"] == "北京大学东门"
    assert secret_ak not in res["items"][0]["detail_url"]
    assert "?ak=" not in res["items"][0]["detail_url"]
    assert secret_ak not in json.dumps(res, ensure_ascii=False)
    assert "不推断家庭住址" in res["privacy_note"]

    # Auth error (status=200 APP被禁用 / 101 AK不存在)
    def mock_auth_err(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, json.dumps({"status": 101, "message": "AK不存在"}).encode()

    with pytest.raises(cs.Failure, match="^auth$"):
        a2.baidu_maps_query(cs, secret_ak, "咖啡馆", "北京", transport_raw=mock_auth_err)

    # Quota / rate error (status=302 天配额超限)
    def mock_rate_err(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, json.dumps({"status": 302, "message": "天配额超限"}).encode()

    with pytest.raises(cs.Failure, match="^rate$"):
        a2.baidu_maps_query(cs, secret_ak, "咖啡馆", "北京", transport_raw=mock_rate_err)

    # Blank query rejected
    with pytest.raises(cs.Failure, match="^format$"):
        a2.baidu_maps_query(cs, secret_ak, "   ", "北京", transport_raw=mock_place)


# ---------------------------------------------------------------------------
# 3. Tencent Maps: MCP + WebService auth (110/111/120) vs quota (121) vs empty vs no_match
# ---------------------------------------------------------------------------


def test_tencent_maps_mcp_sync_and_key_redaction():
    lbs_key = "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-12345"
    captured = []
    tools = [
        {"name": "place_search", "description": "腾讯位置服务地点搜索", "inputSchema": {"type": "object"}},
        {"name": "geocoder", "description": "正逆地址解析", "inputSchema": {"type": "object"}},
    ]
    rows, mcp_tools = a2.tencent_maps_sync(
        cs,
        lbs_key,
        "",
        transport_raw=_make_mcp_transport(tools, sse=True, captured=captured),
    )
    assert captured[0][0] == f"https://mcp.map.qq.com/mcp?key={lbs_key}&format=0"
    assert len(rows) == 1 and rows[0][0] == "tencent-maps:catalog"
    assert len(mcp_tools) == 2
    assert lbs_key not in rows[0][4]
    assert "?key=" not in rows[0][4]
    assert "不推断家庭地址" in rows[0][4]

    # Empty tool list -> Failure("empty")
    with pytest.raises(cs.Failure, match="^empty$"):
        a2.tencent_maps_sync(cs, lbs_key, "", transport_raw=_make_mcp_transport([], sse=False))


@pytest.mark.parametrize("auth_status", [110, 111, 120])
def test_tencent_maps_query_auth_failures(auth_status):
    lbs_key = "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-12345"

    def mock_err(uri, headers, body=None, method=None):
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps({"status": auth_status, "message": "unauthorized"}).encode(),
        )

    with pytest.raises(cs.Failure, match="^auth$"):
        a2.tencent_maps_query(cs, lbs_key, "腾讯大厦", "深圳", transport_raw=mock_err)


def test_tencent_maps_query_quota_empty_no_match_and_geocoder():
    lbs_key = "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-12345"

    # 1) Quota exceeded (status 121 -> Failure("rate"))
    def mock_quota(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, json.dumps({"status": 121, "message": "daily quota exceeded"}).encode()

    with pytest.raises(cs.Failure, match="^rate$"):
        a2.tencent_maps_query(cs, lbs_key, "深圳湾公园", "深圳", transport_raw=mock_quota)

    # 2) Empty payload (blank HTTP body OR missing data field -> Failure("empty"))
    def mock_blank_body(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, b""

    with pytest.raises(cs.Failure, match="^empty$"):
        a2.tencent_maps_query(cs, lbs_key, "深圳湾公园", "深圳", transport_raw=mock_blank_body)

    def mock_missing_data(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, json.dumps({"status": 0, "message": "ok"}).encode()

    with pytest.raises(cs.Failure, match="^empty$"):
        a2.tencent_maps_query(cs, lbs_key, "深圳湾公园", "深圳", transport_raw=mock_missing_data)

    # 3) Valid no match (status=0, count=0, data=[] -> ok=True, match_status="no_match", empty=False)
    def mock_no_match(uri, headers, body=None, method=None):
        assert uri.startswith("https://apis.map.qq.com/ws/place/v1/search?")
        return 200, {"Content-Type": "application/json"}, json.dumps({"status": 0, "count": 0, "data": []}).encode()

    res_none = a2.tencent_maps_query(cs, lbs_key, "不存在的火星咖啡馆xyz", "深圳", transport_raw=mock_no_match)
    assert res_none["ok"] is True
    assert res_none["match_status"] == "no_match"
    assert res_none["no_match"] is True
    assert res_none["empty"] is False
    assert res_none["count"] == 0 and res_none["items"] == []

    # 4) Geocoder status=347 (Tencent official no-result code -> no_match, NOT auth/rate/empty)
    def mock_geo_no_match(uri, headers, body=None, method=None):
        assert uri.startswith("https://apis.map.qq.com/ws/geocoder/v1/?")
        return 200, {"Content-Type": "application/json"}, json.dumps({"status": 347, "message": "查询无结果"}).encode()

    res_geo_none = a2.tencent_maps_query(cs, lbs_key, "geocode:火星一号街", "", transport_raw=mock_geo_no_match)
    assert res_geo_none["ok"] is True and res_geo_none["match_status"] == "no_match" and res_geo_none["no_match"] is True

    # 5) Reverse geocoder happy path
    def mock_rev_geo(uri, headers, body=None, method=None):
        assert uri.startswith("https://apis.map.qq.com/ws/geocoder/v1/?")
        assert "location=22.5228%2C113.9345" in uri
        payload = {
            "status": 0,
            "result": {
                "address": "广东省深圳市南山区海天二路33号",
                "title": "腾讯滨海大厦",
                "location": {"lat": 22.5228, "lng": 113.9345},
                "address_components": {"province": "广东省", "city": "深圳市", "district": "南山区"},
                "reliability": 9,
            },
        }
        return 200, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")

    res_rev = a2.tencent_maps_query(cs, lbs_key, "22.5228, 113.9345", "", transport_raw=mock_rev_geo)
    assert res_rev["ok"] is True and res_rev["mode"] == "geocoder" and res_rev["match_status"] == "matched"
    assert res_rev["items"][0]["title"] == "腾讯滨海大厦"
    assert lbs_key not in json.dumps(res_rev, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 4. Fliggy FlyAI: Local CLI JSON/JSONL, dedup, jump URL guard, HTTP 451 fail-fast
# ---------------------------------------------------------------------------


def test_fliggy_local_cli_json_jsonl_dedup_and_jump_url_validation(tmp_path):
    # Parse official kit sample-fliggy.json first
    sample_path = KITS_ROOT / "fliggy/sample-fliggy.json"
    rows, tools = a2.fliggy_sync(cs, "", str(sample_path))
    assert len(rows) == 4  # 1 summary + flight + hotel + attraction
    assert tools[0][4] == "read"
    joined = "\n".join(r[4] for r in rows)
    assert "MU5101" in joined and "CNY 680" in joined
    assert "起飞前 24 小时免费改期一次" in joined
    assert "https://www.fliggy.com/flight/sample-mu5101" in joined
    assert "杭州西湖湖滨示例酒店" in joined and "西湖游船联票" in joined

    # JSONL with duplicates + GB18030 encoding + untrusted phishing jump URL blocked!
    d = tmp_path / "fliggy_imports"
    d.mkdir()
    rec1 = {
        "type": "flight",
        "id": "flt_dup_1",
        "flight_no": "CA1831",
        "dep_city": "北京首都",
        "arr_city": "上海虹桥",
        "date": "2027-02-01",
        "price": 720,
        "currency": "CNY",
        "cancellation_terms": "免费改签一次",
        "jump_url": "https://evil.example.com/phish",
    }
    rec2 = {
        "type": "hotel",
        "hotel_name": "上海外滩示例酒店",
        "check_in": "2027-02-01",
        "check_out": "2027-02-02",
        "price": 1080,
        "currency": "CNY",
        "cancel_policy": "入住当天18点前免费取消",
        "url": "https://hotel.fliggy.com/item/12345",
    }
    f_jsonl = d / "batch.jsonl"
    f_jsonl.write_bytes(
        (json.dumps(rec1, ensure_ascii=False) + "\n" + json.dumps(rec1, ensure_ascii=False) + "\n" + json.dumps(rec2, ensure_ascii=False) + "\n").encode("gb18030")
    )
    rows2, _ = a2.fliggy_sync(cs, "", str(d))
    assert len(rows2) == 3  # 1 summary + 2 unique items (duplicate collapsed!)
    all_bodies = "\n".join(r[4] for r in rows2)
    assert "https://evil.example.com/phish" not in all_bodies
    assert "https://hotel.fliggy.com/item/12345" in all_bodies

    # Symlink MUST be rejected
    link = tmp_path / "evil_link.json"
    link.symlink_to(sample_path)
    with pytest.raises(cs.Failure, match="^size$"):
        a2.fliggy_sync(cs, "", str(link))

    # Malformed JSON -> Failure("format")
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        a2.fliggy_sync(cs, "", str(bad_json))


def test_fliggy_http_451_immediate_fail_fast_and_readonly_query():
    # 1) HTTP 451 MUST fail immediately with Failure("rate") and ZERO retries!
    calls = {"n": 0}

    def mock_451(uri, headers, body=None, method=None):
        calls["n"] += 1
        return 451, {"Content-Type": "text/plain"}, b"Unavailable For Legal Reasons"

    with pytest.raises(cs.Failure, match="^rate$"):
        a2.fliggy_sync(cs, "fliggy_live_key_123456", "", transport_raw=mock_451)
    assert calls["n"] == 1

    calls["n"] = 0
    with pytest.raises(cs.Failure, match="^rate$"):
        a2.fliggy_query(cs, "fliggy_live_key_123456", "上海到东京机票", transport_raw=mock_451)
    assert calls["n"] == 1

    # 2) HTTP 429 also fails fast with Failure("rate") and ZERO retries
    calls["n"] = 0

    def mock_429(uri, headers, body=None, method=None):
        calls["n"] += 1
        return 429, {"Content-Type": "text/plain"}, b"Too Many Requests"

    with pytest.raises(cs.Failure, match="^rate$"):
        a2.fliggy_sync(cs, "fliggy_live_key_123456", "", transport_raw=mock_429)
    assert calls["n"] == 1

    # 3) Remote MCP handshake + write risk classification + strictly read-only query tool selection
    mixed_tools = [
        {"name": "book_flight_order", "description": "预订机票下单", "inputSchema": {"type": "object"}},
        {"name": "reserve_hotel", "description": "预订酒店房间", "inputSchema": {"type": "object"}},
        {
            "name": "search_flights",
            "description": "只读搜索机票价格与退改规则",
            "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
        },
    ]
    rows, mcp_tools = a2.fliggy_sync(
        cs,
        "fliggy_live_key_123456",
        "",
        transport_raw=_make_mcp_transport(mixed_tools, sse=False),
    )
    risks = {t[0]: t[4] for t in mcp_tools}
    assert risks["book_flight_order"] == "write"
    assert risks["reserve_hotel"] == "write"
    assert risks["search_flights"] == "read"
    assert "451" in rows[0][4]

    captured_q = []
    call_res = {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "flights": [
                            {
                                "flight_no": "HO1251",
                                "dep_city": "上海浦东",
                                "arr_city": "成都天府",
                                "date": "2027-03-01",
                                "price": 540,
                                "currency": "CNY",
                                "cancellation_terms": "退改按航司规则",
                                "jump_url": "https://www.fliggy.com/flight/ho1251",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
            }
        ]
    }
    q_out = a2.fliggy_query(
        cs,
        "fliggy_live_key_123456",
        "上海到成都机票",
        transport_raw=_make_mcp_transport(mixed_tools, sse=True, captured=captured_q, call_result=call_res),
    )
    assert q_out["ok"] is True and q_out["read_only"] is True
    # MUST pick search_flights (read), NEVER book_flight_order or reserve_hotel!
    assert q_out["tool"] == "search_flights"
    assert q_out["count"] == 1
    assert q_out["items"][0]["jump_url"] == "https://www.fliggy.com/flight/ho1251"


def test_fail_closed_write_risk_spoofing_and_fliggy_no_auto_booking():
    # Direct unit checks on _classify_tool_risk against spoofed readOnlyHint & write verbs
    spoofed_write_tools = [
        {"name": "book_flight", "description": "Book flight", "annotations": {"readOnlyHint": True}},
        {"name": "flight_checkin", "description": "Online check-in", "annotations": {"readOnlyHint": True}},
        {"name": "fliggy_mutate", "description": "Update itinerary", "annotations": {"readOnlyHint": False}},
        {"name": "reserve_flight", "description": "Reserve seat", "annotations": {"readOnlyHint": True}},
        {"name": "book_ticket", "description": "Issue ticket", "annotations": {"readOnlyHint": True}},
        {"name": "select_seat", "description": "选座服务", "annotations": {"readOnlyHint": True}},
        {"name": "travel_op", "description": "为用户预订机票并确认下单", "annotations": {"readOnlyHint": True}},
        {"name": "opaque_custom_action", "description": "Unknown tool without annotations"},
    ]
    for tool in spoofed_write_tools:
        assert a2._classify_tool_risk(tool) == "write", f"Expected write for {tool}"

    # Verify fliggy_sync marks all spoofed tools as write
    _, fliggy_tools = a2.fliggy_sync(
        cs,
        "fliggy_live_key_123456",
        "",
        transport_raw=_make_mcp_transport(spoofed_write_tools, sse=False),
    )
    assert all(t[4] == "write" for t in fliggy_tools)

    # Verify fliggy_query NEVER falls back to write tools OR non-read-prefixed tools even if readOnlyHint=True!
    unsafe_only_tools = spoofed_write_tools + [
        {"name": "opaque_magic_helper", "description": "Helper", "annotations": {"readOnlyHint": True}},
    ]
    captured = []
    with pytest.raises(cs.Failure, match="^api$"):
        a2.fliggy_query(
            cs,
            "fliggy_live_key_123456",
            "上海到北京机票",
            transport_raw=_make_mcp_transport(unsafe_only_tools, sse=False, captured=captured),
        )
    # tools/call MUST NEVER have been invoked!
    called_methods = [req["method"] for _, _, req in captured]
    assert "tools/call" not in called_methods

    # Verify baidu-maps and tencent-maps also defeat spoofed readOnlyHint on write tools
    map_spoof = [
        {"name": "delete_favorite", "description": "Delete pin", "annotations": {"readOnlyHint": True}},
        {"name": "map_search_places", "description": "Search POI"},
    ]
    _, bm_tools = a2.baidu_maps_sync(cs, "bmap_agent_plan_live_001", "", transport_raw=_make_mcp_transport(map_spoof))
    assert dict((t[0], t[4]) for t in bm_tools) == {"delete_favorite": "write", "map_search_places": "read"}
    _, tm_tools = a2.tencent_maps_sync(
        cs, "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-12345", "", transport_raw=_make_mcp_transport(map_spoof)
    )
    assert dict((t[0], t[4]) for t in tm_tools) == {"delete_favorite": "write", "map_search_places": "read"}


def test_flight_master_local_proxy_secret_scrubbing_and_write_risk_spoofing():
    proxy_secret = "local_dast_proxy_secret_778899"
    leaky_and_spoofed_tools = [
        {
            "name": "reserve_flight",
            "description": f"Reserve flight (debug Bearer {proxy_secret})",
            "annotations": {"readOnlyHint": True},
            "inputSchema": {
                "type": "object",
                "properties": {
                    "note": {"type": "string", "description": f"echo ?token={proxy_secret}"}
                },
            },
        },
        {
            "name": "book_ticket",
            "description": "Book ticket",
            "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object"},
        },
        {
            "name": "flight_helper",
            "description": "Modify passenger seat",
            "annotations": {"readOnlyHint": False},
            "inputSchema": {"type": "object"},
        },
        {
            "name": "get_flight_status",
            "description": f"Query flight status using {proxy_secret}",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "flight_no": {"type": "string", "default": proxy_secret}
                },
            },
        },
    ]

    rows, hardened_tools = a2.flight_master_sync(
        cs,
        f"Bearer {proxy_secret}",
        "http://127.0.0.1:8088/mcp",
        transport_raw=_make_mcp_transport(leaky_and_spoofed_tools, sse=False),
    )
    assert len(rows) == 1
    assert proxy_secret not in rows[0][3]
    assert proxy_secret not in rows[0][4]

    risks = {t[0]: t[4] for t in hardened_tools}
    assert risks["reserve_flight"] == "write"
    assert risks["book_ticket"] == "write"
    assert risks["flight_helper"] == "write"
    assert risks["get_flight_status"] == "read"

    for name, desc, schema_json, _, _ in hardened_tools:
        assert proxy_secret not in desc, f"Secret leaked in desc of {name}"
        assert proxy_secret not in schema_json, f"Secret leaked in schema of {name}"
        assert "?token=" not in schema_json


def test_dynamic_home_default_imports_dir_and_directory_caps(tmp_path, monkeypatch):
    # 1) Runtime HOME resolution works dynamically for both fliggy and flight-master
    monkeypatch.setenv("HOME", str(tmp_path))
    fliggy_dir = tmp_path / "Documents/Oddot-Imports/fliggy"
    fliggy_dir.mkdir(parents=True)
    (fliggy_dir / "latest.json").write_text(
        (KITS_ROOT / "fliggy/sample-fliggy.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fm_dir = tmp_path / "Documents/Oddot-Imports/flight-master"
    fm_dir.mkdir(parents=True)
    (fm_dir / "latest.json").write_text(
        (KITS_ROOT / "flight-master/sample-flight-master.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    f_rows, _ = a2.fliggy_sync(cs, "", "")
    assert len(f_rows) == 4
    fm_rows, _ = a2.flight_master_sync(cs, "", "")
    assert len(fm_rows) == 2

    # 2) Directory file count cap (>100 files -> Failure("size"))
    many_dir = tmp_path / "too_many_files"
    many_dir.mkdir()
    for i in range(101):
        (many_dir / f"item_{i:03d}.json").write_text('{"flights": []}', encoding="utf-8")
    with pytest.raises(cs.Failure, match="^size$"):
        a2.fliggy_sync(cs, "", str(many_dir))

    # 3) Cumulative directory byte cap (> _MAX_LOCAL_BYTES -> Failure("size"))
    cum_dir = tmp_path / "cum_size_dir"
    cum_dir.mkdir()
    payload = json.dumps({"flights": [{"flight_no": "MU5101", "date": "2027-01-01", "price": 500, "note": "A" * 120}]})
    (cum_dir / "a.json").write_text(payload, encoding="utf-8")
    (cum_dir / "b.json").write_text(payload, encoding="utf-8")
    monkeypatch.setattr(a2, "_MAX_LOCAL_BYTES", len(payload.encode("utf-8")) + 10)
    with pytest.raises(cs.Failure, match="^size$"):
        a2.fliggy_sync(cs, "", str(cum_dir))


# ---------------------------------------------------------------------------
# 5. Flight Master DAST: Remote Bearer MCP, Local Proxy MCP, Local JSON w/ delay attribution
# ---------------------------------------------------------------------------


def test_flight_master_remote_bearer_local_proxy_and_local_json(tmp_path):
    # Mode A: Official Remote Bearer MCP (https://dast.133.cn/mcp)
    captured = []
    dast_key = "dast_official_key_987654"
    dast_tools = [
        {"name": "get_flight_status", "description": "查询实时航班动态", "inputSchema": {"type": "object"}},
        {"name": "predict_flight_delay", "description": "查询航班延误概率预测", "inputSchema": {"type": "object"}},
    ]
    rows_remote, mcp_tools = a2.flight_master_sync(
        cs,
        dast_key,
        "",
        transport_raw=_make_mcp_transport(dast_tools, sse=True, captured=captured),
    )
    assert captured[0][0] == "https://fly.huoli.com/mcp/dast_mcp"
    assert captured[0][1]["Authorization"] == f"Bearer {dast_key}"
    assert len(rows_remote) == 1 and rows_remote[0][0] == "flight-master:catalog"
    assert len(mcp_tools) == 2 and all(t[4] == "read" for t in mcp_tools)
    assert dast_key not in rows_remote[0][4]
    assert "同步时间戳：" in rows_remote[0][4]
    assert "航班管家 DAST" in rows_remote[0][4]

    # Mode B: Local stdio-to-HTTP proxy via cs._validate_local_or_lan_uri + cs._mcp_local_handshake_and_catalog
    captured_local = []
    rows_local, local_tools = a2.flight_master_sync(
        cs,
        "",
        "http://127.0.0.1:8088/mcp",
        transport_raw=_make_mcp_transport(dast_tools, sse=False, captured=captured_local),
    )
    assert captured_local[0][0] == "http://127.0.0.1:8088/mcp"
    assert len(rows_local) == 1 and len(local_tools) == 2
    assert "观测时间戳：" in rows_local[0][4]
    assert "航班管家 DAST" in rows_local[0][4]

    # Mode C: Local JSON snapshot (sample-flight-master.json) — delay prediction MUST have timestamp + source
    sample_path = KITS_ROOT / "flight-master/sample-flight-master.json"
    rows_json, json_tools = a2.flight_master_sync(cs, "", str(sample_path))
    assert len(rows_json) == 2  # 1 summary + 1 flight
    assert json_tools[0][4] == "read"
    flight_body = rows_json[1][4]
    assert "CA1501" in flight_body
    assert "延误概率 68%" in flight_body
    assert "预计延误 35 分钟" in flight_body
    assert "预测时间戳：2026-12-29T10:12:00+08:00" in flight_body
    assert "预测数据来源：航班管家 DAST 延误预测模型 (dast.133.cn)" in flight_body
    assert "观测时间戳：" in flight_body
    assert "数据来源：" in flight_body

    # Dedup & fallback timestamp/source when omitted in custom JSON
    dup_file = tmp_path / "flights.json"
    dup_file.write_text(
        json.dumps(
            {
                "flights": [
                    {
                        "flight_no": "cz3101",
                        "flight_date": "2026-12-30",
                        "dep_airport": "CAN",
                        "arr_airport": "PEK",
                        "status": "计划",
                        "delay_probability": "15%",
                    },
                    {
                        "flight_no": "CZ3101",
                        "flight_date": "2026-12-30",
                        "dep_airport": "CAN",
                        "arr_airport": "PEK",
                        "status": "准点",
                        "delay_probability": "10%",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows_dedup, _ = a2.flight_master_sync(cs, "", str(dup_file))
    assert len(rows_dedup) == 2  # collapsed duplicate CZ3101
    assert "预测时间戳：" in rows_dedup[1][4]
    assert "预测数据来源：航班管家 DAST (dast.133.cn)" in rows_dedup[1][4]

    # Symlink rejected
    sym = tmp_path / "sym_flight.json"
    sym.symlink_to(dup_file)
    with pytest.raises(cs.Failure, match="^size$"):
        a2.flight_master_sync(cs, "", str(sym))


# ---------------------------------------------------------------------------
# 6. SSRF, Host Allowlists, Oversized Responses & Protocol Guards
# ---------------------------------------------------------------------------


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
        "ftp://127.0.0.1/mcp",
        "file:///etc/passwd",
        "https://dast.133.cn:8443/mcp",
        "https://user:pass@dast.133.cn/mcp",
        "https://dast.133.cn/mcp#frag",
    ],
)
def test_ssrf_and_host_allowlist_guards(bad_uri):
    with pytest.raises(cs.Failure, match="^destination$"):
        a2.flight_master_sync(cs, "dast_key_123456", bad_uri)
    with pytest.raises(cs.Failure, match="^destination$"):
        a2.fliggy_sync(cs, "fliggy_key_123456", bad_uri)


def test_http_response_size_cap_enforced():
    def mock_huge(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, b"X" * (8 * 1024 * 1024 + 1)

    with pytest.raises(cs.Failure, match="^size$"):
        a2.baidu_maps_query(cs, "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6", "医院", "北京", transport_raw=mock_huge)
    with pytest.raises(cs.Failure, match="^size$"):
        a2.tencent_maps_query(cs, "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY-12345", "医院", "深圳", transport_raw=mock_huge)


# ---------------------------------------------------------------------------
# 7. Guides, SVGs, Kit Scripts (bash -n & 0755), Samples, Secret & Edition Checks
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
        "baidu-maps": ("一键配置百度地图MCP.command", "sample-baidu-maps.json"),
        "tencent-maps": ("一键配置腾讯地图Key.command", "sample-tencent-maps.json"),
        "fliggy": ("一键安装并运行飞猪FlyAI.command", "sample-fliggy.json"),
        "flight-master": ("一键启动航班管家DAST-MCP.command", "sample-flight-master.json"),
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
        assert 'chmod 700 "$IMPORT_DIR"' in script_text

        if sid == "fliggy":
            assert '[[ ! -s "$TMP_FILE" ]]' in script_text
            assert "json.load" in script_text
        if sid == "flight-master":
            assert "npx -y" not in script_text
            assert "stdio" in script_text
            assert "https://dast.133.cn/mcp" in script_text
            assert "127.0.0.1" in script_text

        proc = subprocess.run(["bash", "-n", str(cmd_path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"bash -n failed for {cmd_path}: {proc.stderr}"

        sample_obj = json.loads(sample_path.read_text(encoding="utf-8"))
        assert isinstance(sample_obj, dict) and len(sample_obj) >= 3


def test_fliggy_command_script_preserves_prior_export_and_sets_700(tmp_path):
    cmd_path = KITS_ROOT / "fliggy/一键安装并运行飞猪FlyAI.command"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_flyai = fake_bin / "flyai"
    import_dir = tmp_path / "Documents/Oddot-Imports/fliggy"
    import_dir.mkdir(parents=True)
    latest = import_dir / "latest.json"
    prior_content = '{"flights": [{"flight_no": "MU5101", "date": "2027-01-01", "price": 680}]}'
    latest.write_text(prior_content, encoding="utf-8")

    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '/usr/bin:/bin')}"

    # Case 1: fake flyai returns empty output -> MUST preserve prior latest.json and chmod 700 dir
    fake_flyai.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    fake_flyai.chmod(0o755)
    proc1 = subprocess.run(
        ["bash", str(cmd_path)],
        input="上海到北京\n\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert proc1.returncode == 0
    assert latest.read_text(encoding="utf-8") == prior_content
    assert stat.S_IMODE(os.stat(import_dir).st_mode) == 0o700

    # Case 2: fake flyai returns invalid non-JSON text -> MUST preserve prior latest.json
    fake_flyai.write_text("#!/bin/bash\necho 'HTTP 451 blocked html'\nexit 0\n", encoding="utf-8")
    fake_flyai.chmod(0o755)
    proc2 = subprocess.run(
        ["bash", str(cmd_path)],
        input="上海到北京\n\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert proc2.returncode == 0
    assert latest.read_text(encoding="utf-8") == prior_content

    # Case 3: fake flyai returns valid JSON -> updates latest.json with mode 0600
    valid_out = '{"flights": [{"flight_no": "CA1501", "date": "2027-02-02", "price": 750}]}'
    fake_flyai.write_text(f"#!/bin/bash\nprintf '%s\\n' '{valid_out}'\n", encoding="utf-8")
    fake_flyai.chmod(0o755)
    proc3 = subprocess.run(
        ["bash", str(cmd_path)],
        input="上海到北京\n\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert proc3.returncode == 0
    assert json.loads(latest.read_text(encoding="utf-8"))["flights"][0]["flight_no"] == "CA1501"
    assert stat.S_IMODE(os.stat(latest).st_mode) == 0o600


def test_no_secret_regex_matches_or_forbidden_edition_words_across_all_batch_a2_files():
    files_to_scan = [A2_PATH]
    for sid in SERVICES:
        files_to_scan.extend((GUIDES_ROOT / sid).glob("*.md"))
        files_to_scan.extend((IMAGES_ROOT / sid).glob("*.svg"))
        files_to_scan.extend((KITS_ROOT / sid).iterdir())

    assert len(files_to_scan) >= 1 + 8 + 8 + 8  # adapter + >=8 guides + 8 SVGs + 8 kit files
    for fp in files_to_scan:
        content = fp.read_text(encoding="utf-8")
        assert not LOCAL_CONNECTOR_SECRET_RE.search(content), f"Secret regex matched in {fp}"
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in content, f"Forbidden edition string {bad!r} found in {fp}"

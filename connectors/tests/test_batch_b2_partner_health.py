"""Comprehensive offline unit tests for Batch B2 Oddot connectors:
smzdm, huawei-health, rail-12306-trips, ctrip-trips.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import os
import re
import stat
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
B2_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_b2_partner_health.py"
GUIDES_DIR = ROOT / "macOS/Resources/SourceGuides"
SVG_DIR = ROOT / "macOS/Resources/GuideImages"
KITS_DIR = ROOT / "macOS/Tools/Exchange/kits"

B2_IDS = ("smzdm", "huawei-health", "rail-12306-trips", "ctrip-trips")

FORBIDDEN_EDITION_STRINGS = (
    "国内版",
    "国际版",
    "海外版",
    "DeepSeek版",
    "Codex版",
    "CN Edition",
    "Global Edition",
)

LOCAL_CONNECTOR_SECRET_RE = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY"
    r"|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}"
    r"|(?:password|token|api[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{10,}"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("b2_test_connector_sources", CS_PATH)
b2 = _load_module("batch_b2_partner_health", B2_PATH)


def _make_mcp_mock(tools_list, *, call_handler=None, captured=None):
    def mock_raw(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            assert "sampling" not in (req.get("params", {}).get("capabilities") or {})
            return (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "sess-b2"},
                json.dumps(
                    {"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}
                ).encode("utf-8"),
            )
        if m == "notifications/initialized":
            assert headers.get("Mcp-Session-Id") == "sess-b2"
            return 202, {}, b""
        if m == "tools/list":
            assert headers.get("Mcp-Session-Id") == "sess-b2"
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools_list}}).encode("utf-8"),
            )
        if m == "tools/call":
            assert headers.get("Mcp-Session-Id") == "sess-b2"
            result = (
                call_handler(req["params"])
                if call_handler is not None
                else {"content": [{"type": "text", "text": "[]"}]}
            )
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode("utf-8"),
            )
        raise AssertionError(f"Unexpected MCP method: {m}")

    return mock_raw


# ---------------------------------------------------------------------------
# 1. Isolated Python 3.12 -I -S -B import & metadata spec checks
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
                f"import sys; sys.path.insert(0, {str(B2_PATH.parent)!r}); "
                "import batch_b2_partner_health as m; "
                "assert m.EXTRA_HOSTS == {'gw-openapi.zhidemai.com', 'ai.zhidemai.com', 'openapi.zhidemai.com', 'health-api.cloud.huawei.com'}; "
                "assert m.CLOUD_SERVICES == ('smzdm', 'huawei-health'); "
                "assert m.LOCAL_MCP_BRIDGES_ADD == ('rail-12306-trips',); "
                "assert m.ALL_NEW_SERVICES == ('smzdm', 'huawei-health', 'rail-12306-trips', 'ctrip-trips'); "
                "assert len(m.ADAPTER_SPECS) == 4; "
                "print('B2_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "B2_STDLIB_OK" in proc.stdout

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
    for spec in b2.ADAPTER_SPECS:
        assert set(spec.keys()) == required_keys
        seen_ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        blob = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in blob
    assert tuple(seen_ids) == B2_IDS


# ---------------------------------------------------------------------------
# 2. SMZDM: Partner Haina MCP / REST + Price Separation + Local Watchlist
# ---------------------------------------------------------------------------


def test_smzdm_mcp_sync_search_price_separation_and_host_guard():
    deals_payload = {
        "items": [
            {
                "id": "deal-101",
                "title": "索尼 WH-1000XM5 降噪耳机",
                "mall": "京东自营",
                "page_price": 2499,
                "coupon_terms": "满2000减200 + 国补15%",
                "final_price": 1954.15,
                "source_url": "https://www.smzdm.com/p/101/",
                "fetched_at": "2026-12-29T10:00:00+08:00",
            },
            {
                "id": "deal-102",
                "title": "不安全链接测试商品",
                "page_price": 500,
                "coupon_terms": "满400减50",
                "final_price": 450,
                "source_url": "javascript:alert(1)",
                "fetched_at": "2026-12-29T10:05:00+08:00",
            },
        ]
    }
    tools = [
        {
            "name": "search_deals",
            "description": "检索海纳好价",
            "inputSchema": {"type": "object", "properties": {"keyword": {"type": "string"}}},
        },
        {
            "name": "create_alert",
            "description": "创建价格提醒",
            "inputSchema": {"type": "object", "properties": {"keyword": {"type": "string"}}},
        },
    ]
    captured = []
    mock_mcp = _make_mcp_mock(
        tools,
        call_handler=lambda p: {"content": [{"type": "text", "text": json.dumps(deals_payload, ensure_ascii=False)}]},
        captured=captured,
    )

    rows, mcp_tools = b2.smzdm_sync(cs, token="haina_demo_secret_val", scope="降噪耳机", transport_raw=mock_mcp)
    assert rows[0][0] == "smzdm:catalog"
    assert len(rows) == 3  # catalog + 2 items
    risks = {t[0]: t[4] for t in mcp_tools}
    assert risks["search_deals"] == "read"
    assert risks["create_alert"] == "write"

    item1_body = rows[1][4]
    assert "页面标价：¥2499" in item1_body
    assert "优惠券/折扣条件：满2000减200 + 国补15%" in item1_body
    assert "预估到手价：¥1954.15" in item1_body
    assert "来源链接：https://www.smzdm.com/p/101/" in item1_body
    assert "抓取时间：2026-12-29T10:00:00+08:00" in item1_body
    # Unsafe javascript: scheme MUST be stripped!
    assert "javascript:" not in rows[2][4]

    # Direct smzdm_search via MCP
    res = b2.smzdm_search(cs, "haina_demo_secret_val", "降噪耳机", transport_raw=mock_mcp)
    assert res["ok"] is True and res["source"] == "haina-mcp"
    assert len(res["items"]) == 2
    first = res["items"][0]
    assert first["page_price"] == "¥2499"
    assert first["coupon_terms"] == "满2000减200 + 国补15%"
    assert first["final_price"] == "¥1954.15"
    assert first["source_url"] == "https://www.smzdm.com/p/101/"
    assert first["fetched_at"] == "2026-12-29T10:00:00+08:00"
    assert res["items"][1]["source_url"] == ""

    # REST mode via openapi.zhidemai.com
    def mock_rest(uri, headers, body=None, method=None):
        assert uri.startswith("https://openapi.zhidemai.com/")
        assert headers["Authorization"] == "Bearer haina_demo_secret_val"
        return 200, {"Content-Type": "application/json"}, json.dumps(deals_payload, ensure_ascii=False).encode("utf-8")

    rest_res = b2.smzdm_search(
        cs,
        "haina_demo_secret_val",
        "耳机",
        transport_raw=mock_rest,
        endpoint="https://openapi.zhidemai.com/v1/deals/search",
    )
    assert rest_res["source"] == "haina-rest" and len(rest_res["items"]) == 2

    # SSRF / host allowlist & non-http(s) URI scheme guard
    for bad_uri in (
        "https://evil.example.com/mcp",
        "http://ai.zhidemai.com/mcp",
        "http://169.254.169.254/latest",
        "https://127.0.0.1/mcp",
        "file:///etc/passwd",
        "file:///etc/passwd.json",
        "ftp://ai.zhidemai.com/deals",
        "gopher://127.0.0.1:80/_GET",
    ):
        with pytest.raises(cs.Failure, match="^destination$"):
            b2.smzdm_search(cs, "haina_demo_secret_val", "耳机", endpoint=bad_uri)
        with pytest.raises(cs.Failure, match="^destination$"):
            b2.smzdm_sync(cs, token="haina_demo_secret_val", scope=bad_uri)

    # Auth / rate errors
    def mock_401(uri, headers, body=None, method=None):
        return 401, {}, b'{"error":"unauthorized"}'

    def mock_429(uri, headers, body=None, method=None):
        return 429, {}, b'{"error":"rate_limited"}'

    with pytest.raises(cs.Failure, match="^auth$"):
        b2.smzdm_sync(cs, token="haina_demo_secret_val", transport_raw=mock_401)
    with pytest.raises(cs.Failure, match="^rate$"):
        b2.smzdm_sync(cs, token="haina_demo_secret_val", transport_raw=mock_429)
    with pytest.raises(cs.Failure, match="^auth$"):
        b2.smzdm_sync(cs, token="", scope="")

    # SSE MCP response handling
    def mock_sse(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        m = req["method"]
        if m == "initialize":
            frame = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}})
            return 200, {"Content-Type": "text/event-stream", "Mcp-Session-Id": "sse-1"}, f"data: {frame}\n\n".encode()
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            frame = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools}})
            return 200, {"Content-Type": "text/event-stream"}, f"data: {frame}\n\n".encode()
        raise AssertionError(m)

    sse_rows, sse_tools = b2.smzdm_sync(cs, token="haina_demo_secret_val", transport_raw=mock_sse)
    assert sse_rows[0][0] == "smzdm:catalog" and len(sse_tools) == 2

    # Gzip-compressed MCP response handling
    def mock_gzip_mcp(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        m = req["method"]
        if m == "initialize":
            raw = gzip.compress(
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode()
            )
            return 200, {"Content-Type": "application/json", "Content-Encoding": "gzip", "Mcp-Session-Id": "gz-1"}, raw
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            raw = gzip.compress(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools}}).encode())
            return 200, {"Content-Type": "application/json", "Content-Encoding": "gzip"}, raw
        raise AssertionError(m)

    gz_rows, gz_tools = b2.smzdm_sync(cs, token="haina_demo_secret_val", transport_raw=mock_gzip_mcp)
    assert gz_rows[0][0] == "smzdm:catalog" and len(gz_tools) == 2


def test_smzdm_local_watchlist_json_csv_dedup_and_symlink_guard(tmp_path):
    # Bundled sample file parses cleanly
    sample = KITS_DIR / "smzdm/sample-smzdm.json"
    rows, tools = b2.smzdm_sync(cs, token="", scope=str(sample))
    assert tools is None
    assert len(rows) == 3  # summary + 2 items
    combined = "\n".join(r[4] for r in rows)
    assert "页面标价：¥2499" in combined
    assert "预估到手价：¥1954.15" in combined
    assert "满2000减200平台券" in combined

    # GB18030 CSV with duplicate row
    csv_file = tmp_path / "watch.csv"
    csv_text = (
        "商品名称,商城,页面标价,优惠券,到手价,链接,抓取时间\n"
        "机械键盘,京东,699,满500减80,619,https://www.smzdm.com/p/kb1/,2026-12-29 11:00:00\n"
        "机械键盘,京东,699,满500减80,619,https://www.smzdm.com/p/kb1/,2026-12-29 11:05:00\n"
    )
    csv_file.write_bytes(csv_text.encode("gb18030"))
    c_rows, _ = b2.smzdm_sync(cs, scope=str(csv_file))
    assert len(c_rows) == 2  # summary + 1 deduped item

    # Symlink rejection
    link = tmp_path / "link.json"
    link.symlink_to(sample)
    with pytest.raises(cs.Failure, match="^size$"):
        b2.smzdm_sync(cs, scope=str(link))


# ---------------------------------------------------------------------------
# 3. Huawei Health: Multi-Device Same-Day Dedup, Timezone, ZIP & HMS REST
# ---------------------------------------------------------------------------


def test_huawei_health_multi_device_dedup_timezone_and_sample():
    sample = KITS_DIR / "huawei-health/sample-huawei-health.json"
    rows = b2.huawei_health_sync(cs, scope=str(sample))
    by_id = {r[0]: r for r in rows}
    assert "huawei-health:summary" in by_id
    assert "非医疗诊断" in by_id["huawei-health:summary"][4]

    # 2026-12-28: WATCH GT 5 has 4200 + 5100 = 9300, Pura 70 has 6800.
    # MUST be deduplicated to 9300 (NOT 16100 naive sum!).
    day28 = by_id["huawei-health:steps:2026-12-28"]
    assert "步数 9300" in day28[3]
    assert "去重日步数：9300 步（主设备：HUAWEI WATCH GT 5）" in day28[4]
    assert "HUAWEI WATCH GT 5: 9300 步" in day28[4]
    assert "HUAWEI Pura 70: 6800 步" in day28[4]
    assert "16100" not in day28[4]
    assert "原始时区 +08:00" in day28[4]

    # 2026-12-29T00:25:00+08:00 MUST remain 2026-12-29 local natural day (not UTC 2026-12-28!)
    assert "huawei-health:steps:2026-12-29" in by_id
    assert "步数 3150" in by_id["huawei-health:steps:2026-12-29"][3]

    # Sleep and workout entries preserved with non-medical disclaimer
    assert any(k.startswith("huawei-health:sleep:2026-12-28:") for k in by_id)
    assert any(k.startswith("huawei-health:workout:2026-12-28:") for k in by_id)


def test_huawei_health_zip_export_exact_interval_dedup_and_security(tmp_path):
    # Multi-file ZIP export with duplicate segment + negative timezone offset (-05:00)
    zip_path = tmp_path / "huawei_privacy_export.zip"
    steps_json = {
        "steps": [
            {
                "start_time": "2026-12-27T23:30:00-05:00",
                "end_time": "2026-12-27T23:55:00-05:00",
                "device": "HUAWEI WATCH FIT 3",
                "steps": 1200,
            },
            # Exact duplicate interval re-exported -> MUST NOT double count!
            {
                "start_time": "2026-12-27T23:30:00-05:00",
                "end_time": "2026-12-27T23:55:00-05:00",
                "device": "HUAWEI WATCH FIT 3",
                "steps": 1200,
            },
            {
                "start_time": "2026-12-27T10:00:00-05:00",
                "end_time": "2026-12-27T18:00:00-05:00",
                "device": "HUAWEI Mate 60",
                "steps": 5400,
            },
        ]
    }
    workout_csv = (
        "start_time,workout_type,duration_min,distance_km,calories_kcal,device\n"
        "2026-12-27T17:00:00-05:00,骑行,40,12.5,310,HUAWEI WATCH FIT 3\n"
    )
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("health/steps.json", json.dumps(steps_json, ensure_ascii=False))
        zf.writestr("health/workouts.csv", workout_csv)
        zf.writestr("__MACOSX/._steps.json", b"ignored")

    rows = b2.huawei_health_sync(cs, scope=str(zip_path))
    by_id = {r[0]: r for r in rows}
    # 2026-12-27T23:30:00-05:00 stays 2026-12-27 (would be Dec 28 in UTC!)
    assert "huawei-health:steps:2026-12-27" in by_id
    day27 = by_id["huawei-health:steps:2026-12-27"]
    assert "原始时区 -05:00" in day27[4]
    assert "去重日步数：5400 步（主设备：HUAWEI Mate 60）" in day27[4]
    assert "HUAWEI WATCH FIT 3: 1200 步" in day27[4]  # Not 2400!
    assert any(k.startswith("huawei-health:workout:2026-12-27:") for k in by_id)

    # Zip Slip MUST be rejected
    evil_zip = tmp_path / "zip_slip.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.json", json.dumps(steps_json))
    with pytest.raises(cs.Failure, match="^format$"):
        b2.huawei_health_sync(cs, scope=str(evil_zip))

    # Symlink file target MUST be rejected
    sym = tmp_path / "sym.zip"
    sym.symlink_to(zip_path)
    with pytest.raises(cs.Failure, match="^size$"):
        b2.huawei_health_sync(cs, scope=str(sym))

    # Symlink member INSIDE ZIP MUST be rejected
    sym_zip = tmp_path / "sym_inside.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("health/link.json")
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(cs.Failure, match="^size$"):
        b2.huawei_health_sync(cs, scope=str(sym_zip))

    # Corrupt ZIP MUST raise format
    bad_zip = tmp_path / "corrupt.zip"
    bad_zip.write_bytes(b"not-a-zip-archive")
    with pytest.raises(cs.Failure, match="^format$"):
        b2.huawei_health_sync(cs, scope=str(bad_zip))


def test_huawei_health_hms_rest_mock_and_ssrf_guard():
    # 2026-12-28 09:00:00 +08:00 in nanoseconds
    ts_ns = 1798419600000 * 1_000_000
    hms_response = {
        "group": [
            {
                "startTime": 1798387200000,
                "endTime": 1798473599000,
                "timeZone": "+08:00",
                "sampleSet": [
                    {
                        "dataCollectorId": "raw:com.huawei.continuous.steps.delta:WatchGT5",
                        "samplePoints": [
                            {
                                "startTime": ts_ns,
                                "endTime": ts_ns + 3600 * 10**9,
                                "originalDataCollectorId": "raw:com.huawei.continuous.steps.delta:WatchGT5",
                                "value": [{"integerValue": 8200}],
                            },
                            {
                                "startTime": ts_ns,
                                "endTime": ts_ns + 3600 * 10**9,
                                "originalDataCollectorId": "raw:com.huawei.continuous.steps.delta:Pura70",
                                "value": [{"integerValue": 6100}],
                            },
                        ],
                    }
                ],
            }
        ]
    }
    captured = []

    def mock_hms(uri, headers, body=None, method=None):
        captured.append((uri, dict(headers), json.loads(body.decode("utf-8")), method))
        return 200, {"Content-Type": "application/json"}, json.dumps(hms_response).encode("utf-8")

    rows = b2.huawei_health_sync(cs, token="hms_readonly_demo_val", scope="days=7,tz=+08:00", transport_raw=mock_hms)
    assert len(captured) == 1
    uri, hdrs, req_body, method = captured[0]
    assert uri == "https://health-api.cloud.huawei.com/healthkit/v1/sampleSet:polymerize"
    assert method == "POST"
    assert hdrs["Authorization"] == "Bearer hms_readonly_demo_val"
    assert req_body["polymerizeWith"] == [{"dataTypeName": "com.huawei.continuous.steps.delta"}]

    by_id = {r[0]: r for r in rows}
    day_row = next(v for k, v in by_id.items() if k.startswith("huawei-health:steps:"))
    # Multi-device dedup: 8200 (not 14300!)
    assert "去重日步数：8200 步（主设备：WatchGT5）" in day_row[4]
    assert "14300" not in day_row[4]
    assert "非医疗诊断" in day_row[4]

    # SSRF / bad host guard & auth/rate handling
    with pytest.raises(cs.Failure, match="^destination$"):
        b2.huawei_health_sync(cs, token="hms_readonly_demo_val", scope="https://evil.example.com/healthkit")
    with pytest.raises(cs.Failure, match="^destination$"):
        b2.huawei_health_sync(cs, token="hms_readonly_demo_val", scope="http://health-api.cloud.huawei.com/healthkit")
    with pytest.raises(cs.Failure, match="^auth$"):
        b2.huawei_health_sync(
            cs, token="hms_readonly_demo_val", transport_raw=lambda u, h, b=None, m=None: (401, {}, b"{}")
        )
    with pytest.raises(cs.Failure, match="^rate$"):
        b2.huawei_health_sync(
            cs, token="hms_readonly_demo_val", transport_raw=lambda u, h, b=None, m=None: (429, {}, b"{}")
        )


def test_huawei_health_zip_bomb_spoofed_header_and_cumulative_cap(tmp_path, monkeypatch):
    """Zip-Bomb regression: MUST cap actual decompressed bytes (remaining + 1), NOT trust ZIP header file_size!"""
    monkeypatch.setattr(b2, "MAX_LOCAL_FILE_BYTES", 2048)

    # 1) Real high-ratio deflate Zip-Bomb (512 KiB JSON compressed to <1 KiB) -> stops at 2049 bytes & raises size!
    bomb_zip = tmp_path / "deflate_bomb.zip"
    huge_payload = ('{"steps":[{"start_time":"2026-12-28T08:00:00+08:00","steps":100,"pad":"' + ("A" * 524288) + '"}]}').encode()
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("steps.json", huge_payload)
    assert bomb_zip.stat().st_size < 2048  # Compressed zip fits easily under limit, uncompressed is 512 KiB!
    with pytest.raises(cs.Failure, match="^size$"):
        b2.huawei_health_sync(cs, scope=str(bomb_zip))

    # 2) Multi-member cumulative decompressed size exceeds cap (1500 + 1500 > 2048) -> raises size!
    multi_zip = tmp_path / "multi_bomb.zip"
    part = ('{"steps":[{"start_time":"2026-12-28T08:00:00+08:00","steps":100,"pad":"' + ("B" * 1450) + '"}]}').encode()
    with zipfile.ZipFile(multi_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("part1.json", part)
        zf.writestr("part2.json", part)
    with pytest.raises(cs.Failure, match="^size$"):
        b2.huawei_health_sync(cs, scope=str(multi_zip))

    # 3) Spoofed ZIP header file_size=10 on real archive -> rejected cleanly (never succeeds)
    spoof_zip = tmp_path / "spoofed_bomb.zip"
    big_payload = ('{"steps":[{"start_time":"2026-12-28T08:00:00+08:00","steps":100,"pad":"' + ("A" * 4096) + '"}]}').encode()
    with zipfile.ZipFile(spoof_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("steps.json", big_payload)
    raw_bytes = bytearray(spoof_zip.read_bytes())
    real_size_le = struct.pack("<I", len(big_payload))
    fake_size_le = struct.pack("<I", 10)
    assert raw_bytes.count(real_size_le) >= 2
    spoof_zip.write_bytes(bytes(raw_bytes.replace(real_size_le, fake_size_le)))
    with zipfile.ZipFile(spoof_zip, "r") as check_zf:
        assert check_zf.infolist()[0].file_size == 10
    with pytest.raises(cs.Failure, match="^(?:size|format)$"):
        b2.huawei_health_sync(cs, scope=str(spoof_zip))

    # 4) Direct proof that header info.file_size=10 is NOT trusted and fp.read(remaining + 1) enforces cap!
    read_limits = []
    real_open = zipfile.ZipFile.open

    class _FakeOversizedStream:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, n=-1):
            read_limits.append(n)
            return b"X" * n

    tiny_zip = tmp_path / "tiny_header.zip"
    with zipfile.ZipFile(tiny_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("steps.json", b'{"steps":[]}')
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda self, info, mode="r": _FakeOversizedStream())
    try:
        with pytest.raises(cs.Failure, match="^size$"):
            b2.huawei_health_sync(cs, scope=str(tiny_zip))
        assert read_limits == [2049]
    finally:
        monkeypatch.setattr(zipfile.ZipFile, "open", real_open)


def test_huawei_health_hms_rest_tz_utc_and_half_hour_and_malformed_values():
    """Regression: tz=Z (+00:00) must NOT fall back to +08:00 (timedelta(0) falsy bug),
    tz=+05:30 must preserve half-hour offset, and malformed metric values must not crash!
    """
    # 2026-12-28T23:30:00Z -> Dec 28 in UTC (+00:00), but would be Dec 29 in +08:00!
    utc_ts_ms = 1798500600000
    resp_no_tz = {
        "group": [
            {
                "startTime": utc_ts_ms,
                "endTime": utc_ts_ms + 600_000,
                "sampleSet": [
                    {
                        "dataCollectorId": "raw:com.huawei.continuous.steps.delta:WatchUTC",
                        "samplePoints": [
                            {
                                "startTime": utc_ts_ms,
                                "endTime": utc_ts_ms + 600_000,
                                "value": [
                                    {"integerValue": "not_an_int"},
                                    {"fpValue": "NaN"},
                                    {"intValue": 3200},
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    captured_utc = []

    def mock_utc(uri, headers, body=None, method=None):
        captured_utc.append(json.loads(body.decode("utf-8")))
        return 200, {"Content-Type": "application/json"}, json.dumps(resp_no_tz).encode("utf-8")

    rows_utc = b2.huawei_health_sync(cs, token="hms_readonly_demo_val", scope="tz=Z,days=3", transport_raw=mock_utc)
    assert captured_utc[0]["groupByTime"]["timeZone"] == "+00:00"
    by_id_utc = {r[0]: r for r in rows_utc}
    assert "huawei-health:steps:2026-12-28" in by_id_utc
    assert "原始时区 +00:00" in by_id_utc["huawei-health:steps:2026-12-28"][4]
    assert "去重日步数：3200 步" in by_id_utc["huawei-health:steps:2026-12-28"][4]

    # 2026-12-28T18:45:00Z -> 2026-12-29 00:15:00+05:30 (would be Dec 28 23:45 if truncated to +05:00!)
    ist_ts_ms = 1798483500000
    resp_ist = {
        "group": [
            {
                "startTime": ist_ts_ms,
                "endTime": ist_ts_ms + 600_000,
                "sampleSet": [
                    {
                        "dataCollectorId": "raw:com.huawei.continuous.steps.delta:WatchIST",
                        "samplePoints": [
                            {
                                "startTime": ist_ts_ms,
                                "endTime": ist_ts_ms + 600_000,
                                "value": [{"integerValue": 2100}],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    captured_ist = []

    def mock_ist(uri, headers, body=None, method=None):
        captured_ist.append(json.loads(body.decode("utf-8")))
        return 200, {"Content-Type": "application/json"}, json.dumps(resp_ist).encode("utf-8")

    rows_ist = b2.huawei_health_sync(cs, token="hms_readonly_demo_val", scope="tz=+05:30", transport_raw=mock_ist)
    assert captured_ist[0]["groupByTime"]["timeZone"] == "+05:30"
    by_id_ist = {r[0]: r for r in rows_ist}
    assert "huawei-health:steps:2026-12-29" in by_id_ist
    assert "原始时区 +05:30" in by_id_ist["huawei-health:steps:2026-12-29"][4]


# ---------------------------------------------------------------------------
# 4. rail-12306-trips: Refund Precedence Invariant, ID Masking & Local MCP SSRF
# ---------------------------------------------------------------------------


def test_rail_12306_refund_precedence_older_booking_never_resurrects(tmp_path):
    """CRITICAL INVARIANT: Processing an older booking email AFTER a refund email
    MUST NEVER resurrect the refunded trip, even if filename sort or file mtime puts
    the older booking second!
    """
    mail_dir = tmp_path / "mails"
    mail_dir.mkdir()

    # Filename "01_refund.eml" is read FIRST; "02_older_booking.eml" is read SECOND!
    refund_eml = mail_dir / "01_refund.eml"
    refund_eml.write_text(
        "From: 12306@rails.com.cn\n"
        "Subject: 网上购票系统--用户退票通知\n"
        "Date: Mon, 28 Dec 2026 16:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "您已退票成功！订单号：EA99881234。\n"
        "2026年12月30日08:00开 G123次，北京南站开往上海虹桥站。\n",
        encoding="utf-8",
    )
    older_booking_eml = mail_dir / "02_older_booking.eml"
    older_booking_eml.write_text(
        "From: 12306@rails.com.cn\n"
        "Subject: 网上购票系统--用户购票通知\n"
        "Date: Mon, 28 Dec 2026 09:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "您已购票成功！订单号：EA99881234。\n"
        "乘车人：测试旅客（身份证号：11010119900101123X，手机：13812345678）\n"
        "2026年12月30日08:00开 G123次，北京南站开往上海虹桥站，二等座 05车12A号。\n",
        encoding="utf-8",
    )

    # Also test a second order where booking has NO Date header and newer file mtime than refund!
    refund_no_book_date = mail_dir / "03_refund_late_mtime_test.eml"
    refund_no_book_date.write_text(
        "From: 12306@rails.com.cn\n"
        "Subject: 退票成功通知\n"
        "Date: Mon, 28 Dec 2026 14:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号EB55667788，D456次（杭州东站开往南京南站）已退票成功。\n",
        encoding="utf-8",
    )
    booking_no_date = mail_dir / "04_booking_no_date.txt"
    booking_no_date.write_text(
        "购票成功！订单号EB55667788，2026年12月31日10:20开 D456次，杭州东站开往南京南站，一等座 02车03F号。",
        encoding="utf-8",
    )
    # Intentionally set mtime of booking_no_date to 1 hour LATER than refund!
    os.utime(booking_no_date, (1798500000, 1798500000))
    os.utime(refund_no_book_date, (1798440000, 1798440000))

    # Also include an active booked -> changed order (G21 -> G23)
    active_json = mail_dir / "05_changed_order.json"
    active_json.write_text(
        json.dumps(
            [
                {
                    "order_no": "EC44332211",
                    "train_no": "G21",
                    "from_station": "北京南",
                    "to_station": "上海虹桥",
                    "depart_time": "2026-12-31 17:00",
                    "carriage": "03车",
                    "seat": "06A号",
                    "status": "booked",
                    "notified_at": "2026-12-28T08:00:00+08:00",
                },
                {
                    "order_no": "EC44332211",
                    "orig_train_no": "G21",
                    "train_no": "G23",
                    "from_station": "北京南",
                    "to_station": "上海虹桥",
                    "depart_time": "2026-12-31 19:00",
                    "carriage": "08车",
                    "seat": "09F号",
                    "status": "changed",
                    "notified_at": "2026-12-28T11:30:00+08:00",
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows, tools = b2.rail_12306_trips_sync(cs, scope=str(mail_dir))
    assert tools is None
    assert len(rows) == 4  # 1 summary + 3 merged trips (EA99881234, EB55667788, EC44332211)

    summary = rows[0]
    assert "有效 1 · 已退票 2" in summary[3]

    trip_rows = rows[1:]
    all_text = "\n".join(f"{r[0]}\n{r[3]}\n{r[4]}" for r in rows)

    # Check both refunded orders stayed refunded and were NEVER resurrected!
    ea_row = next(r for r in trip_rows if "E****1234" in r[4])
    assert "已退票 (refunded)" in ea_row[4]
    assert "[已退票]" in ea_row[3]
    # Backfilled carriage/seat from older booking preserved while status remains refunded!
    assert "05车" in ea_row[4] and "12A号" in ea_row[4]

    eb_row = next(r for r in trip_rows if "E****7788" in r[4])
    assert "已退票 (refunded)" in eb_row[4]

    ec_row = next(r for r in trip_rows if "E****2211" in r[4])
    assert "已改签 (changed)" in ec_row[4]
    assert "G23" in ec_row[3] and "08车" in ec_row[4]

    # CRITICAL PII & ORDER MASKING: raw order nos, 18-digit ID, mobile phone MUST NEVER leak!
    assert "EA99881234" not in all_text
    assert "EB55667788" not in all_text
    assert "EC44332211" not in all_text
    assert "11010119900101123X" not in all_text
    assert "13812345678" not in all_text


def test_rail_12306_boilerplate_footer_non_refundable_and_pii_masking(tmp_path):
    """Regression: Real 12306 booking footer boilerplate and JSON Non-refundable notes
    MUST NOT misclassify booked tickets as refunded; +86 phones, passports & lowercase orders masked!
    """
    d = tmp_path / "rail_reg"
    d.mkdir()

    # 1) Real 12306 booking email containing boilerplate refund/change reminder footer
    (d / "booking_with_footer.eml").write_text(
        "From: 12306@rails.com.cn\n"
        "Subject: 网上购票系统--用户购票通知\n"
        "Date: Mon, 28 Dec 2026 10:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "尊敬的旅客：您已购票成功！订单号：ea77889900。\n"
        "2026年12月30日09:00开 G105次，北京南站开往上海虹桥站，二等座 03车08F号。\n"
        "乘车人护照号：E98765432，联系电话：+8613812345678。\n"
        "温馨提示：如需办理退票、改签业务，请登录12306官网操作。\n",
        encoding="utf-8",
    )

    # 2) Structured JSON with explicit booked status + "Non-refundable ticket" note
    (d / "non_refundable.json").write_text(
        json.dumps(
            [
                {
                    "order_no": "eb11223344",
                    "train_no": "G201",
                    "from_station": "杭州东",
                    "to_station": "南京南",
                    "depart_time": "2026-12-31 11:00",
                    "status": "booked",
                    "note": "Non-refundable promotional ticket; contact +8613987654321",
                    "notified_at": "2026-12-28T10:30:00+08:00",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 3) Plain text without Subject containing boilerplate refund sentence
    (d / "plain_booking.txt").write_text(
        "您已购票成功！订单号：ec55661122，2026年12月31日14:00开 G303次，北京南站开往青岛北站。\n"
        "如需办理退票、改签业务，请登录12306官网操作。",
        encoding="utf-8",
    )

    rows, tools = b2.rail_12306_trips_sync(cs, scope=str(d))
    assert tools is None
    assert len(rows) == 4  # summary + 3 booked trips
    assert "有效 3 · 已退票 0" in rows[0][3]
    for trip_row in rows[1:]:
        assert "[已出票]" in trip_row[3]
        assert "已出票 (booked)" in trip_row[4]

    all_text = "\n".join(f"{r[0]}\n{r[3]}\n{r[4]}" for r in rows)
    # Lowercase orders, +86 phone, and 9-char passport MUST NEVER leak!
    assert "ea77889900" not in all_text.lower()
    assert "eb11223344" not in all_text.lower()
    assert "ec55661122" not in all_text.lower()
    assert "E****9900" in all_text
    assert "E98765432" not in all_text
    assert "13812345678" not in all_text
    assert "13987654321" not in all_text

    # Non-http(s) URI scheme rejected
    with pytest.raises(cs.Failure, match="^destination$"):
        b2.rail_12306_trips_sync(cs, scope="file:///etc/passwd")


def test_rail_12306_bundled_samples_merge_to_refunded():
    kit_dir = KITS_DIR / "rail-12306-trips"
    rows, tools = b2.rail_12306_trips_sync(cs, scope=str(kit_dir))
    assert tools is None
    assert len(rows) == 2  # summary + 1 merged refunded trip
    assert "有效 0 · 已退票 1" in rows[0][3]
    assert "E****8899" in rows[1][4]
    assert "已退票 (refunded)" in rows[1][4]
    all_text = "\n".join(f"{r[0]}\n{r[3]}\n{r[4]}" for r in rows)
    assert "EA20268899" not in all_text
    assert "11010119900101001X" not in all_text


def test_rail_12306_local_mcp_bridge_and_ssrf_blocking(tmp_path):
    mcp_tools_raw = [
        {"name": "get-tickets", "description": "查询余票与中转换乘", "inputSchema": {"type": "object"}},
        {"name": "get-train-route-stations", "description": "查询经停站", "inputSchema": {"type": "object"}},
    ]
    rows, mcp_tools = b2.rail_12306_trips_sync(
        cs,
        token="",
        scope="http://127.0.0.1:8080/mcp",
        transport_raw=_make_mcp_mock(mcp_tools_raw),
    )
    assert len(rows) == 1
    assert rows[0][0] == "rail-12306-trips:catalog"
    assert "Joooook/12306-mcp" in rows[0][4]
    assert "12306 官方" in rows[0][4]
    assert [t[0] for t in mcp_tools] == ["get-tickets", "get-train-route-stations"]
    assert all(t[4] == "read" for t in mcp_tools)

    # SSRF blocking on public hosts, cloud metadata, link-local, obfuscated IPs
    for bad_uri in (
        "https://evil.example.com/mcp",
        "http://169.254.169.254/mcp",
        "http://100.100.100.200/mcp",
        "http://[fe80::1]:8080/mcp",
        "http://metadata.google.internal/mcp",
        "http://0x7f000001:8080/mcp",
        "http://user:pass@127.0.0.1:8080/mcp",
    ):
        with pytest.raises(cs.Failure, match="^destination$"):
            b2.rail_12306_trips_sync(cs, scope=bad_uri)

    # Symlink rejection
    sym = tmp_path / "sym.eml"
    sym.symlink_to(KITS_DIR / "rail-12306-trips/sample-12306-booking.eml")
    with pytest.raises(cs.Failure, match="^size$"):
        b2.rail_12306_trips_sync(cs, scope=str(sym))

    # GB18030 encoded text notification
    gb_txt = tmp_path / "gb18030_ticket.txt"
    gb_txt.write_bytes(
        "购票成功！订单号：ED10203040，2026年12月31日09:15开 G101次，北京南站开往济南西站，一等座 04车05D号。".encode("gb18030")
    )
    gb_rows, _ = b2.rail_12306_trips_sync(cs, scope=str(gb_txt))
    assert len(gb_rows) == 2
    assert "E****3040" in gb_rows[1][4] and "ED10203040" not in gb_rows[1][4]
    assert "北京南 → 济南西" in gb_rows[1][4]


# ---------------------------------------------------------------------------
# 5. ctrip-trips: Cancellation Precedence, Multi-Format & Order Tail Masking
# ---------------------------------------------------------------------------


def test_ctrip_trips_cancellation_precedence_and_order_tail_masking(tmp_path):
    """CRITICAL INVARIANT: Older confirmed/ticketed confirmations imported AFTER a
    cancellation notice MUST NEVER resurrect the cancelled booking; order numbers
    are strictly masked to tail digits (`****1234`).
    """
    cdir = tmp_path / "ctrip"
    cdir.mkdir()

    # 01_hotel_cancelled.html processed FIRST, 02_hotel_confirmed.eml processed SECOND!
    (cdir / "01_hotel_cancelled.html").write_text(
        "<html><body><h1>携程酒店取消通知</h1>"
        "<p>订单号：2026122999004321</p>"
        "<p>状态：已取消</p>"
        "<p>酒店名称：上海外滩示例酒店</p>"
        "<p>取消时间：2026-12-29 14:30:00</p></body></html>",
        encoding="utf-8",
    )
    (cdir / "02_hotel_confirmed.eml").write_text(
        "From: confirm@ctrip.com\n"
        "Subject: 携程酒店预订确认单\n"
        "Date: Mon, 28 Dec 2026 10:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号：2026122999004321\n"
        "酒店名称：上海外滩示例酒店\n"
        "入住日期：2027-01-05\n"
        "离店日期：2027-01-07\n"
        "房型：江景大床房\n"
        "退改规则：入住当日18:00前免费取消\n"
        "入住人证件号：310101199205051234\n",
        encoding="utf-8",
    )
    # Active flight confirmation (.eml) + changed update (.json)
    (cdir / "03_flight_ticketed.eml").write_text(
        "From: flight@ctrip.com\n"
        "Subject: 携程机票出票成功通知\n"
        "Date: Mon, 28 Dec 2026 11:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号：2026122988006789\n"
        "航班号：CA1501\n"
        "航程：北京首都T3 → 上海虹桥T2\n"
        "起飞时间：2027-01-05 08:30\n"
        "退改规则：起飞前2小时改签费10%\n",
        encoding="utf-8",
    )
    (cdir / "04_flight_changed.json").write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "order_id": "2026122988006789",
                        "category": "flight",
                        "status": "changed",
                        "flight_no": "CA1515",
                        "departure": "北京首都T3",
                        "arrival": "上海虹桥T2",
                        "depart_time": "2027-01-05 11:30",
                        "updated_at": "2026-12-29T09:00:00+08:00",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    # Train ticket (.csv)
    (cdir / "05_train.csv").write_text(
        "订单号,类型,状态,车次,出发,到达,发车时间,退改规则,更新时间\n"
        "2026122977001122,train,ticketed,G7,北京南,上海虹桥,2027-01-08 10:00,开车前按铁路规则退改,2026-12-29T10:00:00+08:00\n",
        encoding="utf-8",
    )

    rows = b2.ctrip_trips_sync(cs, scope=str(cdir))
    assert len(rows) == 4  # summary + 3 merged orders
    assert "有效 2 · 已取消 1" in rows[0][3]

    order_rows = rows[1:]
    hotel_row = next(r for r in order_rows if "****4321" in r[4])
    assert "[已取消]" in hotel_row[3]
    assert "已取消 (cancelled)" in hotel_row[4]
    # Backfilled room type & refund policy from earlier confirmation preserved!
    assert "江景大床房" in hotel_row[4]
    assert "入住当日18:00前免费取消" in hotel_row[4]

    flight_row = next(r for r in order_rows if "****6789" in r[4])
    assert "[已改签]" in flight_row[3]
    assert "CA1515" in flight_row[4] and "2027-01-05 11:30" in flight_row[4]
    assert "起飞前2小时改签费10%" in flight_row[4]

    train_row = next(r for r in order_rows if "****1122" in r[4])
    assert "[已出票]" in train_row[3] and "G7" in train_row[4]

    # Full order IDs and 18-digit ID MUST NEVER leak anywhere!
    all_text = "\n".join(f"{r[0]}\n{r[3]}\n{r[4]}" for r in rows)
    assert "2026122999004321" not in all_text
    assert "2026122988006789" not in all_text
    assert "2026122977001122" not in all_text
    assert "310101199205051234" not in all_text

    # Bundled sample file parses cleanly
    sample_rows = b2.ctrip_trips_sync(cs, scope=str(KITS_DIR / "ctrip-trips/sample-ctrip-trips.json"))
    assert "有效 2 · 已取消 1" in sample_rows[0][3]

    # Network URLs and symlinks MUST be rejected
    with pytest.raises(cs.Failure, match="^destination$"):
        b2.ctrip_trips_sync(cs, scope="https://my.ctrip.com/orders")
    sym = tmp_path / "sym.json"
    sym.symlink_to(KITS_DIR / "ctrip-trips/sample-ctrip-trips.json")
    with pytest.raises(cs.Failure, match="^size$"):
        b2.ctrip_trips_sync(cs, scope=str(sym))

    # Cancellation lock even when an un-timestamped older booking has a NEWER file mtime!
    lock_dir = tmp_path / "ctrip_lock"
    lock_dir.mkdir()
    f_cancel = lock_dir / "a_cancel.html"
    f_cancel.write_text(
        "<html><body>订单号：2026122955008899 酒店名称：杭州西湖示例酒店 状态：已取消 取消时间：2026-12-29 12:00:00</body></html>",
        encoding="utf-8",
    )
    f_old_confirm = lock_dir / "b_old_confirm.html"
    f_old_confirm.write_text(
        "<html><body>订单号：2026122955008899 酒店名称：杭州西湖示例酒店 状态：已确认 房型：行政大床房</body></html>",
        encoding="utf-8",
    )
    os.utime(f_cancel, (1798440000, 1798440000))
    os.utime(f_old_confirm, (1798500000, 1798500000))
    lock_rows = b2.ctrip_trips_sync(cs, scope=str(lock_dir))
    assert len(lock_rows) == 2
    assert "有效 0 · 已取消 1" in lock_rows[0][3]
    assert "已取消 (cancelled)" in lock_rows[1][4]
    assert "行政大床房" in lock_rows[1][4]
    assert "2026122955008899" not in "\n".join(r[4] for r in lock_rows)


def test_ctrip_trips_non_refundable_policy_not_cancelled_and_code_masking(tmp_path):
    """Regression: Valid confirmations with 'cannot be cancelled or refunded' policy text
    MUST stay confirmed; +86 phones, passports, and pickup/check-in/verification codes masked!
    """
    d = tmp_path / "ctrip_reg"
    d.mkdir()

    (d / "valid_non_refundable.eml").write_text(
        "From: confirm@ctrip.com\n"
        "Subject: Ctrip Hotel Booking Confirmation\n"
        "Date: Mon, 28 Dec 2026 11:00:00 +0800\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        "订单号：2026122966001357\n"
        "酒店名称：东京银座示例酒店\n"
        "入住日期：2027-02-01\n"
        "离店日期：2027-02-03\n"
        "房型：高级双床房 入住确认码：994422 验证码：654321\n"
        "退改规则：This booking cannot be cancelled or refunded. 护照号：G12345678 手机：+8613800138000 取票码：AB9988\n",
        encoding="utf-8",
    )

    (d / "valid_json_with_policy.json").write_text(
        json.dumps(
            [
                {
                    "order_id": "2026122966002468",
                    "category": "flight",
                    "status": "confirmed",
                    "flight_no": "MU523",
                    "departure": "上海浦东T1",
                    "arrival": "东京羽田",
                    "depart_time": "2027-02-01 09:15",
                    "note": "Non-refundable fare, cannot be cancelled or refunded",
                    "refund_policy": "不可退票，取票码：XY7766",
                    "updated_at": "2026-12-28T11:30:00+08:00",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = b2.ctrip_trips_sync(cs, scope=str(d))
    assert len(rows) == 3  # summary + 2 confirmed orders
    assert "有效 2 · 已取消 0" in rows[0][3]
    for ord_row in rows[1:]:
        assert "[已确认]" in ord_row[3]
        assert "已确认 (confirmed)" in ord_row[4]

    all_text = "\n".join(f"{r[0]}\n{r[3]}\n{r[4]}" for r in rows)
    for raw_secret in ("2026122966001357", "2026122966002468", "994422", "654321", "AB9988", "XY7766", "G12345678", "13800138000"):
        assert raw_secret not in all_text

    # Non-http(s) URI scheme rejected
    with pytest.raises(cs.Failure, match="^destination$"):
        b2.ctrip_trips_sync(cs, scope="file:///etc/passwd")


# ---------------------------------------------------------------------------
# 6. Guides, SVGs, .command Scripts & Security Hygiene Verification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", B2_IDS)
def test_guides_format_svgs_and_security_hygiene(cid):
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
        gpath = GUIDES_DIR / cid / f"{lang}-human.md"
        assert gpath.is_file(), f"Missing guide: {gpath}"
        text = gpath.read_text(encoding="utf-8")
        parts = text.split("\n\n", 3)
        assert len(parts) >= 3
        title, scope_line, notice_line = parts[0], parts[1], parts[2]
        assert title.startswith("# ") and 1 <= len(title[2:]) <= 60
        assert "\n" not in scope_line and 1 <= len(scope_line) <= 90
        assert notice_line == notice
        assert steps_hdr in text
        assert privacy_hdr in text
        assert f"(../../GuideImages/{cid}/{lang}.svg)" in text
        for step_num in ("1. ", "2. ", "3. ", "4. "):
            assert step_num in text
        # Must NEVER match LocalConnector.checked() secret regex or forbidden edition words!
        assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in text

        # SVG validation
        svg_path = SVG_DIR / cid / f"{lang}.svg"
        assert svg_path.is_file(), f"Missing SVG: {svg_path}"
        svg_text = svg_path.read_text(encoding="utf-8")
        root = ET.fromstring(svg_text)
        assert root.tag.endswith("svg")
        assert root.attrib.get("width") == "940"
        assert root.attrib.get("height") in ("202", "206")
        assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in svg_text


def test_kit_command_scripts_syntax_permissions_and_samples():
    expected_commands = {
        "smzdm": "一键配置什么值得买海纳或导入清单.command",
        "huawei-health": "一键导入华为运动健康导出包.command",
        "rail-12306-trips": "一键导入12306通知邮件或启动社区MCP.command",
        "ctrip-trips": "一键导入携程确认单.command",
    }
    expected_samples = {
        "smzdm": ["sample-smzdm.json"],
        "huawei-health": ["sample-huawei-health.json"],
        "rail-12306-trips": ["sample-12306-booking.eml", "sample-12306-refund.eml"],
        "ctrip-trips": ["sample-ctrip-trips.json"],
    }

    for cid, cmd_name in expected_commands.items():
        cmd_path = KITS_DIR / cid / cmd_name
        assert cmd_path.is_file(), f"Missing command script: {cmd_path}"
        mode = stat.S_IMODE(cmd_path.stat().st_mode)
        assert mode == 0o755, f"Expected 0755 on {cmd_path}, got {oct(mode)}"
        content = cmd_path.read_text(encoding="utf-8")
        assert content.startswith("#!/bin/bash\n")
        assert "set -euo pipefail" in content
        assert f"Oddot-Imports/{cid}" in content
        assert content.count("copy_if_different()") == 1
        assert "-ef" in content
        if cid == "rail-12306-trips":
            assert "ndjson|NDJSON" in content
            assert "1024" in content and "65535" in content
            assert "npx -y" not in content
        if cid == "ctrip-trips":
            assert "ndjson|NDJSON" in content
        assert LOCAL_CONNECTOR_SECRET_RE.search(content) is None
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in content
        proc = subprocess.run(["bash", "-n", str(cmd_path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"bash -n failed for {cmd_path}: {proc.stderr}"

        for sample_name in expected_samples[cid]:
            sp = KITS_DIR / cid / sample_name
            assert sp.is_file(), f"Missing sample: {sp}"
            stext = sp.read_text(encoding="utf-8")
            assert LOCAL_CONNECTOR_SECRET_RE.search(stext) is None
            for bad in FORBIDDEN_EDITION_STRINGS:
                assert bad not in stext

    # Also scan staged adapter source itself for forbidden edition words & secret regex
    adapter_text = B2_PATH.read_text(encoding="utf-8")
    assert LOCAL_CONNECTOR_SECRET_RE.search(adapter_text) is None
    for bad in FORBIDDEN_EDITION_STRINGS:
        assert bad not in adapter_text

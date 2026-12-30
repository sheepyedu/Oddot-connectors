"""Comprehensive offline unit tests for Batch 2 & 3 (all 28 downloadable Oddot connectors)."""

from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADAPTER_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"


def _load_adapter():
    spec = importlib.util.spec_from_file_location("batch23_connector_sources", ADAPTER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_adapter()


def _run_adapter_cli(payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(ADAPTER_PATH)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        check=True,
        timeout=30,
    )
    return json.loads(proc.stdout.decode("utf-8"))


def _make_mcp_mock(tools_list, *, assert_no_sampling=False, captured=None):
    """Build a standard Streamable HTTP MCP mock raw transport."""

    def mock_raw(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            if assert_no_sampling:
                assert "sampling" not in (req.get("params", {}).get("capabilities") or {})
            return (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "sess-b23"},
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode(),
            )
        if m == "notifications/initialized":
            assert headers.get("Mcp-Session-Id") == "sess-b23"
            return 202, {}, b""
        if m == "tools/list":
            assert headers.get("Mcp-Session-Id") == "sess-b23"
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools_list}}).encode(),
            )
        if m == "tools/call":
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": req["id"],
                        "result": {"content": [{"type": "text", "text": "ok"}]},
                    }
                ).encode(),
            )
        raise AssertionError(f"unexpected MCP method: {m}")

    return mock_raw


# ---------------------------------------------------------------------------
# 1. Isolated Python 3.12 stdlib import & 47-service catalog checks
# ---------------------------------------------------------------------------


def test_stdlib_isolated_import_and_91_services():
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(ADAPTER_PATH.parent)!r}); "
                "import connector_sources as m; "
                "assert len(m.SERVICES) == 91; "
                "assert len(set(m.SERVICES)) == 91; "
                "assert len(m.LIVE_MCP) == 6; "
                "assert 'devapi.qweather.com' not in m.HOSTS; "
                "print('BATCH23_STDLIB_91_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH23_STDLIB_91_OK" in proc.stdout

    group1_and_2 = (
        "didi-ride",
        "luckin-coffee",
        "kuaidi100",
        "eastmoney",
        "futu-cloud",
        "qichacha",
        "tianyancha",
        "aqara-home",
        "hellobike-hitch",
        "ctrip-wendao",
        "qweather",
        "zhihu-open",
        "yuque",
        "cubox",
        "neodb",
        "dingtalk",
        "wps365",
    )
    group3_and_4 = (
        "home-assistant",
        "ezbookkeeping",
        "health-phr",
        "webdav-drives",
        "cn-invoices",
        "bilibili-shelf",
        "xiaoyuzhou-podcast",
        "social-snapshots",
        "rss-feeds",
        "finance-local",
        "state-grid",
    )
    assert len(group1_and_2) + len(group3_and_4) == 28
    for svc in group1_and_2:
        assert svc in cs.CLOUD
        assert svc in cs.SERVICES
    cloud_bridges = {"rss-feeds", "home-assistant", "ezbookkeeping", "health-phr", "webdav-drives", "finance-local"}
    for svc in group3_and_4:
        assert svc in cs.SERVICES
        if svc in cloud_bridges:
            assert svc in cs.CLOUD
        else:
            assert svc not in cs.CLOUD

    expected_hosts = {
        "mcp.didichuxing.com",
        "gwmcp.lkcoffee.com",
        "api.kuaidi100.com",
        "mxapi.eastmoney.com",
        "mcp.futunn.com",
        "agent.qcc.com",
        "mcp.tianyancha.com",
        "ai-echo.aqara.cn",
        "agent.aqara.com",
        "hellohitchapi.hellobike.com",
        "wendao-skill-prod.ctrip.com",
        "openapi.zhihu.com",
        "www.yuque.com",
        "cubox.pro",
        "cubox.cc",
        "neodb.social",
        "api.dingtalk.com",
        "openapi.wps.cn",
        "www.xiaoyuzhoufm.com",
    }
    assert expected_hosts.issubset(cs.HOSTS)
    assert "devapi.qweather.com" not in cs.HOSTS


# ---------------------------------------------------------------------------
# 2. SSRF & Local/LAN URI security guard (_validate_local_or_lan_uri)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "uri,allow_public",
    [
        ("http://127.0.0.1:8123/api/mcp", False),
        ("http://localhost:3000/mcp", False),
        ("http://[::1]:8080/mcp", False),
        ("http://10.0.0.5:5244/dav/", False),
        ("http://172.16.10.2:8080/mcp", False),
        ("http://192.168.1.50:8123", False),
        ("http://homeassistant.local:8123/api/states", False),
        ("https://homeassistant.local:8123/api/mcp", False),
        ("https://feeds.example.org/rss.xml", True),
        ("http://127.0.0.1:1200/github/trending", True),
    ],
)
def test_local_or_lan_uri_allows_safe_targets(uri, allow_public):
    p = cs._validate_local_or_lan_uri(uri, allow_public_https=allow_public)
    assert p.scheme in ("http", "https")


@pytest.mark.parametrize(
    "uri,allow_public",
    [
        # Cloud metadata IPv4 & IPv6 link-local MUST ALWAYS be blocked
        ("http://169.254.169.254/latest/meta-data/", False),
        ("https://169.254.169.254/latest/meta-data/", True),
        ("http://169.254.0.1/meta", True),
        ("http://[fe80::1]:8123/api", False),
        ("https://[fe80::1]/api", True),
        ("http://[::ffff:169.254.169.254]/latest/meta-data/", True),
        ("http://100.100.100.200/latest/meta-data/", True),
        ("http://metadata.google.internal/computeMetadata/v1/", True),
        ("http://2852039166/latest/meta-data/", True),
        ("http://0xa9fea9fe/latest/meta-data/", True),
        ("http://0.0.0.0:8123/", False),
        # Non-local plaintext HTTP MUST be blocked even with allow_public_https=True
        ("http://example.com/feed.xml", True),
        ("http://8.8.8.8/feed.xml", True),
        # Public HTTPS blocked when allow_public_https=False
        ("https://example.com/mcp", False),
        # Scheme / fragment / credentials guards
        ("file:///etc/passwd", True),
        ("ftp://127.0.0.1/dav", False),
        ("http://127.0.0.1:8123/api#frag", False),
        ("http://user:pass@127.0.0.1:8123/api", False),
    ],
)
def test_local_or_lan_uri_blocks_ssrf_and_metadata(uri, allow_public):
    with pytest.raises(cs.Failure, match="^destination$"):
        cs._validate_local_or_lan_uri(uri, allow_public_https=allow_public)


def test_fetch_local_raw_enforces_size_limit_and_ssrf(monkeypatch):
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.fetch_local_raw("http://169.254.169.254/latest/meta-data/", {})

    class FakeResp:
        status = 200
        headers = SimpleNamespace(items=lambda: [("Content-Type", "text/plain")])

        def read(self, n=-1):
            return b"A" * 8388609

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(cs.urllib.request, "build_opener", lambda *a, **k: SimpleNamespace(open=lambda req, timeout=20: FakeResp()))
    with pytest.raises(cs.Failure, match="^size$"):
        cs.fetch_local_raw("http://127.0.0.1:8123/api/states", {})


# ---------------------------------------------------------------------------
# 3. Group 1 (1–9): 9 Official Remote MCP Connectors + kuaidi100 SMS parser
# ---------------------------------------------------------------------------


def test_didi_ride_mcp_and_write_risk():
    captured = []
    tools = [
        {"name": "taxi_estimate_price", "description": "估算打车费用", "inputSchema": {"type": "object"}},
        {"name": "taxi_create_order", "description": "叫车下单", "inputSchema": {"type": "object"}},
        {"name": "taxi_cancel_order", "description": "取消打车订单", "inputSchema": {"type": "object"}},
    ]
    rows, mcp_tools = cs._mcp_handshake_and_catalog(
        "didi-ride", "didi_key_123456", "", transport_raw=_make_mcp_mock(tools, captured=captured)
    )
    assert captured[0][0] == "https://mcp.didichuxing.com/mcp-servers?key=didi_key_123456"
    risks = {t[0]: t[4] for t in mcp_tools}
    assert risks == {
        "taxi_estimate_price": "read",
        "taxi_create_order": "write",
        "taxi_cancel_order": "write",
    }
    assert rows[0][0] == "didi-ride:catalog"


def test_luckin_coffee_mcp_disable_sampling_enforced():
    captured = []
    tools = [
        {"name": "menu_search", "description": "搜索咖啡菜单", "inputSchema": {"type": "object"}},
        {"name": "order_create", "description": "下单咖啡", "inputSchema": {"type": "object"}},
    ]
    mock_raw = _make_mcp_mock(tools, assert_no_sampling=True, captured=captured)
    rows, mcp_tools = cs._mcp_handshake_and_catalog("luckin-coffee", "luckin_tok_987654", "", transport_raw=mock_raw)
    assert captured[0][0] == "https://gwmcp.lkcoffee.com/order/user/mcp"
    assert captured[0][1]["Authorization"] == "Bearer luckin_tok_987654"
    assert "sampling" not in captured[0][2]["params"]["capabilities"]
    assert {t[0]: t[4] for t in mcp_tools} == {"menu_search": "read", "order_create": "write"}
    assert rows[0][0] == "luckin-coffee:catalog"

    # Also verify _mcp_rpc strips sampling even if caller accidentally included it
    direct_captured = []
    cs._mcp_rpc(
        "https://gwmcp.lkcoffee.com/order/user/mcp",
        {"Authorization": "Bearer luckin_tok_987654"},
        "initialize",
        params={"protocolVersion": "2025-06-18", "capabilities": {"sampling": {}, "tools": {}}},
        transport_raw=_make_mcp_mock(tools, assert_no_sampling=True, captured=direct_captured),
        disable_sampling=True,
    )
    assert "sampling" not in direct_captured[0][2]["params"]["capabilities"]


def test_kuaidi100_mcp_and_local_sms_parcel_parser():
    captured = []
    tools = [{"name": "query_track", "description": "查询快递物流", "inputSchema": {"type": "object"}}]
    rows, mcp_tools = cs._mcp_handshake_and_catalog(
        "kuaidi100", "kd100_key_abcdef", "", transport_raw=_make_mcp_mock(tools, captured=captured)
    )
    assert captured[0][0] == "https://api.kuaidi100.com/mcp/streamable?key=kd100_key_abcdef"
    assert len(mcp_tools) == 1 and rows[0][0] == "kuaidi100:catalog"

    # 1) Cainiao + SF Express + dash pickup code + mobile number must not confuse tracking number
    r1 = cs.parse_parcel_sms(
        "【菜鸟驿站】您的顺丰快递(运单号SF1234567890123)已到达海淀区知春路甲48号菜鸟驿站，请凭取件码 3-2-1048 领取，咨询电话13800138000。"
    )
    assert r1["ok"] is True
    assert r1["courier"] == "顺丰速运"
    assert r1["pickup_code"] == "3-2-1048"
    assert r1["tracking_number"] == "SF1234567890123"
    assert "菜鸟驿站" in r1["station"] and "知春路" in r1["station"]

    # 2) Fengchao locker + ZTO + numeric tracking number
    r2 = cs.parse_parcel_sms(
        "【丰巢】请凭取件码849201到望京SOHO塔1负一层丰巢快递柜取出您的中通包裹(75812345678901)。"
    )
    assert r2["courier"] == "中通快递"
    assert r2["pickup_code"] == "849201"
    assert r2["tracking_number"] == "75812345678901"
    assert "丰巢快递柜" in r2["station"]

    # 3) JD + multiple pickup codes
    r3 = cs.parse_parcel_sms(
        "【京东快递】您的包裹JD0123456789012已投放至东门智能柜，取件码：A12-3456、A12-3457，如有疑问联系13912345678。"
    )
    assert r3["courier"] == "京东快递"
    assert r3["tracking_number"] == "JD0123456789012"
    assert r3["pickup_codes"] == ["A12-3456", "A12-3457"]
    assert "智能柜" in r3["station"]

    # 4) End-to-end isolated CLI action="parse_parcel_sms"
    cli_out = _run_adapter_cli(
        {
            "kind": "kuaidi100",
            "action": "parse_parcel_sms",
            "text": "【兔喜生活】您的圆通快递已到阳光小区南门兔喜生活超市，凭提货码 5-1-203 取件，单号YT9876543210123。",
        }
    )
    assert cli_out["ok"] is True
    assert cli_out["courier"] == "圆通速递"
    assert cli_out["pickup_code"] == "5-1-203"
    assert cli_out["tracking_number"] == "YT9876543210123"
    assert "兔喜生活超市" in cli_out["station"]


@pytest.mark.parametrize(
    "kind,token,scope,expected_uri,hdr_key,hdr_val,tools_spec,expected_risks",
    [
        (
            "eastmoney",
            "em_secret_123456",
            "",
            "https://mxapi.eastmoney.com/mxds/mcp",
            "em_api_key",
            "em_secret_123456",
            [{"name": "query_stock_news", "description": "查资讯", "inputSchema": {}}],
            {"query_stock_news": "read"},
        ),
        (
            "futu-cloud",
            "futu_tok_123456",
            "",
            "https://mcp.futunn.com/mcp",
            "Authorization",
            "Bearer futu_tok_123456",
            [
                {"name": "get_market_quote", "description": "行情", "inputSchema": {}},
                {"name": "trade_equity", "description": "交易", "inputSchema": {}},
                {"name": "placeOrder", "description": "委托下单", "inputSchema": {}},
                {"name": "cancel_order", "description": "撤单", "inputSchema": {}},
            ],
            {
                "get_market_quote": "read",
                "trade_equity": "write",
                "placeOrder": "write",
                "cancel_order": "write",
            },
        ),
        (
            "qichacha",
            "qcc_tok_123456",
            "",
            "https://agent.qcc.com/mcp/company/stream",
            "Authorization",
            "Bearer qcc_tok_123456",
            [{"name": "search_company", "description": "查企业", "inputSchema": {}}],
            {"search_company": "read"},
        ),
        (
            "tianyancha",
            "tyc_tok_123456",
            "",
            "https://mcp.tianyancha.com/mcp",
            "Authorization",
            "Bearer tyc_tok_123456",
            [{"name": "company_risk_report", "description": "企业风险", "inputSchema": {}}],
            {"company_risk_report": "read"},
        ),
        (
            "aqara-home",
            "aq_tok_123456",
            "",
            "https://ai-echo.aqara.cn/echo/mcp",
            "Authorization",
            "Bearer aq_tok_123456",
            [
                {"name": "list_scenes", "description": "列举场景", "inputSchema": {}},
                {"name": "control_device", "description": "控制设备", "inputSchema": {}},
                {"name": "run_scene", "description": "执行场景", "inputSchema": {}},
                {"name": "unlock_door", "description": "门锁开锁", "inputSchema": {}},
                {"name": "firmware_upgrade", "description": "固件升级", "inputSchema": {}},
            ],
            {
                "list_scenes": "read",
                "control_device": "write",
                "run_scene": "write",
                "unlock_door": "write",
                "firmware_upgrade": "write",
            },
        ),
        (
            "aqara-home",
            "aq_global_123456",
            "global",
            "https://agent.aqara.com/open/mcp",
            "Authorization",
            "Bearer aq_global_123456",
            [{"name": "aqara_scene", "description": "触发场景", "inputSchema": {}}],
            {"aqara_scene": "write"},
        ),
        (
            "hellobike-hitch",
            "hb_raw_token_789",
            "",
            "https://hellohitchapi.hellobike.com/ai-openplatform/mcp",
            "Authorization",
            "hb_raw_token_789",
            [{"name": "query_hitch_route", "description": "查询顺风车路线", "inputSchema": {}}],
            {"query_hitch_route": "read"},
        ),
    ],
)
def test_remaining_official_remote_mcps(
    kind, token, scope, expected_uri, hdr_key, hdr_val, tools_spec, expected_risks
):
    captured = []
    rows, mcp_tools = cs._mcp_handshake_and_catalog(
        kind, token, scope, transport_raw=_make_mcp_mock(tools_spec, captured=captured)
    )
    assert captured[0][0] == expected_uri
    assert captured[0][1][hdr_key] == hdr_val
    assert {t[0]: t[4] for t in mcp_tools} == expected_risks
    assert rows[0][0] == f"{kind}:catalog"


# ---------------------------------------------------------------------------
# 4. Group 1 (10–12): ctrip-wendao, qweather (Ed25519 JWT + API Key), zhihu-open
# ---------------------------------------------------------------------------


def test_ctrip_wendao_sync_and_query_travel(tmp_path):
    rows, mcp_tools = cs.ctrip_wendao_sync("wendao_tok_123456", "北京出发")
    assert len(rows) == 1 and rows[0][0] == "ctrip-wendao:ready"
    assert len(mcp_tools) == 1 and mcp_tools[0][0] == "query_travel" and mcp_tools[0][4] == "read"

    # CLI sync persists mcp_tools table
    out = _run_adapter_cli({"kind": "ctrip-wendao", "root": str(tmp_path), "secret": "wendao_tok_123456", "scope": ""})
    assert out["count"] == 1
    with closing(sqlite3.connect(tmp_path / "ctrip-wendao/snapshot.sqlite3")) as db:
        trows = db.execute("SELECT name, risk FROM mcp_tools").fetchall()
    assert trows == [("query_travel", "read")]

    seen = []

    def mock_raw(uri, headers, body=None, method=None):
        seen.append((uri, dict(headers), json.loads(body.decode("utf-8")), method))
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "data": {
                        "answer": "北京到东京直飞约 3.5 小时，春季建议提前预订。",
                        "items": [{"title": "CA925", "summary": "首都机场 T3 -> 成田"}],
                    }
                },
                ensure_ascii=False,
            ).encode("utf-8"),
        )

    res = cs.ctrip_wendao_query("wendao_tok_123456", "北京去东京航班攻略", transport_raw=mock_raw)
    assert res["ok"] is True
    assert "3.5 小时" in res["answer"]
    assert seen[0][0] == "https://wendao-skill-prod.ctrip.com/api/v1/query"
    assert seen[0][1]["Authorization"] == "Bearer wendao_tok_123456"
    assert seen[0][2] == {"query": "北京去东京航班攻略"}


def test_qweather_host_guard_ed25519_jwt_and_weather_sync():
    # Legacy devapi.qweather.com MUST be strictly forbidden!
    with pytest.raises(cs.Failure, match="^destination$"):
        cs._validate_uri("https://devapi.qweather.com/v7/weather/now?location=101010100")
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.qweather_sync("qw_api_key_123456", "devapi.qweather.com|北京")
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.qweather_sync("qw_api_key_123456", "evil.qweatherapi.com.attacker.com|北京")

    # Build a valid RFC 8032 PKCS#8 Ed25519 private key PEM purely from a deterministic 32-byte seed
    seed = bytes(range(1, 33))
    pkcs8_der = bytes.fromhex("302e020100300506032b657004220420") + seed
    pem = (
        "-----BEGIN PRIVATE KEY-----\n"
        + base64.b64encode(pkcs8_der).decode("ascii")
        + "\n-----END PRIVATE KEY-----\n"
    )
    jwt_token = cs._qweather_sign_ed25519_jwt("PROJ_2026", "KID_ABC", pem, now=1767000000)
    parts = jwt_token.split(".")
    assert len(parts) == 3

    def _b64d(seg):
        return base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4))

    hdr = json.loads(_b64d(parts[0]).decode("utf-8"))
    pld = json.loads(_b64d(parts[1]).decode("utf-8"))
    sig = _b64d(parts[2])
    assert hdr == {"alg": "EdDSA", "kid": "KID_ABC"}
    assert "typ" not in hdr
    assert set(pld.keys()) == {"sub", "iat", "exp"}
    assert "aud" not in pld and "nbf" not in pld
    assert pld["sub"] == "PROJ_2026"
    assert pld["exp"] - pld["iat"] == 900  # Exact 15-minute validity
    assert len(sig) == 64

    # Verify pure-stdlib Ed25519 matches the generated signature bit-for-bit
    expected_sig = cs._ed25519_sign_pem_stdlib(pem, f"{parts[0]}.{parts[1]}".encode("ascii"))
    assert sig == expected_sig

    # Full sync with Ed25519 JWT JSON + city lookup + gzipped weather/now + 3d + alert
    called = []

    def mock_qw(uri, headers, body=None, method=None):
        called.append((uri, dict(headers)))
        if "/geo/v2/city/lookup" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {"code": "200", "location": [{"id": "101010100", "name": "北京", "adm1": "北京市", "country": "中国", "lat": "39.90", "lon": "116.40"}]}
                ).encode(),
            )
        if "/v7/weather/now" in uri:
            gz = gzip.compress(
                json.dumps(
                    {
                        "code": "200",
                        "updateTime": "2026-12-29T10:00+08:00",
                        "now": {"text": "晴", "temp": "5", "feelsLike": "2", "humidity": "32", "windDir": "北风", "windScale": "3"},
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
            )
            return 200, {"Content-Type": "application/json", "Content-Encoding": "gzip"}, gz
        if "/v7/weather/3d" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "code": "200",
                        "daily": [
                            {"fxDate": "2026-12-29", "textDay": "晴", "textNight": "晴", "tempMin": "-4", "tempMax": "6"},
                            {"fxDate": "2026-12-30", "textDay": "多云", "textNight": "阴", "tempMin": "-3", "tempMax": "5"},
                        ],
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        if "/weatheralert/v1/current" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "alerts": [
                            {
                                "id": "alert_wind_1",
                                "headline": "北京市气象台发布大风蓝色预警",
                                "severity": "Minor",
                                "description": "预计阵风 7 级左右。",
                                "issuedTime": "2026-12-29T09:00:00+08:00",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(f"unexpected qweather uri: {uri}")

    jwt_secret_json = json.dumps({"sub": "PROJ_2026", "kid": "KID_ABC", "private_key": pem})
    rows, mcp_tools = cs.qweather_sync(jwt_secret_json, "abc123.re.qweatherapi.com|北京", transport_raw=mock_qw, now=1767000000)
    assert called[0][0].startswith("https://abc123.re.qweatherapi.com/geo/v2/city/lookup?")
    assert called[0][1]["Authorization"].startswith("Bearer ")
    assert {r[0] for r in rows} == {"qweather:forecast:101010100", "qweather:alert:alert_wind_1"}
    assert "大风蓝色预警" in rows[1][3]
    assert mcp_tools[0][0] == "query_weather" and mcp_tools[0][4] == "read"

    # API Key mode + lon,lat skips /geo/v2/city/lookup and uses X-QW-Api-Key
    called.clear()
    qres = cs.qweather_query("plain_qw_api_key_99", "abc123.qweatherapi.com|116.41,39.92", transport_raw=mock_qw)
    assert qres["ok"] is True
    assert not any("/geo/v2/city/lookup" in u for u, _ in called)
    assert called[0][1]["X-QW-Api-Key"] == "plain_qw_api_key_99"


def test_zhihu_open_billboard_and_search():
    seen = []

    def mock_zhihu(uri, headers, body=None, method=None):
        seen.append((uri, dict(headers)))
        if "/openapi/billboard/list" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "data": {
                            "list": [
                                {
                                    "id": "hot_1",
                                    "title": "2026 本地 AI 代理架构演进",
                                    "excerpt": "纯标准库与本地隐私沙箱成为趋势",
                                    "heat_score": "1200 万热度",
                                    "link_url": "https://www.zhihu.com/question/10001",
                                }
                            ]
                        }
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        if "/openapi/search/global" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": "ans_99",
                                    "title": "Python 3.12 纯标准库实战",
                                    "body": "<p>不依赖第三方包也能完成 XML 与加密。</p>",
                                    "url": "https://www.zhihu.com/answer/99",
                                }
                            ]
                        }
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(uri)

    rows, tools = cs.zhihu_open_sync("zh_token_123456", "", transport_raw=mock_zhihu)
    assert seen[0][0] == "https://openapi.zhihu.com/openapi/billboard/list"
    assert seen[0][1]["Authorization"] == "Bearer zh_token_123456"
    assert len(rows) == 1 and "本地 AI 代理" in rows[0][3]
    assert tools[0][0] == "search_zhihu" and tools[0][4] == "read"

    sres = cs.zhihu_open_search("zh_token_123456", "Python 3.12", transport_raw=mock_zhihu)
    assert sres["ok"] is True and sres["count"] == 1
    assert "不依赖第三方包" in sres["items"][0]["excerpt"]


# ---------------------------------------------------------------------------
# 5. Group 2 (13–17): yuque, cubox, neodb, dingtalk, wps365
# ---------------------------------------------------------------------------


def test_yuque_enterprise_host_repos_and_top20_doc_bodies():
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.yuque_sync("yq_tok_123456", "evil.example.com")

    calls = []

    def mock_yuque(uri, headers, body=None, method=None):
        calls.append((uri, dict(headers)))
        assert headers["X-Auth-Token"] == "yq_tok_123456"
        if uri.endswith("/api/v2/user"):
            return 200, {}, json.dumps({"data": {"id": 42, "login": "alice", "name": "Alice"}}).encode()
        if uri.endswith("/api/v2/users/42/repos"):
            return (
                200,
                {},
                json.dumps({"data": [{"namespace": "alice/kb1", "name": "技术手册", "slug": "kb1"}]}).encode(),
            )
        if uri.endswith("/api/v2/repos/alice/kb1/docs"):
            docs = [
                {
                    "id": 100 + i,
                    "slug": f"doc-{i}",
                    "title": f"文档 {i}",
                    "updated_at": f"2026-12-{1 + (i % 28):02d}T10:00:00Z",
                    "description": f"简介 {i}",
                }
                for i in range(25)
            ]
            return 200, {}, json.dumps({"data": docs}).encode()
        if "/api/v2/repos/alice/kb1/docs/doc-" in uri:
            slug = uri.rsplit("/", 1)[-1]
            return 200, {}, json.dumps({"data": {"slug": slug, "body": f"# 完整正文 {slug}"}}, ensure_ascii=False).encode()
        raise AssertionError(uri)

    rows = cs.yuque_sync("yq_tok_123456", "myteam.yuque.com", transport_raw=mock_yuque)
    assert all(u.startswith("https://myteam.yuque.com/api/v2/") for u, _ in calls)
    assert len(rows) == 25
    # Detail endpoint called strictly for top 20 most recently updated docs
    detail_calls = [u for u, _ in calls if "/docs/doc-" in u]
    assert len(detail_calls) == 20
    assert any("完整正文" in r[4] for r in rows)


def test_cubox_local_exports_and_remote_save_bookmark(tmp_path):
    # Mode 1A: Local JSON export
    jfile = tmp_path / "cubox.json"
    jfile.write_text(
        json.dumps(
            {
                "cards": [
                    {
                        "id": "c1",
                        "title": "深入理解 SQLite WAL",
                        "url": "https://sqlite.org/wal.html",
                        "description": "并发读写原理",
                        "highlights": [{"text": "WAL allows concurrent readers", "note": "关键点"}],
                        "tags": ["db", "sqlite"],
                        "createTime": "2026-12-28T10:00:00Z",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows_json, tools_json = cs.cubox_sync("", str(jfile))
    assert tools_json is None and len(rows_json) == 1
    assert "WAL allows concurrent readers" in rows_json[0][4] and "#sqlite" in rows_json[0][4]

    # Mode 1B: Local HTML bookmarks export
    hfile = tmp_path / "cubox.html"
    hfile.write_text(
        '<DL><DT><A HREF="https://python.org" ADD_DATE="1767000000" TAGS="py,docs">Python 官网</A><DD>标准库文档</DL>',
        encoding="utf-8",
    )
    rows_html, _ = cs.cubox_sync("", str(hfile))
    assert len(rows_html) == 1 and "Python 官网" in rows_html[0][3] and "标准库文档" in rows_html[0][4]

    # Mode 2: Remote API Key sync + save_bookmark action
    rows_remote, tools_remote = cs.cubox_sync("cbx_key_998877", "cubox.cc")
    assert len(rows_remote) == 1 and "cubox.cc" in rows_remote[0][3]
    assert len(tools_remote) == 1 and tools_remote[0][0] == "save_bookmark" and tools_remote[0][4] == "write"

    posted = []

    def mock_cubox(uri, headers, body=None, method=None):
        posted.append((uri, json.loads(body.decode("utf-8")), method))
        return 200, {"Content-Type": "application/json"}, json.dumps({"code": 200, "message": "saved"}).encode()

    saved = cs.cubox_save_bookmark(
        "cbx_key_998877",
        url_str="https://docs.python.org/3.12/",
        title="Python 3.12 Docs",
        tags=["python"],
        scope="cubox.cc",
        transport_raw=mock_cubox,
    )
    assert saved["ok"] is True and saved["host"] == "cubox.cc"
    assert posted[0][0] == "https://cubox.cc/c/api/save/cbx_key_998877"
    assert posted[0][1]["type"] == "url" and posted[0][1]["tags"] == ["python"]


def test_neodb_shelves_pagination_and_categories():
    seen = []

    def mock_neodb(uri, headers, body=None, method=None):
        seen.append((uri, dict(headers)))
        assert headers["Authorization"] == "Bearer neodb_tok_123456"
        if "/api/me/shelf/complete?page=1" in uri:
            return (
                200,
                {},
                json.dumps(
                    {
                        "pages": 2,
                        "data": [
                            {
                                "item": {
                                    "uuid": "book_1",
                                    "display_title": "三体",
                                    "category": "book",
                                    "site_url": "https://neodb.social/book/book_1",
                                },
                                "rating_grade": 9,
                                "comment_text": "宏大的科幻史诗",
                                "created_time": "2026-12-20T12:00:00Z",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        if "/api/me/shelf/complete?page=2" in uri:
            return (
                200,
                {},
                json.dumps(
                    {
                        "pages": 2,
                        "data": [
                            {
                                "item": {"uuid": "game_2", "title": "黑神话：悟空", "category": "game"},
                                "rating_grade": 10,
                                "comment_text": "美术顶级",
                                "created_time": "2026-12-21T12:00:00Z",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        if "/api/me/shelf/progress" in uri:
            return (
                200,
                {},
                json.dumps(
                    {
                        "pages": 1,
                        "data": [
                            {
                                "item": {"uuid": "pod_3", "title": "科技早知道", "category": "podcast"},
                                "created_time": "2026-12-22T12:00:00Z",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        return 200, {}, json.dumps({"pages": 1, "data": []}).encode()

    rows = cs.neodb_sync("neodb_tok_123456", "", transport_raw=mock_neodb)
    assert len(rows) == 3
    by_id = {r[0]: r for r in rows}
    assert "书·已完成" in by_id["neodb:complete:book_1"][3] and "评分：9/10" in by_id["neodb:complete:book_1"][4]
    assert "游戏·已完成" in by_id["neodb:complete:game_2"][3]
    assert "播客·进行中" in by_id["neodb:progress:pod_3"][3]


def test_dingtalk_openapi_and_local_jsonl_bridge(tmp_path):
    seen = []

    def mock_dt(uri, headers, body=None, method=None):
        seen.append((uri, dict(headers), method))
        assert headers["x-acs-dingtalk-access-token"] == "dt_access_123456"
        if "/todo/users/union_u1/org/tasks/query" in uri:
            req = json.loads(body.decode("utf-8"))
            if not req.get("nextToken"):
                return (
                    200,
                    {},
                    json.dumps(
                        {
                            "todoCards": [
                                {
                                    "taskId": "t1",
                                    "subject": "评审 Q1 架构方案",
                                    "isDone": False,
                                    "modifiedTime": 1767000000000,
                                }
                            ],
                            "nextToken": "page2",
                        },
                        ensure_ascii=False,
                    ).encode(),
                )
            return (
                200,
                {},
                json.dumps(
                    {"todoCards": [{"taskId": "t2", "subject": "提交周报", "isDone": True, "modifiedTime": 1767003600000}]},
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(uri)

    rows = cs.dingtalk_sync("dt_access_123456", "union_u1", transport_raw=mock_dt)
    assert len(rows) == 2 and {r[0] for r in rows} == {"dingtalk:todo:t1", "dingtalk:todo:t2"}

    # Local bridge JSONL mode
    jl = tmp_path / "dingtalk.jsonl"
    jl.write_text(
        json.dumps({"id": "dt_l1", "title": "本地导出会议纪要", "content": "确认交付节点", "time": "2026-12-28T10:00:00Z"}, ensure_ascii=False),
        encoding="utf-8",
    )
    lrows = cs.dingtalk_sync("", str(jl))
    assert len(lrows) == 1 and "本地导出会议纪要" in lrows[0][3]


def test_wps365_openapi_and_local_cli_snapshot(tmp_path):
    def mock_wps(uri, headers, body=None, method=None):
        assert headers["Authorization"] == "Bearer wps_tok_123456"
        if "/v7/drives?" in uri or uri.endswith("/v7/drives"):
            return (
                200,
                {},
                json.dumps({"data": {"items": [{"id": "drv_1", "name": "个人空间"}]}}, ensure_ascii=False).encode(),
            )
        if "/v7/drives/drv_1/files/0/children" in uri or "/v7/drives/files" in uri:
            return (
                200,
                {},
                json.dumps(
                    {
                        "data": {
                            "items": [
                                {
                                    "id": "f_1",
                                    "name": "年度预算表.xlsx",
                                    "type": "file",
                                    "size": 4096,
                                    "mtime": 1767000000,
                                    "web_url": "https://www.kdocs.cn/l/demo",
                                }
                            ]
                        }
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(uri)

    rows = cs.wps365_sync("wps_tok_123456", "", transport_raw=mock_wps)
    assert len(rows) == 1 and "年度预算表.xlsx" in rows[0][3]

    snap = tmp_path / "wps_cli.jsonl"
    snap.write_text(
        json.dumps({"file_id": "w9", "name": "wps365-cli 快照文档.docx", "summary": "导出摘要", "mtime": 1767000100}, ensure_ascii=False),
        encoding="utf-8",
    )
    lrows = cs.wps365_sync("", str(snap))
    assert len(lrows) == 1 and "wps365-cli 快照文档.docx" in lrows[0][3]


# ---------------------------------------------------------------------------
# 6. Group 3 (18–21): home-assistant, ezbookkeeping, health-phr, webdav-drives
# ---------------------------------------------------------------------------


def test_home_assistant_dual_path_and_fault_tolerance():
    ha_tools = [
        {"name": "get_entity_state", "description": "查询实体状态", "inputSchema": {}},
        {"name": "call_service", "description": "调用 HA 服务控制设备", "inputSchema": {}},
        {"name": "lock_door", "description": "锁门", "inputSchema": {}},
    ]
    mcp_handler = _make_mcp_mock(ha_tools)

    def mock_both(uri, headers, body=None, method=None):
        assert headers["Authorization"] == "Bearer ha_llat_123456"
        if uri.endswith("/api/mcp"):
            return mcp_handler(uri, headers, body, method)
        if uri.endswith("/api/states"):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    [
                        {"entity_id": "light.living_room", "state": "on", "attributes": {"friendly_name": "客厅主灯"}},
                        {"entity_id": "sensor.temp", "state": "23.5", "attributes": {"friendly_name": "客厅温度", "unit_of_measurement": "°C"}},
                    ],
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(uri)

    rows, tools = cs.home_assistant_sync("http://homeassistant.local:8123", "ha_llat_123456", transport_raw=mock_both)
    assert {r[0] for r in rows} == {"home-assistant:catalog", "home-assistant:states"}
    assert "客厅主灯=on" in rows[1][4] and "23.5 °C" in rows[1][4]
    assert {t[0]: t[4] for t in tools} == {"get_entity_state": "read", "call_service": "write", "lock_door": "write"}

    # Fault tolerance: MCP returns 404 (both /api/mcp and /mcp), REST /api/states succeeds -> sync still succeeds!
    def mock_states_only(uri, headers, body=None, method=None):
        if uri.endswith("/api/mcp") or uri.endswith("/mcp"):
            return 404, {}, b"not found"
        return mock_both(uri, headers, body, method)

    rows_only, tools_only = cs.home_assistant_sync("http://192.168.1.20:8123", "ha_llat_123456", transport_raw=mock_states_only)
    assert [r[0] for r in rows_only] == ["home-assistant:states"]
    assert tools_only is None

    # SSRF guard blocks cloud metadata
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.home_assistant_sync("http://169.254.169.254:8123", "ha_llat_123456", transport_raw=mock_both)


def test_ezbookkeeping_mcp_and_transactions_api():
    ebk_tools = [
        {"name": "list_transactions", "description": "查询账目", "inputSchema": {}},
        {"name": "add_transaction", "description": "新增记账", "inputSchema": {}},
        {"name": "delete_transaction", "description": "删除记账", "inputSchema": {}},
    ]
    mcp_handler = _make_mcp_mock(ebk_tools)

    def mock_ebk(uri, headers, body=None, method=None):
        if uri.endswith("/mcp"):
            return mcp_handler(uri, headers, body, method)
        if "/api/v1/transactions/list.json" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "result": {
                            "items": [
                                {
                                    "id": "ebk_1",
                                    "type": 3,
                                    "sourceAmount": 3550,
                                    "time": 1767000000,
                                    "category": {"name": "餐饮"},
                                    "comment": "午餐",
                                },
                                {
                                    "id": "ebk_2",
                                    "type": 2,
                                    "sourceAmount": 1200000,
                                    "time": 1766900000,
                                    "category": {"name": "工资"},
                                    "comment": "12月薪资",
                                },
                            ]
                        }
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(uri)

    rows, tools = cs.ezbookkeeping_sync("http://127.0.0.1:8080", "ebk_tok_123456", transport_raw=mock_ebk)
    assert {t[0]: t[4] for t in tools} == {
        "list_transactions": "read",
        "add_transaction": "write",
        "delete_transaction": "write",
    }
    row_map = {r[0]: r for r in rows}
    assert "ezbookkeeping:catalog" in row_map
    assert "ezbookkeeping:summary" in row_map
    assert "¥35.50" in row_map["ezbookkeeping:tx:ebk_1"][3]
    assert "¥12000.00" in row_map["ezbookkeeping:tx:ebk_2"][3]


def test_health_phr_apple_health_xml_timezone_fix_and_mcp_mode(tmp_path):
    # Mode A: Synthetic Apple Health export.xml testing apple-health-mcp#40 (+0800 midnight boundary!)
    export_xml = tmp_path / "export.xml"
    export_xml.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<HealthData locale="zh_CN">
  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="iPhone" unit="count"
          startDate="2026-12-28 00:30:00 +0800" endDate="2026-12-28 00:45:00 +0800" value="1200"/>
  <Record type="HKQuantityTypeIdentifierStepCount" sourceName="iPhone" unit="count"
          startDate="2026-12-28 08:15:00 +0800" endDate="2026-12-28 08:30:00 +0800" value="3500"/>
  <Record type="HKQuantityTypeIdentifierHeartRate" sourceName="Apple Watch" unit="count/min"
          startDate="2026-12-28 09:00:00 +0800" endDate="2026-12-28 09:00:00 +0800" value="72"/>
  <Workout workoutActivityType="HKWorkoutActivityTypeRunning" duration="32.5" durationUnit="min"
           totalDistance="5.2" totalDistanceUnit="km" totalEnergyBurned="320" totalEnergyBurnedUnit="kcal"
           sourceName="Apple Watch" startDate="2026-12-28 07:00:00 +0800" endDate="2026-12-28 07:32:30 +0800"/>
</HealthData>""",
        encoding="utf-8",
    )
    rows, tools = cs.health_phr_sync(str(export_xml))
    assert tools is None
    by_id = {r[0]: r for r in rows}
    # CRITICAL (apple-health-mcp#40): 2026-12-28 00:30:00 +0800 MUST stay on 2026-12-28, NOT 2026-12-27 UTC!
    assert "health-phr:daily:2026-12-28:StepCount" in by_id
    assert "health-phr:daily:2026-12-27:StepCount" not in by_id
    step_row = by_id["health-phr:daily:2026-12-28:StepCount"]
    assert "合计 4700.0 count" in step_row[4]
    assert "2026-12-28T00:30:00+08:00" in step_row[4]
    assert "2026-12-28T08:15:00+08:00" in step_row[4]
    workout_rows = [r for r in rows if r[0].startswith("health-phr:workout:")]
    assert len(workout_rows) == 1
    assert "2026-12-28T07:00:00+08:00" in workout_rows[0][4] and "5.2 km" in workout_rows[0][4]

    # End-to-end CLI run under python -I -S -B
    cli_out = _run_adapter_cli({"kind": "health-phr", "root": str(tmp_path), "scope": str(export_xml)})
    assert cli_out["count"] == 4

    # Mode B: Local/LAN PHR MCP (Mirobody / Garmin MCP)
    phr_tools = [{"name": "get_sleep_summary", "description": "获取睡眠汇总", "inputSchema": {}}]
    mrows, mtools = cs.health_phr_sync(
        "http://127.0.0.1:9100/mcp", "phr_tok_123456", transport_raw=_make_mcp_mock(phr_tools)
    )
    assert len(mrows) == 1 and mrows[0][0] == "health-phr:catalog"
    assert mtools[0][0] == "get_sleep_summary" and mtools[0][4] == "read"

    with pytest.raises(cs.Failure, match="^destination$"):
        cs.health_phr_sync("http://169.254.169.254/mcp")


def test_webdav_drives_strictly_readonly_propfind_and_ssrf_guard():
    seen = []
    propfind_xml = b"""<?xml version="1.0" encoding="utf-8"?>
<d:multistatus xmlns:d="DAV:">
  <d:response>
    <d:href>/dav/</d:href>
    <d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat>
  </d:response>
  <d:response>
    <d:href>/dav/docs/</d:href>
    <d:propstat><d:prop><d:displayname>docs</d:displayname><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat>
  </d:response>
  <d:response>
    <d:href>/dav/notes.md</d:href>
    <d:propstat><d:prop>
      <d:displayname>notes.md</d:displayname>
      <d:getcontentlength>32</d:getcontentlength>
      <d:getlastmodified>Mon, 28 Dec 2026 10:00:00 GMT</d:getlastmodified>
      <d:resourcetype/>
    </d:prop></d:propstat>
  </d:response>
  <d:response>
    <d:href>/dav/huge.txt</d:href>
    <d:propstat><d:prop>
      <d:displayname>huge.txt</d:displayname>
      <d:getcontentlength>500000</d:getcontentlength>
      <d:resourcetype/>
    </d:prop></d:propstat>
  </d:response>
  <d:response>
    <d:href>/dav/video.mp4</d:href>
    <d:propstat><d:prop>
      <d:displayname>video.mp4</d:displayname>
      <d:getcontentlength>1024</d:getcontentlength>
      <d:resourcetype/>
    </d:prop></d:propstat>
  </d:response>
  <d:response>
    <d:href>http://169.254.169.254/latest/meta-data/secret.txt</d:href>
    <d:propstat><d:prop><d:displayname>secret.txt</d:displayname><d:getcontentlength>64</d:getcontentlength></d:prop></d:propstat>
  </d:response>
</d:multistatus>"""

    def mock_dav(uri, headers, body=None, method=None):
        assert method in ("PROPFIND", "GET")  # STRICTLY read-only!
        seen.append((method, uri, dict(headers)))
        if method == "PROPFIND":
            assert headers.get("Depth") == "1"
            expected_basic = "Basic " + base64.b64encode(b"alice:pass123").decode("ascii")
            assert headers.get("Authorization") == expected_basic
            return 207, {"Content-Type": "application/xml"}, propfind_xml
        if method == "GET" and uri.endswith("/dav/notes.md"):
            return 200, {"Content-Type": "text/markdown"}, "# 夸克网盘笔记\n只读同步验证成功".encode("utf-8")
        raise AssertionError(f"unexpected webdav request: {method} {uri}")

    rows = cs.webdav_drives_sync("http://127.0.0.1:5244/dav/", "alice:pass123", transport_raw=mock_dav)
    methods_used = [m for m, _, _ in seen]
    assert methods_used == ["PROPFIND", "GET"]
    assert all("169.254.169.254" not in u and "huge.txt" not in u and "video.mp4" not in u for _, u, _ in seen)
    assert len(rows) == 2
    assert rows[0][0] == "webdav-drives:index" and "docs" in rows[0][4] and "notes.md" in rows[0][4]
    assert "只读同步验证成功" in rows[1][4]

    # Direct write method guard
    with pytest.raises(cs.Failure, match="^destination$"):
        cs._webdav_readonly_call("http://127.0.0.1:5244/dav/a.txt", {}, "DELETE", transport_raw=mock_dav)
    with pytest.raises(cs.Failure, match="^destination$"):
        cs._webdav_readonly_call("http://127.0.0.1:5244/dav/a.txt", {}, "PUT", transport_raw=mock_dav)


# ---------------------------------------------------------------------------
# 7. Group 4 (22–28): cn-invoices, bilibili-shelf, xiaoyuzhou-podcast,
#                     social-snapshots, rss-feeds, finance-local, state-grid
# ---------------------------------------------------------------------------


def _build_synthetic_ofd(path: Path, text_lines: list[str]):
    ofd_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ofd:OFD xmlns:ofd="http://www.ofdspec.org/2016" Version="1.1">'
        "<ofd:DocBody><ofd:DocRoot>Doc_0/Document.xml</ofd:DocRoot></ofd:DocBody>"
        "</ofd:OFD>"
    )
    def _esc(s: str) -> str:
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    text_objs = "".join(
        f'<ofd:TextObject ID="{i}"><ofd:TextCode X="10" Y="{10 + i * 10}">{_esc(line)}</ofd:TextCode></ofd:TextObject>'
        for i, line in enumerate(text_lines, start=1)
    )
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ofd:Page xmlns:ofd="http://www.ofdspec.org/2016">'
        f"<ofd:Content><ofd:Layer ID=\"1\">{text_objs}</ofd:Layer></ofd:Content>"
        "</ofd:Page>"
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("OFD.xml", ofd_xml.encode("utf-8"))
        zf.writestr("Doc_0/Pages/Page_0/Content.xml", content_xml.encode("utf-8"))


def test_cn_invoices_ofd_red_letter_dedup_and_monthly_summary(tmp_path):
    inv_dir = tmp_path / "invoices"
    inv_dir.mkdir()

    # 1) Normal 20-digit digital e-invoice (.ofd)
    _build_synthetic_ofd(
        inv_dir / "inv1.ofd",
        [
            "电子发票（普通发票）",
            "发票号码：26112000000123456789",
            "开票日期：2026年12月15日",
            "购买方名称：北京奇异点科技有限公司",
            "统一社会信用代码/纳税人识别号：91110108MA00112233",
            "销售方名称：上海云帆信息技术有限公司",
            "统一社会信用代码/纳税人识别号：91310115MA00998877",
            "价税合计（大写）壹仟贰佰捌拾元伍角",
            "（小写）¥1280.50",
        ],
    )
    # 2) Exact duplicate 20-digit invoice in another file -> MUST be deduplicated!
    _build_synthetic_ofd(
        inv_dir / "inv1_dup.ofd",
        [
            "发票号码：26112000000123456789",
            "开票日期：2026年12月15日",
            "销售方名称：上海云帆信息技术有限公司",
            "（小写）¥1280.50",
        ],
    )
    # 3) Red-letter (红字冲销) negative .ofd invoice -> MUST preserve minus sign!
    _build_synthetic_ofd(
        inv_dir / "inv2_red.ofd",
        [
            "电子发票（普通发票）",
            "发票号码：26112000000987654321",
            "开票日期：2026年12月20日",
            "购买方名称：北京奇异点科技有限公司",
            "销售方名称：上海云帆信息技术有限公司",
            "（小写）¥-280.50",
        ],
    )
    # 4) Invoice-Manager JSON export (different month)
    (inv_dir / "manager.json").write_text(
        json.dumps(
            {
                "invoices": [
                    {
                        "invoice_no": "88123456",
                        "date": "2026-11-28",
                        "total_amount": 500.0,
                        "buyer": "北京奇异点科技有限公司",
                        "seller": "高铁餐饮服务公司",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    deduped, dups = cs.parse_cn_invoices(inv_dir)
    assert len(deduped) == 3 and dups == 1
    by_no = {i["invoice_no"]: i for i in deduped}
    assert by_no["26112000000123456789"]["amount"] == 1280.50
    assert by_no["26112000000123456789"]["buyer_tax_id"] == "91110108MA00112233"
    assert by_no["26112000000123456789"]["seller_tax_id"] == "91310115MA00998877"
    assert by_no["26112000000987654321"]["amount"] == -280.50  # Negative preserved!

    out = _run_adapter_cli({"kind": "cn-invoices", "root": str(tmp_path), "scope": str(inv_dir)})
    assert out["count"] == 4  # 1 summary + 3 unique invoices
    with closing(sqlite3.connect(tmp_path / "cn-invoices/snapshot.sqlite3")) as db:
        summary = db.execute("SELECT title, body FROM events WHERE id='cn-invoices:summary'").fetchone()
    assert summary[0] == "发票归档 · 月度报销汇总"
    assert "拦截重复票号 1 张" in summary[1]
    assert "净可报销总额：¥1500.00" in summary[1]
    assert "2026-12" in summary[1] and "2026-11" in summary[1]


def test_bilibili_shelf_json_and_csv_import(tmp_path):
    jpath = tmp_path / "bilishelf.json"
    jpath.write_text(
        json.dumps(
            {
                "folders": [
                    {
                        "title": "计算机科学",
                        "medias": [
                            {
                                "bvid": "BV1xx411c7mD",
                                "title": "手写数据库存储引擎",
                                "upper": {"name": "系统编程课堂"},
                                "fav_time": 1767000000,
                                "intro": "从 B+ 树到 WAL 日志",
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = cs.bilibili_shelf_sync(str(jpath))
    assert len(rows) == 1
    assert rows[0][0] == "bilibili-shelf:BV1xx411c7mD"
    assert "手写数据库存储引擎" in rows[0][3]
    assert "计算机科学" in rows[0][4] and "系统编程课堂" in rows[0][4]
    assert "https://www.bilibili.com/video/BV1xx411c7mD" in rows[0][4]


def test_xiaoyuzhou_podcast_next_data_and_og_fallback():
    next_payload = {
        "props": {
            "pageProps": {
                "episode": {
                    "eid": "ep_6789abcd",
                    "title": "第 42 期：个人数据主权与本地 Agent",
                    "podcast": {"title": "硅谷漫谈"},
                    "duration": 3725,
                    "pubDate": "2026-12-27T08:00:00Z",
                    "shownotes": "<p>本期探讨本地优先架构。</p><p>00:05:10 为什么需要离线连接器</p><p>00:28:00 MCP 协议安全</p>",
                    "featuredComments": [{"author": {"nickname": "听友甲"}, "text": "干货满满！"}],
                }
            }
        }
    }
    html_next = (
        '<html><head><title>x</title></head><body>'
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(next_payload, ensure_ascii=False)}</script>'
        "</body></html>"
    )
    html_og = (
        '<html><head>'
        '<meta property="og:title" content="降级解析单集标题"/>'
        '<meta property="og:description" content="这是 OpenGraph 降级简介"/>'
        '<meta property="og:site_name" content="小宇宙播客"/>'
        "</head><body></body></html>"
    )

    def mock_xyz(uri, headers, body=None, method=None):
        if uri.endswith("/ep_6789abcd"):
            return 200, {"Content-Type": "text/html"}, html_next.encode("utf-8")
        if uri.endswith("/ep_fallback9"):
            return 200, {"Content-Type": "text/html"}, html_og.encode("utf-8")
        raise AssertionError(uri)

    rows, tools = cs.xiaoyuzhou_podcast_sync(
        "https://www.xiaoyuzhoufm.com/episode/ep_6789abcd, https://www.xiaoyuzhoufm.com/episode/ep_fallback9",
        transport_raw=mock_xyz,
    )
    assert len(rows) == 2
    assert tools[0][0] == "fetch_episode" and tools[0][4] == "read"
    by_id = {r[0]: r for r in rows}
    ep1 = by_id["xiaoyuzhou-podcast:ep:ep_6789abcd"]
    assert "个人数据主权" in ep1[3]
    assert "硅谷漫谈" in ep1[4] and "01:02:05" in ep1[4] and "00:05:10 为什么需要离线连接器" in ep1[4] and "听友甲: 干货满满！" in ep1[4]
    ep2 = by_id["xiaoyuzhou-podcast:ep:ep_fallback9"]
    assert "降级解析单集标题" in ep2[3] and "OpenGraph 降级简介" in ep2[4]

    # Reject non-xiaoyuzhou URL
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.xiaoyuzhou_fetch_episode("https://evil.example.com/episode/ep_123456", transport_raw=mock_xyz)


def test_social_snapshots_enex_markdown_douban_xhs_jd(tmp_path):
    # 1) Evernote .enex XML
    enex = tmp_path / "evernote.enex"
    enex.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<en-export export-date="20261229T000000Z">
  <note>
    <title>2026 年度阅读清单</title>
    <created>20261228T093000Z</created>
    <updated>20261228T100000Z</updated>
    <tag>阅读</tag><tag>年度复盘</tag>
    <content><![CDATA[<?xml version="1.0" encoding="UTF-8"?><en-note><div>重点精读 <b>3</b> 本系统设计书籍。</div></en-note>]]></content>
  </note>
</en-export>""",
        encoding="utf-8",
    )
    enex_rows = cs.social_snapshots_sync(str(enex))
    assert len(enex_rows) == 1
    assert "印象笔记 · 2026 年度阅读清单" == enex_rows[0][3]
    assert "#阅读 #年度复盘" in enex_rows[0][4] and "重点精读 3 本系统设计书籍。" in enex_rows[0][4]

    # 2) Markdown directory (Youdao export) + 12 KB cap
    md_dir = tmp_path / "youdao_notes"
    md_dir.mkdir()
    (md_dir / "plan.md").write_text("---\ntitle: 产品路线\ndate: 2026-12-25\n---\n# 忽略重复标题\n" + ("A" * 20000), encoding="utf-8")
    md_rows = cs.social_snapshots_sync(str(md_dir))
    assert len(md_rows) == 1
    assert md_rows[0][3] == "笔记 · 产品路线"
    assert len(md_rows[0][4].encode("utf-8")) <= 12500

    # 3) Mixed Douban + Xiaohongshu + JD masked orders JSON
    mix = tmp_path / "social_mix.json"
    mix.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "subject": {"title": "置身事内", "type": "book"},
                        "rating": 5,
                        "comment": "极佳的入门读物",
                        "mark_date": "2026-12-10",
                        "status": "读过",
                    },
                    {
                        "note_id": "xhs_990011",
                        "title": "京都秋季徒步攻略",
                        "desc": "清晨去哲学之道几乎没人",
                        "author": "旅行笔记君",
                        "tags": ["京都", "徒步"],
                        "collected_at": "2026-12-12T08:00:00Z",
                    },
                    {
                        "order_id": "298765432109",
                        "sku": "HHKB Hybrid Type-S 静电容键盘",
                        "price": 2199.0,
                        "order_time": "2026-12-01 14:20:00",
                        "status": "已完成",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out = _run_adapter_cli({"kind": "social-snapshots", "root": str(tmp_path), "scope": str(mix)})
    assert out["count"] == 3
    with closing(sqlite3.connect(tmp_path / "social-snapshots/snapshot.sqlite3")) as db:
        evs = db.execute("SELECT id, title, body FROM events").fetchall()
    by_prefix = {e[0].split(":")[1]: e for e in evs}
    assert "豆瓣 · 置身事内" == by_prefix["douban"][1] and "极佳的入门读物" in by_prefix["douban"][2]
    assert "小红书 · 京都秋季徒步攻略" == by_prefix["xhs"][1] and "#京都 #徒步" in by_prefix["xhs"][2]
    assert "京东订单 · HHKB" in by_prefix["jd"][1]
    # Order ID MUST be masked!
    assert "298****2109" in by_prefix["jd"][2] and "298765432109" not in by_prefix["jd"][2]


def test_rss_feeds_rss2_atom1_private_rsshub_and_ssrf_guard():
    rss2_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Tech Blog</title>
  <item>
    <title>RSS 2.0 Entry</title>
    <link>https://blog.example.com/post-1</link>
    <pubDate>Mon, 28 Dec 2026 10:30:00 +0800</pubDate>
    <description>&lt;p&gt;Hello &lt;b&gt;RSS 2.0&lt;/b&gt; world&lt;/p&gt;</description>
    <guid>post-1</guid>
  </item>
</channel></rss>"""

    atom1_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Private RSSHub</title>
  <entry>
    <id>urn:uuid:atom-1</id>
    <title>Atom 1.0 Entry</title>
    <link rel="alternate" href="https://github.com/trending/python"/>
    <updated>2026-12-29T08:00:00Z</updated>
    <author><name>RSSHub</name></author>
    <summary type="html">&lt;div&gt;Daily Python Trending&lt;/div&gt;</summary>
  </entry>
</feed>"""

    def mock_rss(uri, headers, body=None, method=None):
        if uri == "https://blog.example.com/feed.xml":
            return 200, {"Content-Type": "application/rss+xml"}, rss2_xml
        if uri == "http://127.0.0.1:1200/github/trending/python":
            return 200, {"Content-Type": "application/atom+xml"}, atom1_xml
        raise AssertionError(uri)

    rows = cs.rss_feeds_sync(
        "https://blog.example.com/feed.xml, http://127.0.0.1:1200/github/trending/python",
        transport_raw=mock_rss,
    )
    assert len(rows) == 2
    titles = {r[3] for r in rows}
    bodies = "\n".join(r[4] for r in rows)
    assert "Tech Blog · RSS 2.0 Entry" in titles
    assert "Private RSSHub · Atom 1.0 Entry" in titles
    assert "Hello RSS 2.0 world" in bodies and "Daily Python Trending" in bodies

    # Block cloud metadata AND non-local plaintext HTTP!
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.rss_feeds_sync("http://169.254.169.254/rss.xml", transport_raw=mock_rss)
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.rss_feeds_sync("http://public.example.com/feed.xml", transport_raw=mock_rss)


def test_finance_local_mcp_and_ssrf_guard():
    fin_tools = [
        {"name": "get_a_share_kline", "description": "获取 A 股日K线行情", "inputSchema": {"type": "object"}},
        {"name": "get_fund_nav", "description": "查询公募基金净值", "inputSchema": {"type": "object"}},
    ]
    rows, tools = cs.finance_local_sync("http://127.0.0.1:3000/mcp", "", transport_raw=_make_mcp_mock(fin_tools))
    assert len(rows) == 1 and rows[0][0] == "finance-local:catalog"
    assert [t[0] for t in tools] == ["get_a_share_kline", "get_fund_nav"]
    assert all(t[4] == "read" for t in tools)

    with pytest.raises(cs.Failure, match="^destination$"):
        cs.finance_local_sync("https://evil.example.com/mcp")
    with pytest.raises(cs.Failure, match="^destination$"):
        cs.finance_local_sync("http://169.254.169.254:3000/mcp")


def test_state_grid_offline_usage_balance_and_account_masking(tmp_path):
    csv_file = tmp_path / "state_grid.csv"
    csv_file.write_text(
        "日期,用电量(kWh),电费(元),账户余额,户号\n"
        "2026-12-26,12.5,6.88,158.40,110099885678\n"
        "2026-12-27,15.0,8.25,150.15,110099885678\n"
        "2026-12-28,10.5,5.78,144.37,110099885678\n",
        encoding="utf-8",
    )
    out = _run_adapter_cli({"kind": "state-grid", "root": str(tmp_path), "scope": str(csv_file)})
    assert out["count"] == 4  # 1 summary + 3 daily records
    with closing(sqlite3.connect(tmp_path / "state-grid/snapshot.sqlite3")) as db:
        summary = db.execute("SELECT title, body FROM events WHERE id='state-grid:summary'").fetchone()
        all_bodies = "\n".join(r[0] for r in db.execute("SELECT body FROM events").fetchall())
    assert summary[0] == "国网电费 · 用电与余额汇总"
    assert "总用电量：38.00 kWh" in summary[1]
    assert "总电费：¥20.91" in summary[1]
    assert "最新账户余额：¥144.37" in summary[1]
    assert "****5678" in summary[1]
    # Full account number MUST NEVER be persisted!
    assert "110099885678" not in all_bodies

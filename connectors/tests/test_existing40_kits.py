"""Verification suite for the 40 existing ExtraSource.downloads Exchange Kits."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
KITS_ROOT = REPO_ROOT / "macOS/Tools/Exchange/kits"
EXTRA_SOURCES_SWIFT = REPO_ROOT / "macOS/Oddot/ExtraSources.swift"
EXCHANGE_SERVER_PY = REPO_ROOT / "macOS/Tools/Exchange/server.py"
CONNECTOR_SOURCES_PY = REPO_ROOT / "macOS/Resources/OddotID/connector_sources.py"

EXISTING_40_IDS = [
    # 1. Cloud OAuth / International API (4)
    "google-workspace",
    "ms-teams",
    "linear",
    "slack",
    # 2. WeChat local bridge/export (1)
    "wechat-export",
    # 3. Batch 1 Remote MCP / Local (7)
    "amap-maps",
    "caiyun-weather",
    "mcdonalds",
    "variflight",
    "rollinggo-hotel",
    "cn-bills",
    "rail-12306",
    # 4. Batch 2&3 Official Remote MCP / HTTPS API (12)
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
    # 5. Batch 2&3 Office / Knowledge / Reading API (5)
    "yuque",
    "cubox",
    "neodb",
    "dingtalk",
    "wps365",
    # 6. Batch 2&3 Self-hosted Local Bridges (4)
    "home-assistant",
    "ezbookkeeping",
    "health-phr",
    "webdav-drives",
    # 7. Batch 2&3 Local/Content Toolkits (7)
    "cn-invoices",
    "bilibili-shelf",
    "xiaoyuzhou-podcast",
    "social-snapshots",
    "rss-feeds",
    "finance-local",
    "state-grid",
]

API_PORTALS = {
    "google-workspace": "https://console.cloud.google.com/auth/clients",
    "ms-teams": "https://entra.microsoft.com/",
    "linear": "https://linear.app/settings/api",
    "slack": "https://api.slack.com/apps",
    "amap-maps": "https://lbs.amap.com",
    "caiyun-weather": "https://platform.caiyunapp.com",
    "mcdonalds": "https://open.mcd.cn/mcp",
    "variflight": "https://ai.variflight.com",
    "rollinggo-hotel": "https://rollinggo.store/apply",
    "didi-ride": "https://mcp.didichuxing.com/claw",
    "luckin-coffee": "https://open.lkcoffee.com/mcp",
    "kuaidi100": "https://api.kuaidi100.com",
    "eastmoney": "https://ai.eastmoney.com/skills",
    "futu-cloud": "https://mcp.futunn.com/mcp",
    "qichacha": "https://agent.qcc.com",
    "tianyancha": "https://mcp.tianyancha.com",
    "aqara-home": "https://agent.aqara.com/login",
    "hellobike-hitch": "https://hellohitchapi.hellobike.com",
    "ctrip-wendao": "https://www.ctrip.com/wendao/openclaw",
    "qweather": "https://console.qweather.com",
    "zhihu-open": "https://openapi.zhihu.com",
    "yuque": "https://www.yuque.com/settings/tokens",
    "neodb": "https://neodb.social/developer/",
}

LOCAL_HYBRID_IDS = [
    "wechat-export",
    "cn-bills",
    "cn-invoices",
    "bilibili-shelf",
    "social-snapshots",
    "state-grid",
    "cubox",
    "dingtalk",
    "wps365",
    "xiaoyuzhou-podcast",
    "rss-feeds",
    "rail-12306",
]

BRIDGE_IDS = [
    "home-assistant",
    "ezbookkeeping",
    "health-phr",
    "webdav-drives",
    "finance-local",
]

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

FORBIDDEN_METADATA_STRINGS = (
    "169.254.169.254",
    "100.100.100.200",
    "metadata.google.internal",
)


def _load_connector_sources():
    spec = importlib.util.spec_from_file_location("oddot_connector_sources_test40", CONNECTOR_SOURCES_PY)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_connector_sources()


# ---------------------------------------------------------------------------
# 1. Exact 40 IDs Alignment & Category Completeness
# ---------------------------------------------------------------------------


def test_exact_40_ids_match_extra_sources_and_exchange_server():
    assert len(EXISTING_40_IDS) == 40
    assert len(set(EXISTING_40_IDS)) == 40
    assert set(API_PORTALS) | set(LOCAL_HYBRID_IDS) | set(BRIDGE_IDS) == set(EXISTING_40_IDS)
    assert len(API_PORTALS) == 23
    assert len(LOCAL_HYBRID_IDS) == 12
    assert len(BRIDGE_IDS) == 5

    # Match Exchange/server.py IDS
    server_text = EXCHANGE_SERVER_PY.read_text(encoding="utf-8")
    m_ids = re.search(r"IDS\s*=\s*\[(.*?)\]", server_text, re.DOTALL)
    assert m_ids is not None
    server_ids = re.findall(r'"([a-z0-9-]+)"', m_ids.group(1))
    assert set(EXISTING_40_IDS).issubset(set(server_ids))
    assert len(server_ids) == 84

    # Match ExtraSource.downloads in ExtraSources.swift
    swift_text = EXTRA_SOURCES_SWIFT.read_text(encoding="utf-8")
    m_dl = re.search(r"static let downloads\s*=\s*\[(.*?)\n\s*\]", swift_text, re.DOTALL)
    assert m_dl is not None
    swift_dl_ids = re.findall(r'Self\(id:"([a-z0-9-]+)"', m_dl.group(1))
    assert set(EXISTING_40_IDS).issubset(set(swift_dl_ids))
    assert set(swift_dl_ids) == set(server_ids)


# ---------------------------------------------------------------------------
# 2. All 40 Kit Directories, Executable .command Scripts, bash -n & Hygiene
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", EXISTING_40_IDS)
def test_kit_structure_permissions_syntax_and_security_hygiene(cid):
    kit_dir = KITS_ROOT / cid
    assert kit_dir.is_dir(), f"Missing kit directory: {kit_dir}"

    cmd_files = sorted(kit_dir.glob("*.command"))
    sample_files = sorted(kit_dir.glob("sample-*"))
    assert len(cmd_files) >= 1, f"Expected >=1 .command script in {kit_dir}"
    assert len(sample_files) >= 1, f"Expected >=1 sample-* file in {kit_dir}"

    for cmd_path in cmd_files:
        mode = stat.S_IMODE(os.stat(cmd_path).st_mode)
        assert mode == 0o755, f"Expected 0755 on {cmd_path}, got {oct(mode)}"

        text = cmd_path.read_text(encoding="utf-8")
        assert text.startswith("#!/bin/bash\n"), f"Bad shebang in {cmd_path}"
        assert "set -euo pipefail" in text, f"Missing strict mode in {cmd_path}"
        assert f'CONNECTOR_ID="{cid}"' in text
        assert "Oddot-Imports/" in text
        assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None, f"Secret regex matched in {cmd_path}"
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in text, f"Forbidden edition string {bad!r} in {cmd_path}"
        for meta in FORBIDDEN_METADATA_STRINGS:
            assert meta not in text, f"Forbidden metadata host {meta!r} in {cmd_path}"

        # Syntax check with bash -n
        proc = subprocess.run(["bash", "-n", str(cmd_path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"bash -n failed for {cmd_path}: {proc.stderr}"

        # Safe --help smoke execution (zero side effects, zero network)
        help_proc = subprocess.run([str(cmd_path), "--help"], capture_output=True, text=True, timeout=10)
        assert help_proc.returncode == 0, f"--help failed for {cmd_path}: {help_proc.stderr}"
        assert cid in help_proc.stdout

    for sp in sample_files:
        stext = sp.read_text(encoding="utf-8")
        assert stext.strip(), f"Empty sample file: {sp}"
        assert LOCAL_CONNECTOR_SECRET_RE.search(stext) is None, f"Secret regex matched in {sp}"
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in stext, f"Forbidden edition string {bad!r} in {sp}"
        for meta in FORBIDDEN_METADATA_STRINGS:
            assert meta not in stext, f"Forbidden metadata host {meta!r} in {sp}"

        # Structural format validity for every sample file
        suf = sp.suffix.lower()
        if suf == ".json":
            parsed = json.loads(stext)
            assert isinstance(parsed, (dict, list)) and len(parsed) >= 1
        elif suf == ".jsonl":
            lines = [ln for ln in stext.splitlines() if ln.strip()]
            assert len(lines) >= 2
            for ln in lines:
                assert isinstance(json.loads(ln), dict)
        elif suf in (".xml", ".opml"):
            root = ET.fromstring(stext)
            assert root.tag
        elif suf == ".csv":
            lines = [ln for ln in stext.splitlines() if ln.strip()]
            assert len(lines) >= 3


# ---------------------------------------------------------------------------
# 3. Category-Specific UX Contracts (Portals, Import UX, Loopback Probes)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid,portal", sorted(API_PORTALS.items()))
def test_api_scripts_match_official_portals(cid, portal):
    cmd_path = next((KITS_ROOT / cid).glob("*.command"))
    text = cmd_path.read_text(encoding="utf-8")
    assert f'PORTAL_URL="{portal}"' in text
    assert 'open "$PORTAL_URL"' in text
    assert "第 1 步" in text and "第 2 步" in text and "第 3 步" in text
    if cid == "qweather":
        assert "专属 Host" in text
        assert "默认城市" in text
        assert "Ed25519" in text
        assert ".qweatherapi.com" in text
        assert "devapi.qweather.com" in text
    if cid == "ms-teams":
        assert "http://localhost" in text
    if cid == "slack":
        assert "[CGD][A-Z0-9]{5,24}" in text
    if cid == "google-workspace":
        assert "发布应用" in text


@pytest.mark.parametrize("cid", LOCAL_HYBRID_IDS)
def test_local_hybrid_scripts_have_import_dir_symlink_guard_and_autodetect_hint(cid):
    cmd_path = next((KITS_ROOT / cid).glob("*.command"))
    text = cmd_path.read_text(encoding="utf-8")
    assert 'IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"' in text
    assert '[[ -L "$SRC_PATH" ]]' in text
    assert 'open "$IMPORT_DIR"' in text
    assert "自动检测导入目录" in text
    if cid == "dingtalk":
        assert "dws" in text
    if cid == "wps365":
        assert "wps365-cli" in text
    if cid == "rss-feeds":
        assert "127.0.0.1:1200" in text
        assert "sample-rss-feeds.opml" in text


@pytest.mark.parametrize("cid", BRIDGE_IDS)
def test_bridge_scripts_probe_loopback_cleanly_and_print_setup(cid):
    cmd_path = next((KITS_ROOT / cid).glob("*.command"))
    text = cmd_path.read_text(encoding="utf-8")
    assert "curl -sS" in text
    assert "--max-time 2" in text
    assert "127.0.0.1" in text
    if cid == "home-assistant":
        assert "redact_secrets=true" in text
        assert "ha-mcp" in text
    elif cid == "ezbookkeeping":
        assert "ezbookkeeping" in text.lower()
        assert "127.0.0.1:8080" in text
    elif cid == "health-phr":
        assert "export.xml" in text
        assert "Mirobody" in text
        assert "自动检测导入目录" in text
    elif cid == "webdav-drives":
        assert "OpenList" in text
        assert "127.0.0.1:5244/dav/" in text
        assert "PROPFIND" in text
    elif cid == "finance-local":
        assert "FinanceMCP" in text
        assert "AKShare-One" in text


def test_local_script_rejects_symlink_and_copies_real_file_in_sandbox_home(tmp_path):
    """End-to-end bash execution test using an isolated fake HOME and stubbed open/pbcopy."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for tool in ("open", "pbcopy"):
        stub = fake_bin / tool
        stub.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
        os.chmod(stub, 0o755)

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    env = {
        "HOME": str(fake_home),
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "LC_ALL": "en_US.UTF-8",
    }

    cmd_path = next((KITS_ROOT / "cn-bills").glob("*.command"))
    sample_path = KITS_ROOT / "cn-bills/sample-cn-bills.csv"

    # 1) Real sample file copies into $HOME/Documents/Oddot-Imports/cn-bills/
    ok_proc = subprocess.run(
        [str(cmd_path), str(sample_path)],
        input="\n",
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr
    copied = fake_home / "Documents/Oddot-Imports/cn-bills/sample-cn-bills.csv"
    assert copied.is_file()
    assert stat.S_IMODE(os.stat(copied).st_mode) == 0o600
    assert "自动检测导入目录" in ok_proc.stdout

    # 2) Symlink input is rejected with non-zero exit code
    link_path = tmp_path / "evil-link.csv"
    link_path.symlink_to(sample_path)
    bad_proc = subprocess.run(
        [str(cmd_path), str(link_path)],
        input="\n",
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert bad_proc.returncode != 0
    assert "软链接" in bad_proc.stdout


# ---------------------------------------------------------------------------
# 4. Parser Verification: Every Local / Hybrid / Bridge Sample Parses Cleanly
#    Through connector_sources.py!
# ---------------------------------------------------------------------------


def test_sample_wechat_export_parses_with_connector_sources():
    sample = KITS_ROOT / "wechat-export/sample-wechat-export.jsonl"
    chats = cs.archive(str(sample), list_chats=True)
    assert len(chats) == 2
    kinds = {c["kind"] for c in chats}
    assert kinds == {"group", "direct"}

    rows = cs.archive(str(sample))
    assert len(rows) == 3
    assert any("第一季度计划" in r[4] for r in rows)


def test_sample_cn_bills_parses_and_audits_subscription_price_hike():
    sample = KITS_ROOT / "cn-bills/sample-cn-bills.csv"
    rows = cs.cn_bills_sync(str(sample))
    # 1 summary + 6 valid non-refunded transactions (refunded row skipped)
    assert len(rows) == 7
    summary = rows[0]
    assert summary[0] == "cn-bills:summary"
    assert "涨价预警" in summary[4]
    assert "示例云盘会员" in summary[4]
    assert "演示商户" not in "\n".join(r[4] for r in rows)


def test_sample_cn_invoices_parses_dedups_and_nets_red_letter():
    sample = KITS_ROOT / "cn-invoices/sample-cn-invoices.json"
    rows = cs.cn_invoices_sync(str(sample))
    # 4 raw entries -> 1 duplicate 20-digit invoice dropped -> 1 summary + 3 unique invoices
    assert len(rows) == 4
    summary_body = rows[0][4]
    assert "唯一有效发票：3 张（已拦截重复票号 1 张）" in summary_body
    assert "净可报销总额：¥428.50" in summary_body
    assert any("[红字冲销]" in r[3] for r in rows[1:])


def test_sample_bilibili_shelf_parses():
    sample = KITS_ROOT / "bilibili-shelf/sample-bilibili-shelf.json"
    rows = cs.bilibili_shelf_sync(str(sample))
    assert len(rows) == 2
    assert any("BV1DemoOddot01" in r[4] and "架构漫谈UP" in r[4] for r in rows)


def test_sample_social_snapshots_parses_all_three_sources_and_masks_jd_order():
    sample = KITS_ROOT / "social-snapshots/sample-social-snapshots.json"
    rows = cs.social_snapshots_sync(str(sample))
    assert len(rows) == 3
    titles = [r[3] for r in rows]
    bodies = "\n".join(r[4] for r in rows)
    assert any(t.startswith("豆瓣 · ") for t in titles)
    assert any(t.startswith("小红书 · ") for t in titles)
    assert any(t.startswith("京东订单 · ") for t in titles)
    assert "JD2****0099" in bodies
    assert "JD202612250099" not in bodies


def test_sample_state_grid_parses_and_masks_account():
    sample = KITS_ROOT / "state-grid/sample-state-grid.csv"
    rows = cs.state_grid_sync(str(sample))
    assert len(rows) == 4  # 1 summary + 3 monthly rows
    summary_body = rows[0][4]
    assert "****8821" in summary_body
    assert "753.70 kWh" in summary_body


def test_sample_cubox_parses_offline_without_token():
    sample = KITS_ROOT / "cubox/sample-cubox.json"
    rows, tools = cs.cubox_sync("", str(sample))
    assert tools is None
    assert len(rows) == 2
    assert any("高亮标注" in r[4] and "#归档" in r[4] for r in rows)


def test_sample_dingtalk_parses_offline_without_token():
    sample = KITS_ROOT / "dingtalk/sample-dingtalk.jsonl"
    rows = cs.dingtalk_sync("", str(sample))
    assert len(rows) == 2
    assert any("Q1 研发排期" in r[3] for r in rows)


def test_sample_wps365_parses_offline_without_token():
    sample = KITS_ROOT / "wps365/sample-wps365.json"
    rows = cs.wps365_sync("", str(sample))
    assert len(rows) == 2
    assert any("2027 年度技术规划草案.docx" in r[3] for r in rows)


def test_sample_xiaoyuzhou_podcast_parses_offline():
    sample = KITS_ROOT / "xiaoyuzhou-podcast/sample-xiaoyuzhou-podcast.json"
    rows, tools = cs.xiaoyuzhou_podcast_sync(str(sample))
    assert len(rows) == 2
    assert len(tools) == 1 and tools[0][0] == "fetch_episode" and tools[0][4] == "read"
    assert any("数字生活实验室" in r[4] for r in rows)


def test_sample_health_phr_xml_parses_and_preserves_local_timezone():
    sample = KITS_ROOT / "health-phr/sample-health-phr.xml"
    rows, tools = cs.health_phr_sync(str(sample))
    assert tools is None
    assert len(rows) >= 4  # summary + 2 daily metrics + 1 workout
    all_text = "\n".join(r[3] + "\n" + r[4] for r in rows)
    assert "2026-12-28" in all_text
    assert "+08:00" in all_text
    assert "8670.0 count" in all_text  # 3250 + 5420 steps aggregated


def test_sample_rss_feeds_xml_and_opml_parse():
    xml_sample = KITS_ROOT / "rss-feeds/sample-rss-feeds.xml"
    xml_bytes = xml_sample.read_bytes()

    def mock_rss_transport(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/rss+xml"}, xml_bytes

    rows = cs.rss_feeds_sync("https://example.org/weekly/rss.xml", transport_raw=mock_rss_transport)
    assert len(rows) == 2
    assert any("第 52 期" in r[3] for r in rows)

    opml_sample = KITS_ROOT / "rss-feeds/sample-rss-feeds.opml"
    root = ET.fromstring(opml_sample.read_text(encoding="utf-8"))
    urls = [el.attrib["xmlUrl"] for el in root.iter() if "xmlUrl" in el.attrib]
    assert len(urls) == 2
    assert "https://example.org/weekly/rss.xml" in urls
    assert "http://127.0.0.1:1200/demo/feed" in urls


def test_sample_rail_12306_and_kuaidi100_and_qweather_helpers():
    # rail-12306
    rail_obj = json.loads((KITS_ROOT / "rail-12306/sample-rail-12306.json").read_text(encoding="utf-8"))
    rows, tools = cs.rail_12306_sync(rail_obj["favorite_routes"])
    assert len(rows) == 3  # config + 2 routes
    assert tools[0][0] == "query_tickets" and tools[0][4] == "read"
    trains = cs._parse_12306_result(rail_obj["sample_result_rows"], rail_obj["station_map"], rail_obj["station_map"])
    assert len(trains) == 1 and trains[0]["train_no"] == "G1"

    # kuaidi100 local SMS parcel parser
    kd_obj = json.loads((KITS_ROOT / "kuaidi100/sample-kuaidi100.json").read_text(encoding="utf-8"))
    parsed_sms = cs.parse_parcel_sms(kd_obj["sample_parcel_sms"])
    assert parsed_sms["ok"] is True
    assert parsed_sms["courier"] == "顺丰速运"
    assert parsed_sms["tracking_number"] == "SF123456789012"
    assert parsed_sms["pickup_code"] == "3-2-1048"
    assert "菜鸟驿站" in parsed_sms["station"]

    # qweather dedicated host validation
    qw_obj = json.loads((KITS_ROOT / "qweather/sample-qweather.json").read_text(encoding="utf-8"))
    host, city = cs._parse_qweather_scope(qw_obj["scope_example"])
    assert host == "demo123.re.qweatherapi.com" and city == "北京"
    with pytest.raises(cs.Failure, match="^destination$"):
        cs._parse_qweather_scope("devapi.qweather.com|北京")


def test_bridge_samples_parse_cleanly_via_connector_sources_mock_transport():
    # 1) home-assistant /api/states
    ha_bytes = (KITS_ROOT / "home-assistant/sample-home-assistant.json").read_bytes()

    def mock_ha(uri, headers, body=None, method=None):
        if uri.endswith("/api/states"):
            return 200, {"Content-Type": "application/json"}, ha_bytes
        return 404, {}, b""

    ha_rows, _ = cs.home_assistant_sync("http://127.0.0.1:8123", transport_raw=mock_ha)
    assert len(ha_rows) == 1
    assert "3 个实体" in ha_rows[0][3] and "客厅温度=22.6 °C" in ha_rows[0][4]

    # 2) ezbookkeeping /api/v1/transactions/list.json
    ez_bytes = (KITS_ROOT / "ezbookkeeping/sample-ezbookkeeping.json").read_bytes()

    def mock_ez(uri, headers, body=None, method=None):
        if "transactions/list.json" in uri:
            return 200, {"Content-Type": "application/json"}, ez_bytes
        return 404, {}, b""

    ez_rows, _ = cs.ezbookkeeping_sync("http://127.0.0.1:8080", transport_raw=mock_ez)
    assert len(ez_rows) == 4  # 3 tx + 1 summary
    assert any("餐饮" in r[3] and "42.00" in r[3] for r in ez_rows)

    # 3) webdav-drives PROPFIND + GET
    dav_bytes = (KITS_ROOT / "webdav-drives/sample-webdav-drives.xml").read_bytes()

    def mock_dav(uri, headers, body=None, method=None):
        if method == "PROPFIND":
            return 207, {"Content-Type": "application/xml"}, dav_bytes
        if method == "GET" and uri.endswith("/dav/2026-summary.md"):
            return 200, {"Content-Type": "text/markdown"}, "# 2026 年度小结\n一切安好。\n".encode("utf-8")
        return 404, {}, b""

    dav_rows = cs.webdav_drives_sync("http://127.0.0.1:5244/dav/", transport_raw=mock_dav)
    assert len(dav_rows) == 2
    assert any("2026-summary.md" in r[3] for r in dav_rows)

    # 4) finance-local local MCP initialize + tools/list
    fin_bytes = (KITS_ROOT / "finance-local/sample-finance-local.json").read_bytes()

    def mock_fin(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        m = req.get("method")
        if m == "initialize":
            return 200, {"Content-Type": "application/json", "Mcp-Session-Id": "sess-demo"}, json.dumps(
                {"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": cs.MCP_PROTOCOL_VERSION}}
            ).encode("utf-8")
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            return 200, {"Content-Type": "application/json"}, fin_bytes
        return 404, {}, b""

    fin_rows, fin_tools = cs.finance_local_sync("http://127.0.0.1:3000/mcp", transport_raw=mock_fin)
    assert len(fin_rows) == 1
    assert len(fin_tools) == 2
    assert all(t[4] == "read" for t in fin_tools)


# ---------------------------------------------------------------------------
# 5. All-84 .command Kits Hardening, Sandbox Execution & Web Catalog Tests
# ---------------------------------------------------------------------------

UNBRACED_NONASCII_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)([^\x00-\x7f])")

PURE_CLOUD_NO_ORPHAN_IDS = frozenset(
    {
        "baidu-maps",
        "zhihu-open",
        "qweather",
        "amap-maps",
        "caiyun-weather",
        "mcdonalds",
        "variflight",
        "rollinggo-hotel",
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
        "yuque",
        "neodb",
        "tencent-maps",
        "google-workspace",
        "ms-teams",
        "linear",
        "slack",
    }
)


def test_all_84_command_scripts_unbraced_cjk_symlink_guard_bash_n_and_hygiene():
    scripts = sorted(KITS_ROOT.glob("*/*.command"))
    assert len(scripts) == 84

    for script in scripts:
        cid = script.parent.name
        mode = stat.S_IMODE(os.stat(script).st_mode)
        assert mode == 0o755, f"Expected 0755 on {script}, got {oct(mode)}"

        text = script.read_text(encoding="utf-8")
        assert text.startswith("#!/bin/bash\n"), f"Bad shebang in {cid}"
        assert "set -euo pipefail" in text, f"Missing strict mode in {cid}"
        assert UNBRACED_NONASCII_RE.search(text) is None, (
            f"Unbraced $VAR adjacent to non-ASCII in {cid}: {UNBRACED_NONASCII_RE.findall(text)}"
        )
        assert re.search(r'-L\s+"?\$HOME/Documents/Oddot-Imports', text) is not None, (
            f"Missing parent Oddot-Imports symlink (-L) guard in {cid}"
        )
        assert "Command+V" not in text and "Cmd+V" not in text and "⌘V" not in text, (
            f"Stale Command+V hint still present in {cid}"
        )
        assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None, f"Secret regex matched in {cid}"
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in text, f"Forbidden edition string {bad!r} in {cid}"
        for meta in FORBIDDEN_METADATA_STRINGS:
            assert meta not in text, f"Forbidden metadata host {meta!r} in {cid}"

        # Ensure zero unguarded /usr/bin/python3 invocations outside find_python3() CLT check
        for idx, ln in enumerate(text.splitlines(), 1):
            stripped = ln.strip()
            if stripped.startswith("#"):
                continue
            if "/usr/bin/python3" in stripped:
                assert any(
                    k in stripped
                    for k in ("xcode-select", '!= "/usr/bin/python3"', 'printf \'%s\' "/usr/bin/python3"')
                ), f"Unguarded /usr/bin/python3 call in {cid}:{idx}: {stripped}"

        # /bin/bash -n syntax check (stock macOS bash 3.2.57)
        proc = subprocess.run(["/bin/bash", "-n", str(script)], capture_output=True, text=True)
        assert proc.returncode == 0, f"/bin/bash -n failed for {cid}: {proc.stderr}"


def test_all_84_command_scripts_macos_bash32_sandbox_and_symlink_rejection(tmp_path):
    """Execute ALL 84 .command scripts under stock /bin/bash 3.2.57 with clean-Mac zero-CLT trap."""
    scripts = sorted(KITS_ROOT.glob("*/*.command"))
    assert len(scripts) == 84

    trap_bin = tmp_path / "trap_bin"
    trap_bin.mkdir()
    py_log = tmp_path / "py_trap.log"
    fake_py = trap_bin / "python3"
    fake_py.write_text(f'#!/bin/bash\necho "PYTHON3_INVOKED: $*" >> "{py_log}"\nexit 99\n', encoding="utf-8")
    os.chmod(fake_py, 0o755)
    # Simulate clean macOS without Xcode Command Line Tools installed
    fake_xs = trap_bin / "xcode-select"
    fake_xs.write_text("#!/bin/bash\nexit 2\n", encoding="utf-8")
    os.chmod(fake_xs, 0o755)

    for script in scripts:
        cid = script.parent.name
        home = tmp_path / f"home_{cid}"
        home.mkdir()
        env = {
            "HOME": str(home),
            "PATH": f"{trap_bin}:/usr/bin:/bin",
            "LC_ALL": "en_US.UTF-8",
        }
        proc = subprocess.run(
            ["/bin/bash", str(script)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=env,
            timeout=10,
        )
        err = proc.stderr.decode("utf-8", errors="replace")
        assert proc.returncode == 0, f"{cid} crashed on < /dev/null (rc={proc.returncode}): {err}"
        assert "unbound variable" not in err.lower(), f"{cid} unbound variable: {err}"
        assert "syntax error" not in err.lower(), f"{cid} syntax error: {err}"
        assert "command not found" not in err.lower(), f"{cid} command not found: {err}"

        if cid in PURE_CLOUD_NO_ORPHAN_IDS:
            assert not (home / "Documents/Oddot-Imports" / cid).exists(), (
                f"Pure-cloud script {cid} created orphan Oddot-Imports/{cid} folder!"
            )

        # Reject symlinked ~/Documents/Oddot-Imports across ALL 84 scripts
        sym_home = tmp_path / f"sym_{cid}"
        (sym_home / "Documents").mkdir(parents=True)
        outside = tmp_path / f"out_{cid}"
        outside.mkdir()
        (sym_home / "Documents/Oddot-Imports").symlink_to(outside)
        senv = {"HOME": str(sym_home), "PATH": f"{trap_bin}:/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
        sproc = subprocess.run(
            ["/bin/bash", str(script)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=senv,
            timeout=10,
        )
        assert sproc.returncode != 0, f"{cid} failed to reject symlinked Oddot-Imports"
        assert not (outside / cid).exists(), f"{cid} wrote through symlinked Oddot-Imports"

    assert not py_log.exists(), f"Clean-Mac python3 stub was invoked: {py_log.read_text()}"


def test_verified_real_world_endpoints_and_ux_in_command_scripts():
    expectations = {
        "tencent-meeting-mcp": ["https://meeting.tencent.com/ai-skill/", "https://mcp.meeting.tencent.com/mcp", "X-Tencent-Meeting-Token"],
        "zhihu-mcp": ["https://developer.zhihu.com/profile", "https://developer.zhihu.com/api/mcp/global_search/v1/sse"],
        "zhihu-open": ["https://openapi.zhihu.com"],
        "baidu-netdisk": ["https://mcp-pan.baidu.com/sse", "get_user_info", "file_semantics_search"],
        "smzdm": ["https://ai.zhidemai.com/skills", "https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp", "x-api-key"],
        "qq-music": ["https://a.y.qq.com", "comm/params"],
        "flight-master": ["https://fly.huoli.com/mcp/dast_mcp", "https://dast.133.cn"],
        "fliggy": ["https://open.fly.ai", "https://flyai.open.fliggy.com/mcp", "sample-fliggy.json"],
        "rollinggo-hotel": ["https://rollinggo.store/apply", "https://mcp.rollinggo.ai/mcp", "mcp.rollinggo.cn/mcp"],
        "qichacha": ["/mcp/company/stream", "/mcp/risk/stream", "/mcp/ipr/stream", "/mcp/operation/stream"],
        "tianyancha": ["/v1", "/mcp", "OAuth Bearer"],
        "finance-local": ["127.0.0.1:3000/mcp", "127.0.0.1:8081/mcp", "127.0.0.1:8000/mcp", "akshare-mcp"],
        "aqara-home": ["ai-echo.aqara.cn", "agent.aqara.com"],
        "qweather": ["专属 Host", "默认城市", "Ed25519"],
        "weibo": ["sample-weibo.json"],
    }
    for cid, needles in expectations.items():
        text = next((KITS_ROOT / cid).glob("*.command")).read_text(encoding="utf-8")
        for needle in needles:
            assert needle in text, f"Expected {needle!r} in {cid} .command script"
    # Dead baidu-netdisk endpoint must be gone
    bd_text = next((KITS_ROOT / "baidu-netdisk").glob("*.command")).read_text(encoding="utf-8")
    assert "mcp.pan.baidu.com" not in bd_text


def test_clipboard_pbpaste_sample_copy_and_flat_folder_safety(tmp_path):
    clip_cases = [
        ("xiaohongshu-community", "小红书分享 https://www.xiaohongshu.com/explore/65f1a2b3c4d5e60718293a4b", "notes.jsonl"),
        ("douyin", "抖音分享 https://www.douyin.com/video/7488001122334455667", "latest.json"),
        ("bilibili-community", "B站分享 https://www.bilibili.com/video/BV1DemoOddot01?p=2&t=45", "watchlist.jsonl"),
        ("kuaishou", "快手分享 https://www.kuaishou.com/short-video/3xDemoTest001", "shares.jsonl"),
        ("toutiao", "头条分享 https://www.toutiao.com/article/7450001122334455661/", "personal-notes.jsonl"),
        ("xiaoyuzhou-podcast", "小宇宙单集 https://www.xiaoyuzhoufm.com/episode/65abcd1234", "clipboard-episodes.jsonl"),
        ("dianping", "上海 南翔馒头殿 https://m.dianping.com/shop/12345 推荐小笼包", "my-dianping-notes.md"),
    ]
    for cid, clip_text, out_name in clip_cases:
        fake_bin = tmp_path / f"bin_{cid}"
        fake_bin.mkdir()
        pb = fake_bin / "pbpaste"
        pb.write_text(f"#!/bin/bash\nprintf '%s' {clip_text!r}\n", encoding="utf-8")
        os.chmod(pb, 0o755)
        xs = fake_bin / "xcode-select"
        xs.write_text("#!/bin/bash\nexit 2\n", encoding="utf-8")
        os.chmod(xs, 0o755)
        home = tmp_path / f"home_{cid}"
        home.mkdir()
        script = next((KITS_ROOT / cid).glob("*.command"))
        env = {"HOME": str(home), "PATH": f"{fake_bin}:/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
        proc = subprocess.run(["/bin/bash", str(script)], input="0\n", capture_output=True, text=True, env=env, timeout=10)
        assert proc.returncode == 0, f"{cid} [0] pbpaste failed: {proc.stderr}"
        out_f = home / "Documents/Oddot-Imports" / cid / out_name
        assert out_f.is_file(), f"{cid} missing {out_f}"
        raw = out_f.read_text(encoding="utf-8")
        if out_name.endswith(".json"):
            json.loads(raw)
        elif out_name.endswith(".jsonl"):
            json.loads(raw.strip().splitlines()[-1])

    # cn-bills: flat folder copy & same-directory no-data-loss guard
    home_cb = tmp_path / "home_cb"
    home_cb.mkdir()
    src_dir = tmp_path / "bills_in"
    src_dir.mkdir()
    (src_dir / "alipay.csv").write_text("col1,col2\nv1,v2\n", encoding="utf-8")
    script_cb = next((KITS_ROOT / "cn-bills").glob("*.command"))
    env_cb = {"HOME": str(home_cb), "PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
    r1 = subprocess.run(["/bin/bash", str(script_cb), str(src_dir)], stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env_cb)
    assert r1.returncode == 0, r1.stderr
    imp_cb = home_cb / "Documents/Oddot-Imports/cn-bills"
    assert (imp_cb / "alipay.csv").is_file()
    assert not (imp_cb / "bills_in").exists()
    r2 = subprocess.run(["/bin/bash", str(script_cb), str(imp_cb)], stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env_cb)
    assert r2.returncode == 0, r2.stderr
    assert (imp_cb / "alipay.csv").read_text(encoding="utf-8") == "col1,col2\nv1,v2\n"

    # bilibili-shelf: accepts .md and folders flat
    home_bs = tmp_path / "home_bs"
    home_bs.mkdir()
    bs_dir = tmp_path / "bili_in"
    bs_dir.mkdir()
    (bs_dir / "shelf.md").write_text("# 收藏\n- https://www.bilibili.com/video/BV1DemoOddot01\n", encoding="utf-8")
    script_bs = next((KITS_ROOT / "bilibili-shelf").glob("*.command"))
    env_bs = {"HOME": str(home_bs), "PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
    r_bs = subprocess.run(["/bin/bash", str(script_bs), str(bs_dir)], stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env_bs)
    assert r_bs.returncode == 0, r_bs.stderr
    assert (home_bs / "Documents/Oddot-Imports/bilibili-shelf/shelf.md").is_file()


def test_web_catalog_csp_search_filters_and_84_trust_tiers():
    ex_root = REPO_ROOT / "macOS/Tools/Exchange"
    html = (ex_root / "index.html").read_text(encoding="utf-8")
    js = (ex_root / "site.js").read_text(encoding="utf-8")
    css = (ex_root / "site.css").read_text(encoding="utf-8")

    # Strict server.py CSP compliance: zero inline scripts, zero inline event handlers, zero external URLs
    assert re.search(r'<script(?![^>]*\bsrc="site\.js")', html, re.I) is None
    assert re.search(r"\bon[a-z]+\s*=", html, re.I) is None
    assert "style=" not in html.lower()
    assert "innerHTML" not in js
    for fname, content in (("index.html", html), ("site.js", js), ("site.css", css)):
        assert "http://" not in content and "https://" not in content, f"External URL in {fname}"
        for bad in FORBIDDEN_EDITION_STRINGS:
            assert bad not in content, f"Forbidden edition string {bad!r} in {fname}"

    # Required UI elements: search bar, all 10 filter pills, #share form, zip+json download labels
    assert 'id="search"' in html
    assert 'id="share"' in html
    for pill_label in ("全部", "官方通道", "纯本地离线", "社区扩展", "办公笔记", "地图出行", "电商生活", "影音社交", "金融账单", "智能健康"):
        assert pill_label in html
    assert "下载指南脚本包 ↓" in js and "下载 JSON ↓" in js
    assert "社区第三方" in js and "官方通道" in js and "纯本地离线" in js

    # All 84 server.py IDS classified cleanly without overlap
    server_text = EXCHANGE_SERVER_PY.read_text(encoding="utf-8")
    m_ids = re.search(r"IDS\s*=\s*\[(.*?)\]", server_text, re.DOTALL)
    assert m_ids is not None
    server_ids = set(re.findall(r'"([a-z0-9-]+)"', m_ids.group(1)))
    assert len(server_ids) == 84

    off = set(re.findall(r"'([a-z0-9-]+)'", js.split("const OFFICIAL_IDS")[1].split("const LOCAL_OFFLINE_IDS")[0]))
    loc = set(re.findall(r"'([a-z0-9-]+)'", js.split("const LOCAL_OFFLINE_IDS")[1].split("const CATEGORY_MAP")[0]))
    assert not (off & loc)
    assert off.issubset(server_ids) and loc.issubset(server_ids)
    assert len(off) == 44 and len(loc) == 28 and len(server_ids - off - loc) == 12

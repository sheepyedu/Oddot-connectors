"""Comprehensive regression tests for all E1 audit fixes + 91-service bundled integration."""

from __future__ import annotations

import ast
import importlib.util
import json
import socket
import sqlite3
import subprocess
import sys
import threading
import urllib.error
import urllib.parse as url
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADAPTER_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
SYNC_SCRIPT = ROOT / "macOS/Tools/Exchange/sync_staged_adapters.py"
KITS_DIR = ROOT / "macOS/Tools/Exchange/kits"


def _load_adapter():
    spec = importlib.util.spec_from_file_location("existing40_fixes_cs", ADAPTER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_adapter()


def _run_cli(payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(ADAPTER_PATH)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        check=True,
        timeout=30,
    )
    return json.loads(proc.stdout.decode("utf-8"))


def _make_mcp_mock(tools_list, *, captured=None):
    def mock_raw(uri, headers, body=None, method=None):
        if (method or "").upper() == "GET" and "/sse" in uri:
            if captured is not None:
                captured.append((uri, dict(headers), None))
            return 200, {"Content-Type": "text/event-stream"}, b"event: endpoint\ndata: /messages?session_id=s_e1\n\n"
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            return (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "sess-e1"},
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode(),
            )
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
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
                        "result": {"content": [{"type": "text", "text": json.dumps({"called": req["params"]["name"]})}]},
                    }
                ).encode(),
            )
        raise AssertionError(f"unexpected MCP method: {m}")

    return mock_raw


def _build_minimal_xlsx(path: Path, rows: list[list[str]]):
    shared: list[str] = []
    shared_index: dict[str, int] = {}

    def intern(s: str) -> int:
        if s not in shared_index:
            shared_index[s] = len(shared)
            shared.append(s)
        return shared_index[s]

    def col_letter(idx: int) -> str:
        res = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(ord("A") + rem) + res
        return res

    def esc(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    row_xml_parts = []
    for r_idx, row in enumerate(rows, start=1):
        cell_parts = []
        for c_idx, val in enumerate(row):
            if val == "":
                continue
            ref = f"{col_letter(c_idx)}{r_idx}"
            si = intern(val)
            cell_parts.append(f'<c r="{ref}" t="s"><v>{si}</v></c>')
        row_xml_parts.append(f'<row r="{r_idx}">{"".join(cell_parts)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        "</worksheet>"
    )
    sst_items = "".join(f"<si><t>{esc(s)}</t></si>" for s in shared)
    sst_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared)}" uniqueCount="{len(shared)}">{sst_items}</sst>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", sst_xml.encode("utf-8"))
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))


# ---------------------------------------------------------------------------
# P0-2: weread import_file (nested arguments + local path + symlink/size guard)
# ---------------------------------------------------------------------------


def test_p0_2_weread_import_file_path_and_nested_arguments(tmp_path):
    note_md = tmp_path / "深度阅读笔记.md"
    note_md.write_text("# 标题\n正文内容", encoding="utf-8")
    note_html = tmp_path / "网页剪藏.html"
    note_html.write_text("<h1>剪藏</h1><p>内容</p>", encoding="utf-8")
    note_txt = tmp_path / "纯文本摘录.txt"
    note_txt.write_text("第一段\n第二段", encoding="utf-8")

    captured = []

    def mock_raw(uri, headers, body=None, method=None):
        payload = json.loads(body.decode("utf-8"))
        captured.append(payload)
        return 200, {"Content-Type": "application/json"}, json.dumps({"bookId": "b_imp", "title": payload["title"]}).encode()

    r_md = cs.weread_import("wrk-0123456789abcdef", path=str(note_md), transport_raw=mock_raw)
    assert r_md["ok"] is True
    assert captured[-1]["title"] == "深度阅读笔记"
    assert captured[-1]["format"] == "md"
    assert "正文内容" in captured[-1]["content"]

    r_html = cs.weread_import("wrk-0123456789abcdef", path=str(note_html), transport_raw=mock_raw)
    assert r_html["ok"] is True
    assert captured[-1]["title"] == "网页剪藏" and captured[-1]["format"] == "html"

    r_txt = cs.weread_import("wrk-0123456789abcdef", path=str(note_txt), transport_raw=mock_raw)
    assert r_txt["ok"] is True
    assert captured[-1]["title"] == "纯文本摘录" and captured[-1]["format"] == "txt"

    # Reject symlink
    sym = tmp_path / "sym.md"
    sym.symlink_to(note_md)
    with pytest.raises(cs.Failure, match="^size$"):
        cs.weread_import("wrk-0123456789abcdef", path=str(sym), transport_raw=mock_raw)

    # Reject > 5 MiB
    big = tmp_path / "big.md"
    big.write_bytes(b"A" * (5 * 1024 * 1024 + 10))
    with pytest.raises(cs.Failure, match="^size$"):
        cs.weread_import("wrk-0123456789abcdef", path=str(big), transport_raw=mock_raw)

    # CLI dispatch accepts action="import_file" with nested arguments (fails at auth/format cleanly without skipping)
    cli_err = _run_cli(
        {
            "kind": "weread",
            "action": "import_file",
            "secret": "wrk-0123456789abcdef",
            "arguments": {"title": "Bad", "content": "x", "format": "pdf"},
        }
    )
    assert cli_err == {"error": "format"}

    cli_sym = _run_cli(
        {
            "kind": "weread",
            "action": "import_file",
            "secret": "wrk-0123456789abcdef",
            "arguments": {"path": str(sym)},
        }
    )
    assert cli_sym == {"error": "size"}


# ---------------------------------------------------------------------------
# P0-4: MCP Write-Risk Fail-Closed Hardening & Tencent Docs list tool filter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tool",
    [
        {"name": "publish_trip", "annotations": {"readOnlyHint": True}},
        {"name": "confirm_ride", "annotations": {"readOnlyHint": True}},
        {"name": "reserve_hotel", "annotations": {"readOnlyHint": True}},
        {"name": "publish_hitch_trip", "annotations": {"readOnlyHint": True}},
        {"name": "dispatch_car", "annotations": {"readOnlyHint": True}},
        {"name": "unlock_smart_door", "annotations": {"readOnlyHint": True}},
        {"name": "withdraw_cash", "annotations": {"readOnlyHint": True}},
        {"name": "transfer_balance", "annotations": {"readOnlyHint": True}},
        {"name": "liquidate_position", "annotations": {"readOnlyHint": True}},
        {"name": "modify_meeting", "annotations": {"readOnlyHint": True}},
        {"name": "ota_firmware", "annotations": {"readOnlyHint": True}},
        {"name": "open_garage", "annotations": {"readOnlyHint": True}},
        {"name": "shut_valve", "annotations": {"readOnlyHint": True}},
        {"name": "ride_tool", "description": "立即发布行程", "annotations": {"readOnlyHint": True}},
        {"name": "ride_tool", "description": "确认约车下单", "annotations": {"readOnlyHint": True}},
        {"name": "ride_tool", "description": "取消行程", "annotations": {"readOnlyHint": True}},
        {"name": "pay_bill", "description": "发起支付", "annotations": {"readOnlyHint": True}},
        {"name": "doc_tool", "description": "删除或上传或分享文件", "annotations": {"readOnlyHint": True}},
        {"name": "get_and_publish_note", "annotations": {"readOnlyHint": True}},
        {"name": "benign_name", "annotations": {"readOnlyHint": False}},
        {"name": "get_status", "annotations": {"destructiveHint": True}},
    ],
)
def test_p0_4_mcp_tool_risk_fail_closed_blocks_spoofed_readonly_hint(tool):
    assert cs._mcp_tool_risk(tool) == "write"


@pytest.mark.parametrize(
    "tool",
    [
        {"name": "get_order_status", "description": "查询订单状态"},
        {"name": "list_scenes", "description": "列出场景"},
        {"name": "query_hitch_route", "description": "查询顺风车路线"},
        {"name": "estimate_ride_fare", "description": "估算打车费用"},
        {"name": "search_docs", "description": "检索文档（仅查询，无下单写入）"},
    ],
)
def test_p0_4_mcp_tool_risk_allows_genuine_read_queries(tool):
    assert cs._mcp_tool_risk(tool) == "read"


def test_p0_4_tencent_docs_list_tool_requires_read_risk():
    tools = [
        {"name": "share_recent_docs", "description": "分享最近文档"},
        {"name": "publish_recent_docs", "description": "发布文档", "annotations": {"readOnlyHint": True}},
        {"name": "recent_files", "description": "列举最近文档", "annotations": {"destructiveHint": True}},
        {"name": "list_my_docs", "description": "列出我的文档"},
    ]
    picked = cs._mcp_pick_tencent_docs_list_tool(tools)
    assert picked is not None and picked["name"] == "list_my_docs"


# ---------------------------------------------------------------------------
# P0-5: dida365 OAuth least-privilege tasks:read + fixed port 18765 w/ fallback
# ---------------------------------------------------------------------------


def test_p0_5_dida365_oauth_tasks_read_fixed_port_and_fallback():
    def _drive_oauth(expected_port_check):
        captured = {}

        class _NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        def fake_browser(start_url):
            def _worker():
                opener = urllib.request.build_opener(_NoRedir())
                try:
                    opener.open(start_url, timeout=5)
                except urllib.error.HTTPError as err:
                    assert err.code == 302
                    auth_url = err.headers["Location"]
                else:
                    raise AssertionError("expected 302")
                captured["auth_url"] = auth_url
                q = url.parse_qs(url.urlsplit(auth_url).query)
                cb = f"{q['redirect_uri'][0]}?code=ok_code&state={q['state'][0]}"
                with urllib.request.urlopen(cb, timeout=5) as resp:
                    assert resp.status == 200

            threading.Thread(target=_worker, daemon=True).start()
            return True

        def fake_token(uri, headers, body=None):
            captured["token_form"] = dict(url.parse_qsl(body.decode("utf-8")))
            return {"access_token": "acc_ro", "refresh_token": "ref_ro"}

        res = cs.oauth_login(
            "dida365",
            {"client_id": "cid_ro", "client_secret": "csec_ro", "scope": ""},
            transport=fake_token,
            open_browser=fake_browser,
        )
        assert json.loads(res["secret"])["refresh_token"] == "ref_ro"
        q = url.parse_qs(url.urlsplit(captured["auth_url"]).query)
        assert q["scope"] == ["tasks:read"]
        assert captured["token_form"]["scope"] == "tasks:read"
        expected_port_check(q["redirect_uri"][0])

    # 1) When 18765 is free, uses exact fixed loopback redirect_uri
    _drive_oauth(lambda ruri: assert_eq(ruri, "http://127.0.0.1:18765/callback"))

    # 2) When 18765 is occupied, fails cleanly with Failure("port_in_use") rather than mismatched random port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", 18765))
        blocker.listen(1)
        with pytest.raises(cs.Failure, match="^port_in_use$"):
            _drive_oauth(lambda ruri: None)


def assert_eq(a, b):
    assert a == b


def assert_true(cond):
    assert cond


# ---------------------------------------------------------------------------
# P0-6: xiaoyuzhou-podcast blank scope, bare apex, share text, OPML & TXT
# ---------------------------------------------------------------------------


def test_p0_6_xiaoyuzhou_blank_scope_apex_share_text_opml_and_txt(tmp_path):
    assert "xiaoyuzhoufm.com" in cs.HOSTS
    assert "www.xiaoyuzhoufm.com" in cs.HOSTS

    # 1) Blank scope -> clean ready receipt + fetch_episode tool
    rows_blank, tools_blank = cs.xiaoyuzhou_podcast_sync("")
    assert len(rows_blank) == 1 and rows_blank[0][0] == "xiaoyuzhou-podcast:ready"
    assert len(tools_blank) == 1 and tools_blank[0][0] == "fetch_episode"

    seen_uris = []
    html_body = (
        '<html><head><meta property="og:title" content="单集标题A"/>'
        '<meta property="og:description" content="播客简介A"/>'
        '<meta property="og:site_name" content="小宇宙"/></head></html>'
    ).encode("utf-8")

    def mock_xyz(uri, headers, body=None, method=None):
        seen_uris.append(uri)
        return 200, {"Content-Type": "text/html"}, html_body

    # 2) Bare apex + App share text with Chinese title and ?s=...
    share_text = "推荐单集《AI 时代个人知识库》 https://xiaoyuzhoufm.com/episode/ep_apex99?s=eyJ0eXAiOiJKV1QifQ== 快来收听！"
    rows_share, _ = cs.xiaoyuzhou_podcast_sync(share_text, transport_raw=mock_xyz)
    assert seen_uris[-1] == "https://www.xiaoyuzhoufm.com/episode/ep_apex99"
    assert len(rows_share) == 1 and rows_share[0][0] == "xiaoyuzhou-podcast:ep:ep_apex99"

    # 3) Local .opml file import
    opml = tmp_path / "podcasts.opml"
    opml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<opml version="2.0"><body>'
        '<outline text="科技早知道" title="科技早知道" xmlUrl="https://feeds.example.com/tech.xml" htmlUrl="https://www.xiaoyuzhoufm.com/podcast/p1"/>'
        "</body></opml>",
        encoding="utf-8",
    )
    rows_opml, _ = cs.xiaoyuzhou_podcast_sync(str(opml))
    assert len(rows_opml) == 1 and "科技早知道" in rows_opml[0][3] and "feeds.example.com/tech.xml" in rows_opml[0][4]

    # 4) Local .txt file containing share URLs
    txt = tmp_path / "episodes.txt"
    txt.write_text("收藏单集 https://xiaoyuzhoufm.com/episode/ep_txt123?s=foo\n", encoding="utf-8")
    seen_uris.clear()
    rows_txt, _ = cs.xiaoyuzhou_podcast_sync(str(txt), transport_raw=mock_xyz)
    assert seen_uris == ["https://www.xiaoyuzhoufm.com/episode/ep_txt123"]
    assert len(rows_txt) == 1 and rows_txt[0][0] == "xiaoyuzhou-podcast:ep:ep_txt123"


# ---------------------------------------------------------------------------
# P0-7: health-phr & finance-local /mcp suffix normalization
# ---------------------------------------------------------------------------


def test_p0_7_health_phr_and_finance_local_mcp_suffix_normalization():
    assert cs._resolve_local_mcp_endpoint("health-phr", "http://127.0.0.1:9100") == "http://127.0.0.1:9100/mcp"
    assert cs._resolve_local_mcp_endpoint("health-phr", "http://127.0.0.1:9100/") == "http://127.0.0.1:9100/mcp"
    assert cs._resolve_local_mcp_endpoint("finance-local", "http://127.0.0.1:3000") == "http://127.0.0.1:3000/mcp"
    assert cs._resolve_local_mcp_endpoint("finance-local", "http://127.0.0.1:3000/") == "http://127.0.0.1:3000/mcp"
    assert cs._resolve_local_mcp_endpoint("finance-local", "http://127.0.0.1:3000/mcp") == "http://127.0.0.1:3000/mcp"

    cap_h = []
    cs.health_phr_sync(
        "http://127.0.0.1:9100",
        "",
        transport_raw=_make_mcp_mock([{"name": "get_steps", "description": "步数", "inputSchema": {}}], captured=cap_h),
    )
    assert cap_h[0][0] == "http://127.0.0.1:9100/mcp"

    cap_f = []
    cs.finance_local_sync(
        "http://127.0.0.1:3000/",
        "",
        transport_raw=_make_mcp_mock([{"name": "get_quote", "description": "行情", "inputSchema": {}}], captured=cap_f),
    )
    assert cap_f[0][0] == "http://127.0.0.1:3000/mcp"


# ---------------------------------------------------------------------------
# P0-9.1: weread review pagination & bookmarklist completeness warnings
# ---------------------------------------------------------------------------


def test_p0_9_1_weread_review_pagination_and_completeness_warnings():
    review_synckeys = []

    def mock_weread(uri, headers, body=None, method=None):
        p = json.loads(body.decode("utf-8"))
        api = p["api_name"]
        if api == "/shelf/sync":
            return 200, {}, json.dumps({"books": [{"bookId": "b1", "title": "系统之美", "updateTime": 1767000000}]}).encode()
        if api == "/user/notebooks":
            return (
                200,
                {},
                json.dumps({"books": [{"bookId": "b1", "sort": 1767000000, "noteCount": 5, "reviewCount": 2, "book": {"title": "系统之美"}}]}).encode(),
            )
        if api == "/book/bookmarklist":
            # Only returns 1 of 5 notes -> triggers completeness mismatch warning!
            return (
                200,
                {},
                json.dumps({"updated": [{"bookmarkId": "m1", "markText": "反馈回路", "createTime": 1767001000}]}).encode(),
            )
        if api == "/review/list/mine":
            sk = p["synckey"]
            review_synckeys.append(sk)
            if sk == 0:
                return (
                    200,
                    {},
                    json.dumps(
                        {
                            "hasMore": 1,
                            "synckey": 1001,
                            "reviews": [{"reviewId": "r1", "review": {"bookId": "b1", "content": "想法一", "createTime": 1767002000}}],
                        }
                    ).encode(),
                )
            return (
                200,
                {},
                json.dumps(
                    {
                        "hasMore": 0,
                        "synckey": 1002,
                        "reviews": [{"reviewId": "r2", "review": {"bookId": "b1", "content": "想法二", "createTime": 1767003000}}],
                    }
                ).encode(),
            )
        raise AssertionError(api)

    rows, _ = cs.collect("weread", "wrk-0123456789abcdef", "", transport_raw=mock_weread)
    assert review_synckeys == [0, 1001]
    by_id = {r[0]: r for r in rows}
    assert "weread:review:r1" in by_id and "weread:review:r2" in by_id
    assert "完整性提示" in by_id["weread:highlights:b1"][4]
    assert "1/5" in by_id["weread:highlights:b1"][4]
    assert "weread:warnings" in by_id


# ---------------------------------------------------------------------------
# P0-9.2: social-snapshots mixed directory + Chinese JD/Douban CSV headers
# ---------------------------------------------------------------------------


def test_p0_9_2_social_snapshots_mixed_dir_and_cn_csv_headers(tmp_path):
    mix_dir = tmp_path / "mixed"
    mix_dir.mkdir()
    (mix_dir / "note.md").write_text("# 读书摘录\n混合目录测试", encoding="utf-8")
    (mix_dir / "jd.csv").write_text(
        "订单号,商品名称,实付金额,下单时间,订单状态\n"
        "309876543210,机械键盘 Pro,899.00,2026-12-10 12:00:00,已完成\n",
        encoding="utf-8",
    )
    (mix_dir / "douban.csv").write_text(
        "标题,类型,评分,短评,标记日期\n"
        "百年孤独,book,5,魔幻现实主义巅峰,2026-12-11\n",
        encoding="utf-8",
    )
    (mix_dir / "en.enex").write_text(
        '<?xml version="1.0"?><en-export><note><title>印象笔记一条</title><created>20261212T010000Z</created><content>正文</content></note></en-export>',
        encoding="utf-8",
    )

    rows = cs.social_snapshots_sync(str(mix_dir))
    prefixes = {r[0].split(":")[1] for r in rows}
    assert {"md", "jd", "douban", "enex"}.issubset(prefixes)

    jd_row = next(r for r in rows if ":jd:" in r[0])
    assert "机械键盘 Pro" in jd_row[3]
    assert "309****3210" in jd_row[4]
    assert "309876543210" not in jd_row[4] and "309876543210" not in jd_row[3]

    db_row = next(r for r in rows if ":douban:" in r[0])
    assert "豆瓣 · 百年孤独" == db_row[3] and "魔幻现实主义巅峰" in db_row[4]


# ---------------------------------------------------------------------------
# P0-9.3: ezbookkeeping < ¥1.00 minor-unit fix
# ---------------------------------------------------------------------------


def test_p0_9_3_ezbookkeeping_sub_yuan_minor_unit_fix():
    mcp_mock = _make_mcp_mock([{"name": "list_transactions", "description": "查账", "inputSchema": {}}])

    def mock_ebk(uri, headers, body=None, method=None):
        if uri.endswith("/mcp"):
            return mcp_mock(uri, headers, body, method)
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "result": {
                        "items": [
                            {"id": "small_50", "type": 3, "sourceAmount": 50, "time": 1767000000, "category": {"name": "零钱"}},
                            {"id": "small_1", "type": 3, "sourceAmount": 1, "time": 1767000100, "category": {"name": "测试"}},
                        ]
                    }
                }
            ).encode(),
        )

    rows, _ = cs.ezbookkeeping_sync("http://127.0.0.1:8080", "ebk_tok_123456", transport_raw=mock_ebk)
    by_id = {r[0]: r for r in rows}
    assert "¥0.50" in by_id["ezbookkeeping:tx:small_50"][3]
    assert "¥50.00" not in by_id["ezbookkeeping:tx:small_50"][3]
    assert "¥0.01" in by_id["ezbookkeeping:tx:small_1"][3]
    assert "近期支出合计：¥0.51" in by_id["ezbookkeeping:summary"][4]


# ---------------------------------------------------------------------------
# P0-9.4: cn-bills deduplication & hashed order_id
# ---------------------------------------------------------------------------


def test_p0_9_4_cn_bills_dedup_across_files_and_hashed_order_id(tmp_path):
    bill_dir = tmp_path / "bills"
    bill_dir.mkdir()
    csv_header = "交易时间,交易对方,商品说明,收/支,金额,收/付款方式,交易状态,交易订单号\n"
    (bill_dir / "part1.csv").write_text(
        csv_header
        + "2026-01-05 10:00:00,Spotify,会员,支出,20.00,余额,交易成功,RAW_ORDER_SECRET_001\n"
        + "2026-02-05 10:00:00,Spotify,会员,支出,20.00,余额,交易成功,RAW_ORDER_SECRET_002\n",
        encoding="utf-8",
    )
    # Overlapping export containing RAW_ORDER_SECRET_002 again!
    (bill_dir / "part2.csv").write_text(
        csv_header
        + "2026-02-05 10:00:00,Spotify,会员,支出,20.00,余额,交易成功,RAW_ORDER_SECRET_002\n",
        encoding="utf-8",
    )

    txs = cs.parse_cn_bills(bill_dir)
    assert len(txs) == 2

    rows = cs.cn_bills_sync(str(bill_dir))
    assert len(rows) == 3  # 1 summary + 2 unique txs
    summary = next(r for r in rows if r[0] == "cn-bills:summary")
    assert "总支出 ¥40.00" in summary[4]
    tx_ids = [r[0] for r in rows if r[0].startswith("cn-bills:tx:")]
    assert len(tx_ids) == 2
    for tid in tx_ids:
        assert "RAW_ORDER_SECRET" not in tid
        assert len(tid.split(":")[-1]) == 16


# ---------------------------------------------------------------------------
# P0-9.5: qweather non-200 JSON codes, flexible scope separator, type param
# ---------------------------------------------------------------------------


def test_p0_9_5_qweather_codes_flexible_scope_and_type_param():
    # Flexible scope separators preserving lon,lat
    assert cs._parse_qweather_scope("abc.qweatherapi.com|北京") == ("abc.qweatherapi.com", "北京")
    assert cs._parse_qweather_scope("abc.qweatherapi.com 北京") == ("abc.qweatherapi.com", "北京")
    assert cs._parse_qweather_scope("abc.qweatherapi.com,北京") == ("abc.qweatherapi.com", "北京")
    assert cs._parse_qweather_scope("abc.qweatherapi.com,116.41,39.92") == ("abc.qweatherapi.com", "116.41,39.92")
    assert cs._parse_qweather_scope("abc.qweatherapi.com 116.41,39.92") == ("abc.qweatherapi.com", "116.41,39.92")

    # Non-200 JSON codes MUST raise auth / rate / api (never fake "实况：—，?°C")
    for code, expected in (("401", "auth"), ("403", "auth"), ("402", "rate"), ("429", "rate"), ("400", "api"), ("500", "api")):
        def _bad_mock(uri, headers, body=None, method=None, _c=code):
            return 200, {"Content-Type": "application/json"}, json.dumps({"code": _c}).encode()

        with pytest.raises(cs.Failure, match=f"^{expected}$"):
            cs.qweather_query("qw_key_123456", "abc.qweatherapi.com,116.41,39.92", weather_type="now", transport_raw=_bad_mock)

    # type param routing: now, 3d, 7d, 24h, alert
    seen = []

    def mock_typed(uri, headers, body=None, method=None):
        seen.append(uri)
        if "/v7/weather/7d" in uri:
            return 200, {}, json.dumps({"code": "200", "daily": [{"fxDate": f"2026-12-0{i}", "textDay": "晴", "textNight": "晴", "tempMin": "0", "tempMax": "10"} for i in range(1, 8)]}).encode()
        if "/v7/weather/24h" in uri:
            return 200, {}, json.dumps({"code": "200", "hourly": [{"fxTime": "2026-12-29T12:00+08:00", "text": "晴", "temp": "8"}]}).encode()
        if "/weatheralert/v1/current" in uri:
            return 200, {}, json.dumps({"code": "204", "alerts": []}).encode()
        raise AssertionError(uri)

    r7 = cs.qweather_lookup("qw_key_123456", "abc.qweatherapi.com 116.41,39.92", weather_type="7d", transport_raw=mock_typed)
    assert r7["type"] == "7d" and len(r7["daily"]) == 7 and "/v7/weather/7d" in seen[-1]
    r24 = cs.qweather_lookup("qw_key_123456", "abc.qweatherapi.com 116.41,39.92", weather_type="24h", transport_raw=mock_typed)
    assert r24["type"] == "24h" and len(r24["hourly"]) == 1 and "/v7/weather/24h" in seen[-1]
    ral = cs.qweather_lookup("qw_key_123456", "abc.qweatherapi.com 116.41,39.92", weather_type="alert", transport_raw=mock_typed)
    assert ral["type"] == "alert" and ral["alerts"] == []


# ---------------------------------------------------------------------------
# P0-9.6: state-grid YYYY年MM月 dates, .xlsx, directory scan, peak/valley/tier
# ---------------------------------------------------------------------------


def test_p0_9_6_state_grid_cn_dates_xlsx_dir_and_peak_valley(tmp_path):
    sg_dir = tmp_path / "sg"
    sg_dir.mkdir()
    _build_minimal_xlsx(
        sg_dir / "2025_bills.xlsx",
        [
            ["账单月份", "用电量(kWh)", "峰电量", "谷电量", "阶梯", "电费(元)", "余额", "户号"],
            ["2025年3月", "310.5", "200.0", "110.5", "第一阶梯", "168.20", "95.00", "110022334455"],
            ["2025/04", "280.0", "180.0", "100.0", "第一阶梯", "151.00", "244.00", "110022334455"],
        ],
    )
    (sg_dir / "may.csv").write_text("日期,用电量,电费\n2025.05,295.0,160.0\n", encoding="utf-8")
    # Corrupted file in same directory -> skipped with warning!
    (sg_dir / "broken.json").write_text("{not valid json", encoding="utf-8")

    rows = cs.state_grid_sync(str(sg_dir))
    summary = next(r for r in rows if r[0] == "state-grid:summary")
    assert "2025-03" in summary[4] and "2025-04" in summary[4] and "2025-05" in summary[4]
    assert "峰电量 380.00 kWh" in summary[4] and "谷电量 210.50 kWh" in summary[4]
    assert "第一阶梯" in summary[4]
    assert "broken.json" in summary[4]
    assert "110022334455" not in "\n".join(r[4] for r in rows)


# ---------------------------------------------------------------------------
# P0-9.7: kuaidi100 parse_parcel_sms +86 masking & PII scrubbing
# ---------------------------------------------------------------------------


def test_p0_9_7_kuaidi100_plus86_phone_never_tracking_and_raw_text_scrubbed():
    sms = "【菜鸟驿站】您的包裹已到东区菜鸟驿站，取件码 2-1-8899，联系快递员 +8613800138000 或 86 139-1234-5678。"
    res = cs.parse_parcel_sms(sms)
    assert res["ok"] is True
    assert res["pickup_code"] == "2-1-8899"
    assert res["tracking_number"] == ""  # Phone MUST NOT be mistaken for tracking number!
    assert "13800138000" not in res["raw_text"]
    assert "139-1234-5678" not in res["raw_text"]
    assert "***8000" in res["raw_text"]


# ---------------------------------------------------------------------------
# P0-9.8: google-workspace, slack, ms-teams, wechat-export null/encoding fixes
# ---------------------------------------------------------------------------


def test_p0_9_8_null_guards_and_wechat_gb18030(tmp_path):
    # Google Calendar null summary & location + null files in drive
    def mock_gcal(uri, headers, body=None):
        if "calendar" in uri:
            return {"items": [{"id": "ev1", "start": {"date": "2026-12-29"}, "summary": None, "location": None}]}
        return {"files": None}

    cal_rows, _ = cs.collect("google-workspace", "g_token_123456", "calendar", transport=mock_gcal)
    assert len(cal_rows) == 1 and cal_rows[0][3] == "Event" and cal_rows[0][4] == ""
    drv_rows, _ = cs.collect("google-workspace", "g_token_123456", "drive", transport=mock_gcal)
    assert drv_rows == []

    # Slack app.slack.com/client/T.../C... URL + user: None
    def mock_slack(uri, headers, body=None):
        assert "channel=C98765432" in uri
        return {"ok": True, "messages": [{"ts": "1767000000.000100", "user": None, "text": "Bot alert"}], "has_more": False}

    sl_rows, _ = cs.collect("slack", "xoxb-1234567890", "https://app.slack.com/client/T11223344/C98765432", transport=mock_slack)
    assert len(sl_rows) == 1 and "C98765432 · bot" == sl_rows[0][3]

    # MS Teams displayName: None
    def mock_teams(uri, headers, body=None):
        return {
            "value": [
                {
                    "id": "m1",
                    "createdDateTime": "2026-12-29T10:00:00Z",
                    "from": {"user": {"displayName": None}},
                    "body": {"contentType": "text", "content": "Hello Teams"},
                }
            ]
        }

    tm_rows, _ = cs.collect("ms-teams", "ms_token_123456", "chat_12345", transport=mock_teams)
    assert len(tm_rows) == 1 and tm_rows[0][3] == "Teams"

    # wechat-export GB18030 CSV
    gb_csv = tmp_path / "wx_gb.csv"
    gb_csv.write_bytes("时间,会话,内容,方向\n2026-12-28 10:00:00,产品讨论群,你好世界,收到\n".encode("gb18030"))
    wx_rows = cs.archive(str(gb_csv))
    assert len(wx_rows) == 1 and wx_rows[0][3] == "产品讨论群" and wx_rows[0][4] == "你好世界"


# ---------------------------------------------------------------------------
# P0-9.9 & P0-9.10 & P0-9.11 & P1-6 & P2-3
# ---------------------------------------------------------------------------


def test_ctrip_cubox_rss_invoices_health_bilibili_dingtalk_wps_neodb_webdav_rail_zhihu(tmp_path):
    # 1) ctrip-wendao city/days
    ctrip_body = []

    def mock_ctrip(uri, headers, body=None, method=None):
        ctrip_body.append(json.loads(body.decode("utf-8")))
        return 200, {}, json.dumps({"data": {"answer": "成都 3 日游"}}).encode()

    cs.ctrip_wendao_query("wendao_tok_123456", "美食推荐", city="成都", days=3, transport_raw=mock_ctrip)
    assert ctrip_body[-1] == {"query": "美食推荐", "city": "成都", "days": 3}

    # 2) cubox url kwarg + directory scan
    cb_dir = tmp_path / "cubox_dir"
    cb_dir.mkdir()
    (cb_dir / "a.md").write_text("# 标题一\nhttps://example.com/a\n> 高亮内容", encoding="utf-8")
    (cb_dir / "b.json").write_text(json.dumps([{"id": "b1", "title": "标题二", "url": "https://example.com/b"}]), encoding="utf-8")
    cb_rows, _ = cs.cubox_sync("", str(cb_dir))
    assert len(cb_rows) == 2

    cb_posted = []

    def mock_cb(uri, headers, body=None, method=None):
        cb_posted.append(json.loads(body.decode("utf-8")))
        return 200, {}, json.dumps({"code": 200}).encode()

    cs.cubox_save_bookmark("cbx_key_123456", url="https://python.org", content="备用说明", transport_raw=mock_cb)
    assert cb_posted[-1]["type"] == "url" and cb_posted[-1]["content"] == "https://python.org" and cb_posted[-1]["description"] == "备用说明"

    # 3) rss-feeds: CLOUD, OPML, secret ONLY for local/RSSHub, per-feed isolation
    assert "rss-feeds" in cs.CLOUD
    opml = tmp_path / "subs.opml"
    opml.write_text(
        '<opml version="2.0"><body>'
        '<outline xmlUrl="http://127.0.0.1:1200/local/feed"/>'
        '<outline xmlUrl="https://public.example.org/rss.xml"/>'
        '<outline xmlUrl="https://broken.example.org/rss.xml"/>'
        "</body></opml>",
        encoding="utf-8",
    )
    rss_seen = []

    def mock_rss(uri, headers, body=None, method=None):
        rss_seen.append((uri, dict(headers)))
        if "broken.example.org" in uri:
            return 500, {}, b"err"
        return 200, {}, b"<rss version='2.0'><channel><title>F</title><item><title>T</title><guid>g1</guid></item></channel></rss>"

    rss_rows = cs.rss_feeds_sync(str(opml), secret="rsshub_secret_999", transport_raw=mock_rss)
    assert len(rss_rows) == 2
    local_req = next(h for u, h in rss_seen if "127.0.0.1" in u)
    pub_req = next(h for u, h in rss_seen if "public.example.org" in u)
    assert local_req.get("X-RSSHub-Key") == "rsshub_secret_999"
    assert "X-RSSHub-Key" not in pub_req and "Authorization" not in pub_req
    assert all("rsshub_secret_999" not in r[4] for r in rss_rows)

    # 4) cn-invoices: China 数电 .xml + XXE rejection + recursive scan + per-file resilience
    inv_dir = tmp_path / "inv_root"
    nested = inv_dir / "2026" / "12"
    nested.mkdir(parents=True)
    (nested / "dzfp_ok.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<EInvoice><Header><EIid>26112000000999888777</EIid></Header>"
        "<EInvoiceData><BasicInformation><IssueTime>2026-12-18</IssueTime>"
        "<TotalTax-includedAmount>256.80</TotalTax-includedAmount></BasicInformation>"
        "<BuyerInformation><BuyerName>买方公司</BuyerName><BuyerIdNum>91110000111111111A</BuyerIdNum></BuyerInformation>"
        "<SellerInformation><SellerName>卖方公司</SellerName><SellerIdNum>91310000222222222B</SellerIdNum></SellerInformation>"
        "</EInvoiceData></EInvoice>",
        encoding="utf-8",
    )
    xxe_xml = tmp_path / "xxe.xml"
    xxe_xml.write_text('<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><EInvoice><EIid>&xxe;</EIid></EInvoice>', encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        cs.parse_cn_invoices(xxe_xml)
    (nested / "bad.xml").write_text("<!DOCTYPE x><EInvoice/>", encoding="utf-8")
    inv_rows = cs.cn_invoices_sync(str(inv_dir))
    inv_sum = next(r for r in inv_rows if r[0] == "cn-invoices:summary")
    assert "¥256.80" in inv_sum[4] and "bad.xml" in inv_sum[4]

    # 5) health-phr: export.zip streaming + out-of-order true min first_ms + .md report + directory scan
    hdir = tmp_path / "health_all"
    hdir.mkdir()
    zpath = hdir / "export.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "apple_health_export/export.xml",
            '<?xml version="1.0"?><HealthData>'
            '<Record type="HKQuantityTypeIdentifierStepCount" unit="count" startDate="2026-12-28 18:00:00 +0800" value="300"/>'
            '<Record type="HKQuantityTypeIdentifierStepCount" unit="count" startDate="2026-12-28 06:00:00 +0800" value="700"/>'
            "</HealthData>",
        )
    (hdir / "2026体检报告.md").write_text("# 2026 年度体检报告\n血糖正常，血压 118/76。", encoding="utf-8")
    hrows, _ = cs.health_phr_sync(str(hdir))
    hmap = {r[0]: r for r in hrows}
    assert "2026-12-28T06:00:00+08:00 ~ 2026-12-28T18:00:00+08:00" in hmap["health-phr:daily:2026-12-28:StepCount"][4]
    assert any(r[0].startswith("health-phr:report:") and "体检报告" in r[3] for r in hrows)

    # 6) bilibili-shelf: .md + directory scan + bad JSON -> Failure("format")
    bdir = tmp_path / "bili"
    bdir.mkdir()
    (bdir / "fav.md").write_text("## 编程\n- [手写编译器](https://www.bilibili.com/video/BV1ab411c7mD)\n", encoding="utf-8")
    brows = cs.bilibili_shelf_sync(str(bdir))
    assert len(brows) == 1 and brows[0][0] == "bilibili-shelf:BV1ab411c7mD"
    bad_json = tmp_path / "bad_bili.json"
    bad_json.write_text("{bad", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        cs.bilibili_shelf_sync(str(bad_json))

    # 7) dingtalk & wps365: directory scan + local MCP URL mode
    dt_dir = tmp_path / "dt_dir"
    dt_dir.mkdir()
    (dt_dir / "1.jsonl").write_text(json.dumps({"id": "d1", "title": "钉钉目录项", "time": "2026-12-28T10:00:00Z"}), encoding="utf-8")
    assert len(cs.dingtalk_sync("", str(dt_dir))) == 1
    dt_mcp_rows, dt_mcp_tools = cs.dingtalk_sync(
        "", "http://127.0.0.1:8899", transport_raw=_make_mcp_mock([{"name": "list_todos", "description": "待办", "inputSchema": {}}])
    )
    assert dt_mcp_rows[0][0] == "dingtalk:catalog" and dt_mcp_tools[0][0] == "list_todos"

    wps_dir = tmp_path / "wps_dir"
    wps_dir.mkdir()
    (wps_dir / "1.json").write_text(json.dumps([{"id": "w1", "name": "WPS目录项", "mtime": 1767000000}]), encoding="utf-8")
    assert len(cs.wps365_sync("", str(wps_dir))) == 1
    wps_mcp_rows, wps_mcp_tools = cs.wps365_sync(
        "", "http://127.0.0.1:8898", transport_raw=_make_mcp_mock([{"name": "list_files", "description": "云文档", "inputSchema": {}}])
    )
    assert wps_mcp_rows[0][0] == "wps365:catalog" and wps_mcp_tools[0][0] == "list_files"

    # 8) neodb dropped shelf
    assert any(k == "dropped" for k, _ in cs._NEODB_SHELVES)
    seen_shelves = []

    def mock_neodb(uri, headers, body=None, method=None):
        seen_shelves.append(uri)
        if "/dropped" in uri:
            return 200, {}, json.dumps({"pages": 1, "data": [{"item": {"uuid": "d1", "title": "弃坑书", "category": "book"}, "created_time": "2026-12-20T00:00:00Z"}]}).encode()
        return 200, {}, json.dumps({"pages": 1, "data": []}).encode()

    nd_rows = cs.neodb_sync("neodb_tok_123456", "", transport_raw=mock_neodb)
    assert any("/api/me/shelf/dropped" in u for u in seen_shelves)
    assert any("已放弃" in r[3] for r in nd_rows)

    # 9) webdav-drives default :80/:443 normalization
    dav_xml = (
        b'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">'
        b'<d:response><d:href>http://127.0.0.1:80/dav/a.md</d:href>'
        b"<d:propstat><d:prop><d:displayname>a.md</d:displayname><d:getcontentlength>5</d:getcontentlength></d:prop></d:propstat></d:response>"
        b"</d:multistatus>"
    )

    def mock_dav(uri, headers, body=None, method=None):
        if method == "PROPFIND":
            return 207, {}, dav_xml
        return 200, {}, b"hello"

    dav_rows = cs.webdav_drives_sync("http://127.0.0.1/dav/", "", transport_raw=mock_dav)
    assert len(dav_rows) == 2

    # 10) rail-12306 train_types filter
    station_js = "var station_names='@bjn|北京南|VNP|bjn|bjn|0|||@shq|上海虹桥|AOH|shhq|shhq|1|||';"

    def _mk_row(no):
        f = [""] * 36
        f[1], f[3], f[6], f[7], f[8], f[9], f[10], f[11], f[30] = "预订", no, "VNP", "AOH", "08:00", "12:00", "04:00", "Y", "有"
        return "|".join(f)

    def mock_rail(uri, headers, body=None, method=None):
        if uri == cs.RAIL_STATION_JS_URL:
            return 200, {}, station_js.encode()
        return 200, {}, json.dumps({"status": True, "data": {"map": {}, "result": [_mk_row("G1"), _mk_row("D321"), _mk_row("K101")]}}).encode()

    r_gd = cs.rail_12306_query_tickets("北京南", "上海虹桥", "2026-12-30", train_types="G,D", transport_raw=mock_rail)
    assert [t["train_no"] for t in r_gd["trains"]] == ["G1", "D321"]

    # 11) zhihu-open limit param
    def mock_zh(uri, headers, body=None, method=None):
        return 200, {}, json.dumps({"data": {"items": [{"id": str(i), "title": f"T{i}"} for i in range(10)]}}).encode()

    zres = cs.zhihu_open_search("zh_tok_123456", "AI", limit=3, transport_raw=mock_zh)
    assert zres["count"] == 3

    # 12) _validate_uri lowercase netloc + _mcp_endpoint prefix stripping + _read_xlsx_rows bad zip
    assert cs._validate_uri("https://DOCS.QQ.COM/openapi/mcp").scheme == "https"
    u_amap, _ = cs._mcp_endpoint("amap-maps", "key=amap_secret_123")
    assert u_amap == "https://mcp.amap.com/mcp?key=amap_secret_123"
    _, h_cy = cs._mcp_endpoint("caiyun-weather", "X-Caiyun-API-Key: cy_secret_123")
    assert h_cy == {"X-Caiyun-API-Key": "cy_secret_123"}
    _, h_em = cs._mcp_endpoint("eastmoney", "em_api_key: em_secret_123")
    assert h_em == {"em_api_key": "em_secret_123"}
    _, h_mc = cs._mcp_endpoint("mcdonalds", "Authorization: Bearer mcd_secret_123")
    assert h_mc == {"Authorization": "Bearer mcd_secret_123"}

    bad_xlsx = tmp_path / "corrupt.xlsx"
    bad_xlsx.write_bytes(b"PK\x03\x04corrupted_not_valid_zip")
    with pytest.raises(cs.Failure, match="^format$"):
        cs._read_xlsx_rows(bad_xlsx)


# ---------------------------------------------------------------------------
# PART 2: Full 91-Service Bundled Integration, Zero exec(), Call-Time Risk Gates
# ---------------------------------------------------------------------------


def test_part2_sync_script_idempotent_zero_exec_and_isolated_91_services():
    # 1) sync_staged_adapters.py --check passes under isolated python3.12 -I -S -B
    chk = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(SYNC_SCRIPT), "--check"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "UP TO DATE" in chk.stdout

    # 2) Zero exec()/eval() calls in connector_sources.py AST
    tree = ast.parse(ADAPTER_PATH.read_text(encoding="utf-8"), filename=str(ADAPTER_PATH))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in ("exec", "eval"), f"Forbidden {node.func.id}() at line {node.lineno}"

    # 3) Isolated python3.12 -I -S -B import verifies exact 91 services & exports
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            (
                f"import sys\nsys.path.insert(0, {str(ADAPTER_PATH.parent)!r})\n"
                "import connector_sources as cs\n"
                "assert len(cs.SERVICES) == 91\n"
                "assert len(set(cs.SERVICES)) == 91\n"
                "assert len(cs._STAGED_SYNC_WITH_SECRET) == 20\n"
                "assert len(cs._STAGED_SYNC_LOCAL) == 24\n"
                "assert len(cs.STAGED_ADAPTER_SPECS) == 44\n"
                "assert 'devapi.qweather.com' not in cs.HOSTS\n"
                "for s in list(cs._STAGED_SYNC_WITH_SECRET) + list(cs._STAGED_SYNC_LOCAL):\n"
                "    assert callable(getattr(cs, s.replace('-', '_') + '_sync'))\n"
                "print('BUNDLED_91_OK', len(cs.SERVICES), len(cs.HOSTS), len(cs.CLOUD))\n"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    parts = proc.stdout.strip().split()
    assert parts[0] == "BUNDLED_91_OK"
    assert int(parts[1]) == 91
    assert int(parts[2]) >= 71
    assert int(parts[3]) == 55


def test_part2_call_time_write_risk_enforcement_all_7_connectors():
    called = []
    mock_raw = _make_mcp_mock([], captured=called)

    # Every single one of the 7 write-gated connectors MUST reject write tools BEFORE any network call!
    write_cases = [
        ("baidu-netdisk", "bd_tok_123456", "upload_file", ""),
        ("baidu-netdisk", "bd_tok_123456", "share_link", ""),
        ("baidu-netdisk", "bd_tok_123456", "delete_file", ""),
        ("xiaohongshu-community", "", "publish_note", "http://127.0.0.1:18060/mcp"),
        ("xiaohongshu-community", "", "post_comment", "http://127.0.0.1:18060/mcp"),
        ("fliggy", "fg_tok_123456", "book_flight", ""),
        ("flight-master", "fm_tok_123456", "create_order", ""),
        ("tencent-meeting-mcp", "tm_tok_123456", "schedule_meeting", ""),
        ("tencent-meeting-mcp", "tm_tok_123456", "cancel_meeting", ""),
        ("tongcheng", "tc_tok_123456", "submit_booking", "http://127.0.0.1:8088/mcp"),
        ("toutiao", "", "publish_article", "http://127.0.0.1:18090/mcp"),
    ]
    for kind, tok, tool_name, scope in write_cases:
        with pytest.raises(cs.Failure, match="^write_blocked$"):
            cs.mcp_call_tool(kind, tok, tool_name, {}, scope=scope, transport_raw=mock_raw)
    assert called == []  # Zero network traffic leaked!

    # Read-only allowlisted tools succeed cleanly
    read_cases = [
        ("baidu-netdisk", "bd_tok_123456", "file_list", ""),
        ("xiaohongshu-community", "", "list_notes", "http://127.0.0.1:18060/mcp"),
        ("fliggy", "fg_tok_123456", "search_flights", ""),
        ("flight-master", "fm_tok_123456", "get_flight_status", ""),
        ("tencent-meeting-mcp", "tm_tok_123456", "get_meeting_schedule", ""),
        ("tongcheng", "tc_tok_123456", "get_trip_list", "http://127.0.0.1:8088/mcp"),
        ("toutiao", "", "get_hot_news", "http://127.0.0.1:18090/mcp"),
    ]
    for kind, tok, tool_name, scope in read_cases:
        res = cs.mcp_call_tool(kind, tok, tool_name, {}, scope=scope, transport_raw=mock_raw)
        assert res["ok"] is True

    # Explicit user confirmation (allow_write=True) permits the call
    res_confirmed = cs.mcp_call_tool(
        "baidu-netdisk", "bd_tok_123456", "delete_file", {"path": "/tmp"}, allow_write=True, transport_raw=mock_raw
    )
    assert res_confirmed["ok"] is True


def test_part2_cli_dispatch_bundled_adapters_and_live_actions(tmp_path):
    # 1) Offline LiveMCP actions via isolated CLI (python3.12 -I -S -B)
    sf_res = _run_cli(
        {
            "kind": "sf-express",
            "action": "sf_express_parse_waybill",
            "arguments": {"text": "【顺丰速运】运单号 SF1234567890123 已派送至西门丰巢柜，取件码 889900，联系13800138000"},
        }
    )
    assert sf_res["ok"] is True and sf_res["waybill"] == "SF1234567890123"

    cn_res = _run_cli(
        {
            "kind": "cainiao",
            "action": "cainiao_parse_notice",
            "arguments": {"text": "【菜鸟驿站】您的圆通包裹 YT1234567890123 已到达阳光小区菜鸟驿站，取件码 4-2-1098。"},
        }
    )
    assert cn_res["ok"] is True and cn_res["pickup_code_masked"]

    # 2) Bundled local sync end-to-end via isolated CLI using kit sample files (if present) + synthetic files
    flomo_html = tmp_path / "flomo.html"
    flomo_html.write_text(
        '<div class="memo"><div class="time">2026-12-28 10:00:00</div><div class="content"><p>#阅读 本地捆绑验证成功</p></div></div>',
        encoding="utf-8",
    )
    flomo_out = _run_cli({"kind": "flomo", "root": str(tmp_path), "scope": str(flomo_html)})
    assert flomo_out["count"] >= 1
    with closing(sqlite3.connect(tmp_path / "flomo/snapshot.sqlite3")) as db:
        ev = db.execute("SELECT body FROM events").fetchall()
    assert any("本地捆绑验证成功" in r[0] for r in ev)

    # 3) Bundled sample-based CLI sync across multiple staged batches (c1, c2, c3, d1, d2)
    sample_checks = [
        ("taobao", "sample-taobao.csv"),
        ("meituan", "sample-meituan.json"),
        ("sf-express", "sample-sf-express.txt"),
        ("cainiao", "sample-cainiao.txt"),
        ("qunar", "sample-qunar.json"),
        ("keep-fitness", "sample-keep-fitness.gpx"),
    ]
    for kind, sample_name in sample_checks:
        sample_path = KITS_DIR / kind / sample_name
        if sample_path.is_file():
            out = _run_cli({"kind": kind, "root": str(tmp_path), "scope": str(sample_path)})
            assert out.get("count", 0) >= 1, f"{kind} CLI sync failed: {out}"
            assert (tmp_path / kind / "snapshot.sqlite3").is_file()

    # 4) Verify all 9 LiveMCP action functions are exported & callable without manually passing cs
    for action_fn in (
        "flomo_search",
        "zhihu_mcp_search",
        "baidu_maps_query",
        "tencent_maps_query",
        "fliggy_query",
        "weibo_search",
        "smzdm_search",
        "sf_express_parse_waybill",
        "cainiao_parse_notice",
    ):
        assert callable(getattr(cs, action_fn)), f"Missing module-level export: {action_fn}"

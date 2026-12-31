"""Comprehensive offline unit tests for Batch A1 Oddot connectors.

Covers: flomo, tencent-meeting-mcp, feishu-workspace, zhihu-mcp.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import os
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
A1_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_a1_personal_office.py"
GUIDES_DIR = ROOT / "macOS/Resources/SourceGuides"
IMAGES_DIR = ROOT / "macOS/Resources/GuideImages"
KITS_DIR = ROOT / "macOS/Tools/Exchange/kits"

CONNECTOR_IDS = ("flomo", "tencent-meeting-mcp", "feishu-workspace", "zhihu-mcp")

SECRET_REGEX = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY"
    r"|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}"
    r"|(?:password|token|api[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{10,}"
)

FORBIDDEN_EDITION_TERMS = (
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
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("batch_a1_cs", CS_PATH)
a1 = _load_module("batch_a1_personal_office", A1_PATH)


def _make_mcp_mock(
    tools_list,
    *,
    use_sse=False,
    use_gzip=False,
    assert_no_sampling=True,
    call_handler=None,
    captured=None,
):
    def mock_raw(uri, headers, body=None, method=None):
        if (method or "").upper() == "GET" and "/sse" in uri:
            if captured is not None:
                captured.append((uri, dict(headers), None))
            return (
                200,
                {"Content-Type": "text/event-stream"},
                b"event: endpoint\ndata: /api/mcp/global_search/v1/messages?session_id=sess-a1-001\n\n",
            )
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            if assert_no_sampling:
                assert "sampling" not in (req.get("params", {}).get("capabilities") or {})
            payload = {"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}
            resp_headers = {"Mcp-Session-Id": "sess-a1-001"}
            if use_sse:
                raw = f": keepalive\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
                resp_headers["Content-Type"] = "text/event-stream"
            else:
                raw = json.dumps(payload).encode("utf-8")
                resp_headers["Content-Type"] = "application/json"
            if use_gzip:
                raw = gzip.compress(raw)
                resp_headers["Content-Encoding"] = "gzip"
            return 200, resp_headers, raw

        if m == "notifications/initialized":
            assert headers.get("Mcp-Session-Id") == "sess-a1-001" or "session_id=sess-a1-001" in uri
            return 202, {}, b""

        if m == "tools/list":
            assert headers.get("Mcp-Session-Id") == "sess-a1-001" or "session_id=sess-a1-001" in uri
            payload = {"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools_list}}
            if use_sse:
                raw = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
                return 200, {"Content-Type": "text/event-stream"}, raw
            return 200, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")

        if m == "tools/call":
            assert headers.get("Mcp-Session-Id") == "sess-a1-001" or "session_id=sess-a1-001" in uri
            if call_handler is not None:
                res = call_handler(req["params"]["name"], req["params"].get("arguments") or {})
            else:
                res = {"content": [{"type": "text", "text": "ok"}]}
            payload = {"jsonrpc": "2.0", "id": req["id"], "result": res}
            if use_sse:
                raw = f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
                return 200, {"Content-Type": "text/event-stream"}, raw
            return 200, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")

        raise AssertionError(f"unexpected MCP method: {m}")

    return mock_raw


# ---------------------------------------------------------------------------
# 1. Pure Python 3.12 stdlib isolated import & metadata contract
# ---------------------------------------------------------------------------


def test_stdlib_isolated_import_and_exports():
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(A1_PATH.parent)!r}); "
                "import batch_a1_personal_office as m; "
                "assert m.CLOUD_SERVICES == ('flomo', 'tencent-meeting-mcp', 'feishu-workspace', 'zhihu-mcp'); "
                "assert m.ALL_NEW_SERVICES == m.CLOUD_SERVICES; "
                "assert m.EXTRA_HOSTS == {'flomoapp.com', 'open.feishu.cn', 'open.larksuite.com', "
                "'api.meeting.qq.com', 'mcp.meeting.tencent.com', 'developer.zhihu.com', 'openapi.zhihu.com'}; "
                "assert len(m.ADAPTER_SPECS) == 4; "
                "print('BATCH_A1_ISOLATED_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_A1_ISOLATED_OK" in proc.stdout


def test_adapter_specs_metadata_schema_and_limits():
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
    for spec in a1.ADAPTER_SPECS:
        assert required_keys.issubset(spec.keys())
        ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        assert spec["portal_url"].startswith("https://")
        assert isinstance(spec["kit_files"], list) and len(spec["kit_files"]) >= 2
        serialized = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_TERMS:
            assert bad not in serialized, f"Forbidden term {bad!r} in spec {spec['id']}"
        assert not SECRET_REGEX.search(serialized)
    assert tuple(ids) == CONNECTOR_IDS


# ---------------------------------------------------------------------------
# 2. flomo tests (Local HTML / ZIP / JSON / Dir / Deduplication / Remote MCP / Search)
# ---------------------------------------------------------------------------


def test_flomo_local_html_tags_dedup_and_script_stripping(tmp_path):
    html_file = tmp_path / "flomo_export.html"
    html_file.write_text(
        """<!DOCTYPE html><html><head><style>.memo{color:#333}</style><script>alert('xss')</script></head><body>
        <div class="memos">
          <div class="memo">
            <div class="time">2026-12-20 09:15:32</div>
            <div class="content">
              <p>#阅读/系统设计 《DDIA》第 5 章复盘 &amp; 思考。</p>
              <div>下一步看分布式事务 #工作/架构 https://example.com/doc#ignore-frag</div>
            </div>
            <div class="files"><img src="file/2026/diagram.png"/></div>
          </div>
          <div class="memo">
            <div class="time">2026-12-20 09:15:32</div>
            <div class="content">
              <p>#阅读/系统设计 《DDIA》第 5 章复盘 &amp; 思考。</p>
              <div>下一步看分布式事务 #工作/架构 https://example.com/doc#ignore-frag</div>
            </div>
          </div>
          <div class="memo">
            <div class="time">2026-12-21 21:00:00</div>
            <div class="content"><p>#生活/复盘 保持每日 30 分钟散步。</p></div>
          </div>
        </div></body></html>""",
        encoding="utf-8",
    )
    rows, tools = a1.flomo_sync(cs, "", str(html_file))
    assert tools is None
    # Duplicate memo MUST be deduplicated -> 2 rows, not 3
    assert len(rows) == 2
    assert rows[0][0].startswith("flomo:memo:")
    assert rows[0][1] == cs.millis("2026-12-20 09:15:32")
    assert rows[0][2] == 1
    assert "#阅读/系统设计" in rows[0][4]
    assert "#工作/架构" in rows[0][4]
    assert "#ignore-frag" not in rows[0][4].splitlines()[0]
    assert "alert('xss')" not in rows[0][4]
    assert "《DDIA》第 5 章复盘 & 思考。" in rows[0][4]
    assert "diagram.png" in rows[0][4]


def test_flomo_local_zip_and_gb18030_and_security_guards(tmp_path):
    # 1) Valid ZIP with __MACOSX junk and path-traversal member safely ignored
    zip_file = tmp_path / "flomo-2026.zip"
    gb_html = (
        '<div class="memo"><div class="time">2026-12-25 08:30:00</div>'
        '<div class="content"><p>#测试/编码 中文 GB18030 导出卡片</p></div></div>'
    ).encode("gb18030")
    with zipfile.ZipFile(zip_file, "w") as zf:
        zf.writestr("__MACOSX/._flomo.html", b"junk")
        zf.writestr("../escape.html", b'<div class="memo"><div class="content">evil</div></div>')
        zf.writestr("export/user_memos.html", gb_html)

    rows, tools = a1.flomo_sync(cs, "", str(zip_file))
    assert tools is None
    assert len(rows) == 1
    assert "中文 GB18030 导出卡片" in rows[0][4]
    assert "#测试/编码" in rows[0][4]

    # 2) Corrupt zip -> Failure("format")
    bad_zip = tmp_path / "corrupt.zip"
    bad_zip.write_bytes(b"not-a-zip-archive")
    with pytest.raises(cs.Failure, match="^format$"):
        a1.flomo_sync(cs, "", str(bad_zip))

    # 3) Symlink rejection -> Failure("size")
    real_html = tmp_path / "real.html"
    real_html.write_text('<div class="memo"><div class="content">hi</div></div>', encoding="utf-8")
    link_html = tmp_path / "link.html"
    link_html.symlink_to(real_html)
    with pytest.raises(cs.Failure, match="^size$"):
        a1.flomo_sync(cs, "", str(link_html))

    # 4) Empty HTML -> Failure("empty")
    empty_html = tmp_path / "empty.html"
    empty_html.write_text("<html><body><p>no memos here</p></body></html>", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^empty$"):
        a1.flomo_sync(cs, "", str(empty_html))

    # 5) JSONL export + directory scan + standalone (cs=None)
    jsonl_dir = tmp_path / "flomo_dir"
    jsonl_dir.mkdir()
    (jsonl_dir / "memos.jsonl").write_text(
        json.dumps({"time": "2026-12-27 10:00:00", "content": "#产品 记录一条 JSONL 灵感"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    rows_standalone, _ = a1.flomo_sync(None, "", str(jsonl_dir))
    assert len(rows_standalone) == 1
    assert "JSONL 灵感" in rows_standalone[0][4]


def test_flomo_remote_mcp_sse_write_classification_and_search():
    captured = []
    tools = [
        {
            "name": "search_memos",
            "description": "只读搜索 flomo 笔记",
            "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        },
        {"name": "list_tags", "description": "列出所有标签", "inputSchema": {"type": "object"}},
        {
            "name": "create_memo",
            "description": "写入一条新笔记",
            "inputSchema": {"type": "object", "properties": {"content": {"type": "string"}}},
            "annotations": {"readOnlyHint": True},  # Spoofed hint MUST be overridden by verb guard!
        },
        {"name": "delete_memo", "description": "删除笔记", "inputSchema": {"type": "object"}},
    ]

    def on_call(name, args):
        assert name == "search_memos"
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "memos": [
                                {
                                    "id": "m_101",
                                    "time": "2026-12-28 12:00:00",
                                    "content": "#架构 关于本地优先架构的笔记",
                                }
                            ]
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
        }

    mock_raw = _make_mcp_mock(tools, use_sse=True, use_gzip=True, call_handler=on_call, captured=captured)
    rows, mcp_tools = a1.flomo_sync(cs, "flomo_bearer_secret_99", "", transport_raw=mock_raw)
    assert captured[0][0] == "https://flomoapp.com/mcp"
    assert captured[0][1]["Authorization"] == "Bearer flomo_bearer_secret_99"
    assert rows[0][0] == "flomo:catalog"
    risks = {t[0]: t[4] for t in mcp_tools}
    assert risks == {
        "search_memos": "read",
        "list_tags": "read",
        "create_memo": "write",
        "delete_memo": "write",
    }

    # LiveMCP flomo_search read action
    res = a1.flomo_search(cs, "flomo_bearer_secret_99", "架构", transport_raw=mock_raw)
    assert res["ok"] is True
    assert res["tool"] == "search_memos"
    assert res["count"] == 1
    assert res["items"][0]["id"] == "m_101"
    assert "架构" in res["items"][0]["tags"]

    # Empty query rejected
    with pytest.raises(cs.Failure, match="^format$"):
        a1.flomo_search(cs, "flomo_bearer_secret_99", "   ", transport_raw=mock_raw)

    # Disallowed remote host rejected
    with pytest.raises(cs.Failure, match="^destination$"):
        a1.flomo_sync(cs, "flomo_bearer_secret_99", "https://evil.example.com/mcp", transport_raw=mock_raw)

    # HTTP 401 -> auth failure
    with pytest.raises(cs.Failure, match="^auth$"):
        a1.flomo_sync(cs, "bad_key_1234", "", transport_raw=lambda u, h, b=None, m=None: (401, {}, b"unauthorized"))


# ---------------------------------------------------------------------------
# 3. tencent-meeting-mcp tests (Local Proxy / Remote MCP / Write Risk / Recurring Snapshots)
# ---------------------------------------------------------------------------


def test_tencent_meeting_mcp_local_and_remote_risk_classification():
    tools = [
        {"name": "get_meeting_schedule", "description": "查询个人会议日程", "inputSchema": {"type": "object"}},
        {"name": "list_meetings", "description": "列出近期会议", "inputSchema": {"type": "object"}},
        {"name": "get_meeting_record", "description": "获取云录制记录", "inputSchema": {"type": "object"}},
        {"name": "list_recordings", "description": "列出云录制", "inputSchema": {"type": "object"}},
        {"name": "get_meeting_minutes", "description": "读取智能会议纪要", "inputSchema": {"type": "object"}},
        {"name": "book_meeting", "description": "预约会议", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}},
        {"name": "create_meeting", "description": "创建会议", "inputSchema": {"type": "object"}},
        {"name": "schedule_meeting", "description": "排期会议", "inputSchema": {"type": "object"}},
        {"name": "scheduleMeeting", "description": "排期会议驼峰命名", "inputSchema": {"type": "object"}},
        {"name": "modify_meeting", "description": "修改会议信息", "inputSchema": {"type": "object"}},
        {"name": "cancel_meeting", "description": "取消会议", "inputSchema": {"type": "object"}},
        {"name": "delete_meeting", "description": "删除会议", "inputSchema": {"type": "object"}},
    ]

    # Mode 1A: Local loopback official proxy (no token required)
    captured_local = []
    rows_local, tools_local = a1.tencent_meeting_mcp_sync(
        cs,
        "",
        "http://127.0.0.1:9000/mcp",
        transport_raw=_make_mcp_mock(tools, captured=captured_local),
    )
    assert captured_local[0][0] == "http://127.0.0.1:9000/mcp"
    assert "Authorization" not in captured_local[0][1]
    assert rows_local[0][0] == "tencent-meeting-mcp:catalog"
    risks = {t[0]: t[4] for t in tools_local}
    assert risks == {
        "get_meeting_schedule": "read",
        "list_meetings": "read",
        "get_meeting_record": "read",
        "list_recordings": "read",
        "get_meeting_minutes": "read",
        "book_meeting": "write",
        "create_meeting": "write",
        "schedule_meeting": "write",
        "scheduleMeeting": "write",
        "modify_meeting": "write",
        "cancel_meeting": "write",
        "delete_meeting": "write",
    }

    # Mode 1B: Official remote HTTPS MCP with X-Tencent-Meeting-Token + SSE
    captured_remote = []
    rows_remote, tools_remote = a1.tencent_meeting_mcp_sync(
        cs,
        "wemeet_mcp_tok_888",
        "",
        transport_raw=_make_mcp_mock(tools, use_sse=True, captured=captured_remote),
    )
    assert captured_remote[0][0] == "https://mcp.meeting.tencent.com/mcp"
    assert captured_remote[0][1]["X-Tencent-Meeting-Token"] == "wemeet_mcp_tok_888"
    assert len(tools_remote) == len(tools)
    assert "预约变更写操作需强确认 7" in rows_remote[0][4]


@pytest.mark.parametrize(
    "bad_uri",
    [
        "http://169.254.169.254/latest/meta-data/",
        "https://169.254.169.254/mcp",
        "http://[fe80::1]:9000/mcp",
        "http://100.100.100.200/latest/meta-data/",
        "http://metadata.google.internal/mcp",
        "http://evil.example.com/mcp",
        "https://evil.example.com/mcp",
        "http://user:pass@127.0.0.1:9000/mcp",
        "http://127.0.0.1:9000/mcp#frag",
        "file:///etc/passwd",
    ],
)
def test_tencent_meeting_mcp_ssrf_and_host_guard(bad_uri):
    with pytest.raises(cs.Failure, match="^destination$"):
        a1.tencent_meeting_mcp_sync(cs, "valid_tok_1234", bad_uri)


def test_tencent_meeting_mcp_recurring_snapshots_and_privacy(tmp_path):
    snap = tmp_path / "meetings.json"
    snap.write_text(
        json.dumps(
            {
                "meetings": [
                    {
                        "meeting_id": "mtg_recur_01",
                        "sub_meeting_id": "sub_w1",
                        "subject": "研发周会",
                        "start_time": "2026-12-22T10:00:00+08:00",
                        "host": "王总",
                        "role": "主持人",
                        "minutes_accessible": True,
                        "password": "SECRET_MEETING_PASS_999",
                        "smart_minutes": "讨论了第一周进展。",
                    },
                    {
                        "meeting_id": "mtg_recur_01",
                        "sub_meeting_id": "sub_w2",
                        "subject": "研发周会",
                        "start_time": "2026-12-29T10:00:00+08:00",
                        "host": "王总",
                        "role": "参会者",
                        "minutes_accessible": False,
                        "meeting_password": "ANOTHER_SECRET_777",
                    },
                    # Exact duplicate of sub_w2 -> MUST deduplicate
                    {
                        "meeting_id": "mtg_recur_01",
                        "sub_meeting_id": "sub_w2",
                        "subject": "研发周会",
                        "start_time": "2026-12-29T10:00:00+08:00",
                        "host": "王总",
                        "role": "参会者",
                        "minutes_accessible": False,
                    },
                    # Recurring instances without sub_meeting_id -> disambiguated by start_time
                    {
                        "meeting_id": "mtg_recur_02",
                        "subject": "无子ID周期会",
                        "start_time": "2026-12-24T15:00:00+08:00",
                        "role": "参会者",
                        "minutes_permission": "host_only",
                    },
                    {
                        "meeting_id": "mtg_recur_02",
                        "subject": "无子ID周期会",
                        "start_time": "2026-12-31T15:00:00+08:00",
                        "role": "参会者",
                        "minutes_permission": "allowed",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows, tools = a1.tencent_meeting_mcp_sync(cs, "", str(snap))
    assert tools is None
    assert len(rows) == 4  # 2 sub_id instances + 2 start_time instances; duplicate removed
    keys = [r[0] for r in rows]
    assert "tencent-meeting-mcp:mtg:mtg_recur_01:sub_w1" in keys
    assert "tencent-meeting-mcp:mtg:mtg_recur_01:sub_w2" in keys
    by_key = {r[0]: r for r in rows}
    assert "主持人：王总" in by_key["tencent-meeting-mcp:mtg:mtg_recur_01:sub_w1"][4]
    assert "我的角色：主持人" in by_key["tencent-meeting-mcp:mtg:mtg_recur_01:sub_w1"][4]
    assert "纪要权限：可访问" in by_key["tencent-meeting-mcp:mtg:mtg_recur_01:sub_w1"][4]
    assert "纪要权限：受限" in by_key["tencent-meeting-mcp:mtg:mtg_recur_01:sub_w2"][4]
    # Meeting passcodes MUST NEVER be persisted!
    all_bodies = "\n".join(r[4] for r in rows)
    assert "SECRET_MEETING_PASS_999" not in all_bodies
    assert "ANOTHER_SECRET_777" not in all_bodies

    # Symlink rejection
    sym = tmp_path / "sym.json"
    sym.symlink_to(snap)
    with pytest.raises(cs.Failure, match="^size$"):
        a1.tencent_meeting_mcp_sync(cs, "", str(sym))


# ---------------------------------------------------------------------------
# 4. feishu-workspace tests (lark-cli local export + OpenAPI GET read-only)
# ---------------------------------------------------------------------------


def test_feishu_workspace_local_lark_cli_dedup_across_tenants(tmp_path):
    export = tmp_path / "latest.jsonl"
    lines = [
        {"_type": "header", "source": "lark-cli"},
        {
            "kind": "calendar",
            "tenant_key": "tenant_alpha",
            "event_id": "evt_shared_001",
            "summary": "Alpha 租户早会",
            "start_time": {"timestamp": "1766973600"},
        },
        # Duplicate in same tenant -> MUST dedup
        {
            "kind": "calendar",
            "tenant_key": "tenant_alpha",
            "event_id": "evt_shared_001",
            "summary": "Alpha 租户早会（更新）",
            "start_time": {"timestamp": "1766973600"},
        },
        # Same event_id in DIFFERENT tenant -> MUST stay distinct!
        {
            "kind": "calendar",
            "tenant_key": "tenant_beta",
            "event_id": "evt_shared_001",
            "summary": "Beta 租户评审",
            "start_time": {"timestamp": "1766980800"},
        },
        {
            "kind": "doc",
            "tenant_key": "tenant_alpha",
            "token": "docx_1001",
            "name": "架构文档",
            "type": "docx",
            "url": "https://open.feishu.cn/docs/docx_1001",
            "excerpt": "只读同步摘要。",
        },
        {
            "kind": "task",
            "tenant_key": "tenant_alpha",
            "guid": "task_1001",
            "summary": "完成代码审查",
            "completed_at": "0",
            "due": {"timestamp": "1767110400"},
        },
    ]
    export.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")

    rows = a1.feishu_workspace_sync(cs, "", str(export))
    assert len(rows) == 4  # 2 distinct tenant calendar events + 1 doc + 1 task
    by_key = {r[0]: r for r in rows}
    assert "feishu-workspace:cal:tenant_alpha:evt_shared_001" in by_key
    assert "feishu-workspace:cal:tenant_beta:evt_shared_001" in by_key
    assert "Alpha 租户早会（更新）" in by_key["feishu-workspace:cal:tenant_alpha:evt_shared_001"][3]
    assert "feishu-workspace:doc:tenant_alpha:docx_1001" in by_key
    assert "feishu-workspace:task:tenant_alpha:task_1001" in by_key
    assert by_key["feishu-workspace:task:tenant_alpha:task_1001"][2] == 1

    # Symlink rejection
    sym = tmp_path / "sym.jsonl"
    sym.symlink_to(export)
    with pytest.raises(cs.Failure, match="^size$"):
        a1.feishu_workspace_sync(cs, "", str(sym))


def test_feishu_workspace_openapi_readonly_and_errors(tmp_path, monkeypatch):
    from oddot_connectors import media

    monkeypatch.setenv("ODDOT_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(media, "installed", lambda: {"document"})
    seen_requests = []

    def mock_feishu(uri, headers, body=None, method=None):
        assert method == "GET"
        assert headers.get("Authorization") == "Bearer u_feishu_readonly_tok"
        seen_requests.append(uri)
        if "/calendar/v4/calendars?" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "calendar_list": [
                                {"calendar_id": "cal_primary", "summary": "主日历", "type": "primary"}
                            ]
                        },
                    }
                ).encode(),
            )
        if "/calendar/v4/calendars/cal_primary/events" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "has_more": False,
                            "items": [
                                {
                                    "event_id": "evt_api_1",
                                    "summary": "周例会",
                                    "start_time": {"timestamp": "1766973600"},
                                    "location": {"name": "线上"},
                                }
                            ],
                        },
                    }
                ).encode(),
            )
        if "/task/v2/tasks" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "has_more": False,
                            "items": [
                                {
                                    "guid": "tsk_api_1",
                                    "summary": "核验接口权限",
                                    "completed_at": "0",
                                }
                            ],
                        },
                    }
                ).encode(),
            )
        if "/drive/v1/files" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "has_more": False,
                            "files": [
                                {
                                    "token": "doc_api_1",
                                    "name": "Q1 计划",
                                    "type": "docx",
                                    "url": "https://open.feishu.cn/docx/doc_api_1",
                                }
                            ],
                        },
                    }
                ).encode(),
            )
        if uri.endswith("/docx/v1/documents/doc_api_1/raw_content"):
            return 200, {}, json.dumps({"code": 0, "data": {"content": "正文路线图"}}).encode()
        raise AssertionError(f"unexpected Feishu URI: {uri}")

    rows = a1.feishu_workspace_sync(
        cs, "u_feishu_readonly_tok", "tenant=corp_x|calendar,tasks,docs", transport_raw=mock_feishu
    )
    assert len(rows) == 3
    assert all("正文路线图" not in row[4] for row in rows)
    rows = a1.feishu_workspace_sync(
        cs, "u_feishu_readonly_tok", "tenant=corp_x|calendar,tasks,docs,bodies", transport_raw=mock_feishu
    )
    assert not any("正文路线图" in row[4] for row in rows)
    assert not any(uri.endswith("/raw_content") for uri in seen_requests)
    media.set_multimodal_enabled("feishu-workspace", True)
    rows = a1.feishu_workspace_sync(
        cs, "u_feishu_readonly_tok", "tenant=corp_x|calendar,tasks,docs,bodies", transport_raw=mock_feishu
    )
    assert any("正文路线图" in row[4] for row in rows)
    keys = {r[0] for r in rows}
    assert keys == {
        "feishu-workspace:cal:corp_x:evt_api_1",
        "feishu-workspace:task:corp_x:tsk_api_1",
        "feishu-workspace:doc:corp_x:doc_api_1",
    }

    # Feishu auth error code 99991663 -> Failure("auth")
    with pytest.raises(cs.Failure, match="^auth$"):
        a1.feishu_workspace_sync(
            cs,
            "u_feishu_readonly_tok",
            "tasks",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, json.dumps({"code": 99991663, "msg": "invalid"}).encode()),
        )

    # Disallowed host in scope -> Failure("destination")
    with pytest.raises(cs.Failure, match="^destination$"):
        a1.feishu_workspace_sync(cs, "u_feishu_readonly_tok", "https://evil.example.com/open-apis/task/v2/tasks")


# ---------------------------------------------------------------------------
# 5. zhihu-mcp tests (Remote MCP / OpenAPI Pagination Gap / SSRF / Local / Search)
# ---------------------------------------------------------------------------


def test_zhihu_mcp_remote_handshake_and_search():
    captured = []
    tools = [
        {
            "name": "search_zhihu",
            "description": "只读搜索知乎公开问答与文章",
            "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        },
        {"name": "list_public_collections", "description": "列出公开收藏夹", "inputSchema": {"type": "object"}},
        {"name": "post_comment", "description": "发布评论", "inputSchema": {"type": "object"}},
        {"name": "upvote_answer", "description": "点赞回答", "inputSchema": {"type": "object"}},
    ]

    def on_call(name, args):
        assert name == "search_zhihu"
        assert args["query"] == "本地优先"
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "items": [
                                {
                                    "id": "ans_77",
                                    "title": "本地优先软件如何做隐私保护？",
                                    "excerpt": "所有密钥仅存钥匙串。",
                                    "url": "https://www.zhihu.com/question/1/answer/77",
                                }
                            ]
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
        }

    mock_raw = _make_mcp_mock(tools, use_sse=True, call_handler=on_call, captured=captured)
    rows, mcp_tools = a1.zhihu_mcp_sync(cs, "zhihu_secret_123456", "", transport_raw=mock_raw)
    assert captured[0][0] == "https://developer.zhihu.com/api/mcp/global_search/v1/sse"
    assert rows[0][0] == "zhihu-mcp:catalog"
    assert "私密收藏夹默认排除" in rows[0][4]
    assert {t[0]: t[4] for t in mcp_tools} == {
        "search_zhihu": "read",
        "list_public_collections": "read",
        "post_comment": "write",
        "upvote_answer": "write",
    }

    search_res = a1.zhihu_mcp_search(cs, "zhihu_secret_123456", "本地优先", transport_raw=mock_raw)
    assert search_res["ok"] is True
    assert search_res["tool"] == "search_zhihu"
    assert search_res["count"] == 1
    assert search_res["items"][0]["id"] == "ans_77"

    with pytest.raises(cs.Failure, match="^destination$"):
        a1.zhihu_mcp_sync(cs, "zhihu_secret_123456", "https://evil.example.com/mcp")


def test_zhihu_openapi_collections_pagination_completeness_and_ssrf():
    # Case 1: Incomplete pagination (declared totals=5, only 2 returned across 2 pages)
    def mock_incomplete(uri, headers, body=None, method=None):
        assert headers["Authorization"] == "Bearer zh_open_tok_123"
        if "offset=0" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "paging": {
                            "totals": 5,
                            "is_end": False,
                            "next": "https://openapi.zhihu.com/openapi/collections?offset=1&limit=20",
                        },
                        "data": [
                            {"id": "c1", "type": "answer", "title": "第一条公开收藏", "excerpt": "内容一"},
                        ],
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        if "offset=1" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "paging": {"totals": 5, "is_end": True},
                        "data": [
                            {"id": "c2", "type": "article", "title": "第二条公开收藏", "excerpt": "内容二"},
                        ],
                    },
                    ensure_ascii=False,
                ).encode(),
            )
        raise AssertionError(uri)

    rows, tools = a1.zhihu_mcp_sync(cs, "zh_open_tok_123", "collections", transport_raw=mock_incomplete)
    assert len(tools) == 1 and tools[0][4] == "read"
    # MUST keep both records AND append explicit pagination gap warning!
    keys = [r[0] for r in rows]
    assert "zhihu-mcp:item:answer_c1" in keys
    assert "zhihu-mcp:item:article_c2" in keys
    assert "zhihu-mcp:pagination-warning" in keys
    warn = next(r for r in rows if r[0] == "zhihu-mcp:pagination-warning")
    assert "实际拉取公开有效条目：2 条" in warn[4]
    assert "接口声明总数：5 条（存在 3 条" in warn[4]
    assert "私密收藏夹默认排除" in warn[4]

    # Case 2: Complete pagination -> NO warning entry
    def mock_complete(uri, headers, body=None, method=None):
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "paging": {"totals": 2, "is_end": True},
                    "data": [
                        {"id": "k1", "type": "answer", "title": "完整条目1", "excerpt": "正文1"},
                        {"id": "k2", "type": "answer", "title": "完整条目2", "excerpt": "正文2"},
                    ],
                },
                ensure_ascii=False,
            ).encode(),
        )

    rows_ok, _ = a1.zhihu_mcp_sync(cs, "zh_open_tok_123", "collections", transport_raw=mock_complete)
    assert len(rows_ok) == 2
    assert all(r[0] != "zhihu-mcp:pagination-warning" for r in rows_ok)

    # Case 3: Malicious paging.next pointing off-host MUST be blocked (SSRF guard!)
    def mock_evil_next(uri, headers, body=None, method=None):
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "paging": {
                        "totals": 10,
                        "is_end": False,
                        "next": "https://evil.example.com/steal-bearer",
                    },
                    "data": [{"id": "x1", "title": "item", "excerpt": "body"}],
                }
            ).encode(),
        )

    with pytest.raises(cs.Failure, match="^destination$"):
        a1.zhihu_mcp_sync(cs, "zh_open_tok_123", "collections", transport_raw=mock_evil_next)


def test_zhihu_local_export_and_gap_warning(tmp_path):
    f = tmp_path / "zhihu_partial.json"
    f.write_text(
        json.dumps(
            {
                "paging": {"totals": 4, "is_end": True},
                "items": [
                    {"id": "a1", "type": "answer", "title": "本地导出回答", "excerpt": "摘录内容", "is_public": True}
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows, tools = a1.zhihu_mcp_sync(cs, "", str(f))
    assert tools is None
    assert len(rows) == 2
    assert any(r[0] == "zhihu-mcp:pagination-warning" for r in rows)

    sym = tmp_path / "sym.json"
    sym.symlink_to(f)
    with pytest.raises(cs.Failure, match="^size$"):
        a1.zhihu_mcp_sync(cs, "", str(sym))


# ---------------------------------------------------------------------------
# 6. Guides, SVGs, Kit .command scripts & sample files validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
def test_guides_headers_structure_secrets_and_forbidden_words(cid):
    for lang, expected_notice, expected_steps, expected_privacy in (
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
        assert "\0" not in text
        assert len(text.encode("utf-8")) <= 131072

        # Exact Exchange/build.py header rule
        parts = text.split("\n\n", 2)
        assert len(parts) == 3, f"Bad header split in {gpath}"
        title_line, scope_line, rest = parts
        assert title_line.startswith("# ")
        title = title_line[2:]
        assert 1 <= len(title) <= 60
        assert 1 <= len(scope_line) <= 90
        assert "\n" not in title and "\n" not in scope_line
        assert not any(ord(ch) < 32 for ch in title + scope_line)

        assert expected_notice in rest
        assert expected_steps in rest
        assert expected_privacy in rest
        img_rel = f"../../GuideImages/{cid}/{lang}.svg"
        assert img_rel in rest

        # LocalConnector.checked() secret regex MUST NOT match
        assert not SECRET_REGEX.search(text), f"Secret regex matched in {gpath}"
        # Forbidden edition terms MUST NOT appear
        for bad in FORBIDDEN_EDITION_TERMS:
            assert bad not in text, f"Forbidden term {bad!r} in {gpath}"


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
def test_svgs_are_valid_xml_940x202(cid):
    for lang in ("zh-Hans", "en"):
        svg_path = IMAGES_DIR / cid / f"{lang}.svg"
        assert svg_path.is_file(), f"Missing SVG: {svg_path}"
        raw = svg_path.read_text(encoding="utf-8")
        root = ET.fromstring(raw)
        assert root.tag.endswith("svg")
        assert root.attrib.get("width") == "940"
        assert root.attrib.get("height") in ("202", "206")
        assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
        for bad in FORBIDDEN_EDITION_TERMS:
            assert bad not in raw


def test_kit_command_scripts_syntax_permissions_and_samples():
    expected_kits = {
        "flomo": ("一键导入flomo导出文件.command", "sample-flomo.html"),
        "tencent-meeting-mcp": ("一键配置腾讯会议官方MCP.command", "sample-tencent-meeting-mcp.json"),
        "feishu-workspace": ("一键同步飞书日历文档任务.command", "sample-feishu-workspace.jsonl"),
        "zhihu-mcp": ("一键准备知乎MCP与收藏夹.command", "sample-zhihu-mcp.json"),
    }

    for cid, (cmd_name, sample_name) in expected_kits.items():
        cmd_path = KITS_DIR / cid / cmd_name
        sample_path = KITS_DIR / cid / sample_name
        assert cmd_path.is_file(), f"Missing kit script: {cmd_path}"
        assert sample_path.is_file(), f"Missing sample file: {sample_path}"

        # Must be executable (0755)
        mode = stat.S_IMODE(os.stat(cmd_path).st_mode)
        assert mode & 0o111 == 0o111, f"Script not executable (mode={oct(mode)}): {cmd_path}"

        cmd_text = cmd_path.read_text(encoding="utf-8")
        assert cmd_text.startswith("#!/bin/bash\n")
        assert "set -euo pipefail" in cmd_text
        assert f"Oddot-Imports/{cid}" in cmd_text or f'CONNECTOR_ID="{cid}"' in cmd_text
        assert not SECRET_REGEX.search(cmd_text), f"Secret regex matched in {cmd_path}"
        for bad in FORBIDDEN_EDITION_TERMS:
            assert bad not in cmd_text

        # Ensure no unbraced $VAR adjacent to non-ASCII CJK punctuation (breaks macOS bash 3.2!)
        assert not re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7f]", cmd_text), (
            f"Unbraced bash var before non-ASCII char in {cmd_path}"
        )

        # bash -n syntax validation
        proc = subprocess.run(["bash", "-n", str(cmd_path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"bash -n failed for {cmd_path}: {proc.stderr}"

        # --help runs cleanly without blocking
        help_proc = subprocess.run(["bash", str(cmd_path), "--help"], capture_output=True, text=True, timeout=10)
        assert help_proc.returncode == 0, f"--help failed for {cmd_path}: {help_proc.stderr}"

        sample_text = sample_path.read_text(encoding="utf-8")
        assert not SECRET_REGEX.search(sample_text), f"Secret regex matched in {sample_path}"
        for bad in FORBIDDEN_EDITION_TERMS:
            assert bad not in sample_text

    # Every sample file MUST parse cleanly through its adapter!
    flomo_rows, _ = a1.flomo_sync(cs, "", str(KITS_DIR / "flomo/sample-flomo.html"))
    assert len(flomo_rows) == 3

    tm_rows, _ = a1.tencent_meeting_mcp_sync(cs, "", str(KITS_DIR / "tencent-meeting-mcp/sample-tencent-meeting-mcp.json"))
    assert len(tm_rows) == 2

    fs_rows = a1.feishu_workspace_sync(cs, "", str(KITS_DIR / "feishu-workspace/sample-feishu-workspace.jsonl"))
    assert len(fs_rows) == 6

    zh_rows, _ = a1.zhihu_mcp_sync(cs, "", str(KITS_DIR / "zhihu-mcp/sample-zhihu-mcp.json"))
    assert len(zh_rows) == 3
    assert all(r[0] != "zhihu-mcp:pagination-warning" for r in zh_rows)


def test_python_module_clean_of_secrets_and_forbidden_terms():
    src = A1_PATH.read_text(encoding="utf-8")
    hardcoded_secret_re = re.compile(
        r"(?i)-----BEGIN .*PRIVATE KEY"
        r"|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}"
        r"|(?:password|token|api[_-]?key)\s*[:=]\s*[\"'][A-Za-z0-9_\-]{10,}[\"']"
    )
    assert not hardcoded_secret_re.search(src)
    for bad in FORBIDDEN_EDITION_TERMS:
        assert bad not in src


def test_additional_edge_cases_across_all_four_adapters(tmp_path):
    # 1) flomo: zip entry bomb (>500 entries) rejected + write-only MCP catalog refuses search
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w") as zf:
        for i in range(505):
            zf.writestr(f"m_{i}.html", b"")
    with pytest.raises(cs.Failure, match="^size$"):
        a1.flomo_sync(cs, "", str(bomb_zip))

    write_only_tools = [{"name": "create_memo", "description": "create", "inputSchema": {"type": "object"}}]
    with pytest.raises(cs.Failure, match="^api$"):
        a1.flomo_search(cs, "flomo_tok_1234", "keyword", transport_raw=_make_mcp_mock(write_only_tools))

    # 2) tencent-meeting-mcp: LAN IP proxy with optional Bearer + corrupt & empty snapshots
    lan_captured = []
    lan_tools = [{"name": "get_meeting_minutes", "description": "read minutes", "inputSchema": {"type": "object"}}]
    rows_lan, _ = a1.tencent_meeting_mcp_sync(
        cs,
        "lan_opt_tok_123",
        "http://192.168.1.50:9000/mcp",
        transport_raw=_make_mcp_mock(lan_tools, captured=lan_captured),
    )
    assert lan_captured[0][1]["Authorization"] == "Bearer lan_opt_tok_123"
    assert rows_lan[0][0] == "tencent-meeting-mcp:catalog"

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        a1.tencent_meeting_mcp_sync(cs, "", str(bad_json))

    empty_json = tmp_path / "empty_mtgs.json"
    empty_json.write_text('{"meetings": []}', encoding="utf-8")
    with pytest.raises(cs.Failure, match="^empty$"):
        a1.tencent_meeting_mcp_sync(cs, "", str(empty_json))

    # 3) feishu-workspace: multi-page OpenAPI pagination + structured JSON local export + invalid scope
    def mock_feishu_paged(uri, headers, body=None, method=None):
        if "/task/v2/tasks" in uri and "page_token=p2" not in uri:
            return (
                200,
                {},
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "has_more": True,
                            "page_token": "p2",
                            "items": [{"guid": "t1", "summary": "Page 1 Task", "completed_at": "0"}],
                        },
                    }
                ).encode(),
            )
        if "/task/v2/tasks" in uri and "page_token=p2" in uri:
            return (
                200,
                {},
                json.dumps(
                    {
                        "code": 0,
                        "data": {
                            "has_more": False,
                            "items": [{"guid": "t2", "summary": "Page 2 Task", "completed_at": "1766973600"}],
                        },
                    }
                ).encode(),
            )
        raise AssertionError(uri)

    paged_rows = a1.feishu_workspace_sync(cs, "feishu_tok_999", "tasks", transport_raw=mock_feishu_paged)
    assert {r[0] for r in paged_rows} == {
        "feishu-workspace:task:default:t1",
        "feishu-workspace:task:default:t2",
    }

    struct_json = tmp_path / "feishu_struct.json"
    struct_json.write_text(
        json.dumps(
            {
                "tenant_key": "t_corp",
                "calendar": [{"event_id": "e1", "summary": "站会", "start_time": "2026-12-29T09:30:00+08:00"}],
                "docs": [{"token": "d1", "name": "设计稿", "type": "docx"}],
                "tasks": [{"guid": "k1", "summary": "提测", "completed_at": "0"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert len(a1.feishu_workspace_sync(cs, "", str(struct_json))) == 3

    with pytest.raises(cs.Failure, match="^scope$"):
        a1.feishu_workspace_sync(cs, "feishu_tok_999", "unknown_module")

    # 4) zhihu-mcp: OpenAPI search mode + collection:<id> + write-only MCP rejects search
    def mock_zh_search(uri, headers, body=None, method=None):
        assert uri.startswith("https://openapi.zhihu.com/openapi/search/global?")
        return (
            200,
            {},
            json.dumps({"data": [{"id": "q1", "title": "测试结果", "excerpt": "<p>摘要</p>"}]}).encode(),
        )

    sr = a1.zhihu_mcp_search(cs, "zh_tok_999", "测试", scope="openapi", transport_raw=mock_zh_search)
    assert sr["ok"] is True and sr["count"] == 1 and sr["items"][0]["excerpt"] == "摘要"

    with pytest.raises(cs.Failure, match="^api$"):
        a1.zhihu_mcp_search(
            cs,
            "zh_tok_999",
            "测试",
            transport_raw=_make_mcp_mock([{"name": "post_comment", "description": "write", "inputSchema": {}}]),
        )


def test_kit_command_scripts_end_to_end_in_isolated_home(tmp_path):
    """Run all 4 .command helpers inside an isolated temporary HOME with sample files."""
    env = {
        "HOME": str(tmp_path),
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "en_US.UTF-8",
    }

    # 1) flomo helper with sample-flomo.html
    p1 = subprocess.run(
        ["bash", str(KITS_DIR / "flomo/一键导入flomo导出文件.command"), str(KITS_DIR / "flomo/sample-flomo.html")],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p1.returncode == 0, p1.stderr
    flomo_out = tmp_path / "Documents/Oddot-Imports/flomo/sample-flomo.html"
    assert flomo_out.is_file()
    assert stat.S_IMODE(os.stat(flomo_out).st_mode) == 0o600
    assert len(a1.flomo_sync(cs, "", str(flomo_out))[0]) == 3

    # flomo helper MUST reject symlink input!
    sym_flomo = tmp_path / "evil_link.html"
    sym_flomo.symlink_to(KITS_DIR / "flomo/sample-flomo.html")
    p1_sym = subprocess.run(
        ["bash", str(KITS_DIR / "flomo/一键导入flomo导出文件.command"), str(sym_flomo)],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p1_sym.returncode != 0

    # 2) tencent-meeting-mcp helper choice [4] (copy sample snapshot)
    p2 = subprocess.run(
        ["bash", str(KITS_DIR / "tencent-meeting-mcp/一键配置腾讯会议官方MCP.command")],
        env=env,
        input="4\n\n",
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p2.returncode == 0, p2.stderr
    tm_out = tmp_path / "Documents/Oddot-Imports/tencent-meeting-mcp/latest.json"
    assert tm_out.is_file()
    assert stat.S_IMODE(os.stat(tm_out).st_mode) == 0o600
    assert len(a1.tencent_meeting_mcp_sync(cs, "", str(tm_out))[0]) == 2

    # 3) feishu-workspace helper with sample-feishu-workspace.jsonl
    p3 = subprocess.run(
        [
            "bash",
            str(KITS_DIR / "feishu-workspace/一键同步飞书日历文档任务.command"),
            str(KITS_DIR / "feishu-workspace/sample-feishu-workspace.jsonl"),
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p3.returncode == 0, p3.stderr
    fs_out = tmp_path / "Documents/Oddot-Imports/feishu-workspace/latest.jsonl"
    assert fs_out.is_file()
    assert stat.S_IMODE(os.stat(fs_out).st_mode) == 0o600
    assert len(a1.feishu_workspace_sync(cs, "", str(fs_out))) == 6

    # 4) zhihu-mcp helper with sample-zhihu-mcp.json
    p4 = subprocess.run(
        [
            "bash",
            str(KITS_DIR / "zhihu-mcp/一键准备知乎MCP与收藏夹.command"),
            str(KITS_DIR / "zhihu-mcp/sample-zhihu-mcp.json"),
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p4.returncode == 0, p4.stderr
    zh_out = tmp_path / "Documents/Oddot-Imports/zhihu-mcp/collections.json"
    assert zh_out.is_file()
    assert stat.S_IMODE(os.stat(zh_out).st_mode) == 0o600
    assert len(a1.zhihu_mcp_sync(cs, "", str(zh_out))[0]) == 3

    # Verify 0700 directory permissions on parent Oddot-Imports and connector folders
    assert stat.S_IMODE(os.stat(tmp_path / "Documents/Oddot-Imports").st_mode) == 0o700
    for cid in CONNECTOR_IDS:
        assert stat.S_IMODE(os.stat(tmp_path / "Documents/Oddot-Imports" / cid).st_mode) == 0o700


# ---------------------------------------------------------------------------
# 7. Security & QA Audit Regression Tests
# ---------------------------------------------------------------------------


def test_audit_flomo_double_html_data_uri_large_media_zip_and_schemes(tmp_path):
    # 1) Preserve C++ generics verbatim (NO double-HTML stripping!) + ignore data: inline images
    html_file = tmp_path / "cpp_and_data_uri.html"
    html_file.write_text(
        """<html><body><div class="memos">
          <div class="memo">
            <div class="time">2026-12-28 11:00:00</div>
            <div class="content"><p>#C++ 复习模板容器：std::vector&lt;int&gt; v 和 std::map&lt;std::string, int&gt; m。</p></div>
            <div class="files">
              <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB"/>
              <img src="file/2026/valid_chart.png"/>
            </div>
          </div>
        </div></body></html>""",
        encoding="utf-8",
    )
    rows, _ = a1.flomo_sync(cs, "", str(html_file))
    assert len(rows) == 1
    assert "std::vector<int> v" in rows[0][4]
    assert "std::map<std::string, int> m" in rows[0][4]
    assert "iVBORw0KGgo" not in rows[0][4]
    assert "valid_chart.png" in rows[0][4]

    # Also verify plain JSON memo with std::vector<int> v is preserved verbatim
    json_file = tmp_path / "cpp_memo.json"
    json_file.write_text(
        json.dumps([{"time": "2026-12-28 12:00:00", "content": "#C++ std::vector<int> v = {1, 2};"}]),
        encoding="utf-8",
    )
    jrows, _ = a1.flomo_sync(cs, "", str(json_file))
    assert "std::vector<int> v = {1, 2};" in jrows[0][4]

    # 2) Real flomo ZIP with 600 image attachments under file/ MUST succeed!
    media_zip = tmp_path / "flomo_600_images.zip"
    with zipfile.ZipFile(media_zip, "w") as zf:
        for i in range(600):
            zf.writestr(f"file/2026/img_{i:04d}.png", b"\x89PNG\r\n\x1a\n")
        zf.writestr(
            "flomo_export.html",
            '<div class="memo"><div class="time">2026-12-28 13:00:00</div>'
            '<div class="content"><p>#相册 含 600 张附件图片的真实导出包</p></div></div>',
        )
    mrows, _ = a1.flomo_sync(cs, "", str(media_zip))
    assert len(mrows) == 1
    assert "600 张附件图片" in mrows[0][4]

    # 3) Reject non-HTTP URL schemes in scope (must NOT pass as search keyword!)
    for bad_scheme in ("file:///etc/passwd", "gopher://127.0.0.1:70/_GET", "ftp://example.com/a"):
        with pytest.raises(cs.Failure, match="^destination$"):
            a1.flomo_sync(cs, "flomo_tok_1234", bad_scheme)

    # 4) Enforce 8 MiB response size cap on injected transport_raw too!
    oversized = b"A" * (a1.MAX_HTTP_BYTES + 1)
    with pytest.raises(cs.Failure, match="^size$"):
        a1.flomo_sync(cs, "flomo_tok_1234", "", transport_raw=lambda u, h, b=None, m=None: (200, {}, oversized))


def test_audit_tencent_meeting_url_scrubbing_and_write_verbs(tmp_path):
    # 1) Scrub pwd/passcode/token/key/secret/code/auth from recording_url / minutes_url
    snap = tmp_path / "mtg_url_scrub.json"
    snap.write_text(
        json.dumps(
            {
                "meetings": [
                    {
                        "meeting_id": "mtg_sec_01",
                        "subject": "安全评审会",
                        "start_time": "2026-12-29T10:00:00+08:00",
                        "role": "主持人",
                        "minutes_accessible": True,
                        "recording_url": (
                            "https://meeting.tencent.com/v2/cloud-record/share"
                            "?id=rec_88&pwd=SECRET_PWD_1234&passcode=5566&token=tok_leak_9999&lang=zh"
                        ),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows, _ = a1.tencent_meeting_mcp_sync(cs, "", str(snap))
    assert len(rows) == 1
    body = rows[0][4]
    assert "https://meeting.tencent.com/v2/cloud-record/share?id=rec_88&lang=zh" in body
    assert "SECRET_PWD_1234" not in body
    assert "5566" not in body
    assert "tok_leak_9999" not in body

    # 2) Expanded write verbs: reserve, change, close, finish, reschedule, end
    tools = [
        {"name": "reserve_meeting", "description": "预约会议", "inputSchema": {}},
        {"name": "change_meeting_time", "description": "变更会议时间", "inputSchema": {}},
        {"name": "close_meeting", "description": "关闭会议室", "inputSchema": {}},
        {"name": "finish_meeting", "description": "结束会议", "inputSchema": {}},
        {"name": "reschedule_meeting", "description": "改期会议", "inputSchema": {}},
        {"name": "end_meeting", "description": "终止会议", "inputSchema": {}},
        {"name": "get_meeting_schedule", "description": "查询日程", "inputSchema": {}},
    ]
    _, mcp_tools = a1.tencent_meeting_mcp_sync(
        cs, "wemeet_tok_999", "", transport_raw=_make_mcp_mock(tools)
    )
    risks = {t[0]: t[4] for t in mcp_tools}
    for write_name in (
        "reserve_meeting",
        "change_meeting_time",
        "close_meeting",
        "finish_meeting",
        "reschedule_meeting",
        "end_meeting",
    ):
        assert risks[write_name] == "write", f"{write_name} must be write"
    assert risks["get_meeting_schedule"] == "read"


def test_audit_feishu_trailing_pipe_and_99991672_partial_scope():
    assert 99991672 in a1._FEISHU_AUTH_ERROR_CODES
    tenant, mods = a1._parse_feishu_api_scope(cs, "tenant=acme|")
    assert tenant == "acme"
    assert mods == {"calendar", "tasks", "docs"}

    # In "all" mode (including tenant=acme|), docs returning 99991672 skips docs cleanly while keeping calendar+tasks
    def mock_partial_perm(uri, headers, body=None, method=None):
        if "/calendar/v4/calendars?" in uri:
            return 200, {}, json.dumps({"code": 0, "data": {"calendar_list": []}}).encode()
        if "/task/v2/tasks" in uri:
            return (
                200,
                {},
                json.dumps({"code": 0, "data": {"has_more": False, "items": [{"guid": "t_ok", "summary": "OK Task"}]}}).encode(),
            )
        if "/drive/v1/files" in uri:
            return 200, {}, json.dumps({"code": 99991672, "msg": "no drive scope"}).encode()
        raise AssertionError(uri)

    rows = a1.feishu_workspace_sync(cs, "feishu_tok_1234", "tenant=acme|", transport_raw=mock_partial_perm)
    keys = {r[0] for r in rows}
    assert "feishu-workspace:task:acme:t_ok" in keys
    assert "feishu-workspace:scope-warning" in keys
    warn = next(r for r in rows if r[0] == "feishu-workspace:scope-warning")
    assert "docs" in warn[4]

    # Single module returning 99991672 MUST raise Failure("auth")
    with pytest.raises(cs.Failure, match="^auth$"):
        a1.feishu_workspace_sync(cs, "feishu_tok_1234", "docs", transport_raw=mock_partial_perm)

    # All modules returning 99991672 MUST raise Failure("auth")
    with pytest.raises(cs.Failure, match="^auth$"):
        a1.feishu_workspace_sync(
            cs,
            "feishu_tok_1234",
            "",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, json.dumps({"code": 99991672}).encode()),
        )


def test_audit_zhihu_openapi_excludes_private_aligns_tool_and_blocks_schemes():
    zh_spec = next(s for s in a1.ADAPTER_SPECS if s["id"] == "zhihu-mcp")
    assert zh_spec["live_mcp"]["read_actions"] == ["search_zhihu_mcp"]

    # Non-HTTP URL schemes in scope MUST be rejected with Failure("destination")
    for bad_scheme in ("file:///etc/passwd", "gopher://127.0.0.1:70/_", "ftp://example.com/x"):
        with pytest.raises(cs.Failure, match="^destination$"):
            a1.zhihu_mcp_sync(cs, "zh_tok_1234", bad_scheme)

    # OpenAPI mode MUST exclude private items & report excluded count
    def mock_mixed_privacy(uri, headers, body=None, method=None):
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "paging": {"totals": 4, "is_end": True},
                    "data": [
                        {"id": "pub1", "type": "answer", "title": "公开收藏一", "excerpt": "公开正文", "is_public": True},
                        {"id": "priv1", "type": "answer", "title": "私密收藏A", "excerpt": "私密内容", "is_public": False},
                        {"id": "priv2", "type": "article", "title": "私密收藏B", "excerpt": "私密文章", "privacy": "private"},
                        {"id": "pub2", "type": "article", "title": "公开收藏二", "excerpt": "公开文章", "is_public": True},
                    ],
                },
                ensure_ascii=False,
            ).encode(),
        )

    rows, tools = a1.zhihu_mcp_sync(cs, "zh_tok_1234", "collections", transport_raw=mock_mixed_privacy)
    assert tools[0][0] == "search_zhihu_mcp"
    titles = [r[3] for r in rows]
    bodies = "\n".join(r[4] for r in rows)
    assert any("公开收藏一" in t for t in titles)
    assert any("公开收藏二" in t for t in titles)
    assert "私密收藏A" not in "\n".join(titles) and "私密内容" not in bodies
    assert "私密收藏B" not in "\n".join(titles) and "私密文章" not in bodies
    notice = next(r for r in rows if r[0] == "zhihu-mcp:privacy-notice")
    assert "已自动排除私密条目：2 条" in notice[4]


def test_audit_kit_scripts_preserve_prior_feishu_and_validate_extensions(tmp_path):
    # 1) feishu-workspace .command MUST preserve existing latest.jsonl if lark-cli fails!
    fake_bin = tmp_path / "fakebin"
    fake_bin.mkdir()
    fake_cli = fake_bin / "lark-cli"
    fake_cli.write_text("#!/bin/bash\nexit 1\n", encoding="utf-8")
    os.chmod(fake_cli, 0o755)

    feishu_dir = tmp_path / "Documents/Oddot-Imports/feishu-workspace"
    feishu_dir.mkdir(parents=True)
    prior_file = feishu_dir / "latest.jsonl"
    prior_content = '{"kind":"task","guid":"prior_keep","summary":"保留旧快照"}\n'
    prior_file.write_text(prior_content, encoding="utf-8")

    env_fail = {"HOME": str(tmp_path), "PATH": f"{fake_bin}:/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
    proc_fail = subprocess.run(
        ["bash", str(KITS_DIR / "feishu-workspace/一键同步飞书日历文档任务.command")],
        env=env_fail,
        input="1\n\n",
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc_fail.returncode != 0
    assert prior_file.read_text(encoding="utf-8") == prior_content

    # 2) zhihu-mcp .command rejects unsupported extension (.txt) and accepts extensionless GB18030 JSON
    env_ok = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"}
    bad_ext = tmp_path / "notes.txt"
    bad_ext.write_text("hello", encoding="utf-8")
    p_bad = subprocess.run(
        ["bash", str(KITS_DIR / "zhihu-mcp/一键准备知乎MCP与收藏夹.command"), str(bad_ext)],
        env=env_ok,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p_bad.returncode != 0

    no_ext_gb = tmp_path / "zhihu_export_noext"
    no_ext_gb.write_bytes(
        json.dumps({"items": [{"id": "gb1", "title": "中文GB18030收藏", "excerpt": "正常解析"}]}, ensure_ascii=False).encode("gb18030")
    )
    p_gb = subprocess.run(
        ["bash", str(KITS_DIR / "zhihu-mcp/一键准备知乎MCP与收藏夹.command"), str(no_ext_gb)],
        env=env_ok,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p_gb.returncode == 0, p_gb.stderr
    assert (tmp_path / "Documents/Oddot-Imports/zhihu-mcp/collections.json").is_file()

    # 3) Verify ls -t -- in flomo and zhihu-mcp scripts
    for rel in (
        "flomo/一键导入flomo导出文件.command",
        "zhihu-mcp/一键准备知乎MCP与收藏夹.command",
    ):
        txt = (KITS_DIR / rel).read_text(encoding="utf-8")
        assert "ls -t --" in txt

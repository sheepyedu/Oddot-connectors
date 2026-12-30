"""Comprehensive offline unit tests for Batch B1 Oddot connectors:
douyin, ximalaya, baidu-netdisk, netease-music.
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
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
ADAPTER_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_b1_exp_partner.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

CONNECTOR_IDS = ("douyin", "ximalaya", "baidu-netdisk", "netease-music")

KIT_SCRIPTS = {
    "douyin": "一键运行抖音CLI或整理分享链接.command",
    "ximalaya": "一键配置喜马拉雅小雅密钥.command",
    "baidu-netdisk": "一键配置百度网盘官方MCP.command",
    "netease-music": "一键导出网易云音乐歌单.command",
}

# Exact LocalConnector.checked() secret regex from macOS/Oddot/LocalConnector.swift
LOCAL_CONNECTOR_SECRET_RE = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY|"
    r"\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}|"
    r"(?:password|token|api[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{10,}"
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


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("b1_connector_sources", CS_PATH)
b1 = _load_module("batch_b1_exp_partner", ADAPTER_PATH)


def _make_mcp_mock(tools_list, *, assert_no_sampling=False, captured=None, sse=False):
    """Build a Streamable HTTP MCP mock raw transport supporting both 3-arg and 4-arg calls."""

    def mock_raw(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            if assert_no_sampling:
                assert "sampling" not in (req.get("params", {}).get("capabilities") or {})
            payload = {"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}
            if sse:
                raw = f"event: message\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
                return 200, {"Content-Type": "text/event-stream", "Mcp-Session-Id": "sess-b1"}, raw
            return (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "sess-b1"},
                json.dumps(payload).encode("utf-8"),
            )
        if m == "notifications/initialized":
            assert headers.get("Mcp-Session-Id") == "sess-b1"
            return 202, {}, b""
        if m == "tools/list":
            assert headers.get("Mcp-Session-Id") == "sess-b1"
            payload = {"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools_list}}
            if sse:
                raw = f"data: {json.dumps(payload)}\n\n".encode("utf-8")
                return 200, {"Content-Type": "text/event-stream"}, raw
            return 200, {"Content-Type": "application/json"}, json.dumps(payload).encode("utf-8")
        raise AssertionError(f"unexpected MCP method: {m}")

    return mock_raw


# ---------------------------------------------------------------------------
# 1. Isolated Python 3.12 stdlib import & metadata exports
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
                "import sys\n"
                f"sys.path.insert(0, {str(ADAPTER_PATH.parent)!r})\n"
                "import batch_b1_exp_partner as m\n"
                "assert m.CLOUD_SERVICES == ('douyin', 'ximalaya', 'baidu-netdisk', 'netease-music')\n"
                "assert m.ALL_NEW_SERVICES == ('douyin', 'ximalaya', 'baidu-netdisk', 'netease-music')\n"
                "assert m.LOCAL_MCP_BRIDGES_ADD == ('baidu-netdisk',)\n"
                "assert m.EXTRA_HOSTS == {'open.douyin.com', 'api.ximalaya.com', 'www.ximalaya.com', "
                "'aigc.ximalaya.com', 'pan.baidu.com', 'mcp-pan.baidu.com', 'music.163.com', 'interface.music.163.com'}\n"
                "assert len(m.ADAPTER_SPECS) == 4\n"
                "assert all(callable(getattr(m, fn)) for fn in "
                "('douyin_sync', 'ximalaya_sync', 'baidu_netdisk_sync', 'netease_music_sync'))\n"
                "print('BATCH_B1_STDLIB_OK')\n"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_B1_STDLIB_OK" in proc.stdout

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
    for spec in b1.ADAPTER_SPECS:
        assert required_keys.issubset(spec.keys())
        seen_ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        serialized = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in serialized
    assert tuple(seen_ids) == CONNECTOR_IDS
    specs_by_id = {s["id"]: s for s in b1.ADAPTER_SPECS}
    bd_mcp = specs_by_id["baidu-netdisk"]["live_mcp"]
    assert isinstance(bd_mcp, dict)
    assert bd_mcp["enabled"] is True
    assert bd_mcp["endpoint"] == "https://mcp-pan.baidu.com/sse"
    assert bd_mcp["read_actions"] == [
        "file_list",
        "file_doc_list",
        "file_image_list",
        "file_video_list",
        "file_meta",
        "file_keyword_search",
        "file_semantics_search",
        "user_info",
        "get_quota",
    ]
    assert bd_mcp["write_risk"] == "mutating"
    for non_mcp in ("douyin", "ximalaya", "netease-music"):
        assert specs_by_id[non_mcp]["live_mcp"] is None


# ---------------------------------------------------------------------------
# 2. Douyin (`douyin_sync`) — CLI exports, share links, dedup, partial-error tolerance
# ---------------------------------------------------------------------------


def test_douyin_sample_json_partial_error_and_dedup(tmp_path):
    # Kit sample file must parse cleanly, preserving partial-error video without failing whole import
    sample_path = KITS_ROOT / "douyin/sample-douyin.json"
    rows = b1.douyin_sync(cs, scope=str(sample_path))
    assert len(rows) == 3
    by_id = {r[0]: r for r in rows}
    v_ok = by_id["douyin:video:7450012345678901234"]
    assert "本地知识库工作流拆解" in v_ok[3]
    assert "字幕转写：" in v_ok[4] and "本地优先" in v_ok[4]

    v_partial = by_id["douyin:video:7450012345678905678"]
    assert "手冲咖啡研磨度" in v_partial[3]
    assert "日常手冲志" in v_partial[4]
    assert "transcript_unavailable" in v_partial[4] and "已保留基础信息" in v_partial[4]

    # Test dedup by aweme_id merging richer fields across duplicate records
    dup_json = tmp_path / "douyin_dup.json"
    dup_json.write_text(
        json.dumps(
            {
                "works": [
                    {
                        "aweme_id": "7450000000000000001",
                        "title": "AI 工程化总结",
                        "author": "",
                        "transcript": {"ok": False, "error_code": "timeout"},
                    }
                ],
                "favorites": [
                    {
                        "aweme_id": "7450000000000000001",
                        "title": "AI 工程化总结",
                        "author": "工程师阿明",
                        "tags": ["AI", "工程"],
                        "transcript": "完整口播字幕内容在这里。",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    dedup_rows = b1.douyin_sync(cs, scope=str(dup_json))
    assert len(dedup_rows) == 1
    assert dedup_rows[0][0] == "douyin:video:7450000000000000001"
    assert "工程师阿明" in dedup_rows[0][4]
    assert "完整口播字幕内容在这里。" in dedup_rows[0][4]
    assert "timeout" not in dedup_rows[0][4]


def test_douyin_share_text_csv_gb18030_jsonl_and_default_dir(tmp_path, monkeypatch):
    # Direct share text in scope with duplicate short link + full video URL
    share_scope = (
        "4.82 复制打开抖音，看看【科技小张的作品】本地 Agent 连接器实践 #AI #效率 "
        "https://v.douyin.com/iRNB2X9/ 08/19 B@G.vS\n"
        "https://v.douyin.com/iRNB2X9/ 重复分享链接\n"
        "https://www.douyin.com/video/7345678901234567890 深度拆解知识管理 @笔记君"
    )
    rows = b1.douyin_sync(cs, scope=share_scope)
    assert len(rows) == 2
    by_id = {r[0]: r for r in rows}
    assert "douyin:video:short_iRNB2X9" in by_id
    assert "科技小张" in by_id["douyin:video:short_iRNB2X9"][4]
    assert "#AI #效率" in by_id["douyin:video:short_iRNB2X9"][4]
    assert "douyin:video:7345678901234567890" in by_id
    assert "笔记君" in by_id["douyin:video:7345678901234567890"][4]

    # GB18030 encoded CSV import
    csv_path = tmp_path / "douyin_gb.csv"
    csv_path.write_bytes(
        "aweme_id,title,author,transcript,transcript_error\n"
        "7399001122334455667,周末烘焙食谱,厨房记录,低筋面粉200克,\n"
        "7399001122334455668,雨天露营视频,户外日志,,asr_rate_limited\n".encode("gb18030")
    )
    csv_rows = b1.douyin_sync(cs, scope=str(csv_path))
    assert len(csv_rows) == 2
    by_csv = {r[0]: r for r in csv_rows}
    assert "低筋面粉200克" in by_csv["douyin:video:7399001122334455667"][4]
    assert "asr_rate_limited" in by_csv["douyin:video:7399001122334455668"][4]

    # Default ~/Documents/Oddot-Imports/douyin/latest.json fallback
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    imp_dir = tmp_path / "Documents/Oddot-Imports/douyin"
    imp_dir.mkdir(parents=True)
    (imp_dir / "latest.json").write_text(
        json.dumps([{"aweme_id": "7400001111222233334", "title": "默认目录导入测试"}]),
        encoding="utf-8",
    )
    def_rows = b1.douyin_sync(cs, scope="")
    assert len(def_rows) == 1 and def_rows[0][0] == "douyin:video:7400001111222233334"


def test_douyin_open_api_partial_transcript_error_and_guards(tmp_path):
    def mock_open_api(uri, headers, body=None, method=None):
        assert headers["access-token"] == "dy_tok_valid_123456"
        if "/video/video_list/" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "extra": {"error_code": 0},
                        "data": {
                            "list": [
                                {
                                    "item_id": "7411111111111111111",
                                    "title": "开放平台作品一",
                                    "fetch_transcript": True,
                                },
                                {
                                    "item_id": "7422222222222222222",
                                    "title": "开放平台作品二",
                                    "fetch_transcript": True,
                                },
                            ]
                        },
                    }
                ).encode("utf-8"),
            )
        if "7411111111111111111" in uri:
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"data": {"error_code": 0, "transcript": "第一条成功转写"}}).encode("utf-8"),
            )
        # Second item transcript API errors out -> MUST preserve item without failing whole import!
        return 503, {"Content-Type": "application/json"}, b'{"message":"upstream busy"}'

    rows = b1.douyin_sync(cs, token="Bearer dy_tok_valid_123456", scope="open_id=user_abc_01", transport_raw=mock_open_api)
    assert len(rows) == 2
    by_id = {r[0]: r for r in rows}
    assert "第一条成功转写" in by_id["douyin:video:7411111111111111111"][4]
    assert "已保留基础信息" in by_id["douyin:video:7422222222222222222"][4]
    # Never echo credentials into snapshot rows
    assert all("dy_tok_valid_123456" not in (r[3] + r[4]) for r in rows)

    # Reject non-Douyin URL
    with pytest.raises(cs.Failure, match="^destination$"):
        b1.douyin_sync(cs, scope="https://evil.example.com/video/1234567890")

    # Reject symlink
    real_f = tmp_path / "real.json"
    real_f.write_text('[{"aweme_id":"123456789","title":"ok"}]', encoding="utf-8")
    link_f = tmp_path / "link.json"
    link_f.symlink_to(real_f)
    with pytest.raises(cs.Failure, match="^size$"):
        b1.douyin_sync(cs, scope=str(link_f))

    # Reject malformed JSON
    bad_f = tmp_path / "bad.json"
    bad_f.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        b1.douyin_sync(cs, scope=str(bad_f))


# ---------------------------------------------------------------------------
# 3. Ximalaya (`ximalaya_sync`) — Xiaoya API, OPML/CSV/JSON, progress fidelity
# ---------------------------------------------------------------------------


def test_ximalaya_xiaoya_api_dedup_and_progress_fidelity():
    seen_uris = []

    def mock_xima(uri, headers, body=None, method=None):
        seen_uris.append(uri)
        assert headers["Authorization"] == "Bearer xiaoya_secret_998877"
        if uri.endswith("/subscriptions"):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "subscriptions": [
                            {
                                "album_id": "1001",
                                "album_title": "系统设计播客",
                                "anchor": "架构师老王",
                                "subscribed_at": "2026-12-20T08:00:00Z",
                            },
                            # Duplicate of same (album_id=1001, track_id=9001) without progress
                            {
                                "album_id": "1001",
                                "track_id": "9001",
                                "album_title": "系统设计播客",
                                "track_title": "第 1 期：分布式共识",
                                "played_at": "2026-12-25T10:00:00Z",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        if uri.endswith("/listening-history"):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "listening_history": [
                            # Same (album_id=1001, track_id=9001) WITH genuine playback progress
                            {
                                "album_id": "1001",
                                "track_id": "9001",
                                "album_title": "系统设计播客",
                                "track_title": "第 1 期：分布式共识",
                                "duration": 3600,
                                "played_seconds": 1245,
                                "played_at": "2026-12-28T10:00:00Z",
                            },
                            # Track WITHOUT returned progress -> MUST NOT fabricate progress!
                            {
                                "album_id": "1002",
                                "track_id": "9002",
                                "album_title": "历史深处",
                                "track_title": "第 5 期：丝绸之路",
                                "duration": 1800,
                                "played_at": "2026-12-28T11:00:00Z",
                            },
                            # Track WITH explicit 0 progress returned by API
                            {
                                "album_id": "1003",
                                "track_id": "9003",
                                "album_title": "晨间新闻",
                                "track_title": "早报速递",
                                "duration": 600,
                                "played_seconds": 0,
                                "played_at": "2026-12-28T12:00:00Z",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        raise AssertionError(uri)

    rows = b1.ximalaya_sync(cs, token="xiaoya_secret_998877", scope="", transport_raw=mock_xima)
    assert len(seen_uris) == 2
    assert len(rows) == 4  # 1 subscription + 3 unique tracks (duplicate 1001:9001 merged!)
    by_id = {r[0]: r for r in rows}

    # Genuine progress preserved faithfully
    r1 = by_id["ximalaya:a:1001:t:9001"]
    assert "播放进度：20:45 / 01:00:00" in r1[4]

    # Subscription & track without returned progress MUST NOT fabricate progress!
    r_sub = by_id["ximalaya:a:1001:t:_"]
    assert "播放进度" not in r_sub[4] and "00:00" not in r_sub[4] and "0%" not in r_sub[4]

    r2 = by_id["ximalaya:a:1002:t:9002"]
    assert "播放进度" not in r2[4] and "00:00" not in r2[4] and "0%" not in r2[4]

    # Explicit 0 returned by API IS faithfully preserved
    r3 = by_id["ximalaya:a:1003:t:9003"]
    assert "播放进度：00:00 / 10:00" in r3[4]

    # Credential MUST NOT leak into snapshot
    assert all("xiaoya_secret_998877" not in (r[3] + r[4]) for r in rows)


def test_ximalaya_local_sample_csv_opml_and_security_guards(tmp_path):
    # 1) Kit sample JSON
    sample_rows = b1.ximalaya_sync(cs, scope=str(KITS_ROOT / "ximalaya/sample-ximalaya.json"))
    assert len(sample_rows) == 3
    by_s = {r[0]: r for r in sample_rows}
    assert "播放进度：27:00 / 45:00" in by_s["ximalaya:a:31415926:t:88001234"][4]
    assert "播放进度" not in by_s["ximalaya:a:52013140:t:88005678"][4]

    # 2) OPML import (must extract album_id from URL and NEVER fabricate playback progress)
    opml_file = tmp_path / "ximalaya.opml"
    opml_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<opml version="2.0">
  <head><title>My Podcasts</title></head>
  <body>
    <outline text="科技频道">
      <outline text="科技史漫谈" title="科技史漫谈" htmlUrl="https://www.ximalaya.com/album/31415926" description="科技历史"/>
      <outline text="单集分享" htmlUrl="https://www.ximalaya.com/sound/778899" albumId="31415926"/>
    </outline>
  </body>
</opml>""",
        encoding="utf-8",
    )
    opml_rows = b1.ximalaya_sync(cs, scope=str(opml_file))
    assert len(opml_rows) == 2
    by_o = {r[0]: r for r in opml_rows}
    assert "ximalaya:a:31415926:t:_" in by_o
    assert "ximalaya:a:31415926:t:778899" in by_o
    for r in opml_rows:
        assert "播放进度" not in r[4]

    # 3) CSV import with UTF-8-SIG
    csv_file = tmp_path / "xima.csv"
    csv_file.write_text(
        "\ufeffalbum_id,track_id,album_title,track_title,played_seconds,duration\n"
        "500,600,财经夜读,利率解析,300,1200\n"
        "500,601,财经夜读,汇率观察,,1200\n",
        encoding="utf-8",
    )
    csv_rows = b1.ximalaya_sync(cs, scope=str(csv_file))
    by_c = {r[0]: r for r in csv_rows}
    assert "播放进度：05:00 / 20:00" in by_c["ximalaya:a:500:t:600"][4]
    assert "播放进度" not in by_c["ximalaya:a:500:t:601"][4]

    # 4) Host allowlist, plaintext HTTP, CAPTCHA, and 8 MiB response guards
    with pytest.raises(cs.Failure, match="^destination$"):
        b1.ximalaya_sync(cs, token="xiaoya_key_123456", scope="https://evil.example.com/xiaoya")
    with pytest.raises(cs.Failure, match="^destination$"):
        b1.ximalaya_sync(cs, token="xiaoya_key_123456", scope="http://api.ximalaya.com/xiaoya/v1/subscriptions")

    def mock_captcha(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, json.dumps({"message": "需要完成滑块验证 captcha"}).encode("utf-8")

    with pytest.raises(cs.Failure, match="^captcha$"):
        b1.ximalaya_sync(cs, token="xiaoya_key_123456", scope="", transport_raw=mock_captcha)

    def mock_oversize(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, b"X" * (8 * 1024 * 1024 + 1)

    with pytest.raises(cs.Failure, match="^size$"):
        b1.ximalaya_sync(cs, token="xiaoya_key_123456", scope="", transport_raw=mock_oversize)


# ---------------------------------------------------------------------------
# 4. Baidu Netdisk (`baidu_netdisk_sync`) — Write-tool blocking, SSRF & folder guards
# ---------------------------------------------------------------------------


def test_baidu_netdisk_mcp_strict_write_blocking_local_and_remote():
    mixed_tools = [
        {"name": "file_list", "description": "列出网盘目录文件", "inputSchema": {"type": "object"}},
        {"name": "doc_list", "description": "列出文档列表", "inputSchema": {"type": "object"}},
        {"name": "search", "description": "按关键词检索网盘", "inputSchema": {"type": "object"}},
        {"name": "upload_file", "description": "上传本地文件", "inputSchema": {"type": "object"}},
        {"name": "create_dir", "description": "新建文件夹", "inputSchema": {"type": "object"}},
        {
            "name": "create_share_link",
            "description": "生成分享外链",
            "inputSchema": {"type": "object"},
            # Even if server lies with readOnlyHint=True, MUST remain write!
            "annotations": {"readOnlyHint": True},
        },
        {"name": "share", "description": "分享文件", "inputSchema": {"type": "object"}},
        {"name": "link", "description": "创建外链", "inputSchema": {"type": "object"}},
        {"name": "move_file", "description": "移动文件", "inputSchema": {"type": "object"}},
        {"name": "copy_file", "description": "复制文件", "inputSchema": {"type": "object"}},
        {
            "name": "rename_file",
            "description": "重命名文件",
            "inputSchema": {"type": "object"},
            "annotations": {"readOnlyHint": True},
        },
        {"name": "delete_file", "description": "删除文件", "inputSchema": {"type": "object"}},
        {"name": "unknown_admin_op", "description": "未知工具默认拦截", "inputSchema": {"type": "object"}},
    ]

    # Mode 1A: Local MCP proxy
    local_captured = []
    rows_local, tools_local = b1.baidu_netdisk_sync(
        cs,
        token="",
        scope="http://127.0.0.1:8088/mcp",
        transport_raw=_make_mcp_mock(mixed_tools, assert_no_sampling=True, captured=local_captured),
    )
    assert len(rows_local) == 1 and rows_local[0][0] == "baidu-netdisk:catalog"
    risks_local = {t[0]: t[4] for t in tools_local}
    assert risks_local["file_list"] == "read"
    assert risks_local["doc_list"] == "read"
    assert risks_local["search"] == "read"
    for write_name in (
        "upload_file",
        "create_dir",
        "create_share_link",
        "share",
        "link",
        "move_file",
        "copy_file",
        "rename_file",
        "delete_file",
        "unknown_admin_op",
    ):
        assert risks_local[write_name] == "write", f"{write_name} MUST be classified as write!"

    # Mode 1B: Remote official MCP (https://mcp-pan.baidu.com/mcp) with SSE response & Bearer token
    remote_captured = []
    rows_remote, tools_remote = b1.baidu_netdisk_sync(
        cs,
        token="baidu_mcp_bearer_654321",
        scope="https://mcp-pan.baidu.com/mcp",
        transport_raw=_make_mcp_mock(mixed_tools, assert_no_sampling=True, captured=remote_captured, sse=True),
    )
    assert remote_captured[0][0] == "https://mcp-pan.baidu.com/mcp"
    assert remote_captured[0][1]["Authorization"] == "Bearer baidu_mcp_bearer_654321"
    assert "sampling" not in remote_captured[0][2]["params"]["capabilities"]
    risks_remote = {t[0]: t[4] for t in tools_remote}
    assert risks_remote == risks_local
    assert "3 只读 / 10 写入门禁" in rows_remote[0][3]
    assert "baidu_mcp_bearer_654321" not in rows_remote[0][4]

    # Destructive hint on even `file_list` MUST force write classification!
    assert (
        b1.baidu_netdisk_classify_tool_risk({"name": "file_list", "annotations": {"destructiveHint": True}})
        == "write"
    )


@pytest.mark.parametrize(
    "bad_uri",
    [
        "http://169.254.169.254/mcp",
        "https://169.254.169.254/mcp",
        "http://[fe80::1]:8088/mcp",
        "http://[::ffff:169.254.169.254]/mcp",
        "http://100.100.100.200/latest/meta-data/",
        "http://metadata.google.internal/mcp",
        "http://mcp.pan.baidu.com/mcp",
        "https://evil.example.com/mcp",
        "https://mcp.pan.baidu.com/mcp/../admin",
        "https://user:pass@mcp.pan.baidu.com/mcp",
        "https://mcp.pan.baidu.com/mcp#frag",
    ],
)
def test_baidu_netdisk_ssrf_and_host_guards(bad_uri):
    with pytest.raises(cs.Failure, match="^destination$"):
        b1.baidu_netdisk_sync(cs, token="bd_tok_123456", scope=bad_uri)


def test_baidu_netdisk_openapi_folder_guard_and_local_snapshot(tmp_path):
    # Block root `/` and wildcard `*` and path traversal `..` by default!
    for forbidden_scope in ("/", "*", "/*", "dir=/", "dir=*", "dir=/docs/../secret", "folder=/"):
        with pytest.raises(cs.Failure, match="^scope$"):
            b1.baidu_netdisk_sync(cs, token="bd_tok_123456", scope=forbidden_scope)

    # Valid selected folder OpenAPI read-only list
    captured_uris = []

    def mock_xpan(uri, headers, body=None, method=None):
        captured_uris.append((method, uri))
        assert method == "GET"
        assert "method=list" in uri
        assert "pan.baidu.com/rest/2.0/xpan/file" in uri
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "errno": 0,
                    "list": [
                        {
                            "fs_id": "111222333",
                            "path": "/Oddot-ReadOnly/架构笔记.md",
                            "server_filename": "架构笔记.md",
                            "isdir": 0,
                            "size": 4096,
                            "server_mtime": 1766900000,
                        }
                    ],
                },
                ensure_ascii=False,
            ).encode("utf-8"),
        )

    rows, tools = b1.baidu_netdisk_sync(
        cs, token="bd_secret_tok_9876", scope="dir=/Oddot-ReadOnly", transport_raw=mock_xpan
    )
    assert tools is None
    assert len(rows) == 1
    assert rows[0][0] == "baidu-netdisk:file:111222333"
    assert "架构笔记.md" in rows[0][3]
    assert "bd_secret_tok_9876" not in (rows[0][3] + rows[0][4])

    # Explicit opt-in root works ONLY when explicitly requested
    root_rows, _ = b1.baidu_netdisk_sync(
        cs, token="bd_secret_tok_9876", scope="dir=/|allow_root=1", transport_raw=mock_xpan
    )
    assert len(root_rows) == 1

    # Auth error handling (errno -6)
    def mock_xpan_auth_err(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, b'{"errno": -6}'

    with pytest.raises(cs.Failure, match="^auth$"):
        b1.baidu_netdisk_sync(cs, token="bd_expired_1234", scope="/Oddot-ReadOnly", transport_raw=mock_xpan_auth_err)

    # Local JSON snapshot (kit sample)
    snap_rows, snap_tools = b1.baidu_netdisk_sync(cs, scope=str(KITS_ROOT / "baidu-netdisk/sample-baidu-netdisk.json"))
    assert snap_tools is None
    assert len(snap_rows) == 3
    assert any("2026年度复盘提纲.md" in r[3] for r in snap_rows)

    # Symlink rejection
    slink = tmp_path / "snap_link.json"
    slink.symlink_to(KITS_ROOT / "baidu-netdisk/sample-baidu-netdisk.json")
    with pytest.raises(cs.Failure, match="^size$"):
        b1.baidu_netdisk_sync(cs, scope=str(slink))


# ---------------------------------------------------------------------------
# 5. NetEase Cloud Music (`netease_music_sync`) — ncm-cli, M3U8, CSV, dedup
# ---------------------------------------------------------------------------


def test_netease_music_ncm_cli_sample_and_playlist_track_dedup(tmp_path):
    # 1) Kit sample JSON (ncm-cli format)
    sample_rows = b1.netease_music_sync(cs, scope=str(KITS_ROOT / "netease-music/sample-netease-music.json"))
    by_id = {r[0]: r for r in sample_rows}
    assert "netease-music:playlist:24381616" in by_id
    assert "netease-music:track:24381616:186016" in by_id
    assert "netease-music:track:24381616:287035" in by_id
    assert "netease-music:daily-recommendations" in by_id
    assert "netease-music:liked-summary" in by_id
    assert "坂本龙一" in by_id["netease-music:liked-summary"][4]
    assert "播放与写入已禁用" in by_id["netease-music:playlist:24381616"][4]

    # 2) Dedup by (playlist_id, track_id):
    #    - Same track_id twice in playlist A -> 1 entry
    #    - Same track_id in playlist B -> preserved as separate (B, track_id) entry!
    dedup_file = tmp_path / "ncm_dedup.json"
    dedup_file.write_text(
        json.dumps(
            {
                "playlists": [
                    {
                        "id": "pl_A",
                        "name": "歌单 A",
                        "tracks": [
                            {"id": "186016", "name": "晴天", "artists": [{"name": "周杰伦"}]},
                            {"id": "186016", "name": "晴天", "artists": [{"name": "周杰伦"}]},
                            {"id": "287035", "name": "遇见", "artists": [{"name": "孙燕姿"}]},
                        ],
                    },
                    {
                        "id": "pl_B",
                        "name": "歌单 B",
                        "tracks": [
                            {"id": "186016", "name": "晴天", "artists": [{"name": "周杰伦"}]},
                        ],
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = b1.netease_music_sync(cs, scope=str(dedup_file))
    track_ids = [r[0] for r in rows if r[0].startswith("netease-music:track:")]
    assert sorted(track_ids) == [
        "netease-music:track:pl_A:186016",
        "netease-music:track:pl_A:287035",
        "netease-music:track:pl_B:186016",
    ]
    by_id2 = {r[0]: r for r in rows}
    assert "（2 首）" in by_id2["netease-music:playlist:pl_A"][3]
    assert "（1 首）" in by_id2["netease-music:playlist:pl_B"][3]


def test_netease_music_m3u8_csv_jsonl_and_security_guards(tmp_path):
    # 1) M3U8 playlist fallback with duplicate NetEase song URL
    m3u8 = tmp_path / "focus.m3u8"
    m3u8.write_text(
        "#EXTM3U\n"
        "#PLAYLIST:通勤精选\n"
        "#EXTINF:269,周杰伦 - 晴天\n"
        "https://music.163.com/song?id=186016\n"
        "#EXTINF:269,周杰伦 - 晴天\n"
        "https://music.163.com/song?id=186016\n"
        "#EXTINF:210,陈奕迅 - 十年\n"
        "https://music.163.com/song?id=65528\n",
        encoding="utf-8",
    )
    m_rows = b1.netease_music_sync(cs, scope=str(m3u8))
    m_tracks = [r for r in m_rows if r[0].startswith("netease-music:track:")]
    assert len(m_tracks) == 2
    assert any("晴天 - 周杰伦" in r[3] and "04:29" in r[4] for r in m_tracks)
    assert any("通勤精选（2 首）" in r[3] for r in m_rows)

    # 2) GB18030 CSV fallback
    csv_f = tmp_path / "playlist.csv"
    csv_f.write_bytes(
        "歌单ID,歌单名称,歌曲ID,歌曲名,歌手,专辑,时长\n"
        "9001,周末阅读,10001,夜曲,周杰伦,十一月的萧邦,03:46\n"
        "9001,周末阅读,10001,夜曲,周杰伦,十一月的萧邦,03:46\n".encode("gb18030")
    )
    c_rows = b1.netease_music_sync(cs, scope=str(csv_f))
    c_tracks = [r for r in c_rows if r[0].startswith("netease-music:track:")]
    assert len(c_tracks) == 1
    assert c_tracks[0][0] == "netease-music:track:9001:10001"
    assert "十一月的萧邦" in c_tracks[0][4]

    # 3) Security guards: block write/playback URLs, non-allowlisted hosts, symlinks, >64 MiB files
    with pytest.raises(cs.Failure, match="^destination$"):
        b1.netease_music_sync(cs, token="ncm_tok_123456", scope="https://music.163.com/api/song/like")
    with pytest.raises(cs.Failure, match="^destination$"):
        b1.netease_music_sync(cs, token="ncm_tok_123456", scope="https://evil.example.com/playlist.json")

    sym = tmp_path / "sym.m3u8"
    sym.symlink_to(m3u8)
    with pytest.raises(cs.Failure, match="^size$"):
        b1.netease_music_sync(cs, scope=str(sym))

    # Sparse > 64 MiB file guard
    huge = tmp_path / "huge.json"
    with open(huge, "wb") as fh:
        fh.truncate(64 * 1024 * 1024 + 10)
    with pytest.raises(cs.Failure, match="^size$"):
        b1.netease_music_sync(cs, scope=str(huge))


# ---------------------------------------------------------------------------
# 6. Guides, SVGs, .command scripts & sample templates compliance audit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
def test_guides_format_headers_secrets_and_forbidden_words(cid):
    for lang in ("zh-Hans", "en"):
        gpath = GUIDES_ROOT / cid / f"{lang}-human.md"
        assert gpath.is_file(), f"Missing guide: {gpath}"
        text = gpath.read_text(encoding="utf-8")
        assert text.endswith("\n")
        assert "\0" not in text

        # Exact Exchange header format
        parts = text.split("\n\n")
        assert len(parts) >= 5
        title_line = parts[0]
        scope_line = parts[1]
        notice_line = parts[2]
        assert title_line.startswith("# ")
        title = title_line[2:]
        assert 1 <= len(title) <= 60
        assert 1 <= len(scope_line) <= 90 and "\n" not in scope_line
        assert all(ord(ch) >= 32 for ch in title)
        assert all(ord(ch) >= 32 for ch in scope_line)

        if lang == "zh-Hans":
            assert notice_line == "来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。"
            assert "## 操作步骤" in text
            assert "## 隐私与安全" in text
        else:
            assert notice_line == "Third-party connector. Verify the publisher and permissions to protect your privacy."
            assert "## Setup steps" in text
            assert "## Privacy & security" in text

        assert f"../../GuideImages/{cid}/{lang}.svg)" in text
        for step_num in ("1. ", "2. ", "3. ", "4. "):
            assert step_num in text

        # Secret regex check (LocalConnector.checked())
        assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None, f"Secret pattern found in {gpath}"
        # Forbidden edition strings check
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in text, f"Forbidden word {bad!r} in {gpath}"


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
def test_svg_flowcharts_valid_xml_dimensions_and_3_steps(cid):
    for lang in ("zh-Hans", "en"):
        spath = IMAGES_ROOT / cid / f"{lang}.svg"
        assert spath.is_file(), f"Missing SVG: {spath}"
        raw = spath.read_text(encoding="utf-8")
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in raw
        root = ET.fromstring(raw)
        assert root.tag.endswith("svg")
        assert root.attrib.get("width") == "940"
        assert root.attrib.get("height") in ("202", "206")
        assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
        texts = [el.text.strip() for el in root.iter() if el.tag.endswith("text") and el.text]
        assert "1" in texts and "2" in texts and "3" in texts


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
def test_kit_command_scripts_syntax_mode_and_samples(cid):
    script_path = KITS_ROOT / cid / KIT_SCRIPTS[cid]
    assert script_path.is_file(), f"Missing .command script: {script_path}"

    # Verify exact 0o755 executable permissions
    mode = stat.S_IMODE(os.stat(script_path).st_mode)
    assert mode == 0o755, f"Expected 0o755 on {script_path}, got {oct(mode)}"

    script_text = script_path.read_text(encoding="utf-8")
    assert script_text.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in script_text
    assert f"Oddot-Imports/{cid}" in script_text
    assert LOCAL_CONNECTOR_SECRET_RE.search(script_text) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in script_text

    # bash -n syntax verification
    proc = subprocess.run(["bash", "-n", str(script_path)], capture_output=True, text=True)
    assert proc.returncode == 0, f"bash -n failed for {script_path}: {proc.stderr}"

    # Sample JSON verification
    sample_path = KITS_ROOT / cid / f"sample-{cid}.json"
    assert sample_path.is_file(), f"Missing sample file: {sample_path}"
    sample_text = sample_path.read_text(encoding="utf-8")
    assert LOCAL_CONNECTOR_SECRET_RE.search(sample_text) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in sample_text
    parsed = json.loads(sample_text)
    assert isinstance(parsed, dict) and len(parsed) >= 2



def test_edge_cases_jsonl_txt_empty_and_http_errors(tmp_path, monkeypatch):
    # Douyin JSONL + TXT share file + empty export
    dj = tmp_path / "douyin.jsonl"
    dj.write_text(
        '{"_type":"header","version":1}\n'
        '{"aweme_id":"750111222333","title":"JSONL作品","transcript":"字幕片段"}\n',
        encoding="utf-8",
    )
    assert len(b1.douyin_sync(cs, scope=str(dj))) == 1

    dtxt = tmp_path / "shares.txt"
    dtxt.write_text("https://www.douyin.com/video/750999888777 分享文本测试\n", encoding="utf-8")
    assert len(b1.douyin_sync(cs, scope=str(dtxt))) == 1

    dempty = tmp_path / "empty.json"
    dempty.write_text("[]", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^empty$"):
        b1.douyin_sync(cs, scope=str(dempty))

    # Ximalaya malformed OPML, 401 auth, 429 rate limit, default dir
    bad_opml = tmp_path / "broken.opml"
    bad_opml.write_text("<opml><unclosed>", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        b1.ximalaya_sync(cs, scope=str(bad_opml))

    with pytest.raises(cs.Failure, match="^auth$"):
        b1.ximalaya_sync(
            cs,
            token="xiaoya_key_123456",
            scope="",
            transport_raw=lambda u, h, b=None, m=None: (401, {}, b'{"error":"unauth"}'),
        )
    with pytest.raises(cs.Failure, match="^rate$"):
        b1.ximalaya_sync(
            cs,
            token="xiaoya_key_123456",
            scope="",
            transport_raw=lambda u, h, b=None, m=None: (429, {}, b'{"error":"rate"}'),
        )

    # Baidu Netdisk remote MCP 401 auth error
    with pytest.raises(cs.Failure, match="^auth$"):
        b1.baidu_netdisk_sync(
            cs,
            token="bad_bearer_123456",
            scope="https://mcp-pan.baidu.com/mcp",
            transport_raw=lambda u, h, b=None, m=None: (401, {}, b""),
        )

    # NetEase Music JSONL + default ~/Documents/Oddot-Imports/netease-music fallback
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    ncm_dir = tmp_path / "Documents/Oddot-Imports/netease-music"
    ncm_dir.mkdir(parents=True)
    (ncm_dir / "export.jsonl").write_text(
        '{"_type":"header"}\n'
        '{"playlist_id":"pl1","playlist_name":"夜听","track_id":"101","name":"夜空中最亮的星","artists":["逃跑计划"]}\n'
        '{"record_type":"daily_recommend","id":"202","name":"稻香","artists":["周杰伦"],"reason":"每日推荐"}\n'
        '{"record_type":"liked_summary","total_liked":99,"top_artists":["周杰伦"]}\n',
        encoding="utf-8",
    )
    ncm_rows = b1.netease_music_sync(cs, scope="")
    ids = {r[0] for r in ncm_rows}
    assert "netease-music:playlist:pl1" in ids
    assert "netease-music:track:pl1:101" in ids
    assert "netease-music:daily-recommendations" in ids
    assert "netease-music:liked-summary" in ids


def test_command_scripts_noninteractive_e2e_with_stub_open(tmp_path):
    # Create a stub `open` binary in tmp_path so tests never launch Finder or a browser
    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    stub_open = stub_bin / "open"
    stub_open.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    os.chmod(stub_open, 0o755)

    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["PATH"] = f"{stub_bin}:{env.get('PATH', '/usr/bin:/bin')}"

    # 1) Douyin script option [2]: organize pasted share link -> latest.json -> douyin_sync parses cleanly!
    dy_script = KITS_ROOT / "douyin" / KIT_SCRIPTS["douyin"]
    dy_input = (
        "2\n"
        "5.12 复制打开抖音，看看【测试作者的作品】脚本整理测试视频 https://www.douyin.com/video/7488001122334455667\n"
    )
    res_dy = subprocess.run(
        [str(dy_script)],
        input=dy_input,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res_dy.returncode == 0, res_dy.stderr
    out_dy = tmp_path / "Documents/Oddot-Imports/douyin/latest.json"
    assert out_dy.is_file()
    dy_rows = b1.douyin_sync(cs, scope=str(out_dy))
    assert len(dy_rows) == 1 and dy_rows[0][0] == "douyin:video:7488001122334455667"
    assert "测试作者" in dy_rows[0][4]

    # 2) Baidu Netdisk script option [1]: blocks `/`, `//` and accepts `/Oddot-ReadOnly`
    bd_script = KITS_ROOT / "baidu-netdisk" / KIT_SCRIPTS["baidu-netdisk"]
    for bad_folder in ("/\n", "//\n", "//Oddot\n"):
        res_bd_block = subprocess.run(
            [str(bd_script)],
            input=f"1\n{bad_folder}",
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert res_bd_block.returncode != 0

    res_bd_ok = subprocess.run(
        [str(bd_script)],
        input="1\n/Oddot-ReadOnly\n",
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res_bd_ok.returncode == 0, res_bd_ok.stderr
    policy_path = tmp_path / "Documents/Oddot-Imports/baidu-netdisk/.config/readonly-policy.json"
    policy = json.loads(policy_path.read_text("utf-8"))
    assert policy["allowed_readonly_folder"] == "/Oddot-ReadOnly"
    assert policy["allow_root_wildcard"] is False
    assert set(policy["allowed_read_tools"]) == {"file_list", "doc_list", "search"}
    for w in ("upload", "create", "share", "link", "move", "copy", "rename", "delete"):
        assert w in policy["disabled_write_tools"]

    # Policy stored under `.config/` MUST NOT be mistaken for a snapshot when folder has no snapshots,
    # nor interfere with offline folder sync of latest.json
    bd_dir = tmp_path / "Documents/Oddot-Imports/baidu-netdisk"
    with pytest.raises(cs.Failure, match="^scope$"):
        b1.baidu_netdisk_sync(cs, scope=str(bd_dir))
    (bd_dir / "latest.json").write_text(
        json.dumps({"dir": "/Oddot-ReadOnly", "list": [{"fs_id": "999", "server_filename": "notes.md", "isdir": 0}]}),
        encoding="utf-8",
    )
    bd_rows, _ = b1.baidu_netdisk_sync(cs, scope=str(bd_dir))
    assert len(bd_rows) == 1 and bd_rows[0][0] == "baidu-netdisk:local:999"

    # Refuse symlink policy target
    policy_path.unlink()
    victim = tmp_path / "victim.json"
    victim.write_text("safe", encoding="utf-8")
    policy_path.symlink_to(victim)
    res_bd_sym = subprocess.run(
        [str(bd_script)],
        input="1\n/Oddot-ReadOnly\n",
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res_bd_sym.returncode != 0
    assert victim.read_text("utf-8") == "safe"



# ---------------------------------------------------------------------------
# 7. Audit Regression Tests (Douyin, NetEase Music, Ximalaya, Baidu Netdisk)
# ---------------------------------------------------------------------------


def test_douyin_malformed_duration_ms_cross_file_dedup_and_bsd_mktemp_twice(tmp_path):
    # 1) Malformed duration_ms ("N/A", bool True/False, NaN, negative) MUST NOT crash batch!
    bad_dur = tmp_path / "dur_cases.json"
    bad_dur.write_text(
        json.dumps(
            [
                {"aweme_id": "7600000000000000001", "title": "非数字时长", "duration_ms": "N/A"},
                {"aweme_id": "7600000000000000002", "title": "布尔时长True", "duration_ms": True},
                {"aweme_id": "7600000000000000003", "title": "布尔时长False", "duration_ms": False},
                {"aweme_id": "7600000000000000004", "title": "正常毫秒时长", "duration_ms": 125000},
                {"aweme_id": "7600000000000000005", "title": "异常字符串NaN", "duration_ms": "NaN"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = b1.douyin_sync(cs, scope=str(bad_dur))
    assert len(rows) == 5
    by_id = {r[0]: r for r in rows}
    assert "时长：" not in by_id["douyin:video:7600000000000000001"][4]
    assert "时长：" not in by_id["douyin:video:7600000000000000002"][4]
    assert "时长：" not in by_id["douyin:video:7600000000000000003"][4]
    assert "时长：02:05" in by_id["douyin:video:7600000000000000004"][4]
    assert "时长：" not in by_id["douyin:video:7600000000000000005"][4]

    # 2) Fallback aweme_id hash without `:{idx}` deduplicates identical records across two files
    dedup_dir = tmp_path / "douyin_multi"
    dedup_dir.mkdir()
    (dedup_dir / "a.json").write_text(
        json.dumps([{"title": "无ID测试视频", "author": "作者甲"}]), encoding="utf-8"
    )
    (dedup_dir / "b.json").write_text(
        json.dumps(
            [
                {"title": "另一条记录", "author": "作者乙"},
                {"title": "无ID测试视频", "author": "作者甲", "transcript": "补全字幕"},
            ]
        ),
        encoding="utf-8",
    )
    multi_rows = b1.douyin_sync(cs, scope=str(dedup_dir))
    assert len(multi_rows) == 2
    assert any("无ID测试视频" in r[3] and "补全字幕" in r[4] for r in multi_rows)

    # 3) Douyin .command script BSD mktemp: run TWICE back-to-back & verify symlink refusal
    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    stub_open = stub_bin / "open"
    stub_open.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    os.chmod(stub_open, 0o755)
    tmp_dir = tmp_path / "custom_tmp"
    tmp_dir.mkdir()

    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["TMPDIR"] = str(tmp_dir)
    env["PATH"] = f"{stub_bin}:{env.get('PATH', '/usr/bin:/bin')}"

    dy_script = KITS_ROOT / "douyin" / KIT_SCRIPTS["douyin"]
    dy_in = "2\nhttps://www.douyin.com/video/7611111111111111111 二次运行测试\n"
    for _ in range(2):
        res = subprocess.run([str(dy_script)], input=dy_in, env=env, capture_output=True, text=True, timeout=15)
        assert res.returncode == 0, res.stderr
    # Confirm temp files were cleaned up and no literal `oddot_douyin_XXXXXX.txt` was created
    assert list(tmp_dir.iterdir()) == []

    # Refuse symlink latest.json
    out_dy = tmp_path / "Documents/Oddot-Imports/douyin/latest.json"
    out_dy.unlink()
    victim = tmp_path / "victim_dy.json"
    victim.write_text("untouched", encoding="utf-8")
    out_dy.symlink_to(victim)
    res_sym = subprocess.run([str(dy_script)], input=dy_in, env=env, capture_output=True, text=True, timeout=15)
    assert res_sym.returncode != 0
    assert victim.read_text("utf-8") == "untouched"


def test_netease_music_whole_segment_path_filter_cross_file_dedup_and_finder_spaces(tmp_path):
    # 1) Whole-segment path filter: `/api/v1/playlist/detail` & `/api/v1/liked/summary` MUST succeed!
    def mock_partner_api(uri, headers, body=None, method=None):
        assert headers["Authorization"] == "Bearer ncm_partner_998877"
        return (
            200,
            {"Content-Type": "application/json"},
            json.dumps(
                {
                    "playlists": [
                        {
                            "id": "24381616",
                            "name": "伙伴接口歌单",
                            "tracks": [{"id": "186016", "name": "晴天", "artists": [{"name": "周杰伦"}]}],
                        }
                    ],
                    "liked_summary": {"total_liked": 42, "top_artists": ["周杰伦"]},
                },
                ensure_ascii=False,
            ).encode("utf-8"),
        )

    ok_rows = b1.netease_music_sync(
        cs,
        token="ncm_partner_998877",
        scope="https://interface.music.163.com/api/v1/playlist/detail?id=24381616",
        transport_raw=mock_partner_api,
    )
    assert any(r[0] == "netease-music:track:24381616:186016" for r in ok_rows)

    ok_liked = b1.netease_music_sync(
        cs,
        token="ncm_partner_998877",
        scope="https://music.163.com/api/v1/liked/summary",
        transport_raw=mock_partner_api,
    )
    assert any(r[0] == "netease-music:liked-summary" for r in ok_liked)

    # Write/playback path segments MUST be blocked!
    for blocked_url in (
        "https://music.163.com/api/v1/play",
        "https://music.163.com/api/v1/play/186016",
        "https://music.163.com/api/v1/playback/start",
        "https://music.163.com/api/v1/like",
        "https://music.163.com/api/v1/song/unlike",
        "https://music.163.com/api/v1/playlist/create",
        "https://music.163.com/api/v1/playlist/delete",
        "https://music.163.com/api/v1/comment/add",
        "file:///etc/passwd",
        "ftp://music.163.com/list.json",
    ):
        with pytest.raises(cs.Failure, match="^destination$"):
            b1.netease_music_sync(cs, token="ncm_partner_998877", scope=blocked_url, transport_raw=mock_partner_api)

    # 2) Fallback track/daily hashes without `:{idx}` deduplicate across files
    ncm_dir = tmp_path / "ncm_multi"
    ncm_dir.mkdir()
    (ncm_dir / "a.json").write_text(
        json.dumps(
            {
                "playlists": [{"id": "p1", "name": "混合", "tracks": [{"name": "无ID曲目", "artists": ["乐队A"]}]}],
                "daily_recommendations": [{"name": "无ID日推", "artists": ["乐队B"]}],
            }
        ),
        encoding="utf-8",
    )
    (ncm_dir / "b.json").write_text(
        json.dumps(
            {
                "playlists": [
                    {
                        "id": "p1",
                        "name": "混合",
                        "tracks": [
                            {"name": "其他曲目", "artists": ["乐队C"]},
                            {"name": "无ID曲目", "artists": ["乐队A"]},
                        ],
                    }
                ],
                "daily_recommendations": [
                    {"name": "另一首日推", "artists": ["乐队D"]},
                    {"name": "无ID日推", "artists": ["乐队B"]},
                ],
            }
        ),
        encoding="utf-8",
    )
    dedup_rows = b1.netease_music_sync(cs, scope=str(ncm_dir))
    track_rows = [r for r in dedup_rows if r[0].startswith("netease-music:track:")]
    assert len(track_rows) == 2
    daily_row = next(r for r in dedup_rows if r[0] == "netease-music:daily-recommendations")
    assert "（2 首）" in daily_row[3]

    # 3) NetEase .command script: Finder `\ ` space-path unescaping AND same-file cp guard
    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    stub_open = stub_bin / "open"
    stub_open.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    os.chmod(stub_open, 0o755)

    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["PATH"] = f"{stub_bin}:{env.get('PATH', '/usr/bin:/bin')}"

    src_dir = tmp_path / "My Music Exports"
    src_dir.mkdir()
    spaced_csv = src_dir / "My Focus Playlist.csv"
    spaced_csv.write_text("playlist_id,track_id,track_name,artist\np1,t1,晴天,周杰伦\n", encoding="utf-8")
    escaped_input = str(spaced_csv).replace(" ", "\\ ")

    ncm_script = KITS_ROOT / "netease-music" / KIT_SCRIPTS["netease-music"]
    res1 = subprocess.run(
        [str(ncm_script)], input=f"2\n{escaped_input}\n", env=env, capture_output=True, text=True, timeout=15
    )
    assert res1.returncode == 0, res1.stderr
    copied = tmp_path / "Documents/Oddot-Imports/netease-music/My Focus Playlist.csv"
    assert copied.is_file()

    # Same-file source == destination MUST succeed cleanly without `cp` error!
    escaped_same = str(copied).replace(" ", "\\ ")
    res_same = subprocess.run(
        [str(ncm_script)], input=f"2\n{escaped_same}\n", env=env, capture_output=True, text=True, timeout=15
    )
    assert res_same.returncode == 0, res_same.stderr


def test_ximalaya_api_error_codes_uri_schemes_cross_file_dedup_and_finder_spaces(tmp_path):
    # 1) Non-zero API error_no/code mapped cleanly in BOTH default and custom HTTPS endpoint modes
    with pytest.raises(cs.Failure, match="^auth$"):
        b1.ximalaya_sync(
            cs,
            token="xiaoya_key_123456",
            scope="https://api.ximalaya.com/xiaoya/v1/custom",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"error_no": 10001, "error_desc": "bad key"}'),
        )
    with pytest.raises(cs.Failure, match="^rate$"):
        b1.ximalaya_sync(
            cs,
            token="xiaoya_key_123456",
            scope="",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"code": 429, "message": "too many requests"}'),
        )
    with pytest.raises(cs.Failure, match="^api$"):
        b1.ximalaya_sync(
            cs,
            token="xiaoya_key_123456",
            scope="",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"error_no": 50001, "error_desc": "backend error"}'),
        )
    with pytest.raises(cs.Failure, match="^api$"):
        b1.ximalaya_sync(
            cs,
            token="xiaoya_key_123456",
            scope="https://api.ximalaya.com/xiaoya/v1/custom",
            transport_raw=lambda u, h, b=None, m=None: (200, {}, b'{"code": 5002, "message": "service unavailable"}'),
        )

    # 2) Non-http(s) URI schemes rejected with Failure("destination")
    for bad_scheme in ("file:///etc/passwd", "ftp://api.ximalaya.com/subs.json", "gopher://127.0.0.1/x"):
        with pytest.raises(cs.Failure, match="^destination$"):
            b1.ximalaya_sync(cs, token="", scope=bad_scheme)
        with pytest.raises(cs.Failure, match="^destination$"):
            b1.ximalaya_sync(cs, token="xiaoya_key_123456", scope=bad_scheme)

    # 3) Fallback dedup hash without `:{idx}` deduplicates identical records across files
    x_dir = tmp_path / "xima_multi"
    x_dir.mkdir()
    (x_dir / "a.json").write_text(json.dumps([{"album_title": "无ID专辑", "track_title": "第1集"}]), encoding="utf-8")
    (x_dir / "b.json").write_text(
        json.dumps(
            [
                {"album_title": "另一专辑", "track_title": "第2集"},
                {"album_title": "无ID专辑", "track_title": "第1集", "played_seconds": 90},
            ]
        ),
        encoding="utf-8",
    )
    x_rows = b1.ximalaya_sync(cs, scope=str(x_dir))
    assert len(x_rows) == 2
    assert any("第1集" in r[3] and "播放进度：01:30" in r[4] for r in x_rows)

    # 4) Ximalaya .command script: Finder `\ ` space-path unescaping AND same-file cp guard
    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    stub_open = stub_bin / "open"
    stub_open.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    os.chmod(stub_open, 0o755)

    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["PATH"] = f"{stub_bin}:{env.get('PATH', '/usr/bin:/bin')}"

    src_dir = tmp_path / "Podcast Exports"
    src_dir.mkdir()
    spaced_opml = src_dir / "My Shows.opml"
    spaced_opml.write_text('<opml version="2.0"><body><outline text="Show" htmlUrl="https://www.ximalaya.com/album/99"/></body></opml>', encoding="utf-8")

    xm_script = KITS_ROOT / "ximalaya" / KIT_SCRIPTS["ximalaya"]
    res1 = subprocess.run(
        [str(xm_script)],
        input=f"3\n{str(spaced_opml).replace(' ', chr(92) + ' ')}\n",
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res1.returncode == 0, res1.stderr
    copied = tmp_path / "Documents/Oddot-Imports/ximalaya/My Shows.opml"
    assert copied.is_file()

    # Same-file source == destination MUST succeed cleanly!
    res_same = subprocess.run(
        [str(xm_script)],
        input=f"3\n{str(copied).replace(' ', chr(92) + ' ')}\n",
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res_same.returncode == 0, res_same.stderr


def test_baidu_netdisk_remote_mcp_gzip_and_double_slash_guard():
    # 1) Remote MCP gzip-compressed responses (both JSON and SSE) MUST decompress cleanly!
    tools = [
        {"name": "file_list", "description": "列出文件", "inputSchema": {"type": "object"}},
        {"name": "delete_file", "description": "删除文件", "inputSchema": {"type": "object"}},
    ]

    def mock_gzip_mcp(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        m = req["method"]
        if m == "initialize":
            payload = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}).encode()
            return (
                200,
                {"Content-Type": "application/json", "Content-Encoding": "gzip", "Mcp-Session-Id": "sess-gz"},
                gzip.compress(payload),
            )
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            frame = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools}}, ensure_ascii=False)
            sse_bytes = f"data: {frame}\n\n".encode("utf-8")
            return (
                200,
                {"Content-Type": "text/event-stream", "Content-Encoding": "gzip"},
                gzip.compress(sse_bytes),
            )
        raise AssertionError(m)

    rows, mcp_tools = b1.baidu_netdisk_sync(
        cs,
        token="baidu_gzip_tok_123456",
        scope="https://mcp-pan.baidu.com/mcp",
        transport_raw=mock_gzip_mcp,
    )
    assert len(rows) == 1 and rows[0][0] == "baidu-netdisk:catalog"
    assert {t[0]: t[4] for t in mcp_tools} == {"file_list": "read", "delete_file": "write"}

    # 2) Reject double-slash `//` folder paths and non-http(s) URI schemes
    for bad_dir in ("//", "//Oddot", "dir=//Oddot", "/Oddot//Sub"):
        with pytest.raises(cs.Failure, match="^scope$"):
            b1.baidu_netdisk_sync(cs, token="bd_tok_123456", scope=bad_dir)
    for bad_uri in ("file:///etc/passwd", "ftp://pan.baidu.com/list"):
        with pytest.raises(cs.Failure, match="^destination$"):
            b1.baidu_netdisk_sync(cs, token="bd_tok_123456", scope=bad_uri)

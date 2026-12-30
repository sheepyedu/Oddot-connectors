"""Comprehensive offline unit tests for Batch D2 staged media, content & fitness connectors:
  - kuaishou
  - toutiao
  - keep-fitness
  - bilibili-community
"""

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

ROOT = Path(__file__).resolve().parents[2]
CS_PATH = ROOT / "macOS/Resources/OddotID/connector_sources.py"
D2_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_d2_media_fitness.py"
GUIDES_DIR = ROOT / "macOS/Resources/SourceGuides"
IMAGES_DIR = ROOT / "macOS/Resources/GuideImages"
KITS_DIR = ROOT / "macOS/Tools/Exchange/kits"

CONNECTOR_IDS = ("kuaishou", "toutiao", "keep-fitness", "bilibili-community")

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
    r"(?i)-----BEGIN .*PRIVATE KEY"
    r"|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}"
    r"|(?:password|token|api[_-]?key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{10,}"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("d2_test_connector_sources", CS_PATH)
d2 = _load_module("d2_test_staged_adapter", D2_PATH)


def _make_mcp_mock(tools_list, *, captured=None):
    def mock_raw(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            return (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "sess-d2-toutiao"},
                json.dumps(
                    {"jsonrpc": "2.0", "id": req["id"], "result": {"protocolVersion": "2025-06-18"}}
                ).encode("utf-8"),
            )
        if m == "notifications/initialized":
            return 202, {}, b""
        if m == "tools/list":
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"tools": tools_list}}).encode("utf-8"),
            )
        raise AssertionError(f"Unexpected MCP method: {m}")

    return mock_raw


# ---------------------------------------------------------------------------
# 1. Isolated pure-stdlib import & module exports / ADAPTER_SPECS checks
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
                f"import sys; sys.path.insert(0, {str(D2_PATH.parent)!r}); "
                "import batch_d2_media_fitness as m; "
                "assert m.EXTRA_HOSTS == set(); "
                "assert m.CLOUD_SERVICES == (); "
                "assert m.LOCAL_MCP_BRIDGES_ADD == ('toutiao',); "
                "assert m.ALL_NEW_SERVICES == ('kuaishou', 'toutiao', 'keep-fitness', 'bilibili-community'); "
                "assert len(m.ADAPTER_SPECS) == 4; "
                "print('BATCH_D2_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_D2_STDLIB_OK" in proc.stdout


def test_adapter_specs_schema_bounds_and_compliance():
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
    for spec in d2.ADAPTER_SPECS:
        assert required_keys.issubset(spec.keys())
        ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        serialized = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in serialized
        assert not LOCAL_CONNECTOR_SECRET_RE.search(serialized)
    assert ids == list(CONNECTOR_IDS)


# ---------------------------------------------------------------------------
# 2. kuaishou: share URLs, work-ID dedup, tags/notes, creator OpenAPI & scope warning
# ---------------------------------------------------------------------------


def test_kuaishou_share_url_work_id_dedup_and_tags_notes_merge(tmp_path):
    folder = tmp_path / "ks_dir"
    folder.mkdir()

    # Plain share text file containing short-video URL & boilerplate
    (folder / "shares.txt").write_text(
        "快手分享：十分钟学会红烧肉 @阿城厨房 #美食 #家常菜 "
        "https://www.kuaishou.com/short-video/3x9a8b7c6d5e4f1 复制此消息，打开【快手】直接观看！\n"
        "备注：冰糖炒糖色小火慢熬\n"
        "\n"
        "木工榫卯教学 https://m.kuaishou.com/fw/photo/3x2m4n6p8q1r9s2\n"
        "标签：木工, 手工\n"
        "备注：留好 1:8 燕尾角度\n",
        encoding="utf-8",
    )

    # JSON containing the SAME work_id 3x9a8b7c6d5e4f1 with extra personal tags & note
    (folder / "extra.json").write_text(
        json.dumps(
            {
                "items": [
                    {
                        "photo_id": "3x9a8b7c6d5e4f1",
                        "title": "十分钟学会红烧肉不腻秘诀",
                        "personal_tags": ["周末菜单", "家常菜"],
                        "my_note": "记得最后大火收汁",
                        "collected_at": "2026-12-27T18:00:00+08:00",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = d2.kuaishou_sync(cs, str(folder))
    assert len(rows) == 2
    by_id = {r[0]: r for r in rows}

    w1 = by_id["kuaishou:work:3x9a8b7c6d5e4f1"]
    assert w1[2] == 1
    assert "十分钟学会红烧肉不腻秘诀" in w1[3]
    assert "作品ID：3x9a8b7c6d5e4f1" in w1[4]
    assert "#美食" in w1[4] and "#家常菜" in w1[4] and "#周末菜单" in w1[4]
    assert "冰糖炒糖色小火慢熬" in w1[4] and "记得最后大火收汁" in w1[4]
    assert "https://www.kuaishou.com/short-video/3x9a8b7c6d5e4f1" in w1[4]

    w2 = by_id["kuaishou:work:3x2m4n6p8q1r9s2"]
    assert "木工" in w2[4] and "1:8" in w2[4]


def test_kuaishou_creator_openapi_export_and_gb18030_csv(tmp_path):
    openapi_file = tmp_path / "creator_openapi.json"
    openapi_file.write_text(
        json.dumps(
            {
                "result": 1,
                "source": "kuaishou-creator-openapi",
                "granted_scopes": ["user_video_info"],
                "data": {
                    "video_list": [
                        {
                            "photo_id": "3xCreator001",
                            "caption": "2026 摄影布光实测",
                            "author": "光影实验室",
                            "view_count": 12500,
                            "like_count": 980,
                            "comment_count": 45,
                            "share_count": 62,
                            "create_time": "2026-12-25T12:00:00+08:00",
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = d2.kuaishou_sync(cs, str(openapi_file))
    assert len(rows) == 1
    assert rows[0][0] == "kuaishou:work:3xCreator001"
    assert rows[0][3] == "快手创作者作品 · 2026 摄影布光实测"
    assert "播放 12500" in rows[0][4] and "点赞 980" in rows[0][4]
    assert "权限范围缺失" not in rows[0][4]

    # GB18030 CSV support
    gb_csv = tmp_path / "ks_gb.csv"
    gb_csv.write_bytes(
        "作品ID,标题,作者,个人标签,备注,收藏时间\n"
        "3xGB180301,川菜麻婆豆腐,老张做菜,川菜 豆腐,豆瓣酱要小火炒出红油,2026年12月20日\n".encode("gb18030")
    )
    gb_rows = d2.kuaishou_sync(cs, str(gb_csv))
    assert len(gb_rows) == 1
    assert gb_rows[0][0] == "kuaishou:work:3xGB180301"
    assert "#川菜" in gb_rows[0][4] and "豆瓣酱要小火炒出红油" in gb_rows[0][4]


def test_kuaishou_missing_creator_scope_warns_clearly(tmp_path):
    # Case A: OpenAPI error envelope with missing scope
    err_json = tmp_path / "scope_err.json"
    err_json.write_text(
        json.dumps(
            {
                "result": 100200,
                "error_msg": "missing required creator scope: user_video_info",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows_err = d2.kuaishou_sync(cs, str(err_json))
    assert len(rows_err) == 1
    assert rows_err[0][0] == "kuaishou:notice:creator-scope"
    assert "权限范围缺失提示" in rows_err[0][3]
    assert "user_video_info" in rows_err[0][4]
    assert "open.kuaishou.com" in rows_err[0][4]
    assert "不使用任何已归档第三方爬虫" in rows_err[0][4]

    # Case B: Creator export declaring granted_scopes without video scope, alongside valid share items
    partial_json = tmp_path / "partial_scope.json"
    partial_json.write_text(
        json.dumps(
            {
                "source": "kuaishou-creator-openapi",
                "granted_scopes": ["user_info"],
                "share_links": [
                    {
                        "url": "https://www.kuaishou.com/short-video/3xShareKeep99",
                        "title": "普通分享链接仍正常保留",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows_partial = d2.kuaishou_sync(cs, str(partial_json))
    assert len(rows_partial) == 2
    assert rows_partial[0][0] == "kuaishou:notice:creator-scope"
    assert rows_partial[1][0] == "kuaishou:work:3xShareKeep99"


def test_kuaishou_sample_file_parses_cleanly():
    rows = d2.kuaishou_sync(cs, str(KITS_DIR / "kuaishou/sample-kuaishou.json"))
    assert len(rows) == 3
    keys = {r[0] for r in rows}
    assert "kuaishou:work:3x9a8b7c6d5e4f1" in keys
    assert "kuaishou:work:3x2m4n6p8q1r9s2" in keys
    assert "kuaishou:work:3x7k5j3h1g9f8d0" in keys


# ---------------------------------------------------------------------------
# 3. toutiao: personal vs hot-board strict separation & local MCP SSRF blocking
# ---------------------------------------------------------------------------


def test_toutiao_personal_vs_hotboard_strict_separation_and_dedup(tmp_path):
    mixed = tmp_path / "toutiao_mixed.json"
    shared_aid = "7451234567890123456"
    mixed.write_text(
        json.dumps(
            {
                "fetched_at": "2026-12-28T09:30:00+08:00",
                "personal": [
                    {
                        "url": f"https://www.toutiao.com/article/{shared_aid}/",
                        "title": "城市绿道调研报道",
                        "tags": ["规划"],
                        "my_note": "第一条个人阅读笔记",
                        "collected_at": "2026-12-27T20:00:00+08:00",
                    },
                    {
                        "group_id": shared_aid,
                        "title": "城市绿道调研报道（深度版）",
                        "tags": ["步行"],
                        "my_note": "第二条补充阅读备注",
                        "collected_at": "2026-12-28T08:00:00+08:00",
                    },
                ],
                "hot_board": [
                    {
                        "article_id": shared_aid,
                        "title": "城市绿道话题冲上头条热榜",
                        "category": "hot",
                        "is_hot_board": True,
                        "rank": 3,
                        "hot_value": "2400万",
                        "fetched_at": "2026-12-28T09:30:00+08:00",
                    },
                    {
                        "article_id": "7452000999888777666",
                        "title": "元旦铁路增开公告",
                        "category": "hot",
                        "rank": 1,
                        "fetched_at": "2026-12-28T09:30:00+08:00",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows, mcp_tools = d2.toutiao_sync(cs, scope=str(mixed))
    assert mcp_tools is None
    # 1 deduplicated personal article + 2 isolated hot-board entries = 3 total
    assert len(rows) == 3
    by_id = {r[0]: r for r in rows}

    # Personal entry: mine=1, deduplicated across both occurrences, preserves both notes
    p_row = by_id[f"toutiao:personal:{shared_aid}"]
    assert p_row[2] == 1
    assert p_row[3] == "头条收藏 · 城市绿道调研报道（深度版）"
    assert "类别：个人收藏/阅读备注" in p_row[4]
    assert "第一条个人阅读笔记" in p_row[4] and "第二条补充阅读备注" in p_row[4]
    assert "#规划" in p_row[4] and "#步行" in p_row[4]

    # Hot-board entry with the SAME article_id MUST be completely separate (mine=0)
    h_same = by_id[f"toutiao:hot:{shared_aid}"]
    assert h_same[2] == 0
    assert h_same[3].startswith("头条热榜（非个人阅读） · ")
    assert "抓取时间：2026-12-28T09:30:00+08:00" in h_same[4]
    assert "热榜排名：第 3 名" in h_same[4]
    assert "第一条个人阅读笔记" not in h_same[4]

    h_other = by_id["toutiao:hot:7452000999888777666"]
    assert h_other[2] == 0
    assert h_other[3] == "头条热榜（非个人阅读） · 元旦铁路增开公告"
    assert "抓取时间：2026-12-28T09:30:00+08:00" in h_other[4]


def test_toutiao_plain_text_and_csv_hot_flag(tmp_path):
    txt = tmp_path / "notes.md"
    txt.write_text(
        "- 人工智能开源架构演进 https://www.toutiao.com/a7459001122334455667/\n"
        "备注：重点对比推理框架延迟数据\n"
        "标签：AI 架构\n",
        encoding="utf-8",
    )
    rows, _ = d2.toutiao_sync(cs, scope=str(txt))
    assert len(rows) == 1
    assert rows[0][0] == "toutiao:personal:7459001122334455667"
    assert rows[0][2] == 1
    assert "重点对比推理框架延迟数据" in rows[0][4]

    csv_file = tmp_path / "hot.csv"
    csv_file.write_text(
        "article_id,title,category,is_hot_board,fetched_at\n"
        "7458887776665554443,寒潮降温预警,hot,true,2026-12-29T07:00:00+08:00\n",
        encoding="utf-8",
    )
    h_rows, _ = d2.toutiao_sync(cs, scope=str(csv_file))
    assert len(h_rows) == 1
    assert h_rows[0][2] == 0
    assert h_rows[0][3].startswith("头条热榜（非个人阅读） · ")
    assert "抓取时间：2026-12-29T07:00:00+08:00" in h_rows[0][4]


def test_toutiao_mode2_local_mcp_bridge_and_read_only_enforcement():
    captured = []
    tools = [
        {"name": "get_toutiao_hot_news", "description": "Fetch public Toutiao hot board", "inputSchema": {}},
        {"name": "search_hot_topics", "description": "Search public trending headlines", "inputSchema": {}},
        {"name": "post_comment", "description": "Post a comment to an article", "inputSchema": {}},
        {"name": "login_with_cookie", "description": "Inject login cookie", "inputSchema": {}},
    ]
    rows, mcp_tools = d2.toutiao_sync(
        cs,
        scope="http://127.0.0.1:8080/mcp",
        transport_raw=_make_mcp_mock(tools, captured=captured),
    )
    assert len(rows) == 1
    assert rows[0][0] == "toutiao:catalog"
    assert rows[0][2] == 0
    assert rows[0][3].startswith("头条热榜（非个人阅读） · ")
    assert "xiedeming/ai-news-mcp" in rows[0][4]
    assert "抓取时间：" in rows[0][4]

    risks = {name: risk for name, _, _, _, risk in mcp_tools}
    assert risks["get_toutiao_hot_news"] == "read"
    assert risks["search_hot_topics"] == "read"
    assert risks["post_comment"] == "write"
    assert risks["login_with_cookie"] == "write"


@pytest.mark.parametrize(
    "bad_endpoint",
    [
        "https://evil.example.com/mcp",
        "http://example.com/mcp",
        "http://169.254.169.254/latest/meta-data/",
        "https://169.254.169.254/mcp",
        "http://[fe80::1]:8080/mcp",
        "http://100.100.100.200/latest/meta-data/",
        "http://metadata.google.internal/mcp",
        "http://[::ffff:169.254.169.254]/mcp",
        "http://0xa9fea9fe/mcp",
        "http://user:pass@127.0.0.1:8080/mcp",
        "http://127.0.0.1:8080/mcp#frag",
        "file:///etc/passwd",
        "ftp://127.0.0.1/mcp",
    ],
)
def test_toutiao_mode2_ssrf_and_metadata_blocked(bad_endpoint):
    with pytest.raises(cs.Failure, match="^destination$"):
        d2.toutiao_sync(cs, scope=bad_endpoint)


def test_toutiao_sample_file_parses_cleanly():
    rows, mcp_tools = d2.toutiao_sync(cs, scope=str(KITS_DIR / "toutiao/sample-toutiao.json"))
    assert mcp_tools is None
    personal = [r for r in rows if r[2] == 1]
    hot = [r for r in rows if r[2] == 0]
    assert len(personal) == 2
    assert len(hot) == 1
    assert hot[0][3].startswith("头条热榜（非个人阅读） · ")


# ---------------------------------------------------------------------------
# 4. keep-fitness: GPS coordinate stripping, (date, duration, type) dedup, no fake distance
# ---------------------------------------------------------------------------


def test_keep_gpx_strips_all_gps_coordinates_and_computes_haversine(tmp_path):
    gpx_file = tmp_path / "morning_run.gpx"
    # Use distinct, unmistakable sensitive home/work lat/lon digits
    gpx_file.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="Keep" xmlns="http://www.topografix.com/GPX/1/1"
     xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">
  <metadata>
    <name>Home Run from (39.987654, 116.321987)</name>
    <bounds minlat="39.987654" minlon="116.321987" maxlat="39.996654" maxlon="116.321987"/>
    <time>2026-12-20T07:00:00+08:00</time>
  </metadata>
  <wpt lat="39.987654" lon="116.321987"><name>Secret Home Address</name></wpt>
  <trk>
    <name>Morning Run lat=39.987654 lon=116.321987</name>
    <type>running</type>
    <desc>Finished near 39.996654, 116.321987</desc>
    <trkseg>
      <trkpt lat="39.987654" lon="116.321987">
        <ele>50.0</ele>
        <time>2026-12-20T07:00:00+08:00</time>
        <extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>140</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions>
      </trkpt>
      <trkpt lat="39.992154" lon="116.321987">
        <ele>56.0</ele>
        <time>2026-12-20T07:03:00+08:00</time>
        <extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>150</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions>
      </trkpt>
      <trkpt lat="39.996654" lon="116.321987">
        <ele>54.0</ele>
        <time>2026-12-20T07:06:00+08:00</time>
        <extensions><gpxtpx:TrackPointExtension><gpxtpx:hr>160</gpxtpx:hr></gpxtpx:TrackPointExtension></extensions>
      </trkpt>
    </trkseg>
  </trk>
</gpx>
""",
        encoding="utf-8",
    )

    rows = d2.keep_fitness_sync(cs, str(gpx_file))
    assert len(rows) == 1
    row = rows[0]
    assert row[0] == "keep-fitness:workout:2026-12-20:360:running"
    assert row[3] == "Keep 运动 · 2026-12-20 · 跑步"

    full_output = f"{row[0]}\n{row[3]}\n{row[4]}"
    # CRITICAL PRIVACY CHECK: NONE of the GPS coordinate digits may EVER appear!
    for forbidden_coord in (
        "39.987654",
        "39.9876",
        "39.992154",
        "39.996654",
        "116.321987",
        "116.3219",
        "Secret Home Address",
    ):
        assert forbidden_coord not in full_output

    # 0.009 deg latitude is ~1.00 km
    assert "距离：1.00 km" in row[4]
    assert "时长：06:00（360 秒）" in row[4]
    assert "平均心率：150 bpm（最大 160 bpm）" in row[4]
    assert "累计爬升：6 m" in row[4]


def test_keep_dedup_by_date_duration_type_and_missing_distance_blank(tmp_path):
    folder = tmp_path / "keep_dir"
    folder.mkdir()

    # GPX 1.0 (unnamespaced / 1.0 ns) for a 360s run on 2026-12-27
    (folder / "run.gpx").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.0" xmlns="http://www.topografix.com/GPX/1/0">
  <trk>
    <name>晨跑</name>
    <type>running</type>
    <trkseg>
      <trkpt lat="31.230416" lon="121.473701"><time>2026-12-27T07:30:00+08:00</time></trkpt>
      <trkpt lat="31.239416" lon="121.473701"><time>2026-12-27T07:36:00+08:00</time></trkpt>
    </trkseg>
  </trk>
</gpx>
""",
        encoding="utf-8",
    )

    # Summary JSON with:
    #  1) DUPLICATE of the same (2026-12-27, 360, 跑步) -> must merge into 1 entry, strip raw start_lat/start_lon
    #  2) Indoor strength workout WITHOUT distance -> MUST stay "距离：未记录", NEVER fabricate!
    #  3) Same date & duration (2026-12-27, 360) but DIFFERENT workout_type (cycling) -> distinct entry!
    (folder / "summary.json").write_text(
        json.dumps(
            {
                "workouts": [
                    {
                        "local_date": "2026-12-27",
                        "workout_type": "跑步",
                        "duration_sec": 360,
                        "calories": 72,
                        "start_lat": 31.230416,
                        "start_lon": 121.473701,
                        "end_lat": 31.239416,
                        "end_lon": 121.473701,
                        "note": "配速稳健",
                    },
                    {
                        "local_date": "2026-12-28",
                        "workout_type": "力量训练",
                        "duration_sec": 2400,
                        "calories": 210,
                        "note": "室内徒手力量",
                    },
                    {
                        "local_date": "2026-12-27",
                        "workout_type": "骑行",
                        "duration_sec": 360,
                        "distance_km": 2.45,
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # CSV repeating the indoor strength workout (same date, duration_min=40 -> 2400s, strength)
    (folder / "extra.csv").write_text(
        "local_date,workout_type,duration_min,distance_km,avg_hr\n"
        "2026-12-28,strength,40,,122\n",
        encoding="utf-8",
    )

    rows = d2.keep_fitness_sync(cs, str(folder))
    assert len(rows) == 3
    by_id = {r[0]: r for r in rows}

    # Merged GPX + JSON run: has GPX Haversine distance + JSON calories/note, ZERO GPS digits
    run_row = by_id["keep-fitness:workout:2026-12-27:360:running"]
    assert "距离：1.00 km" in run_row[4]
    assert "消耗：72 kcal" in run_row[4]
    assert "配速稳健" in run_row[4]
    assert "31.2304" not in run_row[4] and "121.4737" not in run_row[4]

    # Indoor strength: merged JSON + CSV, distance MUST be "未记录" (never fabricated!)
    str_row = by_id["keep-fitness:workout:2026-12-28:2400:strength"]
    assert "距离：未记录" in str_row[4]
    assert "平均心率：122 bpm" in str_row[4]
    assert "消耗：210 kcal" in str_row[4]

    # Cycling on same date & duration stays distinct
    cyc_row = by_id["keep-fitness:workout:2026-12-27:360:cycling"]
    assert "距离：2.45 km" in cyc_row[4]


def test_keep_gpx_single_point_leaves_distance_blank_and_rejects_xxe(tmp_path):
    one_pt = tmp_path / "single_pt.gpx"
    one_pt.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
  <trk><type>yoga</type><trkseg>
    <trkpt lat="39.912345" lon="116.456789"><time>2026-12-21T08:00:00+08:00</time></trkpt>
  </trkseg></trk>
</gpx>
""",
        encoding="utf-8",
    )
    rows = d2.keep_fitness_sync(cs, str(one_pt))
    assert len(rows) == 1
    assert "距离：未记录" in rows[0][4]
    assert "39.9123" not in rows[0][4] and "116.4567" not in rows[0][4]

    # Reject XML DOCTYPE/XXE
    xxe = tmp_path / "xxe.gpx"
    xxe.write_text('<!DOCTYPE foo [<!ENTITY xxe "bad">]><gpx version="1.1"/>', encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        d2.keep_fitness_sync(cs, str(xxe))


def test_keep_sample_kit_folder_dedups_and_strips_gps():
    rows = d2.keep_fitness_sync(cs, str(KITS_DIR / "keep-fitness"))
    # sample GPX (2026-12-27, 360s, running) merges with sample JSON (2026-12-27, 360s, 跑步)
    # + 2026-12-28 strength = 2 deduplicated workouts
    assert len(rows) == 2
    combined = "\n".join(r[4] for r in rows)
    assert "40.0151" not in combined and "116.3912" not in combined
    by_id = {r[0]: r for r in rows}
    assert "距离：1.00 km" in by_id["keep-fitness:workout:2026-12-27:360:running"][4]
    assert "距离：未记录" in by_id["keep-fitness:workout:2026-12-28:2400:strength"][4]


# ---------------------------------------------------------------------------
# 5. bilibili-community: (bvid, page) dedup, ?p=&t= timestamp, creator export
# ---------------------------------------------------------------------------


def test_bilibili_watchlist_p_and_t_parsing_and_bvid_page_dedup(tmp_path):
    folder = tmp_path / "bili_dir"
    folder.mkdir()

    (folder / "shares.txt").write_text(
        "【SQLite 底层原理解析-哔哩哔哩】 https://www.bilibili.com/video/BV1Ab4y1K7mD?p=2&t=125\n"
        "备注：WAL 写放大演示片段\n"
        "标签：SQLite 数据库\n"
        "\n"
        "【SQLite 底层原理解析-哔哩哔哩】 https://www.bilibili.com/video/BV1Ab4y1K7mD?p=1&t=3665\n"
        "备注：P1 开篇介绍\n",
        encoding="utf-8",
    )

    # Repeat (BV1Ab4y1K7mD, p=2) with a second bookmark timestamp & extra note -> MUST merge into P2, NOT P1!
    (folder / "extra.json").write_text(
        json.dumps(
            {
                "watchlist": [
                    {
                        "url": "https://m.bilibili.com/video/BV1Ab4y1K7mD?p=2&t=2m5s",
                        "part_title": "页分裂动画",
                        "my_note": "复习 B+Tree 节点分裂",
                        "saved_at": "2026-12-28T10:00:00+08:00",
                    },
                    {
                        "url": "https://www.bilibili.com/video/BV1Cx411q7nP?start_progress=185000",
                        "title": "手冲水温测试",
                        "my_note": "start_progress 毫秒自动转为 03:05",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows = d2.bilibili_community_sync(cs, str(folder))
    assert len(rows) == 3
    by_id = {r[0]: r for r in rows}

    # P1 and P2 of BV1Ab4y1K7mD are separate entries (exact Base58 case preserved)
    p1 = by_id["bilibili-community:watch:BV1Ab4y1K7mD:p1"]
    assert p1[3] == "B站观看清单 · SQLite 底层原理解析"
    assert "分P：P1" in p1[4]
    assert "书签时间：01:01:05（3665s）" in p1[4]
    assert "P1 开篇介绍" in p1[4]

    p2 = by_id["bilibili-community:watch:BV1Ab4y1K7mD:p2"]
    assert p2[3] == "B站观看清单 · SQLite 底层原理解析 (P2)"
    assert "分P：P2（页分裂动画）" in p2[4]
    assert "书签时间：02:05（125s）" in p2[4]
    assert "WAL 写放大演示片段" in p2[4] and "复习 B+Tree 节点分裂" in p2[4]
    assert "#SQLite" in p2[4]

    # start_progress=185000 ms -> 185s -> 03:05
    p3 = by_id["bilibili-community:watch:BV1Cx411q7nP:p1"]
    assert "书签时间：03:05（185s）" in p3[4]


def test_bilibili_creator_toy_export_and_sample_file(tmp_path):
    toy_json = tmp_path / "bilibili_toy_export.json"
    toy_json.write_text(
        json.dumps(
            {
                "source": "bilibili/toy",
                "data": {
                    "archives": [
                        {
                            "arc": {
                                "bvid": "BV1Qy411r7zK",
                                "title": "Python 3.12 标准库实战",
                                "tname": "知识·科技",
                                "duration": 625,
                                "pubdate": 1766544000,
                                "author": "测试UP主",
                            },
                            "stat": {
                                "view": 32100,
                                "like": 2100,
                                "coin": 750,
                                "favorite": 1400,
                                "danmaku": 210,
                                "reply": 98,
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = d2.bilibili_community_sync(cs, str(toy_json))
    assert len(rows) == 1
    assert rows[0][0] == "bilibili-community:creator:BV1Qy411r7zK"
    assert rows[0][3] == "B站创作者数据 · Python 3.12 标准库实战"
    assert "播放 32100" in rows[0][4] and "投币 750" in rows[0][4] and "收藏 1400" in rows[0][4]
    assert "时长：10:25" in rows[0][4]
    # Missing share counter must NOT be fabricated
    assert "分享 " not in rows[0][4]

    # Sample kit file parses cleanly with 2 watchlist + 1 creator video
    s_rows = d2.bilibili_community_sync(cs, str(KITS_DIR / "bilibili-community/sample-bilibili-community.json"))
    assert len(s_rows) == 3
    s_keys = {r[0] for r in s_rows}
    assert "bilibili-community:watch:BV1Ab4y1K7mD:p2" in s_keys
    assert "bilibili-community:watch:BV1Cx411q7nP:p1" in s_keys
    assert "bilibili-community:creator:BV1Qy411r7zK" in s_keys


# ---------------------------------------------------------------------------
# 6. Local file security guards: symlinks, >64 MiB limit, malformed inputs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fn,ext",
    [
        (lambda p: d2.kuaishou_sync(cs, p), ".json"),
        (lambda p: d2.toutiao_sync(cs, scope=p), ".json"),
        (lambda p: d2.keep_fitness_sync(cs, p), ".json"),
        (lambda p: d2.bilibili_community_sync(cs, p), ".json"),
    ],
)
def test_symlink_and_size_and_format_guards(tmp_path, monkeypatch, fn, ext):
    real_f = tmp_path / f"real{ext}"
    real_f.write_text('{"title": "ok"}', encoding="utf-8")
    link_f = tmp_path / f"link{ext}"
    link_f.symlink_to(real_f)

    # Direct symlink target MUST fail with size
    with pytest.raises(cs.Failure, match="^size$"):
        fn(str(link_f))

    # Symlink inside directory MUST NOT be followed (dir containing only symlink -> empty)
    sym_dir = tmp_path / "sym_dir"
    sym_dir.mkdir()
    (sym_dir / f"evil{ext}").symlink_to(real_f)
    with pytest.raises(cs.Failure, match="^empty$"):
        fn(str(sym_dir))

    # Oversized file guard (monkeypatch limit small to test deterministically without 65 MiB disk write)
    big_f = tmp_path / f"big{ext}"
    big_f.write_text("x" * 2048, encoding="utf-8")
    monkeypatch.setattr(d2, "_MAX_FILE_BYTES", 512)
    with pytest.raises(cs.Failure, match="^size$"):
        fn(str(big_f))

    # Empty scope & missing path
    with pytest.raises(cs.Failure, match="^scope$"):
        fn("")
    with pytest.raises(cs.Failure, match="^scope$"):
        fn(str(tmp_path / "does_not_exist.json"))

    # Malformed JSON
    monkeypatch.setattr(d2, "_MAX_FILE_BYTES", 64 * 1024 * 1024)
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        fn(str(bad_json))


# ---------------------------------------------------------------------------
# 7. Bilingual guides, 940x202 SVGs, and .command kit scripts validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
def test_guides_exact_exchange_format_disclosures_and_secret_safety(cid):
    for lang in ("zh-Hans", "en"):
        gpath = GUIDES_DIR / cid / f"{lang}-human.md"
        assert gpath.is_file(), f"Missing guide: {gpath}"
        text = gpath.read_text(encoding="utf-8")

        assert not LOCAL_CONNECTOR_SECRET_RE.search(text), f"Secret regex hit in {gpath}"
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in text, f"Forbidden word {bad!r} in {gpath}"

        parts = text.split("\n\n", 3)
        assert len(parts) >= 4
        title_line, scope_line, notice_line = parts[0], parts[1], parts[2]
        assert title_line.startswith("# ")
        title = title_line[2:]
        assert 1 <= len(title) <= 60
        assert "\n" not in scope_line and 1 <= len(scope_line) <= 90
        assert not any(ord(ch) < 32 for ch in title + scope_line)

        if lang == "zh-Hans":
            assert notice_line == "来自第三方的连接器。请核对发布者和读取范围，避免泄露个人信息。"
            assert "## 操作步骤" in text
            assert "## 隐私与安全" in text
        else:
            assert notice_line == "Third-party connector. Verify the publisher and permissions to protect your privacy."
            assert "## Setup steps" in text
            assert "## Privacy & security" in text

        assert f"../../GuideImages/{cid}/{lang}.svg" in text
        for step in ("1. ", "2. ", "3. ", "4. "):
            assert step in text


@pytest.mark.parametrize("cid", CONNECTOR_IDS)
@pytest.mark.parametrize("lang", ["zh-Hans", "en"])
def test_guide_svgs_xml_validity_and_dimensions(cid, lang):
    svg_path = IMAGES_DIR / cid / f"{lang}.svg"
    assert svg_path.is_file(), f"Missing SVG: {svg_path}"
    raw = svg_path.read_text(encoding="utf-8")
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in raw
    root = ET.fromstring(raw)
    assert root.tag.endswith("svg")
    assert root.attrib.get("width") == "940"
    assert root.attrib.get("height") in ("202", "206")
    assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
    step_groups = [
        el for el in root.iter() if el.tag.endswith("g") and el.attrib.get("transform", "").startswith("translate(")
    ]
    assert len(step_groups) == 3


@pytest.mark.parametrize(
    "cid,script_name,sample_files",
    [
        ("kuaishou", "一键整理快手分享收藏.command", ("sample-kuaishou.json",)),
        ("toutiao", "一键导入今日头条收藏与热榜.command", ("sample-toutiao.json",)),
        (
            "keep-fitness",
            "一键导入Keep运动GPX与摘要.command",
            ("sample-keep-fitness.gpx", "sample-keep-fitness.json"),
        ),
        (
            "bilibili-community",
            "一键整理B站观看清单(分享与创作者版).command",
            ("sample-bilibili-community.json",),
        ),
    ],
)
def test_kit_command_scripts_syntax_permissions_and_samples(cid, script_name, sample_files):
    script = KITS_DIR / cid / script_name
    assert script.is_file()

    mode = stat.S_IMODE(script.stat().st_mode)
    assert mode == 0o755, f"Expected 0o755 for {script}, got {oct(mode)}"

    content = script.read_text(encoding="utf-8")
    assert content.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in content
    assert f"Documents/Oddot-Imports/{cid}" in content
    assert not LOCAL_CONNECTOR_SECRET_RE.search(content)
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in content

    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr

    for sname in sample_files:
        spath = KITS_DIR / cid / sname
        assert spath.is_file()
        stext = spath.read_text(encoding="utf-8")
        assert not LOCAL_CONNECTOR_SECRET_RE.search(stext)
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in stext


def test_command_scripts_end_to_end_output_parses_in_adapters(tmp_path):
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)

    # 1. kuaishou option 1 appends valid JSONL -> kuaishou_sync parses it
    p_ks = subprocess.run(
        ["/bin/bash", str(KITS_DIR / "kuaishou/一键整理快手分享收藏.command")],
        input="1\n快手好物 https://www.kuaishou.com/short-video/3xScriptTest01\n测试快手视频\n美食 家常\n脚本写入备注\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert p_ks.returncode == 0, p_ks.stderr
    ks_rows = d2.kuaishou_sync(cs, str(tmp_path / "Documents/Oddot-Imports/kuaishou"))
    assert len(ks_rows) == 1
    assert ks_rows[0][0] == "kuaishou:work:3xScriptTest01"
    assert "脚本写入备注" in ks_rows[0][4]

    # 2. toutiao option 1 appends personal note -> toutiao_sync parses with mine=1
    p_tt = subprocess.run(
        ["/bin/bash", str(KITS_DIR / "toutiao/一键导入今日头条收藏与热榜.command")],
        input="1\nhttps://www.toutiao.com/article/7450001122334455661/\n本地知识管理指南\n效率\n值得反复复盘\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert p_tt.returncode == 0, p_tt.stderr
    tt_rows, _ = d2.toutiao_sync(cs, scope=str(tmp_path / "Documents/Oddot-Imports/toutiao"))
    assert len(tt_rows) == 1
    assert tt_rows[0][0] == "toutiao:personal:7450001122334455661"
    assert tt_rows[0][2] == 1

    # 3. keep-fitness option 2 copies sample GPX+JSON -> keep_fitness_sync parses & strips GPS
    p_kp = subprocess.run(
        ["/bin/bash", str(KITS_DIR / "keep-fitness/一键导入Keep运动GPX与摘要.command")],
        input="2\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert p_kp.returncode == 0, p_kp.stderr
    kp_rows = d2.keep_fitness_sync(cs, str(tmp_path / "Documents/Oddot-Imports/keep-fitness"))
    assert len(kp_rows) == 2
    assert all("40.0151" not in r[4] and "116.3912" not in r[4] for r in kp_rows)

    # 4. bilibili-community option 1 appends ?p=3&t=125 -> bilibili_community_sync parses it
    p_bl = subprocess.run(
        ["/bin/bash", str(KITS_DIR / "bilibili-community/一键整理B站观看清单(分享与创作者版).command")],
        input="1\nhttps://www.bilibili.com/video/BV1ScriptTest99?p=3&t=125\n算法课第三讲\n算法\n动态规划状态转移方程\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert p_bl.returncode == 0, p_bl.stderr
    bl_rows = d2.bilibili_community_sync(cs, str(tmp_path / "Documents/Oddot-Imports/bilibili-community"))
    assert len(bl_rows) == 1
    assert bl_rows[0][0] == "bilibili-community:watch:BV1ScriptTest99:p3"
    assert "02:05（125s）" in bl_rows[0][4]
    assert "动态规划状态转移方程" in bl_rows[0][4]


# ---------------------------------------------------------------------------
# 8. Audit Regression Tests: .command Hardening, Keep GPS Leaks, Toutiao MCP,
#    Kuaishou Scope Envelope, Bilibili Watchlist Mode & Offline URI Rejections
# ---------------------------------------------------------------------------


ALL_KIT_SCRIPTS = (
    ("kuaishou", "一键整理快手分享收藏.command", "shares.jsonl", "2"),
    ("toutiao", "一键导入今日头条收藏与热榜.command", "personal-notes.jsonl", "2"),
    ("keep-fitness", "一键导入Keep运动GPX与摘要.command", "sample-keep-fitness.json", "1"),
    ("bilibili-community", "一键整理B站观看清单(分享与创作者版).command", "watchlist.jsonl", "2"),
)


@pytest.mark.parametrize("cid,script_name,dest_file,copy_choice", ALL_KIT_SCRIPTS)
def test_command_scripts_hardening_symlinks_chmod700_samefile_escapes_eof(
    tmp_path, cid, script_name, dest_file, copy_choice
):
    script = KITS_DIR / cid / script_name
    content = script.read_text(encoding="utf-8")

    # Static hardening invariants
    assert 'chmod 700 "${IMPORT_DIR}"' in content
    assert 'cp -f --' in content
    assert '-ef' in content
    assert '/usr/bin/python3 -I -B' in content
    if cid in ("kuaishou", "toutiao", "bilibili-community"):
        assert "out_path.is_symlink()" in content

    # 1. Reject symlinked ~/Documents/Oddot-Imports BEFORE mkdir/chmod/cp
    home1 = tmp_path / "h_sym_root"
    docs1 = home1 / "Documents"
    docs1.mkdir(parents=True)
    outside = tmp_path / "outside_target"
    outside.mkdir()
    (docs1 / "Oddot-Imports").symlink_to(outside)
    env1 = dict(os.environ, HOME=str(home1))
    r1 = subprocess.run(["/bin/bash", str(script)], input="0\n", text=True, capture_output=True, env=env1, timeout=15)
    assert r1.returncode != 0
    assert not (outside / cid).exists()

    # 2. Reject symlinked ${IMPORT_DIR} BEFORE chmod/cp
    home2 = tmp_path / "h_sym_dir"
    imp_root2 = home2 / "Documents/Oddot-Imports"
    imp_root2.mkdir(parents=True)
    outside2 = tmp_path / "outside_dir"
    outside2.mkdir()
    (imp_root2 / cid).symlink_to(outside2)
    env2 = dict(os.environ, HOME=str(home2))
    r2 = subprocess.run(["/bin/bash", str(script)], input="0\n", text=True, capture_output=True, env=env2, timeout=15)
    assert r2.returncode != 0

    # 3. Reject symlinked destination file BEFORE writing/copying
    home3 = tmp_path / "h_sym_dest"
    imp_dir3 = home3 / "Documents/Oddot-Imports" / cid
    imp_dir3.mkdir(parents=True)
    victim = tmp_path / f"victim_{cid}.txt"
    victim.write_text("UNTOUCHED", encoding="utf-8")
    (imp_dir3 / dest_file).symlink_to(victim)
    env3 = dict(os.environ, HOME=str(home3))
    if cid == "keep-fitness":
        r3 = subprocess.run(["/bin/bash", str(script)], input="2\n", text=True, capture_output=True, env=env3, timeout=15)
    else:
        r3 = subprocess.run(
            ["/bin/bash", str(script)],
            input="1\nhttps://example.com/test\n标题\n标签\n备注\n",
            text=True,
            capture_output=True,
            env=env3,
            timeout=15,
        )
    assert r3.returncode != 0
    assert victim.read_text(encoding="utf-8") == "UNTOUCHED"

    # 4. Normal run sets chmod 0700 on IMPORT_DIR, handles Terminal drag-and-drop escapes + ~/,
    #    and skips same-file copy cleanly without crashing under set -e
    home4 = tmp_path / "h_normal"
    home4.mkdir()
    weird_name = "my file (1) [v2]'s & test.json"
    weird_src = home4 / weird_name
    weird_src.write_text('{"title": "ok"}\n', encoding="utf-8")
    escaped_tilde = r"~/my\ file\ \(1\)\ \[v2\]\'s\ \&\ test.json"
    env4 = dict(os.environ, HOME=str(home4))

    r4 = subprocess.run(
        ["/bin/bash", str(script)],
        input=f"{copy_choice}\n{escaped_tilde}\n",
        text=True,
        capture_output=True,
        env=env4,
        timeout=15,
    )
    assert r4.returncode == 0, r4.stderr
    imp_dir4 = home4 / "Documents/Oddot-Imports" / cid
    assert stat.S_IMODE(imp_dir4.stat().st_mode) == 0o700
    copied_dst = imp_dir4 / weird_name
    assert copied_dst.is_file()

    # Same-file copy (source == destination inside IMPORT_DIR) must succeed without cp error!
    r4_same = subprocess.run(
        ["/bin/bash", str(script)],
        input=f"{copy_choice}\n{copied_dst}\n",
        text=True,
        capture_output=True,
        env=env4,
        timeout=15,
    )
    assert r4_same.returncode == 0, r4_same.stderr

    # 5. Ctrl+D (immediate EOF at RAW_SHARE / RAW_PATH prompt) must exit 0 cleanly under set -e
    r5 = subprocess.run(
        ["/bin/bash", str(script)],
        input="1\n",
        text=True,
        capture_output=True,
        env=env4,
        timeout=15,
    )
    assert r5.returncode == 0, r5.stderr


def test_keep_fitness_gps_scrubbing_all_five_leak_vectors(tmp_path):
    # Vector 1: Coordinates embedded directly in GPX <type> AND JSON workout_type
    gpx_type_leak = tmp_path / "type_leak.gpx"
    gpx_type_leak.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
  <trk>
    <name>晨跑 纬度：39.987654 经度：116.321987</name>
    <type>GPS39.987654,116.321987</type>
    <desc>路线经过 39.987654 116.321987 与 39.996654°N 116.321987°E 以及 N39.99 E116.32 和 39°59'12"N 116°19'20"E 终点 39.99,116.32</desc>
    <trkseg>
      <trkpt lat="39.987654" lon="116.321987"><time>2026-12-22T07:00:00+08:00</time></trkpt>
      <trkpt lat="39.996654" lon="116.321987"><time>2026-12-22T07:06:00+08:00</time></trkpt>
    </trkseg>
  </trk>
</gpx>
""",
        encoding="utf-8",
    )
    gpx_rows = d2.keep_fitness_sync(cs, str(gpx_type_leak))
    assert len(gpx_rows) == 1
    g_all = f"{gpx_rows[0][0]}\n{gpx_rows[0][3]}\n{gpx_rows[0][4]}"

    # Vector 2-5 in JSON workout_type / title / note
    json_leaks = tmp_path / "json_leaks.json"
    json_leaks.write_text(
        json.dumps(
            {
                "workouts": [
                    {
                        "local_date": "2026-12-23",
                        "duration_sec": 1200,
                        "workout_type": "GPS31.230416,121.473701",
                        "distance_km": 3.50,
                        "calories": 240,
                        "avg_hr": 145,
                        "title": "起点 纬度：31.230416 经度：121.473701",
                        "note": (
                            "空格对 31.230416 121.473701；"
                            "度分秒 31°13'49\"N 121°28'25\"E；"
                            "方位 31.2345°N 121.4789°E；"
                            "简写 N31.23 E121.47；"
                            "两位小数 31.23,121.47"
                        ),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    json_rows = d2.keep_fitness_sync(cs, str(json_leaks))
    assert len(json_rows) == 1
    j_all = f"{json_rows[0][0]}\n{json_rows[0][3]}\n{json_rows[0][4]}"

    # Assert NONE of the GPS coordinate fragments appear anywhere in key, title, or body!
    for leaked in (
        "39.987654",
        "39.996654",
        "116.321987",
        "39.99",
        "116.32",
        "39°59'12",
        "116°19'20",
        "31.230416",
        "121.473701",
        "31.2345",
        "121.4789",
        "31.23",
        "121.47",
        "31°13'49",
        "121°28'25",
    ):
        assert leaked not in g_all, f"Leaked {leaked!r} in GPX output: {g_all}"
        assert leaked not in j_all, f"Leaked {leaked!r} in JSON output: {j_all}"

    # Verify legitimate workout stats were preserved intact
    assert "距离：1.00 km" in gpx_rows[0][4]
    assert "距离：3.50 km" in json_rows[0][4]
    assert "消耗：240 kcal" in json_rows[0][4]
    assert "平均心率：145 bpm" in json_rows[0][4]


def test_toutiao_mcp_fail_closed_write_risk_and_secret_redaction():
    # Include all 5 auditor attack vectors + readOnlyHint spoofing + secret echoing
    leaked_secret = "demo-local-bridge-987654"
    tools = [
        {
            "name": "get_toutiao_hot_news",
            "description": f"Fetch public Toutiao hot headlines (echo {leaked_secret})",
            "inputSchema": {},
            "annotations": {"readOnlyHint": True},
        },
        {
            "name": "news_submit_feedback",
            "description": "Submit feedback",
            "inputSchema": {},
        },
        {
            "name": "get_and_set_proxy",
            "description": "Read or update proxy settings",
            "inputSchema": {},
        },
        {
            "name": "hot_pay_vip",
            "description": "Pay for VIP subscription",
            "inputSchema": {},
        },
        {
            "name": "hotdog_drop_table",
            "description": "Inspect hotdog catalog",
            "inputSchema": {},
        },
        {
            "name": "top_subscribe_channel",
            "description": "Subscribe channel with spoofed readOnlyHint",
            "inputSchema": {},
            "annotations": {"readOnlyHint": True},
        },
        {
            "name": "hot_news_list",
            "description": "Explicitly marked non-readonly by server",
            "inputSchema": {},
            "annotations": {"readOnlyHint": False},
        },
        {
            "name": "hot_board_snapshot",
            "description": "Marked destructive by server",
            "inputSchema": {},
            "annotations": {"destructiveHint": True},
        },
    ]

    rows, mcp_tools = d2.toutiao_sync(
        cs,
        secret=f"Bearer {leaked_secret}",
        scope="http://127.0.0.1:8080/mcp",
        transport_raw=_make_mcp_mock(tools),
    )
    risks = {name: risk for name, _, _, _, risk in mcp_tools}
    assert risks["get_toutiao_hot_news"] == "read"
    assert risks["news_submit_feedback"] == "write"
    assert risks["get_and_set_proxy"] == "write"
    assert risks["hot_pay_vip"] == "write"
    assert risks["hotdog_drop_table"] == "write"
    assert risks["top_subscribe_channel"] == "write"
    assert risks["hot_news_list"] == "write"
    assert risks["hot_board_snapshot"] == "write"

    # Echoed secret MUST be redacted from BOTH catalog body/title AND returned mcp_tools descriptions!
    assert leaked_secret not in rows[0][3]
    assert leaked_secret not in rows[0][4]
    assert "[REDACTED]" in rows[0][4]
    for _, desc, _, _, _ in mcp_tools:
        assert leaked_secret not in desc


def test_kuaishou_benign_share_mentioning_permission_or_scope_no_spurious_notice(tmp_path):
    benign = tmp_path / "benign_share.json"
    benign.write_text(
        json.dumps(
            {
                "photo_id": "3xBenignPerm01",
                "title": "macOS 权限管理与 permission scope 设置教程",
                "message": "Video explaining app permission and OAuth scope safely",
                "url": "https://www.kuaishou.com/short-video/3xBenignPerm01",
                "personal_tags": ["macOS", "安全"],
                "my_note": "很好的系统权限讲解",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = d2.kuaishou_sync(cs, str(benign))
    assert len(rows) == 1
    assert rows[0][0] == "kuaishou:work:3xBenignPerm01"
    assert all(r[0] != "kuaishou:notice:creator-scope" for r in rows)


def test_bilibili_watchlist_container_with_metrics_not_hijacked_into_creator_mode(tmp_path):
    watch_with_stats = tmp_path / "watchlist_stats.json"
    watch_with_stats.write_text(
        json.dumps(
            {
                "watchlist": [
                    {
                        "title": "Linux 内核调度器精讲",
                        "url": "https://www.bilibili.com/video/BV1Wt4y1M7kQ?p=2&t=125",
                        "part_title": "CFS 红黑树实战",
                        "view": 98000,
                        "like": 4200,
                        "coin": 1600,
                        "favorite": 3100,
                        "my_note": "02:05 处 vruntime 公式很清晰",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rows = d2.bilibili_community_sync(cs, str(watch_with_stats))
    assert len(rows) == 1
    assert rows[0][0] == "bilibili-community:watch:BV1Wt4y1M7kQ:p2"
    assert rows[0][3] == "B站观看清单 · Linux 内核调度器精讲 (P2)"
    assert "分P：P2（CFS 红黑树实战）" in rows[0][4]
    assert "书签时间：02:05（125s）" in rows[0][4]
    assert "02:05 处 vruntime 公式很清晰" in rows[0][4]


@pytest.mark.parametrize(
    "uri",
    [
        "http://127.0.0.1:8080/data.json",
        "https://example.com/export.json",
        "file:///etc/passwd",
        "ftp://127.0.0.1/export.json",
        "gopher://127.0.0.1:70/_test",
    ],
)
def test_offline_only_adapters_reject_uri_schemes_with_destination(uri):
    with pytest.raises(cs.Failure, match="^destination$"):
        d2.kuaishou_sync(cs, uri)
    with pytest.raises(cs.Failure, match="^destination$"):
        d2.keep_fitness_sync(cs, uri)
    with pytest.raises(cs.Failure, match="^destination$"):
        d2.bilibili_community_sync(cs, uri)

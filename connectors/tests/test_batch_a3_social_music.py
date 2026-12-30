"""Comprehensive offline unit tests for Batch A3 connectors (weibo, qq-music, qq-music-community)."""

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
BATCH_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_a3_social_music.py"
GUIDES_ROOT = ROOT / "macOS/Resources/SourceGuides"
IMAGES_ROOT = ROOT / "macOS/Resources/GuideImages"
KITS_ROOT = ROOT / "macOS/Tools/Exchange/kits"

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
    r"(?i)-----BEGIN .*PRIVATE KEY|\b(?:gh[pousr]_|sk-|ntn_|ya29\.)[a-z0-9_\-]{12,}|"
    r'(?:password|token|api[_-]?key)\s*[:=]\s*["\']?[A-Za-z0-9_\-]{10,}'
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_module("batch_a3_cs", CS_PATH)
a3 = _load_module("batch_a3_social_music", BATCH_PATH)


# ---------------------------------------------------------------------------
# 1. Isolated stdlib import & catalog specification checks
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
                f"import sys; sys.path.insert(0, {str(BATCH_PATH.parent)!r}); "
                "import batch_a3_social_music as m; "
                "assert m.EXTRA_HOSTS == {'api.weibo.com', 'open.weibo.com', 'a.y.qq.com', 'y.qq.com', 'u.y.qq.com', 'i.y.qq.com'}; "
                "assert m.CLOUD_SERVICES == ('weibo', 'qq-music'); "
                "assert m.ALL_NEW_SERVICES == ('weibo', 'qq-music', 'qq-music-community'); "
                "assert len(m.ADAPTER_SPECS) == 3; "
                "print('BATCH_A3_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_A3_STDLIB_OK" in proc.stdout


def test_adapter_specs_schema_lengths_and_no_forbidden_words():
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
    for spec in a3.ADAPTER_SPECS:
        assert set(spec.keys()) == required_keys
        ids.append(spec["id"])
        assert 1 <= len(spec["zh"]) <= 40
        assert 1 <= len(spec["en"]) <= 40
        assert 1 <= len(spec["scope_zh"]) <= 75
        assert 1 <= len(spec["scope_en"]) <= 75
        assert spec["portal_url"].startswith("https://")
        assert isinstance(spec["kit_files"], list) and len(spec["kit_files"]) == 2
        for fname in spec["kit_files"]:
            assert (KITS_ROOT / spec["id"] / fname).exists(), f"Missing kit file: {spec['id']}/{fname}"
        blob = json.dumps(spec, ensure_ascii=False)
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in blob, f"Forbidden word {bad!r} found in ADAPTER_SPECS[{spec['id']}]"
    assert tuple(ids) == a3.ALL_NEW_SERVICES


# ---------------------------------------------------------------------------
# 2. Weibo adapter tests (Mode 1 local CLI export & Mode 2 Official OpenAPI)
# ---------------------------------------------------------------------------


def test_weibo_mode1_sample_and_jsonl_dedup_and_url_sanitization(tmp_path):
    sample_path = KITS_ROOT / "weibo" / "sample-weibo.json"
    rows, tools = a3.weibo_sync(cs, "", str(sample_path))
    assert len(rows) == 4  # 1 summary + 3 posts
    assert len(tools) == 1
    assert tools[0][0] == "search_weibo"
    assert tools[0][4] == "read"

    by_id = {r[0]: r for r in rows}
    assert "weibo:summary" in by_id
    p1 = by_id["weibo:post:5116234567890123"]
    assert "@林间笔记君" in p1[3]
    assert "转发 18 · 评论 12 · 赞 96" in p1[4]
    assert "https://weibo.com/10086001/P8xAbCdEf" in p1[4]
    p2 = by_id["weibo:post:5116234567890456"]
    assert "原博(@年度阅读计划)" in p2[4]

    # JSONL + duplicate mid + sensitive token query stripping + GB18030
    wb_dir = tmp_path / "weibo_dir"
    wb_dir.mkdir()
    lines = [
        json.dumps(
            {
                "mid": "51190001",
                "created_at": "Tue Dec 29 10:15:30 +0800 2026",
                "text": "第一条微博<br/>测试HTML清洗",
                "user": {"screen_name": "测试博主"},
                "reposts_count": 2,
                "comments_count": 3,
                "attitudes_count": 10,
                "url": "https://weibo.com/123/abc?access_token=SUPERSECRET999&from=feed",
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {
                "mid": "51190001",
                "created_at": "Tue Dec 29 10:15:30 +0800 2026",
                "text": "第一条微博完整长正文版本，信息更丰富",
                "user": {"screen_name": "测试博主"},
                "reposts_count": 2,
                "comments_count": 3,
                "attitudes_count": 10,
            },
            ensure_ascii=False,
        ),
    ]
    (wb_dir / "export.jsonl").write_bytes("\n".join(lines).encode("gb18030"))
    dir_rows, dir_tools = a3.weibo_sync(cs, "", str(wb_dir))
    assert len(dir_rows) == 2  # summary + 1 deduplicated post
    assert len(dir_tools) == 1 and dir_tools[0][4] == "read"
    post_body = dir_rows[1][4]
    assert "完整长正文版本" in post_body
    assert "SUPERSECRET999" not in post_body
    assert "去重跳过 1 条" in dir_rows[0][4]


def test_weibo_mode1_default_oddot_imports_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    default_dir = tmp_path / "Documents/Oddot-Imports/weibo"
    default_dir.mkdir(parents=True)
    (default_dir / "latest.json").write_text(
        (KITS_ROOT / "weibo/sample-weibo.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    rows, tools = a3.weibo_sync(cs, "", "")
    assert len(rows) == 4
    assert tools[0][0] == "search_weibo" and tools[0][4] == "read"


def test_weibo_mode2_openapi_timeline_hot_search_and_rate_hints():
    captured = []
    fake_secret = "wb_oauth_secret_value_xyz123"

    def mock_weibo(uri, headers, body=None, method=None):
        captured.append((uri, dict(headers)))
        assert headers.get("Authorization") == f"OAuth2 {fake_secret}"
        assert fake_secret not in uri
        if "home_timeline.json" in uri:
            payload = {
                "statuses": [
                    {
                        "idstr": "5118880001",
                        "created_at": "Tue Dec 29 12:00:00 +0800 2026",
                        "text": "官方 OpenAPI 时间线测试动态",
                        "user": {"idstr": "8801", "screen_name": "科技观察"},
                        "reposts_count": 7,
                        "comments_count": 4,
                        "attitudes_count": 29,
                    }
                ],
                "total_number": 1,
            }
            return (
                200,
                {
                    "Content-Type": "application/json",
                    "X-RateLimit-Remaining": "142",
                    "X-RateLimit-Limit": "150",
                    "X-Weibo-Credit-Remaining": "980",
                },
                gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8")),
            )
        if "search/hot.json" in uri:
            payload = {
                "data": {
                    "realtime": [
                        {"word": "本地AI助手", "rank": 1, "raw_hot": 1280000, "category": "科技"}
                    ]
                }
            }
            return 200, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if "search/topics.json" in uri:
            payload = {
                "statuses": [
                    {
                        "mid": "5118889999",
                        "created_at": "2026-12-29T13:00:00+08:00",
                        "text": "搜索命中的微博内容",
                        "user": {"screen_name": "检索结果作者"},
                        "reposts_count": 1,
                        "comments_count": 2,
                        "attitudes_count": 5,
                    }
                ],
                "credits_remaining": 450,
            }
            return 200, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")
        raise AssertionError(f"Unexpected URI: {uri}")

    # Home timeline
    rows, tools = a3.weibo_sync(cs, fake_secret, "", transport_raw=mock_weibo)
    assert len(rows) == 2
    assert "剩余请求 142/150" in rows[0][4]
    assert "剩余额度 980" in rows[0][4]
    assert all(fake_secret not in (r[0] + r[3] + r[4]) for r in rows)
    # Strictly read-only: NO post/repost/comment/like tools
    assert [t[0] for t in tools] == ["search_weibo"]
    assert all(t[4] == "read" for t in tools)
    assert not any(
        w in t[0].lower() for t in tools for w in ("post", "publish", "repost", "comment", "like", "delete", "write")
    )

    # Hot search
    hot_rows, _ = a3.weibo_sync(cs, fake_secret, "hot", transport_raw=mock_weibo)
    assert len(hot_rows) == 2
    assert "微博热搜 · 本地AI助手" == hot_rows[1][3]

    # Search helper
    res = a3.weibo_search(cs, fake_secret, "本地AI", transport_raw=mock_weibo)
    assert res["ok"] is True
    assert res["read_only"] is True
    assert res["count"] == 1
    assert res["rate_limit"]["credit_remaining"] == "450"
    assert res["items"][0]["id"] == "5118889999"
    assert fake_secret not in json.dumps(res, ensure_ascii=False)


def test_weibo_error_and_verification_handling():
    def mock_err(status, payload):
        def _fn(uri, headers, body=None, method=None):
            return status, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return _fn

    with pytest.raises(cs.Failure, match="^auth$"):
        a3.weibo_sync(cs, "valid_token_123", "", transport_raw=mock_err(401, {}))
    with pytest.raises(cs.Failure, match="^auth$"):
        a3.weibo_sync(cs, "valid_token_123", "", transport_raw=mock_err(200, {"error_code": 21327, "error": "expired_token"}))
    with pytest.raises(cs.Failure, match="^rate$"):
        a3.weibo_sync(cs, "valid_token_123", "", transport_raw=mock_err(200, {"error_code": 10023, "error": "user requests out of rate limit"}))
    with pytest.raises(cs.Failure, match="^verification$"):
        a3.weibo_sync(cs, "valid_token_123", "", transport_raw=mock_err(200, {"error_code": 21335, "error": "captcha verification required"}))
    with pytest.raises(cs.Failure, match="^format$"):
        a3.weibo_search(cs, "valid_token_123", "   ", transport_raw=mock_err(200, {}))


# ---------------------------------------------------------------------------
# 3. QQ Music Official Edition tests (Mode 1 Gateway & Mode 2 Local Skills Export)
# ---------------------------------------------------------------------------


def test_qq_music_official_gateway_strict_separation_and_no_fake_play_logs():
    api_key = "qqm_official_secret_987654"
    calls = []

    def mock_qq(uri, headers, body=None, method=None):
        assert uri.startswith("https://a.y.qq.com/")
        assert headers.get("Authorization") == f"Bearer {api_key}"
        req = json.loads(body.decode("utf-8"))
        calls.append((uri, req))
        if uri.endswith("/me/report"):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "ret": 0,
                        "data": {
                            "daily": {"total_minutes": 35, "song_count": 10, "top_artists": ["周杰伦"]},
                            "weekly": {"total_minutes": 280, "song_count": 82, "top_genres": ["华语流行", "爵士"]},
                            "monthly": {"total_seconds": 72000, "song_count": 320, "peak_hour": "22:00-23:00"},
                        },
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        if uri.endswith("/discover/daily-mix"):
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "ret": 0,
                        "data": {
                            "items": [
                                {
                                    "songmid": "0039MnYb0qxYhV",
                                    "title": "晴天",
                                    "singers": [{"name": "周杰伦"}],
                                    "album": {"name": "叶惠美"},
                                    "reason": "猜你喜欢",
                                }
                            ]
                        },
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        if uri.endswith("/charts"):
            return 200, {"Content-Type": "application/json"}, json.dumps({"ret": 0, "data": {"items": []}}).encode("utf-8")
        if uri.endswith("/playlist/detail"):
            pid = (req.get("params") or {}).get("playlist_id") or req.get("playlist_id")
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "ret": 0,
                        "data": {
                            "playlist_id": pid,
                            "title": "专注工作歌单",
                            "creator": {"nickname": "歌单作者"},
                            "song_count": 1,
                            "songs": [
                                {
                                    "songmid": "001Qu4I30eVFYb",
                                    "title": "Merry Christmas Mr. Lawrence",
                                    "singers": [{"name": "坂本龙一"}],
                                    "duration": 274,
                                }
                            ],
                        },
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        raise AssertionError(f"Unexpected uri: {uri}")

    rows = a3.qq_music_sync(
        cs,
        api_key,
        "version=1.2.0, 8812345678, https://y.qq.com/n/ryqq/playlist/8899001122",
        transport_raw=mock_qq,
    )
    assert any((c[1].get("comm") or {}).get("skill_version") == "1.2.0" for c in calls)
    by_id = {r[0]: r for r in rows}

    # Verify strict 3-way separation + zero fabricated play logs
    assert "qq-music:stats:daily" in by_id
    assert "qq-music:stats:weekly" in by_id
    assert "qq-music:stats:monthly" in by_id
    assert "qq-music:recommend:0039MnYb0qxYhV" in by_id
    assert "qq-music:playlist:8812345678" in by_id
    assert "qq-music:playlist:8899001122" in by_id
    assert not any("playlog" in k or "play_log" in k or "history" in k for k in by_id)

    # Stats are mine=1 and explicitly state aggregated only
    assert by_id["qq-music:stats:monthly"][2] == 1
    assert "1200.0 分钟" in by_id["qq-music:stats:monthly"][4]
    assert "不含逐首精确播放流水" in by_id["qq-music:stats:monthly"][4]

    # Recommendations are mine=0 and explicitly state NOT play history
    assert by_id["qq-music:recommend:0039MnYb0qxYhV"][2] == 0
    assert "并非你的已播放记录" in by_id["qq-music:recommend:0039MnYb0qxYhV"][4]

    # Playlist metadata explicitly states metadata only
    assert "仅歌单曲目清单，不含逐首播放流水" in by_id["qq-music:playlist:8812345678"][4]
    assert "04:34" in by_id["qq-music:playlist:8812345678"][4]

    # Secret never appears in any row
    assert all(api_key not in (r[0] + r[3] + r[4]) for r in rows)


def test_qq_music_official_local_export_and_errors(tmp_path):
    sample_path = KITS_ROOT / "qq-music" / "sample-qq-music.json"
    rows = a3.qq_music_sync(cs, "", str(sample_path))
    ids = {r[0] for r in rows}
    assert "qq-music:summary" in ids
    assert "qq-music:stats:daily" in ids
    assert "qq-music:stats:weekly" in ids
    assert "qq-music:stats:monthly" in ids
    assert "qq-music:recommend:0039MnYb0qxYhV" in ids
    assert "qq-music:playlist:8812345678" in ids

    # JSONL local skills export with untrusted extra field "play_logs" must NOT generate fake play logs
    jl = tmp_path / "skills.jsonl"
    jl.write_text(
        "\n".join(
            [
                json.dumps({"type": "stats", "period": "weekly", "total_minutes": 90, "song_count": 25}),
                json.dumps({"type": "recommend", "songmid": "mid_rec1", "title": "夜曲", "singers": ["周杰伦"]}),
                json.dumps({"type": "play_log", "songmid": "fake1", "title": "不应伪造"}),
            ]
        ),
        encoding="utf-8",
    )
    jl_rows = a3.qq_music_sync(cs, "", str(jl))
    jl_ids = {r[0] for r in jl_rows}
    assert "qq-music:stats:weekly" in jl_ids
    assert "qq-music:recommend:mid_rec1" in jl_ids
    assert not any("fake1" in k for k in jl_ids)

    # Error mappings & SSRF guard on playlist URL in scope
    def mock_status(code, body_obj):
        def _fn(uri, headers, body=None, method=None):
            return code, {"Content-Type": "application/json"}, json.dumps(body_obj).encode("utf-8")
        return _fn

    with pytest.raises(cs.Failure, match="^destination$"):
        a3.qq_music_sync(cs, "valid_key_123456", "https://evil.example.com/playlist/8812345678", transport_raw=mock_status(200, {}))
    with pytest.raises(cs.Failure, match="^qq_music_upgrade$"):
        a3.qq_music_sync(cs, "valid_key_123456", "", transport_raw=mock_status(499, {}))
    with pytest.raises(cs.Failure, match="^auth$"):
        a3.qq_music_sync(cs, "valid_key_123456", "", transport_raw=mock_status(200, {"errcode": -2012}))
    with pytest.raises(cs.Failure, match="^rate$"):
        a3.qq_music_sync(cs, "valid_key_123456", "", transport_raw=mock_status(429, {}))
    with pytest.raises(cs.Failure, match="^verification$"):
        a3.qq_music_sync(cs, "valid_key_123456", "", transport_raw=mock_status(200, {"errcode": 5001, "errmsg": "安全验证拦截"}))


# ---------------------------------------------------------------------------
# 4. QQ Music Community Edition tests (JSON, CSV, M3U8, Dedup, Disclaimer)
# ---------------------------------------------------------------------------


def test_qq_music_community_json_dedup_cross_playlist_and_disclaimer(tmp_path):
    sample_path = KITS_ROOT / "qq-music-community" / "sample-qq-music-community.json"
    rows = a3.qq_music_community_sync(cs, str(sample_path))
    # 1 summary + 4 entries (Sakamoto track appears in 2 distinct playlists -> both preserved!)
    assert len(rows) == 5
    summary = rows[0]
    assert summary[0] == "qq-music-community:summary"
    assert "第三方社区版" in summary[4]
    assert "jinhuang712/qq-music-cli" in summary[4]
    assert "非官方 Web API" in summary[4]
    assert "唯一曲目数：4 首" in summary[4]

    # Duplicate inside SAME playlist MUST be deduplicated; across DIFFERENT playlists kept
    dup_file = tmp_path / "dup.json"
    dup_file.write_text(
        json.dumps(
            {
                "playlists": [
                    {
                        "id": "pl_A",
                        "name": "最爱",
                        "songs": [
                            {"mid": "mid001", "name": "晴天", "singer": [{"name": "周杰伦"}], "album": {"name": "叶惠美"}, "interval": 269},
                            {"mid": "mid001", "name": "晴天", "singer": [{"name": "周杰伦"}], "album": {"name": "叶惠美"}, "interval": 269},
                        ],
                    },
                    {
                        "id": "pl_B",
                        "name": "跑步",
                        "songs": [
                            {"mid": "mid001", "name": "晴天", "singer": [{"name": "周杰伦"}], "album": {"name": "叶惠美"}, "interval": 269},
                        ],
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    dup_rows = a3.qq_music_community_sync(cs, str(dup_file))
    assert len(dup_rows) == 3  # 1 summary + pl_A:mid001 + pl_B:mid001
    assert "去重跳过 1 首" in dup_rows[0][4]
    keys = {r[0] for r in dup_rows}
    assert "qq-music-community:track:pl_A:mid001" in keys
    assert "qq-music-community:track:pl_B:mid001" in keys


def test_qq_music_community_csv_gb18030_and_m3u8_import(tmp_path):
    mix_dir = tmp_path / "community_mix"
    mix_dir.mkdir()

    # 1) GB18030 CSV export
    csv_text = (
        "歌曲ID,歌名,歌手,专辑,歌单ID,歌单名称,时长,导入时间\n"
        "mid_csv_1,稻香,周杰伦,魔杰座,7701,华语经典,03:43,2026-12-28T10:00:00+08:00\n"
        "mid_csv_1,稻香,周杰伦,魔杰座,7701,华语经典,03:43,2026-12-28T10:00:00+08:00\n"
    )
    (mix_dir / "favorites.csv").write_bytes(csv_text.encode("gb18030"))

    # 2) M3U8 export (offline only — URLs never fetched)
    m3u8_text = (
        "#EXTM3U\n"
        "#PLAYLIST:深夜书房\n"
        "#EXT-QQ-PLAYLIST-ID:7702\n"
        "#EXTALB:BTTB\n"
        "#EXTINF:274,坂本龙一 - Merry Christmas Mr. Lawrence\n"
        "https://y.qq.com/n/ryqq/songDetail/001Qu4I30eVFYb\n"
        "#EXTINF:225,久石让 - Summer\n"
        "/Users/demo/Music/summer.flac\n"
    )
    (mix_dir / "study.m3u8").write_text(m3u8_text, encoding="utf-8-sig")

    rows = a3.qq_music_community_sync(cs, str(mix_dir))
    assert len(rows) == 4  # 1 summary + 1 deduped CSV track + 2 M3U8 tracks
    by_id = {r[0]: r for r in rows}
    assert "去重跳过 1 首" in by_id["qq-music-community:summary"][4]
    csv_row = by_id["qq-music-community:track:7701:mid_csv_1"]
    assert "稻香" in csv_row[3] and "周杰伦" in csv_row[3]
    assert "专辑：魔杰座" in csv_row[4] and "时长：03:43" in csv_row[4]
    m3u_row = by_id["qq-music-community:track:7702:001Qu4I30eVFYb"]
    assert "Merry Christmas Mr. Lawrence" in m3u_row[3]
    assert "专辑：BTTB" in m3u_row[4] and "时长：04:34" in m3u_row[4]
    assert "歌单：深夜书房（ID: 7702）" in m3u_row[4]


# ---------------------------------------------------------------------------
# 5. Security guards: host allowlist, redirects, HTTP size cap, symlinks, file size
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "uri,allowed",
    [
        ("http://api.weibo.com/2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://api.weibo.com.evil.com/2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://y.qq.com/api/agent/gateway", a3.WEIBO_ALLOWED_HOSTS),
        ("https://api.weibo.com/2/statuses/home_timeline.json", a3.QQ_MUSIC_ALLOWED_HOSTS),
        ("https://169.254.169.254/latest/meta-data/", a3.EXTRA_HOSTS),
        ("https://100.100.100.200/latest/meta-data/", a3.EXTRA_HOSTS),
        ("https://[fe80::1]/api", a3.EXTRA_HOSTS),
        ("https://user:pass@api.weibo.com/2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://api.weibo.com:443/2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://api.weibo.com./2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://API.WEIBO.COM/2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://y.qq.com:443/api/agent/gateway", a3.QQ_MUSIC_ALLOWED_HOSTS),
        ("https://y.qq.com./api/agent/gateway", a3.QQ_MUSIC_ALLOWED_HOSTS),
        ("https://api.weibo.com:8443/2/statuses/home_timeline.json", a3.WEIBO_ALLOWED_HOSTS),
        ("https://api.weibo.com/2/statuses/home_timeline.json#frag", a3.WEIBO_ALLOWED_HOSTS),
        ("file:///etc/passwd", a3.EXTRA_HOSTS),
    ],
)
def test_host_allowlist_and_ssrf_guards(uri, allowed):
    with pytest.raises(cs.Failure, match="^destination$"):
        a3._validate_batch_uri(cs, uri, allowed)


def test_redirect_and_http_response_size_cap():
    handler = a3._BatchNoRedirect(cs.Failure)
    with pytest.raises(cs.Failure, match="^redirect$"):
        handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example.com")

    def oversized_raw(uri, headers, body=None, method=None):
        return 200, {"Content-Type": "application/json"}, b"x" * (a3.MAX_HTTP_BYTES + 1)

    with pytest.raises(cs.Failure, match="^size$"):
        a3._batch_http_json(
            cs,
            "https://api.weibo.com/2/statuses/home_timeline.json",
            {},
            allowed_hosts=a3.WEIBO_ALLOWED_HOSTS,
            transport_raw=oversized_raw,
        )


def test_symlink_and_file_size_guards(tmp_path, monkeypatch):
    real_json = tmp_path / "real.json"
    real_json.write_text('{"statuses": []}', encoding="utf-8")
    link_json = tmp_path / "link.json"
    link_json.symlink_to(real_json)

    # Direct symlink rejected across all 3 local paths
    with pytest.raises(cs.Failure, match="^size$"):
        a3.weibo_sync(cs, "", str(link_json))
    with pytest.raises(cs.Failure, match="^size$"):
        a3.qq_music_sync(cs, "", str(link_json))
    with pytest.raises(cs.Failure, match="^size$"):
        a3.qq_music_community_sync(cs, str(link_json))

    # Directory containing only a symlink rejected
    sym_dir = tmp_path / "sym_dir"
    sym_dir.mkdir()
    (sym_dir / "only_link.json").symlink_to(real_json)
    with pytest.raises(cs.Failure, match="^size$"):
        a3.qq_music_community_sync(cs, str(sym_dir))

    # >64 MiB file rejected cleanly
    big_file = tmp_path / "huge.json"
    big_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(a3, "MAX_LOCAL_FILE_BYTES", 1)
    with pytest.raises(cs.Failure, match="^size$"):
        a3.qq_music_community_sync(cs, str(big_file))


# ---------------------------------------------------------------------------
# 6. Guides, SVGs, .command scripts & sample templates compliance checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", ["weibo", "qq-music", "qq-music-community"])
def test_bilingual_guides_format_headers_secrets_and_edition_rules(cid):
    for lang, notice, step_hdr, priv_hdr in (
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
        gpath = GUIDES_ROOT / cid / f"{lang}-human.md"
        assert gpath.is_file(), f"Missing guide: {gpath}"
        text = gpath.read_text(encoding="utf-8")
        parts = text.split("\n\n", 2)
        assert len(parts) == 3
        title_line, scope_line, rest = parts
        assert title_line.startswith("# ")
        title = title_line[2:]
        assert 1 <= len(title) <= 60
        assert 1 <= len(scope_line) <= 90
        assert "\n" not in title and "\n" not in scope_line
        assert not any(ord(c) < 32 for c in title + scope_line)
        assert rest.startswith(notice), f"Bad notice in {gpath}"
        assert step_hdr in rest
        assert priv_hdr in rest
        assert f"../../GuideImages/{cid}/{lang}.svg" in rest
        for n in ("1. ", "2. ", "3. ", "4. "):
            assert n in rest, f"Missing step {n} in {gpath}"
        assert LOCAL_CONNECTOR_SECRET_RE.search(text) is None, f"Secret regex matched in {gpath}"
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in text, f"Forbidden word {bad!r} in {gpath}"

    # Verify qq-music and qq-music-community cross-explain Official vs Community
    if cid == "qq-music":
        assert "qq-music-cli" in (GUIDES_ROOT / cid / "zh-Hans-human.md").read_text(encoding="utf-8")
        assert "Community" in (GUIDES_ROOT / cid / "en-human.md").read_text(encoding="utf-8")
    if cid == "qq-music-community":
        assert "官方" in (GUIDES_ROOT / cid / "zh-Hans-human.md").read_text(encoding="utf-8")
        assert "jinhuang712/qq-music-cli" in (GUIDES_ROOT / cid / "en-human.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("cid", ["weibo", "qq-music", "qq-music-community"])
@pytest.mark.parametrize("lang", ["zh-Hans", "en"])
def test_svgs_valid_xml_dimensions_and_3_steps(cid, lang):
    spath = IMAGES_ROOT / cid / f"{lang}.svg"
    assert spath.is_file(), f"Missing SVG: {spath}"
    raw = spath.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    assert root.tag.endswith("svg")
    assert root.attrib.get("width") == "940"
    assert root.attrib.get("height") in ("202", "206")
    assert root.attrib.get("viewBox") in ("0 0 940 202", "0 0 940 206")
    circles = [el for el in root.iter() if el.tag.endswith("circle")]
    assert len(circles) == 3
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in raw


@pytest.mark.parametrize(
    "cid,script_name,sample_name",
    [
        ("weibo", "一键登录微博CLI并导出.command", "sample-weibo.json"),
        ("qq-music", "一键获取QQ音乐官方密钥指引.command", "sample-qq-music.json"),
        ("qq-music-community", "一键导出QQ音乐歌单(社区版).command", "sample-qq-music-community.json"),
    ],
)
def test_kit_command_scripts_syntax_perms_and_samples(cid, script_name, sample_name):
    script = KITS_ROOT / cid / script_name
    assert script.is_file(), f"Missing .command script: {script}"
    mode = stat.S_IMODE(script.stat().st_mode)
    assert mode == 0o755, f"Expected 0755 on {script}, got {oct(mode)}"
    content = script.read_text(encoding="utf-8")
    assert content.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in content
    assert f"Oddot-Imports/{cid}" in content
    assert LOCAL_CONNECTOR_SECRET_RE.search(content) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in content

    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, f"bash -n failed for {script}: {proc.stderr}"

    sample = KITS_ROOT / cid / sample_name
    assert sample.is_file(), f"Missing sample file: {sample}"
    sample_text = sample.read_text(encoding="utf-8")
    json.loads(sample_text)  # must be valid JSON
    assert LOCAL_CONNECTOR_SECRET_RE.search(sample_text) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in sample_text


def test_adapter_source_has_no_forbidden_words_or_secrets():
    src = BATCH_PATH.read_text(encoding="utf-8")
    assert LOCAL_CONNECTOR_SECRET_RE.search(src) is None
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in src


# ---------------------------------------------------------------------------
# 7. Audit regression tests: qq-music '&' scope, Weibo text_raw/HTML/URL, bash 3.2 scripts
# ---------------------------------------------------------------------------


def test_qq_music_scope_ampersand_delimiter_regression():
    assert a3._qq_music_version("version=1.2.0&playlist=123456") == "1.2.0"
    assert a3._qq_music_parse_playlist_ids(cs, "version=1.2.0&playlist=123456") == ["123456"]
    assert a3._qq_music_parse_playlist_ids(cs, "version=1.2.0&playlist=123456&789012") == ["123456", "789012"]
    assert a3._qq_music_version("playlist=8812345678&version=1.3.0") == "1.3.0"
    assert a3._qq_music_parse_playlist_ids(cs, "playlist=8812345678&version=1.3.0") == ["8812345678"]

    # End-to-end gateway sync with '&'-separated version and playlist scope
    requested_pids = []

    def mock_qq_amp(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        assert (req.get("comm") or {}).get("skill_version") == "1.2.0"
        if uri.endswith("/playlist/detail"):
            pid = (req.get("params") or {}).get("playlist_id")
            requested_pids.append(pid)
            return (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {"ret": 0, "data": {"playlist_id": pid, "title": "测试歌单", "songs": []}},
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
        return 200, {"Content-Type": "application/json"}, b'{"ret": 0, "data": {}}'

    rows = a3.qq_music_sync(cs, "valid_qq_key_12345", "version=1.2.0&playlist=123456", transport_raw=mock_qq_amp)
    assert requested_pids == ["123456"]
    assert any(r[0] == "qq-music:playlist:123456" for r in rows)


def test_weibo_plain_text_angle_brackets_and_https_only_url_hygiene(tmp_path):
    wb_file = tmp_path / "cpp_posts.json"
    wb_file.write_text(
        json.dumps(
            {
                "statuses": [
                    {
                        "mid": "5119100001",
                        "created_at": "2026-12-29T10:00:00+08:00",
                        "text_raw": "C++ <int> & <string> 模板与 <vector> 用法总结",
                        "text": "C++ &lt;int&gt; &amp; &lt;string&gt; <a href='http://weibo.com/bad'>点此</a>",
                        "user": {"screen_name": "系统程序员"},
                        "url": "http://weibo.com/123/insecure_http_must_be_dropped",
                        "retweeted_status": {
                            "user": {"screen_name": "标准库笔记"},
                            "text_raw": "std::map<string, int> & std::optional<T>",
                        },
                    },
                    {
                        "mid": "5119100002",
                        "created_at": "2026-12-29T11:00:00+08:00",
                        "text": "纯文本字段里的 C++ <int> & <string> 不应被剥离",
                        "user": {"screen_name": "编译器笔记"},
                        "url": "https://weibo.com/456/safe_https?access_token=LEAKED999&from=cli",
                    },
                    {
                        "mid": "5119100003",
                        "created_at": "2026-12-29T12:00:00+08:00",
                        "text": "包含真实标签<br/><a href=\"https://weibo.com\">原文链接</a> &amp; 换行",
                        "user": {"screen_name": "排版测试"},
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    rows, _ = a3.weibo_sync(cs, "", str(wb_file))
    by_id = {r[0]: r for r in rows}

    # 1) text_raw & retweeted_status text_raw preserved verbatim, http:// URL dropped
    body1 = by_id["weibo:post:5119100001"][4]
    assert "C++ <int> & <string> 模板与 <vector> 用法总结" in body1
    assert "std::map<string, int> & std::optional<T>" in body1
    assert "http://weibo.com/123/insecure_http_must_be_dropped" not in body1
    assert "https://m.weibo.cn/detail/5119100001" in body1  # safe https fallback

    # 2) Plain text in `text` without HTML tags preserved verbatim; https URL kept without secret query
    body2 = by_id["weibo:post:5119100002"][4]
    assert "C++ <int> & <string> 不应被剥离" in body2
    assert "https://weibo.com/456/safe_https?from=cli" in body2
    assert "LEAKED999" not in body2

    # 3) Real HTML tags & entities in `text` still cleaned properly
    body3 = by_id["weibo:post:5119100003"][4]
    assert "<br/>" not in body3 and "<a " not in body3
    assert "原文链接 & 换行" in body3

    # Direct _sanitize_url HTTPS-only checks
    assert a3._sanitize_url("http://weibo.com/123/abc") == ""
    assert a3._sanitize_url("javascript:alert(1)") == ""
    assert a3._sanitize_url("https://user:pass@weibo.com/123") == ""
    assert a3._sanitize_url("https://weibo.com/123/abc?token=secret123&page=2") == "https://weibo.com/123/abc?page=2"


@pytest.mark.parametrize(
    "cid,script_name,cli_name,menu_input",
    [
        ("weibo", "一键登录微博CLI并导出.command", "weibo-cli", "1\n\n"),
        ("qq-music-community", "一键导出QQ音乐歌单(社区版).command", "qq-music-cli", "1\n\n"),
    ],
)
def test_command_scripts_bash32_trap_cleanup_captcha_and_json_validation(tmp_path, cid, script_name, cli_name, menu_input):
    """Execute real macOS /bin/bash on .command scripts to verify no bash 3.2 trap/local bugs."""
    script = KITS_ROOT / cid / script_name
    fake_home = tmp_path / "home"
    out_dir = fake_home / "Documents/Oddot-Imports" / cid
    out_dir.mkdir(parents=True)
    prior_content = '{"preserved": true}'
    prior_file = out_dir / "latest.json"
    prior_file.write_text(prior_content, encoding="utf-8")

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    cli_path = fake_bin / cli_name

    def run_script(cli_body: str):
        cli_path.write_text("#!/bin/bash\n" + cli_body + "\n", encoding="utf-8")
        cli_path.chmod(0o755)
        env = dict(os.environ)
        env["HOME"] = str(fake_home)
        env["PATH"] = f"{fake_bin}:{env.get('PATH', '/usr/bin:/bin')}"
        env["TERM"] = "dumb"
        return subprocess.run(
            ["/bin/bash", str(script)],
            input=menu_input,
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
        )

    # Case 1: CLI fails non-zero -> MUST NOT crash with 'unbound variable', MUST clean tmp files & preserve latest.json
    res_fail = run_script('echo "auth expired" >&2; exit 2')
    assert res_fail.returncode != 0
    assert "unbound variable" not in res_fail.stderr.lower()
    assert prior_file.read_text(encoding="utf-8") == prior_content
    assert list(out_dir.glob(".tmp-*")) == []

    # Case 2: CLI exits 0 but prints CAPTCHA challenge on STDOUT -> MUST reject, clean tmp & preserve latest.json
    res_captcha = run_script('echo \'{"error": "captcha verification required"}\'; exit 0')
    assert res_captcha.returncode != 0
    assert "unbound variable" not in res_captcha.stderr.lower()
    assert prior_file.read_text(encoding="utf-8") == prior_content
    assert list(out_dir.glob(".tmp-*")) == []

    # Case 3: CLI exits 0 but prints invalid JSON (e.g. HTML error page) -> MUST reject & preserve latest.json
    res_badjson = run_script('echo "<html>Service Unavailable</html>"; exit 0')
    assert res_badjson.returncode != 0
    assert "unbound variable" not in res_badjson.stderr.lower()
    assert prior_file.read_text(encoding="utf-8") == prior_content
    assert list(out_dir.glob(".tmp-*")) == []

    # Case 4: CLI exits 0 with valid JSON -> MUST atomically update latest.json with 0600 perms & zero tmp leftovers
    res_ok = run_script('echo \'{"ok": true, "items": []}\'; exit 0')
    assert res_ok.returncode == 0, f"stderr={res_ok.stderr}\nstdout={res_ok.stdout}"
    assert json.loads(prior_file.read_text(encoding="utf-8")) == {"ok": True, "items": []}
    assert stat.S_IMODE(prior_file.stat().st_mode) == 0o600
    assert list(out_dir.glob(".tmp-*")) == []

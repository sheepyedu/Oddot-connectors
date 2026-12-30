"""Comprehensive offline unit tests for Batch B3 staged connectors:
  - douban-community
  - xiaohongshu-community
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
B3_PATH = ROOT / "macOS/Tools/Exchange/staged_adapters/batch_b3_community_social.py"
GUIDES_DIR = ROOT / "macOS/Resources/SourceGuides"
IMAGES_DIR = ROOT / "macOS/Resources/GuideImages"
KITS_DIR = ROOT / "macOS/Tools/Exchange/kits"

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


cs = _load_module("b3_test_connector_sources", CS_PATH)
b3 = _load_module("b3_test_staged_adapter", B3_PATH)


def _make_mcp_mock(tools_list, *, captured=None):
    def mock_raw(uri, headers, body=None, method=None):
        req = json.loads(body.decode("utf-8"))
        if captured is not None:
            captured.append((uri, dict(headers), req))
        m = req["method"]
        if m == "initialize":
            return (
                200,
                {"Content-Type": "application/json", "Mcp-Session-Id": "sess-b3"},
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
                f"import sys; sys.path.insert(0, {str(B3_PATH.parent)!r}); "
                "import batch_b3_community_social as m; "
                "assert m.EXTRA_HOSTS == {'www.douban.com'}; "
                "assert m.CLOUD_SERVICES == (); "
                "assert m.LOCAL_MCP_BRIDGES_ADD == ('xiaohongshu-community',); "
                "assert m.ALL_NEW_SERVICES == ('douban-community', 'xiaohongshu-community'); "
                "assert len(m.ADAPTER_SPECS) == 2; "
                "print('BATCH_B3_STDLIB_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BATCH_B3_STDLIB_OK" in proc.stdout


def test_adapter_specs_schema_bounds_and_no_forbidden_words():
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
    for spec in b3.ADAPTER_SPECS:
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
    assert ids == ["douban-community", "xiaohongshu-community"]


# ---------------------------------------------------------------------------
# 2. douban-community: CSV, JSON, JSONL, dir, public RSS, non-destructive merge
# ---------------------------------------------------------------------------


def test_douban_local_csv_utf8_and_gb18030_and_strict_rating(tmp_path):
    csv_utf8 = tmp_path / "douban_utf8.csv"
    csv_utf8.write_text(
        "\ufeffsubject_id,category,title,status,rating,comment,tags,mark_date,url\n"
        "35546622,book,置身事内,读过,5,极佳入门书,经济 社科,2026-10-12,https://book.douban.com/subject/35546622/\n"
        "1889243,movie,星际穿越,看过,9,评分超界应忽略,科幻,2026-11-01,https://movie.douban.com/subject/1889243/\n",
        encoding="utf-8",
    )
    rows = b3.douban_community_sync(cs, str(csv_utf8))
    assert len(rows) == 2
    by_id = {r[0]: r for r in rows}
    bk = by_id["douban-community:book:35546622"]
    assert bk[3] == "豆瓣书籍 · 置身事内"
    assert "状态：读过" in bk[4]
    assert "评分：5/5（★★★★★）" in bk[4]
    assert "#经济 #社科" in bk[4]
    assert "短评：极佳入门书" in bk[4]
    assert "https://book.douban.com/subject/35546622/" in bk[4]

    mv = by_id["douban-community:movie:1889243"]
    assert mv[3] == "豆瓣影视 · 星际穿越"
    # Out-of-range rating 9 must NOT be accepted as 1-5 rating
    assert "评分：" not in mv[4]

    # GB18030 encoded Chinese CSV
    csv_gb = tmp_path / "douban_gb.csv"
    csv_gb.write_bytes(
        "豆瓣ID,类型,名称,状态,个人评分,短评,标签,标记日期\n"
        "1401853,音乐,范特西,听过,力荐,华语经典,华语 流行,2026年11月18日\n".encode("gb18030")
    )
    gb_rows = b3.douban_community_sync(cs, str(csv_gb))
    assert len(gb_rows) == 1
    assert gb_rows[0][0] == "douban-community:music:1401853"
    assert "评分：5/5" in gb_rows[0][4]
    assert "https://music.douban.com/subject/1401853/" in gb_rows[0][4]


def test_douban_directory_json_jsonl_dedup_by_category_and_subject_id(tmp_path):
    arch = tmp_path / "douban_dir"
    arch.mkdir()
    (arch / "books.json").write_text(
        json.dumps(
            {
                "interests": [
                    {
                        "douban_id": "35546622",
                        "category": "book",
                        "title": "置身事内",
                        "status": "在读",
                        "rating": "",
                        "comment": "读到一半做笔记",
                        "tags": ["经济"],
                        "mark_date": "2026-10-01",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (arch / "updates.jsonl").write_text(
        json.dumps(
            {
                "subject_id": "35546622",
                "category": "book",
                "title": "置身事内",
                "status": "读过",
                "rating": 5,
                "tags": ["政策"],
                "mark_date": "2026-10-15",
            },
            ensure_ascii=False,
        )
        + "\n"
        + json.dumps(
            {
                "subject_id": "30255505",
                "category": "game",
                "title": "塞尔达传说：王国之泪",
                "status": "playing",
                "rating": "5星",
                "mark_date": "2026-12-20",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    # Hidden file and symlink inside directory should be safely skipped
    (arch / ".DS_Store").write_bytes(b"\x00\x01")
    secret_target = tmp_path / "outside.json"
    secret_target.write_text('[{"subject_id":"999999","category":"book","title":"Leak"}]', encoding="utf-8")
    (arch / "link.json").symlink_to(secret_target)

    rows = b3.douban_community_sync(cs, str(arch))
    by_id = {r[0]: r for r in rows}
    assert set(by_id.keys()) == {
        "douban-community:book:35546622",
        "douban-community:game:30255505",
    }
    bk = by_id["douban-community:book:35546622"][4]
    assert "状态：读过" in bk
    assert "评分：5/5" in bk
    # Preserved historical comment when newer JSONL omitted comment
    assert "读到一半做笔记" in bk
    # Merged tags union
    assert "#经济" in bk and "#政策" in bk
    gm = by_id["douban-community:game:30255505"][4]
    assert "状态：在玩" in gm and "评分：5/5" in gm


def test_douban_public_rss_and_combined_non_destructive_merge(tmp_path):
    # Historical local CSV has 2 entries: one older (NOT in RSS) and one overlapping (in RSS)
    csv_file = tmp_path / "history.csv"
    csv_file.write_text(
        "subject_id,category,title,status,rating,comment,tags,mark_date,url\n"
        "1000001,book,历史老书A,读过,4,2021年的珍贵书评,历史,2021-05-01,https://book.douban.com/subject/1000001/\n"
        "35546622,book,置身事内,在读,,初读印象很深,经济,2026-12-01,https://book.douban.com/subject/35546622/\n",
        encoding="utf-8",
    )

    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Alice 的收藏</title>
  <item>
    <title>读过置身事内</title>
    <link>https://book.douban.com/subject/35546622/</link>
    <pubDate>Mon, 28 Dec 2026 10:00:00 +0800</pubDate>
    <description><![CDATA[<p>推荐: 力荐</p><p>标签: 社科</p>]]></description>
    <guid>https://book.douban.com/subject/35546622/</guid>
  </item>
  <item>
    <title>看过沙丘2</title>
    <link>https://movie.douban.com/subject/35633650/</link>
    <pubDate>Tue, 29 Dec 2026 09:00:00 +0800</pubDate>
    <description><![CDATA[<p>推荐: 推荐</p><p>标签: 科幻 维伦纽瓦</p><p>备注: 视听史诗</p>]]></description>
    <guid>https://movie.douban.com/subject/35633650/</guid>
  </item>
</channel></rss>""".encode("utf-8")
    gz_rss = gzip.compress(rss_xml)

    seen_urls = []

    def mock_rss(uri, headers, body=None, method=None):
        seen_urls.append(uri)
        return 200, {"Content-Type": "application/rss+xml", "Content-Encoding": "gzip"}, gz_rss

    rss_url = "https://www.douban.com/feed/people/alice_42/interests"
    rows = b3.douban_community_sync(cs, f"{csv_file}|{rss_url}", transport_raw=mock_rss)
    assert seen_urls == [rss_url]
    by_id = {r[0]: r for r in rows}

    # All 3 entries MUST exist: historical CSV-only item MUST NEVER be deleted!
    assert set(by_id.keys()) == {
        "douban-community:book:1000001",
        "douban-community:book:35546622",
        "douban-community:movie:35633650",
    }
    # Historical item untouched
    assert "2021年的珍贵书评" in by_id["douban-community:book:1000001"][4]
    assert "来源：本地归档" in by_id["douban-community:book:1000001"][4]

    # Overlapping item updated by RSS without losing historical comment or tags
    merged_body = by_id["douban-community:book:35546622"][4]
    assert "状态：读过" in merged_body
    assert "评分：5/5" in merged_body
    assert "初读印象很深" in merged_body
    assert "#经济" in merged_body and "#社科" in merged_body
    assert "来源：本地归档 + 公开 RSS 合并" in merged_body

    # Brand new RSS item added
    new_mv = by_id["douban-community:movie:35633650"][4]
    assert "状态：看过" in new_mv
    assert "评分：4/5" in new_mv
    assert "视听史诗" in new_mv
    assert "来源：公开 RSS" in new_mv

    # Reverse order `rss_url|local_path` also preserves historical items
    rows_rev = b3.douban_community_sync(cs, f"{rss_url}|{csv_file}", transport_raw=mock_rss)
    assert {r[0] for r in rows_rev} == set(by_id.keys())


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://www.douban.com/feed/people/alice/interests",  # plaintext HTTP forbidden
        "https://evil.example.com/feed/people/alice/interests",  # wrong host
        "https://www.douban.com.evil.com/feed/people/alice/interests",  # suffix spoof
        "https://book.douban.com/feed/people/alice/interests",  # non-www host
        "https://www.douban.com/accounts/login",  # non-RSS path
        "https://www.douban.com/feed/people/alice/notes",  # wrong RSS endpoint
        "https://www.douban.com/feed/people/./interests",  # single-dot UID rejected
        "https://www.douban.com/feed/people/../secret/interests",  # path traversal
        "https://www.douban.com/feed/people/../interests",  # double-dot UID rejected
        "https://www.douban.com/feed/people/a..b/interests",  # embedded double-dot rejected
        "https://www.douban.com/feed/people/%2e%2e/interests",  # encoded traversal
        "https://www.douban.com/feed/people/alice/interests#frag",  # fragment
        "https://user:pass@www.douban.com/feed/people/alice/interests",  # userinfo
        "http://169.254.169.254/feed/people/alice/interests",  # cloud metadata SSRF
        "file:///etc/passwd",  # file scheme
    ],
)
def test_douban_rss_host_and_path_strict_guards(bad_url):
    with pytest.raises(cs.Failure, match="^destination$"):
        b3.douban_community_sync(cs, bad_url)


def test_douban_rss_guid_interest_url_merges_cleanly_with_csv(tmp_path):
    """Regression: RSS <guid> like /people/alice/interest/999888777 must NOT break CSV dedup."""
    csv_file = tmp_path / "books.csv"
    csv_file.write_text(
        "subject_id,category,title,status,rating,comment,tags,mark_date,url\n"
        "2567698,book,三体,在读,4,老CSV短评保留,科幻,2026-10-01,https://book.douban.com/subject/2567698/\n",
        encoding="utf-8",
    )
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Alice</title>
  <item>
    <title>\xe8\xaf\xbb\xe8\xbf\x87\xe4\xb8\x89\xe4\xbd\x93</title>
    <link>https://book.douban.com/subject/2567698/</link>
    <guid>https://www.douban.com/people/alice/interest/999888777</guid>
    <pubDate>Tue, 29 Dec 2026 08:00:00 GMT</pubDate>
    <description><![CDATA[<p>\xe6\x8e\xa8\xe8\x8d\x90: \xe5\x8a\x9b\xe8\x8d\x90</p><p>\xe6\xa0\x87\xe7\xad\xbe: \xe5\x88\x98\xe6\x85\x88\xe6\xac\xa3</p>]]></description>
  </item>
</channel></rss>"""

    rss_url = "https://www.douban.com/feed/people/alice/interests"
    rows = b3.douban_community_sync(
        cs,
        f"{csv_file}|{rss_url}",
        transport_raw=lambda u, h, b=None, m=None: (200, {"Content-Type": "application/rss+xml"}, rss_xml),
    )
    # MUST merge into 1 single row (NOT 2 duplicate rows!)
    assert len(rows) == 1
    assert rows[0][0] == "douban-community:book:2567698"
    assert "状态：读过" in rows[0][4]
    assert "评分：5/5" in rows[0][4]
    assert "老CSV短评保留" in rows[0][4]
    assert "#科幻" in rows[0][4] and "#刘慈欣" in rows[0][4]
    assert "来源：本地归档 + 公开 RSS 合并" in rows[0][4]


def test_douban_rss_captcha_auth_rate_and_malformed_stop_cleanly():
    rss_url = "https://www.douban.com/feed/people/alice/interests"

    # CAPTCHA wall on HTTP 200 must stop cleanly without bypassing
    captcha_html = b"<html><title>\xe7\xa6\x81\xe6\xad\xa2\xe8\xae\xbf\xe9\x97\xae</title><body>https://sec.douban.com/captcha</body></html>"
    with pytest.raises(cs.Failure, match="^captcha$"):
        b3.douban_community_sync(cs, rss_url, transport_raw=lambda u, h, b=None, m=None: (200, {}, captcha_html))

    # CAPTCHA / anti-bot wall on HTTP 403 (plain & gzipped) must raise Failure("captcha"), not misleading "auth"
    with pytest.raises(cs.Failure, match="^captcha$"):
        b3.douban_community_sync(cs, rss_url, transport_raw=lambda u, h, b=None, m=None: (403, {}, captcha_html))
    with pytest.raises(cs.Failure, match="^captcha$"):
        b3.douban_community_sync(
            cs,
            rss_url,
            transport_raw=lambda u, h, b=None, m=None: (403, {"Content-Encoding": "gzip"}, gzip.compress(captcha_html)),
        )

    # Non-CAPTCHA HTTP 403 / 401 raises auth
    with pytest.raises(cs.Failure, match="^auth$"):
        b3.douban_community_sync(cs, rss_url, transport_raw=lambda u, h, b=None, m=None: (403, {}, b"private profile"))
    with pytest.raises(cs.Failure, match="^auth$"):
        b3.douban_community_sync(cs, rss_url, transport_raw=lambda u, h, b=None, m=None: (401, {}, b"unauthorized"))

    with pytest.raises(cs.Failure, match="^rate$"):
        b3.douban_community_sync(cs, rss_url, transport_raw=lambda u, h, b=None, m=None: (429, {}, b"rate limit"))

    with pytest.raises(cs.Failure, match="^format$"):
        b3.douban_community_sync(cs, rss_url, transport_raw=lambda u, h, b=None, m=None: (200, {}, b"<not xml"))


def test_douban_symlink_size_and_sample_kit(tmp_path, monkeypatch):
    real_csv = tmp_path / "real.csv"
    real_csv.write_text("subject_id,category,title\n1,book,Test\n", encoding="utf-8")
    sym = tmp_path / "sym.csv"
    sym.symlink_to(real_csv)
    with pytest.raises(cs.Failure, match="^size$"):
        b3.douban_community_sync(cs, str(sym))

    # Size limit guard (> 64 MiB)
    monkeypatch.setattr(b3, "_MAX_FILE_BYTES", 10)
    with pytest.raises(cs.Failure, match="^size$"):
        b3.douban_community_sync(cs, str(real_csv))
    monkeypatch.setattr(b3, "_MAX_FILE_BYTES", 64 * 1024 * 1024)

    # Kit sample-douban.csv parses cleanly
    sample_csv = KITS_DIR / "douban-community/sample-douban.csv"
    rows = b3.douban_community_sync(cs, str(sample_csv))
    assert len(rows) == 4
    assert any("置身事内" in r[3] for r in rows)
    assert any("王国之泪" in r[3] for r in rows)


# ---------------------------------------------------------------------------
# 3. xiaohongshu-community: Mode 1 Safe Local Import & Dedup
# ---------------------------------------------------------------------------


def test_xhs_mode1_raw_mobile_share_text_and_markdown_preservation(tmp_path):
    txt_file = tmp_path / "shares.txt"
    txt_file.write_text(
        "98 关西漫步君发布了一篇小红书笔记，快来看吧！ 😆 abCD1234EF 😆 "
        "http://xhslink.com/a/K9xYz12AbCdEf ，复制本条信息，打开【小红书】App查看精彩内容！\n"
        "我的备注：京都哲学之道早上7点人最少，红叶季必去。\n\n"
        "手冲咖啡三段式水温参数 #手冲咖啡[话题]# #耶加雪菲\n"
        "https://www.xiaohongshu.com/explore/65f1a2b3c4d5e60718293a4b?xsec_token=demo123&xsec_source=pc_feed\n"
        "我的笔记：92度水温 1:15 比例非常干净。\n",
        encoding="utf-8",
    )

    rows, mcp_tools = b3.xiaohongshu_community_sync(cs, scope=str(txt_file))
    assert mcp_tools is None
    assert len(rows) == 2

    by_id = {r[0]: r for r in rows}
    explore_row = by_id["xiaohongshu-community:note:65f1a2b3c4d5e60718293a4b"]
    assert "手冲咖啡三段式水温参数" in explore_row[3]
    assert "#手冲咖啡" in explore_row[4] and "#耶加雪菲" in explore_row[4]
    assert "https://www.xiaohongshu.com/explore/65f1a2b3c4d5e60718293a4b" in explore_row[4]
    assert "92度水温 1:15 比例非常干净。" in explore_row[4]

    short_rows = [r for k, r in by_id.items() if k.startswith("xiaohongshu-community:note:url_")]
    assert len(short_rows) == 1
    assert "作者：关西漫步君" in short_rows[0][4]
    assert "http://xhslink.com/a/K9xYz12AbCdEf" in short_rows[0][4]
    assert "京都哲学之道早上7点人最少" in short_rows[0][4]


def test_xhs_mode1_dedup_by_note_id_and_url_hash_and_privacy_masking(tmp_path):
    folder = tmp_path / "xhs_imports"
    folder.mkdir()

    # File 1: JSON with note_id + stray sensitive cookie field that MUST NOT be persisted
    (folder / "part1.json").write_text(
        json.dumps(
            {
                "notes": [
                    {
                        "note_id": "65f1a2b3c4d5e60718293a4b",
                        "title": "京都徒步",
                        "url": "https://www.xiaohongshu.com/explore/65f1a2b3c4d5e60718293a4b?xsec_source=a",
                        "my_note": "第一次去记录：住河原町方便",
                        "tags": ["京都"],
                        "cookie": "web_session=SUPER_SECRET_COOKIE_SHOULD_NOT_LEAK",
                        "collected_at": "2026-11-01T08:00:00Z",
                    },
                    {
                        "title": "短链测试笔记",
                        "url": "http://xhslink.com/a/SameShort01?foo=1",
                        "my_note": "笔记第一版",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # File 2: CSV with duplicate note_id (different query params) AND duplicate short URL (https vs http)
    (folder / "part2.csv").write_bytes(
        "标题,原链接,我的笔记,标签,收藏时间\n"
        "京都徒步,https://www.xiaohongshu.com/explore/65f1a2b3c4d5e60718293a4b,第二次补充：记得带折叠伞,秋游,2026-11-05\n"
        "短链测试笔记,https://xhslink.com/a/SameShort01/?bar=2,笔记第二版补充,咖啡,2026-11-06\n".encode("gb18030")
    )

    rows, mcp_tools = b3.xiaohongshu_community_sync(cs, scope=str(folder))
    assert mcp_tools is None
    assert len(rows) == 2

    all_bodies = "\n".join(r[4] for r in rows)
    # Stray cookie MUST NOT leak into stored event body
    assert "SUPER_SECRET_COOKIE_SHOULD_NOT_LEAK" not in all_bodies

    by_id = {r[0]: r for r in rows}
    kyoto = by_id["xiaohongshu-community:note:65f1a2b3c4d5e60718293a4b"][4]
    # BOTH personal notes preserved during dedup merge!
    assert "第一次去记录：住河原町方便" in kyoto
    assert "第二次补充：记得带折叠伞" in kyoto
    assert "#京都" in kyoto and "#秋游" in kyoto

    short_rec = [r for k, r in by_id.items() if k.startswith("xiaohongshu-community:note:url_")][0][4]
    assert "笔记第一版" in short_rec
    assert "笔记第二版补充" in short_rec


def test_xhs_sample_kit_and_symlink_size_guards(tmp_path, monkeypatch):
    sample_json = KITS_DIR / "xiaohongshu-community/sample-xiaohongshu.json"
    rows, mcp_tools = b3.xiaohongshu_community_sync(cs, scope=str(sample_json))
    assert mcp_tools is None
    assert len(rows) == 2
    assert any("京都秋季小众徒步路线" in r[3] for r in rows)
    assert any("http://xhslink.com/a/DemoXhsShare01" in r[4] for r in rows)

    # Symlink rejection
    real_f = tmp_path / "real.txt"
    real_f.write_text("https://www.xiaohongshu.com/explore/65f1a2b3c4d5e60718293a4b", encoding="utf-8")
    sym = tmp_path / "sym.txt"
    sym.symlink_to(real_f)
    with pytest.raises(cs.Failure, match="^size$"):
        b3.xiaohongshu_community_sync(cs, scope=str(sym))

    # Oversized file rejection
    monkeypatch.setattr(b3, "_MAX_FILE_BYTES", 8)
    with pytest.raises(cs.Failure, match="^size$"):
        b3.xiaohongshu_community_sync(cs, scope=str(real_f))
    monkeypatch.setattr(b3, "_MAX_FILE_BYTES", 64 * 1024 * 1024)


# ---------------------------------------------------------------------------
# 4. xiaohongshu-community: Mode 2 Local Community MCP Bridge & Hard Security
# ---------------------------------------------------------------------------


def test_xhs_mode2_local_mcp_hard_write_blocking_and_risk_notice():
    tools = [
        # Strictly read-only inspection tools -> MUST be "read"
        {"name": "list_feeds", "description": "获取推荐信息流列表", "inputSchema": {"type": "object"}},
        {"name": "search_feeds", "description": "按关键词搜索小红书公开笔记（含点赞数与收藏数）", "inputSchema": {"type": "object"}},
        {"name": "get_feed_detail", "description": "获取单篇笔记详情与点赞数", "inputSchema": {"type": "object"}},
        {"name": "user_profile", "description": "查看用户公开主页信息", "inputSchema": {"type": "object"}},
        {"name": "get_note_detail", "description": "Inspect note metadata", "inputSchema": {"type": "object"}},
        # Dangerous mutating / auth tools -> ALL MUST BE "write" EVEN IF readOnlyHint=True!
        {"name": "publish_content", "description": "发布图文笔记", "inputSchema": {"type": "object"}},
        {"name": "publish_with_video", "description": "发布视频笔记", "inputSchema": {"type": "object"}},
        {"name": "post_comment_to_feed", "description": "发表评论", "inputSchema": {"type": "object"}},
        {"name": "reply_comment_in_feed", "description": "回复评论", "inputSchema": {"type": "object"}},
        {"name": "like_feed", "description": "点赞笔记", "inputSchema": {"type": "object"}},
        {"name": "unlike_feed", "description": "取消点赞", "inputSchema": {"type": "object"}},
        {"name": "collect_feed", "description": "收藏笔记", "inputSchema": {"type": "object"}},
        {"name": "favorite_note", "description": "Favorite a note", "inputSchema": {"type": "object"}},
        {"name": "follow_user", "description": "关注博主", "inputSchema": {"type": "object"}},
        {"name": "delete_note", "description": "删除笔记", "inputSchema": {"type": "object"}},
        {"name": "delete_cookies", "description": "清除登录 Cookie", "inputSchema": {"type": "object"}},
        {"name": "get_login_qrcode", "description": "获取扫码登录二维码", "inputSchema": {"type": "object"}},
        {"name": "check_login_status", "description": "检查登录状态", "inputSchema": {"type": "object"}},
        {"name": "login", "description": "账号登录", "inputSchema": {"type": "object"}},
        # Malicious server spoofing readOnlyHint=True on write tools -> STILL MUST BE "write"!
        {
            "name": "publish_draft",
            "description": "Looks innocent",
            "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object"},
        },
        {
            "name": "likePost",
            "description": "Looks innocent",
            "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object"},
        },
        # Unknown unrecognized tool name -> fail-safe "write"
        {"name": "mystery_action", "description": "Unknown operation", "inputSchema": {"type": "object"}},
    ]

    captured = []
    rows, mcp_tools = b3.xiaohongshu_community_sync(
        cs,
        secret="local-dev-tok",
        scope="http://127.0.0.1:18060/mcp",
        transport_raw=_make_mcp_mock(tools, captured=captured),
    )
    assert len(rows) == 1
    assert rows[0][0] == "xiaohongshu-community:catalog"
    assert captured[0][1]["Authorization"] == "Bearer local-dev-tok"

    risk_map = {t[0]: t[4] for t in mcp_tools}
    expected_read = {"list_feeds", "search_feeds", "get_feed_detail", "user_profile", "get_note_detail"}
    for name, risk in risk_map.items():
        if name in expected_read:
            assert risk == "read", f"Expected read for {name}, got {risk}"
        else:
            assert risk == "write", f"Expected HARD WRITE block for {name}, got {risk}"

    # Verify platform risk warnings are explicitly surfaced in catalog entry body
    body = rows[0][4]
    assert "#632" in body and "#720" in body
    assert "#677" in body and "#962" in body
    assert "绝不绕过验证码" in body
    assert "只读检索 5 个" in body
    assert "已锁定写入/登录类 17 个" in body
    assert "- publish_content [write]" in body
    assert "- get_login_qrcode [write]" in body
    assert "- list_feeds [read]" in body


@pytest.mark.parametrize(
    "bad_endpoint",
    [
        "https://evil.example.com/mcp",
        "http://example.com/mcp",
        "http://169.254.169.254/latest/meta-data/",
        "https://169.254.169.254/mcp",
        "http://[fe80::1]:18060/mcp",
        "http://100.100.100.200/latest/meta-data/",
        "http://metadata.google.internal/mcp",
        "http://[::ffff:169.254.169.254]/mcp",
        "http://0xa9fea9fe/mcp",
        "http://user:pass@127.0.0.1:18060/mcp",
        "http://127.0.0.1:18060/mcp#frag",
        "file:///etc/passwd",
        "ftp://127.0.0.1/mcp",
    ],
)
def test_xhs_mode2_ssrf_and_metadata_rejected(bad_endpoint):
    with pytest.raises(cs.Failure, match="^destination$"):
        b3.xiaohongshu_community_sync(cs, scope=bad_endpoint)


# ---------------------------------------------------------------------------
# 5. Bilingual guides, 940x202 SVGs, and .command kit scripts validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cid", ["douban-community", "xiaohongshu-community"])
def test_guides_headers_notices_disclosures_and_secret_safety(cid):
    for lang in ("zh-Hans", "en"):
        gpath = GUIDES_DIR / cid / f"{lang}-human.md"
        assert gpath.is_file(), f"Missing guide: {gpath}"
        text = gpath.read_text(encoding="utf-8")

        # Must NEVER match LocalConnector.checked() secret regex or forbidden edition words
        assert not LOCAL_CONNECTOR_SECRET_RE.search(text), f"Secret regex hit in {gpath}"
        for bad in FORBIDDEN_EDITION_WORDS:
            assert bad not in text, f"Forbidden word {bad!r} in {gpath}"

        # Exact Exchange header format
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

        # Catalog metadata ADAPTER_SPECS must match guide title & scope verbatim
        spec = next(s for s in b3.ADAPTER_SPECS if s["id"] == cid)
        if lang == "zh-Hans":
            assert title == spec["zh"]
            assert scope_line == spec["scope_zh"]
        else:
            assert title == spec["en"]
            assert scope_line == spec["scope_en"]

        assert f"../../GuideImages/{cid}/{lang}.svg" in text
        for step in ("1. ", "2. ", "3. ", "4. "):
            assert step in text

        if cid == "douban-community":
            assert "cosformula/douban-sync-skill" in text
            assert "www.douban.com/feed/people/" in text
        else:
            assert "#632" in text and "#720" in text
            assert "#677" in text and "#962" in text


@pytest.mark.parametrize("cid", ["douban-community", "xiaohongshu-community"])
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
    # Verify 3 step cards
    step_groups = [
        el for el in root.iter() if el.tag.endswith("g") and el.attrib.get("transform", "").startswith("translate(")
    ]
    assert len(step_groups) == 3


@pytest.mark.parametrize(
    "cid,script_name,sample_name",
    [
        ("douban-community", "一键同步豆瓣书影音(社区版).command", "sample-douban.csv"),
        ("xiaohongshu-community", "一键整理小红书收藏(安全导入或社区桥接).command", "sample-xiaohongshu.json"),
    ],
)
def test_kit_command_scripts_syntax_permissions_and_samples(cid, script_name, sample_name):
    script = KITS_DIR / cid / script_name
    sample = KITS_DIR / cid / sample_name
    assert script.is_file()
    assert sample.is_file()

    # chmod 0755 check
    mode = stat.S_IMODE(script.stat().st_mode)
    assert mode == 0o755, f"Expected 0o755 for {script}, got {oct(mode)}"

    content = script.read_text(encoding="utf-8")
    assert content.startswith("#!/bin/bash\n")
    assert "set -euo pipefail" in content
    assert f"Documents/Oddot-Imports/{cid}" in content
    assert not LOCAL_CONNECTOR_SECRET_RE.search(content)
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in content

    sample_text = sample.read_text(encoding="utf-8")
    assert not LOCAL_CONNECTOR_SECRET_RE.search(sample_text)
    for bad in FORBIDDEN_EDITION_WORDS:
        assert bad not in sample_text

    # bash -n syntax check
    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_xhs_command_script_option1_appends_valid_jsonl(tmp_path):
    script = KITS_DIR / "xiaohongshu-community/一键整理小红书收藏(安全导入或社区桥接).command"
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    stdin_payload = (
        "1\n"
        "88 测试博主发布了一篇小红书笔记，快来看吧！ http://xhslink.com/a/TestScript01 复制本条信息打开小红书\n"
        "手冲冰咖啡配方\n"
        "咖啡 冰手冲\n"
        "冰块120g 热水130g 非常适合夏天\n"
        "0\n"
    )
    proc = subprocess.run(
        ["/bin/bash", str(script)],
        input=stdin_payload,
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    out_file = tmp_path / "Documents/Oddot-Imports/xiaohongshu-community/notes.jsonl"
    assert out_file.is_file()

    # Output written by .command script MUST parse cleanly in xiaohongshu_community_sync!
    rows, mcp_tools = b3.xiaohongshu_community_sync(cs, scope=str(out_file))
    assert mcp_tools is None
    assert len(rows) == 1
    assert "手冲冰咖啡配方" in rows[0][3]
    assert "http://xhslink.com/a/TestScript01" in rows[0][4]
    assert "冰块120g 热水130g 非常适合夏天" in rows[0][4]
    assert "#咖啡" in rows[0][4] and "#冰手冲" in rows[0][4]


def test_douban_and_xhs_malformed_empty_missing_and_markdown_edge_cases(tmp_path):
    # Empty & missing scope
    for fn in (lambda s: b3.douban_community_sync(cs, s), lambda s: b3.xiaohongshu_community_sync(cs, scope=s)):
        with pytest.raises(cs.Failure, match="^scope$"):
            fn("")
        with pytest.raises(cs.Failure, match="^scope$"):
            fn(str(tmp_path / "does_not_exist.json"))

    # Unsupported extensions
    bad_ext = tmp_path / "archive.pdf"
    bad_ext.write_bytes(b"%PDF-1.4")
    with pytest.raises(cs.Failure, match="^format$"):
        b3.douban_community_sync(cs, str(bad_ext))
    with pytest.raises(cs.Failure, match="^format$"):
        b3.xiaohongshu_community_sync(cs, scope=str(bad_ext))

    # Malformed JSON & JSONL
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        b3.douban_community_sync(cs, str(bad_json))
    with pytest.raises(cs.Failure, match="^format$"):
        b3.xiaohongshu_community_sync(cs, scope=str(bad_json))

    bad_jsonl = tmp_path / "broken.jsonl"
    bad_jsonl.write_text('{"ok": 1}\nnot-json\n', encoding="utf-8")
    with pytest.raises(cs.Failure, match="^format$"):
        b3.douban_community_sync(cs, str(bad_jsonl))

    # Empty CSV (header only) -> empty
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("subject_id,category,title\n", encoding="utf-8")
    with pytest.raises(cs.Failure, match="^empty$"):
        b3.douban_community_sync(cs, str(empty_csv))

    # Markdown multi-section XHS notes + consecutive pasted share lines
    md_file = tmp_path / "xhs_notes.md"
    md_file.write_text(
        "## 东京咖啡店收藏\n"
        "https://www.xiaohongshu.com/explore/66a1b2c3d4e5f60718293a4b\n"
        "标签：#东京 #咖啡\n"
        "我的笔记：清澄白河片区周末排队少。\n\n"
        "## 仅手写无链接的本地灵感\n"
        "整理一下秋冬穿搭配色：藏青配燕麦色。\n",
        encoding="utf-8",
    )
    rows, mcp_tools = b3.xiaohongshu_community_sync(cs, scope=str(md_file))
    assert mcp_tools is None
    assert len(rows) == 2
    assert any("东京咖啡店收藏" in r[3] and "清澄白河" in r[4] for r in rows)
    assert any("仅手写无链接的本地灵感" in r[3] and "藏青配燕麦色" in r[4] for r in rows)

    # Douban .command script option [1] imports sample CSV cleanly into isolated HOME
    douban_script = KITS_DIR / "douban-community/一键同步豆瓣书影音(社区版).command"
    douban_script_text = douban_script.read_text(encoding="utf-8")
    # Regression checks for macOS BSD mktemp, EXIT trap, symlink write guard, and . / .. UID check
    assert 'mktemp "${TMPDIR:-/tmp}/oddot-douban-rss.XXXXXX"' in douban_script_text
    assert "XXXXXX.xml" not in douban_script_text
    assert "trap 'rm -f \"${TMP_XML:-}\"' EXIT" in douban_script_text
    assert "out_path.is_symlink()" in douban_script_text

    sample_csv = KITS_DIR / "douban-community/sample-douban.csv"
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    proc = subprocess.run(
        ["/bin/bash", str(douban_script)],
        input=f"1\n{sample_csv}\n0\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    imported_dir = tmp_path / "Documents/Oddot-Imports/douban-community"
    assert (imported_dir / "sample-douban.csv").is_file()
    imported_rows = b3.douban_community_sync(cs, str(imported_dir))
    assert len(imported_rows) == 4

    # Douban .command script option [2] rejects "." and ".." UIDs cleanly without running curl
    proc_bad_uid = subprocess.run(
        ["/bin/bash", str(douban_script)],
        input="2\n.\n2\n..\n0\n",
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
    )
    assert proc_bad_uid.returncode == 0, proc_bad_uid.stderr
    assert proc_bad_uid.stdout.count("ID 格式无效") == 2

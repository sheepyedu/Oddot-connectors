"""Batch B3 staged Oddot community social adapters (pure Python 3.12 stdlib).

Connectors:
  1. douban-community      — Local Douban book/movie/music/game archive + optional public RSS
                             non-destructive incremental merge (referencing cosformula/douban-sync-skill).
  2. xiaohongshu-community — Safe local share/notes import (default, zero account risk) +
                             optional self-hosted local read-only xiaohongshu-mcp bridge with
                             hard write/login tool blocking.

Pure Python 3.12 stdlib only: must import cleanly under `python3.12 -I -S -B`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import urllib.parse as url
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

EXTRA_HOSTS = {"www.douban.com"}
CLOUD_SERVICES = ()
LOCAL_MCP_BRIDGES_ADD = ("xiaohongshu-community",)
ALL_NEW_SERVICES = ("douban-community", "xiaohongshu-community")

ADAPTER_SPECS = [
    {
        "id": "douban-community",
        "zh": "豆瓣书影音（社区版）",
        "en": "Douban Marks (Community)",
        "scope_zh": "本地书影音 CSV/JSON 归档与公开 RSS 增量合并（社区版）",
        "scope_en": "Local Douban CSV/JSON archive and public RSS incremental merge",
        "source_type": "community-local-and-rss",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://github.com/cosformula/douban-sync-skill",
        "portal_zh": "查看 douban-sync-skill 社区说明",
        "portal_en": "View douban-sync-skill community guide",
        "symbol": "text.book.closed.fill",
        "accent_group": "green",
        "live_mcp": False,
        "upstream_refs": [
            "https://github.com/cosformula/douban-sync-skill",
        ],
        "kit_files": [
            "一键同步豆瓣书影音(社区版).command",
            "sample-douban.csv",
        ],
        "summary_notes": (
            "Third-party community archive adapter (referencing cosformula/douban-sync-skill). "
            "Imports local Douban CSV/JSON/JSONL or directories and optionally merges a user-provided "
            "public Douban RSS feed (https://www.douban.com/feed/people/<uid>/interests) without "
            "ever deleting historical local entries."
        ),
    },
    {
        "id": "xiaohongshu-community",
        "zh": "小红书收藏（安全导入 / 社区桥）",
        "en": "Xiaohongshu Notes (Community)",
        "scope_zh": "本地分享链接离线导入（零风控）或可选本机只读社区 MCP 桥接",
        "scope_en": "Safe offline share import or optional local read-only MCP bridge",
        "source_type": "community-local-or-mcp",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": True,
        "portal_url": "https://github.com/xpzouying/xiaohongshu-mcp",
        "portal_zh": "查看社区桥接说明与风险提示",
        "portal_en": "View community bridge docs & risk notice",
        "symbol": "bookmark.square.fill",
        "accent_group": "red",
        "live_mcp": True,
        "upstream_refs": [
            "https://github.com/xpzouying/xiaohongshu-mcp",
            "https://github.com/xpzouying/xiaohongshu-mcp/issues/632",
            "https://github.com/xpzouying/xiaohongshu-mcp/issues/720",
            "https://github.com/jackwener/opencli/issues/677",
            "https://github.com/jackwener/opencli/issues/962",
        ],
        "kit_files": [
            "一键整理小红书收藏(安全导入或社区桥接).command",
            "sample-xiaohongshu.json",
        ],
        "summary_notes": (
            "Third-party community connector. Defaults to zero-risk offline local import of shared "
            "Xiaohongshu links, mobile share snippets, and personal notes. Optional local/LAN "
            "xiaohongshu-mcp bridge strictly locks all publish/post/comment/reply/like/collect/"
            "favorite/follow/delete/login tools as write and surfaces explicit platform risk notices."
        ),
    },
]

_MAX_FILE_BYTES = 64 * 1024 * 1024
_MAX_TOTAL_DIR_BYTES = 64 * 1024 * 1024
_MAX_DIR_FILES = 200
_MAX_RECORDS = 5000

_DOUBAN_RSS_PATH_RE = re.compile(r"^/feed/people/([A-Za-z0-9._-]{1,64})/interests/?$")
_DOUBAN_SUBJECT_ID_RE = re.compile(r"/(?:subject|game|drama)/(\d+)")
_DOUBAN_STATUS_PREFIXES = (
    "想看", "在看", "看过",
    "想读", "在读", "读过",
    "想听", "在听", "听过",
    "想玩", "在玩", "玩过",
)
_DOUBAN_STATUS_PREFIX_RE = re.compile(
    r"^(想看|在看|看过|想读|在读|读过|想听|在听|听过|想玩|在玩|玩过)[\s:：·-]*(.+)$"
)
_DOUBAN_CAT_LABELS = {
    "book": "书籍",
    "movie": "影视",
    "music": "音乐",
    "game": "游戏",
    "drama": "舞台剧",
    "podcast": "播客",
    "other": "书影音",
}
_DOUBAN_CAT_ALIASES = {
    "book": "book",
    "books": "book",
    "书": "book",
    "书籍": "book",
    "图书": "book",
    "读书": "book",
    "movie": "movie",
    "movies": "movie",
    "film": "movie",
    "tv": "movie",
    "series": "movie",
    "video": "movie",
    "电影": "movie",
    "影视": "movie",
    "剧集": "movie",
    "电视剧": "movie",
    "动漫": "movie",
    "综艺": "movie",
    "music": "music",
    "album": "music",
    "音乐": "music",
    "唱片": "music",
    "专辑": "music",
    "game": "game",
    "games": "game",
    "游戏": "game",
    "drama": "drama",
    "stage": "drama",
    "舞台剧": "drama",
    "话剧": "drama",
    "podcast": "podcast",
    "播客": "podcast",
}
_DOUBAN_CN_RATING = {
    "力荐": 5,
    "推荐": 4,
    "还行": 3,
    "较差": 2,
    "很差": 1,
}
_DOUBAN_EN_STATUS = {
    "wish": {"book": "想读", "music": "想听", "game": "想玩", "_default": "想看"},
    "wishlist": {"book": "想读", "music": "想听", "game": "想玩", "_default": "想看"},
    "want": {"book": "想读", "music": "想听", "game": "想玩", "_default": "想看"},
    "do": {"book": "在读", "music": "在听", "game": "在玩", "_default": "在看"},
    "doing": {"book": "在读", "music": "在听", "game": "在玩", "_default": "在看"},
    "progress": {"book": "在读", "music": "在听", "game": "在玩", "_default": "在看"},
    "reading": {"_default": "在读"},
    "watching": {"_default": "在看"},
    "listening": {"_default": "在听"},
    "playing": {"_default": "在玩"},
    "collect": {"book": "读过", "music": "听过", "game": "玩过", "_default": "看过"},
    "done": {"book": "读过", "music": "听过", "game": "玩过", "_default": "看过"},
    "complete": {"book": "读过", "music": "听过", "game": "玩过", "_default": "看过"},
    "completed": {"book": "读过", "music": "听过", "game": "玩过", "_default": "看过"},
    "read": {"_default": "读过"},
    "watched": {"_default": "看过"},
    "listened": {"_default": "听过"},
    "played": {"_default": "玩过"},
}
_CAPTCHA_HINTS = (
    "sec.douban.com",
    "captcha",
    "验证码",
    "禁止访问",
    "异常请求",
    "检测到有异常请求",
    "verify you are human",
    "turnstile",
)

# Xiaohongshu share URL and note patterns
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_XHS_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item|user/profile/[^/\s]+|notes)/[A-Za-z0-9_-]+"
    r"|(?:www\.)?xhslink\.(?:com|cn)/[A-Za-z0-9/_-]+"
    r")(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.IGNORECASE,
)
_XHS_NOTE_ID_RE = re.compile(
    r"xiaohongshu\.com/(?:explore|discovery/item|user/profile/[^/\s]+|notes)/([A-Za-z0-9_-]{6,64})",
    re.IGNORECASE,
)
_XHS_SHARE_BOILERPLATE_RE = re.compile(
    r"(?:复制本条信息[，,\s]*打开[【\[]?小红书[】\]]?(?:App|APP)?(?:查看(?:精彩内容)?)?[！!]?"
    r"|复制后打开[【\[]?小红书[】\]]?(?:App|APP)?(?:查看(?:精彩内容)?)?[！!]?"
    r"|打开[【\[]?小红书[】\]]?(?:App|APP)?查看(?:精彩内容)?[！!]?"
    r"|😆\s*[A-Za-z0-9_-]{4,24}\s*😆)",
    re.IGNORECASE,
)
_XHS_SHARE_LEAD_RE = re.compile(
    r"^\s*\d{1,3}\s+([^\s]{1,40})发布了一篇小红书笔记[，,\s]*快来看吧[！!]?\s*"
)
_XHS_HASHTAG_RE = re.compile(r"#([^#\s\[\]()（）,，。;；]{1,40})(?:\[话题\])?#?")
_XHS_NOTE_LABEL_RE = re.compile(
    r"^(?:我的笔记|我的备注|个人笔记|个人备注|备注|笔记|心得|note|my\s*note)\s*[:：]\s*(.+)$",
    re.IGNORECASE,
)
_XHS_TAGS_LABEL_RE = re.compile(r"^(?:标签|话题|tags?)\s*[:：]\s*(.+)$", re.IGNORECASE)
_XHS_AUTHOR_LABEL_RE = re.compile(r"^(?:作者|博主|author)\s*[:：]\s*(.+)$", re.IGNORECASE)

# Hard security classification for optional local xiaohongshu-mcp bridge
_XHS_WRITE_TOKENS = frozenset(
    {
        "publish",
        "post",
        "comment",
        "comments",
        "reply",
        "replies",
        "like",
        "likes",
        "unlike",
        "upvote",
        "collect",
        "uncollect",
        "favorite",
        "favorites",
        "favourite",
        "favourites",
        "unfavorite",
        "bookmark",
        "follow",
        "unfollow",
        "delete",
        "del",
        "remove",
        "rm",
        "drop",
        "login",
        "logout",
        "signin",
        "signout",
        "auth",
        "authenticate",
        "qrcode",
        "qr",
        "cookie",
        "cookies",
        "captcha",
        "verify",
        "upload",
        "create",
        "edit",
        "update",
        "modify",
        "write",
        "set",
        "put",
        "send",
        "submit",
        "share",
        "repost",
        "draft",
        "dm",
        "interact",
        "engage",
        "subscribe",
        "unsubscribe",
        "block",
        "report",
        "exec",
        "execute",
        "run",
        "trigger",
        "cancel",
        "pay",
        "buy",
        "order",
        "add",
        "insert",
        "append",
        "replace",
        "save",
        "lock",
        "refund",
        "issue",
        "make",
        "sharelink",
        "claim",
        "redeem",
        "points",
    }
)
_XHS_WRITE_SUBSTR_RE = re.compile(
    r"(?:publish|post|comment|reply|like|collect|favorite|favourite|follow|delete|login|logout|qrcode|cookie|captcha|verify|upload|repost|sharelink|refund|redeem|claim)",
    re.IGNORECASE,
)
_XHS_WRITE_DESC_RE = re.compile(
    r"(?:发布笔记|发布图文|发布视频|发帖|发表评论|回复评论|点赞笔记|取消点赞|收藏笔记|取消收藏|"
    r"关注用户|取消关注|取关|删除笔记|删除\s*cookie|清除\s*cookie|扫码登录|账号登录|绕过验证|"
    r"锁定|退款|开票|取消|修改|上传|删除|创建|新建|领取|核销|兑换|积分|分享链接|支付|下单|转账|"
    r"publish\s+(?:a\s+)?(?:note|post|video|content|image)|post\s+(?:a\s+)?comment|"
    r"reply\s+to\s+(?:a\s+)?comment|like\s+(?:a\s+)?(?:feed|note|post)|"
    r"favorite\s+(?:a\s+)?(?:feed|note|post)|collect\s+(?:a\s+)?(?:feed|note|post)|"
    r"follow\s+(?:a\s+)?user|delete\s+(?:a\s+)?(?:note|post|cookie)|log\s*in\s+(?:to|with)|bypass\s+captcha|"
    r"\b(?:lock|refund|issue|cancel|modify|upload|redeem|claim|sharelink)\b)",
    re.IGNORECASE,
)
_XHS_READONLY_NAME_RE = re.compile(
    r"^(?:(?:get|list|search|fetch|read|query|view|show|inspect|find|browse)[_-].+"
    r"|user[_-]?profile|profile|feed[_-]?detail|note[_-]?detail|feeds|notes|health|ping)$",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Shared local file helpers (symlink-safe, <= 64 MiB, UTF-8/UTF-8-SIG/GB18030)
# ---------------------------------------------------------------------------


def _read_text_safe(cs, path: Path, *, max_bytes: int | None = None) -> str:
    limit = _MAX_FILE_BYTES if max_bytes is None else max_bytes
    if path.is_symlink():
        raise cs.Failure("size")
    if not path.exists() or not path.is_file():
        raise cs.Failure("scope")
    try:
        st_size = path.stat().st_size
    except OSError:
        raise cs.Failure("scope") from None
    if st_size > limit:
        raise cs.Failure("size")
    raw = path.read_bytes()
    if len(raw) > limit:
        raise cs.Failure("size")
    for enc in ("utf-8-sig", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _load_structured_records(cs, path: Path, *, max_bytes: int | None = None) -> list[dict]:
    text = _read_text_safe(cs, path, max_bytes=max_bytes)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            return []
        out = []
        for row in reader:
            cleaned = {
                str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
                for k, v in row.items()
                if k is not None
            }
            if any(cleaned.values()):
                out.append(cleaned)
        return out
    if suffix in (".jsonl", ".ndjson"):
        out = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError:
                raise cs.Failure("format") from None
            if not isinstance(obj, dict):
                raise cs.Failure("format")
            if obj.get("_type") == "header":
                continue
            out.append(obj)
        return out
    if suffix == ".json":
        try:
            parsed = json.loads(text)
        except ValueError:
            raise cs.Failure("format") from None
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict)]
        if isinstance(parsed, dict):
            for key in (
                "records",
                "items",
                "interests",
                "subjects",
                "marks",
                "notes",
                "feeds",
                "bookmarks",
                "data",
                "list",
            ):
                val = parsed.get(key)
                if isinstance(val, list):
                    return [x for x in val if isinstance(x, dict)]
            return [parsed]
        raise cs.Failure("format")
    raise cs.Failure("format")


def _iter_safe_files(cs, target: Path, allowed_exts: tuple[str, ...]) -> list[Path]:
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")
    if target.is_file():
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        return [target]
    if not target.is_dir():
        raise cs.Failure("scope")

    files: list[Path] = []
    total_bytes = 0
    stack = [target]
    visited_dirs = 0
    while stack and len(files) < _MAX_DIR_FILES:
        cur = stack.pop(0)
        visited_dirs += 1
        if visited_dirs > 64:
            break
        try:
            children = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for child in children:
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                continue
            if child.is_dir():
                stack.append(child)
                continue
            if not child.is_file():
                continue
            if child.suffix.lower() not in allowed_exts:
                continue
            try:
                sz = child.stat().st_size
            except OSError:
                continue
            if sz > _MAX_FILE_BYTES:
                raise cs.Failure("size")
            total_bytes += sz
            if total_bytes > _MAX_TOTAL_DIR_BYTES:
                raise cs.Failure("size")
            files.append(child)
            if len(files) >= _MAX_DIR_FILES:
                break
    return files


def _clean_date_candidate(raw_val) -> str:
    if raw_val is None or isinstance(raw_val, bool):
        return ""
    s = str(raw_val).strip()
    if not s:
        return ""
    m_cn = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}:\d{2}(?::\d{2})?))?", s)
    if m_cn:
        base = f"{int(m_cn.group(1)):04d}-{int(m_cn.group(2)):02d}-{int(m_cn.group(3)):02d}"
        return f"{base} {m_cn.group(4)}" if m_cn.group(4) else base
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", s):
        y, mo, d = s.split("-")
        return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
    return s


def _parse_stamp(cs, raw_val, fallback: str) -> str:
    cand = _clean_date_candidate(raw_val)
    if not cand:
        return fallback
    parsed = cs._parse_rfc_or_iso_date(cand, "")
    if parsed:
        return parsed
    return cs._safe_stamp(cand, fallback)


def _normalize_tags(raw_tags) -> list[str]:
    items: list[str] = []
    if isinstance(raw_tags, list):
        for t in raw_tags:
            if isinstance(t, dict):
                val = str(t.get("name") or t.get("title") or "").strip()
            else:
                val = str(t or "").strip()
            if val:
                items.append(val)
    elif isinstance(raw_tags, str):
        for part in re.split(r"[,，;/；|\s]+", raw_tags):
            part = part.strip()
            if part:
                items.append(part)
    seen = set()
    out = []
    for t in items:
        clean = t.strip().lstrip("#").rstrip("#")
        clean = re.sub(r"\[话题\]$", "", clean).strip()
        if not clean:
            continue
        low = clean.lower()
        if low not in seen:
            seen.add(low)
            out.append(clean)
    return out[:30]


def _merge_tag_lists(existing: list[str], incoming: list[str]) -> list[str]:
    seen = {t.lower() for t in existing}
    merged = list(existing)
    for t in incoming:
        if t.lower() not in seen:
            seen.add(t.lower())
            merged.append(t)
    return merged[:30]


def _sanitize_http_url(raw_url: str) -> str:
    s = str(raw_url or "").strip()
    if not s:
        return ""
    s = s.rstrip("，。,；;】])）\"'<>")
    p = url.urlsplit(s)
    if p.scheme.lower() not in ("http", "https") or not p.netloc:
        return ""
    if p.username is not None or p.password is not None:
        return ""
    return s


# ---------------------------------------------------------------------------
# Adapter 1: douban-community
# ---------------------------------------------------------------------------


def _validate_douban_rss_url(cs, raw_url: str):
    if not isinstance(raw_url, str) or not raw_url.strip() or any(ord(ch) <= 32 for ch in raw_url):
        raise cs.Failure("destination")
    p = url.urlsplit(raw_url)
    if p.scheme != "https" or p.netloc != "www.douban.com" or p.fragment:
        raise cs.Failure("destination")
    if p.username is not None or p.password is not None:
        raise cs.Failure("destination")
    low_path = p.path.lower()
    if ".." in p.path or "%2e" in low_path or "%2f" in low_path or "\\" in p.path:
        raise cs.Failure("destination")
    m = _DOUBAN_RSS_PATH_RE.fullmatch(p.path)
    if not m:
        raise cs.Failure("destination")
    uid = m.group(1)
    if uid in (".", "..") or ".." in uid:
        raise cs.Failure("destination")
    return p


def _infer_douban_category(raw_cat: str, item_url: str, status: str, hint_name: str = "") -> str:
    c = str(raw_cat or "").strip().lower()
    if c in _DOUBAN_CAT_ALIASES:
        return _DOUBAN_CAT_ALIASES[c]
    u = str(item_url or "").lower()
    if "book.douban.com" in u:
        return "book"
    if "movie.douban.com" in u:
        return "movie"
    if "music.douban.com" in u:
        return "music"
    if "/game/" in u:
        return "game"
    if "/drama/" in u:
        return "drama"
    st = str(status or "").strip()
    if st in ("想读", "在读", "读过"):
        return "book"
    if st in ("想听", "在听", "听过"):
        return "music"
    if st in ("想玩", "在玩", "玩过"):
        return "game"
    if st in ("想看", "在看", "看过"):
        return "movie"
    h = str(hint_name or "").lower()
    if "book" in h or "书" in h:
        return "book"
    if "movie" in h or "film" in h or "电影" in h or "影视" in h:
        return "movie"
    if "music" in h or "音乐" in h:
        return "music"
    if "game" in h or "游戏" in h:
        return "game"
    return "other"


def _normalize_douban_status(raw_status: str, category: str) -> str:
    s = str(raw_status or "").strip()
    if not s:
        return ""
    if s in _DOUBAN_STATUS_PREFIXES:
        return s
    low = s.lower()
    if low in _DOUBAN_EN_STATUS:
        mapping = _DOUBAN_EN_STATUS[low]
        return mapping.get(category, mapping["_default"])
    for prefix in _DOUBAN_STATUS_PREFIXES:
        if s.startswith(prefix):
            return prefix
    return s[:20]


def _normalize_douban_rating(raw_rating) -> int | None:
    if raw_rating is None or isinstance(raw_rating, bool):
        return None
    if isinstance(raw_rating, dict):
        raw_rating = raw_rating.get("value") or raw_rating.get("star_count") or raw_rating.get("rating")
        if raw_rating is None:
            return None
    if isinstance(raw_rating, (int, float)):
        if raw_rating != raw_rating or raw_rating == float("inf") or raw_rating == float("-inf"):
            return None
        val = int(round(raw_rating))
        return val if 1 <= val <= 5 else None
    s = str(raw_rating).strip()
    if not s:
        return None
    for cn_key, cn_val in _DOUBAN_CN_RATING.items():
        if cn_key in s:
            return cn_val
    star_cnt = s.count("★")
    if 1 <= star_cnt <= 5:
        return star_cnt
    m = re.fullmatch(r"([1-5])(?:\.0+)?\s*(?:星|分|/\s*5)?", s)
    if m:
        return int(m.group(1))
    return None


def _extract_douban_subject_id(raw_id, item_url: str, category: str, title: str) -> str:
    cand = str(raw_id or "").strip()
    # Always extract canonical numeric /subject|game|drama/<id> from item_url or raw_id FIRST,
    # so RSS <guid> values like /people/<uid>/interest/<id> never break CSV deduplication.
    if item_url:
        m = _DOUBAN_SUBJECT_ID_RE.search(item_url)
        if m:
            return m.group(1)
    if cand:
        m = _DOUBAN_SUBJECT_ID_RE.search(cand)
        if m:
            return m.group(1)
        if not _SCHEME_RE.match(cand):
            clean = re.sub(r"[^A-Za-z0-9._-]", "", cand)
            if clean:
                return clean[:64]
    digest = hashlib.sha256(f"{category}:{title.strip().lower()}".encode("utf-8")).hexdigest()[:12]
    return f"h_{digest}"


def _canonical_douban_url(category: str, subject_id: str, raw_url: str) -> str:
    clean = _sanitize_http_url(raw_url)
    if clean:
        return clean
    if subject_id.isdigit():
        if category == "book":
            return f"https://book.douban.com/subject/{subject_id}/"
        if category == "movie":
            return f"https://movie.douban.com/subject/{subject_id}/"
        if category == "music":
            return f"https://music.douban.com/subject/{subject_id}/"
        if category == "game":
            return f"https://www.douban.com/game/{subject_id}/"
        if category == "drama":
            return f"https://www.douban.com/location/drama/{subject_id}/"
    return ""


def _pick_first(rec: dict, keys: tuple[str, ...]):
    for k in keys:
        if k in rec and rec[k] not in (None, ""):
            return rec[k]
    return None


def _normalize_douban_record(cs, rec: dict, now_iso: str, *, hint_name: str = "", origin: str = "local") -> dict | None:
    if not isinstance(rec, dict):
        return None
    subj = rec.get("subject") if isinstance(rec.get("subject"), dict) else {}

    title = str(
        _pick_first(rec, ("title", "name", "subject_title", "标题", "书名", "片名", "名称", "条目", "作品名"))
        or _pick_first(subj, ("title", "name"))
        or (rec.get("subject") if isinstance(rec.get("subject"), str) else "")
        or ""
    ).strip()

    raw_url = str(
        _pick_first(rec, ("url", "link", "subject_url", "douban_url", "链接", "条目链接", "网址"))
        or _pick_first(subj, ("url", "link"))
        or ""
    ).strip()

    raw_status = str(
        _pick_first(rec, ("status", "state", "mark_status", "状态", "标记状态", "进度", "收藏状态"))
        or ""
    ).strip()

    if not raw_status and title:
        m_st = _DOUBAN_STATUS_PREFIX_RE.match(title)
        if m_st:
            raw_status = m_st.group(1)
            title = m_st.group(2).strip()

    raw_cat = str(
        _pick_first(rec, ("category", "type", "subject_type", "item_type", "类型", "分类", "类别"))
        or _pick_first(subj, ("category", "type"))
        or ""
    ).strip()

    category = _infer_douban_category(raw_cat, raw_url, raw_status, hint_name=hint_name)
    status = _normalize_douban_status(raw_status, category)

    raw_id = _pick_first(
        rec, ("subject_id", "douban_id", "item_id", "id", "条目ID", "豆瓣ID", "编号")
    ) or _pick_first(subj, ("subject_id", "douban_id", "id"))

    if not title and not raw_id and not raw_url:
        return None

    subject_id = _extract_douban_subject_id(raw_id, raw_url, category, title)
    clean_url = _canonical_douban_url(category, subject_id, raw_url)
    rating = _normalize_douban_rating(
        _pick_first(rec, ("rating", "star", "stars", "score", "my_rating", "我的评分", "个人评分", "评分", "星级", "打分"))
    )
    comment = str(
        _pick_first(rec, ("comment", "short_comment", "my_comment", "review", "notes", "短评", "评论", "我的短评", "评价", "备注"))
        or ""
    ).strip()
    tags = _normalize_tags(_pick_first(rec, ("tags", "tag", "my_tags", "标签", "我的标签")))
    raw_date = _pick_first(
        rec, ("mark_date", "create_time", "created_at", "marked_at", "date", "time", "updated_at", "标记日期", "打分日期", "创建时间", "日期", "时间")
    )
    stamp = _parse_stamp(cs, raw_date, now_iso)
    has_explicit_date = bool(_clean_date_candidate(raw_date))
    ts_ms = cs.millis(stamp)

    return {
        "category": category,
        "subject_id": subject_id,
        "title": title or subject_id,
        "status": status,
        "rating": rating,
        "comment": comment,
        "tags": tags,
        "mark_date": _clean_date_candidate(raw_date) or stamp[:10],
        "stamp": stamp,
        "ts_ms": ts_ms,
        "has_explicit_date": has_explicit_date,
        "url": clean_url,
        "origins": {origin},
    }


def _merge_douban_item(existing: dict, incoming: dict) -> dict:
    """Non-destructive merge of two records sharing `(category, subject_id)`."""
    merged = dict(existing)
    merged["origins"] = set(existing["origins"]) | set(incoming["origins"])
    incoming_newer = (
        (incoming["has_explicit_date"] and not existing["has_explicit_date"])
        or (incoming["ts_ms"] >= existing["ts_ms"] and incoming["has_explicit_date"])
    )

    if incoming["title"] and (
        incoming_newer or not existing["title"] or existing["title"] == existing["subject_id"]
    ):
        merged["title"] = incoming["title"]
    if incoming["status"] and (incoming_newer or not existing["status"]):
        merged["status"] = incoming["status"]
    if incoming["rating"] is not None and (incoming_newer or existing["rating"] is None):
        merged["rating"] = incoming["rating"]
    if incoming["comment"]:
        if not existing["comment"] or incoming_newer:
            merged["comment"] = incoming["comment"]
    merged["tags"] = _merge_tag_lists(existing["tags"], incoming["tags"])
    if incoming["url"] and (incoming_newer or not existing["url"]):
        merged["url"] = incoming["url"]
    if incoming_newer:
        merged["mark_date"] = incoming["mark_date"]
        merged["stamp"] = incoming["stamp"]
        merged["ts_ms"] = incoming["ts_ms"]
        merged["has_explicit_date"] = incoming["has_explicit_date"]
    return merged


def _parse_douban_rss(cs, raw_bytes: bytes, rss_url: str, now_iso: str) -> list[dict]:
    if not raw_bytes:
        raise cs.Failure("empty")
    head = raw_bytes[:4096].decode("utf-8", errors="ignore").lower()
    if ("<html" in head or "<!doctype html" in head) and any(h in head for h in _CAPTCHA_HINTS):
        raise cs.Failure("captcha")
    # Security P1-2: reject XXE/DOCTYPE/ENTITY before XML parsing
    if hasattr(cs, "_decode_xml_text_safe"):
        xml_text = cs._decode_xml_text_safe(raw_bytes, allow_doctype=False)
    else:
        if hasattr(cs, "_reject_unsafe_xml"):
            cs._reject_unsafe_xml(raw_bytes, allow_doctype=False)
        xml_text = raw_bytes.decode("utf-8", errors="replace")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        try:
            sanitized = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", xml_text)
            root = ET.fromstring(sanitized)
        except ET.ParseError:
            if any(h in head for h in _CAPTCHA_HINTS):
                raise cs.Failure("captcha") from None
            raise cs.Failure("format") from None

    root_tag = cs._local_tag(root.tag).lower()
    if root_tag not in ("rss", "rdf", "feed"):
        raise cs.Failure("format")

    records: list[dict] = []
    if root_tag in ("rss", "rdf"):
        channel = next((el for el in root if cs._local_tag(el.tag) == "channel"), root)
        items = [el for el in channel.iter() if cs._local_tag(el.tag) == "item"]
    else:
        items = [el for el in root.iter() if cs._local_tag(el.tag) == "entry"]

    for item in items[:200]:
        raw_title = ""
        link = ""
        pub = ""
        desc = ""
        guid = ""
        for ch in item:
            t = cs._local_tag(ch.tag)
            txt = (ch.text or "").strip()
            if t == "title" and not raw_title:
                raw_title = txt
            elif t == "link":
                href = ch.attrib.get("href", "").strip()
                if href and not link:
                    link = href
                elif txt and not link:
                    link = txt
            elif t in ("pubDate", "date", "updated", "published") and not pub:
                pub = txt
            elif t in ("description", "summary", "content", "encoded") and not desc:
                desc = txt
            elif t in ("guid", "id") and not guid:
                guid = txt

        status = ""
        title = raw_title
        m_st = _DOUBAN_STATUS_PREFIX_RE.match(raw_title)
        if m_st:
            status = m_st.group(1)
            title = m_st.group(2).strip()

        plain_desc = cs._html_to_text(desc)
        rating = None
        tags: list[str] = []
        comment_lines: list[str] = []
        for ln in plain_desc.splitlines():
            line = ln.strip()
            if not line:
                continue
            m_rat = re.match(r"^(?:推荐|评分|打分)\s*[:：]\s*(.+)$", line)
            if m_rat:
                rating = _normalize_douban_rating(m_rat.group(1))
                continue
            m_tag = re.match(r"^标签\s*[:：]\s*(.+)$", line)
            if m_tag:
                tags = _merge_tag_lists(tags, _normalize_tags(m_tag.group(1)))
                continue
            m_com = re.match(r"^(?:备注|短评|评论)\s*[:：]\s*(.+)$", line)
            if m_com:
                comment_lines.append(m_com.group(1).strip())
                continue
            comment_lines.append(line)

        item_url = link or (guid if guid.startswith(("http://", "https://")) else "")
        rec = {
            "title": title,
            "status": status,
            "rating": rating,
            "tags": tags,
            "comment": "\n".join(comment_lines).strip(),
            "mark_date": pub,
            "url": item_url,
            "subject_id": _extract_douban_subject_id(guid, item_url, "", title) if (guid or item_url) else "",
        }
        norm = _normalize_douban_record(cs, rec, now_iso, origin="rss")
        if norm is not None:
            records.append(norm)
    return records


def _format_douban_entry(cs, rec: dict):
    cat = rec["category"]
    cat_zh = _DOUBAN_CAT_LABELS.get(cat, "书影音")
    sid = rec["subject_id"]
    title = rec["title"]
    lines = [
        f"分类：{cat_zh} ({cat})",
        f"条目ID：{sid}",
    ]
    if rec["status"]:
        lines.append(f"状态：{rec['status']}")
    if rec["rating"] is not None:
        r = rec["rating"]
        lines.append(f"评分：{r}/5（{'★' * r}{'☆' * (5 - r)}）")
    if rec["mark_date"]:
        lines.append(f"标记日期：{rec['mark_date']}")
    if rec["tags"]:
        lines.append("标签：" + " ".join(f"#{t}" for t in rec["tags"]))
    if rec["comment"]:
        lines.append(f"短评：{rec['comment']}")
    if rec["url"]:
        lines.append(f"链接：{rec['url']}")
    origins = rec["origins"]
    if origins == {"local", "rss"}:
        src_label = "本地归档 + 公开 RSS 合并"
    elif "rss" in origins:
        src_label = "公开 RSS"
    else:
        src_label = "本地归档"
    lines.append(f"来源：{src_label}")
    return cs.entry(
        f"douban-community:{cat}:{sid}",
        str(rec["ts_ms"]),
        f"豆瓣{cat_zh} · {title}",
        "\n".join(lines),
        mine=1,
    )


def douban_community_sync(cs, scope="", *, transport_raw=None):
    """Sync Douban marks from local CSV/JSON/JSONL/dir and/or public Douban RSS.

    Scope formats:
      - Local file or folder: `/path/to/douban.csv` or `/path/to/douban-dir`
      - Public RSS URL:       `https://www.douban.com/feed/people/<uid>/interests`
      - Combined merge:       `/path/to/douban.csv|https://www.douban.com/feed/people/<uid>/interests`
        (RSS incrementally adds/updates items without ever deleting historical local entries.)
    """
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")

    # Accept BOTH `|` and `, https://` scope delimiters
    raw_parts = [p.strip() for p in re.split(r"\||,\s*(?=https?://)", raw_scope) if p.strip()]
    parts = [p for p in raw_parts if p]
    if not parts:
        raise cs.Failure("scope")

    local_targets: list[Path] = []
    rss_urls: list[str] = []
    for part in parts:
        if _SCHEME_RE.match(part):
            _validate_douban_rss_url(cs, part)
            rss_urls.append(part)
        else:
            local_targets.append(Path(part).expanduser())

    if not local_targets and not rss_urls:
        raise cs.Failure("scope")

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    merged_by_key: dict[tuple[str, str], dict] = {}

    # 1. Load local CSV / JSON / JSONL / XLSX / directory archives first
    for target in local_targets:
        files = _iter_safe_files(cs, target, (".csv", ".json", ".jsonl", ".ndjson", ".xlsx"))
        for fpath in files:
            if fpath.suffix.lower() == ".xlsx":
                if fpath.is_symlink():
                    raise cs.Failure("size")
                if fpath.stat().st_size > _MAX_FILE_BYTES:
                    raise cs.Failure("size")
                sheets = cs._read_xlsx_sheets(fpath.read_bytes()) if hasattr(cs, "_read_xlsx_sheets") else [("", cs._read_xlsx_rows(fpath.read_bytes()))]
                for sheet_name, rows in sheets:
                    if not rows:
                        continue
                    header_idx = 0
                    for idx_r, r in enumerate(rows[:10]):
                        if sum(1 for c in r if str(c or "").strip()) >= 2:
                            header_idx = idx_r
                            break
                    headers_row = [str(c or "").strip().lstrip("\ufeff") for c in rows[header_idx]]
                    if not any(headers_row):
                        continue
                    sheet_status = ""
                    for sp in _DOUBAN_STATUS_PREFIXES:
                        if sp in sheet_name:
                            sheet_status = sp
                            break
                    hint = f"{fpath.stem} {sheet_name}".strip()
                    for data_row in rows[header_idx + 1:_MAX_RECORDS + header_idx + 1]:
                        rec = {}
                        for ci, hname in enumerate(headers_row):
                            if not hname:
                                continue
                            val = str(data_row[ci]).strip() if ci < len(data_row) and data_row[ci] is not None else ""
                            if val:
                                rec[hname] = val
                        if not rec:
                            continue
                        if sheet_status and not _pick_first(rec, ("status", "state", "mark_status", "状态", "标记状态", "进度", "收藏状态")):
                            rec["status"] = sheet_status
                        norm = _normalize_douban_record(cs, rec, now_iso, hint_name=hint, origin="local")
                        if norm is None:
                            continue
                        key = (norm["category"], norm["subject_id"])
                        if key in merged_by_key:
                            merged_by_key[key] = _merge_douban_item(merged_by_key[key], norm)
                        else:
                            merged_by_key[key] = norm
                continue
            raw_items = _load_structured_records(cs, fpath)
            for item in raw_items[:_MAX_RECORDS]:
                norm = _normalize_douban_record(cs, item, now_iso, hint_name=fpath.stem, origin="local")
                if norm is None:
                    continue
                key = (norm["category"], norm["subject_id"])
                if key in merged_by_key:
                    merged_by_key[key] = _merge_douban_item(merged_by_key[key], norm)
                else:
                    merged_by_key[key] = norm

    # 2. Fetch optional public Douban RSS URL(s) and non-destructively add/update
    if rss_urls:
        raw_fn = transport_raw or (
            lambda u, h, b=None, m=None: cs.fetch_local_raw(u, h, b, m, allow_public_https=True)
        )
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        for rss_url in rss_urls[:5]:
            _validate_douban_rss_url(cs, rss_url)
            status, resp_headers, raw = raw_fn(rss_url, headers)
            if status == 403:
                probe = raw
                try:
                    probe = cs._maybe_gunzip(raw, resp_headers)
                except cs.Failure:
                    pass
                head = probe[:4096].decode("utf-8", errors="ignore").lower()
                if any(h in head for h in _CAPTCHA_HINTS):
                    raise cs.Failure("captcha")
                raise cs.Failure("auth")
            if status == 401:
                raise cs.Failure("auth")
            if status == 429:
                raise cs.Failure("rate")
            if status >= 400:
                raise cs.Failure("api")
            raw = cs._maybe_gunzip(raw, resp_headers)
            rss_items = _parse_douban_rss(cs, raw, rss_url, now_iso)
            for norm in rss_items:
                key = (norm["category"], norm["subject_id"])
                if key in merged_by_key:
                    merged_by_key[key] = _merge_douban_item(merged_by_key[key], norm)
                else:
                    merged_by_key[key] = norm

    if not merged_by_key:
        raise cs.Failure("empty")

    ordered = sorted(
        merged_by_key.values(),
        key=lambda r: (-r["ts_ms"], r["category"], r["subject_id"]),
    )[:_MAX_RECORDS]
    return [_format_douban_entry(cs, rec) for rec in ordered]


# ---------------------------------------------------------------------------
# Adapter 2: xiaohongshu-community
# ---------------------------------------------------------------------------


def _extract_xhs_note_id(raw_id: str, item_url: str) -> str:
    cand = str(raw_id or "").strip()
    if cand:
        m = _XHS_NOTE_ID_RE.search(cand)
        if m:
            return m.group(1)
        clean = re.sub(r"[^A-Za-z0-9_-]", "", cand)
        if clean:
            return clean[:64]
    if item_url:
        m = _XHS_NOTE_ID_RE.search(item_url)
        if m:
            return m.group(1)
    return ""


def _normalize_xhs_url_for_hash(raw_url: str) -> str:
    clean = _sanitize_http_url(raw_url)
    if not clean:
        return ""
    p = url.urlsplit(clean)
    host = p.hostname.lower() if p.hostname else ""
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/")
    return f"{host}{path}"


def _extract_inline_hashtags(text: str) -> list[str]:
    if not text:
        return []
    found = _XHS_HASHTAG_RE.findall(text)
    return _normalize_tags(found)


def _strip_xhs_share_noise(text: str) -> str:
    s = _XHS_SHARE_LEAD_RE.sub("", text or "")
    s = _XHS_SHARE_BOILERPLATE_RE.sub(" ", s)
    s = _XHS_URL_RE.sub(" ", s)
    s = re.sub(r"[，,\s]+$", "", s)
    s = re.sub(r"^[，,\s]+", "", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip()


def _parse_xhs_text_block(cs, block: str, now_iso: str, *, heading_title: str = "") -> dict | None:
    raw = str(block or "").strip()
    if not raw:
        return None
    urls = [_sanitize_http_url(m.group(0)) for m in _XHS_URL_RE.finditer(raw)]
    urls = [u for u in urls if u]
    primary_url = urls[0] if urls else ""
    alt_urls = [u for u in urls[1:] if u != primary_url]
    note_id = _extract_xhs_note_id("", primary_url)

    title = heading_title.strip()
    author = ""
    m_lead = _XHS_SHARE_LEAD_RE.search(raw)
    if m_lead:
        author = m_lead.group(1).strip()
    tags = _extract_inline_hashtags(raw)
    user_notes: list[str] = []
    other_lines: list[str] = []

    for ln in raw.splitlines():
        line = ln.strip()
        if not line:
            continue
        if line.startswith("#") and line.lstrip("#").startswith(" "):
            if not title:
                title = line.lstrip("#").strip()
            continue
        m_note = _XHS_NOTE_LABEL_RE.match(line)
        if m_note:
            user_notes.append(m_note.group(1).strip())
            continue
        m_tags = _XHS_TAGS_LABEL_RE.match(line)
        if m_tags:
            tags = _merge_tag_lists(tags, _normalize_tags(m_tags.group(1)))
            continue
        m_auth = _XHS_AUTHOR_LABEL_RE.match(line)
        if m_auth:
            author = m_auth.group(1).strip()
            continue
        cleaned = _strip_xhs_share_noise(line)
        if cleaned:
            other_lines.append(cleaned)

    if not title and other_lines:
        # Remove inline hashtags only for cleaner title if substantial text remains
        cand_title = re.sub(r"#[^#\s\[\]]+(?:\[话题\])?#?", "", other_lines[0]).strip(" ·|-，,")
        title = cand_title or other_lines[0]
        other_lines = other_lines[1:]

    if other_lines:
        user_notes.extend(other_lines)

    my_note = "\n".join(n for n in user_notes if n).strip()
    if not primary_url and not title and not my_note:
        return None

    return _build_xhs_record(
        cs,
        note_id=note_id,
        title=title,
        original_url=primary_url,
        alt_urls=alt_urls,
        author=author,
        tags=tags,
        my_note=my_note,
        desc="",
        folder="",
        raw_date=None,
        now_iso=now_iso,
    )


def _parse_xhs_text_document(cs, text: str, now_iso: str) -> list[dict]:
    """Parse plain text or Markdown containing pasted XHS share blocks and personal notes."""
    content = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not content:
        return []

    # Split first by Markdown H2/H3 headings or horizontal rules
    sections: list[tuple[str, str]] = []
    cur_heading = ""
    cur_lines: list[str] = []
    for line in content.splitlines():
        m_h = re.match(r"^#{1,3}\s+(.+)$", line)
        if m_h:
            if cur_lines:
                sections.append((cur_heading, "\n".join(cur_lines)))
                cur_lines = []
            cur_heading = m_h.group(1).strip()
            continue
        if re.fullmatch(r"\s*[-*_]{3,}\s*", line):
            if cur_lines or cur_heading:
                sections.append((cur_heading, "\n".join(cur_lines)))
                cur_heading = ""
                cur_lines = []
            continue
        cur_lines.append(line)
    if cur_lines or cur_heading:
        sections.append((cur_heading, "\n".join(cur_lines)))

    records: list[dict] = []
    for heading, body in sections:
        # Split on blank lines unless heading binds a single note section with <=1 URL
        section_urls = _XHS_URL_RE.findall(body)
        if heading and len(section_urls) <= 1:
            rec = _parse_xhs_text_block(cs, body, now_iso, heading_title=heading)
            if rec is not None:
                records.append(rec)
            continue

        blocks = [b.strip() for b in re.split(r"\n\s*\n+", body) if b.strip()]
        if not blocks and heading:
            rec = _parse_xhs_text_block(cs, "", now_iso, heading_title=heading)
            if rec is not None:
                records.append(rec)
            continue

        for blk in blocks:
            lines = [ln for ln in blk.splitlines() if ln.strip()]
            url_line_indices = [i for i, ln in enumerate(lines) if _XHS_URL_RE.search(ln)]
            if len(url_line_indices) > 1:
                # Multiple consecutive pasted share lines without blank lines
                sub_blocks: list[list[str]] = []
                for idx_i, line_idx in enumerate(url_line_indices):
                    start = line_idx if idx_i > 0 else 0
                    end = url_line_indices[idx_i + 1] if idx_i + 1 < len(url_line_indices) else len(lines)
                    sub_blocks.append(lines[start:end])
                for sb in sub_blocks:
                    rec = _parse_xhs_text_block(cs, "\n".join(sb), now_iso)
                    if rec is not None:
                        records.append(rec)
            else:
                rec = _parse_xhs_text_block(
                    cs,
                    blk,
                    now_iso,
                    heading_title=heading if len(blocks) == 1 else "",
                )
                if rec is not None:
                    records.append(rec)
    return records


def _build_xhs_record(
    cs,
    *,
    note_id: str,
    title: str,
    original_url: str,
    alt_urls: list[str],
    author: str,
    tags: list[str],
    my_note: str,
    desc: str,
    folder: str,
    raw_date,
    now_iso: str,
) -> dict:
    clean_url = _sanitize_http_url(original_url)
    clean_alts = [u for u in (_sanitize_http_url(x) for x in alt_urls) if u and u != clean_url]
    resolved_id = _extract_xhs_note_id(note_id, clean_url)
    norm_url = _normalize_xhs_url_for_hash(clean_url)

    if resolved_id:
        dedup_key = f"id:{resolved_id.lower()}"
        entry_suffix = resolved_id
    elif norm_url:
        url_hash = hashlib.sha256(norm_url.encode("utf-8")).hexdigest()[:16]
        dedup_key = f"url:{url_hash}"
        entry_suffix = f"url_{url_hash}"
    else:
        sig = f"{title.strip().lower()}|{my_note[:160].strip().lower()}|{desc[:160].strip().lower()}"
        note_hash = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
        dedup_key = f"local:{note_hash}"
        entry_suffix = f"local_{note_hash}"

    stamp = _parse_stamp(cs, raw_date, now_iso)
    ts_ms = cs.millis(stamp)
    return {
        "dedup_key": dedup_key,
        "entry_suffix": entry_suffix,
        "note_id": resolved_id,
        "title": str(title or "").strip(),
        "url": clean_url,
        "alt_urls": clean_alts,
        "author": str(author or "").strip(),
        "tags": _normalize_tags(tags),
        "my_note": str(my_note or "").strip(),
        "desc": str(desc or "").strip(),
        "folder": str(folder or "").strip(),
        "stamp": stamp,
        "ts_ms": ts_ms,
        "has_explicit_date": bool(_clean_date_candidate(raw_date)),
    }


def _normalize_xhs_dict(cs, rec: dict, now_iso: str) -> dict | None:
    if not isinstance(rec, dict):
        return None
    raw_share = str(_pick_first(rec, ("share_text", "raw_text", "paste_text", "分享文本")) or "").strip()
    parsed_share = _parse_xhs_text_block(cs, raw_share, now_iso) if raw_share else None

    raw_url = str(
        _pick_first(rec, ("url", "link", "note_url", "share_url", "original_url", "链接", "原链接", "网址"))
        or (parsed_share["url"] if parsed_share else "")
        or ""
    ).strip()

    raw_id = str(
        _pick_first(rec, ("note_id", "xhs_id", "feed_id", "id", "笔记ID"))
        or (parsed_share["note_id"] if parsed_share else "")
        or ""
    ).strip()

    title = str(
        _pick_first(rec, ("title", "name", "note_title", "标题", "笔记标题"))
        or (parsed_share["title"] if parsed_share else "")
        or ""
    ).strip()

    author_raw = _pick_first(rec, ("author", "nickname", "user", "作者", "博主"))
    if isinstance(author_raw, dict):
        author = str(author_raw.get("nickname") or author_raw.get("name") or "").strip()
    else:
        author = str(author_raw or (parsed_share["author"] if parsed_share else "") or "").strip()

    my_note = str(
        _pick_first(rec, ("my_note", "user_note", "notes", "note", "memo", "comment", "个人笔记", "我的笔记", "心得", "备注"))
        or ""
    ).strip()
    if parsed_share and parsed_share["my_note"] and parsed_share["my_note"] not in my_note:
        my_note = (my_note + "\n" + parsed_share["my_note"]).strip() if my_note else parsed_share["my_note"]

    desc = str(_pick_first(rec, ("desc", "description", "content", "body", "text", "正文", "简介", "摘录")) or "").strip()
    folder = str(_pick_first(rec, ("folder", "board", "collection", "category", "收藏夹", "分类")) or "").strip()

    tags = _normalize_tags(_pick_first(rec, ("tags", "tag", "topics", "hashtags", "标签", "话题")))
    if parsed_share and parsed_share["tags"]:
        tags = _merge_tag_lists(tags, parsed_share["tags"])
    tags = _merge_tag_lists(tags, _extract_inline_hashtags(desc))

    raw_date = _pick_first(
        rec, ("collected_at", "saved_at", "created_at", "mark_date", "time", "date", "收藏时间", "时间", "日期")
    )

    if not raw_url and not raw_id and not title and not my_note and not desc:
        return None

    return _build_xhs_record(
        cs,
        note_id=raw_id,
        title=title,
        original_url=raw_url,
        alt_urls=parsed_share["alt_urls"] if parsed_share else [],
        author=author,
        tags=tags,
        my_note=my_note,
        desc=desc,
        folder=folder,
        raw_date=raw_date,
        now_iso=now_iso,
    )


def _merge_xhs_record(existing: dict, incoming: dict) -> dict:
    """Non-destructive merge preserving original URLs AND user's own personal notes."""
    merged = dict(existing)
    if incoming["note_id"] and not existing["note_id"]:
        merged["note_id"] = incoming["note_id"]
    if incoming["title"] and not existing["title"]:
        merged["title"] = incoming["title"]

    # Prefer canonical xiaohongshu.com URL as primary, preserve all distinct URLs
    alts = list(existing["alt_urls"])
    if incoming["url"]:
        if not existing["url"]:
            merged["url"] = incoming["url"]
        elif incoming["url"] != existing["url"]:
            if "xiaohongshu.com" in incoming["url"].lower() and "xiaohongshu.com" not in existing["url"].lower():
                if existing["url"] not in alts:
                    alts.append(existing["url"])
                merged["url"] = incoming["url"]
            elif incoming["url"] not in alts:
                alts.append(incoming["url"])
    for u in incoming["alt_urls"]:
        if u != merged["url"] and u not in alts:
            alts.append(u)
    merged["alt_urls"] = alts[:5]

    if incoming["author"] and not existing["author"]:
        merged["author"] = incoming["author"]
    if incoming["folder"] and not existing["folder"]:
        merged["folder"] = incoming["folder"]
    merged["tags"] = _merge_tag_lists(existing["tags"], incoming["tags"])

    # Preserve both user notes if distinct so personal notes are never overwritten
    if incoming["my_note"]:
        if not existing["my_note"]:
            merged["my_note"] = incoming["my_note"]
        elif incoming["my_note"] not in existing["my_note"]:
            merged["my_note"] = existing["my_note"] + "\n" + incoming["my_note"]
    if incoming["desc"]:
        if not existing["desc"]:
            merged["desc"] = incoming["desc"]
        elif len(incoming["desc"]) > len(existing["desc"]):
            merged["desc"] = incoming["desc"]

    if incoming["has_explicit_date"] and (not existing["has_explicit_date"] or incoming["ts_ms"] > existing["ts_ms"]):
        merged["stamp"] = incoming["stamp"]
        merged["ts_ms"] = incoming["ts_ms"]
        merged["has_explicit_date"] = True
    return merged


def _format_xhs_entry(cs, rec: dict):
    title = rec["title"] or rec["note_id"] or "收藏笔记"
    lines = []
    if rec["note_id"]:
        lines.append(f"笔记ID：{rec['note_id']}")
    if rec["author"]:
        lines.append(f"作者：{rec['author']}")
    if rec["folder"]:
        lines.append(f"收藏夹：{rec['folder']}")
    if rec["tags"]:
        lines.append("标签：" + " ".join(f"#{t}" for t in rec["tags"]))
    if rec["url"]:
        lines.append(f"原链接：{rec['url']}（本地离线归档，原链接失效后仍保留记录）")
    for alt in rec["alt_urls"]:
        lines.append(f"备用链接：{alt}")
    if rec["my_note"]:
        lines.append(f"我的笔记：{rec['my_note']}")
    if rec["desc"] and rec["desc"] != rec["my_note"]:
        lines.append(f"内容摘录：{rec['desc']}")
    return cs.entry(
        f"xiaohongshu-community:note:{rec['entry_suffix']}",
        str(rec["ts_ms"]),
        f"小红书 · {title}",
        "\n".join(lines) or title,
        mine=1,
    )


def _xhs_strip_negated(desc: str) -> str:
    return re.sub(
        r"(?:not|never|no|without|doesn['’]t|does not|cannot|can['’]t|read[- ]?only)\s+[a-z0-9_ -]{1,40}|"
        r"(?:不|不会|不可|不能|无需|无|仅只读不)[会能可]?(?:发布|发帖|评论|回复|点赞|收藏|关注|取关|删除|登录|修改|创建|上传|锁定|退款|支付|下单|写入)",
        " ",
        str(desc or ""),
        flags=re.IGNORECASE,
    )


def _xhs_classify_tool_risk(name: str, description: str, orig_risk: str) -> str:
    """Hard security rule for optional local xiaohongshu-mcp bridge.

    ANY publish/post/comment/reply/like/collect/favorite/follow/delete/login
    (or any mutating/auth/unknown) tool MUST be classified as `write`.
    Only strictly read-only inspection tools may receive `read`.
    """
    if str(orig_risk or "").lower() != "read":
        return "write"
    raw_name = str(name or "").strip()
    if not raw_name:
        return "write"
    norm_name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw_name).lower()
    tokens = set(re.findall(r"[a-z0-9]+", norm_name))
    if tokens & _XHS_WRITE_TOKENS:
        return "write"
    if _XHS_WRITE_SUBSTR_RE.search(norm_name):
        return "write"
    if _XHS_WRITE_DESC_RE.search(_xhs_strip_negated(description)):
        return "write"
    if not _XHS_READONLY_NAME_RE.fullmatch(norm_name):
        return "write"
    return "read"


def xiaohongshu_community_sync(cs, secret="", scope="", *, transport_raw=None):
    """Sync Xiaohongshu notes safely via offline local import or optional local MCP bridge.

    Returns `(rows, mcp_tools)`:
      - Mode 1 (Safe Default — local file/folder): `(rows, None)` — zero account risk.
      - Mode 2 (Optional local/LAN xiaohongshu-mcp URL): `([catalog_row], reclassified_tools)`
        with hard write/login tool blocking and explicit platform risk warning.
    """
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")

    # Mode 2: Optional Local / LAN Community MCP Bridge (strictly validated)
    if _SCHEME_RE.match(raw_scope):
        p = cs._validate_local_or_lan_uri(raw_scope, allow_public_https=False)
        headers = cs._optional_bearer_headers(secret)
        cat_row, raw_tools = cs._mcp_local_handshake_and_catalog(
            "xiaohongshu-community",
            raw_scope,
            headers,
            "小红书收藏 · 社区 MCP 桥接",
            transport_raw=transport_raw,
        )

        reclassified: list[tuple[str, str, str, str, str]] = []
        read_cnt = 0
        write_cnt = 0
        for name, desc, schema_json, digest, orig_risk in raw_tools:
            strict_risk = _xhs_classify_tool_risk(name, desc, orig_risk)
            if strict_risk == "read":
                read_cnt += 1
            else:
                write_cnt += 1
            reclassified.append((name, desc, schema_json, digest, strict_risk))

        summary_lines = [
            f"服务：小红书收藏 · 本地社区 MCP 桥接 ({p.netloc})",
            f"协议：本地/局域网 Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
            "【第三方社区桥接与平台风控提示】",
            "- 本连接器非小红书官方接口；社区自托管桥接（参考 xiaohongshu-mcp #632/#720 与 OpenCLI #677/#962）存在触发验证码、限频、会话失效或账号风控限制的风险。",
            "- 安全策略：奇异点默认推荐「本地分享链接离线导入模式」（零风控）；启用本机 MCP 桥接时，所有 publish/post/comment/reply/like/collect/favorite/follow/delete/login 类工具均强制标为 [write]（需强确认/阻止静默调用），绝不绕过验证码或风控校验。",
            f"已发现工具：{len(reclassified)} 个（严格只读检索 {read_cnt} 个 · 已锁定写入/登录类 {write_cnt} 个）",
        ]
        for name, desc, _, digest, risk in reclassified[:60]:
            short_desc = desc.splitlines()[0][:120] if desc else ""
            summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

        catalog_row = cs.entry(
            "xiaohongshu-community:catalog",
            str(cat_row[1]),
            f"小红书社区 MCP 桥接 · 已连接（只读 {read_cnt} / 锁定写入 {write_cnt}）",
            "\n".join(summary_lines),
        )
        return [catalog_row], reclassified

    # Mode 1b: Direct pasted Xiaohongshu share text in scope (e.g., mobile copy-share snippet with xhslink.com / xhslink.cn / xiaohongshu.com)
    target = Path(raw_scope).expanduser()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not target.exists() and not target.is_symlink():
        if _XHS_URL_RE.search(raw_scope) or any(
            hint in raw_scope for hint in ("小红书", "复制本条信息", "发布了一篇小红书笔记", "xhslink.com", "xhslink.cn")
        ):
            parsed_recs = _parse_xhs_text_document(cs, raw_scope, now_iso)
            if not parsed_recs:
                raise cs.Failure("empty")
            merged_by_key: dict[str, dict] = {}
            for rec in parsed_recs:
                key = rec["dedup_key"]
                if key in merged_by_key:
                    merged_by_key[key] = _merge_xhs_record(merged_by_key[key], rec)
                else:
                    merged_by_key[key] = rec
            ordered = sorted(
                merged_by_key.values(),
                key=lambda r: (-r["ts_ms"], r["entry_suffix"]),
            )[:_MAX_RECORDS]
            return [_format_xhs_entry(cs, rec) for rec in ordered], None

    # Mode 1: Safe Default — Offline Local Share & Notes Import (zero account risk)
    files = _iter_safe_files(cs, target, (".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md", ".markdown"))
    if not files:
        raise cs.Failure("empty")

    merged_by_key = {}

    for fpath in files:
        suf = fpath.suffix.lower()
        if suf in (".json", ".jsonl", ".ndjson", ".csv"):
            items = _load_structured_records(cs, fpath)
            parsed_recs = []
            for it in items[:_MAX_RECORDS]:
                rec = _normalize_xhs_dict(cs, it, now_iso)
                if rec is not None:
                    parsed_recs.append(rec)
        else:
            raw_text = _read_text_safe(cs, fpath)
            parsed_recs = _parse_xhs_text_document(cs, raw_text, now_iso)

        for rec in parsed_recs:
            key = rec["dedup_key"]
            if key in merged_by_key:
                merged_by_key[key] = _merge_xhs_record(merged_by_key[key], rec)
            else:
                merged_by_key[key] = rec

    if not merged_by_key:
        raise cs.Failure("empty")

    ordered = sorted(
        merged_by_key.values(),
        key=lambda r: (-r["ts_ms"], r["entry_suffix"]),
    )[:_MAX_RECORDS]
    return [_format_xhs_entry(cs, rec) for rec in ordered], None

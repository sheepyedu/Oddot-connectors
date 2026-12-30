"""Batch D2 staged Oddot media, content & fitness adapters (pure Python 3.12 stdlib).

Connectors (4):
  1. kuaishou           — User-shared Kuaishou video links/tags/notes & approved creator
                          OpenAPI JSON/CSV exports (zero archived scrapers).
  2. toutiao            — Mode 1: Personal shared Toutiao articles & reading notes (mine=1);
                          Mode 2: Optional public hot-news local MCP bridge (referencing
                          xiedeming/ai-news-mcp) or hot-board JSON strictly isolated (mine=0).
  3. keep-fitness       — Keep GPX 1.0/1.1 & workout summary CSV/JSON/JSONL parser with
                          strict GPS coordinate stripping, (local_date, duration_sec, type)
                          dedup, and zero distance fabrication.
  4. bilibili-community — Dual edition complementing bilibili-shelf: Mode 1 share watchlist
                          with (?p=, ?t=) episode/timestamp parsing & (bvid, page) dedup;
                          Mode 2 official bilibili/toy & approved creator OpenAPI exports.

Pure Python 3.12 stdlib only: must import cleanly under `python3.12 -I -S -B`.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import urllib.parse as url
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Catalog exports consumed by Exchange / connector_sources integration
# ---------------------------------------------------------------------------

EXTRA_HOSTS: set[str] = set()
CLOUD_SERVICES: tuple[str, ...] = ()
LOCAL_MCP_BRIDGES_ADD: tuple[str, ...] = ("toutiao",)
ALL_NEW_SERVICES: tuple[str, ...] = (
    "kuaishou",
    "toutiao",
    "keep-fitness",
    "bilibili-community",
)

ADAPTER_SPECS = [
    {
        "id": "kuaishou",
        "zh": "快手（分享收藏与创作者导出）",
        "en": "Kuaishou (Shares & Creator Export)",
        "scope_zh": "离线整理快手分享视频、个人标签与获批创作者 OpenAPI 导出",
        "scope_en": "Offline Kuaishou shared videos, tags & approved creator exports",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://open.kuaishou.com",
        "portal_zh": "查看快手开放平台与创作者权限说明",
        "portal_en": "Open Kuaishou Open Platform docs",
        "symbol": "video.badge.checkmark",
        "accent_group": "orange",
        "live_mcp": False,
        "upstream_refs": [
            "https://open.kuaishou.com",
        ],
        "kit_files": [
            "一键整理快手分享收藏.command",
            "sample-kuaishou.json",
        ],
        "summary_notes": (
            "Offline local adapter for user-shared Kuaishou video links/notes, personal tags, "
            "and approved creator OpenAPI JSON/CSV exports. Deduplicates by photo_id/work_id, "
            "warns clearly when creator OpenAPI scope is missing, and uses zero archived scrapers."
        ),
    },
    {
        "id": "toutiao",
        "zh": "今日头条（收藏备注与热榜桥）",
        "en": "Toutiao (Bookmarks & Hot Bridge)",
        "scope_zh": "个人分享文章与阅读备注导入，或可选本机只读公共热榜 MCP 桥接",
        "scope_en": "Personal shared articles/notes or optional local hot-news MCP bridge",
        "source_type": "local_import_or_local_mcp",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": True,
        "portal_url": "https://github.com/xiedeming/ai-news-mcp",
        "portal_zh": "查看社区 ai-news-mcp 热榜桥接说明",
        "portal_en": "View community ai-news-mcp bridge docs",
        "symbol": "newspaper.fill",
        "accent_group": "red",
        "live_mcp": True,
        "upstream_refs": [
            "https://github.com/xiedeming/ai-news-mcp",
        ],
        "kit_files": [
            "一键导入今日头条收藏与热榜.command",
            "sample-toutiao.json",
        ],
        "summary_notes": (
            "Mode 1 parses personal shared Toutiao articles/notes (mine=1, deduplicated by "
            "article_id/group_id). Mode 2 connects to an optional local/LAN read-only hot-news "
            "MCP bridge (referencing xiedeming/ai-news-mcp) or imports hot-board JSON strictly "
            "isolated from personal reading (mine=0, prefixed title, explicit fetched_at)."
        ),
    },
    {
        "id": "keep-fitness",
        "zh": "Keep 运动（去坐标 GPX 与摘要）",
        "en": "Keep Fitness (GPX & Summaries)",
        "scope_zh": "离线导入 Keep 运动 GPX 轨迹与摘要，自动剥离全部 GPS 经纬度",
        "scope_en": "Offline Keep GPX & workout summaries with GPS coordinates stripped",
        "source_type": "local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://www.gotokeep.com",
        "portal_zh": "了解 Keep 运动记录与 GPX 导出说明",
        "portal_en": "Learn about Keep workout & GPX exports",
        "symbol": "figure.run.circle.fill",
        "accent_group": "green",
        "live_mcp": False,
        "upstream_refs": [
            "https://www.topografix.com/gpx.asp",
            "https://www.gotokeep.com",
        ],
        "kit_files": [
            "一键导入Keep运动GPX与摘要.command",
            "sample-keep-fitness.gpx",
            "sample-keep-fitness.json",
        ],
        "summary_notes": (
            "Pure local parser for Keep GPX 1.0/1.1 files and CSV/JSON/JSONL workout summaries. "
            "Computes GPX distance via Haversine in memory only and strips all lat/lon trackpoints "
            "before output; deduplicates strictly by (local_date, duration_sec, workout_type) and "
            "never fabricates missing distances."
        ),
    },
    {
        "id": "bilibili-community",
        "zh": "B 站观看清单（分享与创作者版）",
        "en": "Bilibili Watchlist & Creator",
        "scope_zh": "导入 B 站分享链接（含分P/时间戳）与获批 bilibili/toy 创作者导出",
        "scope_en": "Import Bilibili share links (?p=&t=) & approved creator exports",
        "source_type": "community_local_import",
        "requires_secret": False,
        "optional_secret": False,
        "needs_scope": True,
        "portal_url": "https://github.com/bilibili/toy",
        "portal_zh": "查看官方 bilibili/toy 与创作者导出说明",
        "portal_en": "View official bilibili/toy & creator docs",
        "symbol": "play.rectangle.on.rectangle.fill",
        "accent_group": "blue",
        "live_mcp": False,
        "upstream_refs": [
            "https://github.com/bilibili/toy",
            "https://member.bilibili.com",
        ],
        "kit_files": [
            "一键整理B站观看清单(分享与创作者版).command",
            "sample-bilibili-community.json",
        ],
        "summary_notes": (
            "Complements bilibili-shelf (favorites folder dump). Mode 1 parses user-shared "
            "Bilibili links with ?p= episode and ?t= bookmark timestamp, deduplicating by "
            "(bvid, page). Mode 2 parses official bilibili/toy or approved creator OpenAPI "
            "video metrics JSON exports offline."
        ),
    },
]

# ---------------------------------------------------------------------------
# Limits & Shared Constants
# ---------------------------------------------------------------------------

_MAX_FILE_BYTES = 64 * 1024 * 1024
_MAX_TOTAL_DIR_BYTES = 64 * 1024 * 1024
_MAX_DIR_FILES = 200
_MAX_RECORDS = 5000

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_HASHTAG_RE = re.compile(r"#([^#\s\[\]()（）,，。;；]{1,40})(?:\[话题\])?#?")
_NOTE_LABEL_RE = re.compile(
    r"^(?:我的笔记|我的备注|个人笔记|个人备注|阅读备注|备注|笔记|心得|note|my\s*note|memo)\s*[:：]\s*(.+)$",
    re.IGNORECASE,
)
_TAGS_LABEL_RE = re.compile(r"^(?:个人标签|标签|话题|tags?)\s*[:：]\s*(.+)$", re.IGNORECASE)
_AUTHOR_LABEL_RE = re.compile(r"^(?:作者|创作者|UP主|up主|博主|媒体|来源|author|creator|up)\s*[:：]\s*(.+)$", re.IGNORECASE)
_TITLE_LABEL_RE = re.compile(r"^(?:标题|作品标题|文章标题|视频标题|title)\s*[:：]\s*(.+)$", re.IGNORECASE)
_DATE_LABEL_RE = re.compile(r"^(?:日期|时间|收藏时间|发布时间|date|time)\s*[:：]\s*(.+)$", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Shared Safe Local File, Encoding, Date & Text Helpers
# ---------------------------------------------------------------------------


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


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


def _iter_safe_files(cs, target: Path, allowed_exts: tuple[str, ...]) -> list[Path]:
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")
    if target.is_file():
        if target.suffix.lower() not in allowed_exts:
            raise cs.Failure("format")
        try:
            if target.stat().st_size > _MAX_FILE_BYTES:
                raise cs.Failure("size")
        except OSError:
            raise cs.Failure("scope") from None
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
                # Never follow symlinks inside directories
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
            if sz > _MAX_FILE_BYTES or total_bytes + sz > _MAX_TOTAL_DIR_BYTES:
                raise cs.Failure("size")
            total_bytes += sz
            files.append(child)
            if len(files) >= _MAX_DIR_FILES:
                break
    return files


def _read_csv_dicts(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    out: list[dict] = []
    for row in reader:
        cleaned = {
            str(k).strip().lstrip("\ufeff"): (str(v).strip() if v is not None else "")
            for k, v in row.items()
            if k is not None
        }
        if any(cleaned.values()):
            out.append(cleaned)
    return out


def _read_jsonl_dicts(cs, text: str) -> list[dict]:
    out: list[dict] = []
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


def _pick_first(rec: dict, keys: tuple[str, ...]):
    for k in keys:
        if k in rec:
            v = rec[k]
            if v is not None and (not isinstance(v, str) or v.strip()):
                return v
    # Case-insensitive fallback
    lower_map = {str(k).strip().lower(): v for k, v in rec.items()}
    for k in keys:
        lk = k.lower()
        if lk in lower_map:
            v = lower_map[lk]
            if v is not None and (not isinstance(v, str) or v.strip()):
                return v
    return None


def _normalize_tags(raw) -> list[str]:
    if raw is None:
        return []
    items: list[str] = []
    if isinstance(raw, (list, tuple, set)):
        for x in raw:
            if isinstance(x, dict):
                val = str(x.get("name") or x.get("tag") or x.get("title") or "").strip()
            else:
                val = str(x or "").strip()
            if val:
                items.extend(re.split(r"[,，;；/|\s]+", val))
    else:
        s = str(raw).strip()
        if s:
            items.extend(re.split(r"[,，;；/|\s]+", s))
    seen: set[str] = set()
    out: list[str] = []
    for t in items:
        clean = t.strip().lstrip("#").strip()
        if not clean or len(clean) > 40:
            continue
        lk = clean.lower()
        if lk not in seen:
            seen.add(lk)
            out.append(clean)
    return out[:30]


def _merge_tag_lists(a: list[str], b: list[str]) -> list[str]:
    seen = {t.lower() for t in a}
    out = list(a)
    for t in b:
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:30]


def _extract_inline_hashtags(text: str) -> list[str]:
    if not text:
        return []
    found = [m.group(1).strip() for m in _HASHTAG_RE.finditer(text)]
    return _normalize_tags(found)


def _sanitize_http_url(raw: str) -> str:
    s = str(raw or "").strip().strip("<>\"'")
    if not s:
        return ""
    s = s.rstrip(".,;:!?，。；：！？)）]】")
    p = url.urlsplit(s)
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        return ""
    return s


def _clean_date_candidate(raw) -> str:
    if raw is None or isinstance(raw, bool):
        return ""
    s = str(raw).strip()
    if not s or s == "0":
        return ""
    # Handle Chinese date formats like "2026年12月20日 08:30:00"
    m_cn = re.fullmatch(
        r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s+(\d{1,2}:\d{2}(?::\d{2})?))?",
        s,
    )
    if m_cn:
        y, mo, d, tm = m_cn.group(1), m_cn.group(2), m_cn.group(3), m_cn.group(4)
        base = f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        return f"{base}T{tm}" if tm else base
    # Handle "YYYY-MM-DD HH:MM:SS +0800"
    m_tz = re.fullmatch(
        r"(\d{4}[-/]\d{1,2}[-/]\d{1,2})[ T](\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*([+-]\d{2}):?(\d{2})?",
        s,
    )
    if m_tz:
        dp = m_tz.group(1).replace("/", "-")
        yp, mop, dap = dp.split("-")
        tp = m_tz.group(2)
        if len(tp.split(":")[0]) == 1:
            tp = "0" + tp
        tzh, tzm = m_tz.group(3), m_tz.group(4) or "00"
        return f"{int(yp):04d}-{int(mop):02d}-{int(dap):02d}T{tp}{tzh}:{tzm}"
    return s


def _parse_stamp(cs, raw_date, fallback_iso: str) -> str:
    cand = _clean_date_candidate(raw_date)
    if not cand:
        return fallback_iso
    return cs._safe_stamp(cand, fallback_iso)


def _file_mtime_iso(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
    except OSError:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _format_hms(total_sec: int) -> str:
    sec = max(0, int(total_sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def _safe_int(val) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return int(round(val))
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    try:
        f = float(s)
        if math.isnan(f) or math.isinf(f):
            return None
        return int(round(f))
    except ValueError:
        return None


def _safe_float(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("none", "null", "na", "n/a", "-", "--", "未记录"):
        return None
    try:
        f = float(s)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except ValueError:
        return None


def _split_text_blocks(text: str) -> list[str]:
    """Split markdown / plain text into logical item blocks."""
    raw = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    # Prefer blank-line or horizontal-rule separated blocks when present
    if "\n\n" in raw or re.search(r"^---\s*$", raw, flags=re.MULTILINE):
        chunks = re.split(r"\n\s*\n+|^---\s*$", raw, flags=re.MULTILINE)
        out = [c.strip() for c in chunks if c.strip()]
        if out:
            return out
    # Otherwise group labeled metadata lines (备注/标签/作者/标题/日期) with the preceding entry
    blocks: list[str] = []
    for raw_ln in raw.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        is_meta = bool(
            _NOTE_LABEL_RE.match(ln)
            or _TAGS_LABEL_RE.match(ln)
            or _AUTHOR_LABEL_RE.match(ln)
            or _TITLE_LABEL_RE.match(ln)
            or _DATE_LABEL_RE.match(ln)
        )
        if is_meta and blocks:
            blocks[-1] = blocks[-1] + "\n" + ln
        else:
            blocks.append(ln)
    return blocks


# ===========================================================================
# 1. Kuaishou Adapter (`kuaishou_sync`)
# ===========================================================================

_KS_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:www\.)?kuaishou\.com/(?:short-video|f|profile/[^/\s]+/short-video)/[A-Za-z0-9_-]+"
    r"|(?:m|c)\.kuaishou\.com/fw/photo/[A-Za-z0-9_-]+"
    r"|v\.kuaishou\.com/[A-Za-z0-9_-]+"
    r"|m\.chenzhongtech\.com/(?:fw/photo|s|f)/[A-Za-z0-9_-]+"
    r")(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.IGNORECASE,
)
_KS_WORK_ID_RE = re.compile(
    r"(?:"
    r"(?:kuaishou\.com|m\.chenzhongtech\.com)/(?:short-video|fw/photo|profile/[^/\s]+/short-video)/([A-Za-z0-9_-]{6,64})"
    r"|[?&](?:photoId|photo_id|workId|work_id|itemId)=([A-Za-z0-9_-]{6,64})"
    r")",
    re.IGNORECASE,
)
_KS_SHORT_CODE_RE = re.compile(r"(?:v\.kuaishou\.com|m\.chenzhongtech\.com/(?:s|f))/([A-Za-z0-9_-]{4,32})", re.IGNORECASE)
_KS_BOILERPLATE_RE = re.compile(
    r"(?:复制此消息[，,\s]*打开[【\[]?快手[】\]]?(?:App|APP)?(?:直接观看|查看)?[！!]?"
    r"|打开[【\[]?快手[】\]]?(?:App|APP)?(?:直接观看|查看)?[！!]?"
    r"|在快手[，,\s]*记录世界记录你[！!]?"
    r"|快手分享[：:\s]*)",
    re.IGNORECASE,
)
_KS_REQUIRED_CREATOR_SCOPES = frozenset(
    {
        "user_video_info",
        "user_video_list",
        "user_video_publish",
        "creator_video_read",
        "openapi_video_read",
    }
)


def _extract_kuaishou_ids(raw_id: str, clean_url: str) -> tuple[str, str]:
    """Return `(work_id, short_code)`."""
    work_id = str(raw_id or "").strip()
    short_code = ""
    if clean_url:
        m = _KS_WORK_ID_RE.search(clean_url)
        if m and not work_id:
            work_id = (m.group(1) or m.group(2) or "").strip()
        ms = _KS_SHORT_CODE_RE.search(clean_url)
        if ms:
            short_code = ms.group(1).strip()
    return work_id, short_code


def _detect_kuaishou_creator_scope_warning(payload: dict) -> str | None:
    """Detect missing approved creator OpenAPI scope and return clear guidance message."""
    if not isinstance(payload, dict):
        return None

    # Explicit scope-missing booleans / fields
    if payload.get("creator_scope_missing") is True or payload.get("scope_missing") is True:
        missing = payload.get("missing_scopes") or payload.get("required_scope") or "user_video_info"
        if isinstance(missing, list):
            missing = ", ".join(str(x) for x in missing if x) or "user_video_info"
        return f"创作者 OpenAPI 缺少授权范围（{missing}），未能导出创作者作品列表或数据。"

    # Distinguish API error envelopes from benign video share records whose title/caption/message
    # happens to mention words like "permission" or "scope".
    has_item_fields = bool(
        _pick_first(
            payload,
            ("photo_id", "photoId", "work_id", "workId", "video_id", "item_id", "url", "share_url", "video_url", "title", "caption"),
        )
    )
    result_code = payload.get("result")
    err_code = payload.get("error_code") if payload.get("error_code") is not None else payload.get("code")
    has_error_code = (
        result_code is not None and str(result_code).strip().lower() not in ("1", "0", "true", "ok", "200")
    ) or (
        err_code is not None and str(err_code).strip().lower() not in ("0", "1", "200", "ok")
    )
    explicit_err_msg = str(
        payload.get("error_msg")
        or payload.get("error_description")
        or payload.get("error")
        or ""
    ).strip()
    generic_msg = str(payload.get("message") or "").strip()
    scope_hint_re = re.compile(r"scope|permission|unauthoriz|forbidden|权限|未授权|授权范围", re.IGNORECASE)

    if has_error_code:
        combined_err = explicit_err_msg or generic_msg
        if (combined_err and scope_hint_re.search(combined_err)) or "scope" in json.dumps(payload, ensure_ascii=False).lower():
            return (
                f"快手创作者 OpenAPI 导出受限（代码 {result_code if result_code is not None else err_code}）："
                f"{combined_err or '缺少所需创作者 scope'}。"
            )
    elif explicit_err_msg and not has_item_fields and scope_hint_re.search(explicit_err_msg):
        return f"快手开放平台返回权限范围提示：{explicit_err_msg}"

    # Explicit creator export declaring granted_scopes without any video-read scope
    src_label = str(payload.get("source") or payload.get("export_type") or payload.get("mode") or "").lower()
    is_creator_doc = (
        payload.get("creator_export") is True
        or "openapi" in src_label
        or "creator" in src_label
    )
    if is_creator_doc and not has_item_fields and ("granted_scopes" in payload or "scopes" in payload or "scope" in payload):
        raw_scopes = payload.get("granted_scopes")
        if raw_scopes is None:
            raw_scopes = payload.get("scopes")
        if raw_scopes is None:
            raw_scopes = payload.get("scope")
        if isinstance(raw_scopes, str):
            granted = {s.strip().lower() for s in re.split(r"[\s,，;；]+", raw_scopes) if s.strip()}
        elif isinstance(raw_scopes, list):
            granted = {str(s).strip().lower() for s in raw_scopes if str(s).strip()}
        else:
            granted = set()
        if not (granted & _KS_REQUIRED_CREATOR_SCOPES):
            granted_txt = "、".join(sorted(granted)) if granted else "无"
            return (
                f"当前快手创作者导出仅包含权限 [{granted_txt}]，缺少作品读取权限 "
                "（如 user_video_info / user_video_list）。"
            )
    return None


def _build_kuaishou_record(
    cs,
    *,
    work_id: str,
    short_code: str,
    title: str,
    original_url: str,
    author: str,
    tags: list[str],
    my_note: str,
    desc: str,
    raw_date,
    fallback_iso: str,
    source_kind: str,
    metrics: dict[str, int],
) -> dict:
    clean_url = _sanitize_http_url(original_url)
    resolved_id, resolved_short = _extract_kuaishou_ids(work_id, clean_url)
    if short_code and not resolved_short:
        resolved_short = short_code

    canonical_url = clean_url
    if resolved_id and (not canonical_url or "v.kuaishou.com" in canonical_url.lower()):
        canonical_url = f"https://www.kuaishou.com/short-video/{resolved_id}"

    alt_urls = [clean_url] if (clean_url and clean_url != canonical_url) else []

    if resolved_id:
        dedup_key = f"work:{resolved_id}"
        entry_key = f"kuaishou:work:{resolved_id}"
    elif resolved_short:
        dedup_key = f"short:{resolved_short}"
        entry_key = f"kuaishou:short:{resolved_short}"
    else:
        sig = f"{title.lower()}|{author.lower()}|{my_note[:120].lower()}"
        h = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
        dedup_key = f"local:{h}"
        entry_key = f"kuaishou:local:{h}"

    stamp = _parse_stamp(cs, raw_date, fallback_iso)
    ts_ms = cs.millis(stamp)
    return {
        "dedup_key": dedup_key,
        "entry_key": entry_key,
        "work_id": resolved_id,
        "short_code": resolved_short,
        "title": str(title or "").strip(),
        "url": canonical_url,
        "alt_urls": alt_urls,
        "author": str(author or "").strip(),
        "tags": _normalize_tags(tags),
        "my_note": str(my_note or "").strip(),
        "desc": str(desc or "").strip(),
        "source_kind": source_kind,
        "metrics": dict(metrics),
        "stamp": stamp,
        "ts_ms": ts_ms,
        "has_explicit_date": bool(_clean_date_candidate(raw_date)),
    }


def _parse_kuaishou_text_block(cs, block: str, fallback_iso: str) -> dict | None:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if not lines:
        return None
    full = "\n".join(lines)
    urls = [_sanitize_http_url(m.group(0)) for m in _KS_URL_RE.finditer(full)]
    urls = [u for u in urls if u]
    primary_url = urls[0] if urls else ""

    title = ""
    author = ""
    my_notes: list[str] = []
    tags = _extract_inline_hashtags(full)
    raw_date = ""
    free_lines: list[str] = []

    for ln in lines:
        m = _NOTE_LABEL_RE.match(ln)
        if m:
            my_notes.append(m.group(1).strip())
            continue
        m = _TAGS_LABEL_RE.match(ln)
        if m:
            tags = _merge_tag_lists(tags, _normalize_tags(m.group(1)))
            continue
        m = _AUTHOR_LABEL_RE.match(ln)
        if m:
            author = author or m.group(1).strip().lstrip("@")
            continue
        m = _TITLE_LABEL_RE.match(ln)
        if m:
            title = title or m.group(1).strip()
            continue
        m = _DATE_LABEL_RE.match(ln)
        if m:
            raw_date = raw_date or m.group(1).strip()
            continue

        cleaned = _KS_URL_RE.sub(" ", ln)
        cleaned = _KS_BOILERPLATE_RE.sub(" ", cleaned)
        cleaned = re.sub(r"^[-*•\d.)\s]+", "", cleaned)
        # Extract @author token if present and strip it from title text when other text remains
        m_at = re.search(r"@([^\s@，。,；;：:]{1,32})", cleaned)
        if m_at:
            if not author:
                author = m_at.group(1).strip()
            without_at = re.sub(r"@[^\s@，。,；;：:]{1,32}", " ", cleaned)
            if without_at.strip():
                cleaned = without_at
        without_tags = _HASHTAG_RE.sub(" ", cleaned)
        if without_tags.strip(" -—|:："):
            cleaned = without_tags
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -—|:：")
        if cleaned:
            free_lines.append(cleaned)

    if not title and free_lines:
        title = free_lines[0][:140]
        if len(free_lines) > 1:
            my_notes.extend(free_lines[1:])

    if not primary_url and not title and not my_notes:
        return None

    return _build_kuaishou_record(
        cs,
        work_id="",
        short_code="",
        title=title,
        original_url=primary_url,
        author=author,
        tags=tags,
        my_note="\n".join(my_notes).strip(),
        desc="",
        raw_date=raw_date,
        fallback_iso=fallback_iso,
        source_kind="share_link",
        metrics={},
    )


def _normalize_kuaishou_dict(cs, rec: dict, fallback_iso: str, default_source_kind: str) -> dict | None:
    if not isinstance(rec, dict):
        return None
    raw_share = str(_pick_first(rec, ("share_text", "raw_text", "paste_text", "分享文本")) or "").strip()
    parsed_share = _parse_kuaishou_text_block(cs, raw_share, fallback_iso) if raw_share else None

    raw_url = str(
        _pick_first(rec, ("url", "share_url", "video_url", "link", "链接", "分享链接"))
        or (parsed_share["url"] if parsed_share else "")
        or ""
    ).strip()
    raw_id = str(
        _pick_first(rec, ("photo_id", "photoId", "work_id", "workId", "video_id", "item_id", "id", "作品ID"))
        or (parsed_share["work_id"] if parsed_share else "")
        or ""
    ).strip()
    title = str(
        _pick_first(rec, ("title", "caption", "work_title", "name", "标题", "作品标题", "文案"))
        or (parsed_share["title"] if parsed_share else "")
        or ""
    ).strip()
    author_raw = _pick_first(rec, ("author", "creator", "author_name", "user_name", "nickname", "作者", "创作者"))
    if isinstance(author_raw, dict):
        author = str(author_raw.get("name") or author_raw.get("user_name") or "").strip()
    else:
        author = str(author_raw or (parsed_share["author"] if parsed_share else "") or "").strip()

    my_note = str(
        _pick_first(rec, ("my_note", "user_note", "note", "notes", "memo", "comment", "个人备注", "备注", "笔记"))
        or ""
    ).strip()
    if parsed_share and parsed_share["my_note"] and parsed_share["my_note"] not in my_note:
        my_note = (my_note + "\n" + parsed_share["my_note"]).strip() if my_note else parsed_share["my_note"]

    desc = str(_pick_first(rec, ("desc", "description", "summary", "简介")) or "").strip()
    tags = _normalize_tags(_pick_first(rec, ("personal_tags", "tags", "tag", "topics", "hashtags", "个人标签", "标签")))
    if parsed_share and parsed_share["tags"]:
        tags = _merge_tag_lists(tags, parsed_share["tags"])
    tags = _merge_tag_lists(tags, _extract_inline_hashtags(title + " " + desc))

    raw_date = _pick_first(
        rec,
        ("create_time", "created_at", "publish_time", "collected_at", "saved_at", "time", "date", "发布时间", "收藏时间", "时间"),
    )

    metrics: dict[str, int] = {}
    for field, aliases in (
        ("play_count", ("view_count", "play_count", "views", "播放量")),
        ("like_count", ("like_count", "likes", "点赞数")),
        ("comment_count", ("comment_count", "comments", "评论数")),
        ("share_count", ("share_count", "shares", "分享数")),
    ):
        val = _safe_int(_pick_first(rec, aliases))
        if val is not None and val >= 0:
            metrics[field] = val

    src_kind = str(rec.get("source_kind") or default_source_kind or "share_link").strip().lower()
    if metrics and src_kind == "share_link":
        src_kind = "creator_openapi"

    if not raw_url and not raw_id and not title and not my_note:
        return None

    return _build_kuaishou_record(
        cs,
        work_id=raw_id,
        short_code="",
        title=title,
        original_url=raw_url,
        author=author,
        tags=tags,
        my_note=my_note,
        desc=desc,
        raw_date=raw_date,
        fallback_iso=fallback_iso,
        source_kind=src_kind,
        metrics=metrics,
    )


def _merge_kuaishou_record(existing: dict, incoming: dict) -> dict:
    merged = dict(existing)
    if incoming["work_id"] and not existing["work_id"]:
        merged["work_id"] = incoming["work_id"]
    if incoming["title"] and (not existing["title"] or len(incoming["title"]) > len(existing["title"])):
        merged["title"] = incoming["title"]
    if incoming["author"] and not existing["author"]:
        merged["author"] = incoming["author"]
    if incoming["url"]:
        if not existing["url"] or (
            "kuaishou.com/short-video/" in incoming["url"] and "kuaishou.com/short-video/" not in existing["url"]
        ):
            old_u = existing["url"]
            merged["url"] = incoming["url"]
            if old_u and old_u != merged["url"] and old_u not in merged["alt_urls"]:
                merged["alt_urls"] = list(merged["alt_urls"]) + [old_u]
        elif incoming["url"] != existing["url"] and incoming["url"] not in existing["alt_urls"]:
            merged["alt_urls"] = list(existing["alt_urls"]) + [incoming["url"]]
    merged["tags"] = _merge_tag_lists(existing["tags"], incoming["tags"])
    if incoming["my_note"]:
        if not existing["my_note"]:
            merged["my_note"] = incoming["my_note"]
        elif incoming["my_note"] not in existing["my_note"]:
            merged["my_note"] = existing["my_note"] + "\n" + incoming["my_note"]
    if incoming["desc"] and len(incoming["desc"]) > len(existing["desc"]):
        merged["desc"] = incoming["desc"]
    merged_metrics = dict(existing["metrics"])
    merged_metrics.update(incoming["metrics"])
    merged["metrics"] = merged_metrics
    if incoming["source_kind"] == "creator_openapi":
        merged["source_kind"] = "creator_openapi"
    if incoming["has_explicit_date"] and (not existing["has_explicit_date"] or incoming["ts_ms"] > existing["ts_ms"]):
        merged["stamp"] = incoming["stamp"]
        merged["ts_ms"] = incoming["ts_ms"]
        merged["has_explicit_date"] = True
    return merged


def _extract_kuaishou_json_groups(payload) -> tuple[list[tuple[list[dict], str]], str | None]:
    """Return `(groups_of_(items, default_source_kind), scope_warning)`."""
    if isinstance(payload, list):
        return [([x for x in payload if isinstance(x, dict)], "share_link")], None
    if not isinstance(payload, dict):
        return [], None

    warning = _detect_kuaishou_creator_scope_warning(payload)
    src_hint = str(payload.get("source") or payload.get("export_type") or "").lower()
    default_kind = "creator_openapi" if ("openapi" in src_hint or "creator" in src_hint) else "share_link"

    groups: list[tuple[list[dict], str]] = []

    # Nested OpenAPI data envelope: {"data": {"video_list": [...]}}
    data_obj = payload.get("data")
    if isinstance(data_obj, dict):
        nested_warn = _detect_kuaishou_creator_scope_warning(data_obj)
        if nested_warn and not warning:
            warning = nested_warn
        for k in ("video_list", "photo_list", "works", "videos", "items", "list", "records"):
            val = data_obj.get(k)
            if isinstance(val, list):
                kind = "creator_openapi" if k in ("video_list", "photo_list", "works") else default_kind
                groups.append(([x for x in val if isinstance(x, dict)], kind))
                break

    for k in ("share_links", "bookmarks", "notes"):
        val = payload.get(k)
        if isinstance(val, list):
            groups.append(([x for x in val if isinstance(x, dict)], "share_link"))
    for k in ("video_list", "photo_list", "creator_videos", "works"):
        val = payload.get(k)
        if isinstance(val, list):
            groups.append(([x for x in val if isinstance(x, dict)], "creator_openapi"))

    if not groups:
        for k in ("videos", "items", "records", "list", "data"):
            val = payload.get(k)
            if isinstance(val, list):
                groups.append(([x for x in val if isinstance(x, dict)], default_kind))
                break

    if not groups:
        # If it is solely a scope-error envelope without item fields, return empty items + warning
        if warning and not _pick_first(payload, ("photo_id", "work_id", "video_id", "url", "share_url", "title", "caption")):
            return [], warning
        groups.append(([payload], default_kind))

    return groups, warning


def kuaishou_sync(cs, scope=""):
    """Sync Kuaishou shared video links/tags/notes & approved creator OpenAPI exports offline."""
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if _SCHEME_RE.match(raw_scope):
        raise cs.Failure("destination")
    target = Path(raw_scope).expanduser()

    # Mode 1b: Direct pasted Kuaishou share text in scope (kuaishou.com / m.chenzhongtech.com / share snippet)
    if not target.exists() and not target.is_symlink():
        if _KS_URL_RE.search(raw_scope) or any(
            h in raw_scope.lower() for h in ("kuaishou.com", "chenzhongtech.com", "快手", "复制此消息")
        ):
            now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
            merged_direct: dict[str, dict] = {}
            for block in _split_text_blocks(raw_scope)[:_MAX_RECORDS]:
                rec = _parse_kuaishou_text_block(cs, block, now_iso)
                if rec is not None:
                    k = rec["dedup_key"]
                    if k in merged_direct:
                        merged_direct[k] = _merge_kuaishou_record(merged_direct[k], rec)
                    else:
                        merged_direct[k] = rec
            if not merged_direct:
                raise cs.Failure("empty")
            rows = []
            for rec in sorted(merged_direct.values(), key=lambda r: (-r["ts_ms"], r["entry_key"])):
                title = rec["title"] or rec["work_id"] or "快手视频"
                lines = []
                if rec["work_id"]:
                    lines.append(f"作品ID：{rec['work_id']}")
                if rec["author"]:
                    lines.append(f"作者：{rec['author']}")
                if rec["tags"]:
                    lines.append("个人标签：" + " ".join(f"#{t}" for t in rec["tags"]))
                if rec["url"]:
                    lines.append(f"链接：{rec['url']}")
                for alt in rec["alt_urls"][:3]:
                    lines.append(f"分享短链：{alt}")
                if rec["my_note"]:
                    lines.append(f"个人备注：{rec['my_note']}")
                rows.append(
                    cs.entry(
                        rec["entry_key"],
                        str(rec["ts_ms"]),
                        f"快手收藏 · {title}",
                        "\n".join(lines) or title,
                        mine=1,
                    )
                )
            return rows

    files = _iter_safe_files(cs, target, (".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md", ".markdown"))
    if not files:
        raise cs.Failure("empty")

    merged_by_key: dict[str, dict] = {}
    scope_warnings: list[str] = []
    latest_mtime_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for fpath in files:
        fallback_iso = _file_mtime_iso(fpath)
        latest_mtime_iso = fallback_iso
        suf = fpath.suffix.lower()
        text = _read_text_safe(cs, fpath)

        parsed_recs: list[dict] = []
        if suf == ".json":
            try:
                payload = json.loads(text)
            except ValueError:
                raise cs.Failure("format") from None
            groups, warn = _extract_kuaishou_json_groups(payload)
            if warn and warn not in scope_warnings:
                scope_warnings.append(warn)
            for items, default_kind in groups:
                for it in items[:_MAX_RECORDS]:
                    rec = _normalize_kuaishou_dict(cs, it, fallback_iso, default_kind)
                    if rec is not None:
                        parsed_recs.append(rec)
        elif suf == ".csv":
            for row in _read_csv_dicts(text)[:_MAX_RECORDS]:
                rec = _normalize_kuaishou_dict(cs, row, fallback_iso, "share_link")
                if rec is not None:
                    parsed_recs.append(rec)
        elif suf in (".jsonl", ".ndjson"):
            for obj in _read_jsonl_dicts(cs, text)[:_MAX_RECORDS]:
                warn = _detect_kuaishou_creator_scope_warning(obj)
                if warn and warn not in scope_warnings:
                    scope_warnings.append(warn)
                    if not _pick_first(obj, ("photo_id", "work_id", "url", "title", "caption")):
                        continue
                rec = _normalize_kuaishou_dict(cs, obj, fallback_iso, "share_link")
                if rec is not None:
                    parsed_recs.append(rec)
        else:
            for block in _split_text_blocks(text)[:_MAX_RECORDS]:
                rec = _parse_kuaishou_text_block(cs, block, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)

        for rec in parsed_recs:
            k = rec["dedup_key"]
            if k in merged_by_key:
                merged_by_key[k] = _merge_kuaishou_record(merged_by_key[k], rec)
            else:
                merged_by_key[k] = rec

    if not merged_by_key and not scope_warnings:
        raise cs.Failure("empty")

    rows = []
    if scope_warnings:
        notice_lines = [
            "【快手创作者 OpenAPI 权限范围提醒】",
            *[f"- {w}" for w in scope_warnings],
            "- 建议操作：前往快手开放平台（https://open.kuaishou.com）核对并申请获批创作者读取 scope（如 user_video_info）；若仅整理个人收藏，可直接粘贴快手分享链接进行零风险离线导入。",
            "- 合规声明：奇异点严格不使用任何已归档第三方爬虫、逆向签名或 Cookie 抓取工具。",
        ]
        rows.append(
            cs.entry(
                "kuaishou:notice:creator-scope",
                latest_mtime_iso,
                "快手创作者导出 · 权限范围缺失提示",
                "\n".join(notice_lines),
                mine=1,
            )
        )

    ordered = sorted(merged_by_key.values(), key=lambda r: (-r["ts_ms"], r["entry_key"]))[:_MAX_RECORDS]
    for rec in ordered:
        title = rec["title"] or rec["work_id"] or "快手视频"
        prefix = "快手创作者作品" if rec["source_kind"] == "creator_openapi" else "快手收藏"
        lines = []
        if rec["work_id"]:
            lines.append(f"作品ID：{rec['work_id']}")
        if rec["author"]:
            lines.append(f"作者：{rec['author']}")
        if rec["tags"]:
            lines.append("个人标签：" + " ".join(f"#{t}" for t in rec["tags"]))
        if rec["url"]:
            lines.append(f"链接：{rec['url']}")
        for alt in rec["alt_urls"][:3]:
            lines.append(f"分享短链：{alt}")
        if rec["metrics"]:
            parts = []
            for label, key in (
                ("播放", "play_count"),
                ("点赞", "like_count"),
                ("评论", "comment_count"),
                ("分享", "share_count"),
            ):
                if key in rec["metrics"]:
                    parts.append(f"{label} {rec['metrics'][key]}")
            if parts:
                lines.append("创作者数据：" + " · ".join(parts))
        if rec["my_note"]:
            lines.append(f"个人备注：{rec['my_note']}")
        if rec["desc"] and rec["desc"] != rec["my_note"]:
            lines.append(f"简介：{rec['desc'][:2000]}")
        rows.append(
            cs.entry(
                rec["entry_key"],
                str(rec["ts_ms"]),
                f"{prefix} · {title}",
                "\n".join(lines) or title,
                mine=1,
            )
        )
    return rows


# ===========================================================================
# 2. Toutiao Adapter (`toutiao_sync`)
# ===========================================================================

_TOUTIAO_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:www\.|m\.)?toutiao\.com/(?:article|group|trending|video|w|is)/[A-Za-z0-9_-]+/?"
    r"|(?:www\.|m\.)?toutiao\.com/[ai]\d{6,24}/?"
    r")(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.IGNORECASE,
)
_TOUTIAO_ID_RE = re.compile(
    r"(?:"
    r"toutiao\.com/(?:article|group|trending|video|w)/(\d{6,24})"
    r"|toutiao\.com/[ai](\d{6,24})"
    r"|[?&](?:article_id|group_id|item_id|cluster_id)=(\d{6,24})"
    r")",
    re.IGNORECASE,
)
_TOUTIAO_SHORT_RE = re.compile(r"toutiao\.com/is/([A-Za-z0-9_-]{4,32})", re.IGNORECASE)
_TOUTIAO_HOT_CATEGORIES = frozenset(
    {"hot", "hot_board", "hotboard", "hot_news", "trending", "public_hot", "热榜", "头条热榜", "公共热榜"}
)
_TOUTIAO_WRITE_TOKENS = frozenset(
    {
        "submit",
        "set",
        "put",
        "patch",
        "drop",
        "destroy",
        "buy",
        "pay",
        "payment",
        "purchase",
        "order",
        "subscribe",
        "unsubscribe",
        "transfer",
        "grant",
        "revoke",
        "save",
        "import",
        "shell",
        "eval",
        "reset",
        "clear",
        "exec",
        "execute",
        "run",
        "send",
        "publish",
        "post",
        "create",
        "update",
        "edit",
        "modify",
        "delete",
        "del",
        "remove",
        "rm",
        "write",
        "append",
        "insert",
        "replace",
        "comment",
        "comments",
        "reply",
        "like",
        "unlike",
        "collect",
        "favorite",
        "favourite",
        "follow",
        "unfollow",
        "login",
        "logout",
        "signin",
        "signout",
        "auth",
        "authenticate",
        "cookie",
        "cookies",
        "qrcode",
        "captcha",
        "bypass",
        "upload",
        "draft",
        "repost",
        "share",
        "block",
        "report",
        "trigger",
        "cancel",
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
_TOUTIAO_READONLY_NAME_RE = re.compile(
    r"^(?:(?:get|list|search|fetch|read|query|view|show|hot|trending|news|top)(?:[_-].+|$)|ping|health)$",
    re.IGNORECASE,
)
_TOUTIAO_WRITE_DESC_RE = re.compile(
    r"(?:\b(?:submit|set|put|patch|drop|destroy|buy|pay|payment|purchase|subscribe|unsubscribe|"
    r"transfer|grant|revoke|save|import|shell|eval|reset|clear|exec|execute|run|send|publish|"
    r"post|create|update|edit|modify|delete|remove|write|comment|reply|like|follow|unfollow|"
    r"login|logout|cookie|cookies|captcha|bypass|upload|lock|refund|issue|cancel|sharelink|claim|redeem|points)\b"
    r"|(?:提交|设置|修改|更新|创建|新增|发布|发帖|评论|回复|点赞|收藏|关注|取关|删除|清空|"
    r"重置|购买|支付|付款|订阅|转账|授权|撤销|保存|导入|执行|运行|登录|登出|绕过|验证码|上传|"
    r"锁定|退款|开票|取消|领取|核销|兑换|积分|分享链接))",
    re.IGNORECASE,
)


def _toutiao_strip_negated(desc: str) -> str:
    return re.sub(
        r"(?:not|never|no|without|doesn['’]t|does not|cannot|can['’]t|read[- ]?only)\s+[a-z0-9_ -]{1,40}|"
        r"(?:不|不会|不可|不能|无需|无|仅只读不)[会能可]?(?:发布|发帖|评论|回复|点赞|收藏|关注|取关|删除|登录|修改|创建|上传|锁定|退款|支付|下单|写入)",
        " ",
        str(desc or ""),
        flags=re.IGNORECASE,
    )


def _toutiao_classify_tool_risk(
    name: str,
    description: str,
    orig_risk: str,
    *,
    annotations: dict | None = None,
) -> str:
    """Fail-closed classifier for local Toutiao hot-news MCP tools.

    NEVER allows `annotations.readOnlyHint == True` to bypass write-verb or read-only
    name boundary checks.
    """
    if str(orig_risk or "").lower() != "read":
        return "write"
    if isinstance(annotations, dict):
        if annotations.get("destructiveHint") is True:
            return "write"
        if annotations.get("readOnlyHint") is False:
            return "write"
    raw_name = str(name or "").strip()
    if not raw_name:
        return "write"
    norm = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw_name).lower()
    tokens = set(re.findall(r"[a-z0-9]+", norm))
    if tokens & _TOUTIAO_WRITE_TOKENS:
        return "write"
    if _TOUTIAO_WRITE_DESC_RE.search(_toutiao_strip_negated(description)):
        return "write"
    if not _TOUTIAO_READONLY_NAME_RE.fullmatch(norm):
        return "write"
    return "read"


def _redact_secret_text(cs, text: str, secret: str) -> str:
    """Scrub optional bearer/raw secret if echoed back by a local MCP bridge."""
    out = str(text or "")
    raw_sec = str(secret or "").strip()
    if not out or not raw_sec:
        return out
    candidates: list[str] = []
    if len(raw_sec) >= 4:
        candidates.append(raw_sec)
    bare = str(cs._strip_bearer(raw_sec) or "").strip()
    if len(bare) >= 4 and bare not in candidates:
        candidates.append(bare)
    for cand in sorted(candidates, key=len, reverse=True):
        out = out.replace(cand, "[REDACTED]")
    return out


def _is_truthy_flag(val) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    return str(val or "").strip().lower() in ("true", "1", "yes", "y", "是")


def _extract_toutiao_ids(raw_id: str, clean_url: str) -> tuple[str, str]:
    aid = str(raw_id or "").strip()
    short_code = ""
    if clean_url:
        m = _TOUTIAO_ID_RE.search(clean_url)
        if m and not aid:
            aid = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        ms = _TOUTIAO_SHORT_RE.search(clean_url)
        if ms:
            short_code = ms.group(1).strip()
    return aid, short_code


def _build_toutiao_record(
    cs,
    *,
    article_id: str,
    short_code: str,
    title: str,
    original_url: str,
    author: str,
    tags: list[str],
    my_note: str,
    summary: str,
    raw_date,
    fetched_at: str,
    fallback_iso: str,
    is_hot: bool,
    rank: int | None = None,
    hot_value: str = "",
) -> dict:
    clean_url = _sanitize_http_url(original_url)
    resolved_id, resolved_short = _extract_toutiao_ids(article_id, clean_url)
    if short_code and not resolved_short:
        resolved_short = short_code

    canonical_url = clean_url
    if resolved_id and not canonical_url:
        canonical_url = (
            f"https://www.toutiao.com/trending/{resolved_id}/"
            if is_hot
            else f"https://www.toutiao.com/article/{resolved_id}/"
        )

    bucket = "hot" if is_hot else "personal"
    if resolved_id:
        dedup_key = f"{bucket}:id:{resolved_id}"
        entry_key = f"toutiao:{bucket}:{resolved_id}"
    elif resolved_short:
        dedup_key = f"{bucket}:short:{resolved_short}"
        entry_key = f"toutiao:{bucket}:short_{resolved_short}"
    else:
        sig = f"{bucket}|{title.lower()}|{canonical_url.lower()}|{my_note[:100].lower()}"
        h = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
        dedup_key = f"{bucket}:hash:{h}"
        entry_key = f"toutiao:{bucket}:local_{h}"

    # For hot board items, prefer explicit fetched_at as the visible fetch timestamp
    resolved_fetched = _clean_date_candidate(fetched_at) or fallback_iso
    stamp = _parse_stamp(cs, raw_date if not is_hot else (fetched_at or raw_date), resolved_fetched)
    ts_ms = cs.millis(stamp)
    return {
        "dedup_key": dedup_key,
        "entry_key": entry_key,
        "is_hot": bool(is_hot),
        "article_id": resolved_id,
        "short_code": resolved_short,
        "title": str(title or "").strip(),
        "url": canonical_url,
        "author": str(author or "").strip(),
        "tags": _normalize_tags(tags),
        "my_note": str(my_note or "").strip(),
        "summary": str(summary or "").strip(),
        "fetched_at": resolved_fetched,
        "rank": rank,
        "hot_value": str(hot_value or "").strip(),
        "stamp": stamp,
        "ts_ms": ts_ms,
        "has_explicit_date": bool(_clean_date_candidate(raw_date)),
    }


def _parse_toutiao_text_block(cs, block: str, fallback_iso: str) -> dict | None:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if not lines:
        return None
    full = "\n".join(lines)
    urls = [_sanitize_http_url(m.group(0)) for m in _TOUTIAO_URL_RE.finditer(full)]
    urls = [u for u in urls if u]
    primary_url = urls[0] if urls else ""

    title = ""
    author = ""
    my_notes: list[str] = []
    tags = _extract_inline_hashtags(full)
    raw_date = ""
    free_lines: list[str] = []

    for ln in lines:
        m = _NOTE_LABEL_RE.match(ln)
        if m:
            my_notes.append(m.group(1).strip())
            continue
        m = _TAGS_LABEL_RE.match(ln)
        if m:
            tags = _merge_tag_lists(tags, _normalize_tags(m.group(1)))
            continue
        m = _AUTHOR_LABEL_RE.match(ln)
        if m:
            author = author or m.group(1).strip()
            continue
        m = _TITLE_LABEL_RE.match(ln)
        if m:
            title = title or m.group(1).strip()
            continue
        m = _DATE_LABEL_RE.match(ln)
        if m:
            raw_date = raw_date or m.group(1).strip()
            continue

        cleaned = _TOUTIAO_URL_RE.sub(" ", ln)
        cleaned = re.sub(r"[-—|]*\s*今日头条\s*$", "", cleaned)
        cleaned = re.sub(r"^[-*•\d.)\s]+", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -—|:：")
        if cleaned:
            free_lines.append(cleaned)

    if not title and free_lines:
        title = free_lines[0][:160]
        if len(free_lines) > 1:
            my_notes.extend(free_lines[1:])

    if not primary_url and not title and not my_notes:
        return None

    return _build_toutiao_record(
        cs,
        article_id="",
        short_code="",
        title=title,
        original_url=primary_url,
        author=author,
        tags=tags,
        my_note="\n".join(my_notes).strip(),
        summary="",
        raw_date=raw_date,
        fetched_at=fallback_iso,
        fallback_iso=fallback_iso,
        is_hot=False,
    )


def _normalize_toutiao_dict(
    cs,
    rec: dict,
    fallback_iso: str,
    *,
    container_is_hot: bool = False,
    container_fetched_at: str = "",
) -> dict | None:
    if not isinstance(rec, dict):
        return None
    raw_share = str(_pick_first(rec, ("share_text", "raw_text", "分享文本")) or "").strip()
    parsed_share = _parse_toutiao_text_block(cs, raw_share, fallback_iso) if raw_share else None

    cat_val = str(_pick_first(rec, ("category", "kind", "source_kind", "type", "类别")) or "").strip().lower()
    is_hot = (
        container_is_hot
        or _is_truthy_flag(rec.get("is_hot_board"))
        or _is_truthy_flag(rec.get("is_hot"))
        or cat_val in _TOUTIAO_HOT_CATEGORIES
    )

    raw_url = str(
        _pick_first(rec, ("url", "mobileUrl", "mobile_url", "article_url", "link", "share_url", "链接", "文章链接"))
        or (parsed_share["url"] if parsed_share else "")
        or ""
    ).strip()
    raw_id = str(
        _pick_first(rec, ("article_id", "group_id", "item_id", "cluster_id", "ClusterId", "id", "文章ID"))
        or (parsed_share["article_id"] if parsed_share else "")
        or ""
    ).strip()
    title = str(
        _pick_first(rec, ("title", "Title", "name", "headline", "标题", "文章标题"))
        or (parsed_share["title"] if parsed_share else "")
        or ""
    ).strip()
    author = str(
        _pick_first(rec, ("author", "media", "source_name", "publisher", "作者", "媒体", "来源"))
        or (parsed_share["author"] if parsed_share else "")
        or ""
    ).strip()

    my_note = str(
        _pick_first(rec, ("my_note", "user_note", "reading_note", "note", "notes", "memo", "阅读备注", "我的备注", "备注", "笔记"))
        or ""
    ).strip()
    if parsed_share and parsed_share["my_note"] and parsed_share["my_note"] not in my_note:
        my_note = (my_note + "\n" + parsed_share["my_note"]).strip() if my_note else parsed_share["my_note"]

    summary = str(_pick_first(rec, ("summary", "abstract", "desc", "description", "摘要", "简介")) or "").strip()
    tags = _normalize_tags(_pick_first(rec, ("tags", "tag", "topics", "标签", "话题")))
    if parsed_share and parsed_share["tags"]:
        tags = _merge_tag_lists(tags, parsed_share["tags"])

    fetched_at = str(
        _pick_first(rec, ("fetched_at", "fetch_time", "captured_at", "scraped_at", "抓取时间"))
        or container_fetched_at
        or fallback_iso
    ).strip()
    raw_date = _pick_first(
        rec,
        ("collected_at", "saved_at", "publish_time", "published_at", "created_at", "time", "date", "收藏时间", "发布时间", "时间"),
    )
    rank = _safe_int(_pick_first(rec, ("rank", "position", "index", "排名")))
    hot_value = str(_pick_first(rec, ("hot_value", "HotValue", "hot", "heat", "热度")) or "").strip()

    if not raw_url and not raw_id and not title and not my_note:
        return None

    return _build_toutiao_record(
        cs,
        article_id=raw_id,
        short_code="",
        title=title,
        original_url=raw_url,
        author=author,
        tags=tags,
        my_note="" if is_hot else my_note,
        summary=summary,
        raw_date=raw_date,
        fetched_at=fetched_at,
        fallback_iso=fallback_iso,
        is_hot=is_hot,
        rank=rank,
        hot_value=hot_value,
    )


def _merge_toutiao_record(existing: dict, incoming: dict) -> dict:
    merged = dict(existing)
    if incoming["article_id"] and not existing["article_id"]:
        merged["article_id"] = incoming["article_id"]
    if incoming["title"] and len(incoming["title"]) > len(existing["title"]):
        merged["title"] = incoming["title"]
    if incoming["url"] and not existing["url"]:
        merged["url"] = incoming["url"]
    if incoming["author"] and not existing["author"]:
        merged["author"] = incoming["author"]
    merged["tags"] = _merge_tag_lists(existing["tags"], incoming["tags"])
    if not existing["is_hot"] and incoming["my_note"]:
        if not existing["my_note"]:
            merged["my_note"] = incoming["my_note"]
        elif incoming["my_note"] not in existing["my_note"]:
            merged["my_note"] = existing["my_note"] + "\n" + incoming["my_note"]
    if incoming["summary"] and len(incoming["summary"]) > len(existing["summary"]):
        merged["summary"] = incoming["summary"]
    if incoming["rank"] is not None and (existing["rank"] is None or incoming["ts_ms"] >= existing["ts_ms"]):
        merged["rank"] = incoming["rank"]
    if incoming["hot_value"] and (not existing["hot_value"] or incoming["ts_ms"] >= existing["ts_ms"]):
        merged["hot_value"] = incoming["hot_value"]
    if incoming["ts_ms"] >= existing["ts_ms"]:
        merged["stamp"] = incoming["stamp"]
        merged["ts_ms"] = incoming["ts_ms"]
        merged["fetched_at"] = incoming["fetched_at"]
    return merged


def _extract_toutiao_json_groups(payload, fallback_iso: str) -> list[tuple[list[dict], bool, str]]:
    """Return list of `(records, container_is_hot, container_fetched_at)` groups."""
    if isinstance(payload, list):
        return [([x for x in payload if isinstance(x, dict)], False, fallback_iso)]
    if not isinstance(payload, dict):
        return []

    top_fetched = str(
        _pick_first(payload, ("fetched_at", "fetch_time", "captured_at", "exported_at", "抓取时间"))
        or fallback_iso
    ).strip()
    top_cat = str(_pick_first(payload, ("category", "kind", "source_kind", "type")) or "").strip().lower()
    top_hot = _is_truthy_flag(payload.get("is_hot_board")) or top_cat in _TOUTIAO_HOT_CATEGORIES

    groups: list[tuple[list[dict], bool, str]] = []
    # Explicit dual containers in one JSON file (personal + hot_board)
    for key in ("personal", "personal_articles", "bookmarks", "saved", "articles", "notes", "share_links"):
        val = payload.get(key)
        if isinstance(val, list):
            groups.append(([x for x in val if isinstance(x, dict)], top_hot, top_fetched))
    for key in ("hot_board", "hot_news", "hot_list", "hot", "trending"):
        val = payload.get(key)
        if isinstance(val, list):
            groups.append(([x for x in val if isinstance(x, dict)], True, top_fetched))

    if not groups:
        for key in ("items", "records", "data", "list"):
            val = payload.get(key)
            if isinstance(val, list):
                groups.append(([x for x in val if isinstance(x, dict)], top_hot, top_fetched))
                break

    if not groups:
        groups.append(([payload], top_hot, top_fetched))
    return groups


def toutiao_sync(cs, secret="", scope="", *, transport_raw=None):
    """Sync Toutiao personal shared articles/notes (mine=1) OR optional local hot-news MCP bridge / hot-board JSON (mine=0).

    Returns `(rows, mcp_tools)`:
      - Mode 1 (Local file/folder): `(rows, None)`
      - Mode 2 (Local/LAN MCP URL referencing xiedeming/ai-news-mcp): `([catalog_row], mcp_tools)`
    """
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")

    # Mode 2: Optional Public Hot-News Local MCP Bridge (referencing xiedeming/ai-news-mcp)
    if _SCHEME_RE.match(raw_scope):
        p = cs._validate_local_or_lan_uri(raw_scope, allow_public_https=False)
        headers = cs._optional_bearer_headers(secret)

        # Wrap transport to capture raw `tools/list` annotations without modifying shared helpers
        annotations_by_name: dict[str, dict] = {}
        base_transport = transport_raw or cs.fetch_local_raw

        def _observing_transport(uri, req_headers, body=None, method=None):
            status, resp_headers, raw = base_transport(uri, req_headers, body=body, method=method)
            if body and raw:
                try:
                    req_obj = json.loads(body.decode("utf-8"))
                    if isinstance(req_obj, dict) and req_obj.get("method") == "tools/list":
                        payload_raw = cs._maybe_gunzip(raw, resp_headers)
                        ctype = cs._header(resp_headers, "Content-Type").lower()
                        msg = (
                            cs._parse_sse_jsonrpc(payload_raw, req_id=req_obj.get("id"))
                            if "text/event-stream" in ctype
                            else json.loads(payload_raw.decode("utf-8", errors="replace"))
                        )
                        if isinstance(msg, dict) and isinstance(msg.get("result"), dict):
                            for t in msg["result"].get("tools") or []:
                                if isinstance(t, dict) and t.get("name") and isinstance(t.get("annotations"), dict):
                                    annotations_by_name[str(t["name"]).strip()] = t["annotations"]
                except Exception:
                    pass
            return status, resp_headers, raw

        cat_row, raw_tools = cs._mcp_local_handshake_and_catalog(
            "toutiao",
            raw_scope,
            headers,
            "今日头条热榜 · 社区 MCP 桥接",
            transport_raw=_observing_transport,
        )

        reclassified: list[tuple[str, str, str, str, str]] = []
        read_cnt = 0
        write_cnt = 0
        for name, desc, schema_json, digest, orig_risk in raw_tools:
            strict_risk = _toutiao_classify_tool_risk(
                name,
                desc,
                orig_risk,
                annotations=annotations_by_name.get(name),
            )
            safe_desc = _redact_secret_text(cs, desc, secret)
            if strict_risk == "read":
                read_cnt += 1
            else:
                write_cnt += 1
            reclassified.append((name, safe_desc, schema_json, digest, strict_risk))

        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        summary_lines = [
            f"服务：今日头条公共热榜 · 本地社区 MCP 桥接 ({p.netloc})",
            f"协议：本地/局域网 Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
            f"抓取时间：{now_iso}",
            "【第三方社区热榜桥接与数据隔离声明】",
            "- 本桥接参考社区项目 xiedeming/ai-news-mcp，仅用于只读查询公开头条热榜，非个人阅读历史。",
            "- 所有通过热榜桥接或热榜 JSON 导入的条目均严格标记为非个人阅读（mine=0），绝不混入个人收藏与阅读备注。",
            "- 零自动登录、零 Cookie 采集、绝不绕过验证码或平台访问限制。",
            f"已发现工具：{len(reclassified)} 个（只读热榜/检索 {read_cnt} 个 · 已锁定非只读 {write_cnt} 个）",
        ]
        for name, desc, _, digest, risk in reclassified[:60]:
            short_desc = desc.splitlines()[0][:120] if desc else ""
            summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

        safe_body = _redact_secret_text(cs, "\n".join(summary_lines), secret)
        safe_title = _redact_secret_text(
            cs,
            f"头条热榜（非个人阅读） · 社区 MCP 已连接（只读 {read_cnt} / 锁定 {write_cnt}）",
            secret,
        )
        catalog_row = cs.entry(
            "toutiao:catalog",
            str(cat_row[1]),
            safe_title,
            safe_body,
            mine=0,
        )
        return [catalog_row], reclassified

    # Mode 1: Local file/folder import (Personal Articles mine=1 + optional Hot-Board JSON mine=0)
    target = Path(raw_scope).expanduser()
    files = _iter_safe_files(cs, target, (".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md", ".markdown"))
    if not files:
        raise cs.Failure("empty")

    merged_by_key: dict[str, dict] = {}
    for fpath in files:
        fallback_iso = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        text = _read_text_safe(cs, fpath)

        parsed_recs: list[dict] = []
        if suf == ".json":
            try:
                payload = json.loads(text)
            except ValueError:
                raise cs.Failure("format") from None
            for items, is_hot_group, fetched_at in _extract_toutiao_json_groups(payload, fallback_iso):
                for it in items[:_MAX_RECORDS]:
                    rec = _normalize_toutiao_dict(
                        cs,
                        it,
                        fallback_iso,
                        container_is_hot=is_hot_group,
                        container_fetched_at=fetched_at,
                    )
                    if rec is not None:
                        parsed_recs.append(rec)
        elif suf == ".csv":
            for row in _read_csv_dicts(text)[:_MAX_RECORDS]:
                rec = _normalize_toutiao_dict(cs, row, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)
        elif suf in (".jsonl", ".ndjson"):
            for obj in _read_jsonl_dicts(cs, text)[:_MAX_RECORDS]:
                rec = _normalize_toutiao_dict(cs, obj, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)
        else:
            for block in _split_text_blocks(text)[:_MAX_RECORDS]:
                rec = _parse_toutiao_text_block(cs, block, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)

        for rec in parsed_recs:
            k = rec["dedup_key"]
            if k in merged_by_key:
                merged_by_key[k] = _merge_toutiao_record(merged_by_key[k], rec)
            else:
                merged_by_key[k] = rec

    if not merged_by_key:
        raise cs.Failure("empty")

    ordered = sorted(
        merged_by_key.values(),
        key=lambda r: (0 if not r["is_hot"] else 1, -r["ts_ms"], r["entry_key"]),
    )[:_MAX_RECORDS]

    rows = []
    for rec in ordered:
        title = rec["title"] or rec["article_id"] or "头条文章"
        if rec["is_hot"]:
            lines = [
                "类别：公共头条热榜（非个人阅读记录）",
                f"抓取时间：{rec['fetched_at']}",
            ]
            if rec["rank"] is not None:
                lines.append(f"热榜排名：第 {rec['rank']} 名")
            if rec["hot_value"]:
                lines.append(f"热度：{rec['hot_value']}")
            if rec["article_id"]:
                lines.append(f"热榜ID：{rec['article_id']}")
            if rec["url"]:
                lines.append(f"链接：{rec['url']}")
            if rec["summary"]:
                lines.append(f"摘要：{rec['summary'][:2000]}")
            rows.append(
                cs.entry(
                    rec["entry_key"],
                    str(rec["ts_ms"]),
                    f"头条热榜（非个人阅读） · {title}",
                    "\n".join(lines),
                    mine=0,
                )
            )
        else:
            lines = ["类别：个人收藏/阅读备注"]
            if rec["article_id"]:
                lines.append(f"文章ID：{rec['article_id']}")
            if rec["author"]:
                lines.append(f"来源/作者：{rec['author']}")
            if rec["tags"]:
                lines.append("个人标签：" + " ".join(f"#{t}" for t in rec["tags"]))
            if rec["url"]:
                lines.append(f"链接：{rec['url']}")
            if rec["my_note"]:
                lines.append(f"阅读备注：{rec['my_note']}")
            if rec["summary"] and rec["summary"] != rec["my_note"]:
                lines.append(f"内容摘录：{rec['summary'][:2000]}")
            rows.append(
                cs.entry(
                    rec["entry_key"],
                    str(rec["ts_ms"]),
                    f"头条收藏 · {title}",
                    "\n".join(lines),
                    mine=1,
                )
            )
    return rows, None


# ===========================================================================
# 3. Keep Fitness Adapter (`keep_fitness_sync`)
# ===========================================================================

_KEEP_WORKOUT_ALIASES = {
    "running": ("running", "跑步"),
    "run": ("running", "跑步"),
    "outdoor_running": ("running", "跑步"),
    "outdoor_run": ("running", "跑步"),
    "indoor_running": ("running", "跑步"),
    "treadmill": ("running", "跑步"),
    "跑步": ("running", "跑步"),
    "户外跑步": ("running", "跑步"),
    "户外跑": ("running", "跑步"),
    "室内跑": ("running", "跑步"),
    "跑步机": ("running", "跑步"),
    "cycling": ("cycling", "骑行"),
    "bike": ("cycling", "骑行"),
    "ride": ("cycling", "骑行"),
    "outdoor_cycling": ("cycling", "骑行"),
    "骑行": ("cycling", "骑行"),
    "户外骑行": ("cycling", "骑行"),
    "单车": ("cycling", "骑行"),
    "walking": ("walking", "健走"),
    "walk": ("walking", "健走"),
    "健走": ("walking", "健走"),
    "步行": ("walking", "健走"),
    "散步": ("walking", "健走"),
    "hiking": ("hiking", "徒步"),
    "hike": ("hiking", "徒步"),
    "trail": ("hiking", "徒步"),
    "徒步": ("hiking", "徒步"),
    "登山": ("hiking", "徒步"),
    "越野跑": ("trail_running", "越野跑"),
    "trail_running": ("trail_running", "越野跑"),
    "swimming": ("swimming", "游泳"),
    "swim": ("swimming", "游泳"),
    "游泳": ("swimming", "游泳"),
    "yoga": ("yoga", "瑜伽"),
    "瑜伽": ("yoga", "瑜伽"),
    "strength": ("strength", "力量训练"),
    "hiit": ("strength", "力量训练"),
    "fitness": ("strength", "力量训练"),
    "workout": ("strength", "力量训练"),
    "力量训练": ("strength", "力量训练"),
    "健身": ("strength", "力量训练"),
    "核心训练": ("strength", "力量训练"),
    "jump_rope": ("jump_rope", "跳绳"),
    "rope_skipping": ("jump_rope", "跳绳"),
    "跳绳": ("jump_rope", "跳绳"),
}

# Coordinate-scrubbing patterns so raw home/work GPS lat/lon NEVER appear in output text
_GPS_KV_RE = re.compile(
    r"(?:\b(?:lat(?:itude)?|lon(?:gitude)?|lng)\s*[:：=]\s*"
    r"|(?:经度|纬度|北纬|南纬|东经|西经)\s*[:：=\s]*)"
    r"[-+]?\d{1,3}(?:\.\d+)?(?:\s*°)?(?:\s*[NSEW])?",
    re.IGNORECASE,
)
_GPS_DMS_RE = re.compile(
    r"(?:[NSEW]\s*)?\d{1,3}\s*°\s*\d{1,2}\s*['′]\s*(?:\d{1,2}(?:\.\d+)?\s*[\"″]\s*)?[NSEW]?"
    r"(?:\s*[,，;/\s]+\s*(?:[NSEW]\s*)?\d{1,3}\s*°\s*\d{1,2}\s*['′]\s*(?:\d{1,2}(?:\.\d+)?\s*[\"″]\s*)?[NSEW]?)?",
    re.IGNORECASE,
)
_GPS_CARDINAL_PAIR_RE = re.compile(
    r"(?:"
    r"(?:[-+]?\d{1,3}(?:\.\d+)?\s*°?\s*[NS]\b|\b[NS]\s*[-+]?\d{1,3}(?:\.\d+)?\s*°?)"
    r"\s*[,，;/\s]+\s*"
    r"(?:[-+]?\d{1,3}(?:\.\d+)?\s*°?\s*[EW]\b|\b[EW]\s*[-+]?\d{1,3}(?:\.\d+)?\s*°?)"
    r"|"
    r"(?:[-+]?\d{1,3}(?:\.\d+)?\s*°?\s*[EW]\b|\b[EW]\s*[-+]?\d{1,3}(?:\.\d+)?\s*°?)"
    r"\s*[,，;/\s]+\s*"
    r"(?:[-+]?\d{1,3}(?:\.\d+)?\s*°?\s*[NS]\b|\b[NS]\s*[-+]?\d{1,3}(?:\.\d+)?\s*°?)"
    r")",
    re.IGNORECASE,
)
_GPS_DEG_CARDINAL_SINGLE_RE = re.compile(
    r"[-+]?\d{1,3}\.\d+\s*°\s*[NSEW]\b|\b[NSEW]\s*[-+]?\d{1,3}\.\d{2,}\s*°?",
    re.IGNORECASE,
)
_GPS_COMMA_PAIR_RE = re.compile(
    r"[\(\[（]?\s*([-+]?\d{1,3}\.\d{2,})\s*[,，;/]\s*([-+]?\d{1,3}\.\d{2,})\s*[\)\]）]?"
)
_GPS_PAREN_SPACE_PAIR_RE = re.compile(
    r"[\(\[（]\s*([-+]?\d{1,3}\.\d{2,})\s+([-+]?\d{1,3}\.\d{2,})\s*[\)\]）]"
)
_GPS_SPACE_PAIR_RE = re.compile(
    r"(?<!\d)([-+]?\d{1,3}\.\d{2,})\s+([-+]?\d{1,3}\.\d{2,})(?!\d|\s*(?:km|m|kcal|bpm|min|sec)\b)",
    re.IGNORECASE,
)
_XML_DOCTYPE_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _is_valid_lat_lon_pair(a: float, b: float) -> bool:
    return (-90.0 <= a <= 90.0 and -180.0 <= b <= 180.0) or (
        -180.0 <= a <= 180.0 and -90.0 <= b <= 90.0
    )


def _replace_if_lat_lon_pair(match: re.Match) -> str:
    try:
        a = float(match.group(1))
        b = float(match.group(2))
    except (TypeError, ValueError):
        return match.group(0)
    if _is_valid_lat_lon_pair(a, b):
        return "[已脱敏坐标]"
    return match.group(0)


def _scrub_gps_text(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    s = _GPS_KV_RE.sub("[已脱敏坐标]", s)
    s = _GPS_DMS_RE.sub("[已脱敏坐标]", s)
    s = _GPS_CARDINAL_PAIR_RE.sub("[已脱敏坐标]", s)
    s = _GPS_DEG_CARDINAL_SINGLE_RE.sub("[已脱敏坐标]", s)
    s = _GPS_COMMA_PAIR_RE.sub(_replace_if_lat_lon_pair, s)
    s = _GPS_PAREN_SPACE_PAIR_RE.sub(_replace_if_lat_lon_pair, s)
    s = _GPS_SPACE_PAIR_RE.sub(_replace_if_lat_lon_pair, s)
    return re.sub(r"\s+", " ", s).strip()


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """In-memory Haversine distance in meters. Coordinates are discarded immediately."""
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _normalize_keep_workout_type(raw_type: str, title_hint: str = "") -> tuple[str, str]:
    """Return `(canonical_type_key, display_label)` after scrubbing any embedded GPS coords."""
    cand = _scrub_gps_text(raw_type)
    # Strip redacted coordinate placeholders & bare GPS markers so they never leak into keys/titles
    cand = cand.replace("[已脱敏坐标]", " ")
    cand = re.sub(r"\b(?:gps|lat|lon|lng|coord|coords)\b", " ", cand, flags=re.IGNORECASE)
    cand = re.sub(r"[\s,，;/|:：\-_()（）\[\]]+", " ", cand).strip()
    if cand:
        norm = re.sub(r"[\s\-]+", "_", cand.lower())
        if norm in _KEEP_WORKOUT_ALIASES:
            return _KEEP_WORKOUT_ALIASES[norm]
        if cand in _KEEP_WORKOUT_ALIASES:
            return _KEEP_WORKOUT_ALIASES[cand]
        for kw, pair in _KEEP_WORKOUT_ALIASES.items():
            if len(kw) >= 2 and kw in norm:
                return pair
        safe_key = re.sub(r"[^a-z0-9_\u4e00-\u9fff]+", "_", norm).strip("_") or "workout"
        return safe_key, cand
    hint = _scrub_gps_text(title_hint).lower()
    for kw, pair in (
        ("越野跑", ("trail_running", "越野跑")),
        ("跑步", ("running", "跑步")),
        ("晨跑", ("running", "跑步")),
        ("夜跑", ("running", "跑步")),
        ("running", ("running", "跑步")),
        ("run", ("running", "跑步")),
        ("骑行", ("cycling", "骑行")),
        ("cycling", ("cycling", "骑行")),
        ("健走", ("walking", "健走")),
        ("步行", ("walking", "健走")),
        ("walking", ("walking", "健走")),
        ("徒步", ("hiking", "徒步")),
        ("登山", ("hiking", "徒步")),
        ("hiking", ("hiking", "徒步")),
        ("游泳", ("swimming", "游泳")),
        ("swimming", ("swimming", "游泳")),
        ("瑜伽", ("yoga", "瑜伽")),
        ("yoga", ("yoga", "瑜伽")),
        ("跳绳", ("jump_rope", "跳绳")),
        ("力量", ("strength", "力量训练")),
        ("健身", ("strength", "力量训练")),
        ("hiit", ("strength", "力量训练")),
    ):
        if kw in hint:
            return pair
    return "workout", "运动"


def _parse_keep_datetime(raw_str, *, localize_utc: bool = False) -> tuple[datetime | None, str, str]:
    """Parse timestamp preserving original timezone offset -> `(dt, iso_str, local_date)`.

    When `localize_utc=True` (e.g. GPX UTC `Z` timestamps), converts UTC `Z` instants into
    the host's local timezone before deriving `local_date`.
    """
    cand = _clean_date_candidate(raw_str)
    if not cand:
        return None, "", ""
    # Epoch seconds / ms
    if re.fullmatch(r"\d{9,13}(?:\.\d+)?", cand):
        num = float(cand)
        if num <= 0:
            return None, "", ""
        sec = num / 1000.0 if num >= 10**12 else num
        dt = datetime.fromtimestamp(sec, tz=timezone.utc)
        if localize_utc:
            dt = dt.astimezone()
        return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")
    is_utc_z = cand.upper().endswith("Z")
    norm = cand.replace("Z", "+00:00").replace("/", "-")
    # Date-only YYYY-MM-DD
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", norm):
        y, mo, d = norm.split("-")
        day = f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        dt = datetime.fromisoformat(f"{day}T00:00:00+00:00")
        return dt, f"{day}T00:00:00+00:00", day
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        return None, "", ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    elif localize_utc and is_utc_z:
        dt = dt.astimezone()
    return dt, dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")


def _parse_duration_sec(val, *, field_hint: str = "") -> int | None:
    if val is None or isinstance(val, bool):
        return None
    hint = field_hint.lower()
    is_minutes_field = any(k in hint for k in ("min", "分钟"))
    if isinstance(val, (int, float)):
        f = float(val)
        if math.isnan(f) or math.isinf(f) or f < 0:
            return None
        return int(round(f * 60.0 if is_minutes_field else f))
    s = str(val).strip()
    if not s:
        return None
    # HH:MM:SS or MM:SS
    m_hms = re.fullmatch(r"(\d{1,3}):(\d{1,2})(?::(\d{1,2}))?", s)
    if m_hms:
        p1, p2, p3 = int(m_hms.group(1)), int(m_hms.group(2)), m_hms.group(3)
        if p3 is not None:
            return p1 * 3600 + p2 * 60 + int(p3)
        return p1 * 60 + p2
    # Chinese or English unit strings: "1h 20m 15s", "32分钟", "1800s"
    m_unit = re.fullmatch(
        r"(?:(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours|小时))?\s*"
        r"(?:(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes|分|分钟))?\s*"
        r"(?:(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds|秒))?",
        s,
        re.IGNORECASE,
    )
    if m_unit and any(m_unit.groups()):
        h = float(m_unit.group(1) or 0)
        m = float(m_unit.group(2) or 0)
        sec = float(m_unit.group(3) or 0)
        return int(round(h * 3600 + m * 60 + sec))
    num = _safe_float(s)
    if num is None or num < 0:
        return None
    return int(round(num * 60.0 if is_minutes_field else num))


def _parse_explicit_distance_km(rec: dict, *, type_key: str = "") -> float | None:
    """Extract distance ONLY if explicitly present (> 0). NEVER fabricate.

    Auto-detects meters (> 300) on bare numeric `"distance"` for running/walking/hiking
    (e.g. `running_page` JSON exports in meters).
    """
    # Check explicit km fields first
    for k in ("distance_km", "distanceKm", "距离(公里)", "距离(km)", "公里数"):
        val = _pick_first(rec, (k,))
        if val is not None:
            km = _parse_distance_value(val, default_unit="km")
            if km is not None:
                return km
    # Check explicit meter fields
    for k in ("distance_m", "distance_meters", "distanceMeters", "距离(米)", "距离(m)"):
        val = _pick_first(rec, (k,))
        if val is not None:
            km = _parse_distance_value(val, default_unit="m")
            if km is not None:
                return km
    # Check generic distance field + optional distance_unit
    val = _pick_first(rec, ("distance", "total_distance", "距离"))
    if val is not None:
        raw_unit = _pick_first(rec, ("distance_unit", "distanceUnit", "unit", "距离单位"))
        if raw_unit is not None:
            unit_hint = str(raw_unit).strip().lower()
            default_unit = "m" if unit_hint in ("m", "meter", "meters", "metre", "metres", "米") else "km"
            return _parse_distance_value(val, default_unit=default_unit)
        # Bare numeric distance without explicit unit: running_page exports meters (e.g. 5200 -> 5.20 km)
        if type_key in ("running", "walking", "trail_running", "hiking"):
            s_val = str(val).strip() if not isinstance(val, (int, float)) else str(val)
            if re.fullmatch(r"\d+(?:\.\d+)?", s_val):
                num = _safe_float(s_val)
                if num is not None and num > 300.0:
                    return num / 1000.0
        return _parse_distance_value(val, default_unit="km")
    return None


def _parse_distance_value(raw, *, default_unit: str = "km") -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        f = float(raw)
        if math.isnan(f) or math.isinf(f) or f <= 0:
            return None
        return (f / 1000.0) if default_unit == "m" else f
    s = str(raw).strip()
    if not s or s.lower() in ("none", "null", "na", "n/a", "-", "--", "未记录"):
        return None
    m_km = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:km|公里|千米)", s, re.IGNORECASE)
    if m_km:
        f = float(m_km.group(1))
        return f if f > 0 else None
    m_m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:m|meters?|metres?|米)", s, re.IGNORECASE)
    if m_m:
        f = float(m_m.group(1))
        return (f / 1000.0) if f > 0 else None
    num = _safe_float(s)
    if num is None or num <= 0:
        return None
    return (num / 1000.0) if default_unit == "m" else num


def _parse_keep_gpx(cs, path: Path) -> list[dict]:
    """Parse GPX 1.0/1.1 file via stdlib ElementTree; compute Haversine in memory and discard ALL lat/lon."""
    if path.is_symlink() or not path.exists() or not path.is_file():
        raise cs.Failure("size" if path.is_symlink() else "scope")
    if path.stat().st_size > _MAX_FILE_BYTES:
        raise cs.Failure("size")
    raw_bytes = path.read_bytes()
    if len(raw_bytes) > _MAX_FILE_BYTES:
        raise cs.Failure("size")
    if hasattr(cs, "_decode_xml_text_safe"):
        text = cs._decode_xml_text_safe(raw_bytes, allow_doctype=False)
    else:
        if hasattr(cs, "_reject_unsafe_xml"):
            cs._reject_unsafe_xml(raw_bytes, allow_doctype=False)
        text = _read_text_safe(cs, path)
        if _XML_DOCTYPE_RE.search(text):
            raise cs.Failure("format")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise cs.Failure("format") from None

    if _local_tag(root.tag).lower() != "gpx":
        raise cs.Failure("format")

    meta_time = ""
    meta_name = ""
    for child in root:
        ctag = _local_tag(child.tag).lower()
        if ctag == "metadata":
            for mc in child:
                mtag = _local_tag(mc.tag).lower()
                if mtag == "time" and mc.text:
                    meta_time = mc.text.strip()
                elif mtag == "name" and mc.text:
                    meta_name = mc.text.strip()
        elif ctag == "time" and child.text and not meta_time:
            meta_time = child.text.strip()
        elif ctag == "name" and child.text and not meta_name:
            meta_name = child.text.strip()

    tracks = [ch for ch in root if _local_tag(ch.tag).lower() == "trk"]
    routes = [ch for ch in root if _local_tag(ch.tag).lower() == "rte"] if not tracks else []
    containers = tracks if tracks else routes

    workouts: list[dict] = []
    fallback_iso = _file_mtime_iso(path)

    for container in containers:
        cname = ""
        ctype = ""
        cdesc = ""
        ext_duration_sec: int | None = None
        ext_calories: int | None = None
        ext_distance_km: float | None = None

        segments_pts: list[list[tuple[float, float, float | None, datetime | None, str]]] = []
        hr_samples: list[int] = []

        is_route = _local_tag(container.tag).lower() == "rte"
        route_pts: list[tuple[float, float, float | None, datetime | None, str]] = []

        for elem in container:
            etag = _local_tag(elem.tag).lower()
            if etag == "name" and elem.text:
                cname = elem.text.strip()
            elif etag == "type" and elem.text:
                ctype = elem.text.strip()
            elif etag in ("desc", "cmt") and elem.text:
                cdesc = elem.text.strip()
            elif etag == "extensions":
                for sub in elem.iter():
                    stag = _local_tag(sub.tag).lower()
                    stxt = (sub.text or "").strip()
                    if not stxt:
                        continue
                    if stag in ("duration", "duration_sec", "elapsed_time"):
                        ext_duration_sec = _parse_duration_sec(stxt)
                    elif stag in ("calories", "kcal"):
                        ext_calories = _safe_int(stxt)
                    elif stag in ("distance_m", "distance"):
                        ext_distance_km = _parse_distance_value(stxt, default_unit="m")
                    elif stag == "distance_km":
                        ext_distance_km = _parse_distance_value(stxt, default_unit="km")
            elif etag == "trkseg":
                seg: list[tuple[float, float, float | None, datetime | None, str]] = []
                for pt in elem:
                    if _local_tag(pt.tag).lower() != "trkpt":
                        continue
                    parsed_pt = _extract_gpx_point_in_memory(pt, hr_samples)
                    if parsed_pt is not None:
                        seg.append(parsed_pt)
                if seg:
                    segments_pts.append(seg)
            elif is_route and etag == "rtept":
                parsed_pt = _extract_gpx_point_in_memory(elem, hr_samples)
                if parsed_pt is not None:
                    route_pts.append(parsed_pt)

        if route_pts:
            segments_pts.append(route_pts)

        # Compute distance & elevation gain purely in memory, then discard ALL lat/lon!
        total_dist_m = 0.0
        has_computed_dist = False
        elev_gain_m = 0.0
        has_elev = False
        first_dt: datetime | None = None
        last_dt: datetime | None = None
        first_day = ""
        first_iso = ""

        for seg in segments_pts:
            prev_lat: float | None = None
            prev_lon: float | None = None
            prev_dt: datetime | None = None
            prev_ele: float | None = None
            for lat, lon, ele, dt, day in seg:
                if dt is not None:
                    if first_dt is None or dt < first_dt:
                        first_dt = dt
                        first_day = day
                        first_iso = dt.isoformat(timespec="seconds")
                    if last_dt is None or dt > last_dt:
                        last_dt = dt
                if prev_lat is not None and prev_lon is not None:
                    seg_dist = _haversine_meters(prev_lat, prev_lon, lat, lon)
                    # Reject impossible GPS teleportation spikes (> 50 m/s = 180 km/h)
                    if prev_dt is not None and dt is not None:
                        delta_s = (dt - prev_dt).total_seconds()
                        if delta_s > 0 and (seg_dist / delta_s) > 50.0:
                            continue
                    total_dist_m += seg_dist
                    has_computed_dist = True
                if ele is not None:
                    if prev_ele is not None and ele > prev_ele:
                        elev_gain_m += ele - prev_ele
                        has_elev = True
                    prev_ele = ele
                prev_lat, prev_lon, prev_dt = lat, lon, dt

        # Explicitly drop raw trackpoint arrays containing lat/lon
        segments_pts.clear()
        route_pts.clear()

        if first_dt is None and meta_time:
            dt_m, iso_m, day_m = _parse_keep_datetime(meta_time, localize_utc=True)
            if dt_m is not None:
                first_dt, first_iso, first_day = dt_m, iso_m, day_m
        if first_dt is None:
            dt_f, iso_f, day_f = _parse_keep_datetime(fallback_iso, localize_utc=True)
            first_dt, first_iso, first_day = dt_f, iso_f, day_f

        duration_sec = 0
        if first_dt is not None and last_dt is not None and last_dt >= first_dt:
            duration_sec = int(round((last_dt - first_dt).total_seconds()))
        elif ext_duration_sec is not None:
            duration_sec = ext_duration_sec

        distance_km: float | None = None
        if has_computed_dist and total_dist_m > 0:
            distance_km = total_dist_m / 1000.0
        elif ext_distance_km is not None:
            distance_km = ext_distance_km

        title_clean = _scrub_gps_text(cname or meta_name)
        desc_clean = _scrub_gps_text(cdesc)
        type_clean = _scrub_gps_text(ctype)
        type_key, type_label = _normalize_keep_workout_type(type_clean, title_hint=title_clean)

        avg_hr = int(round(sum(hr_samples) / len(hr_samples))) if hr_samples else None
        max_hr = max(hr_samples) if hr_samples else None

        if not first_day:
            continue

        ts_ms = int(first_dt.timestamp() * 1000) if first_dt is not None else cs.millis(fallback_iso)
        workouts.append(
            {
                "dedup_key": (first_day, int(duration_sec), type_key),
                "local_date": first_day,
                "start_iso": first_iso or fallback_iso,
                "duration_sec": int(duration_sec),
                "type_key": type_key,
                "type_label": type_label,
                "distance_km": distance_km,
                "calories": ext_calories,
                "avg_hr": avg_hr,
                "max_hr": max_hr,
                "elev_gain_m": elev_gain_m if has_elev else None,
                "title": title_clean,
                "note": desc_clean,
                "sources": ["GPX"],
                "ts_ms": ts_ms,
            }
        )
    return workouts


def _extract_gpx_point_in_memory(pt_elem, hr_samples: list[int]):
    """Parse single GPX point strictly for in-memory computation; returns None if invalid or (0,0)."""
    lat = _safe_float(pt_elem.attrib.get("lat"))
    lon = _safe_float(pt_elem.attrib.get("lon"))
    if lat is None or lon is None or not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        return None
    # Reject Null Island (0, 0) uninitialized GPS fix points
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:
        return None
    ele: float | None = None
    dt: datetime | None = None
    day = ""
    for ch in pt_elem:
        ctag = _local_tag(ch.tag).lower()
        if ctag == "ele" and ch.text:
            ele = _safe_float(ch.text)
        elif ctag == "time" and ch.text:
            dt, _, day = _parse_keep_datetime(ch.text.strip(), localize_utc=True)
        elif ctag == "extensions":
            for sub in ch.iter():
                if _local_tag(sub.tag).lower() in ("hr", "heartrate", "heart_rate") and sub.text:
                    hv = _safe_int(sub.text)
                    if hv is not None and 25 <= hv <= 240:
                        hr_samples.append(hv)
    return (lat, lon, ele, dt, day)


def _normalize_keep_summary_dict(cs, rec: dict, fallback_iso: str) -> dict | None:
    """Parse Keep workout summary JSON/CSV record; strips all GPS fields and never fabricates distance."""
    if not isinstance(rec, dict):
        return None

    raw_date = _pick_first(
        rec,
        ("local_date", "start_date_local", "start_time", "started_at", "start_date", "date", "time", "timestamp", "本地日期", "开始时间", "运动日期", "日期"),
    )
    dt, start_iso, local_date = _parse_keep_datetime(raw_date)
    if not local_date:
        return None

    # Duration
    duration_sec: int | None = None
    for dk in (
        "duration_sec",
        "duration_seconds",
        "durationSeconds",
        "elapsed_time",
        "moving_time",
        "时长(秒)",
        "duration",
        "时长",
        "duration_min",
        "duration_minutes",
        "时长(分钟)",
    ):
        val = _pick_first(rec, (dk,))
        if val is not None:
            duration_sec = _parse_duration_sec(val, field_hint=dk)
            if duration_sec is not None:
                break
    if duration_sec is None:
        return None

    raw_type = _scrub_gps_text(
        str(
            _pick_first(rec, ("workout_type", "sport_type", "activity_type", "exercise_type", "type", "category", "运动类型", "项目", "类型"))
            or ""
        )
    )
    raw_title = _scrub_gps_text(str(_pick_first(rec, ("title", "name", "workout_name", "标题", "名称")) or ""))
    raw_note = _scrub_gps_text(str(_pick_first(rec, ("note", "notes", "memo", "feeling", "备注", "心得")) or ""))
    type_key, type_label = _normalize_keep_workout_type(raw_type, title_hint=raw_title)

    # STRICT: distance ONLY if explicitly present (> 0) — NEVER fabricate!
    distance_km = _parse_explicit_distance_km(rec, type_key=type_key)

    calories = _safe_int(_pick_first(rec, ("calories", "kcal", "energy", "active_calories", "消耗", "卡路里", "千卡")))
    avg_hr = _safe_int(_pick_first(rec, ("avg_hr", "avg_heart_rate", "average_heart_rate", "平均心率")))
    max_hr = _safe_int(_pick_first(rec, ("max_hr", "max_heart_rate", "最大心率")))
    elev_gain = _safe_float(_pick_first(rec, ("elevation_gain_m", "elev_gain_m", "climb_m", "累计爬升")))

    ts_ms = int(dt.timestamp() * 1000) if dt is not None else cs.millis(fallback_iso)
    return {
        "dedup_key": (local_date, int(duration_sec), type_key),
        "local_date": local_date,
        "start_iso": start_iso or fallback_iso,
        "duration_sec": int(duration_sec),
        "type_key": type_key,
        "type_label": type_label,
        "distance_km": distance_km,
        "calories": calories if (calories is not None and calories >= 0) else None,
        "avg_hr": avg_hr if (avg_hr is not None and 25 <= avg_hr <= 240) else None,
        "max_hr": max_hr if (max_hr is not None and 25 <= max_hr <= 240) else None,
        "elev_gain_m": elev_gain if (elev_gain is not None and elev_gain >= 0) else None,
        "title": raw_title,
        "note": raw_note,
        "sources": ["摘要"],
        "ts_ms": ts_ms,
    }


def _merge_keep_workout(existing: dict, incoming: dict) -> dict:
    """Merge duplicates sharing the same (local_date, duration_sec, workout_type)."""
    merged = dict(existing)
    if existing["distance_km"] is None and incoming["distance_km"] is not None:
        merged["distance_km"] = incoming["distance_km"]
    if existing["calories"] is None and incoming["calories"] is not None:
        merged["calories"] = incoming["calories"]
    if existing["avg_hr"] is None and incoming["avg_hr"] is not None:
        merged["avg_hr"] = incoming["avg_hr"]
    if existing["max_hr"] is None and incoming["max_hr"] is not None:
        merged["max_hr"] = incoming["max_hr"]
    if existing["elev_gain_m"] is None and incoming["elev_gain_m"] is not None:
        merged["elev_gain_m"] = incoming["elev_gain_m"]
    if incoming["title"] and not existing["title"]:
        merged["title"] = incoming["title"]
    if incoming["note"]:
        if not existing["note"]:
            merged["note"] = incoming["note"]
        elif incoming["note"] not in existing["note"]:
            merged["note"] = existing["note"] + "\n" + incoming["note"]
    merged["sources"] = sorted(set(existing["sources"]) | set(incoming["sources"]))
    if incoming["ts_ms"] > existing["ts_ms"]:
        merged["ts_ms"] = incoming["ts_ms"]
        merged["start_iso"] = incoming["start_iso"]
    return merged


def _extract_keep_json_items(payload) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for k in ("workouts", "activities", "records", "exercises", "items", "data", "list"):
            val = payload.get(k)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        return [payload]
    return []


def keep_fitness_sync(cs, scope=""):
    """Sync Keep GPX 1.0/1.1 & workout summaries with GPS stripping, strict dedup, and no distance fabrication."""
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if _SCHEME_RE.match(raw_scope):
        raise cs.Failure("destination")
    target = Path(raw_scope).expanduser()
    files = _iter_safe_files(cs, target, (".gpx", ".csv", ".json", ".jsonl", ".ndjson"))
    if not files:
        raise cs.Failure("empty")

    merged_by_key: dict[tuple[str, int, str], dict] = {}

    for fpath in files:
        fallback_iso = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        parsed_workouts: list[dict] = []

        if suf == ".gpx":
            parsed_workouts = _parse_keep_gpx(cs, fpath)
        elif suf == ".csv":
            text = _read_text_safe(cs, fpath)
            for row in _read_csv_dicts(text)[:_MAX_RECORDS]:
                w = _normalize_keep_summary_dict(cs, row, fallback_iso)
                if w is not None:
                    parsed_workouts.append(w)
        elif suf in (".jsonl", ".ndjson"):
            text = _read_text_safe(cs, fpath)
            for obj in _read_jsonl_dicts(cs, text)[:_MAX_RECORDS]:
                w = _normalize_keep_summary_dict(cs, obj, fallback_iso)
                if w is not None:
                    parsed_workouts.append(w)
        else:
            text = _read_text_safe(cs, fpath)
            try:
                payload = json.loads(text)
            except ValueError:
                raise cs.Failure("format") from None
            for it in _extract_keep_json_items(payload)[:_MAX_RECORDS]:
                w = _normalize_keep_summary_dict(cs, it, fallback_iso)
                if w is not None:
                    parsed_workouts.append(w)

        for w in parsed_workouts:
            dk = w["dedup_key"]
            if dk in merged_by_key:
                merged_by_key[dk] = _merge_keep_workout(merged_by_key[dk], w)
            else:
                merged_by_key[dk] = w

    if not merged_by_key:
        raise cs.Failure("empty")

    ordered = sorted(
        merged_by_key.values(),
        key=lambda w: (w["local_date"], w["ts_ms"], w["duration_sec"], w["type_key"]),
        reverse=True,
    )[:_MAX_RECORDS]

    rows = []
    for w in ordered:
        dist_display = f"{w['distance_km']:.2f} km" if w["distance_km"] is not None else "未记录"
        lines = [
            f"本地日期：{w['local_date']}",
            f"运动类型：{w['type_label']}",
            f"时长：{_format_hms(w['duration_sec'])}（{w['duration_sec']} 秒）",
            f"距离：{dist_display}",
        ]
        if w["calories"] is not None:
            lines.append(f"消耗：{w['calories']} kcal")
        if w["avg_hr"] is not None:
            hr_line = f"平均心率：{w['avg_hr']} bpm"
            if w["max_hr"] is not None:
                hr_line += f"（最大 {w['max_hr']} bpm）"
            lines.append(hr_line)
        elif w["max_hr"] is not None:
            lines.append(f"最大心率：{w['max_hr']} bpm")
        if w["elev_gain_m"] is not None and w["elev_gain_m"] > 0:
            lines.append(f"累计爬升：{w['elev_gain_m']:.0f} m")
        if w["title"]:
            lines.append(f"运动名称：{w['title']}")
        if w["note"]:
            lines.append(f"备注：{w['note']}")
        lines.append("数据来源：" + " + ".join(w["sources"]))
        lines.append("隐私保护：已彻底剥离全部 GPS 经纬度与原始轨迹点，仅供个人运动复盘（非医疗诊断）。")

        key = f"keep-fitness:workout:{w['local_date']}:{w['duration_sec']}:{w['type_key']}"
        # Defense-in-depth final GPS scrubbing pass on rendered title and body lines
        safe_title = _scrub_gps_text(f"Keep 运动 · {w['local_date']} · {w['type_label']}")
        safe_body = "\n".join(_scrub_gps_text(ln) for ln in lines)
        rows.append(
            cs.entry(
                key,
                str(w["ts_ms"]),
                safe_title,
                safe_body,
                mine=1,
            )
        )
    return rows


# ===========================================================================
# 4. Bilibili Community Adapter (`bilibili_community_sync`)
# ===========================================================================

_BILI_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:www\.|m\.)?bilibili\.com/video/(?:BV[0-9A-Za-z]{8,14}|av\d+)/?"
    r"|b23\.tv/[A-Za-z0-9_-]+"
    r")(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.IGNORECASE,
)
_BILI_BVID_RE = re.compile(r"\bBV([0-9A-Za-z]{8,14})\b", re.IGNORECASE)
_BILI_AVID_RE = re.compile(r"(?:/video/|\b)av(\d{4,15})\b", re.IGNORECASE)
_BILI_B23_RE = re.compile(r"b23\.tv/([A-Za-z0-9_-]{4,24})", re.IGNORECASE)
_BILI_BRACKET_TITLE_RE = re.compile(r"【([^】]{1,200})】")


def _normalize_bvid(raw: str) -> str:
    """Preserve exact Base58 case after canonical uppercase 'BV' prefix."""
    s = str(raw or "").strip()
    m = _BILI_BVID_RE.search(s)
    if m:
        return "BV" + m.group(1)
    return ""


def _parse_bili_timestamp_sec(raw) -> int | None:
    """Parse ?t=125, ?t=125.5, ?t=2m5s, ?t=1h2m5s, or '02:05' into seconds."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        f = float(raw)
        if math.isnan(f) or math.isinf(f) or f < 0:
            return None
        return int(f)
    s = str(raw).strip()
    if not s:
        return None
    # Pure number (seconds, possibly float like 125.5)
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return int(float(s))
    # HH:MM:SS or MM:SS
    m_hms = re.fullmatch(r"(\d{1,3}):(\d{1,2})(?::(\d{1,2}))?", s)
    if m_hms:
        p1, p2, p3 = int(m_hms.group(1)), int(m_hms.group(2)), m_hms.group(3)
        if p3 is not None:
            return p1 * 3600 + p2 * 60 + int(p3)
        return p1 * 60 + p2
    # 1h2m5s / 2m5s / 125s
    m_dur = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s?)?", s, re.IGNORECASE)
    if m_dur and any(m_dur.groups()):
        h = int(m_dur.group(1) or 0)
        m = int(m_dur.group(2) or 0)
        sec = int(float(m_dur.group(3) or 0))
        return h * 3600 + m * 60 + sec
    return None


def _parse_bili_url_parts(raw_url: str) -> tuple[str, str, int, int | None]:
    """Return `(video_id, short_code, page, timestamp_sec)` from a Bilibili URL."""
    clean = _sanitize_http_url(raw_url)
    if not clean:
        return "", "", 1, None
    p = url.urlsplit(clean)
    qs = url.parse_qs(p.query, keep_blank_values=False)

    vid = _normalize_bvid(clean)
    short_code = ""
    if not vid:
        m_av = _BILI_AVID_RE.search(p.path)
        if m_av:
            vid = f"av{m_av.group(1)}"
    if not vid:
        m_b23 = _BILI_B23_RE.search(clean)
        if m_b23:
            cand = m_b23.group(1)
            bv_in_b23 = _normalize_bvid(cand)
            if bv_in_b23:
                vid = bv_in_b23
            else:
                short_code = cand

    page = 1
    if "p" in qs and qs["p"]:
        pv = _safe_int(qs["p"][0])
        if pv is not None and pv >= 1:
            page = pv

    t_sec: int | None = None
    for tk in ("t", "time"):
        if tk in qs and qs[tk]:
            t_sec = _parse_bili_timestamp_sec(qs[tk][0])
            if t_sec is not None:
                break
    if t_sec is None and "start_progress" in qs and qs["start_progress"]:
        ms_val = _safe_int(qs["start_progress"][0])
        if ms_val is not None and ms_val >= 0:
            t_sec = int(ms_val // 1000)

    return vid, short_code, page, t_sec


def _build_bili_watch_record(
    cs,
    *,
    video_id: str,
    short_code: str,
    page: int,
    part_title: str,
    timestamp_sec: int | None,
    title: str,
    original_url: str,
    author: str,
    tags: list[str],
    my_note: str,
    desc: str,
    raw_date,
    fallback_iso: str,
) -> dict:
    clean_url = _sanitize_http_url(original_url)
    u_vid, u_short, u_page, u_t = _parse_bili_url_parts(clean_url)

    resolved_vid = _normalize_bvid(video_id) or (video_id.strip() if video_id.strip().lower().startswith("av") else "") or u_vid
    resolved_short = short_code or u_short
    resolved_page = max(1, page if page >= 1 else u_page)
    resolved_t = timestamp_sec if timestamp_sec is not None else u_t

    canonical_url = clean_url
    if resolved_vid:
        base = f"https://www.bilibili.com/video/{resolved_vid}"
        qparts = []
        if resolved_page > 1:
            qparts.append(f"p={resolved_page}")
        if resolved_t is not None:
            qparts.append(f"t={resolved_t}")
        canonical_url = base + ("?" + "&".join(qparts) if qparts else "")
    elif resolved_short and "b23.tv" in clean_url.lower():
        # Strip tracking query parameters from b23.tv short links (keep only p/t if present)
        base = f"https://b23.tv/{resolved_short}"
        qparts = []
        if resolved_page > 1:
            qparts.append(f"p={resolved_page}")
        if resolved_t is not None:
            qparts.append(f"t={resolved_t}")
        canonical_url = base + ("?" + "&".join(qparts) if qparts else "")

    if resolved_vid:
        dedup_key = ("watch", resolved_vid, resolved_page)
        entry_key = f"bilibili-community:watch:{resolved_vid}:p{resolved_page}"
    elif resolved_short:
        dedup_key = ("watch", f"b23_{resolved_short}", resolved_page)
        entry_key = f"bilibili-community:watch:b23_{resolved_short}:p{resolved_page}"
    else:
        sig = f"{title.lower()}|{resolved_page}|{my_note[:100].lower()}"
        h = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
        dedup_key = ("watch", f"local_{h}", resolved_page)
        entry_key = f"bilibili-community:watch:local_{h}:p{resolved_page}"

    stamp = _parse_stamp(cs, raw_date, fallback_iso)
    ts_ms = cs.millis(stamp)
    timestamps = [resolved_t] if resolved_t is not None else []
    return {
        "mode": "watch",
        "dedup_key": dedup_key,
        "entry_key": entry_key,
        "bvid": resolved_vid,
        "page": resolved_page,
        "part_title": str(part_title or "").strip(),
        "timestamps": timestamps,
        "title": str(title or "").strip(),
        "url": canonical_url,
        "author": str(author or "").strip(),
        "tags": _normalize_tags(tags),
        "my_note": str(my_note or "").strip(),
        "desc": str(desc or "").strip(),
        "stamp": stamp,
        "ts_ms": ts_ms,
        "has_explicit_date": bool(_clean_date_candidate(raw_date)),
    }


def _parse_bili_text_block(cs, block: str, fallback_iso: str) -> dict | None:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if not lines:
        return None
    full = "\n".join(lines)
    urls = [_sanitize_http_url(m.group(0)) for m in _BILI_URL_RE.finditer(full)]
    urls = [u for u in urls if u]
    primary_url = urls[0] if urls else ""

    title = ""
    author = ""
    part_title = ""
    my_notes: list[str] = []
    tags = _extract_inline_hashtags(full)
    raw_date = ""
    free_lines: list[str] = []

    for ln in lines:
        m = _NOTE_LABEL_RE.match(ln)
        if m:
            my_notes.append(m.group(1).strip())
            continue
        m = _TAGS_LABEL_RE.match(ln)
        if m:
            tags = _merge_tag_lists(tags, _normalize_tags(m.group(1)))
            continue
        m = _AUTHOR_LABEL_RE.match(ln)
        if m:
            author = author or m.group(1).strip()
            continue
        m = _TITLE_LABEL_RE.match(ln)
        if m:
            title = title or m.group(1).strip()
            continue
        m = _DATE_LABEL_RE.match(ln)
        if m:
            raw_date = raw_date or m.group(1).strip()
            continue

        # Standard Bilibili mobile share: "【视频标题-哔哩哔哩】 https://..."
        m_br = _BILI_BRACKET_TITLE_RE.search(ln)
        if m_br and not title:
            cand_t = re.sub(r"[-—]\s*哔哩哔哩\s*$", "", m_br.group(1)).strip()
            if cand_t:
                title = cand_t

        cleaned = _BILI_URL_RE.sub(" ", ln)
        cleaned = _BILI_BRACKET_TITLE_RE.sub(" ", cleaned)
        cleaned = re.sub(r"^[-*•\d.)\s]+", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -—|:：")
        if cleaned:
            free_lines.append(cleaned)

    if not title and free_lines:
        title = free_lines[0][:160]
        if len(free_lines) > 1:
            my_notes.extend(free_lines[1:])
    elif free_lines:
        # Remaining free lines when title came from 【...】 become notes
        for fl in free_lines:
            if fl != title and fl not in my_notes:
                my_notes.append(fl)

    u_vid, u_short, u_page, u_t = _parse_bili_url_parts(primary_url)
    inline_bvid = _normalize_bvid(full) if not u_vid else u_vid
    if not primary_url and not inline_bvid and not title and not my_notes:
        return None

    return _build_bili_watch_record(
        cs,
        video_id=inline_bvid,
        short_code=u_short,
        page=u_page,
        part_title=part_title,
        timestamp_sec=u_t,
        title=title,
        original_url=primary_url,
        author=author,
        tags=tags,
        my_note="\n".join(my_notes).strip(),
        desc="",
        raw_date=raw_date,
        fallback_iso=fallback_iso,
    )


def _is_bili_creator_record(rec: dict, container_mode: str = "auto") -> bool:
    if container_mode == "watch":
        return False
    if container_mode == "creator":
        return True
    mode = str(rec.get("mode") or rec.get("source_kind") or rec.get("export_type") or "").lower()
    if "creator" in mode or "toy" in mode or "openapi" in mode:
        return True
    # In auto mode, explicit watchlist bookmark/episode fields take precedence over attached stats
    raw_url = str(_pick_first(rec, ("url", "link", "video_url", "share_url", "链接", "分享链接")) or "")
    _, _, u_page, u_t = _parse_bili_url_parts(raw_url)
    has_watch_signals = (
        u_page > 1
        or u_t is not None
        or _pick_first(rec, ("page", "p", "part", "episode", "timestamp_sec", "t", "time_sec", "bookmark_sec", "bookmark_time", "分P", "时间戳"))
        is not None
    )
    if has_watch_signals and not isinstance(rec.get("arc"), dict):
        return False
    if isinstance(rec.get("arc"), dict) or isinstance(rec.get("stat"), dict) or isinstance(rec.get("metrics"), dict):
        return True
    metric_keys = {"view", "views", "play", "pv", "uv", "like", "coin", "favorite", "danmaku", "reply", "share"}
    present = sum(1 for k in metric_keys if k in rec and rec[k] is not None)
    return present >= 2 if ("pv" in rec or "uv" in rec) else present >= 3


def _normalize_bili_creator_dict(cs, rec: dict, fallback_iso: str) -> dict | None:
    if not isinstance(rec, dict):
        return None
    arc = rec.get("arc") if isinstance(rec.get("arc"), dict) else rec
    stat = rec.get("stat") if isinstance(rec.get("stat"), dict) else (
        rec.get("metrics") if isinstance(rec.get("metrics"), dict) else rec
    )

    raw_url = str(_pick_first(arc, ("url", "link", "video_url")) or _pick_first(rec, ("url", "link")) or "").strip()
    raw_bvid = str(_pick_first(arc, ("bvid", "bv", "BV号")) or _pick_first(rec, ("bvid", "bv")) or "").strip()
    bvid = _normalize_bvid(raw_bvid) or _normalize_bvid(raw_url)
    if not bvid:
        aid = _pick_first(arc, ("aid", "avid", "id"))
        if aid is not None and str(aid).strip().isdigit():
            bvid = f"av{str(aid).strip()}"

    title = str(_pick_first(arc, ("title", "name", "标题")) or _pick_first(rec, ("title", "name")) or "").strip()
    if not bvid and not title:
        return None

    tname = str(_pick_first(arc, ("tname", "type_name", "partition", "category", "分区")) or "").strip()
    author_raw = _pick_first(arc, ("author", "owner", "up", "creator", "UP主"))
    if isinstance(author_raw, dict):
        author = str(author_raw.get("name") or "").strip()
    else:
        author = str(author_raw or "").strip()

    duration_sec = _parse_duration_sec(_pick_first(arc, ("duration", "duration_sec", "时长")))
    my_note = str(_pick_first(rec, ("my_note", "note", "notes", "memo", "备注")) or "").strip()
    desc = str(_pick_first(arc, ("desc", "description", "intro", "简介")) or "").strip()
    tags = _normalize_tags(_pick_first(arc, ("tags", "tag", "标签")) or _pick_first(rec, ("tags", "tag")))

    metrics: dict[str, int] = {}
    for key, aliases in (
        ("view", ("view", "views", "play", "play_count", "pv", "播放")),
        ("uv", ("uv", "unique_visitors", "访客")),
        ("like", ("like", "likes", "like_count", "点赞")),
        ("coin", ("coin", "coins", "coin_count", "投币")),
        ("favorite", ("favorite", "fav", "favorites", "favorite_count", "收藏")),
        ("danmaku", ("danmaku", "dm", "danmaku_count", "弹幕")),
        ("reply", ("reply", "comment", "comments", "reply_count", "评论")),
        ("share", ("share", "shares", "share_count", "分享")),
    ):
        val = _safe_int(_pick_first(stat, aliases))
        if val is not None and val >= 0:
            metrics[key] = val

    raw_date = _pick_first(
        arc,
        ("pubdate", "ptime", "ctime", "published_at", "created_at", "date", "time", "发布时间"),
    ) or _pick_first(rec, ("exported_at", "updated_at", "time"))
    stamp = _parse_stamp(cs, raw_date, fallback_iso)
    ts_ms = cs.millis(stamp)

    canonical_url = f"https://www.bilibili.com/video/{bvid}" if bvid else _sanitize_http_url(raw_url)
    dedup_id = bvid or hashlib.sha256(title.encode("utf-8")).hexdigest()[:16]
    return {
        "mode": "creator",
        "dedup_key": ("creator", dedup_id, 1),
        "entry_key": f"bilibili-community:creator:{dedup_id}",
        "bvid": bvid,
        "page": 1,
        "tname": tname,
        "duration_sec": duration_sec,
        "metrics": metrics,
        "title": title,
        "url": canonical_url,
        "author": author,
        "tags": tags,
        "my_note": my_note,
        "desc": desc,
        "stamp": stamp,
        "ts_ms": ts_ms,
        "has_explicit_date": bool(_clean_date_candidate(raw_date)),
    }


def _normalize_bili_dict(cs, rec: dict, fallback_iso: str, *, container_mode: str = "auto") -> dict | None:
    if not isinstance(rec, dict):
        return None
    if _is_bili_creator_record(rec, container_mode):
        return _normalize_bili_creator_dict(cs, rec, fallback_iso)

    raw_share = str(_pick_first(rec, ("share_text", "raw_text", "分享文本")) or "").strip()
    parsed_share = _parse_bili_text_block(cs, raw_share, fallback_iso) if raw_share else None

    raw_url = str(
        _pick_first(rec, ("url", "link", "video_url", "share_url", "链接", "分享链接"))
        or (parsed_share["url"] if parsed_share else "")
        or ""
    ).strip()
    u_vid, u_short, u_page, u_t = _parse_bili_url_parts(raw_url)

    raw_bvid = str(
        _pick_first(rec, ("bvid", "bv", "video_id", "aid", "BV号"))
        or (parsed_share["bvid"] if parsed_share else "")
        or u_vid
        or ""
    ).strip()

    raw_page = _safe_int(_pick_first(rec, ("page", "p", "part", "episode", "分P", "集数")))
    if raw_page is not None and raw_page >= 1:
        page = raw_page
    elif u_page > 1:
        page = u_page
    elif parsed_share and parsed_share["page"] > 1:
        page = parsed_share["page"]
    else:
        page = 1

    raw_t = _pick_first(rec, ("timestamp_sec", "t", "time_sec", "bookmark_sec", "bookmark_time", "progress_sec", "时间戳", "空降时间"))
    t_sec = _parse_bili_timestamp_sec(raw_t)
    if t_sec is None:
        t_sec = u_t
    if t_sec is None and parsed_share and parsed_share["timestamps"]:
        t_sec = parsed_share["timestamps"][0]

    part_title = str(_pick_first(rec, ("part_title", "episode_title", "分P标题")) or "").strip()
    title = str(
        _pick_first(rec, ("title", "name", "video_title", "标题", "视频标题"))
        or (parsed_share["title"] if parsed_share else "")
        or ""
    ).strip()
    author_raw = _pick_first(rec, ("author", "upper", "owner", "up", "creator", "UP主"))
    if isinstance(author_raw, dict):
        author = str(author_raw.get("name") or "").strip()
    else:
        author = str(author_raw or (parsed_share["author"] if parsed_share else "") or "").strip()

    my_note = str(
        _pick_first(rec, ("my_note", "user_note", "note", "notes", "memo", "comment", "我的备注", "个人笔记", "备注", "笔记"))
        or ""
    ).strip()
    if parsed_share and parsed_share["my_note"] and parsed_share["my_note"] not in my_note:
        my_note = (my_note + "\n" + parsed_share["my_note"]).strip() if my_note else parsed_share["my_note"]

    desc = str(_pick_first(rec, ("desc", "description", "intro", "简介")) or "").strip()
    tags = _normalize_tags(_pick_first(rec, ("tags", "tag", "topics", "标签")))
    if parsed_share and parsed_share["tags"]:
        tags = _merge_tag_lists(tags, parsed_share["tags"])
    raw_date = _pick_first(rec, ("saved_at", "collected_at", "created_at", "time", "date", "收藏时间", "时间"))

    if not raw_url and not raw_bvid and not title and not my_note:
        return None

    return _build_bili_watch_record(
        cs,
        video_id=raw_bvid,
        short_code=u_short,
        page=page,
        part_title=part_title,
        timestamp_sec=t_sec,
        title=title,
        original_url=raw_url,
        author=author,
        tags=tags,
        my_note=my_note,
        desc=desc,
        raw_date=raw_date,
        fallback_iso=fallback_iso,
    )


def _merge_bili_record(existing: dict, incoming: dict) -> dict:
    merged = dict(existing)
    if incoming["title"] and len(incoming["title"]) > len(existing["title"]):
        merged["title"] = incoming["title"]
    if incoming["author"] and not existing["author"]:
        merged["author"] = incoming["author"]
    merged["tags"] = _merge_tag_lists(existing["tags"], incoming["tags"])
    if incoming["my_note"]:
        if not existing["my_note"]:
            merged["my_note"] = incoming["my_note"]
        elif incoming["my_note"] not in existing["my_note"]:
            merged["my_note"] = existing["my_note"] + "\n" + incoming["my_note"]
    if incoming["desc"] and len(incoming["desc"]) > len(existing["desc"]):
        merged["desc"] = incoming["desc"]

    if existing["mode"] == "watch":
        if incoming.get("part_title") and not existing.get("part_title"):
            merged["part_title"] = incoming["part_title"]
        ts_list = list(existing["timestamps"])
        for t in incoming["timestamps"]:
            if t not in ts_list:
                ts_list.append(t)
        merged["timestamps"] = ts_list[:10]
        if merged["bvid"] and merged["timestamps"]:
            q = []
            if merged["page"] > 1:
                q.append(f"p={merged['page']}")
            q.append(f"t={merged['timestamps'][0]}")
            merged["url"] = f"https://www.bilibili.com/video/{merged['bvid']}?" + "&".join(q)
    else:
        m_metrics = dict(existing.get("metrics", {}))
        m_metrics.update(incoming.get("metrics", {}))
        merged["metrics"] = m_metrics
        if incoming.get("tname") and not existing.get("tname"):
            merged["tname"] = incoming["tname"]
        if incoming.get("duration_sec") is not None and existing.get("duration_sec") is None:
            merged["duration_sec"] = incoming["duration_sec"]

    if incoming["has_explicit_date"] and (not existing["has_explicit_date"] or incoming["ts_ms"] > existing["ts_ms"]):
        merged["stamp"] = incoming["stamp"]
        merged["ts_ms"] = incoming["ts_ms"]
        merged["has_explicit_date"] = True
    return merged


def _extract_bili_json_groups(payload) -> list[tuple[list[dict], str]]:
    """Return list of `(records, container_mode)` where container_mode is 'watch', 'creator', or 'auto'."""
    if isinstance(payload, list):
        return [([x for x in payload if isinstance(x, dict)], "auto")]
    if not isinstance(payload, dict):
        return []

    src = str(payload.get("source") or payload.get("export_type") or payload.get("tool") or "").lower()
    top_creator = any(k in src for k in ("bilibili/toy", "toy", "creator", "openapi"))

    groups: list[tuple[list[dict], str]] = []
    # Dual-mode container supporting both share watchlist & creator metrics in one file
    for wk in ("watchlist", "share_links", "watch_links", "bookmarks"):
        val = payload.get(wk)
        if isinstance(val, list):
            groups.append(([x for x in val if isinstance(x, dict)], "watch"))
    for ck in ("creator_videos", "creator_metrics", "archives", "arc_list"):
        val = payload.get(ck)
        if isinstance(val, list):
            groups.append(([x for x in val if isinstance(x, dict)], "creator"))

    # Nested Bilibili OpenAPI / bilibili/toy `data` envelope
    data_obj = payload.get("data")
    if isinstance(data_obj, dict):
        for ck in ("archives", "arc_list", "videos", "list", "items"):
            val = data_obj.get(ck)
            if isinstance(val, list):
                mode = "creator" if (top_creator or ck in ("archives", "arc_list")) else "auto"
                groups.append(([x for x in val if isinstance(x, dict)], mode))
                break

    if not groups:
        for gk in ("videos", "items", "records", "list", "data"):
            val = payload.get(gk)
            if isinstance(val, list):
                groups.append(([x for x in val if isinstance(x, dict)], "creator" if top_creator else "auto"))
                break

    if not groups:
        groups.append(([payload], "creator" if top_creator else "auto"))
    return groups


def bilibili_community_sync(cs, scope=""):
    """Sync Bilibili share watchlist (?p=&t=, dedup by (bvid, page)) & approved creator exports."""
    raw_scope = str(scope or "").strip()
    if not raw_scope:
        raise cs.Failure("scope")
    if _SCHEME_RE.match(raw_scope):
        raise cs.Failure("destination")
    target = Path(raw_scope).expanduser()
    files = _iter_safe_files(cs, target, (".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md", ".markdown"))
    if not files:
        raise cs.Failure("empty")

    merged_by_key: dict[tuple[str, str, int], dict] = {}
    for fpath in files:
        fallback_iso = _file_mtime_iso(fpath)
        suf = fpath.suffix.lower()
        text = _read_text_safe(cs, fpath)

        parsed_recs: list[dict] = []
        if suf == ".json":
            try:
                payload = json.loads(text)
            except ValueError:
                raise cs.Failure("format") from None
            for items, grp_mode in _extract_bili_json_groups(payload):
                for it in items[:_MAX_RECORDS]:
                    rec = _normalize_bili_dict(cs, it, fallback_iso, container_mode=grp_mode)
                    if rec is not None:
                        parsed_recs.append(rec)
        elif suf == ".csv":
            for row in _read_csv_dicts(text)[:_MAX_RECORDS]:
                rec = _normalize_bili_dict(cs, row, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)
        elif suf in (".jsonl", ".ndjson"):
            for obj in _read_jsonl_dicts(cs, text)[:_MAX_RECORDS]:
                rec = _normalize_bili_dict(cs, obj, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)
        else:
            for block in _split_text_blocks(text)[:_MAX_RECORDS]:
                rec = _parse_bili_text_block(cs, block, fallback_iso)
                if rec is not None:
                    parsed_recs.append(rec)

        for rec in parsed_recs:
            dk = rec["dedup_key"]
            if dk in merged_by_key:
                merged_by_key[dk] = _merge_bili_record(merged_by_key[dk], rec)
            else:
                merged_by_key[dk] = rec

    if not merged_by_key:
        raise cs.Failure("empty")

    ordered = sorted(
        merged_by_key.values(),
        key=lambda r: (0 if r["mode"] == "watch" else 1, -r["ts_ms"], r["entry_key"]),
    )[:_MAX_RECORDS]

    rows = []
    for rec in ordered:
        title = rec["title"] or rec["bvid"] or "B站视频"
        if rec["mode"] == "creator":
            lines = ["来源：官方 bilibili/toy 或获批创作者 OpenAPI 导出"]
            if rec["bvid"]:
                lines.append(f"BV号：{rec['bvid']}")
            if rec["author"]:
                lines.append(f"UP主：{rec['author']}")
            if rec.get("tname"):
                lines.append(f"分区：{rec['tname']}")
            if rec.get("duration_sec") is not None:
                lines.append(f"时长：{_format_hms(rec['duration_sec'])}")
            metrics = rec.get("metrics") or {}
            m_parts = []
            for label, key in (
                ("播放", "view"),
                ("访客(UV)", "uv"),
                ("点赞", "like"),
                ("投币", "coin"),
                ("收藏", "favorite"),
                ("弹幕", "danmaku"),
                ("评论", "reply"),
                ("分享", "share"),
            ):
                if key in metrics:
                    m_parts.append(f"{label} {metrics[key]}")
            if m_parts:
                lines.append("创作者数据：" + " · ".join(m_parts))
            if rec["tags"]:
                lines.append("标签：" + " ".join(f"#{t}" for t in rec["tags"]))
            if rec["url"]:
                lines.append(f"链接：{rec['url']}")
            if rec["my_note"]:
                lines.append(f"我的备注：{rec['my_note']}")
            if rec["desc"]:
                lines.append(f"简介：{rec['desc'][:2000]}")
            rows.append(
                cs.entry(
                    rec["entry_key"],
                    str(rec["ts_ms"]),
                    f"B站创作者数据 · {title}",
                    "\n".join(lines),
                    mine=1,
                )
            )
        else:
            page = rec["page"]
            lines = []
            if rec["bvid"]:
                lines.append(f"BV号：{rec['bvid']}")
            p_line = f"分P：P{page}"
            if rec.get("part_title"):
                p_line += f"（{rec['part_title']}）"
            lines.append(p_line)
            if rec["timestamps"]:
                fmt_ts = "、".join(f"{_format_hms(t)}（{t}s）" for t in rec["timestamps"])
                lines.append(f"书签时间：{fmt_ts}")
            if rec["author"]:
                lines.append(f"UP主：{rec['author']}")
            if rec["tags"]:
                lines.append("标签：" + " ".join(f"#{t}" for t in rec["tags"]))
            if rec["url"]:
                lines.append(f"链接：{rec['url']}")
            if rec["my_note"]:
                lines.append(f"我的备注：{rec['my_note']}")
            if rec["desc"] and rec["desc"] != rec["my_note"]:
                lines.append(f"简介：{rec['desc'][:2000]}")

            ep_suffix = f" (P{page})" if page > 1 else ""
            rows.append(
                cs.entry(
                    rec["entry_key"],
                    str(rec["ts_ms"]),
                    f"B站观看清单 · {title}{ep_suffix}",
                    "\n".join(lines),
                    mine=1,
                )
            )
    return rows

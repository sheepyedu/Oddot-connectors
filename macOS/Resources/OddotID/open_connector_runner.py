#!/usr/bin/env python3
"""Oddot Open Connector Platform v2 standalone runner (Python 3.9+ stdlib only).

Invoked by the Oddot macOS host or CLI with a single JSON request on stdin,
emitting a single JSON response object on stdout.

Supported actions:
  - sync: execute declarative, sync_command, remote_mcp, or stdio_mcp sync and
          atomically write <staging_dir>/snapshot.sqlite3.
  - stdio_list: handshake with a stdio_mcp server and return classified tools.
  - stdio_call: invoke tools/call on a stdio_mcp server with bounded output.
  - validate: validate a manifest.json and package directory (or .oddotpkg ZIP).
"""
from __future__ import annotations

import csv
import email
import email.policy
import email.utils
import hashlib
import html as html_lib
from html.parser import HTMLParser
import http.client
import io
import ipaddress
import json
import os
import re
import selectors
import shutil
import socket
import sqlite3
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse as urlparse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

FORMAT_ID = "oddot.connector.v2"
SCHEMA_VERSION = 2
MCP_PROTOCOL_VERSION = "2025-06-18"

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_HTTP_BYTES = 8 * 1024 * 1024
MAX_STDIO_CALL_BYTES = 512 * 1024
MAX_RECORDS = 5000
MAX_ZIP_ENTRIES = 200
MAX_ZIP_TOTAL_BYTES = 25 * 1024 * 1024
DEFAULT_SYNC_TIMEOUT_S = 60
DEFAULT_STDIO_CALL_TIMEOUT_S = 45
MAX_REDIRECTS = 3

ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,47}$")
RESERVED_IDS = frozenset({
    "oddot",
    "system",
    "local",
    "wechat",
    "default",
    "open",
    "account",
    "accounts",
    "builtin",
    "core",
})
RESERVED_ID_PREFIXES = ("open-", "local-", "account-", "community-")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+([-.][0-9A-Za-z.]+)?$")
CONFIG_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,47}$")
GITHUB_HANDLE_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
ACCENT_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]+$")
QUERY_PARAM_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
EXT_RE = re.compile(r"^\.[a-zA-Z0-9]{1,12}$")
DOMAIN_PATTERN_RE = re.compile(
    r"^(?:\*\.)?[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$"
)
PLACEHOLDER_RE = re.compile(r"\$\{(config|secret)\.([A-Za-z][A-Za-z0-9_-]*)\}")
TEMPLATE_FIELD_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.\[\]-]+)\s*\}\}")
FILESYSTEM_SCOPES = frozenset({"user_selected", "downloads", "documents", "desktop"})
_ALLOWED_COMMANDS = frozenset({"python3", "node", "npx", "uvx"})
_FORBIDDEN_ENV_KEYS = frozenset({
    "PATH",
    "HOME",
    "TMPDIR",
    "USER",
    "IFS",
    "ENV",
    "BASH_ENV",
    "NODE_OPTIONS",
})
_FORBIDDEN_ENV_PREFIXES = ("DYLD_", "LD_", "PYTHON", "ODDOT_")
_SAFE_REDIRECT_HEADERS = frozenset({"accept", "accept-encoding", "accept-language", "user-agent"})

CATEGORIES = {
    "office",
    "mapsTravel",
    "commerceLife",
    "socialMedia",
    "financeBills",
    "smartHealth",
}
DECLARED_TIERS = {"official", "localOffline", "community"}
RUNTIME_TYPES = {"remote_mcp", "stdio_mcp", "declarative", "sync_command"}
MCP_TRANSPORTS = {"streamable-http", "sse"}
MCP_AUTH_TYPES = {"none", "bearer", "header", "query", "oauth2"}
STDIO_HINTS = {"python", "node", "npx", "uvx", "binary"}
SYNC_HINTS = {"python", "node", "shell", "binary"}
DECLARATIVE_KINDS = {"http_json", "rss_atom", "local_file", "clipboard"}
USER_CONFIG_TYPES = {
    "text",
    "secret",
    "url",
    "directory",
    "file",
    "select",
    "toggle",
    "clipboard",
    "local_port_probe",
}
REDACTION_RULES = {"phone", "pickup_code", "plate", "ticket", "gps", "secrets"}

# SSRF / Metadata Protection
_LINK_LOCAL_V4 = ipaddress.ip_network("169.254.0.0/16")
_LINK_LOCAL_V6 = ipaddress.ip_network("fe80::/10")
_RFC1918_V4 = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_LOOPBACK_V4 = ipaddress.ip_network("127.0.0.0/8")
_CGNAT_V4 = ipaddress.ip_network("100.64.0.0/10")
_ULA_V6 = ipaddress.ip_network("fc00::/7")
_AWS_IMDS_V6 = ipaddress.ip_address("fd00:ec2::254")
_AWS_IMDS_V6_NET = ipaddress.ip_network("fd00:ec2::/32")
_METADATA_HOSTNAMES = {
    "metadata.google.internal",
    "metadata",
    "metadata.goog",
    "metadata.azure.com",
    "metadata.azure.internal",
    "metadata.tencentyun.com",
    "metadata.aliyun.com",
    "instance-data",
    "instance-data.ec2.internal",
}
_OBFUSCATED_IP_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+))*$", re.IGNORECASE)
_VALID_HOSTNAME_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)

# XML & static HTML / SVG safety
_XML_ENTITY_RE = re.compile(r"<!\s*ENTITY\b", re.IGNORECASE)
_XML_EXT_DTD_RE = re.compile(r"<!\s*DOCTYPE\b[^>]*(?:\bSYSTEM\b|\bPUBLIC\b|\[)", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ALLOWED_HTML_TAGS = frozenset({
    "html", "head", "meta", "title", "style", "body",
    "main", "header", "footer", "section", "article", "nav", "aside", "div", "span",
    "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr",
    "ol", "ul", "li", "dl", "dt", "dd",
    "a", "strong", "b", "em", "i", "small", "code", "pre", "kbd", "samp", "mark", "sub", "sup",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "blockquote", "figure", "figcaption", "details", "summary", "img",
})
_FORBIDDEN_HTML_TAG_REASONS = {
    "script": "script_tag",
    "iframe": "iframe_tag",
    "object": "object_or_embed_tag",
    "embed": "object_or_embed_tag",
    "applet": "object_or_embed_tag",
    "svg": "svg_tag",
    "math": "math_tag",
    "form": "form_tag",
    "base": "base_tag",
    "link": "link_tag",
    "audio": "media_tag",
    "video": "media_tag",
    "source": "media_tag",
}
_SAFE_GLOBAL_HTML_ATTRS = frozenset({
    "class", "id", "lang", "dir", "title", "role",
    "aria-label", "aria-hidden", "style",
    "colspan", "rowspan", "scope", "open",
})
_SAFE_TAG_HTML_ATTRS = {
    "a": frozenset({"href", "target", "rel"}),
    "img": frozenset({"src", "alt", "width", "height"}),
    "meta": frozenset({"charset", "name", "content", "http-equiv"}),
}
_SAFE_DATA_IMG_RE = re.compile(
    r"^data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+$",
    re.IGNORECASE,
)
_FORBIDDEN_SVG_TAGS = frozenset({
    "script", "foreignobject", "iframe", "object", "embed", "applet", "handler", "listener",
})
_HOT_UPDATE_CHANNELS = {"catalog", "custom"}
_APP_VER_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?([-.][0-9A-Za-z.]+)?$")
_GUIDE_KEYS = ("human_zh", "human_en", "agent_zh", "agent_en", "skill", "quick_html_zh", "quick_html_en")

# PII & Secret Redaction Patterns
_CN_PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?(1[3-9]\d)([- ]?)\d{4}\2(\d{4})(?!\d)")
_INTL_PHONE_RE = re.compile(r"(?<!\d)\+\d{1,3}[- ]\d{2,4}[- ]\d{3,4}[- ]\d{3,4}(?!\d)")
_PICKUP_ZH_RE = re.compile(
    r"(取件码|提货码|取货码|自提码|取餐码|核销码|兑换码|凭码)(\s*[:：是为]?\s*)[A-Za-z0-9][A-Za-z0-9-]{2,15}"
)
_PICKUP_EN_RE = re.compile(
    r"(pickup\s*code|verification\s*code|redeem\s*code|locker\s*code)(\s*[:=#]?\s*)[A-Za-z0-9][A-Za-z0-9-]{2,15}",
    re.IGNORECASE,
)
_CN_PLATE_RE = re.compile(
    r"[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼使领][A-Z][·•\s-]?[A-HJ-NP-Z0-9]{5,6}"
)
_TICKET_LABEL_RE = re.compile(
    r"(电子客票号|客票号|票号|取票号|PNR|E-Ticket|Ticket\s*No\.?)(\s*[:：#]?\s*)[A-Za-z0-9-]{5,20}",
    re.IGNORECASE,
)
_IATA_TICKET_RE = re.compile(r"(?<!\d)\d{3}-\d{10}(?!\d)")
_GPS_PAIR_RE = re.compile(
    r"(?<![A-Za-z0-9.])[-+]?(?:[1-8]?\d\.\d{3,8}|90\.0{3,8})\s*[,;/ ]\s*[-+]?(?:1[0-7]\d\.\d{3,8}|[1-9]?\d\.\d{3,8}|180\.0{3,8})(?!\d)"
)
_GPS_KV_RE = re.compile(
    r"\b(lat(?:itude)?|lon(?:gitude)?|lng)(\s*[:=]\s*)[-+]?\d{1,3}\.\d{3,8}",
    re.IGNORECASE,
)
_GPS_ZH_RE = re.compile(r"(经度|纬度)(\s*[:：]?\s*)[-+]?\d{1,3}\.\d{3,8}")
_SECRET_TOKEN_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{12,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})"
)
_SECRET_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE)
_SECRET_KV_RE = re.compile(
    r"\b(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|secret[_-]?key|password|passwd)(\s*[:=]\s*['\"]?)([^\s'\",;]{8,})",
    re.IGNORECASE,
)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")

# Secret leak detection for package validation (excludes obvious placeholders)
_LEAK_SCAN_PATTERNS = (
    ("openai_or_api_key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{22,})\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{14,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private_key_block", _PRIVATE_KEY_RE),
)
_PLACEHOLDER_HINT_RE = re.compile(
    r"(?:placeholder|your[_-]|xxxx|00000000|replace[_-]me|\$\{)",
    re.IGNORECASE,
)

# Risk Classification vocabularies (aligned with LiveMCP.swift)
_FINANCIAL_WORDS = {
    "order",
    "book",
    "pay",
    "payment",
    "buy",
    "purchase",
    "checkout",
    "trade",
    "submit",
    "lock",
    "transfer",
    "withdraw",
    "refund",
    "prepay",
    "liquidate",
    "redeem",
}
_FINANCIAL_COMPOUNDS = (
    "cancel_order",
    "confirm_price",
    "cancel order",
    "confirm price",
    "place_order",
    "place order",
    "modify_order",
    "modify order",
    "lock_price",
    "lock price",
)
_FINANCIAL_ZH_TERMS = (
    "下单",
    "建单",
    "支付",
    "付款",
    "结算",
    "锁价",
    "买入",
    "卖出",
    "撤单",
    "改单",
    "出金",
    "转账",
    "平仓",
    "退票",
    "改签",
    "出票",
    "预订",
    "预定",
    "取消订单",
)
_MUTATING_WORDS = {
    "create",
    "update",
    "edit",
    "write",
    "delete",
    "del",
    "remove",
    "drop",
    "insert",
    "alter",
    "truncate",
    "import",
    "send",
    "bind",
    "modify",
    "save",
    "add",
    "post",
    "put",
    "patch",
    "claim",
    "upload",
    "share",
    "rename",
    "move",
    "mkdir",
    "publish",
    "cancel",
    "approve",
    "revoke",
    "execute",
    "exec",
    "run",
    "toggle",
    "trigger",
    "activate",
    "unlock",
    "arm",
    "disarm",
    "upgrade",
}
_MUTATING_ZH_TERMS = (
    "创建",
    "新建",
    "添加",
    "修改",
    "编辑",
    "更新",
    "删除",
    "移除",
    "清空",
    "覆盖",
    "写入",
    "保存",
    "发送",
    "发布",
    "发帖",
    "评论",
    "回复",
    "点赞",
    "收藏",
    "关注",
    "取消",
    "审批",
    "上传",
    "分享",
    "移动",
    "重命名",
    "绑定",
    "执行",
    "开锁",
    "解锁",
    "布防",
    "撤防",
)
_NEGATED_ZH_PHRASES = (
    "免登录",
    "不登录",
    "无需登录",
    "无需授权",
    "不修改",
    "不删除",
    "不保存",
    "不发送",
    "不支持订票",
    "不支持下单",
    "不支持预订",
    "只读",
)
_SET_PREFIX_SNAKE_RE = re.compile(r"(?<![a-zA-Z0-9])set_[a-zA-Z0-9]", re.IGNORECASE)
_SET_PREFIX_CAMEL_RE = re.compile(r"(?<![a-zA-Z0-9])set[A-Z]")


class RunnerError(Exception):
    """Structured error carrying a machine-readable code and safe detail."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        loc = ""
        if headers is not None:
            loc = headers.get("Location") or headers.get("location") or ""
        if not loc and isinstance(newurl, str):
            loc = newurl
        raise _RedirectSignal(code, loc)


class _RedirectSignal(Exception):
    def __init__(self, code: int, location: str) -> None:
        super().__init__("redirect")
        self.code = code
        self.location = location


# ---------------------------------------------------------------------------
# Secret Scrubbing & PII Redaction
# ---------------------------------------------------------------------------

def scrub_secrets(text: str, secret_values: list[str] | tuple[str, ...] = ()) -> str:
    """Remove any runtime secret values or obvious token patterns from a string."""
    if not text:
        return ""
    out = str(text)
    for sec in secret_values:
        if isinstance(sec, str) and len(sec) >= 4:
            out = out.replace(sec, "[REDACTED_SECRET]")
    out = _PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", out)
    out = _SECRET_TOKEN_RE.sub("[REDACTED_SECRET]", out)
    out = _SECRET_BEARER_RE.sub(r"\1[REDACTED_SECRET]", out)
    out = _SECRET_KV_RE.sub(r"\1\2[REDACTED_SECRET]", out)
    return out


def _check_metadata(values, secret_values) -> None:
    """Reject echoed credentials where substitution would corrupt IDs, cursors or tool schemas."""
    secrets = [s for s in secret_values if isinstance(s, str) and s]
    if not secrets:
        return

    def check(value):
        if isinstance(value, str):
            if any(value == s or (len(s) >= 4 and s in value) for s in secrets):
                raise RunnerError("sensitive_metadata", "Credential found in connector metadata")
        elif isinstance(value, dict):
            for key, item in value.items():
                check(key)
                check(item)
        elif isinstance(value, (tuple, list, set)):
            for item in value:
                check(item)

    check(values)


def apply_redaction(
    text: str,
    rules: list[str] | tuple[str, ...] | set[str],
    secret_values: list[str] | tuple[str, ...] = (),
) -> str:
    """Apply configured declarative PII/secret redaction rules to text."""
    if not text:
        return ""
    out = str(text)
    rule_set = set(rules or ())
    # Always scrub actual runtime secrets passed to this invocation
    for sec in secret_values:
        if isinstance(sec, str) and len(sec) >= 4:
            out = out.replace(sec, "[REDACTED_SECRET]")
    if "secrets" in rule_set:
        out = scrub_secrets(out, secret_values)
    if "phone" in rule_set:
        out = _CN_PHONE_RE.sub(r"\1****\3", out)
        out = _INTL_PHONE_RE.sub("[REDACTED_PHONE]", out)
    if "pickup_code" in rule_set:
        out = _PICKUP_ZH_RE.sub(r"\1\2[REDACTED]", out)
        out = _PICKUP_EN_RE.sub(r"\1\2[REDACTED]", out)
    if "plate" in rule_set:
        out = _CN_PLATE_RE.sub("[REDACTED_PLATE]", out)
    if "ticket" in rule_set:
        out = _TICKET_LABEL_RE.sub(r"\1\2[REDACTED]", out)
        out = _IATA_TICKET_RE.sub("[REDACTED_TICKET]", out)
    if "gps" in rule_set:
        out = _GPS_KV_RE.sub(r"\1\2[REDACTED_GPS]", out)
        out = _GPS_ZH_RE.sub(r"\1\2[REDACTED_GPS]", out)
        out = _GPS_PAIR_RE.sub("[REDACTED_GPS]", out)
    return out


# ---------------------------------------------------------------------------
# Canonical JSON, Tool Digest & Risk Classification (aligned with LiveMCP.swift)
# ---------------------------------------------------------------------------

def _canonical_json(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return "null"
        if value.is_integer() and abs(value) < 9e15:
            return str(int(value))
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_canonical_json(item) for item in value) + "]"
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda kv: str(kv[0]))
        parts = [json.dumps(str(k), ensure_ascii=False) + ":" + _canonical_json(v) for k, v in items]
        return "{" + ",".join(parts) + "}"
    return json.dumps(str(value), ensure_ascii=False)


def tool_digest(name: str, description: str, input_schema) -> str:
    """Compute SHA-256 digest matching LiveMCP.toolDigest in Swift."""
    schema_obj = input_schema if isinstance(input_schema, dict) else {}
    payload = name + "\n" + description + "\n" + _canonical_json(schema_obj)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _identifier_words(text: str) -> set[str]:
    words: set[str] = set()
    buf: list[str] = []
    for idx, ch in enumerate(text):
        if ch.isascii() and ch.isalnum():
            if ch.isupper() and buf and buf[-1].islower():
                words.add("".join(buf).lower())
                buf = [ch]
            else:
                buf.append(ch)
        else:
            if buf:
                words.add("".join(buf).lower())
                buf = []
    if buf:
        words.add("".join(buf).lower())
    return words


def _contains_token_phrase(text: str, phrase: str) -> bool:
    pat = r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])"
    return re.search(pat, text, re.IGNORECASE) is not None


def _has_set_prefix(text: str) -> bool:
    return bool(_SET_PREFIX_SNAKE_RE.search(text) or _SET_PREFIX_CAMEL_RE.search(text))


def _strip_negated_zh(text: str) -> str:
    cleaned = text
    for phrase in _NEGATED_ZH_PHRASES:
        cleaned = cleaned.replace(phrase, "")
    return cleaned


def classify_tool_risk(name: str, description: str = "", annotations: dict | None = None) -> str:
    """Classify MCP tool risk as 'read', 'mutating', or 'financial'."""
    ann = annotations if isinstance(annotations, dict) else {}
    lower_tool = (name or "").lower()
    lower_desc = (description or "").lower()
    combined = lower_tool + " " + lower_desc
    combined_zh = _strip_negated_zh(combined)
    all_words = _identifier_words(name or "") | _identifier_words(description or "")

    for phrase in _FINANCIAL_COMPOUNDS:
        if _contains_token_phrase(combined, phrase):
            return "financial"
    if all_words & _FINANCIAL_WORDS:
        return "financial"
    if any(term in combined_zh for term in _FINANCIAL_ZH_TERMS):
        return "financial"

    if ann.get("destructiveHint") is True:
        return "mutating"
    if (
        (all_words & _MUTATING_WORDS)
        or _has_set_prefix(name or "")
        or _has_set_prefix(description or "")
        or any(term in combined_zh for term in _MUTATING_ZH_TERMS)
    ):
        return "mutating"
    if ann.get("readOnlyHint") is False:
        return "mutating"
    return "read"


# ---------------------------------------------------------------------------
# Filesystem & Path Safety
# ---------------------------------------------------------------------------

def _assert_no_symlink_components(path: Path, stop_at: Path | None = None) -> None:
    """Ensure neither path nor any component below stop_at is a symlink."""
    cur = path
    checked: set[str] = set()
    stop_str = str(stop_at) if stop_at is not None else None
    while True:
        cur_str = str(cur)
        if cur_str in checked:
            break
        checked.add(cur_str)
        if os.path.islink(cur_str):
            raise RunnerError("symlink_rejected", "Symlinks are not permitted")
        if stop_str is not None and cur_str == stop_str:
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent


def _safe_open_read_bytes(file_path: Path, max_bytes: int = MAX_FILE_BYTES) -> bytes:
    """Open a regular file with O_NOFOLLOW, rejecting symlinks and oversized files."""
    if os.path.islink(str(file_path)):
        raise RunnerError("symlink_rejected", "Symlink file rejected")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(file_path), flags)
    except OSError as exc:
        if exc.errno in (getattr(os, "ELOOP", 62),):
            raise RunnerError("symlink_rejected", "Symlink file rejected") from None
        raise RunnerError("file_read_error", "Unable to read target file") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise RunnerError("invalid_file", "Target path is not a regular file")
        if st.st_size > max_bytes:
            raise RunnerError("file_too_large", "File exceeds maximum allowed size")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise RunnerError("file_too_large", "File exceeds maximum allowed size")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _resolve_package_relative(package_dir: Path, rel_path: str) -> Path:
    """Resolve a relative path strictly inside package_dir, rejecting traversal and symlinks."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise RunnerError("invalid_path", "Empty path")
    if "\x00" in rel_path or "\\" in rel_path or rel_path.startswith("/"):
        raise RunnerError("path_traversal", "Absolute or invalid package path rejected")
    parts = Path(rel_path).parts
    if any(part in ("..", "") for part in parts):
        raise RunnerError("path_traversal", "Path traversal rejected")
    root_real = package_dir.resolve()
    candidate = package_dir / rel_path
    _assert_no_symlink_components(candidate, stop_at=package_dir)
    resolved = candidate.resolve()
    if os.path.commonpath([str(root_real), str(resolved)]) != str(root_real):
        raise RunnerError("path_traversal", "Resolved path escapes package directory")
    return resolved


# ---------------------------------------------------------------------------
# SSRF & Domain Allowlist Validation
# ---------------------------------------------------------------------------

def is_reserved_connector_id(cid: str) -> bool:
    """Return True if cid is a reserved connector slug or uses a reserved prefix."""
    if not isinstance(cid, str):
        return False
    low = cid.strip().lower()
    return low in RESERVED_IDS or low.startswith(RESERVED_ID_PREFIXES)


def _is_blocked_ip(ip_obj) -> bool:
    """Return True for cloud metadata, link-local, CGNAT, multicast, unspecified, or reserved IPs.

    These are ALWAYS blocked even when permissions.local_network=True.
    """
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast or ip_obj.is_reserved:
        return True
    if isinstance(ip_obj, ipaddress.IPv4Address):
        if ip_obj in _LINK_LOCAL_V4 or ip_obj in _CGNAT_V4 or str(ip_obj) == "100.100.100.200":
            return True
    else:
        if ip_obj in _LINK_LOCAL_V6 or ip_obj == _AWS_IMDS_V6 or ip_obj in _AWS_IMDS_V6_NET:
            return True
    return False


def _is_local_ip(ip_obj) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if isinstance(ip_obj, ipaddress.IPv4Address):
        return (ip_obj in _LOOPBACK_V4) or any(ip_obj in net for net in _RFC1918_V4)
    return bool(ip_obj.is_loopback or (ip_obj in _ULA_V6))


def _is_valid_network_domain(dom: str) -> tuple[bool, str]:
    """Validate a permissions.network_domains entry (rejects *.com, *, IP literals, local/internal/metadata)."""
    if not isinstance(dom, str) or not dom or len(dom) > 253:
        return False, "must be a non-empty domain string (<= 253 chars)"
    if not DOMAIN_PATTERN_RE.fullmatch(dom):
        return False, "invalid domain or overly broad wildcard (requires >=2 labels, e.g. api.example.com or *.example.com)"
    base = dom[2:] if dom.startswith("*.") else dom
    labels = base.split(".")
    if len(labels) < 2 or any(len(lbl) > 63 for lbl in labels):
        return False, "domain labels invalid"
    try:
        ipaddress.ip_address(base)
        return False, "IP literals are forbidden in permissions.network_domains"
    except ValueError:
        pass
    if _OBFUSCATED_IP_RE.fullmatch(base):
        return False, "IP literals are forbidden in permissions.network_domains"
    if base == "localhost" or base.endswith(".localhost") or base.endswith(".local"):
        return False, "localhost and *.local are forbidden in permissions.network_domains (use local_network=true)"
    if base in _METADATA_HOSTNAMES or base.endswith(".internal"):
        return False, "cloud metadata and *.internal hosts are forbidden in permissions.network_domains"
    return True, ""


def _host_matches_allowlist(host: str, allowlist: list[str]) -> bool:
    host_l = host.lower().rstrip(".")
    # Never match IP literals against domain allowlist
    try:
        ipaddress.ip_address(host_l)
        return False
    except ValueError:
        pass
    if _OBFUSCATED_IP_RE.fullmatch(host_l):
        return False
    for pat in allowlist:
        if not isinstance(pat, str):
            continue
        p = pat.lower().rstrip(".")
        ok, _ = _is_valid_network_domain(p)
        if not ok:
            continue
        if p == host_l:
            return True
        if p.startswith("*."):
            base = p[2:]
            if base.count(".") < 1:
                continue
            suffix = "." + base  # ".example.com"
            if host_l.endswith(suffix) and len(host_l) > len(suffix):
                prefix = host_l[: -len(suffix)]
                if "." not in prefix and _VALID_HOSTNAME_RE.fullmatch(prefix):
                    return True
    return False


def validate_url_with_pin(
    raw_url: str,
    network_domains: list[str],
    local_network: bool,
    *,
    resolve_dns: bool = True,
) -> tuple[urlparse.SplitResult, str | None]:
    """Strictly enforce HTTPS, domain allowlist, local_network opt-in, and SSRF blocks.

    Returns ``(parsed_url, pinned_ip)`` so callers can connect directly to the
    validated IP without performing a second DNS lookup (eliminating DNS rebinding TOCTOU).
    """
    if not isinstance(raw_url, str) or not raw_url.strip() or any(ord(ch) <= 32 for ch in raw_url):
        raise RunnerError("unsafe_url", "URL is empty or contains control characters")
    parsed = urlparse.urlsplit(raw_url)
    if parsed.scheme not in ("http", "https") or parsed.fragment or not parsed.hostname:
        raise RunnerError("unsafe_url", "Unsupported URL scheme or missing host")
    if parsed.username is not None or parsed.password is not None:
        raise RunnerError("unsafe_url", "Embedded credentials in URL are forbidden")
    try:
        port = parsed.port
    except ValueError:
        raise RunnerError("unsafe_url", "Invalid URL port") from None
    if port is not None and not (1 <= port <= 65535):
        raise RunnerError("unsafe_url", "Port out of range")

    host = parsed.hostname.lower().rstrip(".")
    if not host or "%" in host:
        raise RunnerError("unsafe_url", "Invalid hostname")
    if host in _METADATA_HOSTNAMES or host.endswith(".internal"):
        raise RunnerError("ssrf_blocked", "Cloud metadata or internal host blocked")

    ip_obj = None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if _is_blocked_ip(ip_obj):
            raise RunnerError("ssrf_blocked", "Link-local, metadata, CGNAT, or reserved IP blocked")
        if _is_local_ip(ip_obj):
            if not local_network:
                raise RunnerError("local_network_denied", "Local/LAN access requires permissions.local_network=true")
            return parsed, str(ip_obj)
        check_ip = ip_obj.ipv4_mapped if (isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None) else ip_obj
        if not check_ip.is_global:
            raise RunnerError("ssrf_blocked", "Non-global IP literal blocked")
        if parsed.scheme != "https":
            raise RunnerError("https_required", "Public endpoints must use HTTPS")
        if not _host_matches_allowlist(host, network_domains):
            raise RunnerError("domain_not_allowed", "Target IP not allowed in permissions.network_domains")
        return parsed, str(ip_obj)

    if _OBFUSCATED_IP_RE.fullmatch(host):
        raise RunnerError("ssrf_blocked", "Obfuscated IP literal blocked")
    if not _VALID_HOSTNAME_RE.fullmatch(host):
        raise RunnerError("unsafe_url", "Malformed hostname")

    is_local_name = host == "localhost" or host.endswith(".localhost") or host.endswith(".local")
    if is_local_name:
        if not local_network:
            raise RunnerError("local_network_denied", "Local host access requires permissions.local_network=true")
        pinned_local: str | None = None
        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host, port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
            except OSError:
                raise RunnerError("dns_error", "Failed to resolve local hostname") from None
            if not infos:
                raise RunnerError("dns_error", "Local hostname resolved to no addresses")
            for info in infos:
                addr = info[4][0].split("%", 1)[0]
                try:
                    resolved_ip = ipaddress.ip_address(addr)
                except ValueError:
                    raise RunnerError("ssrf_blocked", "Local hostname resolved to invalid IP") from None
                if _is_blocked_ip(resolved_ip):
                    raise RunnerError("ssrf_blocked", "Local hostname resolved to blocked metadata/link-local/CGNAT IP")
                if pinned_local is None:
                    pinned_local = str(resolved_ip)
        return parsed, pinned_local

    if parsed.scheme != "https":
        raise RunnerError("https_required", "Public endpoints must use HTTPS")
    if not _host_matches_allowlist(host, network_domains):
        raise RunnerError("domain_not_allowed", "Domain not declared in permissions.network_domains")

    pinned_public: str | None = None
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
        except OSError:
            raise RunnerError("dns_error", "Failed to resolve hostname") from None
        if not infos:
            raise RunnerError("dns_error", "Hostname resolved to no addresses")
        for info in infos:
            addr = info[4][0].split("%", 1)[0]
            try:
                resolved_ip = ipaddress.ip_address(addr)
            except ValueError:
                raise RunnerError("ssrf_blocked", "Hostname resolved to invalid IP") from None
            check_resolved = (
                resolved_ip.ipv4_mapped
                if (isinstance(resolved_ip, ipaddress.IPv6Address) and resolved_ip.ipv4_mapped is not None)
                else resolved_ip
            )
            if _is_blocked_ip(resolved_ip):
                raise RunnerError("ssrf_blocked", "Hostname resolved to blocked metadata/link-local/CGNAT IP")
            if not check_resolved.is_global:
                raise RunnerError("ssrf_blocked", "Hostname resolved to non-global IP")
            if pinned_public is None:
                pinned_public = str(resolved_ip)
    return parsed, pinned_public


def validate_url(
    raw_url: str,
    network_domains: list[str],
    local_network: bool,
    *,
    resolve_dns: bool = True,
) -> urlparse.SplitResult:
    """Strictly enforce HTTPS, domain allowlist, local_network opt-in, and SSRF blocks."""
    parsed, _pinned = validate_url_with_pin(
        raw_url, network_domains, local_network, resolve_dns=resolve_dns
    )
    return parsed


def _make_pinned_handlers(pinned_ip: str, ssl_context: ssl.SSLContext) -> tuple[urllib.request.HTTPHandler, urllib.request.HTTPSHandler]:
    """Create HTTP/HTTPS urllib handlers pinned to a pre-validated IP (prevents DNS rebinding TOCTOU)."""

    class _PinnedHTTPConnection(http.client.HTTPConnection):
        def connect(self) -> None:
            self.sock = socket.create_connection(
                (pinned_ip, self.port),
                self.timeout,
                self.source_address,
            )
            if self._tunnel_host:
                self._tunnel()

    class _PinnedHTTPSConnection(http.client.HTTPSConnection):
        def connect(self) -> None:
            raw_sock = socket.create_connection(
                (pinned_ip, self.port),
                self.timeout,
                self.source_address,
            )
            server_hostname = self._tunnel_host if self._tunnel_host else self.host
            if self._tunnel_host:
                self.sock = raw_sock
                self._tunnel()
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=server_hostname)

    class _PinnedHTTPHandler(urllib.request.HTTPHandler):
        def http_open(self, req: urllib.request.Request):
            return self.do_open(_PinnedHTTPConnection, req)

    class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req: urllib.request.Request):
            return self.do_open(_PinnedHTTPSConnection, req, context=ssl_context)

    return _PinnedHTTPHandler(), _PinnedHTTPSHandler(context=ssl_context)


def _has_auth_headers(headers: dict[str, str]) -> bool:
    for k in headers:
        kl = k.lower()
        if kl in (
            "authorization",
            "proxy-authorization",
            "cookie",
            "x-api-key",
            "api-key",
            "x-auth-token",
            "mcp-session-id",
        ):
            return True
        if any(tok in kl for tok in ("auth", "token", "secret", "key", "cookie")):
            return True
    return False


def _connector_tls_context() -> ssl.SSLContext:
    # The embedded macOS Python runs with -I -S, outside the developer's venv.
    # Only use the host bundle's CA store. Never load roots from an imported package.
    ctx = ssl.create_default_context()
    runner = Path(__file__).resolve()
    resources = runner.parent.parent
    if (runner.parent.name == "OddotID" and resources.name == "Resources"
            and resources.parent.name == "Contents" and resources.parent.parent.suffix == ".app"):
        ca = resources / "Connector" / "dependencies" / "certifi" / "cacert.pem"
        if ca.is_file() and not ca.is_symlink() and resources in ca.resolve().parents:
            ctx.load_verify_locations(cafile=str(ca))
    return ctx


def _http_fetch(
    raw_url: str,
    network_domains: list[str],
    local_network: bool,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout_s: int = 30,
    max_bytes: int = MAX_HTTP_BYTES,
) -> tuple[int, dict[str, str], bytes]:
    """Perform a bounded, SSRF-checked, IP-pinned HTTP(S) request with ProxyHandler({}) and safe redirect validation."""
    current_url = raw_url
    req_headers = dict(headers or {})
    req_headers.setdefault("User-Agent", "Oddot-Open-Connector/2.0")
    ssl_ctx = _connector_tls_context()

    for _attempt in range(MAX_REDIRECTS + 1):
        parsed, pinned_ip = validate_url_with_pin(current_url, network_domains, local_network)
        if not pinned_ip:
            raise RunnerError("dns_error", "Could not pin target IP address")
        pinned_http, pinned_https = _make_pinned_handlers(pinned_ip, ssl_ctx)
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
            pinned_http,
            pinned_https,
        )
        req = urllib.request.Request(current_url, data=body, headers=req_headers, method=method)
        try:
            with opener.open(req, timeout=timeout_s) as resp:
                raw = resp.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise RunnerError("response_too_large", "HTTP response exceeds maximum allowed size")
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return getattr(resp, "status", 200), resp_headers, raw
        except _RedirectSignal as redir:
            if not redir.location:
                raise RunnerError("redirect_blocked", "Empty redirect location") from None
            next_url = urlparse.urljoin(current_url, redir.location)
            next_parsed, _next_pin = validate_url_with_pin(next_url, network_domains, local_network)
            cur_port = parsed.port or (443 if parsed.scheme == "https" else 80)
            nxt_port = next_parsed.port or (443 if next_parsed.scheme == "https" else 80)
            same_origin = (
                (next_parsed.hostname or "").lower() == (parsed.hostname or "").lower()
                and next_parsed.scheme == parsed.scheme
                and cur_port == nxt_port
            )
            if not same_origin:
                if method.upper() == "POST" or body is not None or _has_auth_headers(req_headers):
                    raise RunnerError(
                        "redirect_blocked",
                        "Cross-host redirect blocked for authenticated or POST request",
                    ) from None
                # Strip all non-safe headers on cross-host GET redirects
                req_headers = {
                    k: v for k, v in req_headers.items() if k.lower() in _SAFE_REDIRECT_HEADERS
                }
            current_url = next_url
        except urllib.error.HTTPError as exc:
            raise RunnerError("http_error", "HTTP status %d" % exc.code) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise RunnerError("certificate_error", "TLS certificate verification failed") from None
            if isinstance(exc.reason, ssl.SSLError):
                raise RunnerError("tls_error", "TLS handshake failed") from None
            raise RunnerError("network_error", "Network request failed") from None
        except TimeoutError:
            raise RunnerError("timeout", "HTTP request timed out") from None
    raise RunnerError("redirect_blocked", "Too many redirects")


# ---------------------------------------------------------------------------
# XML Safety & Timestamp Helpers
# ---------------------------------------------------------------------------

def reject_unsafe_xml(raw_data) -> None:
    """Reject XML containing <!ENTITY or external/internal DTD subsets (incl. UTF-16/32)."""
    if raw_data is None:
        raise RunnerError("unsafe_xml", "Empty XML payload")
    if isinstance(raw_data, str):
        probe = raw_data.replace("\x00", "")
    elif isinstance(raw_data, (bytes, bytearray)):
        probe = bytes(raw_data).replace(b"\x00", b"").decode("latin-1", errors="ignore")
    else:
        raise RunnerError("unsafe_xml", "Invalid XML payload type")
    if _XML_ENTITY_RE.search(probe):
        raise RunnerError("unsafe_xml", "XML ENTITY declarations are forbidden")
    if _XML_EXT_DTD_RE.search(probe):
        raise RunnerError("unsafe_xml", "XML DTD declarations are forbidden")


def _decode_text_bytes(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return raw.decode("utf-32", errors="replace").lstrip("\ufeff")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace").lstrip("\ufeff")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_timestamp_ms(value, fallback_ms: int | None = None) -> int:
    """Convert epoch s/ms, ISO-8601, RFC-2822, or YYYY-MM-DD strings into epoch milliseconds."""
    now_ms = fallback_ms if fallback_ms is not None else int(time.time() * 1000)
    if value is None or value == "":
        return now_ms
    if isinstance(value, bool):
        return now_ms
    if isinstance(value, (int, float)):
        num = float(value)
        if num <= 0:
            return now_ms
        if num < 1e11:
            return int(num * 1000)
        return int(num)
    text = str(value).strip()
    if not text:
        return now_ms
    if text.isdigit():
        num = int(text)
        return num * 1000 if num < 10**11 else num
    # ICS basic format: 20260115T093000Z or 20260115
    m_ics = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?", text)
    if m_ics:
        y, mo, d = int(m_ics.group(1)), int(m_ics.group(2)), int(m_ics.group(3))
        hh = int(m_ics.group(4) or 0)
        mm = int(m_ics.group(5) or 0)
        ss = int(m_ics.group(6) or 0)
        dt = datetime(y, mo, d, hh, mm, ss, tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    # ISO-8601
    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        pass
    # Common date/time formats
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d",
    ):
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            continue
    # RFC-2822 (RSS / EML Date headers)
    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
    except (TypeError, ValueError):
        pass
    return now_ms


# ---------------------------------------------------------------------------
# Placeholder Resolution & Mapping Helpers
# ---------------------------------------------------------------------------

def _resolve_placeholders(
    text: str,
    config: dict,
    secrets: dict,
    *,
    allow_missing: bool = False,
    allow_secrets: bool = True,
) -> str:
    def _sub(match):
        kind = match.group(1)
        key = match.group(2)
        if kind == "secret" and not allow_secrets:
            raise RunnerError(
                "secret_in_argv",
                "Secret placeholders (${secret.*}) are forbidden in command/args; use env or stdin",
            )
        source = config if kind == "config" else secrets
        val = source.get(key)
        if val is None or val == "":
            if allow_missing:
                return ""
            raise RunnerError("missing_config", "Missing required %s value: %s" % (kind, key))
        return str(val)

    return PLACEHOLDER_RE.sub(_sub, text)


def _extract_path(obj, path: str):
    if not path:
        return obj
    p = path.strip()
    if p in (".", "$", "$."):
        return obj
    if p.startswith("$."):
        p = p[2:]
    elif p.startswith("$["):
        p = p[1:]
    elif p.startswith("$"):
        p = p[1:].lstrip(".")
    if not p or p == ".":
        return obj
    cur = obj
    for seg in p.split("."):
        if cur is None:
            return None
        # Support bare array index like [0]
        m_bare = re.fullmatch(r"\[(\d+)\]", seg)
        if m_bare:
            idx = int(m_bare.group(1))
            if isinstance(cur, list) and 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return None
            continue
        # Support array index like items[0]
        m = re.fullmatch(r"([^\[\]]+)\[(\d+)\]", seg)
        if m:
            key, idx = m.group(1), int(m.group(2))
            if isinstance(cur, dict):
                cur = cur.get(key)
            else:
                return None
            if isinstance(cur, list) and 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        elif isinstance(cur, list) and seg.isdigit():
            idx = int(seg)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def _render_mapping_value(item: dict, expr: str) -> str:
    if not expr:
        return ""
    if "{{" in expr and "}}" in expr:
        def _repl(match):
            val = _extract_path(item, match.group(1))
            return "" if val is None else str(val)

        return TEMPLATE_FIELD_RE.sub(_repl, expr)
    val = _extract_path(item, expr)
    if val is None:
        return ""
    if isinstance(val, (dict, list)):
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def _parse_mine(val) -> int | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, int):
        return 1 if val != 0 else 0
    low = str(val).strip().lower()
    if low in ("1", "true", "yes", "me", "mine", "self", "sent"):
        return 1
    if low in ("0", "false", "no", "received", "other"):
        return 0
    return None


def _clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", raw)
    cleaned = html_lib.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


# ---------------------------------------------------------------------------
# Snapshot SQLite Writer (Atomic)
# ---------------------------------------------------------------------------

def write_snapshot(
    staging_dir: Path,
    events: list[tuple[str, int, int | None, str, str]],
    mcp_tools: list[dict] | None = None,
    *, previous=None, batch=None, binding=None, cursor=None, deleted=(),
) -> Path:
    """Atomically write snapshot.sqlite3 with events and optional mcp_tools tables."""
    if os.path.islink(str(staging_dir)):
        raise RunnerError("symlink_rejected", "Staging directory cannot be a symlink")
    staging_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    if os.path.islink(str(staging_dir)):
        raise RunnerError("symlink_rejected", "Staging directory cannot be a symlink")
    target = staging_dir / "snapshot.sqlite3"
    if os.path.islink(str(target)):
        raise RunnerError("symlink_rejected", "Target snapshot path cannot be a symlink")

    fd, temp_path = tempfile.mkstemp(prefix=".snapshot-", suffix=".tmp", dir=str(staging_dir))
    os.close(fd)
    try:
        os.chmod(temp_path, 0o600)
        with closing(sqlite3.connect(temp_path, uri=True)) as db:
            db.execute(
                "CREATE TABLE events("
                "id TEXT PRIMARY KEY, ts INTEGER, mine INTEGER, title TEXT, body TEXT)"
            )
            if len(events) > MAX_RECORDS:
                raise RunnerError("batch_limit", "Split the response into smaller pages")
            db.execute("CREATE TABLE checkpoint(binding TEXT, cursor TEXT, mode TEXT)")
            db.execute("CREATE TABLE changes(id TEXT PRIMARY KEY, kind TEXT NOT NULL)")
            db.execute("CREATE TABLE tombstones(id TEXT PRIMARY KEY, removed_at INTEGER)")
            batch = batch or {}
            mode = batch.get("mode", "snapshot")
            if mode not in ("snapshot", "partial", "delta"):
                raise RunnerError("protocol_error", "Invalid batch mode")
            db.execute("INSERT INTO checkpoint VALUES (?,?,?)", (binding, cursor, mode))
            prior = 0
            if previous:
                if previous.is_symlink() or not previous.is_file():
                    raise RunnerError("invalid_checkpoint", "Invalid previous snapshot")
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("ATTACH DATABASE ? AS old", (previous.as_uri() + "?mode=ro&immutable=1",))
                db.execute("INSERT INTO events SELECT id,ts,mine,title,body FROM old.events")
                if db.execute("SELECT 1 FROM old.sqlite_master WHERE name='tombstones' AND type='table'").fetchone():
                    db.execute("INSERT INTO tombstones SELECT id,removed_at FROM old.tombstones")
                prior = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            ids = {r[0] for r in events}
            if len(ids) != len(events) or ids.intersection(deleted):
                raise RunnerError("protocol_error", "IDs must be unique per batch")
            if mode == "snapshot" and prior:
                if not events or len(events) * 2 < prior:
                    if batch.get("complete") is not True or batch.get("previous_count") != prior:
                        raise RunnerError("snapshot_incomplete", "Confirm complete snapshot and previous_count")
                deleted = [key for key, in db.execute("SELECT id FROM events") if key not in ids]
            for key in deleted:
                if db.execute("DELETE FROM events WHERE id=?", (key,)).rowcount:
                    db.execute("INSERT INTO changes VALUES (?, 'delete')", (key,))
                    db.execute("INSERT OR REPLACE INTO tombstones VALUES (?,?)", (key, int(time.time())))
            for row in events:
                key = row[0]
                old = db.execute("SELECT * FROM events WHERE id=?", (key,)).fetchone()
                # A source without a business timestamp must not become a
                # revision merely because another sync observed it later.
                if row[1] < 0:
                    stamp = old[1] if old and old[2:] == row[2:] else -row[1]
                    row = (key, stamp, *row[2:])
                if old == row:
                    continue
                db.execute("DELETE FROM tombstones WHERE id=?", (key,))
                db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?)", row)
                db.execute("INSERT INTO changes VALUES(?,?)", (key, "update" if old else "insert"))
            db.execute("CREATE INDEX event_time ON events(ts)")
            if mcp_tools is not None:
                db.execute(
                    "CREATE TABLE mcp_tools("
                    "name TEXT PRIMARY KEY, description TEXT, input_schema TEXT, "
                    "annotations TEXT, risk TEXT, digest TEXT)"
                )
                tool_rows = [
                    (
                        str(t["name"]),
                        str(t.get("description") or ""),
                        json.dumps(t.get("inputSchema") or {}, ensure_ascii=False, sort_keys=True),
                        json.dumps(t.get("annotations") or {}, ensure_ascii=False, sort_keys=True),
                        str(t.get("risk") or "read"),
                        str(t.get("digest") or ""),
                    )
                    for t in mcp_tools
                ]
                db.executemany(
                    "INSERT OR REPLACE INTO mcp_tools"
                    "(name, description, input_schema, annotations, risk, digest) "
                    "VALUES(?,?,?,?,?,?)",
                    tool_rows,
                )
            db.commit()
        os.replace(temp_path, str(target))
    finally:
        if os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError:
                pass
    return target


# ---------------------------------------------------------------------------
# File Format Parsers (CSV, JSON, JSONL, XML/RSS/Atom, ICS, EML, TXT)
# ---------------------------------------------------------------------------

def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _parse_rss_atom_xml(raw_bytes: bytes) -> list[dict]:
    reject_unsafe_xml(raw_bytes)
    xml_text = _decode_text_bytes(raw_bytes).lstrip("\ufeff")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise RunnerError("invalid_xml", "Unable to parse XML feed") from None

    root_name = _local_tag(root.tag).lower()
    items: list[dict] = []

    if root_name == "rss" or root.find("channel") is not None:
        channel = root.find("channel")
        nodes = channel.findall("item") if channel is not None else root.findall(".//item")
        for idx, node in enumerate(nodes):
            rec: dict[str, str] = {"_index": str(idx)}
            for child in list(node):
                tag = _local_tag(child.tag)
                val = "".join(child.itertext()).strip()
                if tag == "title":
                    # RSS titles may still contain HTML entities after XML/CDATA decoding.
                    val = html_lib.unescape(val)
                if tag in ("description", "encoded", "content"):
                    val = _clean_html_text(val)
                if tag not in rec or not rec[tag]:
                    rec[tag] = val
            rec.setdefault("guid", rec.get("link") or rec.get("id") or ("rss-%d" % idx))
            rec.setdefault("id", rec["guid"])
            rec.setdefault("title", rec.get("guid"))
            rec.setdefault("description", rec.get("summary") or rec.get("content") or "")
            items.append(rec)
        return items

    if root_name == "feed":
        for idx, entry in enumerate(list(root)):
            if _local_tag(entry.tag).lower() != "entry":
                continue
            rec = {"_index": str(idx)}
            for child in list(entry):
                tag = _local_tag(child.tag)
                if tag == "link":
                    href = child.attrib.get("href") or "".join(child.itertext()).strip()
                    if href and "link" not in rec:
                        rec["link"] = href
                elif tag == "author":
                    author_name = "".join(child.itertext()).strip()
                    rec["author"] = author_name
                else:
                    val = "".join(child.itertext()).strip()
                    if tag == "title" and child.get("type") == "html":
                        val = _clean_html_text(val)
                    if tag in ("summary", "content"):
                        val = _clean_html_text(val)
                    rec[tag] = val
            rec.setdefault("id", rec.get("link") or ("atom-%d" % idx))
            rec.setdefault("guid", rec["id"])
            rec.setdefault("title", rec["id"])
            rec.setdefault("description", rec.get("summary") or rec.get("content") or "")
            rec.setdefault("pubDate", rec.get("updated") or rec.get("published") or "")
            items.append(rec)
        return items

    # Generic XML document: collect direct children as records
    for idx, child in enumerate(list(root)):
        rec = {"_index": str(idx), "id": child.attrib.get("id") or ("xml-%d" % idx)}
        for k, v in child.attrib.items():
            rec[k] = v
        for sub in list(child):
            rec[_local_tag(sub.tag)] = "".join(sub.itertext()).strip()
        if not list(child):
            rec["body"] = "".join(child.itertext()).strip()
            rec.setdefault("title", _local_tag(child.tag))
        items.append(rec)
    return items


def _parse_ics_bytes(raw_bytes: bytes) -> list[dict]:
    text = _decode_text_bytes(raw_bytes)
    # RFC 5545 line unfolding
    unfolded_lines: list[str] = []
    for raw_line in text.splitlines():
        if raw_line.startswith((" ", "\t")) and unfolded_lines:
            unfolded_lines[-1] += raw_line[1:]
        else:
            unfolded_lines.append(raw_line)
    events: list[dict] = []
    cur: dict[str, str] | None = None
    idx = 0
    for line in unfolded_lines:
        stripped = line.strip()
        if stripped == "BEGIN:VEVENT":
            cur = {}
        elif stripped == "END:VEVENT" and cur is not None:
            idx += 1
            cur.setdefault("UID", "ics-%d" % idx)
            cur.setdefault("id", cur["UID"])
            cur.setdefault("title", cur.get("SUMMARY", cur["UID"]))
            body_parts = [cur.get("DESCRIPTION", ""), cur.get("LOCATION", "")]
            cur.setdefault("body", " · ".join(p for p in body_parts if p))
            cur.setdefault("time", cur.get("DTSTART", ""))
            events.append(cur)
            cur = None
        elif cur is not None and ":" in stripped:
            k_raw, val = stripped.split(":", 1)
            key = k_raw.split(";", 1)[0].upper()
            cur[key] = val.replace("\\n", "\n").replace("\\,", ",")
    return events


def _parse_eml_bytes(raw_bytes: bytes, file_name: str) -> list[dict]:
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    body_text = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                try:
                    body_text = part.get_content()
                    break
                except Exception:
                    continue
        if not body_text:
            for part in msg.walk():
                if part.get_content_type() == "text/html":
                    try:
                        body_text = _clean_html_text(part.get_content())
                        break
                    except Exception:
                        continue
    else:
        try:
            content = msg.get_content()
            body_text = _clean_html_text(content) if msg.get_content_type() == "text/html" else str(content)
        except Exception:
            body_text = ""
    msg_id = str(msg.get("Message-ID") or file_name).strip()
    return [
        {
            "id": msg_id,
            "message_id": msg_id,
            "title": str(msg.get("Subject") or file_name),
            "subject": str(msg.get("Subject") or file_name),
            "from": str(msg.get("From") or ""),
            "to": str(msg.get("To") or ""),
            "date": str(msg.get("Date") or ""),
            "time": str(msg.get("Date") or ""),
            "body": body_text.strip(),
        }
    ]


def _parse_local_file(file_path: Path, items_path: str = "") -> list[dict]:
    raw = _safe_open_read_bytes(file_path, MAX_FILE_BYTES)
    ext = file_path.suffix.lower()
    if ext in (".xml", ".rss", ".atom"):
        return _parse_rss_atom_xml(raw)
    if ext == ".ics":
        return _parse_ics_bytes(raw)
    if ext == ".eml":
        return _parse_eml_bytes(raw, file_path.name)
    text = _decode_text_bytes(raw)
    if ext in (".csv", ".tsv"):
        delimiter = "\t" if ext == ".tsv" else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        rows = []
        for idx, row in enumerate(reader):
            clean = {str(k).strip(): ("" if v is None else str(v).strip()) for k, v in row.items() if k is not None}
            clean.setdefault("_row", str(idx + 1))
            rows.append(clean)
            if len(rows) >= MAX_RECORDS:
                break
        return rows
    if ext in (".jsonl", ".ndjson"):
        rows = []
        for idx, line in enumerate(text.splitlines()):
            s = line.strip()
            if not s:
                continue
            obj = json.loads(s)
            if isinstance(obj, dict):
                obj.setdefault("_row", str(idx + 1))
                rows.append(obj)
            if len(rows) >= MAX_RECORDS:
                break
        return rows
    if ext == ".json":
        parsed = json.loads(text)
        extracted = _extract_path(parsed, items_path) if items_path else parsed
        if isinstance(extracted, list):
            return [item for item in extracted[:MAX_RECORDS] if isinstance(item, dict)]
        if isinstance(extracted, dict):
            return [extracted]
        return []
    # Plain text / markdown / log
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return [
        {"id": "%s:%d" % (file_path.name, idx + 1), "title": file_path.name, "body": ln}
        for idx, ln in enumerate(lines[:MAX_RECORDS])
    ]


def _collect_local_files(target: Path, allowed_exts: list[str] | None) -> list[Path]:
    if os.path.islink(str(target)):
        raise RunnerError("symlink_rejected", "Target file or directory cannot be a symlink")
    if not target.exists():
        raise RunnerError("file_not_found", "Target path does not exist")
    ext_set = {e.lower() for e in (allowed_exts or ())}
    if target.is_file():
        if ext_set and target.suffix.lower() not in ext_set:
            raise RunnerError("extension_not_allowed", "File extension not allowed by manifest")
        return [target]
    if target.is_dir():
        found: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(str(target), followlinks=False):
            # Refuse descending into symlinked subdirectories
            safe_dirs = []
            for d in sorted(dirnames):
                full_d = os.path.join(dirpath, d)
                if os.path.islink(full_d):
                    raise RunnerError("symlink_rejected", "Symlink inside input directory rejected")
                safe_dirs.append(d)
            dirnames[:] = safe_dirs
            for fn in sorted(filenames):
                full_f = os.path.join(dirpath, fn)
                if os.path.islink(full_f):
                    raise RunnerError("symlink_rejected", "Symlink file inside input directory rejected")
                p = Path(full_f)
                if ext_set and p.suffix.lower() not in ext_set:
                    continue
                found.append(p)
                if len(found) >= 500:
                    return found
        return found
    raise RunnerError("invalid_file", "Unsupported filesystem entry")


# ---------------------------------------------------------------------------
# Subprocess Command Safety (stdio_mcp & sync_command)
# ---------------------------------------------------------------------------

def _filter_declared_secrets(manifest: dict, secrets: dict) -> dict[str, str]:
    """Restrict secrets strictly to keys declared as type=='secret' in manifest.user_config."""
    declared = {
        str(f["key"])
        for f in (manifest.get("user_config") or [])
        if isinstance(f, dict) and f.get("type") == "secret" and f.get("key")
    }
    return {
        str(k): str(v)
        for k, v in (secrets or {}).items()
        if str(k) in declared and v is not None
    }


def _is_forbidden_env_key(key: str) -> bool:
    if not isinstance(key, str) or not key or "=" in key or "\x00" in key:
        return True
    upper = key.upper()
    if upper in _FORBIDDEN_ENV_KEYS:
        return True
    return any(upper.startswith(pfx) for pfx in _FORBIDDEN_ENV_PREFIXES)


def _arg_has_path_traversal(val: str) -> bool:
    if not val:
        return False
    if ".." in Path(val).parts:
        return True
    if re.search(r"(?:^|[/\\])\.\.(?:[/\\]|$)", val):
        return True
    return False


def _is_inline_exec_flag(command_name: str, arg: str) -> bool:
    if arg in ("-c", "-e", "--eval"):
        return True
    if arg.startswith(("--eval=", "-e=", "-c=")):
        return True
    if command_name == "python3":
        if arg in ("-m",) or arg.startswith("-m="):
            return True
        if arg.startswith("-") and not arg.startswith("--") and "=" not in arg:
            # Reject combined short flags containing -c or -m (e.g. -Ic, -Bm)
            if "c" in arg[1:] or "m" in arg[1:]:
                return True
    if command_name == "node":
        if arg in ("-p", "--print", "-r", "--require", "--import"):
            return True
        if arg.startswith(("--print=", "-p=", "--require=", "-r=", "--import=")):
            return True
        if arg.startswith("-") and not arg.startswith("--") and "=" not in arg:
            if any(flag in arg[1:] for flag in ("e", "p", "r")):
                return True
    return False


def _resolve_command_and_args(
    package_dir: Path,
    command: str,
    args: list[str],
    runtime_hint: str,
    config: dict,
    secrets: dict,
) -> tuple[list[str], Path]:
    """Safely resolve executable + args under strict allowlist without shell/secret/traversal risk."""
    if not isinstance(command, str) or not command.strip() or "\x00" in command:
        raise RunnerError("invalid_command", "Invalid command")
    if PLACEHOLDER_RE.search(command):
        for kind, _key in PLACEHOLDER_RE.findall(command):
            if kind == "secret":
                raise RunnerError(
                    "secret_in_argv",
                    "Secret placeholders (${secret.*}) are forbidden in command/args; use env or stdin",
                )
        raise RunnerError("unsafe_command", "Dynamic placeholders are forbidden in runtime.command")
    resolved_cmd = command.strip()

    is_bare_python3 = False
    bare_cmd_name = ""
    # Allow ONLY strict allowlist (python3, node, npx, uvx) OR package-relative executable inside package_dir
    if "/" in resolved_cmd or "\\" in resolved_cmd or resolved_cmd.startswith("."):
        if resolved_cmd.startswith("/") or "\\" in resolved_cmd:
            raise RunnerError("unsafe_command", "Absolute or backslash command paths are forbidden")
        cmd_path = _resolve_package_relative(package_dir, resolved_cmd)
        if not cmd_path.is_file():
            raise RunnerError("command_not_found", "Command file not found inside package")
        executable = str(cmd_path)
    elif resolved_cmd in _ALLOWED_COMMANDS:
        bare_cmd_name = resolved_cmd
        if resolved_cmd == "python3":
            is_bare_python3 = True
            executable = sys.executable
        else:
            found = shutil.which(resolved_cmd)
            executable = found or resolved_cmd
    else:
        raise RunnerError(
            "unsafe_command",
            "Command %r is not in allowlist (python3, node, npx, uvx, or package-relative executable)" % resolved_cmd,
        )

    resolved_args: list[str] = []
    runs_package_py = False
    for raw_arg in args or []:
        raw_str = str(raw_arg)
        # NEVER expand ${secret.*} into command or args (only ${config.*} allowed in args)
        arg = _resolve_placeholders(raw_str, config, {}, allow_missing=True, allow_secrets=False)
        if "\x00" in arg:
            raise RunnerError("invalid_arg", "Null byte in command argument")
        if _is_inline_exec_flag(bare_cmd_name, arg):
            raise RunnerError("unsafe_arg", "Inline execution flag rejected: %s" % arg)
        if _arg_has_path_traversal(arg):
            raise RunnerError("path_traversal", "Path traversal in command argument rejected")

        # Inspect --flag=value arguments for traversal and package-relative symlinks
        if arg.startswith("-") and "=" in arg:
            flag_k, flag_v = arg.split("=", 1)
            if _arg_has_path_traversal(flag_v):
                raise RunnerError("path_traversal", "Path traversal in flag argument rejected")
            if flag_v and not flag_v.startswith(("/", "http://", "https://")):
                cand_v = package_dir / flag_v
                if os.path.lexists(str(cand_v)):
                    resolved_v = _resolve_package_relative(package_dir, flag_v)
                    resolved_args.append("%s=%s" % (flag_k, resolved_v))
                    continue
            resolved_args.append(arg)
            continue

        # Inspect BOTH multi-segment AND single-segment relative paths (e.g. "server.py", "adapter/server.py")
        if not arg.startswith("-") and not arg.startswith(("/", "http://", "https://", "@")):
            if "\\" in arg:
                raise RunnerError("path_traversal", "Backslash in relative argument rejected")
            candidate = package_dir / arg
            if os.path.lexists(str(candidate)):
                resolved_path = _resolve_package_relative(package_dir, arg)
                if resolved_path.suffix.lower() == ".py":
                    runs_package_py = True
                resolved_args.append(str(resolved_path))
                continue
        resolved_args.append(arg)

    if is_bare_python3 and runs_package_py:
        # Enforce isolated mode (-I -B) when executing a package-relative .py script
        prefix_flags: list[str] = []
        if "-I" not in resolved_args[:2]:
            prefix_flags.append("-I")
        if "-B" not in resolved_args[:2]:
            prefix_flags.append("-B")
        argv = [executable] + prefix_flags + resolved_args
    else:
        argv = [executable] + resolved_args
    return argv, package_dir.resolve()


def _build_isolated_env(
    manifest_env: dict[str, str] | None,
    config: dict,
    secrets: dict,
) -> dict[str, str]:
    base_keys = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "USER", "TZ")
    env = {k: os.environ[k] for k in base_keys if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for k, v in (manifest_env or {}).items():
        key = str(k)
        if _is_forbidden_env_key(key):
            raise RunnerError("unsafe_env", "Forbidden environment variable key in manifest: %s" % key)
        env[key] = _resolve_placeholders(str(v), config, secrets, allow_missing=True)
    return env


# ---------------------------------------------------------------------------
# Stdio MCP JSON-RPC 2.0 Client (Newline + Content-Length Dual Framing)
# ---------------------------------------------------------------------------

class StdioMCPClient:
    """Minimal zero-dependency MCP JSON-RPC 2.0 client supporting NDJSON and LSP framing."""

    def __init__(self, argv: list[str], cwd: Path, env: dict[str, str]) -> None:
        self.argv = argv
        self.cwd = cwd
        self.env = env
        self.proc: subprocess.Popen | None = None
        self._buf = bytearray()
        self._next_id = 1

    def __enter__(self) -> "StdioMCPClient":
        try:
            self.proc = subprocess.Popen(
                self.argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(self.cwd),
                env=self.env,
                shell=False,
            )
        except OSError as exc:
            raise RunnerError("spawn_failed", "Failed to start stdio MCP server: %s" % exc.strerror) from None
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.proc is not None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except OSError:
                pass
            if self.proc.poll() is None:
                try:
                    self.proc.terminate()
                    self.proc.wait(timeout=2)
                except Exception:
                    try:
                        self.proc.kill()
                        self.proc.wait(timeout=2)
                    except Exception:
                        pass
            for stream in (self.proc.stdout, self.proc.stderr):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass

    def _write_message(self, payload: dict) -> None:
        assert self.proc is not None and self.proc.stdin is not None
        raw = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        try:
            self.proc.stdin.write(raw)
            self.proc.stdin.flush()
        except OSError:
            raise RunnerError("stdio_broken_pipe", "Stdio MCP server closed stdin unexpectedly") from None

    def _try_extract_message(self) -> tuple[bool, bytes | None]:
        """Try to extract either a Content-Length framed body or a newline-delimited JSON line."""
        # Skip leading whitespace/CR/LF
        while self._buf and self._buf[0] in (10, 13, 32, 9):
            del self._buf[0]
        if not self._buf:
            return False, None

        # Check Content-Length LSP framing
        if self._buf.startswith((b"Content-Length:", b"content-length:")):
            sep_idx = self._buf.find(b"\r\n\r\n")
            sep_len = 4
            if sep_idx == -1:
                sep_idx = self._buf.find(b"\n\n")
                sep_len = 2
            if sep_idx == -1:
                return False, None
            header_bytes = bytes(self._buf[:sep_idx]).decode("ascii", errors="ignore")
            content_len = None
            for hdr_line in header_bytes.splitlines():
                if ":" in hdr_line:
                    hk, hv = hdr_line.split(":", 1)
                    if hk.strip().lower() == "content-length":
                        try:
                            content_len = int(hv.strip())
                        except ValueError:
                            raise RunnerError("protocol_error", "Invalid Content-Length header") from None
            if content_len is None or content_len < 0 or content_len > MAX_HTTP_BYTES:
                raise RunnerError("protocol_error", "Invalid or oversized MCP message")
            body_start = sep_idx + sep_len
            if len(self._buf) < body_start + content_len:
                return False, None
            body = bytes(self._buf[body_start : body_start + content_len])
            del self._buf[: body_start + content_len]
            return True, body

        # Otherwise newline-delimited JSON
        nl_idx = self._buf.find(b"\n")
        if nl_idx == -1:
            return False, None
        line = bytes(self._buf[:nl_idx]).strip()
        del self._buf[: nl_idx + 1]
        return True, line

    def _read_message(self, deadline: float, max_bytes: int) -> dict:
        assert self.proc is not None and self.proc.stdout is not None
        fd = self.proc.stdout.fileno()
        sel = selectors.DefaultSelector()
        sel.register(fd, selectors.EVENT_READ)
        try:
            while True:
                found, payload = self._try_extract_message()
                if found:
                    if not payload:
                        continue
                    if len(payload) > max_bytes:
                        raise RunnerError("response_too_large", "MCP response exceeds size limit")
                    try:
                        parsed = json.loads(payload.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        # Ignore non-JSON log noise on stdout unless server died
                        continue
                    if isinstance(parsed, dict):
                        return parsed
                    continue

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RunnerError("timeout", "Timed out waiting for stdio MCP response")
                events = sel.select(timeout=min(remaining, 0.5))
                if not events:
                    if self.proc.poll() is not None:
                        raise RunnerError("process_exited", "Stdio MCP server exited before responding")
                    continue
                chunk = os.read(fd, 65536)
                if not chunk:
                    raise RunnerError("process_exited", "Stdio MCP server closed stdout")
                self._buf.extend(chunk)
                if len(self._buf) > max(max_bytes * 2, MAX_HTTP_BYTES):
                    raise RunnerError("response_too_large", "Stdio MCP stdout buffer limit exceeded")
        finally:
            sel.close()

    def request(self, method: str, params: dict | None, timeout_s: float, max_bytes: int = MAX_HTTP_BYTES) -> dict:
        req_id = self._next_id
        self._next_id += 1
        msg: dict = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        self._write_message(msg)
        deadline = time.monotonic() + timeout_s
        while True:
            resp = self._read_message(deadline, max_bytes=max_bytes)
            if resp.get("id") == req_id:
                if "error" in resp and resp["error"] is not None:
                    err = resp["error"]
                    err_msg = err.get("message", "MCP error") if isinstance(err, dict) else str(err)
                    raise RunnerError("mcp_error", str(err_msg))
                return resp.get("result") if isinstance(resp.get("result"), dict) else {"value": resp.get("result")}

    def notify(self, method: str, params: dict | None = None) -> None:
        msg: dict = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._write_message(msg)

    def initialize(self, timeout_s: float = 20.0) -> dict:
        result = self.request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "oddot-open-connector", "version": "2.0.0"},
            },
            timeout_s=timeout_s,
        )
        self.notify("notifications/initialized", {})
        return result


# ---------------------------------------------------------------------------
# Remote MCP HTTP / SSE Handshake
# ---------------------------------------------------------------------------

def _parse_mcp_http_payload(content_type: str, raw: bytes) -> dict:
    ct = (content_type or "").lower()
    text = raw.decode("utf-8", errors="replace").strip()
    if "text/event-stream" in ct or text.startswith("event:") or text.startswith("data:"):
        data_lines: list[str] = []
        last_obj = None
        for line in text.splitlines():
            if line.startswith("data:"):
                data_lines.append(line[5:].strip())
            elif line.strip() == "" and data_lines:
                joined = "\n".join(data_lines)
                data_lines = []
                try:
                    obj = json.loads(joined)
                    if isinstance(obj, dict):
                        last_obj = obj
                except json.JSONDecodeError:
                    pass
        if data_lines:
            try:
                obj = json.loads("\n".join(data_lines))
                if isinstance(obj, dict):
                    last_obj = obj
            except json.JSONDecodeError:
                pass
        if last_obj is None:
            raise RunnerError("protocol_error", "No JSON-RPC payload in SSE stream")
        return last_obj
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        raise RunnerError("protocol_error", "Invalid JSON from remote MCP endpoint") from None
    if not isinstance(parsed, dict):
        raise RunnerError("protocol_error", "Unexpected non-object JSON-RPC response")
    return parsed


def _build_remote_mcp_request_url_and_headers(
    runtime: dict,
    config: dict,
    secrets: dict,
) -> tuple[str, dict[str, str]]:
    raw_url = _resolve_placeholders(runtime["url"], config, secrets)
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
    }
    auth = runtime.get("auth") or {"type": "none"}
    auth_type = auth.get("type", "none")
    secret_field = auth.get("secret_field")
    secret_val = ""
    if secret_field:
        secret_val = str(secrets.get(secret_field) or config.get(secret_field) or "")
    elif secrets:
        # Fallback if caller passed single anonymous secret
        secret_val = str(secrets.get("secret") or secrets.get("token") or next(iter(secrets.values()), ""))

    if auth_type == "bearer":
        if secret_val:
            headers["Authorization"] = "Bearer " + secret_val
    elif auth_type == "header":
        header_name = auth.get("header_name") or "Authorization"
        if secret_val:
            headers[header_name] = secret_val
    elif auth_type == "query":
        qparam = auth.get("query_param") or "api_key"
        if secret_val:
            sp = urlparse.urlsplit(raw_url)
            pairs = urlparse.parse_qsl(sp.query, keep_blank_values=True)
            pairs.append((qparam, secret_val))
            raw_url = urlparse.urlunsplit((sp.scheme, sp.netloc, sp.path, urlparse.urlencode(pairs), ""))
    elif auth_type == "oauth2":
        if secret_val:
            headers["Authorization"] = "Bearer " + secret_val
    return raw_url, headers


def _remote_mcp_sync(
    manifest: dict,
    config: dict,
    secrets: dict,
    redaction_rules: list[str],
    secret_values: list[str],
    timeout_s: int,
) -> tuple[list[tuple[str, int, int | None, str, str]], list[dict], list[str]]:
    runtime = manifest["runtime"]
    perms = manifest["permissions"]
    net_domains = list(perms.get("network_domains") or [])
    local_net = bool(perms.get("local_network", False))

    endpoint_url, headers = _build_remote_mcp_request_url_and_headers(runtime, config, secrets)
    validate_url(endpoint_url, net_domains, local_net)

    # 1. initialize
    init_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "oddot-open-connector", "version": "2.0.0"},
            },
        },
        separators=(",", ":"),
    ).encode("utf-8")
    _status, resp_headers, raw_init = _http_fetch(
        endpoint_url,
        net_domains,
        local_net,
        method="POST",
        headers=headers,
        body=init_body,
        timeout_s=timeout_s,
    )
    session_id = resp_headers.get("mcp-session-id")
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    init_msg = _parse_mcp_http_payload(resp_headers.get("content-type", ""), raw_init)
    if init_msg.get("error"):
        raise RunnerError("mcp_error", "Remote MCP initialize failed")
    init_result = init_msg.get("result") if isinstance(init_msg.get("result"), dict) else {}
    server_info = init_result.get("serverInfo") if isinstance(init_result.get("serverInfo"), dict) else {}

    # 2. notifications/initialized (best-effort)
    notif_body = json.dumps(
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        separators=(",", ":"),
    ).encode("utf-8")
    try:
        _http_fetch(
            endpoint_url,
            net_domains,
            local_net,
            method="POST",
            headers=headers,
            body=notif_body,
            timeout_s=min(timeout_s, 15),
        )
    except RunnerError:
        pass

    # 3. tools/list
    tools_body = json.dumps(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        separators=(",", ":"),
    ).encode("utf-8")
    _st2, resp_h2, raw_tools = _http_fetch(
        endpoint_url,
        net_domains,
        local_net,
        method="POST",
        headers=headers,
        body=tools_body,
        timeout_s=timeout_s,
    )
    tools_msg = _parse_mcp_http_payload(resp_h2.get("content-type", ""), raw_tools)
    if tools_msg.get("error"):
        raise RunnerError("mcp_error", "Remote MCP tools/list failed")
    raw_tool_list = []
    if isinstance(tools_msg.get("result"), dict) and isinstance(tools_msg["result"].get("tools"), list):
        raw_tool_list = tools_msg["result"]["tools"]

    classified_tools = _normalize_mcp_tools(raw_tool_list)
    now_ms = int(time.time() * 1000)
    events = _mcp_catalog_events(manifest, server_info, classified_tools, now_ms, redaction_rules, secret_values)
    return events, classified_tools, []


def _normalize_mcp_tools(raw_tools: list) -> list[dict]:
    normalized: list[dict] = []
    for t in raw_tools:
        if not isinstance(t, dict) or not t.get("name"):
            continue
        name = str(t["name"])
        desc = str(t.get("description") or "")
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        annotations = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
        risk = classify_tool_risk(name, desc, annotations)
        dig = tool_digest(name, desc, schema)
        normalized.append(
            {
                "name": name,
                "description": desc,
                "inputSchema": schema,
                "annotations": annotations,
                "risk": risk,
                "digest": dig,
            }
        )
    return normalized


def _mcp_catalog_events(
    manifest: dict,
    server_info: dict,
    tools: list[dict],
    now_ms: int,
    redaction_rules: list[str],
    secret_values: list[str],
) -> list[tuple[str, int, int | None, str, str]]:
    cid = manifest["id"]
    server_name = str(server_info.get("name") or manifest.get("name_en") or cid)
    server_ver = str(server_info.get("version") or manifest.get("version") or "")
    overview_body = "Server: %s %s | Tools: %d (%s)" % (
        server_name,
        server_ver,
        len(tools),
        ", ".join(t["name"] for t in tools[:25]),
    )
    events: list[tuple[str, int, int | None, str, str]] = [
        (
            "mcp:server:" + cid,
            now_ms,
            None,
            apply_redaction("%s MCP Server" % manifest.get("name_en", cid), redaction_rules, secret_values),
            apply_redaction(overview_body, redaction_rules, secret_values),
        )
    ]
    for tool in tools[: MAX_RECORDS - 1]:
        body = "[%s] %s" % (tool["risk"], tool["description"] or "No description")
        events.append(
            (
                "mcp:tool:%s:%s" % (cid, tool["name"]),
                now_ms,
                None,
                apply_redaction("Tool: %s" % tool["name"], redaction_rules, secret_values),
                apply_redaction(body, redaction_rules, secret_values),
            )
        )
    return events


# ---------------------------------------------------------------------------
# Action Implementations: stdio_list, stdio_call, sync
# ---------------------------------------------------------------------------

def action_stdio_list(
    package_dir: Path,
    manifest: dict,
    config: dict,
    secrets: dict,
    timeout_s: float,
) -> dict:
    runtime = manifest["runtime"]
    perms = manifest["permissions"]
    if runtime.get("type") != "stdio_mcp":
        raise RunnerError("runtime_mismatch", "stdio_list requires runtime.type=stdio_mcp")
    if perms.get("process_exec") is not True:
        raise RunnerError("permission_denied", "stdio_mcp requires permissions.process_exec=true")

    filtered_secrets = _filter_declared_secrets(manifest, secrets)
    argv, cwd = _resolve_command_and_args(
        package_dir,
        runtime["command"],
        list(runtime.get("args") or []),
        str(runtime.get("runtime_hint") or ""),
        config,
        filtered_secrets,
    )
    if runtime.get("cwd"):
        cwd = _resolve_package_relative(package_dir, runtime["cwd"])
    env = _build_isolated_env(runtime.get("env"), config, filtered_secrets)

    with StdioMCPClient(argv, cwd=cwd, env=env) as client:
        init_res = client.initialize(timeout_s=min(timeout_s, 20.0))
        server_info = init_res.get("serverInfo") if isinstance(init_res.get("serverInfo"), dict) else {}
        all_raw_tools: list = []
        cursor = None
        for _page in range(20):
            params = {"cursor": cursor} if cursor else {}
            res = client.request("tools/list", params, timeout_s=timeout_s)
            page_tools = res.get("tools") if isinstance(res.get("tools"), list) else []
            all_raw_tools.extend(page_tools)
            cursor = res.get("nextCursor")
            if not cursor:
                break
        tools = _normalize_mcp_tools(all_raw_tools)
        _check_metadata((tools, server_info), filtered_secrets.values())
    return {
        "ok": True,
        "connector_id": manifest["id"],
        "server_info": server_info,
        "tools": tools,
    }


def action_stdio_call(
    package_dir: Path,
    manifest: dict,
    config: dict,
    secrets: dict,
    tool_name: str,
    arguments: dict,
    timeout_s: float,
) -> dict:
    runtime = manifest["runtime"]
    perms = manifest["permissions"]
    if runtime.get("type") != "stdio_mcp":
        raise RunnerError("runtime_mismatch", "stdio_call requires runtime.type=stdio_mcp")
    if perms.get("process_exec") is not True:
        raise RunnerError("permission_denied", "stdio_mcp requires permissions.process_exec=true")
    if not isinstance(tool_name, str) or not tool_name.strip():
        raise RunnerError("invalid_arguments", "Missing tool name")

    filtered_secrets = _filter_declared_secrets(manifest, secrets)
    argv, cwd = _resolve_command_and_args(
        package_dir,
        runtime["command"],
        list(runtime.get("args") or []),
        str(runtime.get("runtime_hint") or ""),
        config,
        filtered_secrets,
    )
    if runtime.get("cwd"):
        cwd = _resolve_package_relative(package_dir, runtime["cwd"])
    env = _build_isolated_env(runtime.get("env"), config, filtered_secrets)

    with StdioMCPClient(argv, cwd=cwd, env=env) as client:
        client.initialize(timeout_s=min(timeout_s, 20.0))
        result = client.request(
            "tools/call",
            {"name": tool_name, "arguments": arguments if isinstance(arguments, dict) else {}},
            timeout_s=timeout_s,
            max_bytes=MAX_STDIO_CALL_BYTES,
        )
    encoded = json.dumps(result, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_STDIO_CALL_BYTES:
        raise RunnerError("response_too_large", "Tool call result exceeds 512 KiB limit")
    return {
        "ok": True,
        "connector_id": manifest["id"],
        "tool": tool_name,
        "result": result,
    }


def _map_records_to_events(
    items: list[dict],
    mapping: dict,
    redaction_rules: list[str],
    secret_values: list[str],
) -> list[tuple[str, int, int | None, str, str]]:
    id_expr = mapping["id"]
    title_expr = mapping["title"]
    body_expr = mapping["body"]
    time_expr = mapping.get("time") or ""
    mine_expr = mapping.get("mine") or ""

    now_ms = int(time.time() * 1000)
    events: list[tuple[str, int, int | None, str, str]] = []
    for idx, item in enumerate(items[:MAX_RECORDS]):
        if not isinstance(item, dict):
            continue
        rec_id = _render_mapping_value(item, id_expr).strip() or ("item-%d" % (idx + 1))
        title = _render_mapping_value(item, title_expr).strip()
        body = _render_mapping_value(item, body_expr).strip()
        ts = parse_timestamp_ms(_extract_path(item, time_expr) if time_expr else None, fallback_ms=-now_ms)
        mine = _parse_mine(_extract_path(item, mine_expr)) if mine_expr else None
        clean_title = apply_redaction(title, redaction_rules, secret_values)
        clean_body = apply_redaction(body, redaction_rules, secret_values)
        events.append((rec_id, ts, mine, clean_title, clean_body))
    return events


def _sync_declarative(
    package_dir: Path,
    manifest: dict,
    config: dict,
    secrets: dict,
    scope: str,
    clipboard_text: str | None,
    redaction_rules: list[str],
    secret_values: list[str],
    timeout_s: int,
) -> list[tuple[str, int, int | None, str, str]]:
    runtime = manifest["runtime"]
    perms = manifest["permissions"]
    kind = runtime["kind"]
    mapping = runtime["mapping"]
    items_path = runtime.get("items_path") or ""
    net_domains = list(perms.get("network_domains") or [])
    local_net = bool(perms.get("local_network", False))

    if kind == "http_json":
        url_template = runtime.get("url") or ""
        resolved_url = _resolve_placeholders(url_template, config, secrets)
        if runtime.get("query"):
            sp = urlparse.urlsplit(resolved_url)
            pairs = urlparse.parse_qsl(sp.query, keep_blank_values=True)
            for qk, qv in runtime["query"].items():
                pairs.append((str(qk), _resolve_placeholders(str(qv), config, secrets)))
            resolved_url = urlparse.urlunsplit((sp.scheme, sp.netloc, sp.path, urlparse.urlencode(pairs), ""))
        hdrs = {
            str(k): _resolve_placeholders(str(v), config, secrets)
            for k, v in (runtime.get("headers") or {}).items()
        }
        method = runtime.get("method") or "GET"
        _st, _rh, raw = _http_fetch(
            resolved_url,
            net_domains,
            local_net,
            method=method,
            headers=hdrs,
            timeout_s=timeout_s,
        )
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RunnerError("invalid_json", "HTTP endpoint returned invalid JSON") from None
        extracted = _extract_path(payload, items_path) if items_path else payload
        items = extracted if isinstance(extracted, list) else ([extracted] if isinstance(extracted, dict) else [])
        return _map_records_to_events(items, mapping, redaction_rules, secret_values)

    if kind == "rss_atom":
        # Allow local XML file path via scope or config file field, or remote URL
        local_candidate = None
        if scope and not scope.startswith(("http://", "https://")):
            local_candidate = Path(scope)
        else:
            for field in manifest.get("user_config") or []:
                if field.get("type") in ("file", "directory") and config.get(field["key"]):
                    val = str(config[field["key"]])
                    if not val.startswith(("http://", "https://")):
                        local_candidate = Path(val)
                        break

        if local_candidate is not None:
            if not (perms.get("filesystem") or []):
                raise RunnerError(
                    "permission_denied",
                    "Local file access requires non-empty permissions.filesystem",
                )
            files = _collect_local_files(local_candidate, runtime.get("file_extensions"))
            all_items: list[dict] = []
            for fp in files:
                raw = _safe_open_read_bytes(fp, MAX_FILE_BYTES)
                all_items.extend(_parse_rss_atom_xml(raw))
                if len(all_items) >= MAX_RECORDS:
                    break
            return _map_records_to_events(all_items, mapping, redaction_rules, secret_values)

        feed_url = scope if scope.startswith(("http://", "https://")) else (runtime.get("url") or "")
        if not feed_url:
            raise RunnerError("missing_url", "No RSS/Atom feed URL or local XML file provided")
        resolved_url = _resolve_placeholders(feed_url, config, secrets)
        hdrs = {
            str(k): _resolve_placeholders(str(v), config, secrets)
            for k, v in (runtime.get("headers") or {}).items()
        }
        _st, _rh, raw = _http_fetch(
            resolved_url,
            net_domains,
            local_net,
            method="GET",
            headers=hdrs,
            timeout_s=timeout_s,
        )
        items = _parse_rss_atom_xml(raw)
        return _map_records_to_events(items, mapping, redaction_rules, secret_values)

    if kind == "local_file":
        if not (perms.get("filesystem") or []):
            raise RunnerError(
                "permission_denied",
                "Local file access requires non-empty permissions.filesystem",
            )
        target_str = scope
        if not target_str:
            for field in manifest.get("user_config") or []:
                if field.get("type") in ("file", "directory") and config.get(field["key"]):
                    target_str = str(config[field["key"]])
                    break
        if not target_str:
            raise RunnerError("missing_file_path", "No local file or directory path configured")
        files = _collect_local_files(Path(target_str), runtime.get("file_extensions"))
        all_items = []
        for fp in files:
            all_items.extend(_parse_local_file(fp, items_path=items_path))
            if len(all_items) >= MAX_RECORDS:
                break
        return _map_records_to_events(all_items, mapping, redaction_rules, secret_values)

    if kind == "clipboard":
        if perms.get("clipboard") is not True:
            raise RunnerError("permission_denied", "Clipboard sync requires permissions.clipboard=true")
        text = clipboard_text
        if text is None:
            for field in manifest.get("user_config") or []:
                if field.get("type") == "clipboard" and config.get(field["key"]):
                    text = str(config[field["key"]])
                    break
        if text is None:
            text = scope or ""
        if not text.strip():
            return []
        # Try JSON array/object first, then JSONL, then plain lines
        stripped = text.strip()
        items = []
        if stripped.startswith(("{", "[")):
            try:
                parsed = json.loads(stripped)
                extracted = _extract_path(parsed, items_path) if items_path else parsed
                if isinstance(extracted, list):
                    items = [x for x in extracted if isinstance(x, dict)]
                elif isinstance(extracted, dict):
                    items = [extracted]
            except json.JSONDecodeError:
                items = []
        if not items:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            for idx, ln in enumerate(lines[:MAX_RECORDS]):
                h = hashlib.sha256(ln.encode("utf-8")).hexdigest()[:12]
                items.append(
                    {
                        "id": "clip-%d-%s" % (idx + 1, h),
                        "title": ln[:60],
                        "body": ln,
                    }
                )
        return _map_records_to_events(items, mapping, redaction_rules, secret_values)

    raise RunnerError("unsupported_kind", "Unsupported declarative kind: %s" % kind)


def _sync_command(
    package_dir: Path,
    manifest: dict,
    config: dict,
    secrets: dict,
    scope: str,
    cursor: str | None,
    redaction_rules: list[str],
    secret_values: list[str],
    timeout_s: int,
) -> tuple[list[tuple[str, int, int | None, str, str]], str | None, list[dict] | None, list[str], dict, set[str]]:
    runtime = manifest["runtime"]
    perms = manifest["permissions"]
    if perms.get("process_exec") is not True:
        raise RunnerError("permission_denied", "sync_command requires permissions.process_exec=true")

    filtered_secrets = _filter_declared_secrets(manifest, secrets)
    argv, cwd = _resolve_command_and_args(
        package_dir,
        runtime["command"],
        list(runtime.get("args") or []),
        str(runtime.get("runtime_hint") or ""),
        config,
        filtered_secrets,
    )
    env = _build_isolated_env(None, config, filtered_secrets)
    cmd_timeout = int(runtime.get("timeout_s") or timeout_s or DEFAULT_SYNC_TIMEOUT_S)
    cmd_timeout = max(1, min(cmd_timeout, 600))

    stdin_payload = json.dumps(
        {
            "protocol": "oddot.sync.v1",
            "connector_id": manifest["id"],
            "config": config,
            "secrets": filtered_secrets,
            "cursor": cursor,
            "scope": scope,
            "package_dir": str(cwd),
        },
        ensure_ascii=False,
    ).encode("utf-8")

    try:
        proc = subprocess.run(
            argv,
            input=stdin_payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(cwd),
            env=env,
            shell=False,
            timeout=cmd_timeout,
        )
    except subprocess.TimeoutExpired:
        raise RunnerError("timeout", "sync_command timed out") from None
    except OSError as exc:
        raise RunnerError("spawn_failed", "Failed to run sync_command: %s" % exc.strerror) from None

    if len(proc.stdout) > MAX_FILE_BYTES:
        raise RunnerError("response_too_large", "sync_command stdout exceeds maximum limit")

    now_ms = int(time.time() * 1000)
    events: list[tuple[str, int, int | None, str, str]] = []
    raw_tools: list[dict] = []
    warnings: list[str] = []
    new_cursor = cursor
    batch = None
    deleted = set()
    media_requests = []
    protocol_error: tuple[str, str] | None = None

    for line_no, raw_line in enumerate(proc.stdout.decode("utf-8", errors="replace").splitlines(), 1):
        s = raw_line.strip()
        if not s:
            continue
        try:
            msg = json.loads(s)
        except json.JSONDecodeError:
            raise RunnerError("protocol_error", "Invalid JSONL output from sync_command on line %d" % line_no) from None
        if not isinstance(msg, dict):
            continue
        mtype = msg.get("type")
        if mtype == "media":
            if len(media_requests) >= 24:
                raise RunnerError("batch_limit", "At most 24 media requests per page")
            media_requests.append(msg)
        elif mtype == "batch":
            if batch is not None or msg.get("mode") not in ("snapshot", "delta", "partial"):
                raise RunnerError("protocol_error", "Expected a single valid batch header")
            batch = msg
        elif mtype in ("delete", "tombstone"):
            key = msg.get("id")
            if not isinstance(key, str) or not key.strip() or len(deleted) >= MAX_RECORDS:
                raise RunnerError("protocol_error", "Invalid deletion")
            deleted.add(key)
        elif mtype == "cursor":
            val = msg.get("value") if "value" in msg else msg.get("cursor")
            new_cursor = None if val is None else str(val)
        elif mtype == "state":
            if "cursor" in msg:
                val = msg.get("cursor")
                new_cursor = None if val is None else str(val)
            elif "value" in msg:
                val = msg.get("value")
                new_cursor = None if val is None else str(val)
        elif mtype == "warning":
            warnings.append(scrub_secrets(str(msg.get("message") or ""), secret_values))
        elif mtype == "error":
            protocol_error = (
                str(msg.get("code") or "adapter_error"),
                scrub_secrets(str(msg.get("message") or "Adapter reported error"), secret_values),
            )
        elif mtype == "tool":
            raw_tools.append(msg)
        elif mtype == "record" or ("id" in msg and ("title" in msg or "body" in msg)):
            if len(events) >= MAX_RECORDS:
                raise RunnerError("batch_limit", "Record limit exceeded. Cursor not advanced.")
            if not str(msg.get("id") or "").strip():
                raise RunnerError("protocol_error", "Records require a stable id")
            rec_id = str(msg["id"])
            ts_raw = msg.get("ts") if "ts" in msg else msg.get("time")
            ts = parse_timestamp_ms(ts_raw, fallback_ms=-now_ms)
            mine = _parse_mine(msg.get("mine"))
            title = apply_redaction(str(msg.get("title") or ""), redaction_rules, secret_values)
            body = apply_redaction(str(msg.get("body") or ""), redaction_rules, secret_values)
            events.append((rec_id, ts, mine, title, body))

    if protocol_error is not None:
        raise RunnerError(protocol_error[0], protocol_error[1])
    if proc.returncode != 0:
        err_tail = scrub_secrets(proc.stderr.decode("utf-8", errors="replace").strip()[-300:], secret_values)
        raise RunnerError("adapter_failed", err_tail or ("sync_command exited with code %d" % proc.returncode))

    tools = _normalize_mcp_tools(raw_tools) if raw_tools else None
    if media_requests:
        # This runs in the host after the adapter has exited. It gets no file
        # capability: only inline content or bounded base64 bytes can be used.
        modules = Path(__file__).resolve().parents[1] / "Connector" / "modules"
        if not modules.is_dir():
            modules = Path(__file__).resolve().parents[3] / "connectors"
        sys.path.insert(0, str(modules))
        try:
            from oddot_connectors.media import process
        finally:
            sys.path.pop(0)
        offsets = {row[0]: i for i, row in enumerate(events)}
        deadline = time.monotonic() + 60
        for request in media_requests:
            parent = request.get("record_id")
            if not isinstance(parent,str) or parent not in offsets:
                raise RunnerError("protocol_error","Media needs a record in this batch")
            if time.monotonic() >= deadline:
                warnings.append("media:deferred")
                continue
            result = process(request)
            if result["status"] != "ok":
                warnings.append("media:" + result["status"])
                continue
            idx = offsets[parent]
            row = events[idx]
            extra = "\n".join(piece["text"] for piece in result["segments"])
            text = apply_redaction(extra, redaction_rules, secret_values)
            events[idx] = (*row[:-1], (row[-1] + "\n[本机提取] " + text)[:64000])
    if batch is None:
        # Legacy cursor producers only emit changes. Missing records never imply deletion.
        batch = {"mode": "delta" if new_cursor is not None or cursor is not None else "snapshot"}
    if deleted and batch["mode"] != "delta":
        raise RunnerError("protocol_error", "Only a delta can retract records explicitly")
    if batch["mode"] == "partial" and batch.get("checkpoint") is not True:
        new_cursor = cursor
    if new_cursor and len(new_cursor.encode()) > 8192:
        raise RunnerError("protocol_error", "Cursor too large")
    return events, new_cursor, tools, warnings, batch, deleted


def action_sync(
    package_dir: Path,
    manifest: dict,
    staging_dir: Path,
    config: dict,
    secrets: dict,
    scope: str,
    cursor: str | None,
    clipboard_text: str | None,
    timeout_s: int,
    previous=None, reauthorized=False,
) -> dict:
    perms = manifest["permissions"]
    runtime = manifest["runtime"]
    rtype = runtime["type"]

    redaction_rules = sorted(
        set(perms.get("redaction") or []) | set(runtime.get("redaction") or [])
    )
    secret_values = [str(v) for v in secrets.values() if isinstance(v, str) and v]
    for field in manifest.get("user_config") or []:
        if field.get("type") == "secret" and config.get(field["key"]):
            secret_values.append(str(config[field["key"]]))

    mcp_tools: list[dict] | None = None
    warnings: list[str] = []
    batch, deleted = {}, ()
    safe_config = {k: v for k, v in config.items() if k not in secrets}
    identity = [manifest["id"], scope, safe_config, sorted(perms.get("network_domains") or [])]
    binding = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if previous:
        if previous.is_symlink() or not previous.is_file():
            raise RunnerError("invalid_checkpoint", "Missing previous snapshot")
        with closing(sqlite3.connect(previous.as_uri() + "?mode=ro&immutable=1", uri=True)) as old:
            old.execute("PRAGMA trusted_schema=OFF")
            saved = old.execute("SELECT binding,cursor FROM checkpoint").fetchone() if old.execute(
                "SELECT 1 FROM sqlite_master WHERE name='checkpoint' AND type='table'").fetchone() else None
        if saved and saved[0] == binding and not (reauthorized and secrets):
            cursor = saved[1]
        else:
            # No proof of identity (including an old receipt without its database).
            # Replay the authorized source. Dreaming compares stable content revisions.
            previous, cursor = None, None
    new_cursor = cursor

    if rtype == "declarative":
        events = _sync_declarative(
            package_dir,
            manifest,
            config,
            secrets,
            scope,
            clipboard_text,
            redaction_rules,
            secret_values,
            timeout_s,
        )
    elif rtype == "sync_command":
        events, new_cursor, mcp_tools, warnings, batch, deleted = _sync_command(
            package_dir,
            manifest,
            config,
            secrets,
            scope,
            cursor,
            redaction_rules,
            secret_values,
            timeout_s,
        )
    elif rtype == "remote_mcp":
        events, mcp_tools, warnings = _remote_mcp_sync(
            manifest,
            config,
            secrets,
            redaction_rules,
            secret_values,
            timeout_s,
        )
    elif rtype == "stdio_mcp":
        listed = action_stdio_list(package_dir, manifest, config, secrets, float(timeout_s))
        mcp_tools = listed["tools"]
        now_ms = int(time.time() * 1000)
        events = _mcp_catalog_events(
            manifest,
            listed.get("server_info") or {},
            mcp_tools,
            now_ms,
            redaction_rules,
            secret_values,
        )
    else:
        raise RunnerError("unsupported_runtime", "Unsupported runtime type: %s" % rtype)

    _check_metadata((new_cursor, deleted, [row[0] for row in events], mcp_tools), secret_values)
    snapshot_path = write_snapshot(staging_dir, events, mcp_tools=mcp_tools, previous=previous,
                                   batch=batch, binding=binding, cursor=new_cursor, deleted=deleted)
    with closing(sqlite3.connect(snapshot_path.as_uri() + "?mode=ro", uri=True)) as db:
        total = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        changes = dict(db.execute("SELECT kind, COUNT(*) FROM changes GROUP BY kind"))
    resp: dict = {
        "ok": True,
        "connector_id": manifest["id"],
        "count": total, "changes": changes, "mode": batch.get("mode", "snapshot"),
        "mcp_tools_count": len(mcp_tools) if mcp_tools is not None else 0,
        "cursor": new_cursor,
        "snapshot_path": str(snapshot_path),
        "warnings": warnings,
    }
    if mcp_tools is not None:
        resp["tools"] = mcp_tools
    return resp


# ---------------------------------------------------------------------------
# Manifest & Package Validation (Shared with CLI)
# ---------------------------------------------------------------------------

def _decode_css_for_audit(css_text: str) -> tuple[str, list[str]]:
    issues: list[str] = []
    s = html_lib.unescape(css_text or "")
    without_comments = re.sub(r"/\*.*?\*/", "", s, flags=re.DOTALL)
    if "/*" in without_comments:
        issues.append("css_unclosed_comment")
        without_comments = without_comments.replace("/*", "")
    s2 = re.sub(r"\\(?:\r\n|\r|\n|\f)", "", without_comments)

    def _hex_repl(match):
        cp = int(match.group(1), 16)
        if 0 < cp <= 0x10FFFF and not (0xD800 <= cp <= 0xDFFF):
            return chr(cp)
        return ""

    s3 = re.sub(r"\\([0-9a-fA-F]{1,6})[ \t\r\n\f]?", _hex_repl, s2)
    s4 = re.sub(r"\\([^\r\n\f0-9a-fA-F])", r"\1", s3)
    s5 = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]+", "", s4)
    return s5, issues


def _validate_css_safety(css_text: str, *, allow_fragment_url: bool = False) -> list[str]:
    norm, issues = _decode_css_for_audit(css_text)
    if re.search(r"@\s*import\b", norm, re.IGNORECASE):
        issues.append("css_import")
    if re.search(r"\bexpression\s*\(", norm, re.IGNORECASE):
        issues.append("css_expression")
    if re.search(r"\b(?:behavior|-moz-binding)\s*:", norm, re.IGNORECASE):
        issues.append("css_binding")
    if re.search(r"javascript\s*:", norm, re.IGNORECASE):
        issues.append("javascript_uri")
    if re.search(r"vbscript\s*:", norm, re.IGNORECASE):
        issues.append("vbscript_uri")
    if allow_fragment_url:
        for m in re.finditer(r"\burl\s*\(([^)]*)\)", norm, re.IGNORECASE):
            target = m.group(1).strip().strip("'\"").strip()
            if not target.startswith("#"):
                issues.append("css_url")
                break
        if re.search(r"\burl\s*\([^)]*$", norm, re.IGNORECASE):
            issues.append("css_url")
    else:
        if re.search(r"\burl\s*\(", norm, re.IGNORECASE):
            issues.append("css_url")
    return issues


class _StaticHTMLValidator(HTMLParser):
    """Strict allowlist HTMLParser validator for static offline guide*.html files."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.issues: list[str] = []
        self._in_style = False
        self._style_chunks: list[str] = []

    def _add_issue(self, kind: str) -> None:
        if kind not in self.issues:
            self.issues.append(kind)

    def _check_url_value(self, raw_val: str) -> tuple[str, str]:
        decoded = html_lib.unescape(raw_val or "")
        compact = re.sub(r"[\x00-\x20]+", "", decoded).lower()
        if compact.startswith("javascript:"):
            self._add_issue("javascript_uri")
        elif compact.startswith("vbscript:"):
            self._add_issue("vbscript_uri")
        elif compact.startswith("data:text/html") or compact.startswith("data:image/svg"):
            self._add_issue("unsafe_data_uri")
        return decoded.strip(), compact

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = (tag or "").lower()
        if t in _FORBIDDEN_HTML_TAG_REASONS:
            self._add_issue(_FORBIDDEN_HTML_TAG_REASONS[t])
        elif t not in _ALLOWED_HTML_TAGS:
            self._add_issue("disallowed_tag:%s" % t)

        if t == "style":
            self._in_style = True
            self._style_chunks = []

        allowed_for_tag = _SAFE_GLOBAL_HTML_ATTRS | _SAFE_TAG_HTML_ATTRS.get(t, frozenset())
        attrs_map: dict[str, str] = {}

        for raw_name, raw_val in attrs:
            aname = (raw_name or "").strip().lower()
            aval = "" if raw_val is None else str(raw_val)
            attrs_map[aname] = aval

            if aname.startswith("on"):
                self._add_issue("inline_event_handler")
                continue
            if aname == "srcset":
                self._add_issue("forbidden_attr:srcset")
                continue
            if aname == "style":
                for css_issue in _validate_css_safety(aval, allow_fragment_url=False):
                    self._add_issue(css_issue)
                continue
            if aname == "src":
                decoded, compact = self._check_url_value(aval)
                if t != "img":
                    self._add_issue("external_resource")
                elif not _SAFE_DATA_IMG_RE.fullmatch(decoded):
                    self._add_issue("external_resource")
                continue
            if aname == "href":
                decoded, compact = self._check_url_value(aval)
                if t != "a":
                    self._add_issue("disallowed_href")
                elif decoded.startswith("#"):
                    pass
                elif decoded.startswith("https://") and not any(ord(c) <= 32 for c in decoded):
                    parsed = urlparse.urlsplit(decoded)
                    host = (parsed.hostname or "").lower().rstrip(".")
                    if not host or host in _METADATA_HOSTNAMES or host.endswith(".internal"):
                        self._add_issue("disallowed_href")
                else:
                    self._add_issue("disallowed_href")
                continue
            if aname in ("action", "formaction", "poster", "data", "cite", "xlink:href", "background", "ping"):
                self._check_url_value(aval)
                self._add_issue("forbidden_attr:%s" % aname)
                continue
            if aname not in allowed_for_tag:
                self._add_issue("disallowed_attr:%s" % aname)

        if t == "meta" and "http-equiv" in attrs_map:
            he = re.sub(r"[\x00-\x20]+", "", html_lib.unescape(attrs_map["http-equiv"])).lower()
            if he == "refresh":
                self._add_issue("meta_refresh")
            elif he == "content-security-policy":
                csp_val = html_lib.unescape(attrs_map.get("content", "")).lower()
                if (
                    "default-src 'none'" not in csp_val
                    or "http:" in csp_val
                    or "https:" in csp_val
                    or "//" in csp_val
                    or "unsafe-eval" in csp_val
                    or ("script-src" in csp_val and "script-src 'none'" not in csp_val)
                ):
                    self._add_issue("unsafe_meta_csp")
            elif he != "content-type":
                self._add_issue("disallowed_meta_http_equiv:%s" % he)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if (tag or "").lower() == "style":
            self._flush_style()

    def handle_endtag(self, tag: str) -> None:
        if (tag or "").lower() == "style" and self._in_style:
            self._flush_style()

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._style_chunks.append(data)

    def handle_pi(self, data: str) -> None:
        self._add_issue("processing_instruction")

    def _flush_style(self) -> None:
        css = "".join(self._style_chunks)
        self._in_style = False
        self._style_chunks = []
        for css_issue in _validate_css_safety(css, allow_fragment_url=False):
            self._add_issue(css_issue)

    def finish(self) -> list[str]:
        self.close()
        if self._in_style:
            self._flush_style()
        return self.issues


def _scan_html_guide_safety(html_text: str, rel_label: str, errors: list[str], warnings: list[str]) -> None:
    """Enforce strict HTMLParser allowlist static HTML safety for guide*.html."""
    validator = _StaticHTMLValidator()
    try:
        validator.feed(html_text)
        issues = validator.finish()
    except Exception:
        issues = ["html_parse_error"]
    for kind in issues:
        errors.append("Unsafe HTML construct (%s) rejected in %s" % (kind, rel_label))
    byte_len = len(html_text.encode("utf-8"))
    if byte_len > 32 * 1024:
        errors.append("HTML guide %s exceeds 32 KiB maximum size (%d bytes)" % (rel_label, byte_len))
    elif byte_len > 6 * 1024:
        warnings.append("HTML guide %s exceeds recommended 6 KiB target (%d bytes)" % (rel_label, byte_len))


def _scan_svg_safety(raw_bytes: bytes, rel_label: str, errors: list[str]) -> None:
    """Strictly validate SVG files against scripts, event handlers, XXE/ENTITY, and external href/url()."""
    if len(raw_bytes) > 256 * 1024:
        errors.append("SVG file %s exceeds 256 KiB maximum size" % rel_label)
    try:
        reject_unsafe_xml(raw_bytes)
    except RunnerError as exc:
        errors.append("Unsafe SVG XML (%s) in %s: %s" % (exc.code, rel_label, exc.detail))
        return

    text = _decode_text_bytes(raw_bytes)
    if re.search(r"<\s*script\b", text, re.IGNORECASE):
        errors.append("Unsafe SVG construct (script_tag) rejected in %s" % rel_label)
    if re.search(r"\bon[a-z]+\s*=", text, re.IGNORECASE):
        errors.append("Unsafe SVG construct (inline_event_handler) rejected in %s" % rel_label)

    try:
        root = ET.fromstring(text.lstrip("\ufeff"))
    except ET.ParseError:
        errors.append("Invalid SVG XML in %s" % rel_label)
        return

    if _local_tag(root.tag).lower() != "svg":
        errors.append("SVG root element must be <svg> in %s" % rel_label)

    found_issues: set[str] = set()
    for el in root.iter():
        el_tag = _local_tag(el.tag).lower()
        if el_tag in _FORBIDDEN_SVG_TAGS:
            found_issues.add("svg_forbidden_tag:%s" % el_tag)
        if el_tag == "style":
            css_text = "".join(el.itertext())
            for ci in _validate_css_safety(css_text, allow_fragment_url=True):
                found_issues.add("svg_" + ci)
        for attr, raw_val in el.attrib.items():
            aname = _local_tag(attr).lower()
            val = html_lib.unescape(str(raw_val or ""))
            compact = re.sub(r"[\x00-\x20]+", "", val).lower()
            if aname.startswith("on"):
                found_issues.add("inline_event_handler")
            if aname in ("href", "src"):
                if compact and not compact.startswith("#"):
                    found_issues.add("svg_external_href")
            if aname == "style":
                for ci in _validate_css_safety(val, allow_fragment_url=True):
                    found_issues.add("svg_" + ci)
            elif "url(" in compact:
                for ci in _validate_css_safety(val, allow_fragment_url=True):
                    found_issues.add("svg_" + ci)

    for issue in sorted(found_issues):
        errors.append("Unsafe SVG construct (%s) rejected in %s" % (issue, rel_label))


def extract_zip_safely(
    zip_path: Path,
    dest_dir: Path,
    *,
    max_entries: int = MAX_ZIP_ENTRIES,
    max_total_bytes: int = MAX_ZIP_TOTAL_BYTES,
) -> list[str]:
    """Bounded streaming ZIP extractor (never trusts info.file_size or calls extractall/copyfileobj)."""
    if os.path.islink(str(zip_path)):
        raise RunnerError("symlink_rejected", "Package archive cannot be a symlink")
    if os.path.islink(str(dest_dir)):
        raise RunnerError("symlink_rejected", "Extraction destination cannot be a symlink")
    try:
        zf = zipfile.ZipFile(str(zip_path), "r")
    except (OSError, zipfile.BadZipFile):
        raise RunnerError("invalid_zip", "Invalid .oddotpkg ZIP archive") from None

    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise RunnerError(
                "zip_too_many_entries",
                "ZIP archive exceeds maximum entry count (%d)" % max_entries,
            )

        seen_lower: set[str] = set()
        for info in infos:
            name = info.filename
            if info.flag_bits & 0x1:
                raise RunnerError("zip_encrypted", "Encrypted ZIP entry rejected: %s" % name)
            if not name or "\x00" in name or "\\" in name or name.startswith("/"):
                raise RunnerError("zip_unsafe_path", "ZIP-slip unsafe entry path rejected: %s" % name)
            trimmed = name.rstrip("/")
            if not trimmed:
                raise RunnerError("zip_unsafe_path", "ZIP-slip empty entry path rejected: %s" % name)
            parts = trimmed.split("/")
            if any(part in ("", ".", "..") for part in parts):
                raise RunnerError("zip_unsafe_path", "ZIP-slip unsafe entry path rejected: %s" % name)

            lower_key = trimmed.lower()
            if lower_key in seen_lower:
                raise RunnerError(
                    "zip_duplicate_entry",
                    "Case-insensitive duplicate ZIP entry rejected: %s" % name,
                )
            seen_lower.add(lower_key)

            mode_fmt = stat.S_IFMT(info.external_attr >> 16)
            if mode_fmt == stat.S_IFLNK:
                raise RunnerError("symlink_rejected", "Symlink entry inside ZIP rejected: %s" % name)
            if mode_fmt not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise RunnerError(
                    "zip_special_mode",
                    "Special UNIX file mode inside ZIP rejected: %s" % name,
                )
            if info.is_dir() and mode_fmt == stat.S_IFREG:
                raise RunnerError(
                    "zip_special_mode",
                    "Mismatched directory mode inside ZIP rejected: %s" % name,
                )
            if not info.is_dir() and mode_fmt == stat.S_IFDIR:
                raise RunnerError(
                    "zip_special_mode",
                    "Mismatched file mode inside ZIP rejected: %s" % name,
                )

        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_root = dest_dir.resolve()
        total_bytes = 0
        extracted: list[str] = []

        for info in infos:
            trimmed = info.filename.rstrip("/")
            target = dest_dir / trimmed
            target.parent.mkdir(parents=True, exist_ok=True)
            _assert_no_symlink_components(target.parent, stop_at=dest_dir)
            resolved_target = target.resolve()
            if os.path.commonpath([str(dest_root), str(resolved_target)]) != str(dest_root):
                raise RunnerError("zip_unsafe_path", "ZIP-slip entry escapes destination: %s" % info.filename)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if os.path.lexists(str(target)):
                raise RunnerError("zip_duplicate_entry", "Duplicate target path in ZIP: %s" % info.filename)
            try:
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > max_total_bytes:
                            raise RunnerError(
                                "zip_too_large",
                                "ZIP archive actual decompressed size exceeds %d bytes" % max_total_bytes,
                            )
                        dst.write(chunk)
            except RunnerError:
                raise
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError):
                raise RunnerError("invalid_zip", "Corrupt or unreadable ZIP entry: %s" % info.filename) from None
            unix_perm = (info.external_attr >> 16) & 0o777
            os.chmod(target, 0o755 if (unix_perm & 0o111) else 0o644)
            extracted.append(trimmed)

        return extracted


def _read_zip_member_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int) -> bytes:
    if info.flag_bits & 0x1:
        raise RunnerError("zip_encrypted", "Encrypted ZIP entry rejected: %s" % info.filename)
    mode_fmt = stat.S_IFMT(info.external_attr >> 16)
    if mode_fmt == stat.S_IFLNK:
        raise RunnerError("symlink_rejected", "manifest.json inside archive is a symlink")
    if mode_fmt not in (0, stat.S_IFREG):
        raise RunnerError("zip_special_mode", "manifest.json inside archive has invalid UNIX mode")
    chunks: list[bytes] = []
    total = 0
    with zf.open(info, "r") as src:
        while True:
            chunk = src.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise RunnerError("file_too_large", "manifest.json inside archive exceeds maximum size")
            chunks.append(chunk)
    return b"".join(chunks)


def _load_manifest_from_path_or_dict(item) -> dict:
    if isinstance(item, dict):
        return item
    p = Path(str(item))
    if os.path.islink(str(p)):
        raise RunnerError("symlink_rejected", "Manifest or package path cannot be a symlink")
    if p.is_file() and p.suffix.lower() in (".oddotpkg", ".zip"):
        with zipfile.ZipFile(str(p), "r") as zf:
            if "manifest.json" not in zf.namelist():
                raise RunnerError("manifest_missing", "Archive does not contain manifest.json")
            info = zf.getinfo("manifest.json")
            raw = _read_zip_member_bounded(zf, info, max_bytes=1024 * 1024)
            return json.loads(raw.decode("utf-8"))
    if p.is_dir():
        p = p / "manifest.json"
    return json.loads(_safe_open_read_bytes(p, max_bytes=1024 * 1024).decode("utf-8"))


def _domain_covered_by_old(domain: str, old_domains: list[str]) -> bool:
    d = domain.lower().rstrip(".")
    old_set = {x.lower().rstrip(".") for x in old_domains}
    if d in old_set:
        return True
    if d.startswith("*."):
        return False
    return _host_matches_allowlist(d, list(old_set))


def _allows_dynamic_local_endpoint(manifest: dict) -> bool:
    rt = manifest.get("runtime") if isinstance(manifest.get("runtime"), dict) else {}
    perms = manifest.get("permissions") if isinstance(manifest.get("permissions"), dict) else {}
    return bool(
        rt.get("allow_dynamic_local_endpoint")
        or rt.get("allowDynamicLocalEndpoint")
        or perms.get("allow_dynamic_local_endpoint")
        or perms.get("allowDynamicLocalEndpoint")
    )


def diff_permissions(old_pkg_or_manifest, new_pkg_or_manifest) -> dict:
    """Compare full old vs new connector manifests to detect any privilege or execution expansion."""
    old_m = _load_manifest_from_path_or_dict(old_pkg_or_manifest)
    new_m = _load_manifest_from_path_or_dict(new_pkg_or_manifest)
    old_p = old_m.get("permissions") if isinstance(old_m.get("permissions"), dict) else {}
    new_p = new_m.get("permissions") if isinstance(new_m.get("permissions"), dict) else {}
    old_rt = old_m.get("runtime") if isinstance(old_m.get("runtime"), dict) else {}
    new_rt = new_m.get("runtime") if isinstance(new_m.get("runtime"), dict) else {}

    old_domains = [str(x).lower().rstrip(".") for x in (old_p.get("network_domains") or [])]
    new_domains = [str(x).lower().rstrip(".") for x in (new_p.get("network_domains") or [])]
    added_domains = sorted(d for d in new_domains if not _domain_covered_by_old(d, old_domains))

    added_permissions: list[str] = []
    for bool_key in ("local_network", "clipboard", "process_exec"):
        if not bool(old_p.get(bool_key)) and bool(new_p.get(bool_key)):
            added_permissions.append(bool_key)

    # write_tools can be bool (contract) or list[str] (future/ext)
    old_wt = old_p.get("write_tools", False)
    new_wt = new_p.get("write_tools", False)
    if isinstance(old_wt, bool) and isinstance(new_wt, bool):
        if not old_wt and new_wt:
            added_permissions.append("write_tools")
    elif isinstance(new_wt, list):
        old_wt_set = set(old_wt) if isinstance(old_wt, list) else set()
        for wt in sorted(set(str(x) for x in new_wt) - old_wt_set):
            added_permissions.append("write_tools:" + wt)
    elif bool(new_wt) and not bool(old_wt):
        added_permissions.append("write_tools")

    for list_key in ("filesystem", "macos_tcc"):
        old_set = {str(x) for x in (old_p.get(list_key) or [])}
        new_set = {str(x) for x in (new_p.get(list_key) or [])}
        for added in sorted(new_set - old_set):
            added_permissions.append("%s:%s" % (list_key, added))

    # Removing any redaction rule weakens privacy and counts as permission expansion
    old_red = {str(x) for x in (old_p.get("redaction") or [])} | {str(x) for x in (old_rt.get("redaction") or [])}
    new_red = {str(x) for x in (new_p.get("redaction") or [])} | {str(x) for x in (new_rt.get("redaction") or [])}
    for removed in sorted(old_red - new_red):
        added_permissions.append("removed_redaction:" + removed)

    # Runtime execution surface changes
    old_type = str(old_rt.get("type") or "")
    new_type = str(new_rt.get("type") or "")
    if old_type != new_type:
        added_permissions.append("runtime_type_changed:%s->%s" % (old_type, new_type))
    elif old_type == "declarative":
        old_kind = str(old_rt.get("kind") or "")
        new_kind = str(new_rt.get("kind") or "")
        if old_kind != new_kind:
            added_permissions.append("declarative_kind_changed:%s->%s" % (old_kind, new_kind))

    if old_rt.get("command") != new_rt.get("command"):
        added_permissions.append("runtime_command_changed")
    if [str(x) for x in (old_rt.get("args") or [])] != [str(x) for x in (new_rt.get("args") or [])]:
        added_permissions.append("runtime_args_changed")
    if (old_rt.get("cwd") or None) != (new_rt.get("cwd") or None):
        added_permissions.append("runtime_cwd_changed")

    if not _allows_dynamic_local_endpoint(old_m) and _allows_dynamic_local_endpoint(new_m):
        added_permissions.append("allow_dynamic_local_endpoint")

    return {
        "expanded": bool(added_domains or added_permissions),
        "added_domains": added_domains,
        "added_permissions": added_permissions,
    }


def _scan_text_for_secret_leaks(text: str, rel_label: str, errors: list[str]) -> None:
    for lineno, line in enumerate(text.splitlines(), 1):
        if _PLACEHOLDER_HINT_RE.search(line):
            continue
        for kind, pat in _LEAK_SCAN_PATTERNS:
            if pat.search(line):
                errors.append(
                    "Potential secret leak (%s) detected in %s:%d" % (kind, rel_label, lineno)
                )


def _check_relative_path_str(val, field_name: str, errors: list[str]) -> bool:
    if not isinstance(val, str) or not val or "\x00" in val or "\\" in val or val.startswith("/"):
        errors.append("%s must be a safe relative path" % field_name)
        return False
    if ".." in Path(val).parts:
        errors.append("%s must not contain '..' path traversal" % field_name)
        return False
    return True


def _validate_url_declaration(
    raw_url: str,
    network_domains: list[str],
    local_network: bool,
    field_name: str,
    errors: list[str],
) -> None:
    if not isinstance(raw_url, str) or not raw_url.strip():
        errors.append("%s must be a non-empty URL" % field_name)
        return
    if PLACEHOLDER_RE.search(raw_url):
        # If URL starts with template like ${config.base_url}/api, require at least domain or local_network
        if not network_domains and not local_network:
            errors.append(
                "%s uses a dynamic URL; declare permissions.network_domains or permissions.local_network=true"
                % field_name
            )
        return
    try:
        validate_url(raw_url, network_domains, local_network, resolve_dns=False)
    except RunnerError as exc:
        errors.append("%s failed security validation (%s): %s" % (field_name, exc.code, exc.detail))


def validate_manifest_dict(manifest) -> tuple[list[str], list[str]]:
    """Validate an oddot.connector.v2 manifest dictionary against schema & security rules."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(manifest, dict):
        return ["manifest.json must contain a JSON object"], warnings

    if manifest.get("format") != FORMAT_ID:
        errors.append("format must be '%s'" % FORMAT_ID)
    if manifest.get("schema_version") != SCHEMA_VERSION or isinstance(manifest.get("schema_version"), bool):
        errors.append("schema_version must be integer 2")

    cid = manifest.get("id")
    if not isinstance(cid, str) or not ID_RE.fullmatch(cid):
        errors.append("id must match ^[a-z][a-z0-9-]{1,47}$")
    elif is_reserved_connector_id(cid):
        errors.append("id %r is reserved and cannot be used" % cid)

    ver = manifest.get("version")
    if not isinstance(ver, str) or not SEMVER_RE.fullmatch(ver):
        errors.append("version must be valid SemVer")

    for field, max_len in (("name", 60), ("name_en", 60), ("scope", 90), ("scope_en", 90)):
        val = manifest.get(field)
        if not isinstance(val, str) or not (1 <= len(val.strip()) <= max_len):
            errors.append("%s must be a non-empty string (1..%d chars)" % (field, max_len))

    author = manifest.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str) or not author["name"].strip():
        errors.append("author must be an object with non-empty 'name'")
    else:
        if "url" in author and author["url"] is not None:
            if not isinstance(author["url"], str) or not author["url"].startswith("https://"):
                errors.append("author.url must be an https:// URL")
        if "github" in author and author["github"] is not None:
            if not isinstance(author["github"], str) or not GITHUB_HANDLE_RE.fullmatch(author["github"]):
                errors.append("author.github must be a valid GitHub handle")

    for url_field in ("homepage", "repository"):
        if url_field in manifest and manifest[url_field] is not None:
            u = manifest[url_field]
            if not isinstance(u, str) or not u.startswith("https://") or any(ord(c) <= 32 for c in u):
                errors.append("%s must be an https:// URL" % url_field)

    if manifest.get("category") not in CATEGORIES:
        errors.append("category must be one of: %s" % ", ".join(sorted(CATEGORIES)))
    if manifest.get("declared_tier") not in DECLARED_TIERS:
        errors.append("declared_tier must be one of: %s" % ", ".join(sorted(DECLARED_TIERS)))

    if "keywords" in manifest and manifest["keywords"] is not None:
        if not isinstance(manifest["keywords"], list) or not all(
            isinstance(k, str) and 1 <= len(k) <= 40 for k in manifest["keywords"]
        ):
            errors.append("keywords must be a list of short strings")

    icons = manifest.get("icons")
    if icons is not None:
        if not isinstance(icons, dict):
            errors.append("icons must be an object")
        else:
            for ik in ("light", "dark"):
                if ik in icons and icons[ik] is not None:
                    _check_relative_path_str(icons[ik], "icons." + ik, errors)
            if "accent_hex" in icons and icons["accent_hex"] is not None:
                if not isinstance(icons["accent_hex"], str) or not ACCENT_HEX_RE.fullmatch(icons["accent_hex"]):
                    errors.append("icons.accent_hex must match ^#[0-9A-Fa-f]{6}$")
            if "app_bundle_ids" in icons and icons["app_bundle_ids"] is not None:
                if not isinstance(icons["app_bundle_ids"], list) or not all(
                    isinstance(b, str) and b for b in icons["app_bundle_ids"]
                ):
                    errors.append("icons.app_bundle_ids must be a list of strings")
    else:
        warnings.append("icons section not declared; default fallback icon will be used")

    guides = manifest.get("guides")
    if guides is not None:
        if not isinstance(guides, dict):
            errors.append("guides must be an object")
        else:
            for gk in _GUIDE_KEYS:
                if gk in guides and guides[gk] is not None:
                    _check_relative_path_str(guides[gk], "guides." + gk, errors)
    else:
        warnings.append("guides section not declared; human/agent setup docs recommended")

    if "estimated_clicks" in manifest and manifest["estimated_clicks"] is not None:
        ec = manifest["estimated_clicks"]
        if isinstance(ec, bool) or not isinstance(ec, int) or not (1 <= ec <= 10):
            errors.append("estimated_clicks must be an integer between 1 and 10")

    if "quick_steps" in manifest and manifest["quick_steps"] is not None:
        qs = manifest["quick_steps"]
        if not isinstance(qs, list) or not (1 <= len(qs) <= 4):
            errors.append("quick_steps must be an array of 1 to 4 step objects")
        else:
            for idx, step in enumerate(qs):
                sp = "quick_steps[%d]" % idx
                if not isinstance(step, dict):
                    errors.append("%s must be an object" % sp)
                    continue
                for sk in ("title_zh", "title_en", "detail_zh", "detail_en"):
                    if not isinstance(step.get(sk), str) or not step[sk].strip():
                        errors.append("%s.%s is required" % (sp, sk))
                if step.get("action_url") is not None:
                    au = step["action_url"]
                    if not isinstance(au, str) or not au.startswith("https://") or any(ord(c) <= 32 for c in au):
                        errors.append("%s.action_url must be an https:// URL" % sp)

    if "hot_update" in manifest and manifest["hot_update"] is not None:
        hu = manifest["hot_update"]
        if not isinstance(hu, dict):
            errors.append("hot_update must be an object")
        else:
            if hu.get("channel") is not None and hu["channel"] not in _HOT_UPDATE_CHANNELS:
                errors.append("hot_update.channel must be 'catalog' or 'custom'")
            if hu.get("min_app_version") is not None:
                mav = hu["min_app_version"]
                if not isinstance(mav, str) or not _APP_VER_RE.fullmatch(mav):
                    errors.append("hot_update.min_app_version must be a valid version string")

    if "upgrades_from" in manifest and manifest["upgrades_from"] is not None:
        uf = manifest["upgrades_from"]
        if isinstance(uf, str):
            if not ID_RE.fullmatch(uf):
                errors.append("upgrades_from must be a valid connector ID string or array of IDs")
        elif isinstance(uf, list):
            if len(uf) > 16 or not all(isinstance(x, str) and ID_RE.fullmatch(x) for x in uf):
                errors.append("upgrades_from must be a valid connector ID string or array of IDs")
        else:
            errors.append("upgrades_from must be a valid connector ID string or array of IDs")

    if "tools" in manifest and manifest["tools"] is not None:
        tools_decl = manifest["tools"]
        if not isinstance(tools_decl, list) or len(tools_decl) > 128:
            errors.append("tools must be an array of at most 128 tool objects")
        else:
            for idx, tool_obj in enumerate(tools_decl):
                tp = "tools[%d]" % idx
                if not isinstance(tool_obj, dict):
                    errors.append("%s must be an object" % tp)
                    continue
                tname = tool_obj.get("name")
                if not isinstance(tname, str) or not (1 <= len(tname.strip()) <= 128):
                    errors.append("%s.name must be a non-empty string (1..128 chars)" % tp)
                if "description" in tool_obj and tool_obj["description"] is not None:
                    if not isinstance(tool_obj["description"], str) or len(tool_obj["description"]) > 512:
                        errors.append("%s.description must be a string (<= 512 chars)" % tp)
                taccess = tool_obj.get("access")
                if taccess is not None and taccess not in ("read", "write"):
                    errors.append("%s.access must be 'read' or 'write'" % tp)
                treq = tool_obj.get("requires_confirmation")
                if treq is not None and not isinstance(treq, bool):
                    errors.append("%s.requires_confirmation must be a boolean" % tp)
                if taccess == "write" and treq is not True:
                    errors.append("%s with access='write' requires requires_confirmation=true" % tp)

    # Permissions
    perms = manifest.get("permissions")
    net_domains: list[str] = []
    local_net = False
    process_exec = False
    clipboard_perm = False
    if not isinstance(perms, dict):
        errors.append("permissions must be an object")
    else:
        for req_p in (
            "network_domains",
            "local_network",
            "filesystem",
            "clipboard",
            "macos_tcc",
            "process_exec",
            "write_tools",
            "redaction",
        ):
            if req_p not in perms:
                errors.append("permissions.%s is required" % req_p)
        if isinstance(perms.get("network_domains"), list):
            for dom in perms["network_domains"]:
                ok_dom, reason = _is_valid_network_domain(dom)
                if not ok_dom:
                    errors.append("permissions.network_domains invalid entry %r: %s" % (dom, reason))
                else:
                    net_domains.append(dom)
        else:
            errors.append("permissions.network_domains must be an array")
        for bkey in ("local_network", "clipboard", "process_exec", "write_tools"):
            if not isinstance(perms.get(bkey), bool):
                errors.append("permissions.%s must be a boolean" % bkey)
        fs_list = perms.get("filesystem")
        if not isinstance(fs_list, list) or not all(
            isinstance(x, str) and x in FILESYSTEM_SCOPES for x in fs_list
        ):
            errors.append(
                "permissions.filesystem must be an array of values in: %s"
                % ", ".join(sorted(FILESYSTEM_SCOPES))
            )
        if not isinstance(perms.get("macos_tcc"), list) or not all(isinstance(x, str) for x in perms["macos_tcc"]):
            errors.append("permissions.macos_tcc must be an array of strings")
        if not isinstance(perms.get("redaction"), list) or not all(
            isinstance(x, str) and x in REDACTION_RULES for x in perms["redaction"]
        ):
            errors.append("permissions.redaction must be an array of valid redaction rules")
        local_net = perms.get("local_network") is True
        process_exec = perms.get("process_exec") is True
        clipboard_perm = perms.get("clipboard") is True

    # user_config
    user_config = manifest.get("user_config")
    seen_cfg_keys: set[str] = set()
    if user_config is not None:
        if not isinstance(user_config, list):
            errors.append("user_config must be an array")
        else:
            for idx, field in enumerate(user_config):
                prefix = "user_config[%d]" % idx
                if not isinstance(field, dict):
                    errors.append("%s must be an object" % prefix)
                    continue
                fkey = field.get("key")
                if not isinstance(fkey, str) or not CONFIG_KEY_RE.fullmatch(fkey):
                    errors.append("%s.key is invalid" % prefix)
                elif fkey in seen_cfg_keys:
                    errors.append("Duplicate user_config key: %s" % fkey)
                else:
                    seen_cfg_keys.add(fkey)
                if field.get("type") not in USER_CONFIG_TYPES:
                    errors.append("%s.type must be a valid user_config type" % prefix)
                for lbl in ("label_zh", "label_en"):
                    if not isinstance(field.get(lbl), str) or not field[lbl].strip():
                        errors.append("%s.%s is required" % (prefix, lbl))
                if field.get("portal_url") is not None:
                    pu = field["portal_url"]
                    if not isinstance(pu, str) or not pu.startswith("https://"):
                        errors.append("%s.portal_url must be https://" % prefix)

    # Runtime
    runtime = manifest.get("runtime")
    if not isinstance(runtime, dict):
        errors.append("runtime must be an object")
    else:
        rtype = runtime.get("type")
        if rtype not in RUNTIME_TYPES:
            errors.append("runtime.type must be one of: %s" % ", ".join(sorted(RUNTIME_TYPES)))
        elif rtype == "remote_mcp":
            if runtime.get("transport") not in MCP_TRANSPORTS:
                errors.append("runtime.transport must be 'streamable-http' or 'sse'")
            _validate_url_declaration(runtime.get("url", ""), net_domains, local_net, "runtime.url", errors)
            auth = runtime.get("auth")
            if not isinstance(auth, dict) or auth.get("type") not in MCP_AUTH_TYPES:
                errors.append("runtime.auth.type must be one of: none, bearer, header, query, oauth2")
            else:
                atype = auth["type"]
                if atype == "header" and (
                    not isinstance(auth.get("header_name"), str)
                    or not HEADER_NAME_RE.fullmatch(auth["header_name"])
                ):
                    errors.append("runtime.auth.header_name is required for header auth")
                if atype == "query" and (
                    not isinstance(auth.get("query_param"), str)
                    or not QUERY_PARAM_RE.fullmatch(auth["query_param"])
                ):
                    errors.append("runtime.auth.query_param is required for query auth")
                if atype == "oauth2":
                    oauth = auth.get("oauth")
                    if not isinstance(oauth, dict):
                        errors.append("runtime.auth.oauth object is required for oauth2")
                    else:
                        for ok in ("authorization_url", "token_url"):
                            if not isinstance(oauth.get(ok), str) or not oauth[ok].startswith("https://"):
                                errors.append("runtime.auth.oauth.%s must be https://" % ok)
                        if not isinstance(oauth.get("scopes"), list):
                            errors.append("runtime.auth.oauth.scopes must be an array")
            if not net_domains and not local_net:
                errors.append("remote_mcp requires permissions.network_domains or permissions.local_network=true")
        elif rtype == "stdio_mcp":
            cmd_val = runtime.get("command")
            if not isinstance(cmd_val, str) or not cmd_val.strip():
                errors.append("runtime.command is required for stdio_mcp")
            else:
                _validate_runtime_command_decl(cmd_val, runtime.get("args"), runtime.get("env"), errors)
            if runtime.get("runtime_hint") is not None and runtime["runtime_hint"] not in STDIO_HINTS:
                errors.append("runtime.runtime_hint invalid for stdio_mcp")
            if runtime.get("cwd") is not None:
                _check_relative_path_str(runtime["cwd"], "runtime.cwd", errors)
            if not process_exec:
                errors.append("stdio_mcp requires permissions.process_exec=true")
        elif rtype == "declarative":
            dkind = runtime.get("kind")
            if dkind not in DECLARATIVE_KINDS:
                errors.append("runtime.kind must be one of: http_json, rss_atom, local_file, clipboard")
            mapping = runtime.get("mapping")
            if not isinstance(mapping, dict):
                errors.append("runtime.mapping is required for declarative runtime")
            else:
                for mk in ("id", "title", "body"):
                    if not isinstance(mapping.get(mk), str) or not mapping[mk].strip():
                        errors.append("runtime.mapping.%s is required" % mk)
            if runtime.get("file_extensions") is not None:
                exts = runtime["file_extensions"]
                if not isinstance(exts, list) or not all(
                    isinstance(e, str) and EXT_RE.fullmatch(e) for e in exts
                ):
                    errors.append("runtime.file_extensions must be a list like ['.csv', '.json']")
            if runtime.get("redaction") is not None:
                if not isinstance(runtime["redaction"], list) or not all(
                    isinstance(r, str) and r in REDACTION_RULES for r in runtime["redaction"]
                ):
                    errors.append("runtime.redaction contains invalid rule")
            if dkind == "http_json":
                _validate_url_declaration(runtime.get("url", ""), net_domains, local_net, "runtime.url", errors)
                if not net_domains and not local_net:
                    errors.append(
                        "declarative http_json requires permissions.network_domains or permissions.local_network=true"
                    )
            elif dkind == "rss_atom" and runtime.get("url"):
                _validate_url_declaration(runtime["url"], net_domains, local_net, "runtime.url", errors)
                if not net_domains and not local_net:
                    errors.append(
                        "declarative rss_atom with url requires permissions.network_domains or permissions.local_network=true"
                    )
            elif dkind == "clipboard" and not clipboard_perm:
                errors.append("declarative clipboard requires permissions.clipboard=true")
        elif rtype == "sync_command":
            cmd_val = runtime.get("command")
            if not isinstance(cmd_val, str) or not cmd_val.strip():
                errors.append("runtime.command is required for sync_command")
            else:
                _validate_runtime_command_decl(cmd_val, runtime.get("args"), runtime.get("env"), errors)
            if runtime.get("runtime_hint") is not None and runtime["runtime_hint"] not in SYNC_HINTS:
                errors.append("runtime.runtime_hint invalid for sync_command")
            if runtime.get("timeout_s") is not None:
                ts = runtime["timeout_s"]
                if isinstance(ts, bool) or not isinstance(ts, int) or not (1 <= ts <= 600):
                    errors.append("runtime.timeout_s must be an integer between 1 and 600")
            if runtime.get("redaction") is not None:
                if not isinstance(runtime["redaction"], list) or not all(
                    isinstance(r, str) and r in REDACTION_RULES for r in runtime["redaction"]
                ):
                    errors.append("runtime.redaction contains invalid rule")
            if not process_exec:
                errors.append("sync_command requires permissions.process_exec=true")

    return errors, warnings


def _validate_runtime_command_decl(cmd_val: str, raw_args, raw_env, errors: list[str]) -> None:
    """Validate static command allowlist, inline eval flags, secret-in-argv, and env keys."""
    cmd = cmd_val.strip()
    if PLACEHOLDER_RE.search(cmd):
        for kind, _key in PLACEHOLDER_RE.findall(cmd):
            if kind == "secret":
                errors.append("runtime.command must not contain ${secret.*} placeholders")
                break
        else:
            errors.append("runtime.command must not contain dynamic placeholders")
    elif "/" in cmd or "\\" in cmd or cmd.startswith("."):
        _check_relative_path_str(cmd, "runtime.command", errors)
    elif cmd not in _ALLOWED_COMMANDS:
        errors.append(
            "runtime.command %r not in allowlist (python3, node, npx, uvx, or package-relative executable)" % cmd
        )

    bare_cmd = cmd if cmd in _ALLOWED_COMMANDS else ""
    if raw_args is not None:
        if not isinstance(raw_args, list):
            errors.append("runtime.args must be an array of strings")
        else:
            for idx, arg in enumerate(raw_args):
                s_arg = str(arg)
                if "\x00" in s_arg:
                    errors.append("runtime.args[%d] contains NUL byte" % idx)
                for kind, _key in PLACEHOLDER_RE.findall(s_arg):
                    if kind == "secret":
                        errors.append("runtime.args[%d] must not contain ${secret.*} placeholders" % idx)
                        break
                if _is_inline_exec_flag(bare_cmd, s_arg):
                    errors.append("runtime.args[%d] uses forbidden inline execution flag: %s" % (idx, s_arg))
                if _arg_has_path_traversal(s_arg):
                    errors.append("runtime.args[%d] contains path traversal: %s" % (idx, s_arg))
                if s_arg.startswith("-") and "=" in s_arg:
                    _, rhs = s_arg.split("=", 1)
                    if _arg_has_path_traversal(rhs):
                        errors.append("runtime.args[%d] contains path traversal in flag value: %s" % (idx, s_arg))

    if raw_env is not None:
        if not isinstance(raw_env, dict):
            errors.append("runtime.env must be an object")
        else:
            for ek in raw_env.keys():
                if _is_forbidden_env_key(str(ek)):
                    errors.append("runtime.env contains forbidden environment variable: %s" % ek)


def _validate_zip_package(zip_path: Path) -> tuple[list[str], list[str]]:
    if os.path.islink(str(zip_path)):
        return ["Package archive cannot be a symlink"], []
    with tempfile.TemporaryDirectory(prefix="oddot-val-") as tmpdir:
        tmp_root = Path(tmpdir)
        try:
            extract_zip_safely(zip_path, tmp_root)
        except RunnerError as exc:
            return [exc.detail], []
        return validate_package(tmp_root)


def validate_package(path: Path) -> tuple[list[str], list[str]]:
    """Validate a connector package directory or .oddotpkg ZIP archive."""
    if not path.exists() and not os.path.islink(str(path)):
        return ["Path does not exist: %s" % path], []
    if os.path.islink(str(path)):
        return ["Package root cannot be a symlink"], []
    if path.is_file() and path.suffix.lower() in (".oddotpkg", ".zip"):
        return _validate_zip_package(path)
    if not path.is_dir():
        return ["Package path must be a directory or .oddotpkg archive"], []

    errors: list[str] = []
    warnings: list[str] = []

    # 1. Walk directory to reject any symlinks, scan text files for leaked secrets,
    #    enforce strict static HTML safety on *.html, and scan *.svg files.
    text_exts = {
        ".json", ".md", ".txt", ".py", ".js", ".ts", ".sh", ".yaml", ".yml",
        ".toml", ".env", ".html", ".htm", ".svg",
    }
    for dirpath, dirnames, filenames in os.walk(str(path), followlinks=False):
        safe_dirs = []
        for d in sorted(dirnames):
            full_d = os.path.join(dirpath, d)
            if os.path.islink(full_d):
                errors.append("Symlink directory rejected: %s" % os.path.relpath(full_d, str(path)))
                continue
            if d in (".git", "__pycache__", "node_modules", ".venv"):
                continue
            safe_dirs.append(d)
        dirnames[:] = safe_dirs
        for fn in sorted(filenames):
            full_f = os.path.join(dirpath, fn)
            rel_f = os.path.relpath(full_f, str(path))
            if os.path.islink(full_f):
                errors.append("Symlink file rejected: %s" % rel_f)
                continue
            p = Path(full_f)
            ext = p.suffix.lower()
            if ext in text_exts:
                try:
                    raw = _safe_open_read_bytes(p, max_bytes=2 * 1024 * 1024)
                    decoded = _decode_text_bytes(raw)
                    _scan_text_for_secret_leaks(decoded, rel_f, errors)
                    if ext in (".html", ".htm"):
                        _scan_html_guide_safety(decoded, rel_f, errors, warnings)
                    elif ext == ".svg":
                        _scan_svg_safety(raw, rel_f, errors)
                except RunnerError:
                    pass

    # 2. Load & validate manifest.json
    manifest_path = path / "manifest.json"
    if not manifest_path.exists():
        errors.append("Missing required manifest.json")
        return errors, warnings
    if os.path.islink(str(manifest_path)):
        errors.append("manifest.json cannot be a symlink")
        return errors, warnings
    try:
        manifest = json.loads(_safe_open_read_bytes(manifest_path, max_bytes=1024 * 1024).decode("utf-8"))
    except (RunnerError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append("Failed to parse manifest.json: %s" % exc)
        return errors, warnings

    m_errors, m_warnings = validate_manifest_dict(manifest)
    errors.extend(m_errors)
    warnings.extend(m_warnings)

    if isinstance(manifest, dict):
        # 3. Verify referenced icons & guides exist inside package
        icons = manifest.get("icons")
        if isinstance(icons, dict):
            for ik in ("light", "dark"):
                if icons.get(ik):
                    try:
                        ip = _resolve_package_relative(path, icons[ik])
                        if not ip.is_file():
                            errors.append("Declared icon file missing: %s" % icons[ik])
                    except RunnerError as exc:
                        errors.append("Invalid icons.%s: %s" % (ik, exc.detail))
        guides = manifest.get("guides")
        if isinstance(guides, dict):
            for gk in _GUIDE_KEYS:
                if guides.get(gk):
                    try:
                        gp = _resolve_package_relative(path, guides[gk])
                        if not gp.is_file():
                            errors.append("Declared guide file missing: %s" % guides[gk])
                    except RunnerError as exc:
                        errors.append("Invalid guides.%s: %s" % (gk, exc.detail))
            if not guides.get("human_zh") or not guides.get("human_en"):
                warnings.append("Both human_zh and human_en guides are recommended")
            if not guides.get("skill"):
                warnings.append("guides.skill (SKILL.md) is recommended for AI agent usage")

        # 4. Verify command/script path safety for stdio_mcp / sync_command
        runtime = manifest.get("runtime")
        if isinstance(runtime, dict) and runtime.get("type") in ("stdio_mcp", "sync_command"):
            cmd = str(runtime.get("command") or "")
            if "/" in cmd or "\\" in cmd or cmd.startswith("."):
                try:
                    cp = _resolve_package_relative(path, cmd)
                    if not cp.is_file():
                        errors.append("Declared runtime.command file missing: %s" % cmd)
                except RunnerError as exc:
                    errors.append("Unsafe runtime.command: %s" % exc.detail)
            hint = str(runtime.get("runtime_hint") or "")
            for arg in runtime.get("args") or []:
                s_arg = str(arg)
                if _arg_has_path_traversal(s_arg):
                    errors.append("Path traversal in runtime.args rejected: %s" % s_arg)
                elif s_arg.startswith("-") and "=" in s_arg:
                    _, rhs = s_arg.split("=", 1)
                    if _arg_has_path_traversal(rhs):
                        errors.append("Path traversal in runtime.args rejected: %s" % s_arg)
                    elif rhs and not rhs.startswith(("/", "http://", "https://")) and os.path.lexists(str(path / rhs)):
                        try:
                            _resolve_package_relative(path, rhs)
                        except RunnerError as exc:
                            errors.append("Unsafe runtime.args path: %s" % exc.detail)
                elif (
                    hint not in ("npx", "uvx")
                    and not s_arg.startswith(("-", "/", "@", "http://", "https://"))
                    and not PLACEHOLDER_RE.search(s_arg)
                ):
                    cand = path / s_arg
                    if "/" in s_arg or os.path.lexists(str(cand)) or s_arg.endswith((".py", ".js", ".mjs", ".cjs")):
                        try:
                            ap = _resolve_package_relative(path, s_arg)
                            if not ap.is_file():
                                errors.append("Referenced script argument missing inside package: %s" % s_arg)
                        except RunnerError as exc:
                            errors.append("Unsafe runtime.args path: %s" % exc.detail)

    return errors, warnings


# ---------------------------------------------------------------------------
# Request Dispatch & Main Entry Point
# ---------------------------------------------------------------------------

def _check_stdio_paths(manifest: dict, config: dict) -> None:
    """Do not report a working source if tools/list ignored a missing input."""
    for field in manifest.get("user_config") or []:
        kind = field.get("type")
        if kind not in ("file", "directory"):
            continue
        path = config.get(field["key"])
        if path is None or path == "":
            if field.get("required"):
                raise RunnerError("missing_file", "Select the required file or directory")
            continue
        try:
            if isinstance(path, str) and os.path.isabs(path):
                target = Path(path)
                valid = target.is_dir() if kind == "directory" else target.is_file()
                if valid and not target.is_symlink() and os.access(path, os.R_OK | (os.X_OK if kind == "directory" else 0)):
                    continue
        except (ValueError, OSError):
            pass
        raise RunnerError("invalid_source_path", "Select an existing readable file or directory")


def handle_request(req: dict) -> dict:
    if not isinstance(req, dict):
        raise RunnerError("invalid_request", "Request must be a JSON object")

    action = req.get("action")
    if action not in ("sync", "stdio_list", "stdio_call", "validate", "diff_permissions"):
        raise RunnerError("invalid_action", "Unsupported action: %r" % (action,))

    if action == "diff_permissions":
        old_src = req.get("old_manifest") if req.get("old_manifest") is not None else req.get("old_path")
        new_src = req.get("new_manifest") if req.get("new_manifest") is not None else req.get("new_path")
        if old_src is None or new_src is None:
            raise RunnerError("invalid_arguments", "old_path/old_manifest and new_path/new_manifest are required")
        diff = diff_permissions(old_src, new_src)
        return {"ok": True, **diff}

    pkg_raw = req.get("package_dir") or req.get("path")
    if not pkg_raw or not isinstance(pkg_raw, str):
        raise RunnerError("missing_package_dir", "package_dir is required")
    package_dir = Path(pkg_raw)

    if action == "validate":
        errors, warnings = validate_package(package_dir)
        return {
            "ok": True,
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
        }

    if os.path.islink(str(package_dir)):
        raise RunnerError("symlink_rejected", "package_dir cannot be a symlink")
    if not package_dir.is_dir():
        raise RunnerError("package_not_found", "package_dir does not exist")

    manifest = req.get("manifest")
    if manifest is None:
        mpath = package_dir / "manifest.json"
        if not mpath.exists() or os.path.islink(str(mpath)):
            raise RunnerError("manifest_missing", "manifest.json missing or symlink")
        try:
            manifest = json.loads(_safe_open_read_bytes(mpath, max_bytes=1024 * 1024).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RunnerError("manifest_invalid", "manifest.json is not valid JSON") from None

    m_errors, _m_warnings = validate_manifest_dict(manifest)
    if m_errors:
        raise RunnerError("manifest_invalid", "; ".join(m_errors[:3]))

    config = req.get("config") if isinstance(req.get("config"), dict) else {}
    raw_secrets = req.get("secrets")
    if isinstance(raw_secrets, dict):
        secrets = {str(k): str(v) for k, v in raw_secrets.items() if v is not None}
    elif isinstance(req.get("secret"), str) and req["secret"]:
        secrets = {"secret": req["secret"]}
    else:
        secrets = {}
    scope = str(req.get("scope") or "")
    cursor = req.get("cursor")
    clipboard_text = req.get("clipboard_text")

    if manifest["runtime"]["type"] == "stdio_mcp":
        _check_stdio_paths(manifest, config)

    if action == "stdio_list":
        timeout_s = float(req.get("timeout_s") or DEFAULT_STDIO_CALL_TIMEOUT_S)
        return action_stdio_list(package_dir, manifest, config, secrets, timeout_s)

    if action == "stdio_call":
        timeout_s = float(req.get("timeout_s") or DEFAULT_STDIO_CALL_TIMEOUT_S)
        return action_stdio_call(
            package_dir,
            manifest,
            config,
            secrets,
            str(req.get("tool") or ""),
            req.get("arguments") if isinstance(req.get("arguments"), dict) else {},
            timeout_s,
        )

    # action == "sync"
    staging_raw = req.get("staging_dir") or req.get("output_dir")
    if not staging_raw and req.get("root"):
        staging_raw = str(Path(req["root"]) / manifest["id"])
    if not staging_raw:
        raise RunnerError("missing_staging_dir", "staging_dir is required for sync")
    timeout_s = int(req.get("timeout_s") or DEFAULT_SYNC_TIMEOUT_S)
    return action_sync(
        package_dir,
        manifest,
        Path(staging_raw),
        config,
        secrets,
        scope,
        cursor if isinstance(cursor, str) else None,
        clipboard_text if isinstance(clipboard_text, str) else None,
        timeout_s,
        Path(req["previous"]) if req.get("previous") else None,
        req.get("reauthorized") is True,
    )


def main() -> int:
    os.umask(0o077)
    secret_values: list[str] = []
    try:
        raw_stdin = sys.stdin.read()
        if not raw_stdin.strip():
            raise RunnerError("empty_stdin", "Expected JSON request on stdin")
        req = json.loads(raw_stdin)
        if isinstance(req, dict):
            sec = req.get("secrets")
            if isinstance(sec, dict):
                secret_values.extend(str(v) for v in sec.values() if isinstance(v, str) and v)
            if isinstance(req.get("secret"), str) and req["secret"]:
                secret_values.append(req["secret"])
        result = handle_request(req)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0
    except RunnerError as exc:
        safe_detail = scrub_secrets(exc.detail, secret_values)
        code = exc.code
        if (not re.fullmatch(r"[a-z0-9_]{1,48}", code)
                or any(secret in code for secret in secret_values)):
            code = "adapter_error"
        sys.stdout.write(
            json.dumps({"ok": False, "error": code, "detail": safe_detail}, ensure_ascii=False) + "\n"
        )
        return 0
    except json.JSONDecodeError:
        sys.stdout.write(
            json.dumps({"ok": False, "error": "invalid_json", "detail": "Malformed stdin JSON"}) + "\n"
        )
        return 0
    except Exception:
        sys.stdout.write(
            json.dumps({"ok": False, "error": "internal_error", "detail": "Unexpected runner error"}) + "\n"
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

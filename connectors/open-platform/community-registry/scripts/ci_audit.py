#!/usr/bin/env python3
"""Zero-dependency security, schema, UX, and dry-run auditor for Oddot Community Connectors.

Python 3.9+ standard library only. Enforces canonical oddot-connector-v2.schema.json
(runtime.type = remote_mcp | stdio_mcp | declarative | sync_command, declared_tier,
network_domains, process_exec, quick_steps, canonical 6 categories) and strict
HTMLParser allowlist validation for static quick guides.
"""

from __future__ import annotations

import argparse
import ast
import csv
import html as html_lib
import ipaddress
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,47}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
APP_VER_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?(?:-[0-9A-Za-z.-]+)?$")
RESERVED_IDS = frozenset({"oddot", "system", "local", "wechat", "default", "builtin", "core"})

RUNTIME_ALIASES = {
    "remote_mcp": "mcp-remote",
    "mcp-remote": "mcp-remote",
    "remote-mcp": "mcp-remote",
    "stdio_mcp": "mcp-stdio",
    "mcp-stdio": "mcp-stdio",
    "stdio-mcp": "mcp-stdio",
    "declarative": "declarative-http",
    "declarative-http": "declarative-http",
    "local_file": "local-file",
    "local-file": "local-file",
    "sync_command": "script-bridge",
    "script-bridge": "script-bridge",
}

VALID_CATEGORIES = frozenset({
    "office",
    "mapsTravel",
    "commerceLife",
    "socialMedia",
    "financeBills",
    "smartHealth",
})

CANONICAL_FS_SCOPES = frozenset({
    "user_selected",
    "downloads",
    "documents",
    "desktop",
})

ALLOWED_STDIO_COMMANDS = frozenset({
    "uvx",
    "uv",
    "npx",
    "node",
    "python3",
    "python",
    "deno",
    "bun",
})

WRITE_VERB_PREFIXES = (
    "create_",
    "update_",
    "delete_",
    "remove_",
    "send_",
    "post_",
    "put_",
    "patch_",
    "order_",
    "pay_",
    "transfer_",
    "upload_",
    "share_",
    "book_",
    "cancel_",
    "publish_",
    "write_",
    "modify_",
    "drop_",
    "set_",
)

UNCONDITIONALLY_FORBIDDEN_HOSTS = frozenset({
    "169.254.169.254",
    "100.100.100.200",
    "0.0.0.0",
    "fd00:ec2::254",
    "metadata.google.internal",
    "metadata.goog",
    "metadata.azure.com",
    "metadata.azure.internal",
    "metadata.tencentyun.com",
    "metadata.aliyun.com",
    "metadata",
    "instance-data",
    "instance-data.ec2.internal",
})

METADATA_HOSTS = frozenset({
    "169.254.169.254",
    "100.100.100.200",
    "metadata.google.internal",
    "metadata.goog",
    "metadata.azure.com",
    "metadata.azure.internal",
    "metadata.tencentyun.com",
    "metadata.aliyun.com",
    "instance-data.ec2.internal",
    "fd00:ec2::254",
})

_LINK_LOCAL_V4 = ipaddress.ip_network("169.254.0.0/16")
_CGNAT_V4 = ipaddress.ip_network("100.64.0.0/10")
_UNSPEC_V4 = ipaddress.ip_network("0.0.0.0/8")
_LOOPBACK_V4 = ipaddress.ip_network("127.0.0.0/8")
_RFC1918_V4 = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_LINK_LOCAL_V6 = ipaddress.ip_network("fe80::/10")
_AWS_IMDS_V6 = ipaddress.ip_network("fd00:ec2::/32")
_OBFUSCATED_IP_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]+|\d+)(?:\.(?:0x[0-9a-f]+|0[0-7]+|\d+))*$", re.I)
_DNS_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_DNS_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)

BINARY_MAGICS = (
    (b"\x7fELF", "ELF binary"),
    (b"\xfe\xed\xfa\xce", "Mach-O 32-bit binary"),
    (b"\xce\xfa\xed\xfe", "Mach-O 32-bit LE binary"),
    (b"\xfe\xed\xfa\xcf", "Mach-O 64-bit binary"),
    (b"\xcf\xfa\xed\xfe", "Mach-O 64-bit LE binary"),
    (b"\xca\xfe\xba\xbe", "Mach-O universal/Java class binary"),
    (b"MZ", "PE/DOS executable"),
)

MAX_TOTAL_BYTES = 10 * 1024 * 1024
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_MANIFEST_BYTES = 256 * 1024
MAX_HTML_BYTES = 256 * 1024
MAX_FILE_COUNT = 200

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("OpenAI/API sk- token", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}")),
    ("Linear API key", re.compile(r"\blin_api_[A-Za-z0-9]{16,}")),
    ("Google OAuth token", re.compile(r"\bya29\.[A-Za-z0-9._-]{16,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Notion token", re.compile(r"\bntn_[A-Za-z0-9]{16,}")),
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "hardcoded Bearer token",
        re.compile(r"(?i)\bAuthorization\s*:\s*Bearer\s+(?!\$\{|<|YOUR_|EXAMPLE|DEMO|TEST)[A-Za-z0-9._-]{16,}"),
    ),
    (
        "inline secret assignment",
        re.compile(
            r"""(?i)\b(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|secret[_-]?key)\s*[:=]\s*["']?(?!\$\{|<|YOUR_|EXAMPLE|DEMO|TEST|REDACTED|\*+|false|true|null)[A-Za-z0-9._/+=-]{14,}"""
        ),
    ),
    (
        "personal home directory path",
        re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/)"),
    ),
    (
        "unmasked 11-digit mobile number",
        re.compile(r"(?<![0-9*])1[3-9]\d{9}(?![0-9*])"),
    ),
]

PLACEHOLDER_EMAIL_DOMAINS = (
    "example.com",
    "example.org",
    "example.net",
    "users.noreply.github.com",
    "oddot.local",
)
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")

FORBIDDEN_EDITION_STRINGS = (
    "国内版",
    "国际版",
    "海外版",
    "DeepSeek版",
    "Codex版",
    "CN Edition",
    "Global Edition",
)

DANGEROUS_SHELL_RE = re.compile(
    r"(?i)(?:\bcurl\b[^|\n]*\|\s*(?:ba)?sh|\bwget\b[^|\n]*\|\s*(?:ba)?sh|\brm\s+-rf\s+/|\bsudo\b|\bchmod\s+777\b)"
)

# Strict HTML allowlist for static quick guides (stdlib HTMLParser)
ALLOWED_HTML_TAGS = frozenset({
    "html", "head", "meta", "title", "style", "body",
    "main", "header", "footer", "section", "article", "aside", "nav",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "div", "span", "br", "hr",
    "ul", "ol", "li", "dl", "dt", "dd",
    "strong", "em", "b", "i", "small", "code", "pre", "kbd", "blockquote", "mark", "sub", "sup",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
    "figure", "figcaption", "details", "summary",
    "a", "img",
})
ALLOWED_GLOBAL_HTML_ATTRS = frozenset({"class", "id", "lang", "dir", "title", "role", "style"})
ALLOWED_TAG_HTML_ATTRS = {
    "html": frozenset({"lang", "dir"}),
    "meta": frozenset({"charset", "name", "content", "http-equiv"}),
    "a": frozenset({"href", "target", "rel"}),
    "img": frozenset({"src", "alt", "width", "height", "loading", "decoding"}),
    "ol": frozenset({"start", "reversed", "type"}),
    "li": frozenset({"value"}),
    "td": frozenset({"colspan", "rowspan"}),
    "th": frozenset({"colspan", "rowspan", "scope"}),
    "details": frozenset({"open"}),
}
ALLOWED_META_NAMES = frozenset({"viewport", "color-scheme", "description", "author", "theme-color"})
ARIA_ATTR_RE = re.compile(r"^aria-[a-z0-9-]+$")
SAFE_DATA_IMG_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|gif|webp|avif);base64,[A-Za-z0-9+/=\s]+$",
    re.I,
)
UNSAFE_CSS_RE = re.compile(
    r"(?:url\s*\(|(?:-\w+-)?image-set\s*\(|@import\b|expression\s*\(|behavior\s*:|-moz-binding\s*:|"
    r"javascript\s*:|vbscript\s*:|data\s*:\s*text/html|https?\s*:)",
    re.I,
)

TEXT_EXTENSIONS = frozenset({
    ".json",
    ".jsonl",
    ".md",
    ".txt",
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".sh",
    ".command",
    ".yaml",
    ".yml",
    ".toml",
    ".svg",
    ".html",
    ".htm",
    ".css",
    ".csv",
    ".xml",
    ".opml",
    ".ics",
})


def _localized_pair(manifest: dict[str, Any], primary_key: str, en_key: str, fallback_key: str | None = None) -> tuple[str, str]:
    val = manifest.get(primary_key)
    if val is None and fallback_key:
        val = manifest.get(fallback_key)
    if isinstance(val, dict):
        zh = str(val.get("zh") or val.get("zh-Hans") or val.get("en") or "").strip()
        en = str(val.get("en") or manifest.get(en_key) or zh).strip()
        return zh, en
    zh = str(val or "").strip()
    en = str(manifest.get(en_key) or zh).strip()
    return zh, en


def _runtime_mode_and_cfg(manifest: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    rt = manifest.get("runtime")
    if isinstance(rt, str):
        cfg = manifest.get("runtimeConfig") if isinstance(manifest.get("runtimeConfig"), dict) else {}
        raw = rt.strip()
    elif isinstance(rt, dict):
        cfg = rt
        raw = str(rt.get("type") or rt.get("mode") or "").strip()
    else:
        return "", {}

    norm = RUNTIME_ALIASES.get(raw.lower(), "")
    if norm == "declarative-http" and isinstance(cfg, dict):
        kind = str(cfg.get("kind") or "").strip().lower()
        if kind in ("local_file", "clipboard"):
            norm = "local-file"
    return norm, cfg


def _extract_ux_fields(manifest: dict[str, Any]) -> tuple[Any, Any]:
    onboarding = manifest.get("onboarding") if isinstance(manifest.get("onboarding"), dict) else {}
    ux = manifest.get("ux") if isinstance(manifest.get("ux"), dict) else {}
    clicks = manifest.get("estimatedClicks")
    if clicks is None:
        clicks = manifest.get("estimated_clicks")
    if clicks is None:
        clicks = onboarding.get("estimatedClicks", onboarding.get("estimated_clicks"))
    if clicks is None:
        clicks = ux.get("estimatedClicks", ux.get("estimated_clicks"))

    steps = manifest.get("quickSteps")
    if steps is None:
        steps = manifest.get("quick_steps")
    if steps is None:
        steps = onboarding.get("quickSteps", onboarding.get("quick_steps"))
    if steps is None:
        steps = ux.get("quickSteps", ux.get("quick_steps"))
    return clicks, steps


def _normalize_quick_steps(steps_raw: Any, *, lang: str = "zh") -> list[str]:
    if not isinstance(steps_raw, list):
        return []
    out: list[str] = []
    for item in steps_raw:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict):
            if lang == "en":
                title = str(item.get("title_en") or item.get("title") or item.get("title_zh") or "").strip()
                detail = str(item.get("detail_en") or item.get("detail") or item.get("detail_zh") or "").strip()
                sep = ": "
            else:
                title = str(item.get("title_zh") or item.get("title") or item.get("title_en") or "").strip()
                detail = str(item.get("detail_zh") or item.get("detail") or item.get("detail_en") or "").strip()
                sep = "："
            if title and detail:
                out.append(f"{title}{sep}{detail}")
            elif title or detail:
                out.append(title or detail)
    return out


def find_quick_html(connector_dir: Path, manifest: dict[str, Any] | None = None) -> Path | None:
    """Locate the primary minimal static HTML quick-guide file inside a connector directory."""
    candidates: list[str] = []
    guides = manifest.get("guides") if isinstance(manifest, dict) and isinstance(manifest.get("guides"), dict) else {}
    for k in ("quick_html_zh", "quick_html_en"):
        v = guides.get(k)
        if isinstance(v, str) and v.strip():
            candidates.append(v.strip())
    candidates.extend(("guide.html", "guide-zh.html", "guide.zh.html", "docs/guide.html"))
    for rel in candidates:
        candidate = connector_dir / rel
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    for candidate in sorted(connector_dir.glob("guide*.html")):
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _unescape_repeated(val: str) -> str:
    text = val
    for _ in range(3):
        nxt = html_lib.unescape(text)
        if nxt == text:
            break
        text = nxt
    return text


def _normalize_css_for_audit(css_text: str) -> str:
    text = _unescape_repeated(css_text)

    def _decode_hex(m: re.Match[str]) -> str:
        code = int(m.group(1), 16)
        if 0 < code <= 0x10FFFF and not (0xD800 <= code <= 0xDFFF):
            return chr(code)
        return "\ufffd"

    for _ in range(4):
        prev = text
        text = re.sub(r"/\*.*?(?:\*/|\Z)", "", text, flags=re.S)
        text = re.sub(r"\\(?:\r\n|[\r\n\f])", "", text)
        text = re.sub(r"\\([0-9a-fA-F]{1,6})[ \t\r\n\f]?", _decode_hex, text)
        text = re.sub(r"\\([^\r\n\f0-9a-fA-F])", r"\1", text)
        if text == prev:
            break
    return text


def _validate_css_text(css_text: str, filename: str, context: str) -> list[str]:
    errors: list[str] = []
    if "</style" in css_text.lower():
        errors.append(f"{filename}: unsafe </style sequence inside {context}")
    norm = _normalize_css_for_audit(css_text)
    compact = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+", "", norm)
    if UNSAFE_CSS_RE.search(compact):
        errors.append(f"{filename}: forbidden CSS construct (url/@import/expression/external) in {context}")
    return errors


def _classify_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if isinstance(ip_obj, ipaddress.IPv4Address):
        if (
            ip_obj in _LINK_LOCAL_V4
            or ip_obj in _CGNAT_V4
            or ip_obj in _UNSPEC_V4
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        ):
            return "forbidden"
        if ip_obj in _LOOPBACK_V4 or any(ip_obj in net for net in _RFC1918_V4):
            return "local"
        return "public"
    if ip_obj in _AWS_IMDS_V6 or ip_obj in _LINK_LOCAL_V6 or ip_obj.is_unspecified or ip_obj.is_multicast:
        return "forbidden"
    if ip_obj.is_loopback or ip_obj.is_private:
        return "local"
    if ip_obj.is_reserved:
        return "forbidden"
    return "public"


def _classify_host(host: str, *, allow_wildcard: bool) -> tuple[str, str | None]:
    """Return (kind, error_reason) where kind is 'public' | 'local' | 'forbidden' | 'invalid'."""
    h = host.strip().lower()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    h = h.rstrip(".")
    if not h or "/" in h or "://" in h or any(ord(c) <= 32 for c in h) or "%" in h:
        return "invalid", f"invalid host {host!r}"

    if h.startswith("*."):
        if not allow_wildcard:
            return "invalid", f"wildcard host not allowed here: {host!r}"
        rest = h[2:]
        if not rest or "*" in rest:
            return "invalid", f"invalid wildcard host {host!r}"
        if rest in UNCONDITIONALLY_FORBIDDEN_HOSTS or rest == "internal" or rest.endswith(".internal"):
            return "forbidden", f"forbidden internal/metadata wildcard host {host!r}"
        try:
            ipaddress.ip_address(rest)
            return "invalid", f"wildcard IP host forbidden: {host!r}"
        except ValueError:
            pass
        if rest == "local" or rest.endswith(".local"):
            if rest != "local" and not _DNS_DOMAIN_RE.fullmatch(rest):
                return "invalid", f"malformed local wildcard domain {host!r}"
            return "local", None
        if rest.count(".") < 1 or not _DNS_DOMAIN_RE.fullmatch(rest):
            return "invalid", f"overly broad or malformed wildcard host {host!r} (requires >=2 labels after '*.')"
        return "public", None

    if "*" in h:
        return "invalid", f"invalid wildcard host {host!r}"

    if h in UNCONDITIONALLY_FORBIDDEN_HOSTS or h == "internal" or h.endswith(".internal"):
        return "forbidden", f"forbidden cloud metadata or internal host {host!r}"

    try:
        ip_obj = ipaddress.ip_address(h)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        kind = _classify_ip(ip_obj)
        if kind == "forbidden":
            return "forbidden", f"forbidden link-local/CGNAT/metadata/reserved IP {host!r}"
        if allow_wildcard and kind == "public":
            return "invalid", f"IP literal not allowed in network_domains: {host!r}"
        return kind, None

    if _OBFUSCATED_IP_RE.fullmatch(h):
        return "forbidden", f"obfuscated IP literal forbidden: {host!r}"

    if h == "localhost" or h.endswith(".localhost") or h.endswith(".local"):
        if h != "localhost" and not _DNS_DOMAIN_RE.fullmatch(h):
            return "invalid", f"malformed local domain {host!r}"
        return "local", None

    if not _DNS_DOMAIN_RE.fullmatch(h):
        return "invalid", f"malformed domain {host!r}"
    return "public", None


def _domain_matches_allowed(host: str, allowed_domains: set[str]) -> bool:
    h = host.strip().lower().rstrip(".")
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    for pattern in allowed_domains:
        p = pattern.strip().lower().rstrip(".")
        if p.startswith("[") and p.endswith("]"):
            p = p[1:-1]
        if p == h:
            return True
        if p.startswith("*.") and len(p) > 2:
            suffix = p[1:]  # ".example.com"
            if h.endswith(suffix) and len(h) > len(suffix):
                prefix = h[: -len(suffix)]
                if "." not in prefix and _DNS_LABEL_RE.fullmatch(prefix):
                    return True
    return False


def _validate_host(host: str, *, allow_loopback: bool, context: str, allow_wildcard: bool = True) -> list[str]:
    kind, reason = _classify_host(host, allow_wildcard=allow_wildcard)
    if kind in ("invalid", "forbidden"):
        return [f"{context}: {reason}"]
    if kind == "local" and not allow_loopback:
        return [f"{context}: local/LAN host {host!r} requires permissions.local_network=true"]
    return []


def _validate_url(
    url: str,
    *,
    allow_loopback: bool,
    allowed_domains: set[str] | None,
    context: str,
    allow_config_placeholder: bool = False,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(url, str) or not url.strip():
        return [f"{context}: URL must be a non-empty string"]
    raw = url.strip()
    if any(ord(c) <= 32 for c in raw):
        return [f"{context}: URL contains whitespace or control characters"]

    # Dynamic config placeholder like ${config.endpoint}
    if raw.startswith("${config."):
        if not allow_config_placeholder:
            return [f"{context}: config placeholder URL not permitted here"]
        if "@" in raw.split("/", 1)[0]:
            return [f"{context}: embedded credentials in config URL are forbidden"]
        if not allowed_domains and not allow_loopback:
            return [
                f"{context}: ${{config.*}} URL rejected when permissions.network_domains is empty and local_network is false"
            ]
        return []

    parsed = urlsplit(raw)
    scheme = parsed.scheme.lower()
    if parsed.username is not None or parsed.password is not None:
        errors.append(f"{context}: credentials embedded in URL are forbidden")
    if parsed.fragment:
        errors.append(f"{context}: URL fragment not allowed in endpoint")
    try:
        port = parsed.port
    except ValueError:
        return errors + [f"{context}: invalid URL port ({url!r})"]
    if port is not None and not (1 <= port <= 65535):
        errors.append(f"{context}: URL port out of range")

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return errors + [f"{context}: URL missing hostname ({url!r})"]

    kind, reason = _classify_host(host, allow_wildcard=False)
    if kind in ("invalid", "forbidden"):
        return errors + [f"{context}: {reason}"]

    if kind == "local":
        if not allow_loopback:
            errors.append(f"{context}: local/LAN URL {url!r} requires permissions.local_network=true")
        if scheme not in ("http", "https"):
            errors.append(f"{context}: URL must use http:// or https:// (got {url!r})")
        return errors

    if scheme != "https":
        errors.append(f"{context}: remote URL must use https:// (got {url!r})")
    if allowed_domains is not None and not _domain_matches_allowed(host, allowed_domains):
        errors.append(
            f"{context}: host {host!r} is not declared in permissions.network_domains ({sorted(allowed_domains)})"
        )
    return errors


class _StrictStaticHTMLAuditor(HTMLParser):
    """Strict allowlist HTMLParser validator for static Oddot quick guides."""

    def __init__(self, filename: str) -> None:
        super().__init__(convert_charrefs=True)
        self.filename = filename
        self.errors: list[str] = []
        self._style_depth = 0
        self._style_buf: list[str] = []

    def _err(self, msg: str) -> None:
        self.errors.append(f"{self.filename}: {msg}")

    def handle_decl(self, decl: str) -> None:
        if decl.strip().lower() != "doctype html":
            self._err(f"forbidden HTML declaration <!{decl[:40]}>")

    def unknown_decl(self, data: str) -> None:
        self._err("forbidden unknown HTML declaration")

    def handle_pi(self, data: str) -> None:
        self._err("forbidden processing instruction in HTML")

    def handle_comment(self, data: str) -> None:
        if data.lstrip().startswith("["):
            self._err("forbidden conditional HTML comment")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t not in ALLOWED_HTML_TAGS:
            self._err(f"forbidden HTML tag <{t}>")
            return

        if t == "style":
            self._style_depth += 1

        allowed_for_tag = ALLOWED_GLOBAL_HTML_ATTRS | ALLOWED_TAG_HTML_ATTRS.get(t, frozenset())
        seen_attrs: set[str] = set()
        meta_attrs: dict[str, str] = {}

        for raw_name, raw_val in attrs:
            if not raw_name:
                continue
            aname = raw_name.strip().lower()
            if aname in seen_attrs:
                self._err(f"duplicate attribute {aname!r} on <{t}>")
                continue
            seen_attrs.add(aname)

            # Forbid ANY on* event attribute of ANY length
            if aname.startswith("on"):
                self._err(f"forbidden event handler attribute {aname!r} on <{t}>")
                continue

            if aname not in allowed_for_tag and not ARIA_ATTR_RE.fullmatch(aname):
                self._err(f"forbidden attribute {aname!r} on <{t}>")
                continue

            val = _unescape_repeated(raw_val or "").strip()
            compact_val = re.sub(r"[\x00-\x20]+", "", val).lower()
            if any(bad in compact_val for bad in ("javascript:", "vbscript:", "data:text/html")):
                self._err(f"forbidden URI scheme in {aname!r} on <{t}>")
                continue

            if aname == "style":
                self.errors.extend(_validate_css_text(val, self.filename, f"<{t} style>"))
            elif t == "a" and aname == "href":
                if any(ord(c) < 32 or ord(c) == 127 for c in val):
                    self._err("control characters in <a href>")
                elif val.startswith("#"):
                    if ":" in val:
                        self._err(f"invalid fragment <a href={val!r}>")
                else:
                    parsed = urlsplit(val)
                    if parsed.scheme.lower() != "https" or not parsed.hostname:
                        self._err(f"forbidden <a href={val!r}> (only https:// or #fragment allowed)")
                    else:
                        u_errs = _validate_url(
                            val.split("#", 1)[0],
                            allow_loopback=False,
                            allowed_domains=None,
                            context="<a href>",
                        )
                        for ue in u_errs:
                            self._err(ue)
            elif t == "a" and aname == "target":
                if val not in ("_blank", "_self"):
                    self._err(f"forbidden <a target={val!r}>")
            elif t == "img" and aname == "src":
                if not SAFE_DATA_IMG_RE.fullmatch(val):
                    self._err("forbidden <img src> (only base64 data:image/png|jpeg|gif|webp|avif allowed)")
            elif t == "meta":
                meta_attrs[aname] = val

        if t == "meta":
            http_equiv = meta_attrs.get("http-equiv", "").strip().lower()
            if http_equiv:
                if http_equiv != "content-security-policy":
                    self._err(f"forbidden <meta http-equiv={http_equiv!r}>")
                else:
                    csp_val = meta_attrs.get("content", "").lower()
                    if "script-src" in csp_val or "http:" in csp_val or "https:" in csp_val:
                        self._err("unsafe <meta http-equiv='Content-Security-Policy'> directive")
            meta_name = meta_attrs.get("name", "").strip().lower()
            if meta_name and meta_name not in ALLOWED_META_NAMES:
                self._err(f"forbidden <meta name={meta_name!r}>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "style" and self._style_depth > 0:
            self._style_depth -= 1
            if self._style_depth == 0:
                css_block = "".join(self._style_buf)
                self._style_buf.clear()
                self.errors.extend(_validate_css_text(css_block, self.filename, "<style>"))

    def handle_data(self, data: str) -> None:
        if self._style_depth > 0:
            self._style_buf.append(data)


def validate_static_html(content: str, filename: str = "guide.html") -> list[str]:
    """Strictly validate a minimal static HTML quick-guide using stdlib HTMLParser allowlist."""
    errors: list[str] = []
    raw_bytes = content.encode("utf-8")
    if len(raw_bytes) > MAX_HTML_BYTES:
        errors.append(f"{filename}: HTML size {len(raw_bytes)} exceeds {MAX_HTML_BYTES} bytes")
    if not content.strip():
        errors.append(f"{filename}: HTML guide is empty")
        return errors

    parser = _StrictStaticHTMLAuditor(filename)
    parser.feed(content)
    parser.close()
    if parser._style_depth > 0:
        css_block = "".join(parser._style_buf)
        parser.errors.append(f"{filename}: unclosed <style> tag")
        parser.errors.extend(_validate_css_text(css_block, filename, "<style>"))
    errors.extend(parser.errors)

    for meta_host in METADATA_HOSTS:
        if meta_host in content:
            errors.append(f"{filename}: forbidden cloud metadata host {meta_host!r}")
    return errors


def _validate_svg(path: Path, rel: str) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8", errors="strict")
    if len(text.encode("utf-8")) > 256 * 1024:
        errors.append(f"{rel}: SVG exceeds 256 KB")
    if re.search(r"<\s*script\b|javascript\s*:|vbscript\s*:|\bon[a-z]*\s*=", text, re.I):
        errors.append(f"{rel}: unsafe script/event handler in SVG")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        return errors + [f"{rel}: invalid SVG XML ({exc})"]
    tag = root.tag.split("}")[-1].lower()
    if tag != "svg":
        errors.append(f"{rel}: root tag must be <svg>, got <{tag}>")
    for el in root.iter():
        el_tag = el.tag.split("}")[-1].lower()
        if el_tag in ("script", "foreignobject", "iframe", "object", "embed"):
            errors.append(f"{rel}: forbidden SVG element <{el_tag}>")
        for attr, val in el.attrib.items():
            attr_name = attr.split("}")[-1].lower()
            if attr_name.startswith("on"):
                errors.append(f"{rel}: forbidden SVG event attribute {attr_name!r}")
            if attr_name in ("href", "src") and re.match(r"^\s*(?:https?:|javascript:|vbscript:|data:text/html)", val, re.I):
                errors.append(f"{rel}: forbidden external or script reference in SVG ({attr_name}={val!r})")
    return errors


SYNTHETIC_TEST_PHONES = frozenset({
    "13800138000", "13800000000", "13900000000",
    "13812345678", "13912345678", "13987654321", "13887654321",
})
MOBILE_PHONE_RE = re.compile(r"(?<![0-9*])(1[3-9]\d{9})(?![0-9*])")


def _scan_text_for_secrets(text: str, rel: str) -> list[str]:
    errors: list[str] = []
    in_fixture_dir = rel.startswith("tests/") or rel.startswith("samples/")
    for label, pattern in SECRET_PATTERNS:
        if label == "unmasked 11-digit mobile number":
            for pm in MOBILE_PHONE_RE.finditer(text):
                num = pm.group(1)
                if in_fixture_dir and (num in SYNTHETIC_TEST_PHONES or len(set(num[3:])) <= 2):
                    continue
                errors.append(f"{rel}: potential secret/PII leak ({label}: {num!r}...)")
                break
            continue
        m = pattern.search(text)
        if m:
            snippet = m.group(0)[:32]
            errors.append(f"{rel}: potential secret/PII leak ({label}: {snippet!r}...)")
    for m in EMAIL_RE.finditer(text):
        domain = m.group(1).lower()
        if not any(domain == d or domain.endswith("." + d) for d in PLACEHOLDER_EMAIL_DOMAINS):
            errors.append(f"{rel}: non-example email address detected ({m.group(0)!r}); redact or use @example.com")
            break
    for meta_host in METADATA_HOSTS:
        if meta_host in text:
            errors.append(f"{rel}: forbidden cloud metadata host {meta_host!r}")
    for bad in FORBIDDEN_EDITION_STRINGS:
        if bad in text:
            errors.append(f"{rel}: forbidden edition label {bad!r}")
    return errors


def _audit_python_file(path: Path, rel: str) -> list[str]:
    errors: list[str] = []
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError as exc:
        return [f"{rel}: Python syntax error: {exc}"]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                errors.append(f"{rel}:{node.lineno}: forbidden dynamic call {node.func.id}()")
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr in ("loads", "load") and isinstance(node.func.value, ast.Name) and node.func.value.id == "pickle":
                    errors.append(f"{rel}:{node.lineno}: forbidden pickle.{node.func.attr}()")
                if node.func.attr == "system" and isinstance(node.func.value, ast.Name) and node.func.value.id == "os":
                    errors.append(f"{rel}:{node.lineno}: forbidden os.system() call")
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    errors.append(f"{rel}:{node.lineno}: subprocess shell=True is forbidden")
    return errors


def _resolve_json_path(obj: Any, dotted: str) -> Any:
    if not dotted:
        return obj
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _dry_run_declarative_mapping(runtime_cfg: dict[str, Any], sample_dirs: list[Path]) -> tuple[list[str], str | None]:
    mapping = runtime_cfg.get("mapping")
    sample_resp = None
    for d in sample_dirs:
        cand = d / "sample-response.json"
        if cand.is_file():
            sample_resp = cand
            break
    if not isinstance(mapping, dict) or sample_resp is None:
        return [], None
    errors: list[str] = []
    try:
        payload = json.loads(sample_resp.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"{sample_resp.name}: failed to parse JSON ({exc})"], None
    items_path = str(mapping.get("itemsPath") or runtime_cfg.get("items_path") or "")
    title_field = str(mapping.get("titleField") or mapping.get("title") or "title")
    summary_field = str(mapping.get("summaryField") or mapping.get("body") or "summary")
    items = _resolve_json_path(payload, items_path) if items_path else payload
    if not isinstance(items, list) or not items:
        return [f"declarative dry-run: itemsPath {items_path!r} did not yield a non-empty list"], None
    records = []
    for idx, row in enumerate(items):
        if not isinstance(row, dict):
            errors.append(f"declarative dry-run: item[{idx}] is not an object")
            continue
        title = str(_resolve_json_path(row, title_field) or "").strip()
        summary = str(_resolve_json_path(row, summary_field) or "").strip()
        if not title or not summary:
            errors.append(f"declarative dry-run: item[{idx}] missing non-empty {title_field!r}/{summary_field!r}")
        else:
            records.append({"title": title, "summary": summary})
    return errors, f"declarative mapping dry-run produced {len(records)} record(s)"


def _extract_portal_url(manifest: dict[str, Any], runtime_cfg: dict[str, Any]) -> str | None:
    for cand in (manifest.get("portalUrl"), manifest.get("portal_url"), runtime_cfg.get("portalUrl")):
        if isinstance(cand, str) and cand.strip():
            return cand.strip()
    _, steps_raw = _extract_ux_fields(manifest)
    if isinstance(steps_raw, list):
        for s in steps_raw:
            if isinstance(s, dict) and isinstance(s.get("action_url"), str) and s["action_url"].strip():
                return s["action_url"].strip()
    ucfg = manifest.get("user_config") or manifest.get("userConfig")
    if isinstance(ucfg, list):
        for f in ucfg:
            if isinstance(f, dict) and isinstance(f.get("portal_url"), str) and f["portal_url"].strip():
                return f["portal_url"].strip()
    return None


def _extract_min_app_version(manifest: dict[str, Any]) -> str | None:
    hu = manifest.get("hot_update")
    if isinstance(hu, dict):
        v = hu.get("min_app_version") or hu.get("minAppVersion")
        if isinstance(v, str) and v.strip():
            return v.strip()
    v2 = manifest.get("minAppVersion") or manifest.get("min_app_version")
    if isinstance(v2, str) and v2.strip():
        return v2.strip()
    return None


def extract_manifest_fields(manifest: dict[str, Any], connector_dir: Path | None = None) -> dict[str, Any]:
    """Normalize manifest.json v2 fields (canonical schema or shorthand) for index-v2.json."""
    name_zh, name_en = _localized_pair(manifest, "name", "name_en")
    scope_zh, scope_en = _localized_pair(manifest, "scope", "scope_en", fallback_key="description")
    runtime_mode, runtime_cfg = _runtime_mode_and_cfg(manifest)
    author_raw = manifest.get("author")
    if isinstance(author_raw, dict):
        author = str(author_raw.get("name") or author_raw.get("github") or "").strip()
    else:
        author = str(author_raw or "").strip()

    perms_raw = manifest.get("permissions") if isinstance(manifest.get("permissions"), dict) else {}
    net_list = perms_raw.get("network_domains")
    if net_list is None:
        net_list = perms_raw.get("network") or []
    fs_raw = perms_raw.get("filesystem")
    if isinstance(fs_raw, list):
        fs_summary = ", ".join(str(x) for x in fs_raw) if fs_raw else "none"
    else:
        fs_summary = str(fs_raw or "none")
    writes_flag = bool(perms_raw.get("write_tools", perms_raw.get("writes", False)))
    allow_lb = bool(perms_raw.get("local_network", perms_raw.get("allowLoopback", False)))
    secrets_list = list(perms_raw.get("secrets") or [])
    if not secrets_list and isinstance(manifest.get("user_config"), list):
        secrets_list = [
            str(f.get("key")) for f in manifest["user_config"]
            if isinstance(f, dict) and f.get("type") == "secret" and f.get("key")
        ]

    permissions = {
        "network": list(net_list),
        "network_domains": list(net_list),
        "filesystem": fs_summary,
        "secrets": secrets_list,
        "writes": writes_flag,
        "write_tools": writes_flag,
        "allowLoopback": allow_lb,
        "local_network": allow_lb,
        "process_exec": bool(perms_raw.get("process_exec", False)),
        "clipboard": bool(perms_raw.get("clipboard", False)),
        "redaction": list(perms_raw.get("redaction") or []),
        "readOnly": not writes_flag,
    }

    clicks_raw, steps_raw = _extract_ux_fields(manifest)
    estimated_clicks = int(clicks_raw) if isinstance(clicks_raw, int) and not isinstance(clicks_raw, bool) else 2
    quick_steps = _normalize_quick_steps(steps_raw, lang="zh")
    quick_steps_en = _normalize_quick_steps(steps_raw, lang="en")

    portal_url = _extract_portal_url(manifest, runtime_cfg)
    repo_url = manifest.get("repoUrl") or manifest.get("repository") or manifest.get("homepage")
    has_quick_html = bool(connector_dir and find_quick_html(connector_dir, manifest) is not None)
    tier = str(manifest.get("declared_tier") or manifest.get("trustTier") or "community").strip()
    min_app_ver = _extract_min_app_version(manifest)

    return {
        "id": str(manifest.get("id") or "").strip(),
        "version": str(manifest.get("version") or "0.0.0").strip(),
        "format": str(manifest.get("format") or "").strip(),
        "name": name_zh,
        "nameEn": name_en,
        "scope": scope_zh,
        "scopeEn": scope_en,
        "runtime": runtime_mode,
        "trustTier": tier,
        "category": str(manifest.get("category") or "office").strip(),
        "author": author,
        "license": str(manifest.get("license") or "MIT").strip(),
        "repoUrl": str(repo_url).strip() if isinstance(repo_url, str) and repo_url.strip() else None,
        "portalUrl": portal_url,
        "minAppVersion": min_app_ver,
        "permissions": permissions,
        "tools": manifest.get("tools") if isinstance(manifest.get("tools"), list) else [],
        "estimatedClicks": estimated_clicks,
        "quickSteps": quick_steps,
        "quickStepsEn": quick_steps_en,
        "hasQuickHtml": has_quick_html,
    }


def _invoke_optional_sdk_cli(connector_dir: Path, sdk_cli: Path | None) -> tuple[list[str], list[str], str | None]:
    cli = sdk_cli
    if cli is None:
        env_path = os.environ.get("ODDOT_CONNECTOR_CLI")
        if env_path:
            p = Path(env_path)
            if p.is_file():
                cli = p
    if cli is None or not cli.is_file():
        return [], [], None
    proc = subprocess.run(
        [sys.executable, str(cli), "validate", str(connector_dir)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode == 0:
        return [], [], f"oddot_connector.py validate passed ({cli.name})"
    detail = (proc.stderr or proc.stdout).strip()[:400]
    return [f"SDK validator ({cli.name}) failed: {detail}"], [], None


def audit_connector(
    connector_dir: Path,
    *,
    allow_official: bool = False,
    sdk_cli: Path | None = None,
) -> dict[str, Any]:
    """Run all schema, security, privacy, UX, HTML, icon, and dry-run checks on one connector dir."""
    errors: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []
    cid = connector_dir.name

    if not connector_dir.exists() or not connector_dir.is_dir():
        return {
            "id": cid,
            "path": str(connector_dir),
            "passed": False,
            "errors": [f"Connector directory does not exist: {connector_dir}"],
            "warnings": [],
            "notes": [],
            "summary": {},
        }

    if connector_dir.is_symlink():
        errors.append("Connector root directory cannot be a symlink")

    if not ID_RE.fullmatch(cid) or cid in RESERVED_IDS or cid.startswith("community-"):
        errors.append(f"Invalid or reserved connector directory ID: {cid!r} (must match {ID_RE.pattern})")

    root_resolved = connector_dir.resolve()

    # 1. File tree walk: symlink check, binary check, size/count caps, hidden files
    all_files: list[Path] = []
    total_bytes = 0
    for dirpath, dirnames, filenames in os.walk(connector_dir, followlinks=False):
        dp = Path(dirpath)
        for dname in list(dirnames):
            sub = dp / dname
            if sub.is_symlink():
                errors.append(f"Symlink directory rejected: {sub.relative_to(connector_dir).as_posix()}")
                dirnames.remove(dname)
            elif dname in ("__pycache__", ".git"):
                warnings.append(f"Unexpected cache directory found: {sub.relative_to(connector_dir).as_posix()}")
                dirnames.remove(dname)
        for fname in sorted(filenames):
            fpath = dp / fname
            rel = fpath.relative_to(connector_dir).as_posix()
            if fpath.is_symlink():
                errors.append(f"Symlink file rejected: {rel}")
                continue
            try:
                fpath.resolve().relative_to(root_resolved)
            except ValueError:
                errors.append(f"Path escapes connector root: {rel}")
                continue
            if fname in (".DS_Store", ".env") or fname.startswith(".env."):
                errors.append(f"Forbidden hidden/environment file: {rel}")
                continue
            size = fpath.stat().st_size
            total_bytes += size
            if size > MAX_FILE_BYTES:
                errors.append(f"{rel}: file size {size} exceeds {MAX_FILE_BYTES} bytes")
            header = fpath.read_bytes()[:8]
            for magic, desc in BINARY_MAGICS:
                if header.startswith(magic):
                    errors.append(f"{rel}: binary executable rejected ({desc})")
                    break
            all_files.append(fpath)

    if len(all_files) > MAX_FILE_COUNT:
        errors.append(f"File count {len(all_files)} exceeds limit {MAX_FILE_COUNT}")
    if total_bytes > MAX_TOTAL_BYTES:
        errors.append(f"Total package size {total_bytes} exceeds limit {MAX_TOTAL_BYTES} bytes")

    # 2. Manifest v2 validation
    manifest_path = connector_dir / "manifest.json"
    manifest: dict[str, Any] = {}
    if not manifest_path.is_file() or manifest_path.is_symlink():
        errors.append("Missing required manifest.json")
    else:
        raw_manifest = manifest_path.read_bytes()
        if len(raw_manifest) > MAX_MANIFEST_BYTES:
            errors.append(f"manifest.json exceeds {MAX_MANIFEST_BYTES} bytes")
        try:
            parsed = json.loads(raw_manifest.decode("utf-8"))
            if not isinstance(parsed, dict):
                errors.append("manifest.json must be a JSON object")
            else:
                manifest = parsed
        except Exception as exc:
            errors.append(f"manifest.json is not valid UTF-8 JSON: {exc}")

    runtime_mode = ""
    runtime_cfg: dict[str, Any] = {}
    allowed_domains: set[str] = set()
    allow_loopback = False

    if manifest:
        if manifest.get("format") != "oddot.connector.v2":
            errors.append(f"manifest.format must be 'oddot.connector.v2' (got {manifest.get('format')!r})")

        mid = manifest.get("id")
        if mid != cid:
            errors.append(f"manifest.id ({mid!r}) must exactly match directory name ({cid!r})")

        version = manifest.get("version")
        if not isinstance(version, str) or not SEMVER_RE.fullmatch(version):
            errors.append(f"manifest.version must be valid SemVer (got {version!r})")

        name_zh, name_en = _localized_pair(manifest, "name", "name_en")
        if not (1 <= len(name_zh) <= 60) or not (1 <= len(name_en) <= 60):
            errors.append("manifest.name and name_en must each be 1..60 chars")

        scope_zh, scope_en = _localized_pair(manifest, "scope", "scope_en", fallback_key="description")
        if not (1 <= len(scope_zh) <= 120) or not (1 <= len(scope_en) <= 120):
            errors.append("manifest.scope and scope_en must each be 1..120 chars")

        category = manifest.get("category")
        if category not in VALID_CATEGORIES:
            errors.append(f"manifest.category must be one of {sorted(VALID_CATEGORIES)} (got {category!r})")

        tier = str(manifest.get("declared_tier") or manifest.get("trustTier") or "community").strip()
        if not allow_official and tier == "official":
            errors.append("Community submissions cannot self-assign declared_tier='official'")
        elif tier not in ("community", "localOffline", "official"):
            errors.append(f"Invalid declared_tier: {tier!r}")

        author_raw = manifest.get("author")
        if isinstance(author_raw, dict):
            author_ok = bool(str(author_raw.get("name") or author_raw.get("github") or "").strip())
            if author_raw.get("url") is not None:
                errors.extend(
                    _validate_url(
                        author_raw["url"],
                        allow_loopback=False,
                        allowed_domains=None,
                        context="manifest.author.url",
                    )
                )
        else:
            author_ok = isinstance(author_raw, str) and bool(author_raw.strip())
        if not author_ok:
            errors.append("manifest.author is required")

        lic = manifest.get("license")
        if lic is not None and (not isinstance(lic, str) or not re.fullmatch(r"[A-Za-z0-9.+-]{2,64}", lic.strip())):
            errors.append(f"manifest.license must be a valid SPDX identifier (got {lic!r})")

        hu = manifest.get("hot_update")
        if hu is not None:
            if not isinstance(hu, dict):
                errors.append("manifest.hot_update must be an object")
            elif hu.get("min_app_version") is not None:
                mv = hu["min_app_version"]
                if not isinstance(mv, str) or not APP_VER_RE.fullmatch(mv.strip()):
                    errors.append(f"manifest.hot_update.min_app_version invalid: {mv!r}")

        # Hot-update & minimum-click UX metadata
        clicks_raw, steps_raw = _extract_ux_fields(manifest)
        if not isinstance(clicks_raw, int) or isinstance(clicks_raw, bool) or not (1 <= clicks_raw <= 10):
            errors.append(
                "manifest.estimated_clicks (or estimatedClicks) is required and must be an integer between 1 and 10"
            )
        if not isinstance(steps_raw, list) or not (1 <= len(steps_raw) <= 5):
            errors.append(
                "manifest.quick_steps (or quickSteps) is required and must be a list of 1..5 concise onboarding steps"
            )
        else:
            for idx, step in enumerate(steps_raw):
                if isinstance(step, str):
                    if not (2 <= len(step.strip()) <= 200):
                        errors.append(f"manifest.quickSteps[{idx}] must be 2..200 chars")
                    elif re.search(r"<\s*script\b|javascript\s*:", step, re.I):
                        errors.append(f"manifest.quickSteps[{idx}] contains forbidden script content")
                elif isinstance(step, dict):
                    t_zh = str(step.get("title_zh") or "").strip()
                    d_zh = str(step.get("detail_zh") or "").strip()
                    if not t_zh or not d_zh:
                        errors.append(f"manifest.quick_steps[{idx}] object requires title_zh and detail_zh")
                    if step.get("action_url") is not None:
                        errors.extend(
                            _validate_url(
                                step["action_url"],
                                allow_loopback=False,
                                allowed_domains=None,
                                context=f"manifest.quick_steps[{idx}].action_url",
                            )
                        )
                else:
                    errors.append(f"manifest.quick_steps[{idx}] must be a string or quickStep object")

        # Optional URLs
        for key in ("repoUrl", "repository", "homepage", "portalUrl", "portal_url"):
            u = manifest.get(key)
            if u is not None:
                errors.extend(_validate_url(u, allow_loopback=False, allowed_domains=None, context=f"manifest.{key}"))

        if isinstance(manifest.get("user_config"), list):
            for idx, fld in enumerate(manifest["user_config"]):
                if isinstance(fld, dict) and fld.get("portal_url") is not None:
                    errors.extend(
                        _validate_url(
                            fld["portal_url"],
                            allow_loopback=False,
                            allowed_domains=None,
                            context=f"manifest.user_config[{idx}].portal_url",
                        )
                    )

        # Permissions & SSRF checks (canonical snake_case + shorthand)
        perms = manifest.get("permissions")
        if not isinstance(perms, dict):
            errors.append("manifest.permissions object is required")
            perms = {}
        else:
            allow_loopback = bool(perms.get("local_network", perms.get("allowLoopback", False)))
            net = perms.get("network_domains")
            if net is None:
                net = perms.get("network", [])
            if not isinstance(net, list) or not all(isinstance(h, str) for h in net):
                errors.append("manifest.permissions.network_domains must be a list of hostnames")
            else:
                for host in net:
                    h_errs = _validate_host(
                        host,
                        allow_loopback=allow_loopback,
                        context="permissions.network_domains",
                        allow_wildcard=True,
                    )
                    errors.extend(h_errs)
                    if not h_errs:
                        allowed_domains.add(host.strip().lower().rstrip("."))

            fs_perm = perms.get("filesystem", [])
            if isinstance(fs_perm, list):
                for item in fs_perm:
                    if not isinstance(item, str) or not item.strip():
                        errors.append(f"permissions.filesystem contains empty/non-string scope: {item!r}")
                        continue
                    norm_fs = item.strip()
                    if ".." in norm_fs or norm_fs in ("/", "~", "~/.ssh") or norm_fs.startswith(("/", "~")):
                        errors.append(f"permissions.filesystem contains unsafe scope: {item!r}")
                        continue
                    base_scope = norm_fs.split(":", 1)[1] if ":" in norm_fs else norm_fs
                    if base_scope not in CANONICAL_FS_SCOPES:
                        errors.append(
                            f"permissions.filesystem scope {item!r} must use canonical scopes {sorted(CANONICAL_FS_SCOPES)}"
                        )
            elif fs_perm not in ("none", "selected-files", "import-dir") and fs_perm not in CANONICAL_FS_SCOPES:
                errors.append(
                    f"permissions.filesystem must be a list of canonical scopes {sorted(CANONICAL_FS_SCOPES)} (got {fs_perm!r})"
                )

            if "write_tools" in perms and not isinstance(perms["write_tools"], bool):
                errors.append("permissions.write_tools must be a boolean")

            secrets = perms.get("secrets", [])
            if not isinstance(secrets, list) or not all(
                isinstance(s, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,63}", s) for s in secrets
            ):
                errors.append("permissions.secrets must be a list of credential names like MY_API_TOKEN")

        # Runtime checks
        runtime_mode, runtime_cfg = _runtime_mode_and_cfg(manifest)
        if not runtime_mode:
            errors.append(
                "manifest.runtime.type must be remote_mcp|stdio_mcp|declarative|sync_command"
            )
        else:
            if runtime_mode == "local-file":
                if allowed_domains:
                    errors.append("local_file/clipboard connectors must declare permissions.network_domains as empty []")
                if str(runtime_cfg.get("kind") or "").lower() == "clipboard" and perms.get("clipboard") is not True:
                    errors.append("declarative clipboard runtime requires permissions.clipboard=true")
            elif runtime_mode in ("mcp-remote", "declarative-http"):
                endpoint = runtime_cfg.get("endpoint") or runtime_cfg.get("url") or runtime_cfg.get("baseUrl")
                if not endpoint:
                    errors.append(f"runtime.{runtime_mode} requires 'url' or 'endpoint'")
                else:
                    errors.extend(
                        _validate_url(
                            endpoint,
                            allow_loopback=allow_loopback,
                            allowed_domains=allowed_domains,
                            context=f"runtime.{runtime_mode}.url",
                            allow_config_placeholder=True,
                        )
                    )
                auth_cfg = runtime_cfg.get("auth")
                if isinstance(auth_cfg, dict) and isinstance(auth_cfg.get("oauth"), dict):
                    for ok in ("authorization_url", "token_url"):
                        ou = auth_cfg["oauth"].get(ok)
                        if ou is not None:
                            errors.extend(
                                _validate_url(
                                    ou,
                                    allow_loopback=False,
                                    allowed_domains=None,
                                    context=f"runtime.auth.oauth.{ok}",
                                )
                            )
            elif runtime_mode in ("mcp-stdio", "script-bridge"):
                # Canonical schema requires permissions.process_exec == true for stdio_mcp & sync_command
                if perms.get("process_exec") is not True:
                    errors.append(
                        f"runtime.{runtime_mode} (stdio_mcp / sync_command) requires permissions.process_exec=true"
                    )
                cmd = str(runtime_cfg.get("command") or runtime_cfg.get("entrypoint") or "").strip()
                args = runtime_cfg.get("args", [])
                if not cmd:
                    errors.append(f"runtime.{runtime_mode} requires 'command' or 'entrypoint'")
                else:
                    if cmd.startswith("./"):
                        target = (connector_dir / cmd[2:]).resolve()
                        try:
                            target.relative_to(root_resolved)
                        except ValueError:
                            errors.append(f"runtime command escapes connector root: {cmd!r}")
                        if not target.is_file():
                            errors.append(f"runtime command target not found: {cmd!r}")
                    elif cmd not in ALLOWED_STDIO_COMMANDS:
                        errors.append(
                            f"runtime command {cmd!r} not in allowlist ({sorted(ALLOWED_STDIO_COMMANDS)} or relative ./script)"
                        )
                if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                    errors.append(f"runtime.{runtime_mode}.args must be a list of strings")
                else:
                    joined = " ".join([cmd] + args)
                    if DANGEROUS_SHELL_RE.search(joined):
                        errors.append(f"runtime.{runtime_mode}: dangerous shell invocation detected")

        # Write-gate verification
        tools = manifest.get("tools", [])
        if not isinstance(tools, list):
            errors.append("manifest.tools must be a list when provided")
            tools = []
        for idx, tool in enumerate(tools):
            if not isinstance(tool, dict):
                errors.append(f"manifest.tools[{idx}] must be an object")
                continue
            tname = str(tool.get("name") or "").strip()
            if not tname:
                errors.append(f"manifest.tools[{idx}].name is required")
                continue
            access = str(tool.get("access") or "read").strip().lower()
            looks_mutating = (
                access == "write"
                or bool(tool.get("mutating", False))
                or tname.lower().startswith(WRITE_VERB_PREFIXES)
            )
            if looks_mutating:
                gated = bool(
                    tool.get("requiresConfirmation")
                    or tool.get("requires_confirmation")
                    or tool.get("writeGate")
                    or tool.get("write_gate")
                    or tool.get("confirmation") == "required"
                )
                if not gated:
                    errors.append(
                        f"Write-gate violation: tool {tname!r} appears mutating and MUST declare requiresConfirmation: true"
                    )

    # 3. Bilingual README check (supports README.md + README.en.md OR README-en.md OR manifest.guides)
    guides_cfg = manifest.get("guides") if isinstance(manifest.get("guides"), dict) else {}
    zh_candidates = [guides_cfg.get("human_zh"), "README.md"]
    en_candidates = [guides_cfg.get("human_en"), "README.en.md", "README-en.md"]
    for label, cands in (("Chinese README", zh_candidates), ("English README", en_candidates)):
        found_readme = None
        for rel_name in cands:
            if isinstance(rel_name, str) and rel_name.strip():
                rp = connector_dir / rel_name.strip()
                if rp.is_file() and not rp.is_symlink():
                    found_readme = rp
                    break
        if found_readme is None:
            errors.append(f"Missing required bilingual guide: {label} (expected README.md & README-en.md / README.en.md)")
        else:
            rtext = found_readme.read_text(encoding="utf-8", errors="replace").strip()
            if not rtext.startswith("# ") or len(rtext) < 60:
                errors.append(f"{found_readme.name} must start with '# ' title and contain at least 60 chars")

    # 4. Dual-theme icons check (supports assets/icon-{light,dark}.{svg,png}, icons/{light,dark}.{svg,png}, or manifest.icons)
    icons_cfg = manifest.get("icons") if isinstance(manifest.get("icons"), dict) else {}
    for theme in ("light", "dark"):
        icon_path: Path | None = None
        declared = icons_cfg.get(theme)
        if isinstance(declared, str) and declared.strip():
            cand = connector_dir / declared.strip()
            if cand.is_file() and not cand.is_symlink():
                icon_path = cand
            else:
                errors.append(f"Declared icons.{theme} file not found: {declared!r}")
        else:
            for rel_icon in (
                f"assets/icon-{theme}.svg",
                f"assets/icon-{theme}.png",
                f"icons/{theme}.svg",
                f"icons/{theme}.png",
            ):
                cand = connector_dir / rel_icon
                if cand.is_file() and not cand.is_symlink():
                    icon_path = cand
                    break
            if icon_path is None:
                errors.append(f"Missing dual-theme icon: assets/icon-{theme}.svg or icons/{theme}.svg")
        if icon_path is not None:
            rel_icon = icon_path.relative_to(connector_dir).as_posix()
            if icon_path.suffix.lower() == ".svg":
                errors.extend(_validate_svg(icon_path, rel_icon))
            elif icon_path.suffix.lower() == ".png":
                if not icon_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                    errors.append(f"{rel_icon}: invalid PNG magic header")
            else:
                errors.append(f"{rel_icon}: icon must be .svg or .png")

    # 5. Per-file secret/PII scan, strict HTML allowlist check, script syntax checks
    html_files_checked = 0
    for fpath in all_files:
        rel = fpath.relative_to(connector_dir).as_posix()
        ext = fpath.suffix.lower()
        if ext in TEXT_EXTENSIONS:
            try:
                content = fpath.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                errors.append(f"{rel}: text file is not valid UTF-8")
                continue
            errors.extend(_scan_text_for_secrets(content, rel))
            if ext in (".html", ".htm"):
                html_files_checked += 1
                errors.extend(validate_static_html(content, rel))
            elif ext in (".sh", ".command"):
                if DANGEROUS_SHELL_RE.search(content):
                    errors.append(f"{rel}: dangerous shell command detected")
                proc = subprocess.run(["/bin/bash", "-n", str(fpath)], capture_output=True, text=True, timeout=10)
                if proc.returncode != 0:
                    errors.append(f"{rel}: bash -n syntax error: {proc.stderr.strip()}")
                else:
                    notes.append(f"{rel}: bash -n syntax OK")
            elif ext == ".py":
                py_errs = _audit_python_file(fpath, rel)
                errors.extend(py_errs)
                if not py_errs:
                    notes.append(f"{rel}: Python AST safety & syntax OK")

    if html_files_checked:
        notes.append(f"Validated {html_files_checked} static minimal HTML guide file(s) via strict allowlist")

    # 6. Sample dry-run tests (supports samples/ or tests/)
    sample_dirs = [
        connector_dir / d for d in ("samples", "tests")
        if (connector_dir / d).is_dir() and not (connector_dir / d).is_symlink()
    ]
    fixtures: list[Path] = []
    for sdir in sample_dirs:
        fixtures.extend(
            p for p in sorted(sdir.iterdir())
            if p.is_file() and not p.is_symlink() and not p.name.startswith(".")
        )

    if not fixtures:
        if runtime_mode in ("local-file", "declarative-http"):
            errors.append("Missing synthetic sample fixtures under samples/ or tests/")
        else:
            warnings.append("No synthetic fixtures under samples/ or tests/ (recommended for dry-run coverage)")
    else:
        for fx in fixtures:
            rel_fx = fx.relative_to(connector_dir).as_posix()
            suf = fx.suffix.lower()
            try:
                raw_txt = fx.read_text(encoding="utf-8")
                if suf == ".json":
                    parsed_fx = json.loads(raw_txt)
                    if fx.name == "expected-records.json":
                        recs = parsed_fx.get("records") if isinstance(parsed_fx, dict) else parsed_fx
                        if not isinstance(recs, list) or not recs:
                            errors.append(f"{rel_fx}: expected non-empty records list")
                        else:
                            for idx, rec in enumerate(recs):
                                if not isinstance(rec, dict) or not str(rec.get("title", "")).strip() or not str(rec.get("summary", "")).strip():
                                    errors.append(f"{rel_fx}: records[{idx}] must have non-empty title and summary")
                            notes.append(f"{rel_fx}: {len(recs)} expected record(s) valid")
                elif suf == ".jsonl":
                    lines = [ln for ln in raw_txt.splitlines() if ln.strip()]
                    if not lines:
                        errors.append(f"{rel_fx}: empty JSONL fixture")
                    for ln in lines:
                        if not isinstance(json.loads(ln), dict):
                            errors.append(f"{rel_fx}: every JSONL line must be a JSON object")
                            break
                elif suf in (".xml", ".opml"):
                    ET.fromstring(raw_txt)
                    notes.append(f"{rel_fx}: XML fixture syntax OK")
                elif suf == ".csv":
                    rows = list(csv.reader(raw_txt.splitlines()))
                    if len(rows) < 2:
                        errors.append(f"{rel_fx}: CSV fixture must contain header + at least 1 row")
                    else:
                        notes.append(f"{rel_fx}: CSV fixture ({len(rows) - 1} data row(s)) OK")
            except Exception as exc:
                errors.append(f"{rel_fx}: fixture parse error ({exc})")

        if runtime_mode == "declarative-http":
            dr_errs, dr_note = _dry_run_declarative_mapping(runtime_cfg, sample_dirs)
            errors.extend(dr_errs)
            if dr_note:
                notes.append(dr_note)

    # 7. Optional oddot_connector.py SDK check
    sdk_errs, sdk_warns, sdk_note = _invoke_optional_sdk_cli(connector_dir, sdk_cli)
    errors.extend(sdk_errs)
    warnings.extend(sdk_warns)
    if sdk_note:
        notes.append(sdk_note)

    summary = extract_manifest_fields(manifest, connector_dir) if manifest else {}
    return {
        "id": cid,
        "path": str(connector_dir),
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "notes": notes,
        "summary": summary,
    }


def render_markdown_report(results: list[dict[str, Any]]) -> str:
    """Format a clean GitHub PR audit comment in Markdown."""
    all_ok = all(r["passed"] for r in results)
    lines = [
        "<!-- oddot-connector-audit -->",
        "## " + ("✅ Oddot Connector Audit Passed" if all_ok else "❌ Oddot Connector Audit Failed"),
        "",
        "| Connector | Version | Runtime | Clicks | Quick HTML | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        s = r.get("summary") or {}
        ver = s.get("version") or "-"
        rt = s.get("runtime") or "-"
        clicks = f"⚡ {s['estimatedClicks']}" if s.get("estimatedClicks") else "-"
        qhtml = "Yes" if s.get("hasQuickHtml") else "No"
        status = "✅ PASS" if r["passed"] else f"❌ FAIL ({len(r['errors'])})"
        lines.append(f"| `{r['id']}` | `{ver}` | `{rt}` | {clicks} | {qhtml} | {status} |")
    lines.append("")

    for r in results:
        lines.append(f"### `{r['id']}`")
        s = r.get("summary") or {}
        if s:
            perms = s.get("permissions") or {}
            net = ", ".join(perms.get("network_domains") or perms.get("network") or []) or "none (offline)"
            writes = "⚠️ Write tools (gated)" if perms.get("write_tools") else "Read-only"
            lines.append(
                f"- **Permissions**: network=`{net}` · fs=`{perms.get('filesystem', 'none')}` · process_exec=`{perms.get('process_exec', False)}` · mode=`{writes}`"
            )
            if s.get("quickSteps"):
                lines.append("- **Quick Steps**: " + " → ".join(s["quickSteps"]))
        if r["errors"]:
            lines.append("- **Errors**:")
            for err in r["errors"]:
                lines.append(f"  - ❌ {err}")
        if r["warnings"]:
            lines.append("- **Warnings**:")
            for warn in r["warnings"]:
                lines.append(f"  - ⚠️ {warn}")
        if r["notes"]:
            lines.append("- **Checks**:")
            for note in r["notes"]:
                lines.append(f"  - ✓ {note}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_text_report(results: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for r in results:
        badge = "PASS" if r["passed"] else "FAIL"
        lines.append(f"[{badge}] {r['id']} ({r['path']})")
        for err in r["errors"]:
            lines.append(f"  ERROR: {err}")
        for warn in r["warnings"]:
            lines.append(f"  WARN:  {warn}")
        for note in r["notes"]:
            lines.append(f"  INFO:  {note}")
    return "\n".join(lines) + ("\n" if lines else "")


def discover_connectors(connectors_dir: Path) -> list[Path]:
    if not connectors_dir.is_dir():
        return []
    return sorted(
        p for p in connectors_dir.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="*", type=Path, help="Connector directories to audit")
    parser.add_argument("--all", action="store_true", help="Audit all subdirectories under --connectors-dir")
    parser.add_argument("--connectors-dir", type=Path, default=Path("connectors"), help="Root connectors directory")
    parser.add_argument("--format", choices=("text", "markdown", "json"), default="text")
    parser.add_argument("--report-file", type=Path, help="Optional file path to write the rendered report")
    parser.add_argument("--allow-empty", action="store_true", help="Exit 0 if no connector directories exist")
    parser.add_argument("--allow-official", action="store_true", help="Allow declared_tier=official (maintainers only)")
    parser.add_argument("--sdk-cli", type=Path, default=None, help="Optional path to oddot_connector.py")
    args = parser.parse_args(argv)

    targets = list(args.targets)
    if args.all:
        targets.extend(discover_connectors(args.connectors_dir))

    seen: set[Path] = set()
    unique_targets: list[Path] = []
    for t in targets:
        rp = t.resolve()
        if rp not in seen:
            seen.add(rp)
            unique_targets.append(t)

    if not unique_targets:
        msg = "No connector directories found to audit.\n"
        if args.format == "markdown":
            msg = "<!-- oddot-connector-audit -->\nℹ️ No connector directories changed or present.\n"
        elif args.format == "json":
            msg = json.dumps({"passed": True, "results": []}, indent=2) + "\n"
        if args.report_file:
            args.report_file.write_text(msg, encoding="utf-8")
        sys.stdout.write(msg)
        return 0 if args.allow_empty else 1

    results = [
        audit_connector(t, allow_official=args.allow_official, sdk_cli=args.sdk_cli)
        for t in unique_targets
    ]
    all_passed = all(r["passed"] for r in results)

    if args.format == "markdown":
        rendered = render_markdown_report(results)
    elif args.format == "json":
        rendered = json.dumps({"passed": all_passed, "results": results}, ensure_ascii=False, indent=2) + "\n"
    else:
        rendered = render_text_report(results)

    if args.report_file:
        args.report_file.parent.mkdir(parents=True, exist_ok=True)
        args.report_file.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered)
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

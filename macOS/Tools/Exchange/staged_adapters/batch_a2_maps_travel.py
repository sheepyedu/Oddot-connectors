"""Staged Batch A2 Oddot connectors: Maps & Travel (pure Python 3.12 stdlib only).

Connectors:
  - baidu-maps: Official Baidu Maps Remote Streamable HTTP MCP + Place v2 REST
  - tencent-maps: Official Tencent Location Services MCP + WebService Place/Geocoder API
  - fliggy: Official Fliggy FlyAI CLI local JSON/JSONL + Official Remote MCP (strict HTTP 451 breaker)
  - flight-master: Official Flight Master DAST Aviation Data MCP (remote Bearer, local proxy, local JSON)

Zero third-party imports; must import cleanly under `python3.12 -I -S -B`.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import ssl
import time
import urllib.error
import urllib.parse as url
import urllib.request


EXTRA_HOSTS = {
    "mcp.map.baidu.com",
    "api.map.baidu.com",
    "apis.map.qq.com",
    "mcp.map.qq.com",
    "flyai.open.fliggy.com",
    "mcp.fliggy.com",
    "fly.huoli.com",
    "dast.133.cn",
}

CLOUD_SERVICES = (
    "baidu-maps",
    "tencent-maps",
    "fliggy",
    "flight-master",
)

ALL_NEW_SERVICES = (
    "baidu-maps",
    "tencent-maps",
    "fliggy",
    "flight-master",
)

_BAIDU_HOSTS = {"mcp.map.baidu.com", "api.map.baidu.com"}
_TENCENT_HOSTS = {"mcp.map.qq.com", "apis.map.qq.com"}
_FLIGGY_HOSTS = {"flyai.open.fliggy.com", "mcp.fliggy.com"}
_FLIGHT_MASTER_HOSTS = {"fly.huoli.com", "dast.133.cn"}

_FLIGGY_JUMP_SUFFIXES = (
    "fliggy.com",
    "feizhu.com",
    "router.feizhu.com",
    "alitrip.com",
    "taobao.com",
    "tmall.com",
)

_MAX_HTTP_BYTES = 8 * 1024 * 1024
_MAX_LOCAL_BYTES = 64 * 1024 * 1024
_MAX_DIR_FILES = 100

_BAIDU_AUTH_CODES = {101, 102, 200, 201, 210, 211, 220, 240, 250}
_BAIDU_RATE_CODES = {301, 302, 401, 402}
_TENCENT_AUTH_CODES = {110, 111, 120, 311}
_TENCENT_RATE_CODES = {121}
_TENCENT_NO_MATCH_CODES = {347}

_COORD_RE = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,，]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
_BAIDU_SERVER_AK_RE = re.compile(r"^[A-Za-z0-9]{32}$")
_SAFE_TOKEN_RE = re.compile(r"^[!-~]{6,16384}$")

_WRITE_VERB_EN_RE = re.compile(
    r"(?:^|[_\-\s])("
    r"book|pay|buy|order|reserve|purchase|create|cancel|delete|del|remove|update|modify|edit|"
    r"send|post|submit|checkin|check[_\-]?in|issue|hold|seat|refund|confirm|publish|"
    r"dispatch|write|set|put|patch|mutate|checkout|drop|destroy|insert|append|replace|"
    r"claim|redeem|share|sharelink|grant|revoke|upload|import|trade|place|control|lock|unlock|"
    r"upgrade|ota|firmware|flash|reboot|restart|trigger|toggle|execute|exec|run|"
    r"activate|deactivate|apply|turn|switch|add|save|record|transfer|login|like|cookie|make|points|call[_\-]?service"
    r")(?:$|[_\-\s])",
    re.IGNORECASE,
)
_WRITE_VERB_DESC_EN_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    r"book|buy|purchase|reserve|check[_\-]?in|checkout|mutate|delete|del|destroy|"
    r"lock|unlock|refund|issue|cancel|modify|login|like|cookie|upload|make|sharelink|claim|redeem|points|"
    r"create|update|edit|write|remove|drop|send|submit|pay|publish|confirm|withdraw|transfer|dispatch|"
    r"submit\s+order|create\s+order|place\s+order|pay\s+for"
    r")(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
_EN_NEGATED_CLAUSE_RE = re.compile(
    r"\b(?:read[-\s]?only|readonly|non[-\s]?destructive|"
    r"(?:does\s+not|doesn't|do\s+not|don't|cannot|can't|can\s+not|will\s+not|won't|never|without|no)\s+[a-z0-9\s,/\-]{0,48})",
    re.IGNORECASE,
)
_WRITE_VERB_ZH_RE = re.compile(
    r"(?:预订|预定|预约|下单|支付|付款|取消|删除|移除|修改|更改|退票|退款|改签|出票|开票|值机|选座|确认|"
    r"上传|分享|登录|登陆|点赞|领取|兑换|锁定|解锁|积分)"
)
_ZH_NEGATED_CLAUSE_RE = re.compile(
    r"(?:不含|不支持|不涉及|无法|无需|禁止|切勿|不能|不会|不可|不|免|无|非)[^，。；;\n]{0,24}"
)
_READ_NAME_RE = re.compile(
    r"(?:^|[_\-])("
    r"get|list|query|read|search|fetch|describe|show|find|lookup|check|compare|"
    r"geocode|geocoder|reverse[_\-]?geocode|directions?|route|routing|distance|"
    r"traffic|weather|status|predict|prediction|forecast|detail|details|info|"
    r"price|prices|fare|fares|rate|rates|schedule|schedules|poi|place|places|"
    r"district|airport|airports|flight|flights|hotel|hotels|attraction|attractions"
    r")(?:$|[_\-])",
    re.IGNORECASE,
)
_FLIGGY_STRICT_READ_NAME_RE = re.compile(
    r"^(?:(?:fliggy|flyai)[_\-])?(?:search|query|list|get|find|lookup|compare|check)(?:$|[_\-])",
    re.IGNORECASE,
)

ADAPTER_SPECS = [
    {
        "id": "baidu-maps",
        "zh": "百度地图",
        "en": "Baidu Maps",
        "scope_zh": "实时路线规划、周边 POI 检索、地理编码与位置出行查询",
        "scope_en": "Live routes, nearby POI search, geocoding and travel lookup",
        "source_type": "official_remote_mcp",
        "requires_secret": True,
        "optional_secret": False,
        "needs_scope": False,
        "portal_url": "https://lbsyun.baidu.com/apiconsole/key",
        "portal_zh": "前往百度地图开放平台获取 Token / 服务端 AK",
        "portal_en": "Open Baidu Maps LBS Console for Token / Server AK",
        "symbol": "map.circle.fill",
        "accent_group": "blue",
        "live_mcp": {
            "endpoint": "https://mcp.map.baidu.com/mcp",
            "auth": "bearer_or_query_ak",
            "query_param": "ak",
            "disable_sampling": True,
            "cache_ttl": 300,
            "local_python_action": "baidu_maps_query",
            "risk_default": "read",
        },
        "upstream_refs": [
            "https://lbsyun.baidu.com/faq/api?title=mcpserver/base",
            "https://github.com/baidu-maps/mcp",
        ],
        "kit_files": [
            "一键配置百度地图MCP.command",
            "sample-baidu-maps.json",
        ],
        "summary_notes": (
            "Official Baidu Maps Streamable HTTP MCP (Map Agent Plan Bearer Token or Developer Server AK) "
            "+ Place v2 REST fallback. Redacts query params; never infers home address."
        ),
    },
    {
        "id": "tencent-maps",
        "zh": "腾讯地图",
        "en": "Tencent Maps",
        "scope_zh": "腾讯位置服务官方 MCP、地点检索与正逆地理编码查询",
        "scope_en": "Official Tencent Location MCP, place search and geocoding",
        "source_type": "official_remote_mcp",
        "requires_secret": True,
        "optional_secret": False,
        "needs_scope": False,
        "portal_url": "https://lbs.qq.com/dev/console/application/mine",
        "portal_zh": "前往腾讯位置服务控制台申请 WebService Key",
        "portal_en": "Open Tencent Location Service Console for Key",
        "symbol": "location.circle.fill",
        "accent_group": "teal",
        "live_mcp": {
            "endpoint": "https://mcp.map.qq.com/mcp",
            "auth": "query_key_or_bearer",
            "query_param": "key",
            "disable_sampling": True,
            "cache_ttl": 300,
            "local_python_action": "tencent_maps_query",
            "risk_default": "read",
        },
        "upstream_refs": [
            "https://lbs.qq.com/service/webService/webServiceGuide/webServiceOverview",
            "https://mcp.map.qq.com/mcp",
        ],
        "kit_files": [
            "一键配置腾讯地图Key.command",
            "sample-tencent-maps.json",
        ],
        "summary_notes": (
            "Official Tencent Location Services MCP + WebService Place/Geocoder API. "
            "Separates auth (110/111/120), quota (121), empty payload, and valid no-match results."
        ),
    },
    {
        "id": "fliggy",
        "zh": "飞猪 FlyAI",
        "en": "Fliggy FlyAI",
        "scope_zh": "机票、酒店与景点只读比价，支持官方 CLI 快照与远程 MCP",
        "scope_en": "Read-only flight, hotel and attraction search via CLI or MCP",
        "source_type": "official_cli_or_remote_mcp",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://flyai.open.fliggy.com",
        "portal_zh": "前往飞猪 FlyAI 开放平台获取 CLI 与 API Key",
        "portal_en": "Open Fliggy FlyAI Open Platform",
        "symbol": "airplane.departure",
        "accent_group": "orange",
        "live_mcp": {
            "endpoint": "https://flyai.open.fliggy.com/mcp",
            "auth": "optional_bearer_header",
            "disable_sampling": True,
            "cache_ttl": 300,
            "local_python_action": "fliggy_query",
            "risk_default": "read",
            "strict_451_circuit_breaker": True,
        },
        "upstream_refs": [
            "https://flyai.open.fliggy.com",
            "https://flyai.open.fliggy.com/mcp",
        ],
        "kit_files": [
            "一键安装并运行飞猪FlyAI.command",
            "sample-fliggy.json",
        ],
        "summary_notes": (
            "Supports local flyai CLI JSON/JSONL imports and official mcp.fliggy.com remote MCP "
            "with immediate HTTP 451/429 circuit breaker. Strictly read-only with verified official jump URLs."
        ),
    },
    {
        "id": "flight-master",
        "zh": "航班管家 DAST",
        "en": "Flight Master DAST",
        "scope_zh": "实时航班动态、延误预测、准点率与机场气象只读查询",
        "scope_en": "Read-only flight status, delay prediction and airport weather",
        "source_type": "official_remote_or_local_mcp",
        "requires_secret": False,
        "optional_secret": True,
        "needs_scope": False,
        "portal_url": "https://dast.133.cn",
        "portal_zh": "前往航班管家 DAST 开放平台申请 API Key",
        "portal_en": "Open Flight Master DAST Portal for API Key",
        "symbol": "airplane.circle.fill",
        "accent_group": "blue",
        "live_mcp": {
            "endpoint": "https://fly.huoli.com/mcp/dast_mcp",
            "auth": "optional_bearer_header",
            "disable_sampling": True,
            "cache_ttl": 120,
            "allows_dynamic_local_endpoint": True,
            "default_local_path": "/mcp",
            "risk_default": "read",
        },
        "upstream_refs": [
            "https://dast.133.cn",
            "https://www.npmjs.com/package/aviation-data-mcp",
        ],
        "kit_files": [
            "一键启动航班管家DAST-MCP.command",
            "sample-flight-master.json",
        ],
        "summary_notes": (
            "Official Flight Master DAST Aviation Data MCP (remote Bearer, local stdio-to-HTTP proxy, "
            "or local JSON snapshot). Attaches timestamp and source attribution to every delay prediction."
        ),
    },
]


# ---------------------------------------------------------------------------
# Shared security, redaction, HTTP, MCP, and local-file helpers
# ---------------------------------------------------------------------------


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_imports_dir(kind):
    return Path.home() / "Documents" / "Oddot-Imports" / kind


def _classify_tool_risk(tool):
    """Fail-closed MCP tool risk classifier.

    Checks destructive/non-read annotations and write/mutating verbs BEFORE
    ever trusting `annotations.readOnlyHint == True`. Unknown tools default
    to 'write' unless name or readOnlyHint explicitly establishes read-only.
    """
    if not isinstance(tool, dict):
        return "write"
    annotations = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    if annotations.get("destructiveHint") is True:
        return "write"
    if annotations.get("readOnlyHint") is False:
        return "write"

    name = str(tool.get("name") or "").strip()
    if not name:
        return "write"
    norm_name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    if _WRITE_VERB_EN_RE.search(norm_name) or _WRITE_VERB_ZH_RE.search(norm_name):
        return "write"

    desc = str(tool.get("description") or "").strip()
    if desc:
        desc_zh_clean = _ZH_NEGATED_CLAUSE_RE.sub(" ", desc)
        if _WRITE_VERB_ZH_RE.search(desc_zh_clean):
            return "write"
        desc_en_clean = _EN_NEGATED_CLAUSE_RE.sub(" ", desc)
        desc_en_clean = re.sub(r"\bpoints\s+of\s+interest\b", " ", desc_en_clean, flags=re.IGNORECASE)
        desc_en_norm = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", desc_en_clean)
        if _WRITE_VERB_DESC_EN_RE.search(desc_en_norm):
            return "write"

    if annotations.get("readOnlyHint") is True or _READ_NAME_RE.search(norm_name):
        return "read"
    return "write"


def _scrub_json_value(obj, *secrets_to_hide):
    if isinstance(obj, str):
        return _scrub_secret(obj, *secrets_to_hide)
    if isinstance(obj, list):
        return [_scrub_json_value(x, *secrets_to_hide) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_json_value(v, *secrets_to_hide) for k, v in obj.items()}
    return obj


def _clean_token(cs, token):
    raw = str(token or "").strip()
    if cs is not None and hasattr(cs, "_clean_token"):
        raw = cs._clean_token(raw)
    has_bearer = raw.lower().startswith("bearer ")
    bare = raw[7:].strip() if has_bearer else raw
    if not _SAFE_TOKEN_RE.fullmatch(bare):
        raise cs.Failure("auth")
    return bare, has_bearer


def _validate_https_host(cs, uri, allowed_hosts):
    if not isinstance(uri, str) or not uri.strip():
        raise cs.Failure("destination")
    if any(ord(ch) <= 32 for ch in uri) or "\\" in uri:
        raise cs.Failure("destination")
    p = url.urlsplit(uri)
    host = (p.hostname or "").lower()
    if (
        p.scheme != "https"
        or not host
        or p.fragment
        or p.username is not None
        or p.password is not None
        or p.port is not None
        or host not in allowed_hosts
        or p.netloc.lower() not in allowed_hosts
    ):
        raise cs.Failure("destination")
    return p


def _redact_url(uri):
    p = url.urlsplit(str(uri or ""))
    if not p.scheme or not p.netloc:
        return ""
    host = p.hostname or p.netloc
    return f"{p.scheme}://{host}{p.path}"


def _scrub_secret(text, *secrets_to_hide):
    out = str(text or "")
    out = re.sub(
        r"[?&](?:ak|key|token|api_key|apikey)=[^&\s\"'）)\]}]+",
        "[REDACTED]",
        out,
        flags=re.IGNORECASE,
    )
    for sec in secrets_to_hide:
        s = str(sec or "").strip()
        if len(s) >= 4:
            out = out.replace(s, "[REDACTED]")
            enc = url.quote(s, safe="")
            if enc != s:
                out = out.replace(enc, "[REDACTED]")
    return out


def _fetch_https_raw(
    cs,
    uri,
    headers,
    body=None,
    method=None,
    *,
    allowed_hosts=EXTRA_HOSTS,
    retry_on_5xx=True,
    strict_451=False,
):
    _validate_https_host(cs, uri, allowed_hosts)
    ca = Path(getattr(cs, "__file__", __file__)).resolve().parents[1] / "Connector/dependencies/certifi/cacert.pem"
    ctx = ssl.create_default_context(cafile=str(ca) if ca.exists() else None)
    opener = urllib.request.build_opener(cs.NoRedirect(), urllib.request.HTTPSHandler(context=ctx))
    current_uri = uri
    redirect_hops = 0
    expected_rpc_id = cs._extract_expected_rpc_id(body) if hasattr(cs, "_extract_expected_rpc_id") else None
    idempotent = (
        False
        if strict_451
        else (cs._is_idempotent_http_request(uri, body=body, method=method) if hasattr(cs, "_is_idempotent_http_request") else retry_on_5xx)
    )
    attempts = 3 if (retry_on_5xx and idempotent) else 1
    attempt = 0
    while attempt < attempts:
        req = urllib.request.Request(current_uri, data=body, headers=headers or {}, method=method)
        try:
            with opener.open(req, timeout=20) as response:
                resp_hdrs = cs._pack_headers(response.headers)
                if hasattr(cs, "_read_http_response_bounded"):
                    raw = cs._read_http_response_bounded(response, resp_hdrs, expected_rpc_id=expected_rpc_id, max_bytes=_MAX_HTTP_BYTES)
                else:
                    raw = response.read(_MAX_HTTP_BYTES + 1)
                    if len(raw) > _MAX_HTTP_BYTES:
                        raise cs.Failure("size")
                return response.status, resp_hdrs, raw
        except cs.Failure as ferr:
            if (
                redirect_hops == 0
                and hasattr(cs, "_RedirectNotice")
                and isinstance(ferr, cs._RedirectNotice)
                and hasattr(cs, "_safe_same_origin_trailing_redirect")
            ):
                next_uri = cs._safe_same_origin_trailing_redirect(current_uri, ferr.code, ferr.location)
                if next_uri:
                    _validate_https_host(cs, next_uri, allowed_hosts)
                    current_uri = next_uri
                    redirect_hops += 1
                    continue
            raise
        except urllib.error.HTTPError as e:
            err_hdrs = cs._pack_headers(getattr(e, "headers", None))
            if strict_451 and e.code == 451:
                raise cs.Failure("rate") from None
            if e.code == 429:
                if not strict_451 and idempotent and attempt < attempts - 1 and hasattr(cs, "_retry_after_delay"):
                    time.sleep(cs._retry_after_delay(err_hdrs, attempt))
                    attempt += 1
                    continue
                raise cs.Failure("rate") from None
            if retry_on_5xx and idempotent and e.code in (502, 503, 504) and attempt < attempts - 1:
                time.sleep(1 + attempt)
                attempt += 1
                continue
            raw = e.read(_MAX_HTTP_BYTES + 1) if hasattr(e, "read") else b""
            if len(raw) > _MAX_HTTP_BYTES:
                raise cs.Failure("size")
            return e.code, err_hdrs, raw
        except (TimeoutError, urllib.error.URLError):
            if attempt >= attempts - 1:
                raise cs.Failure("network") from None
            attempt += 1


def _parse_int_code(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        return None


def _check_provider_error_frame(cs, frame, provider):
    if not isinstance(frame, dict):
        raise cs.Failure("format")
    status_int = _parse_int_code(frame.get("status"))
    code_int = _parse_int_code(frame.get("code"))
    msg = str(frame.get("message") or frame.get("msg") or frame.get("info") or "").lower()

    if provider == "tencent-maps":
        if status_int in _TENCENT_AUTH_CODES or code_int in _TENCENT_AUTH_CODES:
            raise cs.Failure("auth")
        if status_int in _TENCENT_RATE_CODES or code_int in _TENCENT_RATE_CODES:
            raise cs.Failure("rate")
    elif provider == "baidu-maps":
        if status_int in _BAIDU_AUTH_CODES or code_int in _BAIDU_AUTH_CODES:
            raise cs.Failure("auth")
        if status_int in _BAIDU_RATE_CODES or code_int in _BAIDU_RATE_CODES:
            raise cs.Failure("rate")
    elif provider == "fliggy":
        if status_int == 451 or code_int == 451 or "legal reasons" in msg:
            raise cs.Failure("rate")

    if "result" not in frame or isinstance(frame.get("result"), bool):
        if code_int in (401, 403) or "鉴权失败" in msg or "令牌无效" in msg or "unauthorized" in msg or "invalid ak" in msg:
            raise cs.Failure("auth")
        if code_int == 429 or "quota" in msg or "配额" in msg or "rate limit" in msg:
            raise cs.Failure("rate")

    if frame.get("error"):
        err = frame["error"]
        ecode = _parse_int_code(err.get("code") if isinstance(err, dict) else None)
        emsg = str(err.get("message", "") if isinstance(err, dict) else err).lower()
        if provider == "tencent-maps":
            if ecode in _TENCENT_AUTH_CODES:
                raise cs.Failure("auth")
            if ecode in _TENCENT_RATE_CODES:
                raise cs.Failure("rate")
        if provider == "baidu-maps":
            if ecode in _BAIDU_AUTH_CODES:
                raise cs.Failure("auth")
            if ecode in _BAIDU_RATE_CODES:
                raise cs.Failure("rate")
        if provider == "fliggy" and (ecode == 451 or "451" in emsg):
            raise cs.Failure("rate")
        if (
            ecode in (-32001, -32002, 401, 403)
            or "unauth" in emsg
            or "invalid token" in emsg
            or "invalid key" in emsg
            or "invalid ak" in emsg
            or "forbidden" in emsg
            or "鉴权失败" in emsg
            or "令牌无效" in emsg
            or ("无效" in emsg and any(k in emsg for k in ("key", "ak", "token", "凭据", "鉴权")))
        ):
            raise cs.Failure("auth")
        if ecode in (429, 451) or "rate" in emsg or "quota" in emsg or "配额" in emsg:
            raise cs.Failure("rate")
        raise cs.Failure("api")


def _remote_mcp_rpc(
    cs,
    endpoint,
    headers,
    method,
    *,
    allowed_hosts,
    provider,
    params=None,
    session_id=None,
    transport_raw=None,
    disable_sampling=True,
    request_id=1,
    strict_451=False,
    retry_on_5xx=True,
    protocol_version=None,
):
    _validate_https_host(cs, endpoint, allowed_hosts)
    is_notification = method.startswith("notifications/")
    req_id = None if is_notification else request_id
    payload = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        payload["id"] = req_id
    if params is not None and not (is_notification and params == {}):
        payload["params"] = params
    if disable_sampling and method == "initialize":
        p_dict = dict(payload.get("params") or {})
        caps = dict(p_dict.get("capabilities") or {})
        caps.pop("sampling", None)
        p_dict["capabilities"] = caps
        payload["params"] = p_dict

    req_headers = dict(headers or {})
    req_headers["Accept"] = "application/json, text/event-stream"
    req_headers["Content-Type"] = "application/json"
    if method != "initialize":
        req_headers["MCP-Protocol-Version"] = str(protocol_version or cs.MCP_PROTOCOL_VERSION)
    if session_id:
        req_headers["Mcp-Session-Id"] = session_id

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    current_ep = endpoint
    if transport_raw is not None:
        status, resp_headers, raw = transport_raw(current_ep, req_headers, body)
        if status in (301, 307, 308) and hasattr(cs, "_safe_same_origin_trailing_redirect"):
            next_ep = cs._safe_same_origin_trailing_redirect(current_ep, status, cs._header(resp_headers, "Location"))
            if next_ep:
                _validate_https_host(cs, next_ep, allowed_hosts)
                current_ep = next_ep
                status, resp_headers, raw = transport_raw(current_ep, req_headers, body)
    else:
        status, resp_headers, raw = _fetch_https_raw(
            cs,
            current_ep,
            req_headers,
            body=body,
            allowed_hosts=allowed_hosts,
            retry_on_5xx=retry_on_5xx,
            strict_451=strict_451,
        )

    if len(raw or b"") > _MAX_HTTP_BYTES:
        raise cs.Failure("size")
    new_session = cs._header(resp_headers, "Mcp-Session-Id") or session_id

    if is_notification and status in (202, 204, 400, 404, 405, 501):
        return None, new_session
    if strict_451 and status == 451:
        raise cs.Failure("rate")
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status == 404 and session_id and method != "initialize" and not is_notification:
        if hasattr(cs, "_MCPSessionExpired"):
            raise cs._MCPSessionExpired()
        raise cs.Failure("api")
    if status == 400 and method == "initialize":
        if hasattr(cs, "_MCPVersionError"):
            raise cs._MCPVersionError()
        raise cs.Failure("api")
    if status >= 400:
        raise cs.Failure("api")

    raw = cs._maybe_gunzip(raw, resp_headers)
    if is_notification and (not raw or not raw.strip()):
        return None, new_session

    ctype = cs._header(resp_headers, "Content-Type").lower()
    if "text/event-stream" in ctype:
        frame = cs._parse_sse_jsonrpc(raw, req_id=req_id)
    else:
        if not raw or not raw.strip():
            if is_notification:
                return None, new_session
            raise cs.Failure("empty")
        try:
            frame = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            if b"data:" in raw:
                frame = cs._parse_sse_jsonrpc(raw, req_id=req_id)
            else:
                raise cs.Failure("format") from None

    _check_provider_error_frame(cs, frame, provider)
    if "result" not in frame:
        raise cs.Failure("format")
    return frame.get("result"), new_session


def _remote_mcp_handshake(
    cs,
    provider,
    endpoint,
    headers,
    *,
    allowed_hosts,
    transport_raw=None,
    strict_451=False,
    retry_on_5xx=True,
    secrets_to_hide=(),
):
    negotiated_ver = cs.MCP_PROTOCOL_VERSION
    session_id = None
    last_err = None
    versions = (cs.MCP_PROTOCOL_VERSION,) if strict_451 else ("2025-06-18", "2025-03-26", "2024-11-05")
    for ver in versions:
        init_params = {
            "protocolVersion": ver,
            "capabilities": {},
            "clientInfo": {"name": "Oddot", "version": "1.0.0"},
        }
        try:
            init_res, session_id = _remote_mcp_rpc(
                cs,
                endpoint,
                headers,
                "initialize",
                allowed_hosts=allowed_hosts,
                provider=provider,
                params=init_params,
                session_id=None,
                transport_raw=transport_raw,
                disable_sampling=True,
                request_id=1,
                strict_451=strict_451,
                retry_on_5xx=retry_on_5xx,
            )
            if isinstance(init_res, dict) and str(init_res.get("protocolVersion") or "").strip():
                negotiated_ver = str(init_res["protocolVersion"]).strip()
            else:
                negotiated_ver = ver
            break
        except cs.Failure as err:
            if hasattr(cs, "_MCPVersionError") and isinstance(err, cs._MCPVersionError):
                last_err = err
                continue
            raise
    else:
        raise last_err or cs.Failure("api")

    _, session_id = _remote_mcp_rpc(
        cs,
        endpoint,
        headers,
        "notifications/initialized",
        allowed_hosts=allowed_hosts,
        provider=provider,
        params=None,
        session_id=session_id,
        transport_raw=transport_raw,
        strict_451=strict_451,
        retry_on_5xx=retry_on_5xx,
        protocol_version=negotiated_ver,
    )

    tools = []
    cursor = None
    recovered = False
    page_idx = 0
    while page_idx < 5:
        params = {"cursor": cursor} if cursor else {}
        try:
            res, session_id = _remote_mcp_rpc(
                cs,
                endpoint,
                headers,
                "tools/list",
                allowed_hosts=allowed_hosts,
                provider=provider,
                params=params,
                session_id=session_id,
                transport_raw=transport_raw,
                request_id=2 + page_idx,
                strict_451=strict_451,
                retry_on_5xx=retry_on_5xx,
                protocol_version=negotiated_ver,
            )
        except cs.Failure as err:
            if not strict_451 and not recovered and hasattr(cs, "_MCPSessionExpired") and isinstance(err, cs._MCPSessionExpired):
                recovered = True
                _, session_id = _remote_mcp_rpc(
                    cs,
                    endpoint,
                    headers,
                    "initialize",
                    allowed_hosts=allowed_hosts,
                    provider=provider,
                    params={
                        "protocolVersion": negotiated_ver,
                        "capabilities": {},
                        "clientInfo": {"name": "Oddot", "version": "1.0.0"},
                    },
                    session_id=None,
                    transport_raw=transport_raw,
                    disable_sampling=True,
                    request_id=1,
                    strict_451=strict_451,
                    retry_on_5xx=retry_on_5xx,
                )
                _, session_id = _remote_mcp_rpc(
                    cs,
                    endpoint,
                    headers,
                    "notifications/initialized",
                    allowed_hosts=allowed_hosts,
                    provider=provider,
                    params=None,
                    session_id=session_id,
                    transport_raw=transport_raw,
                    strict_451=strict_451,
                    retry_on_5xx=retry_on_5xx,
                    protocol_version=negotiated_ver,
                )
                continue
            raise
        if not isinstance(res, dict):
            raise cs.Failure("format")
        page_tools = res.get("tools")
        if not isinstance(page_tools, list):
            raise cs.Failure("format")
        tools.extend(page_tools)
        cursor = res.get("nextCursor")
        page_idx += 1
        if not cursor:
            break

    mcp_tools = []
    seen = set()
    for t in tools:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        desc = _scrub_secret(str(t.get("description") or "").strip()[:4000], *secrets_to_hide)
        raw_schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        schema = _scrub_json_value(raw_schema, *secrets_to_hide)
        schema_json, digest = cs._mcp_tool_digest(name, desc, schema)
        risk = _classify_tool_risk(t)
        mcp_tools.append((name, desc, schema_json, digest, risk))
    return tools, mcp_tools, session_id


def _http_get_json_strict(
    cs,
    uri,
    headers,
    *,
    allowed_hosts,
    transport_raw=None,
    strict_451=False,
    retry_on_5xx=True,
    allow_empty_as_error=True,
):
    _validate_https_host(cs, uri, allowed_hosts)
    req_headers = {"Accept": "application/json", **(headers or {})}
    if transport_raw is not None:
        status, resp_headers, raw = transport_raw(uri, req_headers, None)
    else:
        status, resp_headers, raw = _fetch_https_raw(
            cs,
            uri,
            req_headers,
            body=None,
            method="GET",
            allowed_hosts=allowed_hosts,
            retry_on_5xx=retry_on_5xx,
            strict_451=strict_451,
        )
    if len(raw or b"") > _MAX_HTTP_BYTES:
        raise cs.Failure("size")
    if strict_451 and status == 451:
        raise cs.Failure("rate")
    if status in (401, 403):
        raise cs.Failure("auth")
    if status == 429:
        raise cs.Failure("rate")
    if status >= 400:
        raise cs.Failure("api")
    raw = cs._maybe_gunzip(raw, resp_headers)
    if not raw or not raw.strip():
        if allow_empty_as_error:
            raise cs.Failure("empty")
        return {}
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except ValueError:
        raise cs.Failure("format") from None
    if not isinstance(data, dict):
        raise cs.Failure("format")
    return data


def _read_local_text_strict(cs, path_obj, *, max_bytes=_MAX_LOCAL_BYTES):
    p = Path(path_obj)
    if p.is_symlink():
        raise cs.Failure("size")
    if not p.exists() or not p.is_file():
        raise cs.Failure("scope")
    if p.stat().st_size > max_bytes:
        raise cs.Failure("size")
    raw = p.read_bytes()
    if len(raw) > max_bytes:
        raise cs.Failure("size")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc), len(raw)
        except UnicodeDecodeError:
            continue
    raise cs.Failure("format")


def _collect_local_json_files(cs, scope_path, default_subdir):
    raw_scope = str(scope_path or "").strip()
    target = Path(raw_scope).expanduser() if raw_scope else _default_imports_dir(default_subdir)
    if target.is_symlink():
        raise cs.Failure("size")
    if not target.exists():
        raise cs.Failure("scope")
    if target.is_file():
        if target.suffix.lower() not in (".json", ".jsonl", ".ndjson"):
            raise cs.Failure("format")
        if target.stat().st_size > _MAX_LOCAL_BYTES:
            raise cs.Failure("size")
        return [target]
    if target.is_dir():
        files = []
        total_bytes = 0
        for child in sorted(target.iterdir(), key=lambda x: x.name):
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                raise cs.Failure("size")
            if child.is_file() and child.suffix.lower() in (".json", ".jsonl", ".ndjson"):
                if len(files) >= _MAX_DIR_FILES:
                    raise cs.Failure("size")
                fsize = child.stat().st_size
                total_bytes += fsize
                if fsize > _MAX_LOCAL_BYTES or total_bytes > _MAX_LOCAL_BYTES:
                    raise cs.Failure("size")
                files.append(child)
        if not files:
            raise cs.Failure("empty")
        return files
    raise cs.Failure("scope")


def _parse_json_or_jsonl_objects(cs, file_path, *, max_bytes=_MAX_LOCAL_BYTES):
    text, nbytes = _read_local_text_strict(cs, file_path, max_bytes=max_bytes)
    if not text.strip():
        raise cs.Failure("empty")
    if file_path.suffix.lower() in (".jsonl", ".ndjson"):
        objs = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except ValueError:
                raise cs.Failure("format") from None
            if not isinstance(obj, dict):
                raise cs.Failure("format")
            objs.append(obj)
        if not objs:
            raise cs.Failure("empty")
        return objs, nbytes
    try:
        parsed = json.loads(text)
    except ValueError:
        raise cs.Failure("format") from None
    if isinstance(parsed, dict):
        return [parsed], nbytes
    if isinstance(parsed, list):
        dicts = [x for x in parsed if isinstance(x, dict)]
        if not dicts:
            raise cs.Failure("empty")
        return dicts, nbytes
    raise cs.Failure("format")


def _stable_id(*parts):
    joined = "|".join(str(p or "").strip().lower() for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _extract_mcp_text(result):
    if not isinstance(result, dict):
        return ""
    content = result.get("content")
    parts = []
    if isinstance(content, list):
        for blk in content:
            if isinstance(blk, dict) and blk.get("type") == "text" and isinstance(blk.get("text"), str):
                parts.append(blk["text"].strip())
    elif isinstance(result.get("text"), str):
        parts.append(result["text"].strip())
    return "\n".join(p for p in parts if p).strip()


# ---------------------------------------------------------------------------
# 1. Baidu Maps (百度地图 Official Remote MCP + Place v2 REST)
# ---------------------------------------------------------------------------


def _looks_like_baidu_server_ak(bare_token):
    return bool(_BAIDU_SERVER_AK_RE.fullmatch(bare_token)) and not bare_token.startswith("eyJ")


def _baidu_resolve_mcp_endpoint(cs, token, scope=""):
    bare, has_bearer = _clean_token(cs, token)
    sc_low = str(scope or "").strip().lower()
    if sc_low.startswith("ak"):
        use_ak = True
    elif sc_low.startswith(("bearer", "token")) or has_bearer:
        use_ak = False
    else:
        use_ak = _looks_like_baidu_server_ak(bare)

    if use_ak:
        endpoint = "https://mcp.map.baidu.com/mcp?" + url.urlencode({"ak": bare})
        return endpoint, {}, "ak", bare
    return "https://mcp.map.baidu.com/mcp", {"Authorization": "Bearer " + bare}, "bearer", bare


def baidu_maps_sync(cs, token, scope="", *, transport_raw=None):
    """Connect to official Baidu Maps Remote Streamable HTTP MCP and catalog its tools."""
    endpoint, headers, auth_mode, bare = _baidu_resolve_mcp_endpoint(cs, token, scope)
    _, mcp_tools, _ = _remote_mcp_handshake(
        cs,
        "baidu-maps",
        endpoint,
        headers,
        allowed_hosts=_BAIDU_HOSTS,
        transport_raw=transport_raw,
        secrets_to_hide=(bare,),
    )

    now_iso = _now_iso()
    redacted_ep = _redact_url(endpoint)
    auth_desc = (
        "开发者服务端 AK（Query 参数已脱敏）"
        if auth_mode == "ak"
        else "Map Agent Plan Token（Authorization Bearer）"
    )
    lines = [
        f"服务：百度地图 ({redacted_ep})",
        f"鉴权模式：{auth_desc}",
        f"协议：Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
        f"已发现官方工具：{len(mcp_tools)} 个",
        "隐私边界：仅按单次提问实时检索地点与路线，绝不从单次查询推断家庭或常驻地址。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    body = _scrub_secret("\n".join(lines), bare)
    rows = [
        cs.entry(
            "baidu-maps:catalog",
            now_iso,
            f"百度地图 · 已连接（{len(mcp_tools)} 个官方工具）",
            body,
        )
    ]
    return rows, mcp_tools


def baidu_maps_query(cs, token, query, city="", *, transport_raw=None):
    """Read-only Baidu Maps Place v2 REST fallback/action query."""
    bare, _ = _clean_token(cs, token)
    q = str(query or "").strip()
    if not q:
        raise cs.Failure("format")
    region = str(city or "").strip() or "全国"
    params = {
        "query": q,
        "region": region,
        "output": "json",
        "page_size": "10",
        "ak": bare,
    }
    uri = "https://api.map.baidu.com/place/v2/search?" + url.urlencode(params)
    data = _http_get_json_strict(
        cs,
        uri,
        {},
        allowed_hosts=_BAIDU_HOSTS,
        transport_raw=transport_raw,
    )

    status_int = _parse_int_code(data.get("status"))
    if status_int is None:
        raise cs.Failure("format")
    if status_int in _BAIDU_AUTH_CODES:
        raise cs.Failure("auth")
    if status_int in _BAIDU_RATE_CODES:
        raise cs.Failure("rate")
    if status_int != 0:
        raise cs.Failure("api")

    raw_results = data.get("results")
    if raw_results is None:
        raw_results = []
    if not isinstance(raw_results, list):
        raise cs.Failure("format")

    items = []
    for row in raw_results[:20]:
        if not isinstance(row, dict):
            continue
        loc = row.get("location") if isinstance(row.get("location"), dict) else {}
        detail_url = str(row.get("detail_url") or "").strip()
        if detail_url and not detail_url.startswith("https://"):
            detail_url = ""
        elif detail_url:
            detail_url = _scrub_secret(detail_url, bare)
        items.append(
            {
                "uid": str(row.get("uid") or "").strip(),
                "name": _scrub_secret(str(row.get("name") or "").strip(), bare),
                "address": _scrub_secret(str(row.get("address") or "").strip(), bare),
                "province": str(row.get("province") or "").strip(),
                "city": str(row.get("city") or "").strip(),
                "area": str(row.get("area") or "").strip(),
                "location": {
                    "lat": loc.get("lat"),
                    "lng": loc.get("lng"),
                }
                if loc
                else None,
                "detail_url": detail_url,
            }
        )

    return {
        "ok": True,
        "provider": "baidu-maps",
        "endpoint": "https://api.map.baidu.com/place/v2/search",
        "query": q,
        "city": region,
        "count": len(items),
        "empty": len(items) == 0,
        "items": items,
        "privacy_note": "单次地点检索结果，不推断家庭住址或个人常驻位置。",
    }


# ---------------------------------------------------------------------------
# 2. Tencent Maps (腾讯地图 Official Location Services MCP + WebService API)
# ---------------------------------------------------------------------------


def _tencent_resolve_mcp_endpoint(cs, token, scope=""):
    bare, has_bearer = _clean_token(cs, token)
    sc_low = str(scope or "").strip().lower()
    if has_bearer or sc_low.startswith("bearer"):
        return "https://mcp.map.qq.com/mcp?format=0", {"Authorization": "Bearer " + bare}, "bearer", bare
    endpoint = "https://mcp.map.qq.com/mcp?" + url.urlencode({"key": bare, "format": "0"})
    return endpoint, {}, "key", bare


def tencent_maps_sync(cs, token, scope="", *, transport_raw=None):
    """Connect to official Tencent Location Services Remote MCP and catalog its tools."""
    endpoint, headers, auth_mode, bare = _tencent_resolve_mcp_endpoint(cs, token, scope)
    _, mcp_tools, _ = _remote_mcp_handshake(
        cs,
        "tencent-maps",
        endpoint,
        headers,
        allowed_hosts=_TENCENT_HOSTS,
        transport_raw=transport_raw,
        secrets_to_hide=(bare,),
    )
    if not mcp_tools:
        raise cs.Failure("empty")

    now_iso = _now_iso()
    redacted_ep = _redact_url(endpoint)
    auth_desc = (
        "Authorization Bearer"
        if auth_mode == "bearer"
        else "腾讯位置服务 Key（Query 参数已脱敏）"
    )
    lines = [
        f"服务：腾讯地图 ({redacted_ep})",
        f"鉴权模式：{auth_desc}",
        f"协议：Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
        f"已发现官方工具：{len(mcp_tools)} 个",
        "隐私边界：仅按单次提问检索地点与编码，不推断家庭地址或个人行程轨迹。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    body = _scrub_secret("\n".join(lines), bare)
    rows = [
        cs.entry(
            "tencent-maps:catalog",
            now_iso,
            f"腾讯地图 · 已连接（{len(mcp_tools)} 个官方工具）",
            body,
        )
    ]
    return rows, mcp_tools


def tencent_maps_query(cs, token, query, city="", *, transport_raw=None):
    """Read-only Tencent WebService Place Search (/ws/place/v1/search) or Geocoder (/ws/geocoder/v1/).

    Cleanly separates:
      - Auth failure (status 110 / 111 / 120 / 311) -> Failure("auth")
      - Quota exceeded (status 121) -> Failure("rate")
      - Empty/missing service payload -> Failure("empty")
      - Valid zero-hit search (status 0 with data=[] or status 347) -> ok=True, match_status="no_match"
    """
    bare, _ = _clean_token(cs, token)
    q = str(query or "").strip()
    if not q:
        raise cs.Failure("format")
    city_clean = str(city or "").strip()

    is_geocoder = False
    coord_match = _COORD_RE.match(q)
    if coord_match:
        is_geocoder = True
        lat, lng = coord_match.group(1), coord_match.group(2)
        params = {"location": f"{lat},{lng}", "key": bare}
        base_url = "https://apis.map.qq.com/ws/geocoder/v1/"
    elif q.lower().startswith(("geocode:", "address:", "addr:")) or city_clean.lower() == "geocode":
        is_geocoder = True
        addr = re.sub(r"^(?:geocode|address|addr)\s*:\s*", "", q, flags=re.IGNORECASE).strip()
        if not addr:
            raise cs.Failure("format")
        params = {"address": addr, "key": bare}
        if city_clean and city_clean.lower() != "geocode":
            params["region"] = city_clean
        base_url = "https://apis.map.qq.com/ws/geocoder/v1/"
    else:
        region_name = city_clean or "全国"
        params = {
            "keyword": q,
            "boundary": f"region({region_name},0)",
            "page_size": "10",
            "key": bare,
        }
        base_url = "https://apis.map.qq.com/ws/place/v1/search"

    uri = base_url + "?" + url.urlencode(params)
    data = _http_get_json_strict(
        cs,
        uri,
        {},
        allowed_hosts=_TENCENT_HOSTS,
        transport_raw=transport_raw,
        allow_empty_as_error=True,
    )
    if not data or "status" not in data:
        raise cs.Failure("empty")

    status_int = _parse_int_code(data.get("status"))
    if status_int is None:
        raise cs.Failure("format")
    if status_int in _TENCENT_AUTH_CODES:
        raise cs.Failure("auth")
    if status_int in _TENCENT_RATE_CODES:
        raise cs.Failure("rate")
    if status_int in _TENCENT_NO_MATCH_CODES:
        return {
            "ok": True,
            "provider": "tencent-maps",
            "endpoint": base_url,
            "mode": "geocoder" if is_geocoder else "place_search",
            "query": q,
            "city": city_clean,
            "match_status": "no_match",
            "no_match": True,
            "empty": False,
            "count": 0,
            "items": [],
            "privacy_note": "单次地点检索结果，不推断家庭地址或个人行程轨迹。",
        }
    if status_int != 0:
        raise cs.Failure("api")

    if is_geocoder:
        res = data.get("result")
        if not isinstance(res, dict) or not res:
            raise cs.Failure("empty")
        loc = res.get("location") if isinstance(res.get("location"), dict) else {}
        comp = res.get("address_components") if isinstance(res.get("address_components"), dict) else {}
        title = str(res.get("title") or res.get("address") or "").strip()
        address = str(res.get("address") or title).strip()
        if not title and not loc:
            raise cs.Failure("empty")
        item = {
            "title": _scrub_secret(title, bare),
            "address": _scrub_secret(address, bare),
            "province": str(comp.get("province") or "").strip(),
            "city": str(comp.get("city") or "").strip(),
            "district": str(comp.get("district") or "").strip(),
            "location": {"lat": loc.get("lat"), "lng": loc.get("lng")} if loc else None,
            "reliability": res.get("reliability"),
        }
        return {
            "ok": True,
            "provider": "tencent-maps",
            "endpoint": base_url,
            "mode": "geocoder",
            "query": q,
            "city": city_clean,
            "match_status": "matched",
            "no_match": False,
            "empty": False,
            "count": 1,
            "items": [item],
            "privacy_note": "单次地理编码结果，不推断家庭地址或个人行程轨迹。",
        }

    # Place search
    if "data" not in data or data.get("data") is None:
        raise cs.Failure("empty")
    raw_items = data.get("data")
    if not isinstance(raw_items, list):
        raise cs.Failure("format")

    items = []
    for row in raw_items[:20]:
        if not isinstance(row, dict):
            continue
        loc = row.get("location") if isinstance(row.get("location"), dict) else {}
        ad_info = row.get("ad_info") if isinstance(row.get("ad_info"), dict) else {}
        items.append(
            {
                "id": str(row.get("id") or "").strip(),
                "title": _scrub_secret(str(row.get("title") or row.get("name") or "").strip(), bare),
                "address": _scrub_secret(str(row.get("address") or "").strip(), bare),
                "category": str(row.get("category") or "").strip(),
                "province": str(ad_info.get("province") or "").strip(),
                "city": str(ad_info.get("city") or "").strip(),
                "district": str(ad_info.get("district") or "").strip(),
                "location": {"lat": loc.get("lat"), "lng": loc.get("lng")} if loc else None,
            }
        )

    is_no_match = len(items) == 0
    return {
        "ok": True,
        "provider": "tencent-maps",
        "endpoint": base_url,
        "mode": "place_search",
        "query": q,
        "city": city_clean or "全国",
        "match_status": "no_match" if is_no_match else "matched",
        "no_match": is_no_match,
        "empty": False,
        "count": len(items),
        "items": items,
        "privacy_note": "单次地点检索结果，不推断家庭地址或个人行程轨迹。",
    }


# ---------------------------------------------------------------------------
# 3. Fliggy FlyAI (飞猪 CLI Local JSON/JSONL + Official Remote MCP w/ 451 Breaker)
# ---------------------------------------------------------------------------


def _safe_fliggy_jump_url(raw_url):
    s = str(raw_url or "").strip()
    if not s or any(ord(c) <= 32 for c in s):
        return ""
    p = url.urlsplit(s)
    host = (p.hostname or "").lower()
    if p.scheme != "https" or not host or p.username is not None or p.password is not None:
        return ""
    if any(host == suf or host.endswith("." + suf) for suf in _FLIGGY_JUMP_SUFFIXES):
        return s
    return ""


def _normalize_fliggy_price(raw_val):
    if raw_val is None or isinstance(raw_val, bool):
        return ""
    if isinstance(raw_val, (int, float)):
        return f"{raw_val:.2f}".rstrip("0").rstrip(".")
    s = str(raw_val).strip()
    return s


def _normalize_fliggy_item(raw_item, category_hint=""):
    if not isinstance(raw_item, dict):
        return None
    # Unwrap nested journeys[0].segments[0] when present in real Fliggy FlyAI flight responses
    first_seg = {}
    journeys = raw_item.get("journeys")
    if isinstance(journeys, list) and journeys and isinstance(journeys[0], dict):
        segs = journeys[0].get("segments")
        if isinstance(segs, list) and segs and isinstance(segs[0], dict):
            first_seg = segs[0]

    cat_raw = str(raw_item.get("category") or raw_item.get("type") or category_hint or "").strip().lower()
    if cat_raw in ("flight", "flights", "air", "机票"):
        cat = "flight"
    elif cat_raw in ("hotel", "hotels", "stay", "酒店"):
        cat = "hotel"
    elif cat_raw in ("attraction", "attractions", "scenic", "sight", "ticket", "景点", "门票"):
        cat = "attraction"
    else:
        if first_seg or any(k in raw_item for k in ("flight_no", "flightNo", "dep_airport", "airline", "journeys")):
            cat = "flight"
        elif any(k in raw_item for k in ("hotel_name", "hotelName", "check_in", "room_type")):
            cat = "hotel"
        elif any(k in raw_item for k in ("attraction_name", "scenic_name", "spot_name", "ticket_name")):
            cat = "attraction"
        else:
            cat = "travel"

    if cat == "flight":
        flight_no = str(
            raw_item.get("flight_no")
            or raw_item.get("flightNo")
            or first_seg.get("flightNo")
            or first_seg.get("flight_no")
            or ""
        ).strip()
        airline = str(
            raw_item.get("airline")
            or raw_item.get("carrier")
            or first_seg.get("airlineName")
            or first_seg.get("airline")
            or ""
        ).strip()
        dep = str(
            raw_item.get("dep_city")
            or raw_item.get("dep_airport")
            or raw_item.get("from")
            or first_seg.get("depCityName")
            or first_seg.get("depCity")
            or first_seg.get("depAirportName")
            or first_seg.get("depAirportCode")
            or ""
        ).strip()
        arr = str(
            raw_item.get("arr_city")
            or raw_item.get("arr_airport")
            or raw_item.get("to")
            or first_seg.get("arrCityName")
            or first_seg.get("arrCity")
            or first_seg.get("arrAirportName")
            or first_seg.get("arrAirportCode")
            or ""
        ).strip()
        route = f"{dep}→{arr}" if dep and arr else (dep or arr)
        title = str(raw_item.get("title") or raw_item.get("name") or " ".join(x for x in (flight_no, airline, route) if x)).strip()
    elif cat == "hotel":
        title = str(
            raw_item.get("hotel_name")
            or raw_item.get("hotelName")
            or raw_item.get("title")
            or raw_item.get("name")
            or ""
        ).strip()
        room = str(raw_item.get("room_type") or raw_item.get("room") or "").strip()
        if room and room not in title:
            title = f"{title} · {room}" if title else room
    else:
        title = str(
            raw_item.get("attraction_name")
            or raw_item.get("scenic_name")
            or raw_item.get("spot_name")
            or raw_item.get("title")
            or raw_item.get("name")
            or ""
        ).strip()

    if not title:
        return None

    date_val = str(
        raw_item.get("date")
        or raw_item.get("dep_date")
        or raw_item.get("depart_date")
        or first_seg.get("depTime")
        or first_seg.get("depDate")
        or raw_item.get("check_in")
        or raw_item.get("visit_date")
        or raw_item.get("travel_date")
        or ""
    ).strip()
    end_date = str(raw_item.get("check_out") or raw_item.get("return_date") or "").strip()
    if end_date and date_val and end_date != date_val:
        date_display = f"{date_val} ~ {end_date}"
    else:
        date_display = date_val

    raw_price_val = None
    for pk in ("price", "ticketPrice", "adultPrice", "min_price", "fare"):
        if raw_item.get(pk) is not None:
            raw_price_val = raw_item.get(pk)
            break
    price = _normalize_fliggy_price(raw_price_val)
    currency = str(raw_item.get("currency") or "CNY").strip().upper() or "CNY"
    cancel_terms = str(
        raw_item.get("cancellation_terms")
        or raw_item.get("cancel_policy")
        or raw_item.get("refund_policy")
        or raw_item.get("cancel_rule")
        or raw_item.get("退改规则")
        or ""
    ).strip()
    if not cancel_terms and raw_item.get("refundable") is not None:
        cancel_terms = "支持按规则退改" if raw_item.get("refundable") else "不可退改（以官方页面为准）"
    if not cancel_terms:
        cancel_terms = "以飞猪官方预订页实时退改规则为准"

    jump_url = ""
    for uk in ("jump_url", "booking_url", "official_url", "deep_link", "url", "link"):
        cand = _safe_fliggy_jump_url(raw_item.get(uk))
        if cand:
            jump_url = cand
            break

    city_val = str(raw_item.get("city") or raw_item.get("destination") or raw_item.get("dep_city") or "").strip()
    updated_at = str(raw_item.get("updated_at") or raw_item.get("queried_at") or raw_item.get("timestamp") or "").strip()
    ext_id = str(raw_item.get("id") or raw_item.get("item_id") or raw_item.get("flight_no") or "").strip()
    dedup_id = _stable_id(cat, ext_id or title, date_display, price, currency)

    return {
        "dedup_id": dedup_id,
        "category": cat,
        "title": title,
        "city": city_val,
        "date": date_display,
        "price": price,
        "currency": currency,
        "cancellation_terms": cancel_terms,
        "jump_url": jump_url,
        "updated_at": updated_at,
    }


def _extract_fliggy_items_from_obj(obj):
    items = []
    if not isinstance(obj, dict):
        return items
    parent_ts = str(obj.get("exported_at") or obj.get("queried_at") or obj.get("timestamp") or "").strip()

    bucket_map = (
        ("flights", "flight"),
        ("hotels", "hotel"),
        ("attractions", "attraction"),
        ("scenic", "attraction"),
        ("sights", "attraction"),
        ("tickets", "attraction"),
        ("items", ""),
        ("records", ""),
        ("results", ""),
        ("data", ""),
    )
    found_bucket = False
    for key, hint in bucket_map:
        val = obj.get(key)
        if isinstance(val, list):
            found_bucket = True
            for elem in val:
                norm = _normalize_fliggy_item(elem, category_hint=hint)
                if norm:
                    if not norm["updated_at"] and parent_ts:
                        norm["updated_at"] = parent_ts
                    items.append(norm)
        elif isinstance(val, dict) and key == "data":
            sub = _extract_fliggy_items_from_obj(val)
            if sub:
                found_bucket = True
                items.extend(sub)

    if not found_bucket:
        norm = _normalize_fliggy_item(obj)
        if norm:
            items.append(norm)
    return items


def _fliggy_sync_local(cs, scope_path):
    files = _collect_local_json_files(cs, scope_path, "fliggy")
    now_iso = _now_iso()
    dedup = {}
    remaining_bytes = _MAX_LOCAL_BYTES
    for fp in files:
        objs, nbytes = _parse_json_or_jsonl_objects(cs, fp, max_bytes=remaining_bytes)
        remaining_bytes -= nbytes
        if remaining_bytes < 0:
            raise cs.Failure("size")
        for obj in objs:
            for item in _extract_fliggy_items_from_obj(obj):
                dedup[item["dedup_id"]] = item

    if not dedup:
        raise cs.Failure("empty")

    cat_labels = {"flight": "机票", "hotel": "酒店", "attraction": "景点", "travel": "出行"}
    counts = {"flight": 0, "hotel": 0, "attraction": 0, "travel": 0}
    item_rows = []
    for item in dedup.values():
        cat = item["category"]
        counts[cat] = counts.get(cat, 0) + 1
        label = cat_labels.get(cat, "出行")
        stamp = cs._safe_stamp(item["updated_at"], now_iso)
        price_str = f"{item['currency']} {item['price']}" if item["price"] else "价格以官方页面为准"
        body_lines = [
            f"类别：飞猪 {label}",
            f"名称：{item['title']}",
            f"日期：{item['date'] or '待定'}",
            f"参考价：{price_str}",
            f"退改政策：{item['cancellation_terms']}",
        ]
        if item["city"]:
            body_lines.append(f"城市/区域：{item['city']}")
        if item["jump_url"]:
            body_lines.append(f"官方预订跳转：{item['jump_url']}")
        else:
            body_lines.append("官方预订跳转：请前往飞猪官方页面核价预订")
        body_lines.append("说明：仅做只读搜索与比价，预订请跳转飞猪官方页面完成。")
        item_rows.append(
            cs.entry(
                f"fliggy:{cat}:{item['dedup_id']}",
                stamp,
                f"飞猪{label} · {item['title']}",
                "\n".join(body_lines),
            )
        )

    summary_lines = [
        "服务：飞猪 FlyAI（本地官方 CLI 导出快照）",
        f"已导入文件：{len(files)} 个",
        f"去重后条目：{len(dedup)} 条（机票 {counts['flight']} · 酒店 {counts['hotel']} · 景点 {counts['attraction']}）",
        "模式：严格只读比价，所有预订均跳转飞猪官方页面，不代为下单或扣款。",
    ]
    summary_row = cs.entry(
        "fliggy:summary",
        now_iso,
        f"飞猪 FlyAI · 已导入 {len(dedup)} 条比价快照",
        "\n".join(summary_lines),
    )
    read_tool = cs._make_tool_row(
        "fliggy_search_readonly",
        "只读检索飞猪 FlyAI 机票、酒店与景点比价信息（不含下单能力）",
        {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "出行比价查询词"}},
            "required": ["query"],
        },
        risk="read",
    )
    return [summary_row] + item_rows, [read_tool]


def _looks_like_local_path(scope):
    s = str(scope or "").strip()
    if not s or s.lower().startswith(("http://", "https://")):
        return False
    p = Path(s).expanduser()
    if s.startswith(("/", "~", "./", "../")) or p.suffix.lower() in (".json", ".jsonl", ".ndjson"):
        return True
    try:
        return p.exists() or p.is_symlink()
    except OSError:
        return False


def fliggy_sync(cs, token, scope="", *, transport_raw=None):
    """Sync Fliggy FlyAI via local CLI JSON/JSONL snapshot OR official remote MCP (HTTP 451 fail-fast)."""
    sc = str(scope or "").strip()
    tok = str(token or "").strip()

    # Mode 1: Explicit local CLI JSON/JSONL file or folder, or tokenless default folder
    if "://" in sc and not sc.lower().startswith(("http://", "https://")):
        raise cs.Failure("destination")
    if _looks_like_local_path(sc) or (not tok and not sc):
        return _fliggy_sync_local(cs, sc)

    # Reject non-fliggy URL passed via scope
    if sc.lower().startswith(("http://", "https://")):
        _validate_https_host(cs, sc, _FLIGGY_HOSTS)
        endpoint = sc
    else:
        endpoint = "https://flyai.open.fliggy.com/mcp"

    # Mode 2: Official Remote MCP with STRICT HTTP 451 / 429 circuit-breaker (zero retry)
    bare, _ = _clean_token(cs, tok)
    headers = {"Authorization": "Bearer " + bare}
    _, mcp_tools, _ = _remote_mcp_handshake(
        cs,
        "fliggy",
        endpoint,
        headers,
        allowed_hosts=_FLIGGY_HOSTS,
        transport_raw=transport_raw,
        strict_451=True,
        retry_on_5xx=False,
        secrets_to_hide=(bare,),
    )

    now_iso = _now_iso()
    redacted_ep = _redact_url(endpoint)
    lines = [
        f"服务：飞猪 FlyAI ({redacted_ep})",
        f"协议：Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
        f"已发现官方工具：{len(mcp_tools)} 个",
        "合规与熔断：严格只读搜索与比价，预订请跳转飞猪官方页面；遇到 HTTP 451 / 429 立即熔断停止且不重试。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    rows = [
        cs.entry(
            "fliggy:catalog",
            now_iso,
            f"飞猪 FlyAI · 已连接（{len(mcp_tools)} 个官方工具）",
            _scrub_secret("\n".join(lines), bare),
        )
    ]
    return rows, mcp_tools


def fliggy_query(cs, token, query, *, transport_raw=None):
    """On-demand read-only Fliggy FlyAI MCP search with strict HTTP 451/429 fail-fast circuit breaker."""
    q = str(query or "").strip()
    if not q:
        raise cs.Failure("format")
    bare, _ = _clean_token(cs, token)
    endpoint = "https://flyai.open.fliggy.com/mcp"
    headers = {"Authorization": "Bearer " + bare}

    raw_tools, mcp_tools, session_id = _remote_mcp_handshake(
        cs,
        "fliggy",
        endpoint,
        headers,
        allowed_hosts=_FLIGGY_HOSTS,
        transport_raw=transport_raw,
        strict_451=True,
        retry_on_5xx=False,
        secrets_to_hide=(bare,),
    )

    # Strictly select an explicit read/search tool only; NEVER fall back to arbitrary tools.
    risk_by_name = {t[0]: t[4] for t in mcp_tools}
    chosen = None
    for t in raw_tools:
        if not isinstance(t, dict):
            continue
        tname = str(t.get("name") or "").strip()
        if not tname:
            continue
        if risk_by_name.get(tname) != "read" or _classify_tool_risk(t) != "read":
            continue
        norm_name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", tname)
        if _FLIGGY_STRICT_READ_NAME_RE.match(norm_name):
            chosen = t
            break
    if chosen is None:
        raise cs.Failure("api")

    tname = str(chosen["name"]).strip()
    schema = chosen.get("inputSchema") if isinstance(chosen.get("inputSchema"), dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    args = {}
    for qk in ("query", "keyword", "q", "text", "destination"):
        if qk in props:
            args[qk] = q
            break
    if not args:
        args = {"query": q}

    res, _ = _remote_mcp_rpc(
        cs,
        endpoint,
        headers,
        "tools/call",
        allowed_hosts=_FLIGGY_HOSTS,
        provider="fliggy",
        params={"name": tname, "arguments": args},
        session_id=session_id,
        transport_raw=transport_raw,
        request_id=20,
        strict_451=True,
        retry_on_5xx=False,
    )

    raw_text = _scrub_secret(_extract_mcp_text(res), bare)
    items = []
    if raw_text:
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                items = _extract_fliggy_items_from_obj(parsed)
            elif isinstance(parsed, list):
                for elem in parsed:
                    norm = _normalize_fliggy_item(elem)
                    if norm:
                        items.append(norm)
        except ValueError:
            pass
    elif isinstance(res, dict):
        items = _extract_fliggy_items_from_obj(res)

    return {
        "ok": True,
        "provider": "fliggy",
        "read_only": True,
        "tool": tname,
        "query": q,
        "count": len(items),
        "items": items[:20],
        "text": raw_text[:8000],
        "notice": "严格只读比价结果；如需预订请点击官方跳转链接前往飞猪页面完成。",
    }


# ---------------------------------------------------------------------------
# 4. Flight Master DAST (航班管家 Remote Bearer MCP, Local Proxy, Local JSON)
# ---------------------------------------------------------------------------


def _normalize_flight_master_record(cs, raw_item, fallback_iso):
    if not isinstance(raw_item, dict):
        return None
    flight_no = str(
        raw_item.get("flight_no")
        or raw_item.get("flightNo")
        or raw_item.get("flight_number")
        or raw_item.get("number")
        or ""
    ).strip().upper()
    dep = str(raw_item.get("dep_airport") or raw_item.get("departure") or raw_item.get("from") or "").strip()
    arr = str(raw_item.get("arr_airport") or raw_item.get("arrival") or raw_item.get("to") or "").strip()
    if not flight_no and not (dep and arr):
        return None

    flight_date = str(raw_item.get("flight_date") or raw_item.get("date") or "").strip()
    airline = str(raw_item.get("airline") or raw_item.get("carrier") or "").strip()
    status = str(raw_item.get("status") or raw_item.get("flight_status") or "待更新").strip()
    sched_dep = str(raw_item.get("scheduled_dep") or raw_item.get("std") or "").strip()
    est_dep = str(raw_item.get("estimated_dep") or raw_item.get("etd") or "").strip()
    sched_arr = str(raw_item.get("scheduled_arr") or raw_item.get("sta") or "").strip()
    est_arr = str(raw_item.get("estimated_arr") or raw_item.get("eta") or "").strip()
    gate = str(raw_item.get("gate") or raw_item.get("boarding_gate") or "").strip()
    terminal = str(raw_item.get("terminal") or "").strip()
    weather = str(raw_item.get("airport_weather") or raw_item.get("weather") or "").strip()

    observed_raw = (
        raw_item.get("observed_at")
        or raw_item.get("prediction_time")
        or raw_item.get("updated_at")
        or raw_item.get("query_time")
        or raw_item.get("timestamp")
    )
    observed_at = cs._safe_stamp(observed_raw, fallback_iso)

    src_raw = str(raw_item.get("data_source") or raw_item.get("source") or "").strip()
    if not src_raw:
        data_source = "航班管家 DAST (dast.133.cn)"
    elif "航班管家" in src_raw or "dast" in src_raw.lower():
        data_source = src_raw
    else:
        data_source = f"{src_raw} · 航班管家 DAST (dast.133.cn)"

    # Delay prediction block (always tagged with observed_at and data_source!)
    delay_pred_obj = raw_item.get("delay_prediction") if isinstance(raw_item.get("delay_prediction"), dict) else {}
    delay_prob = raw_item.get("delay_probability", delay_pred_obj.get("probability"))
    delay_mins = raw_item.get("delay_minutes", raw_item.get("predicted_delay_minutes", delay_pred_obj.get("minutes")))
    delay_reason = str(raw_item.get("delay_reason") or delay_pred_obj.get("reason") or "").strip()
    on_time_rate = raw_item.get("on_time_rate", delay_pred_obj.get("on_time_rate"))
    pred_ts = cs._safe_stamp(delay_pred_obj.get("timestamp") or delay_pred_obj.get("observed_at"), observed_at)
    pred_source = str(delay_pred_obj.get("data_source") or data_source).strip()

    has_delay_pred = any(x is not None and x != "" for x in (delay_prob, delay_mins, delay_reason, on_time_rate))
    dedup_id = _stable_id(flight_no, flight_date, dep, arr)

    return {
        "dedup_id": dedup_id,
        "flight_no": flight_no or f"{dep}-{arr}",
        "airline": airline,
        "flight_date": flight_date,
        "dep": dep,
        "arr": arr,
        "status": status,
        "sched_dep": sched_dep,
        "est_dep": est_dep,
        "sched_arr": sched_arr,
        "est_arr": est_arr,
        "gate": gate,
        "terminal": terminal,
        "weather": weather,
        "observed_at": observed_at,
        "data_source": data_source,
        "has_delay_pred": has_delay_pred,
        "delay_prob": delay_prob,
        "delay_mins": delay_mins,
        "delay_reason": delay_reason,
        "on_time_rate": on_time_rate,
        "pred_ts": pred_ts,
        "pred_source": pred_source,
    }


def _flight_master_sync_local_json(cs, scope_path):
    files = _collect_local_json_files(cs, scope_path, "flight-master")
    now_iso = _now_iso()
    dedup = {}
    remaining_bytes = _MAX_LOCAL_BYTES
    for fp in files:
        objs, nbytes = _parse_json_or_jsonl_objects(cs, fp, max_bytes=remaining_bytes)
        remaining_bytes -= nbytes
        if remaining_bytes < 0:
            raise cs.Failure("size")
        for obj in objs:
            parent_ts = cs._safe_stamp(obj.get("exported_at") or obj.get("queried_at") or obj.get("observed_at"), now_iso)
            rows_list = None
            for k in ("flights", "records", "items", "data", "results"):
                if isinstance(obj.get(k), list):
                    rows_list = obj[k]
                    break
            if rows_list is not None:
                for item in rows_list:
                    rec = _normalize_flight_master_record(cs, item, parent_ts)
                    if rec:
                        dedup[rec["dedup_id"]] = rec
            else:
                rec = _normalize_flight_master_record(cs, obj, parent_ts)
                if rec:
                    dedup[rec["dedup_id"]] = rec

    if not dedup:
        raise cs.Failure("empty")

    entry_rows = []
    delay_count = 0
    for rec in dedup.values():
        route = f"{rec['dep']}→{rec['arr']}" if rec["dep"] and rec["arr"] else (rec["dep"] or rec["arr"])
        title_parts = [p for p in (rec["flight_no"], route, rec["status"]) if p]
        lines = [
            f"航班：{rec['flight_no']}" + (f" ({rec['airline']})" if rec["airline"] else ""),
            f"航线：{route or '未提供'}" + (f" · 日期：{rec['flight_date']}" if rec["flight_date"] else ""),
            f"状态：{rec['status']}",
        ]
        if rec["sched_dep"] or rec["est_dep"]:
            lines.append(f"起飞：计划 {rec['sched_dep'] or '-'} / 预计 {rec['est_dep'] or '-'}")
        if rec["sched_arr"] or rec["est_arr"]:
            lines.append(f"到达：计划 {rec['sched_arr'] or '-'} / 预计 {rec['est_arr'] or '-'}")
        if rec["terminal"] or rec["gate"]:
            lines.append(f"航站楼与登机口：{rec['terminal'] or '-'} / {rec['gate'] or '-'}")
        if rec["weather"]:
            lines.append(f"机场气象：{rec['weather']}")
        if rec["has_delay_pred"]:
            delay_count += 1
            pred_parts = []
            if rec["delay_prob"] is not None and rec["delay_prob"] != "":
                pred_parts.append(f"延误概率 {rec['delay_prob']}")
            if rec["delay_mins"] is not None and rec["delay_mins"] != "":
                pred_parts.append(f"预计延误 {rec['delay_mins']} 分钟")
            if rec["on_time_rate"] is not None and rec["on_time_rate"] != "":
                pred_parts.append(f"历史准点率 {rec['on_time_rate']}")
            if rec["delay_reason"]:
                pred_parts.append(f"原因：{rec['delay_reason']}")
            lines.append(f"延误预测：{'；'.join(pred_parts)}")
            lines.append(f"预测时间戳：{rec['pred_ts']}")
            lines.append(f"预测数据来源：{rec['pred_source']}")
        lines.append(f"观测时间戳：{rec['observed_at']}")
        lines.append(f"数据来源：{rec['data_source']}")
        lines.append("模式：严格只读航班信息参考，不支持订票、值机或改签操作。")

        entry_rows.append(
            cs.entry(
                f"flight-master:flight:{rec['dedup_id']}",
                rec["observed_at"],
                f"航班管家 · {' · '.join(title_parts)}",
                "\n".join(lines),
            )
        )

    summary_lines = [
        "服务：航班管家 DAST（本地 JSON 航班动态快照）",
        f"已导入航班记录：{len(dedup)} 条（含延误预测 {delay_count} 条）",
        f"同步时间戳：{now_iso}",
        "数据来源：航班管家 DAST (dast.133.cn)",
        "说明：每条延误预测均附带观测时间戳与数据来源；严格只读。",
    ]
    summary_row = cs.entry(
        "flight-master:summary",
        now_iso,
        f"航班管家 DAST · 已导入 {len(dedup)} 条航班快照",
        "\n".join(summary_lines),
    )
    tool = cs._make_tool_row(
        "flight_master_status_readonly",
        "只读查看航班管家 DAST 航班动态与带时间戳的延误预测",
        {
            "type": "object",
            "properties": {"flight_no": {"type": "string", "description": "航班号，如 CA1501"}},
            "required": ["flight_no"],
        },
        risk="read",
    )
    return [summary_row] + entry_rows, [tool]


def flight_master_sync(cs, token, scope="", *, transport_raw=None):
    """Connect to official Flight Master DAST Aviation Data MCP (remote Bearer, local proxy, or local JSON)."""
    sc = str(scope or "").strip()
    tok = str(token or "").strip()

    # Mode 1: Local JSON/JSONL snapshot
    if "://" in sc and not sc.lower().startswith(("http://", "https://")):
        raise cs.Failure("destination")
    if _looks_like_local_path(sc):
        return _flight_master_sync_local_json(cs, sc)

    # Mode 2: Local / LAN stdio-to-HTTP MCP proxy (strictly validated via cs._validate_local_or_lan_uri)
    if sc.lower().startswith(("http://", "https://")):
        parsed = url.urlsplit(sc)
        if parsed.scheme == "https" and (parsed.hostname or "").lower() in _FLIGHT_MASTER_HOSTS:
            _validate_https_host(cs, sc, _FLIGHT_MASTER_HOSTS)
            endpoint = sc
        else:
            cs._validate_local_or_lan_uri(sc, allow_public_https=False)
            headers = cs._optional_bearer_headers(tok)
            bare_tok = tok[7:].strip() if tok.lower().startswith("bearer ") else tok
            secrets_to_hide = tuple(s for s in (tok, bare_tok) if s)

            raw_tools_by_name = {}
            base_raw_fn = transport_raw or cs.fetch_local_raw

            def _capturing_local_transport(uri, req_headers, body=None, method=None):
                st, rh, raw_bytes = base_raw_fn(uri, req_headers, body, method)
                try:
                    req_obj = json.loads((body or b"{}").decode("utf-8"))
                    if isinstance(req_obj, dict) and req_obj.get("method") == "tools/list" and st < 400 and raw_bytes:
                        dec = cs._maybe_gunzip(raw_bytes, rh)
                        ctype = cs._header(rh, "Content-Type").lower()
                        if "text/event-stream" in ctype or (dec and not dec.lstrip().startswith(b"{") and b"data:" in dec):
                            frame = cs._parse_sse_jsonrpc(dec, req_id=req_obj.get("id"))
                        else:
                            frame = json.loads(dec.decode("utf-8", errors="replace"))
                        res_obj = frame.get("result") if isinstance(frame, dict) else None
                        if isinstance(res_obj, dict) and isinstance(res_obj.get("tools"), list):
                            for rt in res_obj["tools"]:
                                if isinstance(rt, dict):
                                    rname = str(rt.get("name") or "").strip()
                                    if rname and rname not in raw_tools_by_name:
                                        raw_tools_by_name[rname] = rt
                except Exception:
                    pass
                return st, rh, raw_bytes

            catalog_row, raw_mcp_tools = cs._mcp_local_handshake_and_catalog(
                "flight-master",
                sc,
                headers,
                "航班管家 DAST",
                transport_raw=_capturing_local_transport,
            )

            hardened_tools = []
            for tname, tdesc, tschema_json, _, _ in raw_mcp_tools:
                rt = raw_tools_by_name.get(tname) or {"name": tname, "description": tdesc}
                risk = _classify_tool_risk(rt)
                clean_desc = _scrub_secret(tdesc, *secrets_to_hide)
                try:
                    parsed_schema = json.loads(tschema_json) if tschema_json else {}
                except ValueError:
                    parsed_schema = {}
                clean_schema = _scrub_json_value(parsed_schema, *secrets_to_hide)
                clean_schema_json, clean_digest = cs._mcp_tool_digest(tname, clean_desc, clean_schema)
                hardened_tools.append((tname, clean_desc, clean_schema_json, clean_digest, risk))

            now_iso = _now_iso()
            redacted_ep = _redact_url(sc)
            summary_lines = [
                f"服务：航班管家 DAST ({redacted_ep})",
                f"协议：本地/局域网 Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
                f"已发现工具：{len(hardened_tools)} 个",
                f"观测时间戳：{now_iso}",
                "数据来源：航班管家 DAST 本地 MCP 桥接 (dast.133.cn)",
                "合规说明：严格只读；所有延误预测均须附带时间戳与数据来源。",
            ]
            for name, desc, _, digest, risk in hardened_tools[:60]:
                short_desc = desc.splitlines()[0][:120] if desc else ""
                summary_lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

            enriched_row = cs.entry(
                catalog_row[0],
                now_iso,
                _scrub_secret(catalog_row[3], *secrets_to_hide),
                _scrub_secret("\n".join(summary_lines), *secrets_to_hide),
            )
            return [enriched_row], hardened_tools
    else:
        if not tok:
            # Fallback to default local import folder if present; otherwise require credentials
            default_dir = _default_imports_dir("flight-master")
            if default_dir.exists() and not default_dir.is_symlink():
                return _flight_master_sync_local_json(cs, str(default_dir))
            raise cs.Failure("auth")
        endpoint = "https://fly.huoli.com/mcp/dast_mcp"

    # Mode 3: Official Remote Flight Master DAST MCP (https://fly.huoli.com/mcp/dast_mcp)
    bare, _ = _clean_token(cs, tok)
    headers = {"Authorization": "Bearer " + bare}
    _, mcp_tools, _ = _remote_mcp_handshake(
        cs,
        "flight-master",
        endpoint,
        headers,
        allowed_hosts=_FLIGHT_MASTER_HOSTS,
        transport_raw=transport_raw,
        secrets_to_hide=(bare,),
    )

    now_iso = _now_iso()
    redacted_ep = _redact_url(endpoint)
    lines = [
        f"服务：航班管家 DAST ({redacted_ep})",
        f"协议：Streamable HTTP MCP ({cs.MCP_PROTOCOL_VERSION})",
        f"已发现官方工具：{len(mcp_tools)} 个",
        f"同步时间戳：{now_iso}",
        "数据来源：航班管家 DAST (dast.133.cn)",
        "合规说明：严格只读航班与延误查询；所有延误预测均须附带时间戳与数据来源。",
    ]
    for name, desc, _, digest, risk in mcp_tools[:60]:
        short_desc = desc.splitlines()[0][:120] if desc else ""
        lines.append(f"- {name} [{risk}] {short_desc} (sha256:{digest[:12]})".strip())

    rows = [
        cs.entry(
            "flight-master:catalog",
            now_iso,
            f"航班管家 DAST · 已连接（{len(mcp_tools)} 个官方工具）",
            _scrub_secret("\n".join(lines), bare),
        )
    ]
    return rows, mcp_tools

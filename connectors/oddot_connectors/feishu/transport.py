"""Read-only Feishu IM transport. No dependency on the desktop assistant."""

import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from http.client import HTTPException
from pathlib import Path
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .. import accounts, runtime_env

DEFAULT_HOME = accounts.root() / "feishu"
MAX_RESPONSE = 8 << 20
MAX_RESOURCE = 16 << 20
SCOPES = (
    "im:chat:read",
    "im:message:readonly",
    "im:message.p2p_msg:get_as_user",
    "im:message.group_msg:get_as_user",
    "contact:user.base:readonly",
    "im:chat.members:read",
)


# A permanent refusal only applies to the credential which received it. Never
# include provider error bodies or identifiers in sync state or UI results.
TERMINAL = frozenset(
    {
        "feishu_refresh_revoked",
        "feishu_refresh_expired",
        "feishu_reauth_required",
        "feishu_client_invalid",
    }
)
SYNC_AUTH_ERRORS = TERMINAL | {"feishu_token_error", "feishu_oauth_network"}


class Problem(Exception):
    """Safe operational error. Never include credentials or response bodies."""


class Transport(Protocol):
    def identity(self) -> tuple[str, str, str]: ...
    def get(self, path: str, **params) -> dict: ...


def route(path):
    if not re.fullmatch(r"chats|chats/[\w-]+/members|messages|messages/[\w-]+", path):
        raise Problem("unsupported_route")
    return "/open-apis/im/v1/" + path


def resource_route(message, key, kind):
    if kind not in ("image", "file") or not all(
        isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,256}", v)
        for v in (message, key)
    ):
        raise Problem("unsupported_route")
    return route("messages/" + message) + "/resources/" + key


def bounded_cli(cli, limit):
    # Set the file limit in an isolated child. preexec_fn would be unsafe
    # during concurrent chat syncs. exec preserves the timeout's target pid.
    if Path(cli[0]).is_symlink():
        raise Problem("unsafe_cli")
    return [
        sys.executable,
        "-B",  # Embedded Python lives inside the sealed macOS bundle.
        "-I",
        "-S",
        "-c",
        (
            "import os,resource,sys; "
            f"resource.setrlimit(resource.RLIMIT_FSIZE, ({limit + 1},)*2); "
            "\ntry: os.execv(sys.argv[1],sys.argv[1:])"
            "\nexcept FileNotFoundError: sys.exit(127)"
        ),
        *cli,
    ]


class OfficialCLI:
    def __init__(self, home=DEFAULT_HOME, *, candidate=None):
        from . import global_cli
        self.home = Path(home)
        self.candidate = candidate is not None
        self.bound = None
        if candidate:
            binary, profile, app, uid = candidate
            self.bound = {"profile": profile, "app": app, "user": uid}
        else:
            self.bound = global_cli.binding(self.home)
            if self.bound:
                binary = global_cli.bound_executable(self.bound)
                profile = self.bound["profile"]
            else:
                # Retain the original dedicated CLI contract, never fall through
                # from one account to another user's global active profile.
                binary = self.home / "lark-cli"
                profile = runtime_env.FEISHU_PROFILE
                if accounts.provider == "feishu":
                    binary = runtime_env.data_home() / "feishu/lark-cli"
                    profile += "-" + accounts.active
        self.cli = [str(binary), "--profile", profile]

    def _preflight(self):
        from . import global_cli
        if self.home.is_symlink():
            raise Problem("unsafe_cli")
        if not self.candidate and (
            (self.home / "use-token").exists() or global_cli.binding(self.home) != self.bound
        ):
            raise Problem("account_changed")
        if not self.home.is_dir():
            self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        return global_cli.environment()

    def call(self, *args):
        env = self._preflight()
        rate_hits = 0
        reason = "cli_error"
        for attempt in range(3):
            rate_limited = False
            retry_after = 0
            try:
                with (
                    tempfile.TemporaryFile() as output,
                    tempfile.TemporaryFile() as errors,
                ):
                    p = subprocess.run(
                        [*bounded_cli(self.cli, MAX_RESPONSE), *args],
                        check=False,
                        stdout=output,
                        stderr=errors,
                        timeout=65,
                        cwd=self.home,
                        stdin=subprocess.DEVNULL,
                        env=env,
                    )
                    output.seek(0)
                    errors.seek(0)
                    raw = (
                        p.stdout
                        or output.read(MAX_RESPONSE + 1)
                        or p.stderr
                        or errors.read(MAX_RESPONSE + 1)
                    )
                if p.returncode == 127:
                    raise Problem("install_cli_first")
                if len(raw) > MAX_RESPONSE:
                    raise Problem("response_size")
                x = json.loads(raw)
                if not isinstance(x, dict):
                    raise Problem("invalid_cli_json")
                if not p.returncode and x.get("ok", True):
                    if args[:2] == ("api", "GET") and x.get("identity") != "user":
                        raise Problem("invalid_identity")
                    return x
                e = x.get("error", {})
                if not isinstance(e, dict):
                    e = {}
                raw_kind = str(e.get("subtype", "cli_error"))
                raw_code = str(e.get("code", x.get("code", "")))
                if raw_code == "21001":
                    raise Problem("doubao_account_blocked")
                rate_limited = (
                    raw_code == "429"
                    or "rate" in raw_kind.lower()
                    or "too_many_requests" in raw_kind.lower()
                )
                raw_retry = e.get("retry_after")
                if isinstance(raw_retry, (int, float)) and raw_retry > 0:
                    retry_after = int(raw_retry)
                if raw_kind in {"app_scope_not_applied", "missing_scope", "invalid_scope"} or raw_code == "99991679":
                    raise Problem("missing_scope")
                if raw_kind in {"login_required", "token_expired", "not_configured"} or raw_code in {"99991663", "99991668", "99991677"}:
                    raise Problem("login_required")
                kind = raw_kind
                code = raw_code
                if not re.fullmatch(r"[a-z_0-9]+", kind + code):
                    kind, code = "error", ""
                reason = kind + " " + code
                if kind in ("missing_scope", "not_configured") or code in (
                    "99991679",
                    "99991403",
                    "99991672",
                    "99991663",
                    "99991668",
                ):
                    break
            except FileNotFoundError:
                raise Problem("install_cli_first") from None
            except (subprocess.TimeoutExpired, ValueError, OSError):
                reason = "timeout_or_cli"
            if attempt == 2:
                break
            if rate_limited:
                rate_hits += 1
                if rate_hits > 2:
                    break
                delay = min(8, max(2 ** (attempt + 1), retry_after))
                time.sleep(delay)
            else:
                time.sleep(2**attempt)
        raise Problem(reason.strip())

    def identity(self):
        data = self.call("whoami", "--as", "user") if self.bound else self.call("whoami")
        user = data.get("onBehalfOf") or {}
        if (
            data.get("brand") != "feishu"
            or data.get("identity") != "user"
            or not user.get("openId")
            or not data.get("appId")
        ):
            raise Problem("login_required")
        if self.bound and (data["appId"], user["openId"]) != (self.bound["app"], self.bound["user"]):
            raise Problem("account_changed")
        return data["appId"], user["openId"], user.get("userName") or "我"

    def get(self, path, **params):
        resp = self.call(
            "api", "GET", route(path), "--as", "user", "--params", json.dumps(params)
        )
        if resp.get("identity") != "user":
            raise Problem("invalid_identity")
        if self.bound:
            self.identity()  # Discard responses if another client switched the shared login.
        return resp["data"]

    def resource(self, message, key, kind):
        path = resource_route(message, key, kind)
        env = self._preflight()
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryFile() as diagnostics:
            result = subprocess.run(
                [
                    *bounded_cli(self.cli, MAX_RESOURCE),
                    "api",
                    "GET",
                    path,
                    "--as",
                    "user",
                    "--params",
                    json.dumps({"type": kind}),
                    "--output",
                    "resource.bin",
                ],
                cwd=folder,
                stdin=subprocess.DEVNULL,
                env=env,
                timeout=15,
                stdout=diagnostics,
                stderr=diagnostics,
                check=False,
            )
            if result.returncode:
                # Avoid retrying explicit refusals or the same oversized file
                # three times. Never forward CLI diagnostics, log IDs or URLs.
                diagnostics.seek(0)
                detail = diagnostics.read(65536)
                if result.returncode == -signal.SIGXFSZ or b"file too large" in detail.lower():
                    raise Problem("response_size")
                try:
                    error = json.loads(detail).get("error", {})
                    code, subtype = str(error.get("code")), error.get("subtype")
                except (AttributeError, ValueError, TypeError):
                    code, subtype = "", ""
                if code in {"401", "403", "234002", "99991679"} or subtype in (
                    "forbidden", "missing_scope", "app_scope_not_applied", "permission_denied"
                ):
                    raise Problem("permission_denied")
                if code == "404":
                    raise Problem("http_404")
                raise Problem("resource_unavailable")
            if self.bound:
                self.identity()
            fd = os.open(
                Path(folder) / "resource.bin",
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            )
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_nlink != 1
                ):
                    raise Problem("resource_unavailable")
                if info.st_size > MAX_RESOURCE:
                    raise Problem("response_size")
                return stream.read(MAX_RESOURCE + 1)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class _CannotForceRefresh(Exception):
    pass


_FEISHU_AUTH_RETRY_CODES = frozenset({99991663, 99991668, 99991677})
_FEISHU_TRANSIENT_HTTP = frozenset({429, 502, 503, 504})


def _retry_delay(headers, attempt, cap=3.0):
    if headers is not None:
        raw = headers.get("Retry-After")
        if raw is not None:
            try:
                val = float(str(raw).strip())
                if val >= 0:
                    return min(cap, val)
            except ValueError:
                pass
    return min(cap, 0.5 * (2**attempt))


class UserTokenHTTP:
    """Host owns OAuth and refresh. Bind a single user token to one sync run."""

    def __init__(self, app_id: str, token_provider: Callable[..., str]):
        self.app_id = app_id
        self.provider = token_provider
        self._token = None
        self._lock = threading.Lock()
        self._open = build_opener(NoRedirect()).open

    def _refresh_token(self, stale_token: str) -> str:
        with self._lock:
            if self._token and self._token != stale_token:
                return self._token
            try:
                fresh = self.provider(force_refresh=True)
            except TypeError:
                raise _CannotForceRefresh() from None
            if not fresh:
                raise Problem("login_required")
            self._token = fresh
            return fresh

    def _read(self, endpoint, params, *, binary=False):
        if not self._token:
            raise Problem("login_required")
        url = "https://open.feishu.cn" + endpoint
        if params:
            url += "?" + urlencode(params)
        refreshed = False
        transient = 0
        while True:
            used_token = self._token
            req = Request(url, headers={"Authorization": "Bearer " + used_token})
            try:
                with self._open(req, timeout=15 if binary else 45) as response:
                    limit = MAX_RESOURCE if binary else MAX_RESPONSE
                    raw = response.read(limit + 1)
                    if len(raw) > limit:
                        raise Problem("response_size")
                    content_type = (
                        getattr(response, "headers", {}).get("Content-Type", "").lower()
                    )
                    if (
                        binary
                        and "json" not in content_type
                        and not raw.lstrip().startswith(b'{"code"')
                    ):
                        return raw
                    x = json.loads(raw)
            except HTTPError as e:
                code = e.code
                headers = getattr(e, "headers", None)
                with suppress(OSError, HTTPException):
                    e.close()
                if code == 401 and not refreshed:
                    try:
                        self._refresh_token(used_token)
                    except _CannotForceRefresh:
                        raise Problem("http_401") from None
                    refreshed = True
                    continue
                if not binary and code in _FEISHU_TRANSIENT_HTTP and transient < 2:
                    delay = _retry_delay(headers, transient, cap=3.0)
                    transient += 1
                    time.sleep(delay)
                    continue
                raise Problem("http_" + str(code)) from None
            except (URLError, OSError):
                if not binary and transient < 2:
                    delay = _retry_delay(None, transient, cap=3.0)
                    transient += 1
                    time.sleep(delay)
                    continue
                raise Problem("network_or_response") from None
            except ValueError:
                raise Problem("network_or_response") from None
            if not isinstance(x, dict):
                raise Problem("feishu_response")
            fcode = x.get("code")
            if (
                isinstance(fcode, int)
                and fcode in _FEISHU_AUTH_RETRY_CODES
                and not refreshed
            ):
                try:
                    self._refresh_token(used_token)
                except _CannotForceRefresh:
                    raise Problem("feishu_" + str(fcode)) from None
                refreshed = True
                continue
            if binary or fcode != 0 or not isinstance(x.get("data"), dict):
                raise Problem(
                    "feishu_" + (str(fcode) if isinstance(fcode, int) else "response")
                )
            return x["data"]

    def identity(self):
        self._token = self.provider()
        d = self._read("/open-apis/authen/v1/user_info", {})
        if not self.app_id or not d.get("open_id"):
            raise Problem("login_required")
        return self.app_id, d["open_id"], d.get("name") or "我"

    def get(self, path, **params):
        return self._read(route(path), params)

    def resource(self, message, key, kind):
        return self._read(
            resource_route(message, key, kind), {"type": kind}, binary=True
        )

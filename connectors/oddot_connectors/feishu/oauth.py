"""Feishu user OAuth 2.0 with PKCE, loopback listener, and automatic refresh."""

import base64
import contextlib
import errno
import fcntl
import hashlib
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from .. import auth
from .sync import FeishuConnector, atomic
from .transport import (
    DEFAULT_HOME,
    SCOPES,
    SYNC_AUTH_ERRORS,
    TERMINAL,
    Problem,
    UserTokenHTTP,
)

PORT = 56330
CALLBACK = f"http://127.0.0.1:{PORT}/feishu/callback"
AUTHORIZE = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
TOKEN = "https://open.feishu.cn/open-apis/authen/v2/oauth/token"
OAUTH_SCOPES = (*SCOPES, "offline_access")


def challenge(verifier: str) -> str:
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )


@contextlib.contextmanager
def credential_lock(home):
    home.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(home / "oauth.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def binding_lock(home):
    """Serialize a binding change with the whole sync, then with token rotation.

    A sync holds sync.lock before entering get_token. Use that same order and
    fail with sync_busy instead of acknowledging removal during an active pull.
    An explicit transport keeps taking the lock independent of saved credentials.
    """
    client = FeishuConnector(home, transport=object())
    with client.locked(), credential_lock(home):
        yield


def identity_stamp(app, uid):
    """Match the CLI proof without storing a raw ID before chat selection."""
    if not isinstance(uid, str) or not uid.strip() or uid != uid.strip():
        raise Problem("login_required")
    return hashlib.sha256(json.dumps([app, uid], ensure_ascii=False).encode()).hexdigest()


def commit_token(home, record, *, uid):
    """Called under binding_lock after checking the current account."""
    stamp = identity_stamp(record["app"], uid)
    auth.save("feishu", "default", record)
    (home / "use-token").touch(mode=0o600)
    # Keep CLI state recoverable until both credential and mode are committed.
    (home / "global-cli.json").unlink(missing_ok=True)
    (home / "cli-disconnected").unlink(missing_ok=True)
    clear_failure(home, authorized=True, stamp=stamp)


def clear_failure(home, *, authorized=False, stamp=None):
    verified = home / "oauth-success.json"
    if authorized:
        receipt = {"time": time.time()}
        if stamp:
            receipt["stamp"] = stamp
        atomic(verified, receipt)
    else:
        verified.unlink(missing_ok=True)
    (home / "oauth-error.json").unlink(missing_ok=True)
    # Reauthorizing the same account should not require disconnecting it or
    # erasing its selected chats. Keep unrelated sync errors until a new sync.
    status = home / "status.json"
    try:
        last = json.loads(status.read_bytes())
    except (OSError, ValueError):
        return
    if isinstance(last, dict) and last.get("errors") in (
        [code] for code in SYNC_AUTH_ERRORS
    ):
        status.unlink(missing_ok=True)


def exchange(payload: dict) -> dict:
    try:
        r = requests.post(
            TOKEN,
            json=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
            timeout=(10, 30),
            allow_redirects=False,
        )
    except requests.RequestException:
        raise Problem("feishu_oauth_network") from None
    if r.status_code == 429 or r.status_code >= 500:
        raise Problem("feishu_oauth_network")
    try:
        data = r.json()
    except ValueError:
        raise Problem("feishu_token_error") from None
    if not isinstance(data, dict):
        raise Problem("feishu_token_error")
    code, error = str(data.get("code", 0)), data.get("error")
    if r.status_code != 200 or code != "0" or error:
        if r.status_code in (200, 400, 401, 403):
            if code in ("20002", "20024", "20048") or error == "invalid_client":
                raise Problem("feishu_client_invalid")
            if payload.get("grant_type") == "refresh_token":
                if code == "20064":
                    raise Problem("feishu_refresh_revoked")
                if code == "20037":
                    raise Problem("feishu_refresh_expired")
                if code == "20026" or error == "invalid_grant":
                    raise Problem("feishu_reauth_required")
            elif error == "invalid_grant":
                raise Problem("feishu_oauth_code_invalid")
        raise Problem("feishu_token_error")
    body = data.get("data") if isinstance(data.get("data"), dict) else data
    access = body.get("access_token")
    refresh = body.get("refresh_token")
    if (
        not isinstance(access, str)
        or not access
        or (refresh is not None and not isinstance(refresh, str))
    ):
        raise Problem("feishu_token_error")
    expires_in = body.get("expires_in", 7200)
    try:
        ttl = int(expires_in)
    except (TypeError, ValueError):
        ttl = 7200
    return {
        "access_token": access,
        "refresh_token": refresh or "",
        "expires": time.time() + max(60, ttl),
    }


def callback(path: str, expected_state: str):
    u = urlsplit(path)
    if u.path != "/feishu/callback":
        return None
    q = parse_qs(u.query)
    if not secrets.compare_digest(
        q.get("state", [""])[0].encode(), expected_state.encode()
    ):
        return None
    if q.get("error"):
        return ""
    return q.get("code", [""])[0]


def login(
    app_id: str,
    app_secret: str,
    home=DEFAULT_HOME,
    manual: bool = False,
    *,
    bound_user=None,
):
    app_id = (app_id or "").strip()
    app_secret = (app_secret or "").strip()
    if not app_id.startswith("cli_"):
        raise Problem("invalid_app")
    if (
        not app_secret
        or not app_secret.isascii()
        or any(c.isspace() for c in app_secret)
    ):
        raise Problem("invalid_token")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(56)
    start_path = "/feishu/start/" + secrets.token_urlsafe(20)
    auth_url = (
        AUTHORIZE
        + "?"
        + urlencode(
            {
                "client_id": app_id,
                "response_type": "code",
                "redirect_uri": CALLBACK,
                "scope": " ".join(OAUTH_SCOPES),
                "code_challenge": challenge(verifier),
                "code_challenge_method": "S256",
                "state": state,
            }
        )
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            self.request.settimeout(6)
            super().setup()

        def do_GET(self):
            if self.headers.get("Host") != f"127.0.0.1:{PORT}":
                return self.send_error(403)
            if self.path == start_path:
                self.send_response(302)
                self.send_header("Location", auth_url)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                return
            code = callback(self.path, state)
            if code is None:
                return self.send_error(403)
            self.server.code = code
            self.send_response(200)
            self.send_header("Content-Type", "text/html;charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            zh = self.headers.get("Accept-Language", "").lower().startswith("zh")
            title = "奇异点 · 飞书" if zh else "Oddot · Feishu"
            message = (
                "奇异点已收到飞书授权响应，请返回应用查看结果。"
                if zh
                else "Oddot received the Feishu authorization response. Return to the app to check the result."
            )
            self.wfile.write(
                f'<title>{title}</title><script>history.replaceState(null,"","/done")</script>{message}'.encode()
            )

    try:
        server = HTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as exc:
        # Both editions use the same registered redirect URI. Do not divert
        # callbacks to a random port or another window's authorization flow.
        if exc.errno == errno.EADDRINUSE:
            raise Problem("feishu_oauth_busy") from None
        raise Problem("port_busy") from None

    with server:
        server.timeout = 2
        deadline = time.monotonic() + 480
        start_url = f"http://127.0.0.1:{PORT}{start_path}"
        if manual:
            print(start_url, flush=True)
        elif not webbrowser.open(start_url, new=2):
            raise Problem("feishu_browser")
        while not hasattr(server, "code"):
            if time.monotonic() > deadline:
                raise TimeoutError()
            server.handle_request()
        code = server.code
    if not code:
        raise Problem("feishu_oauth_denied")

    tokens = exchange(
        {
            "grant_type": "authorization_code",
            "client_id": app_id,
            "client_secret": app_secret,
            "code": code,
            "redirect_uri": CALLBACK,
            "code_verifier": verifier,
        }
    )
    # An initial grant without offline access cannot satisfy automatic renewal.
    # Keep any existing binding and its recovery state intact in that case.
    if not tokens.get("refresh_token", "").strip():
        raise Problem("feishu_token_error")
    app, uid, name = UserTokenHTTP(app_id, lambda: tokens["access_token"]).identity()
    record = {
        "mode": "oauth",
        "app": app_id,
        "secret": app_secret,
        "token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "expires": tokens["expires"],
    }
    # Serialize the commit with refreshes, not the browser round trip.
    with binding_lock(home):
        settings_path = home / "settings.json"
        cfg = json.loads(settings_path.read_text()) if settings_path.is_file() else {}
        if cfg.get("user", uid) != uid or cfg.get("app", app) != app:
            raise Problem("account_changed")
        if bound_user is not None and (
            uid != bound_user
            or cfg.get("user") != bound_user
            or cfg.get("app") != app_id
            or not (home / "use-token").is_file()
        ):
            raise Problem("account_changed")
        commit_token(home, record, uid=uid)
    return {"app": app, "user": uid, "name": name, "saved": True}


def get_token(home=DEFAULT_HOME, force_refresh: bool = False) -> str:
    with credential_lock(home):
        # A reader may have been constructed in token mode just before a CLI
        # bind or disconnect. Do not revive the previous saved credential.
        if not (home / "use-token").is_file() and any(
            (home / name).exists() for name in ("global-cli.json", "cli-disconnected")
        ):
            raise Problem("account_changed")
        creds = auth.load("feishu", "default")
        if creds.get("mode") != "oauth":
            return creds["token"]
        expiry = float(creds.get("expires", 0))
        fence = home / "oauth-error.json"
        try:
            blocked = json.loads(fence.read_bytes())
        except (FileNotFoundError, ValueError):
            blocked = {}
        if isinstance(blocked, dict) and blocked.get("expires") == expiry:
            reason = blocked.get("error")
            if isinstance(reason, str) and reason in TERMINAL:
                raise Problem(reason)
        if not force_refresh and expiry >= time.time() + 120:
            return creds["token"]
        if not creds.get("refresh_token"):
            if not force_refresh and expiry > time.time():
                return creds["token"]
            raise Problem("feishu_reauth_required")
        try:
            tokens = exchange(
                {
                    "grant_type": "refresh_token",
                    "client_id": creds["app"],
                    "client_secret": creds["secret"],
                    "refresh_token": creds["refresh_token"],
                }
            )
        except Problem as exc:
            if str(exc) in TERMINAL:
                atomic(fence, {"error": str(exc), "expires": expiry})
            raise
        # A used refresh token must not be replayed if the server omits
        # offline_access in a successful response.
        creds["token"] = tokens["access_token"]
        creds["refresh_token"] = tokens.get("refresh_token") or ""
        creds["expires"] = tokens["expires"]
        auth.save("feishu", "default", creds)
        fence.unlink(missing_ok=True)
        return creds["token"]

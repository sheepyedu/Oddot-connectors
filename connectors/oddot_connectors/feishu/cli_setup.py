"""Interactive setup for an external CLI. No passwords or device codes cross the UI bridge."""

import fcntl
import hashlib
import json
import os
import re
import selectors
import signal
import subprocess
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from .. import accounts, runtime_env
from . import global_cli, oauth
from .sync import atomic
from .transport import SCOPES, OfficialCLI, Problem

PUBLIC_ERRORS = frozenset(
    {
        "install_cli_first",
        "cli_incompatible",
        "cli_install_failed",
        "cli_network",
        "feishu_browser",
        "cli_setup_failed",
        "account_changed",
        "missing_scope",
        "invalid_scope",
        "login_required",
        "invalid_request",
        "sync_busy",
        "timeout",
        "unsafe_cli",
        "feishu_cli_setup_required",
        "feishu_oauth_busy",
    }
)


def fingerprint(app, uid):
    return hashlib.sha256(
        json.dumps([app, uid], ensure_ascii=False).encode()
    ).hexdigest()


def page(url, stage):
    hosts = (
        ("accounts.feishu.cn", "accounts.larksuite.com")
        if stage == "login"
        else (
            "open.feishu.cn",
            "open.larksuite.com",
            "accounts.feishu.cn",
            "accounts.larksuite.com",
        )
    )
    if (
        not isinstance(url, str)
        or len(url) > 8192
        or re.search(r"[\s\\\x00-\x1f]", url)
    ):
        raise Problem("feishu_browser")
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise Problem("feishu_browser") from None
    if parsed.scheme != "https" or not re.fullmatch(r"[a-zA-Z0-9.-]+", parsed.netloc):
        raise Problem("feishu_browser")
    if parsed.hostname not in hosts:
        raise Problem("feishu_browser")
    return {"phase": stage, "page": url}


def run(binary, args, *, setup_progress=None, timeout=20):
    # Capture CLI output, including device prompts. Only a validated URL may
    # leave this process; the CLI owns token storage and refresh.
    with subprocess.Popen(
        [binary, *args],
        cwd=Path.home(),
        env=global_cli.environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        try:
            output, diagnostics = bytearray(), bytearray()
            deadline = time.monotonic() + timeout
            with selectors.DefaultSelector() as reader:
                reader.register(child.stdout, selectors.EVENT_READ, output)
                reader.register(child.stderr, selectors.EVENT_READ, diagnostics)
                while reader.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not (events := reader.select(remaining)):
                        raise Problem("timeout")
                    for key, _ in events:
                        chunk = key.fileobj.read1(8192)
                        if not chunk:
                            reader.unregister(key.fileobj)
                            continue
                        key.data.extend(chunk)
                        if len(output) + len(diagnostics) > 2_097_152:
                            raise Problem("cli_incompatible")
                        if setup_progress:
                            for match in re.findall(
                                rb"https://[^\s\x1b]+(?=[\s\x1b])", key.data[-8192:]
                            ):
                                try:
                                    event = page(match.decode(), "setup")
                                except (ValueError, Problem):
                                    continue
                                setup_progress(event)
                                setup_progress = None
                                break
            child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise Problem("timeout") from None
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    if args[:2] == ["config", "init"]:
        if child.returncode:
            raise Problem("cli_setup_failed")
        return
    raw = (output.strip() or diagnostics).decode(errors="replace").strip()
    if "login" in args:
        raw = re.sub(r"^(?:\[lark-cli\][^\n]*\n)+", "", raw)
    try:
        result = json.loads(raw)
    except ValueError:
        if not child.returncode and "--device-code" in args:
            return  # Re-read auth status after polling, even for text-only clients.
        raise Problem(
            "cli_setup_failed" if child.returncode else "cli_incompatible"
        ) from None
    if not isinstance(result, dict):
        if (
            args == ["profile", "list"]
            and not child.returncode
            and isinstance(result, list)
        ):
            return result
        raise Problem("cli_incompatible")
    if child.returncode or result.get("ok") is False:
        error = result.get("error") or {}
        if not isinstance(error, dict):
            raise Problem("cli_setup_failed")
        kind = error.get("subtype")
        if kind in {"cancelled", "access_denied", "authorization_declined"}:
            raise Problem("feishu_oauth_denied")
        if kind in {"network", "network_error", "connection_failed"}:
            raise Problem("cli_network")
        if kind == "not_configured" and args == ["profile", "list"]:
            return []
        if (
            kind in {"app_scope_not_applied", "missing_scope", "invalid_scope"}
            or str(error.get("code")) == "99991679"
        ):
            raise Problem("missing_scope")
        raise Problem("cli_setup_failed")
    return result


def inspect(binary, home, request):
    required = SCOPES
    current = None
    if (
        not (home / "use-token").exists()
        and not (home / global_cli.DISCONNECTED).exists()
    ):
        current = global_cli.binding(home)
    all_profiles = run(binary, ["profile", "list"])
    if not isinstance(all_profiles, list) or not all(
        isinstance(p, dict) for p in all_profiles
    ):
        raise Problem("cli_incompatible")
    profiles = {
        p["name"]: p
        for p in all_profiles
        if isinstance(p, dict) and p.get("brand") == "feishu" and p.get("name")
    }
    profile = request.get("profile") or (current or {}).get("profile")
    path = home / "settings.json"
    settings = json.loads(path.read_bytes()) if path.is_file() else None
    own = runtime_env.FEISHU_PROFILE + (
        "-" + accounts.active if accounts.active else ""
    )
    if not profile and settings:
        profile = next(
            (k for k, p in profiles.items() if p.get("appId") == settings["app"]), None
        )
    if not profile and own in profiles:
        profile = own
    if not profile:
        profile = next(
            (key for key, p in profiles.items() if p.get("effective")),
            next(iter(profiles), ""),
        )
    info = {
        "profiles": list(profiles),
        "profile": profile,
        "bound": bool(current and current["profile"] == profile),
        "missing": list(required),
    }
    if request.get("newProfile") and (
        current or settings or request.get("profile") or request.get("stamp")
    ):
        raise Problem("account_changed")
    if settings and not profiles:
        return dict(info, state="changed"), set()
    if (not profiles and not current) or request.get("newProfile"):
        # --name updates a profile if the name already exists (including Lark).
        base = own
        occupied = {p.get("name") for p in all_profiles}
        candidate = base
        while candidate in occupied:
            candidate += "-feishu"
        return dict(info, state="setup", profile=candidate), set()
    if (
        profile not in profiles
        or not isinstance(profile, str)
        or profile.startswith("-")
        or re.search(r"[\x00-\x1f]", profile)
    ):
        return dict(info, state="changed"), set()
    config = run(binary, ["--profile", profile, "auth", "status", "--json"])
    app = config.get("appId")
    if not app or config.get("brand") != "feishu" or app != profiles[profile]["appId"]:
        raise Problem("account_changed")
    user = config.get("identities", {}).get("user") or {}
    uid = user.get("openId")
    info.update(appID=app, name=user.get("userName") or "", stamp=fingerprint(app, uid))
    for prior in (current, settings):
        if prior and (app != prior["app"] or uid and uid != prior["user"]):
            return dict(info, state="changed"), set()
    receipt = home / "oauth-success.json"
    if uid and not settings and (home / "use-token").exists() and receipt.exists():
        old_stamp = json.loads(receipt.read_bytes()).get("stamp")
        if old_stamp and old_stamp != info["stamp"]:
            return dict(info, state="changed"), set()
    if uid and request.get("account") and request["account"] != info["stamp"]:
        return dict(info, state="changed"), set()
    grants = set(str(user.get("scope") or "").replace(",", " ").split())
    missing = [s for s in required if s not in grants]
    ready = (
        uid
        and user.get("available")
        and user.get("tokenStatus") not in ("expired", "invalid")
    )
    state = ("permission" if missing else "ready") if ready else "login"
    return dict(info, state=state, missing=missing), grants


def connect(binary, home, request, progress):
    start = revision(home)
    info, granted = inspect(binary, home, request)
    if info["state"] == "changed" or request.get("stamp") != info.get("stamp"):
        raise Problem("account_changed")
    if info["state"] == "ready" and info.get("bound"):
        # The sheet immediately runs authenticated inventory. A read-only
        # refresh must not invalidate coverage and scan all old attachments.
        return dict(info, state="connected")
    if info["state"] == "setup":
        profile = info["profile"]
        run(
            binary,
            [
                "config",
                "init",
                "--new",
                "--name",
                profile,
                "--brand",
                "feishu",
                "--lang",
                "zh",
            ],
            setup_progress=progress,
            timeout=610,
        )
        request = dict(request, profile=profile, newProfile=False)
        info, granted = inspect(binary, home, request)
    if info["state"] in ("permission", "login"):
        # Device login replaces the stored grant. Preserve scopes used by other apps.
        scopes = sorted(granted.union(SCOPES))
        if not scopes:
            raise Problem("invalid_scope")
        login = ["--profile", info["profile"], "auth", "login"]
        result = run(
            binary, [*login, "--scope", " ".join(scopes), "--no-wait", "--json"]
        )
        code = result.get("device_code")
        if not isinstance(code, str) or not code:
            raise Problem("cli_incompatible")
        progress(page(result.get("verification_url"), "login"))
        run(binary, [*login, "--device-code", code, "--json"], timeout=610)
        after, _ = inspect(binary, home, request)
        if after.get("appID") != info["appID"] or (
            info["state"] == "permission" and after.get("stamp") != info["stamp"]
        ):
            raise Problem("account_changed")
        info = after
    if info["state"] == "changed":
        raise Problem("account_changed")
    if info["state"] != "ready":
        raise Problem(
            "missing_scope" if info["state"] == "permission" else "login_required"
        )
    # A new login must show its actual identity before we replace an OAuth binding.
    if request.get("stamp") != info["stamp"]:
        return info
    identity = run(binary, ["--profile", info["profile"], "whoami", "--as", "user"])
    uid = (identity.get("onBehalfOf") or {}).get("openId")
    if (
        not uid
        or identity.get("brand") != "feishu"
        or identity.get("identity") != "user"
        or fingerprint(identity.get("appId"), uid) != info["stamp"]
    ):
        raise Problem("account_changed")
    # Confirm actual API access before changing credential selection. In
    # particular, the local auth status can continue to look valid after revoke.
    candidate = OfficialCLI(
        home, candidate=(binary, info["profile"], info["appID"], uid)
    )
    try:
        page_data = candidate.get(
            "chats", types="group,p2p", sort_type="ByActiveTimeDesc", page_size=100
        )
        if not isinstance(page_data.get("items", []), list):
            raise Problem("cli_incompatible")
        previous = home / "settings.json"
        if previous.is_file():
            selected = json.loads(previous.read_bytes())

            def pages():
                seen = set()
                result = page_data
                while True:
                    yield from result.get("items", [])
                    if not result.get("has_more"):
                        break
                    cursor = result.get("page_token")
                    if not cursor or cursor in seen:
                        raise Problem("cli_network")
                    seen.add(cursor)
                    result = candidate.get(
                        "chats",
                        types="group,p2p",
                        sort_type="ByActiveTimeDesc",
                        page_size=100,
                        page_token=cursor,
                    )

            visible = [
                c["chat_id"]
                for c in pages()
                if c.get("chat_status") == "normal"
                and c.get("p2p_target_type") != "bot"
                and c.get("chat_id") not in selected.get("exclude", [])
                and (
                    c.get("chat_id") in selected.get("include", [])
                    or selected.get(
                        "scope", "selected" if selected.get("include") else "all"
                    )
                    == "all"
                )
            ]
            if not visible and selected.get("include"):
                raise Problem("missing_scope")
            if visible:
                candidate.get(
                    "messages",
                    container_id_type="chat",
                    container_id=visible[0],
                    sort_type="ByCreateTimeDesc",
                    page_size=1,
                )
    except Problem as exc:
        if str(exc) in PUBLIC_ERRORS:
            raise
        raise Problem("cli_network") from None
    with deferred_commit(home, start, progress):
        # No other setup or sync may change the saved account while we commit.
        saved = home / "settings.json"
        if saved.is_file():
            settings = json.loads(saved.read_bytes())
            if (settings["app"], settings["user"]) != (info["appID"], uid):
                raise Problem("account_changed")
        atomic(
            home / global_cli.BINDING,
            {
                "profile": info["profile"],
                "app": info["appID"],
                "user": uid,
                "executable": global_cli.executable_id(binary),
            },
        )
        (home / global_cli.DISCONNECTED).unlink(missing_ok=True)
        (home / "use-token").unlink(missing_ok=True)
        oauth.clear_failure(home, authorized=True)
    return dict(info, bound=True, state="connected")


@contextmanager
def exclusive(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("sync_busy") from None
        yield


@contextmanager
def deferred_commit(home, start, progress, timeout=90):
    """Only retry the commit barrier. Never repeat the browser grant or a failed write."""
    deadline = time.monotonic() + timeout
    waiting = False
    while True:
        with ExitStack() as stack:
            try:
                stack.enter_context(exclusive(home.parent / "setup.lock"))
                stack.enter_context(oauth.binding_lock(home))
            except Problem as exc:
                if str(exc) != "sync_busy" or time.monotonic() >= deadline:
                    raise
            else:
                if revision(home) != start:
                    raise Problem("account_changed")
                yield
                return
        if not waiting and progress is not None:
            progress({"phase": "sync_wait"})
        waiting = True
        time.sleep(0.5)


def revision(home):
    # Do not commit over a concurrent OAuth reconnect, scope edit or disconnect.
    return tuple(
        (p.stat().st_ino, p.stat().st_mtime_ns) if p.is_file() else None
        for p in (
            home / k
            for k in (
                "settings.json",
                "use-token",
                global_cli.BINDING,
                global_cli.DISCONNECTED,
            )
        )
    )


def disconnect(home):
    with oauth.binding_lock(home):
        if (home / "use-token").exists():
            raise Problem("account_changed")
        (home / global_cli.DISCONNECTED).touch(mode=0o600)
        (home / global_cli.BINDING).unlink(missing_ok=True)


def handle(request, home, progress):
    # The native launcher forwards SIGTERM when the sheet is dismissed.
    # Unwind run() so device polling cannot outlive the consent window.
    def cancelled(*_):
        raise SystemExit(130)

    main = threading.current_thread() is threading.main_thread()
    if main:
        previous = signal.signal(signal.SIGTERM, cancelled)
    try:
        return _handle(request, home, progress)
    except (subprocess.TimeoutExpired, TimeoutError):
        raise Problem("timeout") from None
    except (UnicodeError, ValueError, KeyError, TypeError, AttributeError):
        raise Problem("cli_incompatible") from None
    except OSError:
        raise Problem("cli_setup_failed") from None
    finally:
        if main:
            signal.signal(signal.SIGTERM, previous)


def _handle(request, home, progress):
    op = request["operation"]
    if request.get("purpose", "chat") != "chat" or home.is_symlink():
        raise Problem("invalid_request")
    if op == "feishu_cli_status":
        binary, version = global_cli.resolve()
        info, _ = inspect(binary, home, request)
        return {"feishu": dict(info, version=version)}
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if op == "feishu_cli_disconnect":
        with exclusive(home.parent / "setup.lock"):
            disconnect(home)
        return {"feishu": {"state": "disconnected"}}
    # Both editions share the CLI's login profiles. Only the device prompt
    # is serialized across installations. Regular sync stays per account.
    lock_path = Path.home() / "Library/Application Support/.oddot-feishu-device.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with exclusive(lock_path):
        if op == "feishu_cli_install":
            from . import installer

            installer.install()
            binary, version = global_cli.resolve()
            info, _ = inspect(binary, home, request)
            # Only a fresh setup may open the browser here. An existing profile
            # must be shown before any grant changes or account binding.
            if info["state"] == "setup":
                info = connect(binary, home, request, progress)
            return {"feishu": dict(info, version=version)}
        if op != "feishu_cli_connect":
            raise Problem("invalid_request")
        binary, version = global_cli.resolve()
        info = connect(binary, home, request, progress)
        return {"feishu": dict(info, version=version)}

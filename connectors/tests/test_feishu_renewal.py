"""No network, browser, Keychain access, or installed app required."""

import errno
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from oddot_connectors import auth
from oddot_connectors.feishu import FeishuConnector, Problem, oauth
from oddot_connectors.oddot import onboarding


@pytest.fixture
def profile(tmp_path, monkeypatch):
    home = tmp_path / "feishu"
    home.mkdir()
    (home / "use-token").touch()
    (home / "settings.json").write_text(
        json.dumps(
            {
                "app": "cli_fixture",
                "user": "user",
                "include": ["chat"],
                "exclude": [],
                "scope": "selected",
            }
        )
    )
    creds = {
        "mode": "oauth",
        "expires": 42,
        "app": "cli_fixture",
        "secret": "fixture-secret",
        "token": "old-access-fixture",
        "refresh_token": "old-renew-fixture",
    }

    def unexpected(*args, **kwargs):
        pytest.fail("unexpected real service")

    monkeypatch.setattr(oauth.requests, "post", unexpected)
    monkeypatch.setattr(oauth.webbrowser, "open", unexpected)
    monkeypatch.setattr(oauth, "HTTPServer", unexpected)
    monkeypatch.setattr(auth, "load", lambda *args: dict(creds))
    monkeypatch.setattr(
        auth, "save", lambda kind, profile, values: creds.update(values)
    )
    monkeypatch.setattr(onboarding, "ROOT", tmp_path)
    return home, creds


def response(status=200, **values):
    return SimpleNamespace(status_code=status, json=lambda: values)


@pytest.mark.parametrize(
    "error,expected",
    [
        ({"code": 20064, "error": "invalid_grant"}, "feishu_refresh_revoked"),
        ({"code": "20037", "error": "invalid_grant"}, "feishu_refresh_expired"),
        ({"code": 20026}, "feishu_reauth_required"),
        ({"error": "invalid_grant"}, "feishu_reauth_required"),
        ({"code": 20002}, "feishu_client_invalid"),
        ({"error": "invalid_client"}, "feishu_client_invalid"),
    ],
)
def test_terminal_rejection_is_local_and_redacted(
    profile, monkeypatch, error, expected
):
    home, credentials = profile
    before = dict(credentials)
    post = Mock(return_value=response(400, **error, error_description="fixture-secret"))
    monkeypatch.setattr(oauth.requests, "post", post)
    settings = (home / "settings.json").read_bytes()
    for _ in range(2):
        with pytest.raises(Problem, match=expected):
            FeishuConnector(home).sync()
    assert post.call_count == 1 and credentials == before
    assert not post.call_args.kwargs["allow_redirects"]
    assert (home / "settings.json").read_bytes() == settings
    assert not (home / "messages.sqlite3").exists()
    assert json.loads((home / "status.json").read_bytes())["errors"] == [expected]
    assert json.loads((home / "oauth-error.json").read_bytes()) == {
        "error": expected,
        "expires": 42,
    }
    assert not any(b"fixture-secret" in f.read_bytes() for f in home.iterdir())
    # Independent profile with its own valid token of the same age.
    second = home.parent / "other-edition" / "feishu"
    post.return_value = response(access_token="second", refresh_token="second-rt")
    assert oauth.get_token(second) == "second"
    assert post.call_count == 2
    assert not (second / "oauth-error.json").exists()


@pytest.mark.parametrize(
    "fault",
    [
        oauth.requests.Timeout("private-url"),
        response(503, error="invalid_grant"),
        response(429, code=20064),
    ],
)
def test_transient_retry_rotates_once(profile, monkeypatch, fault):
    home, credentials = profile
    post = Mock(
        side_effect=[
            fault,
            response(data={"access_token": "new", "refresh_token": "rotated"}),
        ]
    )
    monkeypatch.setattr(oauth.requests, "post", post)
    with pytest.raises(Problem, match="^feishu_oauth_network$"):
        oauth.get_token(home)
    assert not (home / "oauth-error.json").exists()
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(oauth.get_token, [home] * 10)) == ["new"] * 10
    assert post.call_count == 2 and credentials["refresh_token"] == "rotated"


def test_refresh_without_replacement_never_resends_consumed_token(profile, monkeypatch):
    home, credentials = profile
    post = Mock(return_value=response(access_token="new"))
    monkeypatch.setattr(oauth.requests, "post", post)
    assert oauth.get_token(home) == "new"
    assert credentials["refresh_token"] == ""
    assert oauth.get_token(home) == "new"
    credentials["expires"] = time.time() - 1
    with pytest.raises(Problem, match="feishu_reauth_required"):
        oauth.get_token(home)
    assert post.call_count == 1


def test_same_user_reauth_preserves_selection_and_releases_fence(profile, monkeypatch):
    home, creds = profile
    original = (home / "settings.json").read_bytes()
    post = Mock(return_value=response(400, code=20064))
    monkeypatch.setattr(oauth.requests, "post", post)
    with pytest.raises(Problem, match="feishu_refresh_revoked"):
        FeishuConnector(home).sync()

    def fake_listener(address, handler):
        assert address == ("127.0.0.1", 56330)
        return MagicMock(code="fake-one-time-code")

    monkeypatch.setattr(oauth, "HTTPServer", fake_listener)
    monkeypatch.setattr(oauth.webbrowser, "open", lambda url, new: True)
    identity = Mock(
        side_effect=[("cli_fixture", "different", ""), ("cli_fixture", "user", "")]
    )
    monkeypatch.setattr(oauth.UserTokenHTTP, "identity", identity)
    post.return_value = response(400, error="invalid_grant")
    with pytest.raises(Problem, match="feishu_oauth_code_invalid"):
        oauth.login("cli_fixture", "app-secret", home)
    post.return_value = response(access_token="new-token", refresh_token="new-refresh")
    with pytest.raises(Problem, match="account_changed"):
        oauth.login("cli_fixture", "app-secret", home)
    assert (home / "oauth-error.json").exists() and creds[
        "token"
    ] == "old-access-fixture"
    mark = home / "oauth-success.json"
    assert not mark.exists()
    begin = time.time()
    assert oauth.login("cli_fixture", "app-secret", home)["saved"]
    assert begin <= json.loads(mark.read_bytes())["time"] <= time.time()
    assert (
        not (home / "oauth-error.json").exists() and not (home / "status.json").exists()
    )
    assert (home / "settings.json").read_bytes() == original
    assert (
        oauth.get_token(home) == "new-token" and creds["refresh_token"] == "new-refresh"
    )
    assert (
        post.call_args.kwargs["json"]["redirect_uri"]
        == "http://127.0.0.1:56330/feishu/callback"
    )


def test_simultaneous_login_does_not_open_browser_or_use_other_port(
    profile, monkeypatch
):
    home, creds = profile
    occupied = Mock(side_effect=OSError(errno.EADDRINUSE, "in use"))
    monkeypatch.setattr(oauth, "HTTPServer", occupied)
    with pytest.raises(Problem, match="feishu_oauth_busy"):
        oauth.login("cli_fixture", "unshared", home)
    assert occupied.call_count == 1 and creds["token"] == "old-access-fixture"
    assert oauth.callback("/feishu/callback?state=other&code=wrong", "current") is None


@pytest.mark.parametrize(
    "reason",
    [
        *sorted(oauth.TERMINAL),
        "feishu_oauth_network",
        "feishu_oauth_busy",
        "feishu_oauth_code_invalid",
        "reader_signature_invalid",
    ],
)
def test_desktop_gets_only_safe_reason(profile, monkeypatch, capsys, reason):
    monkeypatch.setattr(onboarding, "handle", Mock(side_effect=Problem(reason)))
    source = "oddot" if reason == "reader_signature_invalid" else "feishu"
    request = json.dumps({"source": source, "operation": "inventory"}).encode()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(request)))
    assert onboarding.main() == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": reason}


def test_direct_command_batch_and_timed_receipts(profile, monkeypatch, capsys):
    from oddot_connectors import feishu
    from oddot_connectors.feishu import __main__ as command
    from oddot_connectors.oddot import reader, timing

    home, _ = profile
    post = Mock(
        return_value=response(400, code=20037, error_description="fixture-secret")
    )
    monkeypatch.setattr(oauth.requests, "post", post)
    monkeypatch.setattr(reader, "ROOT", home.parent)
    monkeypatch.setattr(feishu, "FeishuConnector", lambda: FeishuConnector(home))
    monkeypatch.setattr(command, "FeishuConnector", feishu.FeishuConnector)
    assert command.main(["sync"]) == 1
    code = "feishu_refresh_expired"
    std = capsys.readouterr()
    assert std.out == "" and json.loads(std.err) == {"errors": [code]}
    state = json.loads((home / "status.json").read_bytes())
    assert state["errors"] == [code] and state["time"] > 0
    report = reader._batch(["feishu"])
    expected = {"ok": False, "error": code}
    assert not report["ok"] and report["sources"]["feishu"] == expected
    report = timing.timed(home.parent, ["feishu"], reader.one, clock=lambda: 5400)
    assert not report["ok"] and report["sources"]["feishu"] == dict(expected, at=5400)
    assert json.loads((home.parent / "oddot/background.json").read_bytes()) == report
    assert post.call_count == 1


@pytest.mark.parametrize(
    "receipt,expected",
    [
        (b'{"errors":["feishu_refresh_revoked"]}', "feishu_refresh_revoked"),
        (b'{"errors":["sensitive"]}', "sync_failed"),
        (b'{"errors":[{"private": "secret"}]}', "sync_failed"),
        (b"invalid", "sync_failed"),
        (b" " * 4097 + b'{"errors":["feishu_refresh_revoked"]}', "sync_failed"),
    ],
)
def test_secondary_reader_whitelists_receipts(tmp_path, monkeypatch, receipt, expected):
    import subprocess

    from oddot_connectors.oddot import reader

    monkeypatch.setattr(reader, "ROOT", tmp_path)
    account = "account-feishu-2"
    folder = tmp_path / "Accounts" / account / "feishu"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_text("{}")
    run = Mock(return_value=subprocess.CompletedProcess([], 1, stderr=receipt))
    monkeypatch.setattr(subprocess, "run", run)
    report = reader._batch([account])
    assert report["sources"][account] == {"ok": False, "error": expected}
    assert run.call_args.args[0][-5:] == [
        "--account",
        account,
        "--cli",
        "feishu",
        "sync",
    ]
    assert run.call_args.kwargs["stderr"] == subprocess.PIPE


def test_onboarding_selection_and_failure_after_binding(profile, monkeypatch, capsys):
    from oddot_connectors import feishu

    home, _ = profile
    raw = (home / "settings.json").read_bytes()
    client = Mock()
    client.discover.return_value = {
        "app": "cli_fixture",
        "user": "user",
        "name": "Fixture",
        "chats": [{"chat_id": "chat", "name": "A"}, {"chat_id": "other", "name": "B"}],
    }
    monkeypatch.setattr(feishu, "FeishuConnector", lambda: client)
    selected = onboarding.inventory("feishu")
    assert not selected["dynamic"] and selected["selected"] == ["chat"]
    request = {
        "source": "feishu",
        "operation": "apply",
        "selected": ["chat"],
        "revision": selected["revision"],
    }
    client.sync.side_effect = Problem("feishu_reauth_required")
    monkeypatch.setattr(
        sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(request).encode()))
    )
    assert onboarding.main() == 1
    assert json.loads(capsys.readouterr().out) == {
        "ok": False,
        "error": "feishu_reauth_required",
    }
    client.sync.side_effect = None
    client.sync.return_value = {"errors": []}
    assert onboarding.handle(request) == {}
    client.discover.return_value["chats"].pop(0)
    with pytest.raises(RuntimeError, match="missing_scope"):
        onboarding.handle(request)
    client.bind.assert_not_called()
    assert (home / "settings.json").read_bytes() == raw


def test_verified_time_set_only_for_confirmed_account(profile, monkeypatch):
    home, _ = profile
    status = home / "status.json"
    status.write_text('{"errors":["messages:unsupported_scope"]}')
    stamp = home / "oauth-success.json"
    identity = Mock(
        side_effect=[("cli_fixture", "other", ""), ("cli_fixture", "user", "")]
    )
    monkeypatch.setattr(oauth.UserTokenHTTP, "identity", identity)
    with pytest.raises(RuntimeError, match="account_changed"):
        onboarding.social("feishu", "manual", "cli_fixture")
    assert not stamp.exists()
    begin = time.time()
    onboarding.social("feishu", "manual", "cli_fixture")
    assert begin <= json.loads(stamp.read_bytes())["time"] <= time.time()
    assert json.loads(status.read_bytes()) == {"errors": ["messages:unsupported_scope"]}
    with pytest.raises(RuntimeError, match="^feishu_cli_setup_required$"):
        onboarding.handle({"source": "feishu", "operation": "cli"})
    assert stamp.exists() and (home / "use-token").exists()


def test_inventory_failure_blocks_bad_grant_without_claiming_a_sync(
    profile, monkeypatch
):
    from oddot_connectors import feishu

    home, _ = profile
    monkeypatch.setattr(feishu, "FeishuConnector", lambda: FeishuConnector(home))
    post = Mock(return_value=response(400, error="invalid_grant"))
    monkeypatch.setattr(oauth.requests, "post", post)
    with pytest.raises(Problem, match="feishu_reauth_required"):
        onboarding.inventory("feishu")
    assert (
        json.loads((home / "oauth-error.json").read_bytes())["error"]
        == "feishu_reauth_required"
    )
    assert not (home / "status.json").exists()
    with pytest.raises(Problem, match="feishu_reauth_required"):
        FeishuConnector(home).sync()
    assert post.call_count == 1
    assert json.loads((home / "status.json").read_bytes())["errors"] == [
        "feishu_reauth_required"
    ]


@pytest.fixture
def saved_client(profile, monkeypatch):
    from oddot_connectors.oddot.vault import AppVault

    home, creds = profile
    vault = AppVault(home.parent / "connectors", Mock())
    monkeypatch.setattr(auth, "_vault", vault)
    vault.folder.mkdir(parents=True)
    ref = vault.folder / "feishu:default.ref"
    ref.write_text("a" * 32)
    return home, creds, ref


@pytest.mark.parametrize(
    "mode",
    [
        "cli",
        "manual",
        "unbound",
        "missing_secret",
        "legacy",
        "disconnected",
        "other_edition",
        "missing_vault",
        "wrong_app",
    ],
)
def test_explicit_renewal_rejects_unsupported_binding(saved_client, monkeypatch, mode):
    home, creds, ref = saved_client
    load = Mock(return_value=creds)
    monkeypatch.setattr(auth, "load", load)
    if mode == "cli":
        (home / "use-token").unlink()
    elif mode == "manual":
        creds.pop("mode")
    elif mode == "unbound":
        (home / "settings.json").unlink()
    elif mode == "missing_secret":
        creds.pop("secret")
    elif mode == "legacy":
        ref.unlink()
    elif mode == "disconnected":
        ref.write_text("off")
    elif mode == "other_edition":
        monkeypatch.setattr(onboarding, "ROOT", home.parent / "other")
    elif mode == "missing_vault":
        load.side_effect = RuntimeError("not_connected")
    elif mode == "wrong_app":
        creds["app"] = "cli_other"
    with pytest.raises(
        RuntimeError,
        match="account_changed" if mode == "wrong_app" else "feishu_client_invalid",
    ):
        onboarding.handle({"source": "feishu", "operation": "feishu_reauthorize"})
    if mode in {"cli", "unbound", "legacy", "disconnected", "other_edition"}:
        load.assert_not_called()
    assert not (home / "oauth-success.json").exists()


def test_explicit_renewal_checks_original_user_and_returns_no_credentials(
    saved_client, monkeypatch, capsys
):
    home, creds, _ = saved_client
    original = (home / "settings.json").read_bytes()
    post = Mock(return_value=response(access_token="fresh", refresh_token="renewed"))
    monkeypatch.setattr(oauth.requests, "post", post)
    monkeypatch.setattr(
        oauth, "HTTPServer", lambda *args: MagicMock(code="fake-one-time-code")
    )
    monkeypatch.setattr(oauth.webbrowser, "open", lambda url, new: True)
    identity = Mock(
        side_effect=[("cli_fixture", "wrong", ""), ("cli_fixture", "user", "")]
    )
    monkeypatch.setattr(oauth.UserTokenHTTP, "identity", identity)
    request = {
        "source": "feishu",
        "operation": "feishu_reauthorize",
        "account": "cli_ignore",
        "secret": "ignore",
    }
    with pytest.raises(Problem, match="account_changed"):
        onboarding.handle(request)
    assert creds["token"] == "old-access-fixture"
    monkeypatch.setattr(
        sys, "stdin", SimpleNamespace(buffer=io.BytesIO(json.dumps(request).encode()))
    )
    assert onboarding.main() == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True}
    assert post.call_args.kwargs["json"]["client_id"] == "cli_fixture"
    assert post.call_args.kwargs["json"]["client_secret"] == "fixture-secret"
    assert creds["token"] == "fresh" and creds["refresh_token"] == "renewed"
    assert (home / "settings.json").read_bytes() == original
    assert (home / "oauth-success.json").is_file()

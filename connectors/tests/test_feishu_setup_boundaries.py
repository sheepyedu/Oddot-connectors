"""Offline setup, account withdrawal, CLI bridge and local reader regressions."""

import fcntl
import io
import json
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from oddot_connectors import auth, feishu, runtime_env
from oddot_connectors.feishu import FeishuConnector, Problem, oauth
from oddot_connectors.feishu import __main__ as command
from oddot_connectors.feishu.query import Reader
from oddot_connectors.feishu.sync import init
from oddot_connectors.oddot import onboarding


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "feishu"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(onboarding, "ROOT", tmp_path)
    monkeypatch.setattr(runtime_env, "data_home", lambda: tmp_path)

    def forbidden(*a, **kw):
        pytest.fail("Unexpected credential, CLI or network operation")

    for name in ("load", "save", "disconnect"):
        monkeypatch.setattr(auth, name, forbidden)
    monkeypatch.setattr(oauth.requests, "post", forbidden)
    monkeypatch.setattr(oauth.webbrowser, "open", forbidden)
    monkeypatch.setattr(oauth, "HTTPServer", forbidden)
    monkeypatch.setattr(oauth.UserTokenHTTP, "_read", forbidden)
    monkeypatch.setattr(feishu.OfficialCLI, "__init__", forbidden)
    return folder


def saved(home, include):
    cfg = {
        "app": "cli_fixture",
        "user": "u",
        "include": include,
        "exclude": [],
        "scope": "selected",
    }
    (home / "settings.json").write_text(json.dumps(cfg))


def request(monkeypatch, op):
    payload = json.dumps({"source": "feishu", "operation": op}).encode()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload)))
    return onboarding.main()


def test_disconnect_cannot_acknowledge_while_sync_fetches_more_pages(home, monkeypatch):
    saved(home, ["chat"])
    (home / "use-token").touch()
    store = {"app": "cli_fixture", "token": "fixture"}

    def load(*args):
        if not store:
            raise RuntimeError("not_connected")
        return dict(store)

    monkeypatch.setattr(auth, "load", load)
    monkeypatch.setattr(auth, "disconnect", lambda *args: store.clear())
    client = FeishuConnector(home)
    removal = {"source": "feishu", "operation": "disconnect"}
    steps = []

    def read(endpoint, params):
        name = endpoint.rsplit("/", 1)[1]
        steps.append(name)
        if name == "user_info":
            return {"open_id": "u"}
        if name == "chats":
            with pytest.raises(Problem, match="^sync_busy$"):
                onboarding.handle(removal)
            assert store
            return {
                "items": [
                    {"chat_id": "chat", "chat_status": "normal", "chat_mode": "p2p"}
                ]
            }
        assert name == "messages" and store
        return {"items": []}

    monkeypatch.setattr(client.transport, "_read", read)
    assert client.sync()["errors"] == []
    assert steps == ["user_info", "chats", "messages"]
    assert onboarding.handle(removal) == {}
    assert not store and (home / "use-token").exists()
    with pytest.raises(RuntimeError, match="^not_connected$"):
        client.sync()
    assert len(steps) == 3


def test_missing_chat_can_be_removed_but_never_silently_or_reselected(
    home, monkeypatch
):
    saved(home, ["kept", "left"])
    before = (home / "settings.json").read_bytes()
    client = Mock()
    client.discover.return_value = {
        "app": "cli_fixture",
        "user": "u",
        "name": "Me",
        "chats": [{"chat_id": "kept", "name": "A"}, {"chat_id": "new", "name": "C"}],
    }
    client.sync.return_value = {"errors": []}
    monkeypatch.setattr(feishu, "FeishuConnector", lambda: client)
    snapshot = onboarding.inventory("feishu")
    assert snapshot["selected"] == ["kept"] and snapshot["unavailableCount"] == 1
    assert (home / "settings.json").read_bytes() == before
    data = {"revision": snapshot["revision"], "selected": ["kept", "left"]}
    with pytest.raises(RuntimeError, match="^missing_scope$"):
        onboarding.apply("feishu", data)
    client.bind.assert_not_called()
    data["selected"] = ["kept"]
    assert onboarding.apply("feishu", data) == {}
    client.bind.assert_called_once_with(include=["kept"], exclude=[])


def browser(monkeypatch, refresh):
    monkeypatch.setattr(oauth, "HTTPServer", lambda *args: MagicMock(code="fixture"))
    monkeypatch.setattr(oauth.webbrowser, "open", lambda *args, **kw: True)
    body = {"access_token": "new", "expires_in": 7200}
    if refresh is not None:
        body["refresh_token"] = refresh
    post = Mock(return_value=SimpleNamespace(status_code=200, json=lambda: body))
    monkeypatch.setattr(oauth.requests, "post", post)
    monkeypatch.setattr(
        oauth.UserTokenHTTP, "identity", lambda _: ("cli_fixture", "u", "Me")
    )


@pytest.mark.parametrize("refresh", [None, "", "  "])
def test_browser_grant_requires_offline_access_before_replacing_binding(
    home, monkeypatch, refresh
):
    browser(monkeypatch, refresh)
    (home / "global-cli.json").write_text("{}")
    (home / "oauth-error.json").write_text("{}")
    with pytest.raises(Problem, match="^feishu_token_error$"):
        oauth.login("cli_fixture", "secret", home)
    assert not (home / "oauth-success.json").exists()
    assert not (home / "use-token").exists()
    assert (home / "global-cli.json").is_file() and (
        home / "oauth-error.json"
    ).is_file()


@pytest.mark.parametrize("method", ["token", "oauth"])
def test_cli_markers_cleared_only_after_token_binding_succeeds(
    home, monkeypatch, method
):
    saved(home, ["chat"])
    browser(monkeypatch, "renewed")
    markers = [home / "global-cli.json", home / "cli-disconnected"]
    for path in markers:
        path.touch()
    save = Mock(side_effect=RuntimeError("keychain_write_failed"))
    monkeypatch.setattr(auth, "save", save)

    def bind():
        if method == "oauth":
            return oauth.login("cli_fixture", "secret", home)
        return onboarding.social("feishu", "manual", "cli_fixture")

    with (
        FeishuConnector(home, transport=object()).locked(),
        pytest.raises(Problem, match="^sync_busy$"),
    ):
        bind()
    save.assert_not_called()
    with pytest.raises(RuntimeError, match="^keychain_write_failed$"):
        bind()
    assert all(path.exists() for path in markers)
    assert not (home / "use-token").exists()
    save.side_effect = None
    bind()
    assert all(not path.exists() for path in markers)
    assert (home / "use-token").exists() and (home / "oauth-success.json").exists()
    if method == "oauth":
        oauth.login("cli_fixture", "secret", home, bound_user="u")
        assert save.call_args.args[-1]["refresh_token"] == "renewed"


@pytest.mark.parametrize("method", ["oauth", "token"])
@pytest.mark.parametrize("uid", ["ou_样本", None, "", " ", 17])
def test_setup_receipt_only_uses_verified_identity_before_chat_selection(
    home, monkeypatch, method, uid
):
    from oddot_connectors.feishu import cli_setup

    browser(monkeypatch, "renewed")
    monkeypatch.setattr(
        oauth.UserTokenHTTP, "identity", lambda _: ("cli_fixture", uid, "Me")
    )
    save = Mock()
    monkeypatch.setattr(auth, "save", save)
    receipt = home / "oauth-success.json"

    def connect():
        if method == "oauth":
            return oauth.login("cli_fixture", "secret", home)
        return onboarding.handle(
            {
                "source": "feishu",
                "operation": "token",
                "account": "cli_fixture",
                "secret": "fixture",
                "stamp": "caller-provided",
            }
        )

    if uid != "ou_样本":
        with pytest.raises(Problem, match="^login_required$"):
            connect()
        save.assert_not_called()
        assert not receipt.exists() and not (home / "use-token").exists()
        return
    connect()
    assert not (home / "settings.json").exists()
    marker = json.loads(receipt.read_bytes())
    assert set(marker) == {"time", "stamp"}
    assert marker["stamp"] == cli_setup.fingerprint("cli_fixture", uid)
    assert marker["stamp"] != cli_setup.fingerprint("cli_other", uid)
    assert marker["stamp"] != cli_setup.fingerprint("cli_fixture", "another")
    for app, user, state in (
        ("cli_fixture", uid, "ready"),
        ("cli_other", uid, "changed"),
        ("cli_fixture", "another", "changed"),
    ):
        profile = {"name": "work", "brand": "feishu", "appId": app}
        status = {
            "appId": app,
            "brand": "feishu",
            "identities": {
                "user": {
                    "available": True,
                    "openId": user,
                    "scope": " ".join(cli_setup.SCOPES),
                }
            },
        }
        monkeypatch.setattr(cli_setup, "run", Mock(side_effect=[[profile], status]))
        info, _ = cli_setup.inspect("fixture", home, {})
        assert info["state"] == state
        assert (home / "use-token").exists()
    monkeypatch.setattr(auth, "disconnect", Mock())
    onboarding.handle({"source": "feishu", "operation": "disconnect"})
    assert not receipt.exists()


@pytest.mark.parametrize("marker", ["global-cli.json", "cli-disconnected"])
def test_stale_reader_cannot_use_previous_token_after_cli_switch(
    home, monkeypatch, marker
):
    saved(home, ["chat"])
    (home / "use-token").touch()
    load = Mock(return_value={"app": "cli_fixture", "token": "previous"})
    monkeypatch.setattr(auth, "load", load)
    client = FeishuConnector(home)
    (home / marker).touch()
    (home / "use-token").unlink()
    with pytest.raises(Problem, match="^account_changed$"):
        client.sync()
    load.assert_called_once_with("feishu", "default")


def test_local_commands_do_not_resolve_the_transport(home, monkeypatch, capsys):
    (home / "use-token").touch()
    with sqlite3.connect(home / "messages.sqlite3") as db:
        init(db, "u")
    monkeypatch.setattr(command, "Reader", lambda: Reader(home))
    for op in ("status", "chats", "search"):
        assert command.main([op]) == 0
        assert json.loads(capsys.readouterr().out) is not None
    do_auth = Mock(return_value={"success": True})
    monkeypatch.setattr(command.service, "auth", do_auth)
    assert command.main(["logout"]) == 0
    do_auth.assert_called_once_with("logout")


@pytest.mark.parametrize("op", ["login", "logout", "init"])
def test_legacy_auth_commands_cannot_mutate_global_profile(
    home, monkeypatch, capsys, op
):
    monkeypatch.setattr(command.service, "DEFAULT_HOME", home)
    binding = home / "global-cli.json"
    binding.write_text('{"profile":"fixture","user":"u","app":"cli_test"}')
    assert command.main([op]) == 1
    assert json.loads(capsys.readouterr().err) == {
        "errors": ["feishu_cli_setup_required"]
    }
    assert binding.exists() and not (home / "paused").exists()


@pytest.mark.parametrize("operation", sorted(onboarding.FEISHU_CLI_OPERATIONS))
def test_cli_progress_is_flushed_before_final_receipt(home, monkeypatch, operation):
    class Out(io.StringIO):
        def flush(self):
            self.flushed = self.getvalue()
            super().flush()

    output = Out()
    monkeypatch.setattr(sys, "stdout", output)
    event = {"event": "verification", "phase": "login"}

    def handle(data, folder, progress):
        assert data["operation"] == operation and folder == home
        with (home.parent / "setup.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print("private CLI output", file=sys.stderr)
        print("private CLI output")
        progress(event)
        assert json.loads(output.flushed) == event
        return {"feishu": {"ready": True}}

    adapter = SimpleNamespace(handle=handle, PUBLIC_ERRORS={"cli_network"})
    monkeypatch.setattr(feishu, "cli_setup", adapter, raising=False)
    assert request(monkeypatch, operation) == 0
    assert [json.loads(s) for s in output.flushed.splitlines()] == [
        event,
        {"ok": True, "feishu": {"ready": True}},
    ]


@pytest.mark.parametrize(
    "reason,expected", [("cli_network", "cli_network"), ("private", "RuntimeError")]
)
def test_cli_failure_is_allowlisted(home, monkeypatch, capsys, reason, expected):
    adapter = SimpleNamespace(
        handle=Mock(side_effect=RuntimeError(reason)), PUBLIC_ERRORS={"cli_network"}
    )
    monkeypatch.setattr(feishu, "cli_setup", adapter, raising=False)
    assert request(monkeypatch, "feishu_cli_connect") == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": expected}


@pytest.mark.parametrize(
    "marker", ["global-cli.json", "settings.json", "cli-disconnected"]
)
def test_standard_disconnect_of_cli_only_detaches_local_binding(
    home, monkeypatch, marker
):
    (home / marker).write_text("{}")

    def disconnect(folder):
        assert folder == home
        with (
            (home.parent / "setup.lock").open("a") as lock,
            pytest.raises(BlockingIOError),
        ):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with oauth.binding_lock(home):
            (home / "cli-disconnected").touch()

    adapter = SimpleNamespace(disconnect=Mock(side_effect=disconnect))
    monkeypatch.setattr(feishu, "cli_setup", adapter, raising=False)
    assert request(monkeypatch, "disconnect") == 0
    adapter.disconnect.assert_called_once_with(home)
    assert not (home / "use-token").exists()


def test_device_login_bridge_preserves_existing_binding_until_confirmation(
    home, monkeypatch, capsys
):
    from oddot_connectors.feishu import cli_setup

    (home / "use-token").touch()
    monkeypatch.setattr(cli_setup.global_cli, "resolve", lambda: ("fixture", "1.0"))
    profile = {"appID": "cli_test", "profile": "test"}
    monkeypatch.setattr(
        cli_setup,
        "inspect",
        Mock(
            side_effect=[
                ({**profile, "state": "login"}, set()),
                ({**profile, "state": "ready", "stamp": "verified"}, set()),
            ]
        ),
    )
    url = "https://accounts.feishu.cn/oauth/fixture"
    run = Mock(side_effect=[{"device_code": "private", "verification_url": url}, None])
    monkeypatch.setattr(cli_setup, "run", run)
    assert request(monkeypatch, "feishu_cli_connect") == 0
    output = capsys.readouterr()
    assert "private" not in output.out and output.err == ""
    event, result = (json.loads(line) for line in output.out.splitlines())
    assert event == {"phase": "login", "page": url}
    assert result["ok"] and result["feishu"]["state"] == "ready"
    assert (home / "use-token").exists() and not (home / "global-cli.json").exists()


@pytest.mark.parametrize("operation", ["disconnect", "feishu_cli_disconnect"])
def test_cli_unbind_is_local_and_cannot_interrupt_a_running_sync(
    home, monkeypatch, capsys, operation
):
    from oddot_connectors.feishu import cli_setup

    monkeypatch.setattr(
        cli_setup, "run", Mock(side_effect=AssertionError("external logout"))
    )
    binding = home / "global-cli.json"
    binding.write_text('{"profile":"fixture","user":"u","app":"cli_test"}')
    with FeishuConnector(home, transport=object()).locked():
        assert request(monkeypatch, operation) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "sync_busy"
    assert binding.exists() and not (home / "cli-disconnected").exists()
    assert request(monkeypatch, operation) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert not binding.exists() and (home / "cli-disconnected").exists()
    cli_setup.run.assert_not_called()

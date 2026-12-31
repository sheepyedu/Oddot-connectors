"""Offline acceptance of the default Feishu connector (no real keychain or CLI)."""

import concurrent.futures
import hashlib
import io
import json
import sqlite3
import tarfile
import threading
from contextlib import closing

import pytest

from oddot_connectors.feishu import (
    FeishuConnector,
    OfficialCLI,
    Problem,
    cli_setup,
    global_cli,
    installer,
)
from oddot_connectors.feishu.transport import SCOPES
from oddot_connectors.oddot import timing


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ODDOT_DATA_HOME", str(tmp_path))
    (tmp_path / "feishu").mkdir()
    (tmp_path / "oddot").mkdir()
    return tmp_path


@pytest.mark.parametrize("minutes", [5, 20])
def test_full_day_schedule_replay(root, minutes):
    (root / "oddot/timing-v1.json").write_text(
        json.dumps({"feishu": {"minutes": minutes, "enabled": True}})
    )
    calls = []

    def execute(source):
        calls.append(t)
        return {"ok": len(calls) % 7 != 0}

    for minute in range(1440):
        t = 1800000000 + 60 * minute
        timing.timed(root, ["feishu", "feishu"], execute, clock=lambda t=t: t)
    assert calls == [1800000000 + i * 60 for i in range(0, 1440, minutes)]


class Burst:
    def __init__(self):
        self.barrier = threading.Event()
        self.ready = threading.Event()
        self.revision = 0

    def identity(self):
        return "cli_fixture", "ou_user", "Name"

    def get(self, path, **params):
        if path == "chats":
            self.ready.set()
            assert self.barrier.wait(15)
            idx = int(params.get("page_token", 0))
            return {
                "items": [
                    {
                        "chat_id": f"oc_{i}",
                        "chat_mode": "group" if i % 3 == 0 else "p2p",
                        "name": f"测试组{i}",
                        "chat_status": "normal",
                    }
                    for i in range(idx, idx + 100)
                ],
                "has_more": idx < 200,
                "page_token": str(idx + 100),
            }
        if path.endswith("/members"):
            return {"items": [{"member_id": "ou_peer", "name": "李四"}]}
        assert path == "messages"
        chat = params["container_id"]
        idx = int(params.get("page_token", 0))
        return {
            "items": [
                {
                    "message_id": f"om_{chat}_{i}",
                    "chat_id": chat,
                    "create_time": str(1797652800000 + i),
                    "update_time": str(1797652800000 + i + self.revision),
                    "msg_type": "text",
                    "sender": {"id": "ou_peer"},
                    "body": {
                        "content": json.dumps(
                            {
                                "text": f"中文 / English 🚲\n\t<> {i} "
                                + ("长消息" * 1500 if i == 7 else "")
                            }
                        )
                    },
                }
                for i in range(idx, idx + 25)
            ],
            "has_more": idx == 0,
            "page_token": "25",
        }


def test_concurrent_sync_and_large_replay(root):
    # 300 conversations, 15,000 messages, paged history and 16 callers sharing one source.
    api = Burst()
    folder = root / "feishu"
    (folder / "settings.json").write_text(
        json.dumps(
            {
                "app": "cli_fixture",
                "user": "ou_user",
                "include": [],
                "exclude": [],
                "scope": "all",
            }
        )
    )

    def pull():
        return FeishuConnector(folder, transport=api).sync()

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
        first = executor.submit(pull)
        assert api.ready.wait(5)
        try:
            others = [executor.submit(pull) for _ in range(15)]
            for task in others:
                with pytest.raises(Problem, match="sync_busy"):
                    task.result(timeout=5)
        finally:
            api.barrier.set()
        a = first.result(timeout=120)
    assert not a["errors"] and a["total"] == a["new"] == 15000 and a["chats"] == 300
    b = pull()
    assert not b["errors"] and b["total"] == 15000 and b["new"] == 0
    with closing(sqlite3.connect(folder / "messages.sqlite3")) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        assert db.execute("select count(distinct chat) from messages").fetchone() == (
            300,
        )
        assert db.execute(
            "select count(*) from messages where text like '%English%'"
        ).fetchone() == (15000,)


@pytest.mark.parametrize(
    "case",
    [
        "mismatch",
        "messages denied",
        "timeout",
        "success",
        "old all",
        "revoked",
        "raced",
    ],
)
def test_migration_validates_api_before_switch(root, monkeypatch, case):
    home = root / "feishu"
    use = home / "use-token"
    use.touch()
    settings = home / "settings.json"
    settings.write_text(
        json.dumps(
            {
                "app": "a",
                "user": "u",
                "include": [] if case == "old all" else ["c"],
                "exclude": [],
            }
        )
    )
    calls = []

    def run(binary, args, **kw):
        if args == ["profile", "list"]:
            return [{"name": "legacy", "appId": "a", "brand": "feishu"}]
        if args[2] == "auth":
            return {
                "appId": "a",
                "brand": "feishu",
                "identities": {
                    "user": {
                        "available": True,
                        "openId": "u",
                        "scope": " ".join(SCOPES),
                    }
                },
            }
        return {
            "identity": "user",
            "brand": "feishu",
            "onBehalfOf": {"openId": "other" if case == "mismatch" else "u"},
            "appId": "a",
        }

    def get(self, path, **kwargs):
        calls.append(path)
        if case == "timeout":
            raise TimeoutError
        if case == "revoked":
            raise Problem("login_required")
        if path == "chats" and not kwargs.get("page_token"):
            return {"items": [], "has_more": True, "page_token": "p2"}
        if path == "chats":
            return {"items": [{"chat_status": "normal", "chat_id": "c"}]}
        if case in ("messages denied", "old all"):
            raise Problem("missing_scope")
        if case == "raced":
            settings.write_text("{}")
        assert kwargs["container_id"] == "c" and kwargs["page_size"] == 1
        return {"items": []}

    monkeypatch.setattr(cli_setup, "run", run)
    monkeypatch.setattr(OfficialCLI, "get", get)
    monkeypatch.setattr(global_cli, "resolve", lambda: ("/fixture", "1"))
    req = {
        "operation": "feishu_cli_connect",
        "purpose": "chat",
        "profile": "legacy",
        "stamp": cli_setup.fingerprint("a", "u"),
    }
    if case == "success":
        assert cli_setup.handle(req, home, None)["feishu"]["state"] == "connected"
        assert calls == ["chats", "chats", "messages"] and not use.exists()
        assert global_cli.binding(home)["user"] == "u"
    else:
        with pytest.raises(Problem):
            cli_setup.handle(req, home, None)
        assert use.exists() and not (home / global_cli.BINDING).exists()


@pytest.mark.parametrize(
    "url",
    [
        "http://open.feishu.cn",
        "https://accounts.feishu.cn.evil.invalid",
        "https://accounts.feishu.cn@evil.invalid",
        "file:///tmp/a",
        "https://open.feishu.cn:8443",
        "https://wrong.feishu.cn",
        "https://open.feishu.cn\\@evil.invalid",
        "https://open.feishu.cn/\nx",
    ],
)
def test_allowlist(url):
    with pytest.raises(Problem):
        cli_setup.page(url, "setup")


@pytest.mark.parametrize("bad", ["hash", "link", "ok"])
def test_installer_checks_bytes(root, monkeypatch, bad):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as z:
        member = tarfile.TarInfo("lark-cli")
        member.size = 4
        if bad == "link":
            member.type = tarfile.SYMTYPE
            member.linkname = "elsewhere"
        z.addfile(member, io.BytesIO(b"test"))
    monkeypatch.setattr(installer, "architecture", lambda: "arm64")
    monkeypatch.setattr(installer, "download", lambda arch: data.getvalue())
    if bad != "hash":
        monkeypatch.setitem(
            installer.DIGESTS, "arm64", hashlib.sha256(data.getvalue()).hexdigest()
        )
    target = global_cli.managed_directory() / "lark-cli"
    if bad == "ok":
        installer.install()
        assert target.read_bytes() == b"test" and target.stat().st_mode & 0o777 == 0o700
    else:
        with pytest.raises(Problem):
            installer.install()
        assert not target.exists()


@pytest.mark.parametrize("operation", ["init", "login", "logout"])
def test_legacy_commands_cannot_revoke_linked_login(root, monkeypatch, operation):
    from oddot_connectors.feishu import service

    folder = root / "feishu"
    monkeypatch.setattr(service, "DEFAULT_HOME", folder)
    binding = folder / global_cli.BINDING
    binding.write_text('{"profile":"work","app":"cli_a","user":"u"}')
    with pytest.raises(Problem, match="feishu_cli_setup_required"):
        service.auth(operation)
    assert binding.exists() and not (folder / "paused").exists()


def test_no_profiles_cannot_silently_replace_existing_oauth(root, monkeypatch):
    home = root / "feishu"
    (home / "settings.json").write_text('{"app":"cli_demo","user":"u","include":["A"]}')
    (home / "use-token").touch()
    monkeypatch.setattr(cli_setup, "run", lambda *a: [])
    assert cli_setup.inspect("cli", home, {"purpose": "chat"})[0]["state"] == "changed"
    with pytest.raises(Problem, match="account_changed"):
        cli_setup.inspect("cli", home, {"purpose": "chat", "newProfile": True})


def test_profile_resolution_never_falls_back(root, monkeypatch):
    a, b = root / "old", root / "current"
    info = {"executable": global_cli.executable_id(b)}
    monkeypatch.setattr(global_cli, "candidates", lambda: [a, b])
    assert global_cli.bound_executable(info) == str(b)
    monkeypatch.setattr(global_cli, "candidates", lambda: [a])
    with pytest.raises(Problem, match="install_cli_first"):
        global_cli.bound_executable(info)


def test_sync_in_progress_waits_and_checks_revision(root, monkeypatch):
    home = root / "feishu"
    phases = []
    for revoke in [False, True]:
        start = cli_setup.revision(home)
        lock = FeishuConnector(home, transport=object()).locked()
        lock.__enter__()

        def complete(_delay, lock=lock, revoke=revoke):
            lock.__exit__(None, None, None)
            if revoke:
                (home / "cli-disconnected").touch()

        monkeypatch.setattr(cli_setup.time, "sleep", complete)
        if revoke:
            with (
                pytest.raises(Problem, match="account_changed"),
                cli_setup.deferred_commit(home, start, phases.append),
            ):
                pytest.fail("obsolete binding was committed")
        else:
            with (
                cli_setup.deferred_commit(home, start, phases.append),
                pytest.raises(Problem, match="sync_busy"),
                FeishuConnector(home, transport=object()).locked(),
            ):
                pytest.fail("did not hold sync lock")
    assert phases == [{"phase": "sync_wait"}] * 2


def test_plain_refresh_preserves_media_coverage(root, monkeypatch):
    state = {"bound": True, "state": "ready", "stamp": "verified", "profile": "demo"}
    monkeypatch.setattr(cli_setup, "inspect", lambda *args: (state, set(SCOPES)))
    home = root / "feishu"
    marker = home / "oauth-success.json"
    marker.write_text('{"time":1}')
    before = marker.stat().st_mtime_ns
    assert (
        cli_setup.connect("stub", home, {"stamp": "verified"}, None)["state"]
        == "connected"
    )
    assert marker.stat().st_mtime_ns == before


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ('{"error":{"code":234002,"message":"PRIVATE"}}', "permission_denied"),
        ('{"error":{"code":429}}', "resource_unavailable"),
        ('{"error":{"code":404}}', "http_404"),
        ('{"error":{"code":500}}', "resource_unavailable"),
        ("file too large", "response_size"),
        ("not-json PRIVATE", "resource_unavailable"),
    ],
)
def test_cli_resource_diagnostics_are_bounded_and_redacted(root, response, expected):
    folder = root / "feishu"
    exe = folder / "lark-cli"
    exe.write_text("#!/bin/sh\nprintf '%s' '" + response + "' >&2\nexit 1\n")
    exe.chmod(0o700)
    with pytest.raises(Problem) as err:
        OfficialCLI(folder).resource("om_1", "img_1", "image")
    assert str(err.value) == expected


def test_cli_bootstrap_never_creates_bytecode_in_signed_python():
    from oddot_connectors.feishu.transport import bounded_cli

    args = bounded_cli(["/fixture/lark-cli"], 1024)
    assert "-B" in args[1 : args.index("-c")]

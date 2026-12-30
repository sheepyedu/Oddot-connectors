"""Exercise both connector processes under one synthetic macOS account."""

import json
import os
import plistlib
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1]


def _exercise(name, other):
    # Only import inside the new process, as in the app's isolated Python runner.
    from oddot_connectors import (
        accounts,
        auth,
        codex,
        codex_remote,
        core,
        detached,
        filter_gate,
        just_press_record,
        local_agents,
        oddot,
        oddot_pulse,
        runtime_env,
        wechat_local,
        whatsapp,
    )
    from oddot_connectors.browser import engine as browser
    from oddot_connectors.browser import service as browser_jobs
    from oddot_connectors.codex import service as codex_jobs
    from oddot_connectors.feishu import service as feishu_jobs
    from oddot_connectors.feishu import transport as feishu
    from oddot_connectors.github import engine as github
    from oddot_connectors.github import service as github_jobs
    from oddot_connectors.local_agents import service as agent_jobs
    from oddot_connectors.messages import engine as messages
    from oddot_connectors.messages import service as message_jobs
    from oddot_connectors.oddot import migration, onboarding, service, vault
    from oddot_connectors.whatsapp import service as whatsapp_jobs
    from oddot_connectors.x import engine as x
    from oddot_connectors.x import native

    home = Path.home()
    default = name == "codex"
    root = (
        home / "Library/Application Support/Oddot" if default else home / "Custom Data"
    )
    bundle = "local.oddot.desktop" if default else "local.oddot.desktop.deepseek"
    keys = "local.oddot" if default else "test.secrets.ds"
    jobs = "local.oddot" if default else "test.jobs.ds"
    assert (
        accounts.root()
        == runtime_env.data_home()
        == root
        == oddot.ROOT
        == onboarding.ROOT
    )
    assert oddot.BUNDLE == service.BUNDLE == bundle
    assert runtime_env.FILTER_PORT == (47890 if default else 47891)
    assert auth.SERVICE == vault.LEGACY == keys + ".connectors.v1"
    assert vault.SERVICE == keys + ".connectors.v2"
    assert native.HOST == jobs + ".x" and native.MANIFEST.name == jobs + ".x.json"
    assert feishu.OfficialCLI().cli[-1] == ("oddot" if default else "oddot-deepseek")
    roots = {
        "connectors": core.ROOT,
        "browser": browser.HOME,
        "codex": codex.HOME,
        "codex-remote": codex_remote.HOME,
        "messages": messages.HOME,
        "whatsapp": whatsapp.HOME,
        "local_agents": local_agents.HOME,
        "x": x.HOME,
        "wechat": wechat_local.STATE,
        "just-press-record": just_press_record.HOME,
        "oddot-pulse": oddot_pulse.HOME,
        "github": github.HOME,
        "feishu": feishu.DEFAULT_HOME,
    }
    for source, folder in roots.items():
        assert folder == root / source, source
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "owner").write_text(name)
    store = core.Store()
    assert store.path == root / "connectors/records.sqlite3"

    agents = home / "Library/LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    labels = []
    for source, module in {
        "connector": service,
        "browser": browser_jobs,
        "messages": message_jobs,
        "whatsapp": whatsapp_jobs,
        "codex": codex_jobs,
        "local_agents": agent_jobs,
        "feishu": feishu_jobs,
        "github": github_jobs,
    }.items():
        label = f"{jobs}.{source}.sync"
        assert module.LABEL == label
        path = module.AGENT if hasattr(module, "AGENT") else module.PLIST
        assert path == agents / (label + ".plist")
        labels.append(label)
    for module in (codex_jobs, agent_jobs):
        env = module.config()["EnvironmentVariables"]
        assert runtime_env.environment().items() <= env.items()
    plan = service.plan(["usage"] if default else ["calendar"])
    if default:
        assert "EnvironmentVariables" not in plan
    else:
        assert plan["EnvironmentVariables"] == runtime_env.environment()
    with service.AGENT.open("xb") as f:
        plistlib.dump(plan, f)

    # These detached consumers must still work with -I -S and no checkout on
    # sys.path. Exercise the native messaging receiver without opening Chrome.
    for source in ("codex", "local_agents", "feishu", "github"):
        runner = root / source / "runner"
        detached.stage_runner(runner, source)
        subprocess.run(
            [sys.executable, "-I", "-S", "-B", runner / "reader.pyz", source, "--help"],
            check=True,
            capture_output=True,
            cwd=runner,
            timeout=5,
            env={"HOME": str(home), **runtime_env.environment()},
        )
    x.Engine().bind(name, ["post"])
    installed = native.install()
    assert native.HOST in (Path(installed["extension"]) / "worker.js").read_text()
    assert native.check()["account"] == name
    resources = root / "helper"
    resources.mkdir()
    detached.helper_archive(
        resources / "reader.pyz",
        ("messages/__init__.py", "messages/engine.py"),
        "from oddot_connectors.messages.engine import HOME\nprint(HOME)\n",
    )
    actual = subprocess.check_output(
        [sys.executable, "-I", "-S", "-B", resources / "reader.pyz"],
        env={"HOME": str(home)},
        cwd=resources,
        text=True,
        timeout=5,
    )
    assert actual.strip() == str(messages.HOME)
    with message_jobs.AGENT.open("xb") as f:
        plistlib.dump(
            {
                "Label": message_jobs.LABEL,
                "StartInterval": 1200,
                "ProgramArguments": ["/usr/bin/open", "-gjW", str(message_jobs.APP)],
            },
            f,
        )
    service.launch = lambda action, label: (
        action == "print" and label.endswith("/" + message_jobs.LABEL)
    )
    assert migration.inspect("messages")[0] == message_jobs.AGENT

    # One fake keychain shared by both processes. Force the same account and
    # nonce so a global service name collision cannot be masked by UUIDs.
    class Keychain:
        def set_password(self, service, account, value):
            with (home / (service + "-" + account)).open("x") as f:
                f.write(value)

        def get_password(self, service, account):
            return (home / (service + "-" + account)).read_text()

    vault.secrets.token_hex = lambda n: "1" * (n * 2)
    credentials = vault.AppVault(core.ROOT, Keychain())
    credentials.save("gmail", "default", {"owner": name})
    folder = root / "filter"
    folder.mkdir()
    (folder / "config-v1.json").write_text(
        json.dumps(
            {
                "enabled": True,
                "enabled_sources": ["gmail"],
                "policy_version": "p1",
            }
        )
    )
    rows = [{"id": "same", "updated": "1"}]
    keep = "1" if default else "0"

    def decide(headers, body):
        return {
            "X-Batch": "same",
            "X-Policy": "p1",
            "X-Keep": keep,
        }, body if default else b""

    expected = (rows, set()) if default else ([], {"same"})
    assert filter_gate.apply_filter(root, "gmail", rows, transport=decide) == expected
    assert (folder / "decisions-v1.sqlite3").is_file()
    assert filter_gate.root_for(github.HOME) == root
    assert filter_gate.configured(root / "Accounts/account-gmail-2", "gmail")

    # Both readers must be alive and have completed their writes before reading back.
    (home / (name + ".ready")).touch()
    deadline = time.monotonic() + 10
    while not (home / (other + ".ready")).exists():
        assert time.monotonic() < deadline, "other process did not reach the barrier"
        time.sleep(0.02)
    assert credentials.load("gmail", "default") == {"owner": name}
    assert service.scheduled() == (["usage"] if default else ["calendar"])
    assert all((folder / "owner").read_text() == name for folder in roots.values())
    assert (
        filter_gate.apply_filter(
            root, "gmail", rows, transport=lambda *_: pytest.fail("cache miss")
        )
        == expected
    )
    return [
        *map(str, roots.values()),
        *labels,
        vault.SERVICE,
        vault.LEGACY,
        str(folder),
        str(native.MANIFEST),
        installed["origin"],
        *[str(m.APP) for m in (message_jobs, browser_jobs, whatsapp_jobs, service)],
    ]


def test_parallel_namespaces(tmp_path):
    def run(name, other):
        env = {
            "HOME": str(tmp_path),
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(PACKAGE),
        }
        if name != "codex":
            env.update(
                ODDOT_DATA_HOME=str(tmp_path / "Custom Data"),
                ODDOT_BUNDLE_ID="local.oddot.desktop.deepseek",
                ODDOT_KEYCHAIN_PREFIX="test.secrets.ds",
                ODDOT_LAUNCHD_PREFIX="test.jobs.ds",
            )
        result = subprocess.run(
            [sys.executable, __file__, name, other],
            env=env,
            cwd=tmp_path,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert result.returncode == 0, result.stderr
        return set(json.loads(result.stdout))

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(run, "codex", "deepseek")
        b = pool.submit(run, "deepseek", "codex")
        assert a.result().isdisjoint(b.result())


@pytest.mark.parametrize(
    "key", ["ODDOT_KEYCHAIN_PREFIX", "ODDOT_LAUNCHD_PREFIX", "ODDOT_BUNDLE_ID"]
)
@pytest.mark.parametrize(
    "bad", ["", ".", "..", "x..y", "../other", "/nested", "a\nb", "a\x7fb", "a $b"]
)
def test_invalid_namespace(tmp_path, key, bad):
    result = subprocess.run(
        [sys.executable, "-c", "from oddot_connectors import runtime_env"],
        env={"HOME": str(tmp_path), "PYTHONPATH": str(PACKAGE), key: bad},
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0 and "ValueError: invalid " + key in result.stderr
    assert not (tmp_path / "Library").exists()


@pytest.mark.parametrize(
    "bad", ["", "/", "relative", "../escape", "/a/../b", "/a\nb", "/a\x7fb", "/a\\b"]
)
def test_invalid_home(monkeypatch, bad):
    from oddot_connectors import runtime_env

    monkeypatch.setenv("ODDOT_DATA_HOME", bad)
    with pytest.raises(ValueError, match="ODDOT_DATA_HOME"):
        runtime_env.data_home()


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(_exercise(*sys.argv[1:])))

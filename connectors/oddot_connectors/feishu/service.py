"""macOS background runner. Only the standalone stdlib module is staged."""

import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import detached, runtime_env
from .transport import DEFAULT_HOME, SCOPES, OfficialCLI, Problem

LABEL = runtime_env.sync_label("feishu")
DOMAIN = f"gui/{os.getuid()}"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def install_cli(binary):
    source = Path(binary).expanduser().resolve()
    if not source.is_file() or not os.access(source, os.X_OK):
        raise Problem("missing_binary")
    DEFAULT_HOME.mkdir(parents=True, mode=0o700, exist_ok=True)
    dest = DEFAULT_HOME / "lark-cli"
    if dest.exists():
        raise Problem("already_installed")
    with tempfile.TemporaryDirectory(dir=DEFAULT_HOME) as tmp:
        target = Path(tmp) / "lark-cli"
        shutil.copyfile(source, target)
        target.chmod(0o700)
        subprocess.run([str(target), "--version"], check=True)
        os.replace(target, dest)
    return {"installed": True}


def auth(action):
    # A linked profile may be shared by other desktop tools. Legacy commands
    # must never replace its grants or revoke the user's external login.
    from . import global_cli
    if (DEFAULT_HOME / global_cli.BINDING).exists():
        raise Problem("feishu_cli_setup_required")
    cli = OfficialCLI()
    if not Path(cli.cli[0]).is_file():
        raise Problem("install_cli_first")
    if action == "init":
        if (DEFAULT_HOME / "settings.json").exists():
            raise Problem("already_bound")
        cmd = [
            cli.cli[0],
            "config",
            "init",
            "--new",
            "--name",
            runtime_env.FEISHU_PROFILE,
            "--brand",
            "feishu",
            "--lang",
            "zh",
        ]
    elif action == "login":
        cmd = [*cli.cli, "auth", "login", "--scope", " ".join(SCOPES)]
    else:
        pause()
        cmd = [*cli.cli, "auth", "logout"]
    subprocess.run(cmd, cwd=DEFAULT_HOME, check=True)
    return {"action": action, "success": True}


def loaded():
    return (
        subprocess.run(
            ["launchctl", "print", DOMAIN + "/" + LABEL],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def stop():
    if loaded():
        subprocess.run(["launchctl", "bootout", DOMAIN + "/" + LABEL], check=True)


def pause():
    DEFAULT_HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    (DEFAULT_HOME / "paused").touch(mode=0o600)
    stop()
    return {"paused": True}


def resume():
    if not PLIST.exists():
        raise Problem("deploy_first")
    (DEFAULT_HOME / "paused").unlink(missing_ok=True)
    if not loaded():
        subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST)], check=True)
    return {"paused": False, "loaded": loaded()}


def deploy():
    if not (DEFAULT_HOME / "settings.json").is_file():
        raise Problem("bind_first")
    runner = DEFAULT_HOME / "runner"
    stop()
    detached.stage_runner(runner, "feishu")
    data = {
        "Label": LABEL,
        "ProgramArguments": [
            sys._base_executable,
            "-I",
            "-S",
            "-B",
            str(runner / "reader.pyz"),
            "feishu",
            "sync",
        ],
        "WorkingDirectory": str(runner),
        "StartInterval": 1200,
        "RunAtLoad": True,
        "ProcessType": "Background",
        "EnvironmentVariables": {
            **runtime_env.environment(),
            "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(Path.home()),
        },
    }
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=PLIST.parent, delete=False) as f:
        plistlib.dump(data, f)
    os.replace(f.name, PLIST)
    if (DEFAULT_HOME / "paused").exists():
        return {"paused": True, "loaded": False}
    return resume()

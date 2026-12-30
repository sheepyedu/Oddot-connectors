"""One macOS per-user job. Background uses a fixed installed copy of this package."""

import json
import os
import plistlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .. import detached, runtime_env
from .api import Problem, gh_path
from .engine import HOME, Engine

LABEL = runtime_env.sync_label("github")
DOMAIN = f"gui/{os.getuid()}"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def loaded():
    return not subprocess.run(
        ["launchctl", "print", DOMAIN + "/" + LABEL], capture_output=True, check=False
    ).returncode


def stop():
    if loaded():
        subprocess.run(["launchctl", "bootout", DOMAIN + "/" + LABEL], check=True)


def pause():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    (HOME / "paused").touch(mode=0o600)
    stop()
    return {"paused": True}


def deploy():
    if not (HOME / "settings.json").exists():
        raise Problem("bind_first")
    use_token = (HOME / "use-token").exists()
    gh = gh_path()
    if not use_token and not Path(gh).is_file():
        raise Problem("install_gh")
    runner = HOME / "runner"
    with Engine().locked():
        stop()
        detached.stage_runner(runner, "github")
        env_path = (
            "/usr/bin:/bin:/usr/sbin:/sbin"
            if use_token and not Path(gh).is_file()
            else str(Path(gh).parent) + ":/usr/bin:/bin:/usr/sbin:/sbin"
        )
        data = {
            "Label": LABEL,
            "ProgramArguments": [
                sys._base_executable,
                "-I",
                "-S",
                "-B",
                str(runner / "reader.pyz"),
                "github",
                "sync",
                "--background",
            ],
            "StartInterval": 1200,
            "RunAtLoad": True,
            "ProcessType": "Background",
            "WorkingDirectory": str(runner),
            "EnvironmentVariables": {
                **runtime_env.environment(),
                "HOME": str(Path.home()),
                "PATH": env_path,
            },
        }
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=PLIST.parent, delete=False) as f:
            plistlib.dump(data, f)
        os.replace(f.name, PLIST)
        (HOME / "paused").unlink(missing_ok=True)
    subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST)], check=True)
    return {"loaded": loaded(), "interval": 1200}


def verify():
    if not loaded() or (HOME / "paused").exists():
        raise Problem("background_inactive")
    path = HOME / "background.json"
    before = path.stat().st_mtime_ns if path.exists() else None
    subprocess.run(["launchctl", "kickstart", DOMAIN + "/" + LABEL], check=True)
    for _ in range(960):
        time.sleep(0.25)
        if path.exists() and path.stat().st_mtime_ns != before:
            d = json.loads(path.read_text())
            return {
                "verified": bool(d.get("selected"))
                and d.get("selected") == d.get("succeeded")
                and not d["errors"],
                **d,
            }
    raise Problem("background_timeout")


def disconnect(purge=False):
    pause()
    c = Engine()
    with c.locked():
        PLIST.unlink(missing_ok=True)
        c.settings.unlink(missing_ok=True)
        for name in ("background.json", "status.json"):
            (HOME / name).unlink(missing_ok=True)
        if purge:
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(str(c.db) + suffix).unlink(missing_ok=True)
    return {"disconnected": True, "cache_present": c.db.exists()}

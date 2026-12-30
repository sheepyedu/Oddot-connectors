"""Local-only launchd runner. No remote aliases or remote schedule are stored."""

import json
import os
import plistlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .. import detached, runtime_env
from . import HOME, CodexConnector

LABEL = runtime_env.sync_label("codex")
AGENT = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
DOMAIN = f"gui/{os.getuid()}"
SIGNAL = HOME / "background.json"
PAUSED = HOME / "paused"


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def local_run():
    if PAUSED.exists():
        return {"paused": True}
    report = {"started": time.time_ns(), "host": "local", "ok": False}
    try:
        sync = CodexConnector().sync("local")
        report.update(
            ok=True, threads=sync["status"]["threads"], updated=sync["status"]["at"]
        )
        return report
    finally:
        atomic(SIGNAL, json.dumps(report).encode())


def launch(*args, check=True):
    return subprocess.run(
        ["/bin/launchctl", *args], capture_output=True, check=check, timeout=20
    )


def loaded():
    return launch("print", DOMAIN + "/" + LABEL, check=False).returncode == 0


def stop():
    if loaded():
        launch("bootout", DOMAIN + "/" + LABEL)


def pause():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    PAUSED.touch(mode=0o600)
    stop()
    return {"local_paused": True}


def config():
    return {
        "Label": LABEL,
        "ProgramArguments": [
            str(Path(sys._base_executable).resolve()),
            "-I",
            "-S",
            "-B",
            str(HOME / "runner/reader.pyz"),
            "codex",
            "local-refresh",
        ],
        "WorkingDirectory": str(HOME / "runner"),
        "RunAtLoad": True,
        "StartInterval": 1200,
        "ProcessType": "Background",
        "EnvironmentVariables": {
            "HOME": str(Path.home()),
            "PATH": "/usr/bin:/bin",
            **runtime_env.environment(),
        },
    }


def deploy():
    if sys.platform != "darwin" or not CodexConnector().status()["indexed"]:
        raise RuntimeError("sync_local_first")
    runner = HOME / "runner"
    if AGENT.exists() and plistlib.loads(AGENT.read_bytes()).get(
        "WorkingDirectory"
    ) != str(runner):
        raise RuntimeError("label_conflict")
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    stop()
    detached.stage_runner(runner, "codex")
    atomic(AGENT, plistlib.dumps(config()))
    PAUSED.unlink(missing_ok=True)
    launch("bootstrap", DOMAIN, str(AGENT))
    return {"local_scheduled": loaded(), "interval": 1200, "remote_scheduled": False}


def verify():
    if PAUSED.exists() or not loaded():
        raise RuntimeError("not_running")
    start = time.time_ns()
    launch("kickstart", DOMAIN + "/" + LABEL)
    for _ in range(180):
        if SIGNAL.is_file():
            info = json.loads(SIGNAL.read_bytes())
            if info["started"] >= start:
                if not info["ok"] or info["host"] != "local":
                    raise RuntimeError("background_failed")
                return info
        time.sleep(0.25)
    raise RuntimeError("background_timeout")

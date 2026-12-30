"""Build an isolated, fixed-entry helper for macOS users. No TCC changes."""

import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import detached, runtime_env
from .engine import HOME, MessagesConnector, Problem

LABEL = runtime_env.sync_label("messages")
APP = runtime_env.helper_app("Messages")
AGENT = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
DOMAIN = "gui/" + str(os.getuid())
BUNDLE = runtime_env.LAUNCHD_PREFIX + ".messages.reader"
HERE = Path(__file__).parent


def build():
    if APP.exists():
        raise Problem("helper_already_exists")
    APP.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=APP.parent) as tmp:
        app = Path(tmp) / APP.name
        dst = app / "Contents/MacOS"
        dst.mkdir(parents=True)
        resources = app / "Contents/Resources"
        resources.mkdir()
        detached.helper_archive(
            resources / "reader.pyz",
            ("messages/__init__.py", "messages/engine.py"),
            "from oddot_connectors.messages.engine import MessagesConnector\nMessagesConnector().sync()\n",
        )
        main = HERE / "Helper.swift"
        (app / "Contents/Info.plist").write_bytes(
            plistlib.dumps(
                {
                    "CFBundleExecutable": "OddotMessages",
                    "OddotPython": sys._base_executable,
                    "CFBundleIdentifier": BUNDLE,
                    "CFBundleName": "Oddot Messages",
                    "CFBundleDisplayName": "Oddot Messages",
                    "CFBundleVersion": "1",
                    "CFBundlePackageType": "APPL",
                    "LSUIElement": True,
                    "CFBundleShortVersionString": "0.1.0",
                }
            )
        )
        subprocess.run(
            ["/usr/bin/swiftc", "-O", str(main), "-o", str(dst / "OddotMessages")],
            check=True,
        )
        subprocess.run(
            [
                "/usr/bin/codesign",
                "--force",
                "--sign",
                "-",
                "--identifier",
                BUNDLE,
                str(app),
            ],
            check=True,
        )
        subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", str(app)], check=True
        )
        app.rename(APP)
    return {"app": str(APP)}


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
    AGENT.unlink(missing_ok=True)
    return {"paused": True}


def deploy():
    if not APP.exists():
        raise Problem("build_first")
    if not (HOME / "settings.json").is_file():
        raise Problem("not_bound")
    stop()
    AGENT.parent.mkdir(exist_ok=True)
    plist = {
        "Label": LABEL,
        "ProgramArguments": ["/usr/bin/open", "-gjW", str(APP)],
        "StartInterval": 1200,
        "RunAtLoad": True,
        "ProcessType": "Background",
    }
    with tempfile.NamedTemporaryFile(dir=AGENT.parent, delete=False) as f:
        plistlib.dump(plist, f)
    os.replace(f.name, AGENT)
    (HOME / "paused").unlink(missing_ok=True)
    subprocess.run(["launchctl", "bootstrap", DOMAIN, str(AGENT)], check=True)
    return {"loaded": loaded(), "interval": 1200}


def disconnect(purge=False):
    pause()
    c = MessagesConnector()
    with c.locked():
        AGENT.unlink(missing_ok=True)
        c.settings.unlink(missing_ok=True)
        if purge:
            for p in (
                c.db,
                c.state,
                *(Path(str(c.db) + s) for s in ["-wal", "-shm", "-journal"]),
            ):
                p.unlink(missing_ok=True)
    return {"disconnected": True, "cache_present": c.db.exists()}


def check_background():
    import time

    c = MessagesConnector()
    if not loaded() or c.paused.exists():
        raise Problem("background_inactive")
    before = c.state.stat().st_mtime_ns if c.state.exists() else None
    subprocess.run(["launchctl", "kickstart", DOMAIN + "/" + LABEL], check=True)
    for _ in range(120):
        time.sleep(0.25)
        if c.state.exists() and c.state.stat().st_mtime_ns != before:
            import json

            data = json.loads(c.state.read_text())
            result = {
                "verified": not data.get("error"),
                "error": data.get("error"),
                "attempt": data.get("last_attempt"),
            }
            from .engine import write_json

            write_json(c.home / "background.json", result)
            return result
    raise Problem("background_timeout")

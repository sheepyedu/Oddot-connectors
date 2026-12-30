"""Length-framed Chrome Native Messaging receiver. No socket or web server."""

import base64
import hashlib
import json
import os
import pkgutil
import shlex
import shutil
import struct
import sys
import tempfile
from pathlib import Path

from .. import detached, runtime_env
from .engine import HOME, Engine, Problem, atomic

HOST = runtime_env.LAUNCHD_PREFIX + ".x"
MANIFEST = (
    Path.home()
    / "Library/Application Support/Google/Chrome/NativeMessagingHosts"
    / f"{HOST}.json"
)
EXT = Path(__file__).resolve().parent / "extension"

# The public key identifies the unpacked Chrome extension. Keep the original
# Codex origin, and give the second installation its own extension identity.
SECONDARY_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAvV5UY2m727Bm4dXW2PeIdVy8mS1/"
    "lLIf0PFJoQe2YO05W5fGne/z/Aaqk2O2rsSfotRrxjlXXK57xPz5dUM0KlVWE0ZhFRF/EdAP"
    "SR5bWupVrrfN0eSAH/ZnQPPeHxObwcDlHztiuaKib7DX++nUh6TkUsbEUTc+TilFUwedG5ob"
    "nIkRC+YQejh+HvbLAmP/LDz4UfW6r/06S+msGx+ss4pziEjTyj9n+Q5UrN50zeK+cGDFCovR"
    "ySjcZuS3T8mJrFtjNKDQs5hypgv3IK4qhJhPWt6CztSAagvXGb8sTkET/xwiZsmQsLy+w4n8"
    "vq4QXDizthgOUkSd3Yv1YODadQIDAQAB"
)


def _manifest():
    manifest = json.loads((EXT / "manifest.json").read_text())
    if runtime_env.BUNDLE_ID != runtime_env.DEFAULT_BUNDLE_ID:
        manifest["key"] = SECONDARY_KEY
    return manifest


def origin():
    if runtime_env.BUNDLE_ID == runtime_env.DEFAULT_BUNDLE_ID:
        # Only Codex may consult the legacy ID bundled for existing receivers.
        try:
            marker = pkgutil.get_data(__package__, "legacy_origin.txt")
        except OSError:
            marker = None
        if marker:
            return marker.decode("ascii").strip()
        key = _manifest()["key"]
    else:
        key = SECONDARY_KEY
    pub = base64.b64decode(key, validate=True)
    ident = "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(pub).hexdigest()[:32])
    return "chrome-extension://" + ident + "/"


def install():
    Engine().settings()
    if MANIFEST.exists():
        old = json.loads(MANIFEST.read_text())
        if old.get("path") != str(HOME / "receive"):
            raise Problem("host_conflict")
    folder = HOME / "runtime/x"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    detached.stage_runner(folder, "x")
    extension = folder / "extension"
    shutil.copytree(EXT, extension, dirs_exist_ok=True)
    (extension / "manifest.json").write_text(json.dumps(_manifest()))
    worker = extension / "worker.js"
    script_body = worker.read_text()
    worker.write_text(
        "const HOST = " + json.dumps(HOST) + ";\n" + script_body.split("\n", 1)[1]
    )
    exe = HOME / "receive"
    settings = "".join(
        f"export {key}={shlex.quote(value)}\n"
        for key, value in runtime_env.environment().items()
    )
    script = (
        "#!/bin/sh\nset -eu\numask 077\n"
        + settings
        + "exec "
        + shlex.quote(sys._base_executable)
        + " -I -B -S "
        + shlex.quote(str(folder / "reader.pyz"))
        + ' x "$@"\n'
    )
    bundle = next(
        (
            x
            for x in Path(__file__).resolve().parents
            if x.suffix == ".app" and (x / "Contents/MacOS/Oddot").exists()
        ),
        None,
    )
    if bundle:
        binary = bundle / "Contents/MacOS/Oddot"
        script = (
            "#!/bin/sh\nset -eu\numask 077\nexec "
            + shlex.quote(str(binary))
            + ' --connector --x-receiver "$@"\n'
        )
    with tempfile.NamedTemporaryFile("w", dir=HOME, delete=False) as f:
        f.write(script)
        os.fchmod(f.fileno(), 0o700)
    os.replace(f.name, exe)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    atomic(
        MANIFEST,
        {
            "name": HOST,
            "description": "Oddot X local receiver",
            "path": str(exe),
            "type": "stdio",
            "allowed_origins": [origin()],
        },
    )
    return {
        "registered": True,
        "extension": str(folder / "extension"),
        "origin": origin(),
    }


def frame(data):
    raw = json.dumps(data).encode()
    return struct.pack("=I", len(raw)) + raw


def main():
    os.umask(0o077)
    if len(sys.argv) < 2 or sys.argv[1] != origin():
        return 1
    try:
        n = struct.unpack("=I", sys.stdin.buffer.read(4))[0]
        if n > 512000:
            return 1
        result = Engine().receive(json.loads(sys.stdin.buffer.read(n)))
    except Exception as exc:  # noqa: BLE001 - never echo user data
        result = {
            "ok": False,
            "error": str(exc) if isinstance(exc, Problem) else "invalid_request",
        }
    sys.stdout.buffer.write(frame(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())


def check():
    import subprocess

    if not MANIFEST.exists():
        raise Problem("not_installed")
    data = json.loads(MANIFEST.read_text())
    if data.get("allowed_origins") != [origin()] or data.get("path") != str(
        HOME / "receive"
    ):
        raise Problem("host_conflict")
    raw = subprocess.check_output(
        [str(HOME / "receive"), origin()], input=frame({"op": "probe"}), timeout=10
    )
    status = json.loads(raw[4:])
    if not status.get("ok"):
        raise Problem("unbound_host")
    return {
        "receiver": True,
        "account": status["account"],
        "paused": status["paused"],
        "kinds": status["kinds"],
    }

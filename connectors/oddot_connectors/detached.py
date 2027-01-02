"""Package fixed-purpose legacy readers with the same imports as the desktop."""

import os
import tempfile
import zipfile
from pathlib import Path

from . import runtime_env

BASE = Path(__file__).resolve().parent
SHARED = ("runtime_env.py", "filter_gate.py", "hooks.py")


def stage_runner(folder, source):
    """An isolated Python process has neither the checkout nor site-packages."""
    members = [
        "__init__.py",
        *SHARED,
        "accounts.py",
        "detached.py",
        "oddot/__init__.py",
        "oddot/timing.py",
        "messages/__init__.py",
        "messages/engine.py",
    ]
    if source == "feishu":
        members.extend(["media.py", "media_queue.py"])
    members.extend(f"{source}/{path.name}" for path in (BASE / source).glob("*.py"))
    if source in ("codex", "local_agents"):
        members.append("session_lookup.py")
        if source == "codex":
            members.extend(["local_agents/__init__.py", "local_agents/sources.py"])
        else:
            members.extend(["codex/__init__.py", "codex/reader.py"])
    module = "native" if source == "x" else "__main__"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        archive = Path(tmp) / "reader.pyz"
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as z:
            for member in members:
                z.write(BASE / member, "oddot_connectors/" + member)
            if source == "x":
                from .x.native import origin

                z.writestr("oddot_connectors/x/legacy_origin.txt", origin())
            z.writestr(
                "__main__.py",
                f"import sys\nif sys.argv.pop(1) != {source!r}: raise SystemExit(64)\n"
                f"from oddot_connectors.{source}.{module} import main\nsys.exit(main())\n",
            )
        archive.chmod(0o600)
        os.replace(archive, folder / archive.name)


def helper_archive(path, members, entry):
    """The signed helper owns the launch settings even when opened via Finder.

    Keep the shared modules next to the zipapp in the signed Resources directory.
    No caller-provided import path or code enters the reader.
    """
    support = path.parent / "shared"
    support.mkdir(mode=0o700)
    for member in SHARED:
        (support / member).write_bytes((BASE / member).read_bytes())
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        for name in ("__init__.py", *members):
            z.write(BASE / name, "oddot_connectors/" + name)
        z.writestr(
            "__main__.py",
            "import os, sys, oddot_connectors\nfrom pathlib import Path\n"
            "oddot_connectors.__path__.append(str(Path(sys.argv[0]).parent / 'shared'))\n"
            f"os.environ.update({runtime_env.environment()!r})\n" + entry,
        )

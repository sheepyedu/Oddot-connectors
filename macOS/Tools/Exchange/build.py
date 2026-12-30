"""Reproduce all built-in catalog definitions and helper kits without accessing any user profile."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import zipfile
from pathlib import Path

from server import IDS, encoded, index_v2

HERE = Path(__file__).resolve().parent
GUIDES = HERE.parents[1] / "Resources/SourceGuides"
IMAGES = HERE.parents[1] / "Resources/GuideImages"
KITS = HERE / "kits"
PINS = HERE.parents[1] / "Oddot/SourceDigests.swift"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def definition(source):
    # The client consumes the Chinese and English guides under these wire keys.
    src_dir = GUIDES / source
    if src_dir.is_symlink():
        raise ValueError(f"Symlink guide directory rejected for {source}")
    zh_path = src_dir / "zh-Hans-human.md"
    en_path = src_dir / "en-human.md"
    if zh_path.is_symlink() or en_path.is_symlink():
        raise ValueError(f"Symlink guide file rejected for {source}")
    zh, en = zh_path.read_text(encoding="utf-8"), en_path.read_text(encoding="utf-8")
    title, scope, _ = zh.split("\n\n", 2)
    if not title.startswith("# ") or not 1 <= len(title[2:]) <= 60 or not 1 <= len(scope) <= 90:
        raise ValueError(f"Bad catalog header for {source}")
    body = dict(format="oddot.connector.v1", id="hub-" + source, name=title[2:],
                scope=scope, guide=zh, agent=en)
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _write_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes, executable: bool = False):
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3  # Unix permissions preserved on macOS Archive Utility / unzip
    mode = 0o100755 if executable else 0o100644
    info.external_attr = (mode & 0xFFFF) << 16
    zf.writestr(info, data)


def kit_archive(source: str, def_bytes: bytes) -> bytes:
    """Build a deterministic ZIP guide+helper kit containing byte-identical connector.json."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_zip_entry(zf, "connector.json", def_bytes, executable=False)
        guide_dir = GUIDES / source
        if guide_dir.is_dir() and not guide_dir.is_symlink():
            for src_name, dst_name in (
                ("zh-Hans-human.md", "README.md"),
                ("en-human.md", "README-en.md"),
                ("zh-Hans-agent.md", "AGENT-README.md"),
                ("en-agent.md", "AGENT-README-en.md"),
            ):
                p = guide_dir / src_name
                if p.is_file() and not p.is_symlink():
                    # Rewrite relative repo paths so embedded diagrams & real screenshots render locally when unzipped.
                    text = p.read_text(encoding="utf-8").replace("](../../GuideImages/", "](GuideImages/")
                    _write_zip_entry(zf, dst_name, text.encode("utf-8"), executable=False)
        img_dir = IMAGES / source
        if img_dir.is_dir() and not img_dir.is_symlink():
            for img in sorted(img_dir.iterdir()):
                if img.is_symlink() or not img.is_file():
                    continue
                if img.suffix.lower() not in (".svg", ".png"):
                    continue
                _write_zip_entry(zf, f"GuideImages/{source}/{img.name}", img.read_bytes(), executable=False)
        kit_dir = KITS / source
        if kit_dir.is_dir() and not kit_dir.is_symlink():
            for path in sorted(kit_dir.rglob("*")):
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(kit_dir).as_posix()
                if rel in ("connector.json", "README.md", "README-en.md", "AGENT-README.md", "AGENT-README-en.md") or rel.startswith("."):
                    continue
                is_exec = path.suffix == ".command" or bool(path.stat().st_mode & 0o111)
                _write_zip_entry(zf, rel, path.read_bytes(), executable=is_exec)
    return buf.getvalue()


def build(output=None, update_pins=False):
    definitions = {source: definition(source) for source in IDS}
    # Refresh only the reviewed digest table. Never rotate a signing identity here.
    current = PINS.read_text(encoding="utf-8")
    header, marker, _ = current.partition("let sourceDigests = [\n")
    if not marker or "let sourceSigningPublicKey =" not in header:
        raise ValueError("Missing catalog signing configuration")
    expected = header + marker + "".join(
        f'    "{key}": "{hashlib.sha256(buf).hexdigest()}",\n'
        for key, buf in definitions.items()
    ) + "]\n"
    if update_pins:
        PINS.write_text(expected, encoding="utf-8")
    elif expected != current:
        raise SystemExit("Catalog pins differ. Review the definitions, then run build.py --update-pins.")
    if output is not None:
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name in ("server.py", "site.css", "site.js", "index.html"):
            shutil.copyfile(HERE / name, output / name)
        sums = []
        for key, data in definitions.items():
            (output / f"{key}.json").write_bytes(data)
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {key}.json")
            zip_bytes = kit_archive(key, data)
            (output / f"{key}.zip").write_bytes(zip_bytes)
            sums.append(f"{hashlib.sha256(zip_bytes).hexdigest()}  {key}.zip")
        # Copy optional bundled v2 community packages (skipping symlinks)
        bundled_v2 = HERE / "community-v2"
        if bundled_v2.is_dir() and not bundled_v2.is_symlink():
            dst_v2 = output / "community-v2"
            dst_v2.mkdir(mode=0o700, exist_ok=True)
            for p in sorted(bundled_v2.iterdir()):
                if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
                    shutil.copyfile(p, dst_v2 / p.name)
        # Emit Open Connector Platform v2 static catalog alongside v1 files (SHA256SUMS.txt format preserved)
        v2_catalog = index_v2(base_dir=output, include_store=False)
        (output / "index-v2.json").write_bytes(encoded(v2_catalog))
        (output / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print("Verified", len(definitions), "Oddot connector definitions and client pins")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stage", type=Path, help="New, empty destination for the service and public definitions")
    mode.add_argument("--update-pins", action="store_true", help="Refresh the reviewed client's digest table")
    args = parser.parse_args()
    build(args.stage, args.update_pins)

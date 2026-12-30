#!/usr/bin/env python3
"""Deterministic .oddotpkg packager, optional Ed25519 signer, and index-v2.json publisher.

Python 3.9+ standard library only (optional Ed25519 signing uses `cryptography` when installed
or falls back to system `openssl pkeyutl`). Matches oddot_connector.py pack bit-for-bit.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ci_audit  # noqa: E402

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SKIP_DIR_NAMES = frozenset({".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".venv"})
SKIP_FILE_NAMES = frozenset({".DS_Store", "Thumbs.db"})
SKIP_SUFFIXES = frozenset({".pyc", ".pyo", ".oddotpkg"})
DEFAULT_BASE_URL = "https://syhy.work/oddot-connectors/"
DEFAULT_REGISTRY_REPO = "https://github.com/sheepyedu/Oddot-connectors"
# ASN.1 PKCS#8 DER prefix for a raw 32-byte Ed25519 private key seed
ED25519_PKCS8_PREFIX = bytes.fromhex("302e020100300506032b657004220420")


def _write_zip_entry(zf: zipfile.ZipFile, arcname: str, data: bytes, executable: bool = False) -> None:
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    mode = 0o100755 if executable else 0o100644
    info.external_attr = (mode & 0xFFFF) << 16
    zf.writestr(info, data, compresslevel=9)


def pack_oddotpkg(connector_dir: Path) -> bytes:
    """Pack a validated connector directory into a byte-deterministic .oddotpkg ZIP archive."""
    if connector_dir.is_symlink() or not connector_dir.is_dir():
        raise ValueError(f"Connector directory must be a non-symlink directory: {connector_dir}")
    root = connector_dir.resolve()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        files: list[tuple[str, Path]] = []
        for dirpath, dirnames, filenames in os.walk(connector_dir, followlinks=False):
            dp = Path(dirpath)
            clean_dirs: list[str] = []
            for d in sorted(dirnames):
                sub = dp / d
                if sub.is_symlink():
                    raise ValueError(f"Refusing to pack symlink directory: {sub}")
                if d.startswith(".") or d in SKIP_DIR_NAMES:
                    continue
                clean_dirs.append(d)
            dirnames[:] = clean_dirs
            for fname in sorted(filenames):
                if fname.startswith(".") or fname in SKIP_FILE_NAMES:
                    continue
                fpath = dp / fname
                if fpath.is_symlink():
                    raise ValueError(f"Refusing to pack symlink: {fpath}")
                if fpath.suffix.lower() in SKIP_SUFFIXES:
                    continue
                fpath.resolve().relative_to(root)
                rel = fpath.relative_to(connector_dir).as_posix()
                files.append((rel, fpath))

        files.sort(key=lambda pair: pair[0])
        for rel, fpath in files:
            if rel == "manifest.json":
                obj = json.loads(fpath.read_text(encoding="utf-8"))
                data = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n"
                _write_zip_entry(zf, rel, data, executable=False)
            else:
                is_exec = (
                    rel.startswith("adapter/")
                    or fpath.suffix in (".command", ".sh")
                    or bool(fpath.stat().st_mode & 0o111)
                )
                _write_zip_entry(zf, rel, fpath.read_bytes(), executable=is_exec)
    return buf.getvalue()


def _normalize_ed25519_key(raw_key_text: str) -> tuple[bytes | None, bytes]:
    """Return (raw_32_bytes_or_None, pem_bytes) from PEM, base64, or hex key input."""
    text = raw_key_text.strip()
    if "BEGIN PRIVATE KEY" in text:
        return None, (text + "\n").encode("ascii")
    try:
        decoded = base64.b64decode(text, validate=True)
        if b"BEGIN PRIVATE KEY" in decoded:
            return None, decoded
        if len(decoded) == 32:
            der = ED25519_PKCS8_PREFIX + decoded
            b64_der = base64.encodebytes(der).decode("ascii")
            pem = f"-----BEGIN PRIVATE KEY-----\n{b64_der}-----END PRIVATE KEY-----\n".encode("ascii")
            return decoded, pem
    except Exception:
        pass
    if len(text) == 64:
        try:
            seed = bytes.fromhex(text)
            der = ED25519_PKCS8_PREFIX + seed
            b64_der = base64.encodebytes(der).decode("ascii")
            pem = f"-----BEGIN PRIVATE KEY-----\n{b64_der}-----END PRIVATE KEY-----\n".encode("ascii")
            return seed, pem
        except ValueError:
            pass
    raise ValueError("Unsupported Ed25519 signing key format (provide PEM, base64 32-byte seed, or 64-hex seed)")


def sign_ed25519(payload: bytes, raw_key_text: str) -> str:
    """Sign raw bytes with Ed25519 and return standard Base64 signature."""
    seed, pem = _normalize_ed25519_key(raw_key_text)
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        if seed is not None:
            key = Ed25519PrivateKey.from_private_bytes(seed)
        else:
            key = load_pem_private_key(pem, password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError("Provided PEM key is not an Ed25519 private key")
        return base64.b64encode(key.sign(payload)).decode("ascii")
    except ImportError:
        pass

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        key_file = tmp_path / "key.pem"
        in_file = tmp_path / "payload.bin"
        sig_file = tmp_path / "payload.sig"
        key_file.write_bytes(pem)
        os.chmod(key_file, 0o600)
        in_file.write_bytes(payload)
        proc = subprocess.run(
            ["openssl", "pkeyutl", "-sign", "-inkey", str(key_file), "-rawin", "-in", str(in_file), "-out", str(sig_file)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"openssl Ed25519 signing failed: {proc.stderr.strip()}")
        return base64.b64encode(sig_file.read_bytes()).decode("ascii")


def build_registry(
    connectors_dir: Path,
    output_dir: Path,
    *,
    base_url: str = DEFAULT_BASE_URL,
    registry_repo: str = DEFAULT_REGISTRY_REPO,
    only: list[str] | None = None,
    signing_key: str | None = None,
    allow_official: bool = False,
) -> dict[str, Any]:
    """Audit all connectors, pack .oddotpkg files, emit index-v2.json and SHA256SUMS.txt."""
    base = base_url.rstrip("/") + "/"
    dirs = ci_audit.discover_connectors(connectors_dir)
    if only:
        wanted = set(only)
        dirs = [d for d in dirs if d.name in wanted]
        missing = wanted - {d.name for d in dirs}
        if missing:
            raise SystemExit(f"Requested connector(s) not found: {sorted(missing)}")

    packages_dir = output_dir / "packages"
    packages_dir.mkdir(parents=True, exist_ok=True)

    entries: list[dict[str, Any]] = []
    checksums: list[str] = []

    for cdir in dirs:
        audit = ci_audit.audit_connector(cdir, allow_official=allow_official)
        if not audit["passed"]:
            details = "\n".join(f"  - {e}" for e in audit["errors"])
            raise SystemExit(f"Audit failed for {cdir.name}:\n{details}")

        pkg_bytes = pack_oddotpkg(cdir)
        pkg_sha = hashlib.sha256(pkg_bytes).hexdigest()
        pkg_rel = f"packages/{cdir.name}.oddotpkg"
        pkg_out = output_dir / pkg_rel
        pkg_out.write_bytes(pkg_bytes)
        checksums.append(f"{pkg_sha}  {pkg_rel}")

        sig_b64: str | None = None
        if signing_key:
            sig_b64 = sign_ed25519(pkg_bytes, signing_key)
            (output_dir / f"{pkg_rel}.sig").write_text(sig_b64 + "\n", encoding="ascii")

        meta = audit["summary"]
        cid = meta["id"]
        pkg_url = f"{base}{pkg_rel}"
        entry: dict[str, Any] = {
            "id": cid,
            "name": meta["name"],
            "nameEn": meta["nameEn"],
            "scope": meta["scope"],
            "scopeEn": meta["scopeEn"],
            "version": meta["version"],
            "format": "oddot.connector.v2",
            "runtime": meta["runtime"],
            "trustTier": meta["trustTier"],
            "category": meta["category"],
            "author": meta["author"],
            "license": meta["license"],
            "thirdParty": True,
            "hasOddotPkg": True,
            "hasKit": False,
            "packagePath": pkg_rel,
            "packageUrl": pkg_url,
            "sha256": pkg_sha,
            "permissions": meta["permissions"],
            "tools": meta["tools"],
            "estimatedClicks": meta["estimatedClicks"],
            "quickSteps": meta["quickSteps"],
            "quickStepsEn": meta.get("quickStepsEn") or meta["quickSteps"],
            "hasQuickHtml": False,
            "installDeepLink": f"oddot://connector/install?id={quote(cid, safe='')}&market=oddot",
        }
        if meta.get("minAppVersion"):
            entry["minAppVersion"] = meta["minAppVersion"]
        if meta.get("repoUrl"):
            entry["repoUrl"] = meta["repoUrl"]
        if meta.get("portalUrl"):
            entry["portalUrl"] = meta["portalUrl"]
        if sig_b64:
            entry["signature"] = sig_b64

        # Export optional sanitized static minimal guide.html
        manifest_obj = json.loads((cdir / "manifest.json").read_text(encoding="utf-8"))
        quick_html = ci_audit.find_quick_html(cdir, manifest_obj)
        if quick_html is not None:
            html_bytes = quick_html.read_bytes()
            html_rel = f"packages/{cdir.name}.guide.html"
            (output_dir / html_rel).write_bytes(html_bytes)
            checksums.append(f"{hashlib.sha256(html_bytes).hexdigest()}  {html_rel}")
            entry["hasQuickHtml"] = True
            entry["guideHtmlPath"] = html_rel
            entry["guideHtmlUrl"] = f"{base}{html_rel}"

        entries.append(entry)

    catalog = {
        "format": "oddot.catalog.v2",
        "schemaVersion": 2,
        "registry": "oddot-community",
        "baseUrl": base,
        "registryRepo": registry_repo,
        "connectors": entries,
    }
    catalog_bytes = json.dumps(catalog, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    (output_dir / "index-v2.json").write_bytes(catalog_bytes)
    checksums.append(f"{hashlib.sha256(catalog_bytes).hexdigest()}  index-v2.json")

    checksums.sort(key=lambda line: line.split("  ", 1)[1])
    (output_dir / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    return catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connectors-dir", type=Path, default=Path("connectors"))
    parser.add_argument("--output", type=Path, required=True, help="Output directory for packages and index-v2.json")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--registry-repo", default=DEFAULT_REGISTRY_REPO)
    parser.add_argument("--only", action="append", default=[], help="Pack only specific connector ID(s)")
    parser.add_argument("--signing-key-env", default="ODDOT_REGISTRY_SIGNING_KEY")
    parser.add_argument("--signing-key-file", type=Path, default=None)
    parser.add_argument("--require-signature", action="store_true")
    parser.add_argument("--allow-official", action="store_true")
    args = parser.parse_args(argv)

    signing_key: str | None = None
    if args.signing_key_file is not None:
        signing_key = args.signing_key_file.read_text(encoding="utf-8")
    elif os.environ.get(args.signing_key_env):
        signing_key = os.environ[args.signing_key_env]

    if args.require_signature and not signing_key:
        raise SystemExit(f"Missing required Ed25519 signing key (${args.signing_key_env})")

    catalog = build_registry(
        args.connectors_dir,
        args.output,
        base_url=args.base_url,
        registry_repo=args.registry_repo,
        only=args.only or None,
        signing_key=signing_key,
        allow_official=args.allow_official,
    )
    signed_label = "signed" if signing_key else "unsigned"
    print(f"Built {len(catalog['connectors'])} community connector package(s) ({signed_label}) into {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

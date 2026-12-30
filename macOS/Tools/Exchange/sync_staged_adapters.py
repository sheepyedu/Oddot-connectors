#!/usr/bin/env python3
"""Deterministically bundle all staged_adapters/batch_*.py modules into connector_sources.py.

Pure Python 3.12 stdlib only. Zero exec(), zero third-party packages, 100% idempotent.
Rewrites only the region between:
    # >>> BEGIN STAGED ADAPTERS
    # <<< END STAGED ADAPTERS
in macOS/Resources/OddotID/connector_sources.py.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import os
import sys
import tempfile
import tokenize
from pathlib import Path

BEGIN_MARKER = "# >>> BEGIN STAGED ADAPTERS"
END_MARKER = "# <<< END STAGED ADAPTERS"

REPO_ROOT = Path(__file__).resolve().parents[3]
STAGED_DIR = REPO_ROOT / "macOS/Tools/Exchange/staged_adapters"
TARGET_FILE = REPO_ROOT / "macOS/Resources/OddotID/connector_sources.py"

# Internal risk-classifier hooks exported by specific staged batches for call-time MCP enforcement.
EXTRA_INTERNAL_EXPORTS: dict[str, tuple[str, ...]] = {
    "batch_a1_personal_office": ("_classify_tool_risk", "_TENCENT_MEETING_WRITE_RE"),
    "batch_a2_maps_travel": ("_classify_tool_risk",),
    "batch_b3_community_social": ("_xhs_classify_tool_risk",),
    "batch_d1_travel_airlines": ("_tongcheng_classify_tool_risk",),
    "batch_d2_media_fitness": ("_toutiao_classify_tool_risk",),
}

META_NAMES = (
    "EXTRA_HOSTS",
    "CLOUD_SERVICES",
    "LOCAL_MCP_BRIDGES_ADD",
    "ALL_NEW_SERVICES",
    "ADAPTER_SPECS",
)


def _multiline_string_interior_lines(source: str) -> set[int]:
    """Return 1-based line numbers that lie strictly inside a multi-line STRING token."""
    interior: set[int] = set()
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    for tok in tokens:
        if tok.type == tokenize.STRING and tok.start[0] < tok.end[0]:
            for lineno in range(tok.start[0] + 1, tok.end[0] + 1):
                interior.add(lineno)
    return interior


def _analyze_staged_module(path: Path) -> dict:
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    stem = path.stem

    skip_lines: set[int] = set()
    rewrite_lines: dict[int, list[str]] = {}
    defined_names: set[str] = set()
    public_funcs: list[tuple[str, bool, list[str]]] = []

    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                skip_lines.add(ln)
            continue

        if isinstance(node, ast.Import):
            cs_aliases = [a for a in node.names if a.name == "connector_sources"]
            if cs_aliases:
                if len(cs_aliases) != len(node.names):
                    raise ValueError(f"{path.name}:{node.lineno}: mixed connector_sources import not supported")
                for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                    skip_lines.add(ln)
                rewrite_lines[node.lineno] = [
                    f"{a.asname or a.name} = _SELF_MODULE" for a in cs_aliases
                ]
            continue

        if isinstance(node, ast.ImportFrom) and node.module == "connector_sources":
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                skip_lines.add(ln)
            rewrites = []
            for a in node.names:
                if a.name == "*":
                    raise ValueError(f"{path.name}:{node.lineno}: wildcard import from connector_sources not allowed")
                target_name = a.asname or a.name
                rewrites.append(f"{target_name} = _SELF_MODULE.{a.name}")
            rewrite_lines[node.lineno] = rewrites
            continue

        if isinstance(node, ast.If) and "__name__" in ast.unparse(node.test):
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                skip_lines.add(ln)
            continue

        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    defined_names.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined_names.add(node.target.id)
        elif isinstance(node, ast.FunctionDef):
            defined_names.add(node.name)
            if not node.name.startswith("_"):
                pos_args = [a.arg for a in node.args.args]
                takes_cs = bool(pos_args and pos_args[0] == "cs")
                public_funcs.append((node.name, takes_cs, pos_args))
        elif isinstance(node, ast.ClassDef):
            defined_names.add(node.name)

    interior = _multiline_string_interior_lines(src)
    indented_lines: list[str] = []
    for idx, raw_line in enumerate(src.splitlines(), start=1):
        if idx in rewrite_lines:
            for rw in rewrite_lines[idx]:
                indented_lines.append("    " + rw)
            continue
        if idx in skip_lines:
            continue
        if idx in interior:
            indented_lines.append(raw_line)
        elif raw_line == "":
            indented_lines.append("")
        else:
            indented_lines.append("    " + raw_line)

    exported_meta = [m for m in META_NAMES if m in defined_names]
    extra_internal = [n for n in EXTRA_INTERNAL_EXPORTS.get(stem, ()) if n in defined_names]
    missing_internal = set(EXTRA_INTERNAL_EXPORTS.get(stem, ())) - set(extra_internal)
    if missing_internal:
        raise ValueError(f"{path.name}: missing expected internal hooks: {sorted(missing_internal)}")

    sync_with_secret: list[tuple[str, str]] = []
    sync_local: list[tuple[str, str]] = []
    for fn_name, takes_cs, pos_args in public_funcs:
        if fn_name.endswith("_sync"):
            svc_id = fn_name[: -len("_sync")].replace("_", "-")
            non_cs_args = pos_args[1:] if takes_cs else pos_args
            if len(non_cs_args) >= 2 and non_cs_args[0] in ("token", "secret"):
                sync_with_secret.append((svc_id, fn_name))
            else:
                sync_local.append((svc_id, fn_name))

    return {
        "stem": stem,
        "filename": path.name,
        "sha256": hashlib.sha256(src.encode("utf-8")).hexdigest()[:16],
        "indented_body": "\n".join(indented_lines),
        "exported_meta": exported_meta,
        "public_funcs": public_funcs,
        "extra_internal": extra_internal,
        "sync_with_secret": sync_with_secret,
        "sync_local": sync_local,
    }


def generate_bundled_section(staged_dir: Path = STAGED_DIR) -> str:
    files = sorted(staged_dir.glob("batch_*.py"))
    if not files:
        raise FileNotFoundError(f"No staged adapter modules found in {staged_dir}")

    modules = [_analyze_staged_module(p) for p in files]
    out: list[str] = [
        BEGIN_MARKER,
        "# Auto-generated deterministically by macOS/Tools/Exchange/sync_staged_adapters.py",
        "# Pure Python 3.12 closure factories (zero exec(), zero circular imports).",
        f"# Bundled modules: {len(modules)}",
        "",
    ]

    for mod in modules:
        stem = mod["stem"]
        out.append(f"# --- Staged Adapter: {mod['filename']} (sha256:{mod['sha256']}) ---")
        out.append(f"def _load_{stem}():")
        out.append(mod["indented_body"])
        out.append("    return {")
        for mname in mod["exported_meta"]:
            out.append(f'        "{mname}": {mname},')
        for fn_name, _, _ in mod["public_funcs"]:
            out.append(f'        "{fn_name}": {fn_name},')
        for iname in mod["extra_internal"]:
            out.append(f'        "{iname}": {iname},')
        out.append("    }")
        out.append("")

    out.append("_STAGED_MODULES = {")
    for mod in modules:
        stem = mod["stem"]
        out.append(f'    "{stem}": _load_{stem}(),')
    out.append("}")
    out.append("")

    # Register HOSTS, CLOUD, LOCAL_MCP_BRIDGES, SERVICES, STAGED_ADAPTER_SPECS
    out.extend(
        [
            "STAGED_ADAPTER_SPECS = []",
            "_staged_cloud_add = []",
            "_staged_local_mcp_add = []",
            "_staged_services_add = []",
            "for _mod_name in sorted(_STAGED_MODULES.keys()):",
            "    _mod = _STAGED_MODULES[_mod_name]",
            '    HOSTS.update(_mod.get("EXTRA_HOSTS") or ())',
            '    for _svc in (_mod.get("CLOUD_SERVICES") or ()):',
            "        if _svc not in CLOUD and _svc not in _staged_cloud_add:",
            "            _staged_cloud_add.append(_svc)",
            '    for _svc in (_mod.get("LOCAL_MCP_BRIDGES_ADD") or ()):',
            "        if _svc not in CLOUD and _svc not in _staged_cloud_add:",
            "            _staged_cloud_add.append(_svc)",
            "        if _svc not in LOCAL_MCP_BRIDGES and _svc not in _staged_local_mcp_add:",
            "            _staged_local_mcp_add.append(_svc)",
            '    for _svc in (_mod.get("ALL_NEW_SERVICES") or ()):',
            "        if _svc not in SERVICES and _svc not in _staged_services_add:",
            "            _staged_services_add.append(_svc)",
            '    STAGED_ADAPTER_SPECS.extend(_mod.get("ADAPTER_SPECS") or ())',
            "",
            'for _proxy_svc in ("flight-master", "tencent-meeting-mcp"):',
            "    if _proxy_svc not in LOCAL_MCP_BRIDGES and _proxy_svc not in _staged_local_mcp_add:",
            "        _staged_local_mcp_add.append(_proxy_svc)",
            "",
            "CLOUD = CLOUD + tuple(_staged_cloud_add)",
            "LOCAL_MCP_BRIDGES = LOCAL_MCP_BRIDGES + tuple(_staged_local_mcp_add)",
            "SERVICES = SERVICES + tuple(_staged_services_add)",
            "",
        ]
    )

    # Export all public sync & action functions at module level
    out.append("# Module-level exports for all bundled staged adapter sync & action functions")
    for mod in modules:
        stem = mod["stem"]
        for fn_name, takes_cs, _ in mod["public_funcs"]:
            if takes_cs:
                out.append(f'{fn_name} = _bind_cs_adapter(_STAGED_MODULES["{stem}"]["{fn_name}"])')
            else:
                out.append(f'{fn_name} = _STAGED_MODULES["{stem}"]["{fn_name}"]')
    out.append("")

    # Populate dispatch registries for main() and collect()
    out.append("_STAGED_SYNC_WITH_SECRET.update({")
    for mod in modules:
        for svc_id, fn_name in mod["sync_with_secret"]:
            out.append(f'    "{svc_id}": {fn_name},')
    out.append("})")
    out.append("")
    out.append("_STAGED_SYNC_LOCAL.update({")
    for mod in modules:
        for svc_id, fn_name in mod["sync_local"]:
            out.append(f'    "{svc_id}": {fn_name},')
    out.append("})")
    out.append("")

    # Register per-connector call-time write-risk classifiers
    out.extend(
        [
            "_STAGED_RISK_CLASSIFIERS.update({",
            '    "baidu-netdisk": lambda tool, _base: baidu_netdisk_classify_tool_risk(tool),',
            '    "xiaohongshu-community": lambda tool, base: _STAGED_MODULES["batch_b3_community_social"]["_xhs_classify_tool_risk"](',
            '        str(tool.get("name") or ""), str(tool.get("description") or ""), base',
            "    ),",
            '    "fliggy": lambda tool, _base: _STAGED_MODULES["batch_a2_maps_travel"]["_classify_tool_risk"](tool),',
            '    "flight-master": lambda tool, _base: _STAGED_MODULES["batch_a2_maps_travel"]["_classify_tool_risk"](tool),',
            '    "tencent-meeting-mcp": lambda tool, _base: _STAGED_MODULES["batch_a1_personal_office"]["_classify_tool_risk"](',
            '        tool, extra_write_re=_STAGED_MODULES["batch_a1_personal_office"]["_TENCENT_MEETING_WRITE_RE"]',
            "    ),",
            '    "tongcheng": lambda tool, _base: _STAGED_MODULES["batch_d1_travel_airlines"]["_tongcheng_classify_tool_risk"](',
            "        _SELF_MODULE, tool",
            "    ),",
            '    "toutiao": lambda tool, base: _STAGED_MODULES["batch_d2_media_fitness"]["_toutiao_classify_tool_risk"](',
            '        str(tool.get("name") or ""), str(tool.get("description") or ""), base, annotations=tool.get("annotations")',
            "    ),",
            "})",
            "",
            END_MARKER,
        ]
    )
    return "\n".join(out)


def sync_target(target_path: Path = TARGET_FILE, staged_dir: Path = STAGED_DIR, *, check: bool = False) -> bool:
    original = target_path.read_text(encoding="utf-8")
    start_idx = original.find(BEGIN_MARKER)
    end_idx = original.find(END_MARKER)
    if start_idx < 0 or end_idx < 0 or end_idx < start_idx:
        raise RuntimeError(f"Markers {BEGIN_MARKER!r} .. {END_MARKER!r} not found in {target_path}")
    end_after = end_idx + len(END_MARKER)

    section = generate_bundled_section(staged_dir)
    updated = original[:start_idx] + section + original[end_after:]

    # Validate generated Python AST before touching target file
    ast.parse(updated, filename=str(target_path))

    if check:
        return updated == original

    if updated == original:
        return True

    mode = target_path.stat().st_mode & 0o777
    fd, tmp_name = tempfile.mkstemp(dir=target_path.parent, prefix=".connector_sources_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(updated)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, target_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bundle staged Oddot adapters into connector_sources.py")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if connector_sources.py is out of date")
    parser.add_argument("--staged-dir", type=Path, default=STAGED_DIR)
    parser.add_argument("--target", type=Path, default=TARGET_FILE)
    args = parser.parse_args(argv)

    ok = sync_target(args.target, args.staged_dir, check=args.check)
    if args.check:
        if not ok:
            print("OUT OF DATE: run sync_staged_adapters.py to update connector_sources.py", file=sys.stderr)
            return 1
        print("UP TO DATE")
        return 0
    print(f"Synced staged adapters into {args.target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

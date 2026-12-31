"""Comprehensive test suite for Oddot Open Connector Platform v2 (Workstream A)."""
from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = REPO_ROOT / "macOS" / "Resources" / "OddotID" / "open_connector_runner.py"
CLI_PATH = REPO_ROOT / "connectors" / "open-platform" / "cli" / "oddot_connector.py"
CLI_WRAPPER = REPO_ROOT / "connectors" / "open-platform" / "oddot-connector"
SCHEMA_PATH = REPO_ROOT / "connectors" / "open-platform" / "schemas" / "oddot-connector-v2.schema.json"
EXAMPLES_DIR = REPO_ROOT / "connectors" / "open-platform" / "examples"

XCODE_PY39 = Path("/usr/bin/python3")
VENV_PY312 = REPO_ROOT / "connectors" / ".venv" / "bin" / "python"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RUNNER = _load_module("open_connector_runner_test", RUNNER_PATH)
CLI = _load_module("oddot_connector_cli_test", CLI_PATH)


def _run_runner(payload: dict, python_exe: Path | None = None) -> tuple[int, dict]:
    py = str(python_exe or sys.executable)
    proc = subprocess.run(
        [py, "-I", "-S", "-B", str(RUNNER_PATH)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
    )
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    assert out, f"Empty stdout from runner; stderr={proc.stderr.decode('utf-8', errors='replace')}"
    return proc.returncode, json.loads(out)


def _run_cli(args: list[str], python_exe: Path | None = None) -> subprocess.CompletedProcess:
    py = str(python_exe or sys.executable)
    return subprocess.run(
        [py, "-I", "-S", "-B", str(CLI_PATH)] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
    )


def _make_minimal_manifest(cid: str = "demo-conn", **overrides) -> dict:
    base = {
        "format": "oddot.connector.v2",
        "schema_version": 2,
        "id": cid,
        "version": "1.0.0",
        "name": "演示连接器",
        "name_en": "Demo Connector",
        "scope": "用于测试开放连接器平台",
        "scope_en": "Connector for testing Open Connector Platform",
        "author": {"name": "Oddot QA"},
        "category": "office",
        "declared_tier": "localOffline",
        "estimated_clicks": 1,
        "hot_update": {"channel": "catalog", "min_app_version": "0.11.0"},
        "runtime": {
            "type": "declarative",
            "kind": "local_file",
            "file_extensions": [".json"],
            "mapping": {"id": "id", "title": "title", "body": "body"},
            "redaction": ["secrets"],
        },
        "permissions": {
            "network_domains": [],
            "local_network": False,
            "filesystem": ["user_selected"],
            "clipboard": False,
            "macos_tcc": [],
            "process_exec": False,
            "write_tools": False,
            "redaction": ["secrets"],
        },
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. Dual-Runtime Compatibility (Xcode Python 3.9.6 & .venv Python 3.12)
# ---------------------------------------------------------------------------

def test_schema_json_valid_and_has_hot_update_and_quick_guide_fields():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    props = schema["properties"]
    for key in (
        "format",
        "schema_version",
        "id",
        "version",
        "name",
        "name_en",
        "scope",
        "scope_en",
        "author",
        "category",
        "declared_tier",
        "runtime",
        "permissions",
        "estimated_clicks",
        "quick_steps",
        "hot_update",
        "upgrades_from",
        "tools",
    ):
        assert key in props
    guide_props = props["guides"]["properties"]
    assert "quick_html_zh" in guide_props
    assert "quick_html_en" in guide_props
    fs_items = schema["$defs"]["permissions"]["properties"]["filesystem"]["items"]
    assert fs_items["enum"] == ["user_selected", "downloads", "documents", "desktop"]
    dom_items = schema["$defs"]["permissions"]["properties"]["network_domains"]["items"]
    assert dom_items["pattern"] == r"^(\*\.)?[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"
    assert "not" in props["id"]


@pytest.mark.parametrize(
    "py_exe",
    [p for p in (XCODE_PY39, VENV_PY312) if p.exists()],
)
def test_dual_python_isolated_stdlib_execution(py_exe: Path):
    # Compile & import both scripts cleanly under -I -S -B (no site-packages!)
    code = (
        "import importlib.util, py_compile; "
        f"py_compile.compile({str(RUNNER_PATH)!r}, doraise=True); "
        f"py_compile.compile({str(CLI_PATH)!r}, doraise=True); "
        f"s1 = importlib.util.spec_from_file_location('r', {str(RUNNER_PATH)!r}); "
        "m1 = importlib.util.module_from_spec(s1); s1.loader.exec_module(m1); "
        f"s2 = importlib.util.spec_from_file_location('c', {str(CLI_PATH)!r}); "
        "m2 = importlib.util.module_from_spec(s2); s2.loader.exec_module(m2); "
        "print('OK')"
    )
    proc = subprocess.run([str(py_exe), "-I", "-S", "-B", "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OK"

    # Also invoke runner validate action directly under this interpreter
    rc, resp = _run_runner(
        {"action": "validate", "package_dir": str(EXAMPLES_DIR / "sqlite-mcp-stdio")},
        python_exe=py_exe,
    )
    assert rc == 0
    assert resp["ok"] is True
    assert resp["valid"] is True
    assert resp["errors"] == []


def test_cli_executable_wrapper_works():
    assert CLI_WRAPPER.is_file()
    assert os.access(CLI_WRAPPER, os.X_OK)
    proc = subprocess.run([str(CLI_WRAPPER), "validate", str(EXAMPLES_DIR / "github-mcp-remote"), "--json"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["valid"] is True


# ---------------------------------------------------------------------------
# 2. All 4 Reference Example Connectors End-to-End (validate + test + pack + SQLite)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "example_name",
    ["github-mcp-remote", "sqlite-mcp-stdio", "hn-rss-declarative", "csv-ledger-sync"],
)
def test_reference_examples_validate_test_and_deterministic_pack(example_name: str, tmp_path: Path):
    ex_dir = EXAMPLES_DIR / example_name
    assert ex_dir.is_dir()

    # 1. Static HTML quick guides exist, < 6 KB, strict CSP, zero scripts
    for gname in ("guide.html", "guide-en.html"):
        gp = ex_dir / gname
        assert gp.is_file(), f"Missing {gname} in {example_name}"
        content = gp.read_text(encoding="utf-8")
        assert len(content.encode("utf-8")) < 6 * 1024
        assert "Content-Security-Policy" in content
        assert "⚡" in content
        assert "<script" not in content.lower()
        assert "javascript:" not in content.lower()

    # 2. CLI validate
    res_val = _run_cli(["validate", str(ex_dir), "--json"])
    assert res_val.returncode == 0, res_val.stdout.decode() + res_val.stderr.decode()
    val_json = json.loads(res_val.stdout.decode())
    assert val_json["valid"] is True
    assert val_json["errors"] == []

    # 3. CLI test
    res_test = _run_cli(["test", str(ex_dir), "--json"])
    assert res_test.returncode == 0, res_test.stdout.decode() + res_test.stderr.decode()
    test_json = json.loads(res_test.stdout.decode())
    assert test_json["ok"] is True

    # 4. Deterministic pack -> identical SHA-256 across two packs
    out1 = tmp_path / f"{example_name}-1.oddotpkg"
    out2 = tmp_path / f"{example_name}-2.oddotpkg"
    p1 = _run_cli(["pack", str(ex_dir), "-o", str(out1), "--json"])
    p2 = _run_cli(["pack", str(ex_dir), "-o", str(out2), "--json"])
    assert p1.returncode == 0, p1.stderr.decode()
    assert p2.returncode == 0, p2.stderr.decode()
    j1 = json.loads(p1.stdout.decode())
    j2 = json.loads(p2.stdout.decode())
    assert j1["sha256"] == j2["sha256"]
    assert out1.read_bytes() == out2.read_bytes()

    # 5. Packed .oddotpkg passes both validate and test
    v_pkg = _run_cli(["validate", str(out1), "--json"])
    assert v_pkg.returncode == 0
    assert json.loads(v_pkg.stdout.decode())["valid"] is True
    t_pkg = _run_cli(["test", str(out1), "--json"])
    assert t_pkg.returncode == 0
    assert json.loads(t_pkg.stdout.decode())["ok"] is True


def test_hn_rss_declarative_redaction_and_sqlite_schema(tmp_path: Path):
    ex_dir = EXAMPLES_DIR / "hn-rss-declarative"
    stage = tmp_path / "stage"
    rc, resp = _run_runner(
        {
            "action": "sync",
            "package_dir": str(ex_dir),
            "staging_dir": str(stage),
            "scope": str(ex_dir / "samples" / "sample-feed.xml"),
        }
    )
    assert rc == 0, resp
    assert resp["ok"] is True
    assert resp["count"] == 3

    snap = stage / "snapshot.sqlite3"
    assert snap.is_file()
    with closing(sqlite3.connect(str(snap))) as db:
        cols = [r[1] for r in db.execute("PRAGMA table_info(events)").fetchall()]
        assert cols == ["id", "ts", "mine", "title", "body"]
        rows = {r[0]: (r[1], r[3], r[4]) for r in db.execute("SELECT id, ts, mine, title, body FROM events").fetchall()}
    assert len(rows) == 3
    body1 = rows["hn-42001"][2]
    assert "13812345678" not in body1
    assert "138****5678" in body1
    assert "39.904200" not in body1
    assert "[REDACTED_GPS]" in body1
    body2 = rows["hn-42002"][2]
    assert "A9982" not in body2
    assert "[REDACTED]" in body2


def test_csv_ledger_sync_redaction_and_incremental_cursor(tmp_path: Path):
    ex_dir = EXAMPLES_DIR / "csv-ledger-sync"
    sample_csv = ex_dir / "samples" / "sample-ledger.csv"

    # Full sync
    stage1 = tmp_path / "stage1"
    rc1, r1 = _run_runner(
        {
            "action": "sync",
            "package_dir": str(ex_dir),
            "staging_dir": str(stage1),
            "config": {"csv_path": str(sample_csv)},
        }
    )
    assert rc1 == 0 and r1["ok"] is True
    assert r1["count"] == 4
    assert r1["cursor"] == "tx-20260303-01"

    with closing(sqlite3.connect(str(stage1 / "snapshot.sqlite3"))) as db:
        rows = {r[0]: r[4] for r in db.execute("SELECT id, ts, mine, title, body FROM events").fetchall()}
    assert "13987654321" not in rows["tx-20260301-01"]
    assert "139****4321" in rows["tx-20260301-01"]
    assert "京A88888" not in rows["tx-20260301-02"]
    assert "[REDACTED_PLATE]" in rows["tx-20260301-02"]
    assert "781-2345678901" not in rows["tx-20260302-01"]

    # Incremental sync with cursor
    stage2 = tmp_path / "stage2"
    rc2, r2 = _run_runner(
        {
            "action": "sync",
            "package_dir": str(ex_dir),
            "staging_dir": str(stage2),
            "config": {"csv_path": str(sample_csv)},
            "cursor": "tx-20260301-02",
        }
    )
    assert rc2 == 0 and r2["ok"] is True
    assert r2["count"] == 2
    assert r2["cursor"] == "tx-20260303-01"


# ---------------------------------------------------------------------------
# 3. Live Stdio MCP: stdio_list, stdio_call, Risk Classification, Digest & LSP Framing
# ---------------------------------------------------------------------------

def test_stdio_mcp_live_list_call_risk_digest_and_lsp_framing(tmp_path: Path):
    ex_dir = EXAMPLES_DIR / "sqlite-mcp-stdio"

    # A. stdio_list (NDJSON framing)
    rc, listed = _run_runner({"action": "stdio_list", "package_dir": str(ex_dir)})
    assert rc == 0 and listed["ok"] is True
    tools = {t["name"]: t for t in listed["tools"]}
    assert set(tools.keys()) == {"list_tables", "query_notes", "delete_note", "record_payment"}
    assert tools["list_tables"]["risk"] == "read"
    assert tools["query_notes"]["risk"] == "read"
    assert tools["delete_note"]["risk"] == "mutating"
    assert tools["record_payment"]["risk"] == "financial"

    # Verify SHA-256 digest matches canonical spec (name + "\n" + description + "\n" + canonical_json(schema))
    q_tool = tools["query_notes"]
    expected_canonical = json.dumps(q_tool["inputSchema"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    expected_digest = hashlib.sha256(
        (q_tool["name"] + "\n" + q_tool["description"] + "\n" + expected_canonical).encode("utf-8")
    ).hexdigest()
    assert q_tool["digest"] == expected_digest
    assert len(q_tool["digest"]) == 64

    # B. stdio_call on read-only tools
    rc_c1, call1 = _run_runner(
        {
            "action": "stdio_call",
            "package_dir": str(ex_dir),
            "tool": "list_tables",
            "arguments": {},
        }
    )
    assert rc_c1 == 0 and call1["ok"] is True
    payload1 = json.loads(call1["result"]["content"][0]["text"])
    assert "notes" in payload1["tables"]

    rc_c2, call2 = _run_runner(
        {
            "action": "stdio_call",
            "package_dir": str(ex_dir),
            "tool": "query_notes",
            "arguments": {"keyword": "Architecture"},
        }
    )
    assert rc_c2 == 0 and call2["ok"] is True
    payload2 = json.loads(call2["result"]["content"][0]["text"])
    assert len(payload2["notes"]) == 1
    assert "Architecture" in payload2["notes"][0]["title"]

    # C. Verify Content-Length (LSP) framing support on stdio_mcp!
    lsp_dir = tmp_path / "sqlite-lsp"
    shutil.copytree(ex_dir, lsp_dir)
    m = json.loads((lsp_dir / "manifest.json").read_text(encoding="utf-8"))
    m["runtime"]["env"]["SQLITE_MCP_FORCE_LSP_FRAMING"] = "1"
    (lsp_dir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    rc_lsp, listed_lsp = _run_runner({"action": "stdio_list", "package_dir": str(lsp_dir)})
    assert rc_lsp == 0 and listed_lsp["ok"] is True
    assert len(listed_lsp["tools"]) == 4

    # D. Verify sync writes both events and mcp_tools tables
    stage = tmp_path / "stdio-stage"
    rc_s, sync_res = _run_runner({"action": "sync", "package_dir": str(ex_dir), "staging_dir": str(stage)})
    assert rc_s == 0 and sync_res["ok"] is True
    assert sync_res["mcp_tools_count"] == 4
    with closing(sqlite3.connect(str(stage / "snapshot.sqlite3"))) as db:
        t_cols = [r[1] for r in db.execute("PRAGMA table_info(mcp_tools)").fetchall()]
        assert t_cols == ["name", "description", "input_schema", "annotations", "risk", "digest"]
        risk_map = {r[0]: r[1] for r in db.execute("SELECT name, risk FROM mcp_tools").fetchall()}
    assert risk_map["list_tables"] == "read"
    assert risk_map["delete_note"] == "mutating"
    assert risk_map["record_payment"] == "financial"


# ---------------------------------------------------------------------------
# 4. Declarative Formats (CSV/JSON/JSONL/XML/ICS/EML/TXT), Clipboard, HTTP Stub & Remote MCP Stub
# ---------------------------------------------------------------------------

def test_declarative_local_file_all_formats_and_clipboard(tmp_path: Path):
    data_dir = tmp_path / "inputs"
    data_dir.mkdir()

    (data_dir / "a.csv").write_text("id,title,body,time\nc1,CSV Row,Phone 13800138000,2026-03-01\n", encoding="utf-8")
    (data_dir / "b.json").write_text(json.dumps([{"id": "j1", "title": "JSON Row", "body": "Hello"}]), encoding="utf-8")
    (data_dir / "c.jsonl").write_text('{"id":"jl1","title":"JSONL Row","body":"Line 1"}\n', encoding="utf-8")
    (data_dir / "d.ics").write_text(
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:ics-1\nDTSTART:20260305T100000Z\nSUMMARY:Team Sync\nDESCRIPTION:Room B\nEND:VEVENT\nEND:VCALENDAR\n",
        encoding="utf-8",
    )
    (data_dir / "e.eml").write_text(
        "From: alice@example.com\nTo: bob@example.com\nSubject: Demo Email\nDate: Mon, 02 Mar 2026 12:00:00 +0000\nMessage-ID: <eml-1@example.com>\n\nBody text here.\n",
        encoding="utf-8",
    )
    (data_dir / "f.txt").write_text("Plain text memory line\n", encoding="utf-8")

    pkg = tmp_path / "multi-pkg"
    pkg.mkdir()
    manifest = _make_minimal_manifest(
        "multi-local",
        runtime={
            "type": "declarative",
            "kind": "local_file",
            "file_extensions": [".csv", ".json", ".jsonl", ".ics", ".eml", ".txt"],
            "mapping": {"id": "id", "title": "title", "body": "body", "time": "time"},
            "redaction": ["phone", "secrets"],
        },
        permissions={
            "network_domains": [],
            "local_network": False,
            "filesystem": ["user_selected"],
            "clipboard": False,
            "macos_tcc": [],
            "process_exec": False,
            "write_tools": False,
            "redaction": ["phone", "secrets"],
        },
    )
    (pkg / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    stage = tmp_path / "stage-multi"
    rc, resp = _run_runner({"action": "sync", "package_dir": str(pkg), "staging_dir": str(stage), "scope": str(data_dir)})
    assert rc == 0 and resp["ok"] is True
    assert resp["count"] == 6
    with closing(sqlite3.connect(str(stage / "snapshot.sqlite3"))) as db:
        rows = {r[0]: (r[3], r[4]) for r in db.execute("SELECT id, ts, mine, title, body FROM events").fetchall()}
    assert "13800138000" not in rows["c1"][1]
    assert "138****8000" in rows["c1"][1]
    assert "Team Sync" == rows["ics-1"][0]
    assert "Demo Email" == rows["<eml-1@example.com>"][0]

    # Clipboard declarative sync
    clip_pkg = tmp_path / "clip-pkg"
    clip_pkg.mkdir()
    clip_m = _make_minimal_manifest(
        "clip-notes",
        runtime={
            "type": "declarative",
            "kind": "clipboard",
            "mapping": {"id": "id", "title": "title", "body": "body"},
            "redaction": ["pickup_code", "phone"],
        },
        permissions={
            "network_domains": [],
            "local_network": False,
            "filesystem": [],
            "clipboard": True,
            "macos_tcc": [],
            "process_exec": False,
            "write_tools": False,
            "redaction": ["pickup_code", "phone"],
        },
    )
    (clip_pkg / "manifest.json").write_text(json.dumps(clip_m), encoding="utf-8")
    stage_clip = tmp_path / "stage-clip"
    rc_cl, r_cl = _run_runner(
        {
            "action": "sync",
            "package_dir": str(clip_pkg),
            "staging_dir": str(stage_clip),
            "clipboard_text": "菜鸟驿站 取件码: 8-2-4091 联系 13700001111",
        }
    )
    assert rc_cl == 0 and r_cl["ok"] is True and r_cl["count"] == 1
    with closing(sqlite3.connect(str(stage_clip / "snapshot.sqlite3"))) as db:
        body = db.execute("SELECT body FROM events").fetchone()[0]
    assert "8-2-4091" not in body
    assert "13700001111" not in body


def test_http_json_and_remote_mcp_with_local_loopback_stub(tmp_path: Path):
    secret_token = "super_secret_demo_tok_987654321"
    received_auth: list[str] = []

    class StubHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            received_auth.append(self.headers.get("Authorization", ""))
            body = json.dumps(
                {
                    "data": {
                        "items": [
                            {
                                "id": "http-1",
                                "title": "Loopback Item",
                                "body": f"Driver 京B12345 phone 13611112222 token {secret_token}",
                                "created": "2026-03-04T08:00:00Z",
                            }
                        ]
                    }
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            received_auth.append(self.headers.get("Authorization", ""))
            length = int(self.headers.get("Content-Length") or "0")
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            method = req.get("method")
            if method == "initialize":
                resp = {
                    "jsonrpc": "2.0",
                    "id": req.get("id"),
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "stub-remote-mcp", "version": "1.0.0"},
                    },
                }
                raw = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Mcp-Session-Id", "sess-demo-1")
                self.end_headers()
                self.wfile.write(raw)
            elif method == "notifications/initialized":
                self.send_response(202)
                self.end_headers()
            elif method == "tools/list":
                resp = {
                    "jsonrpc": "2.0",
                    "id": req.get("id"),
                    "result": {
                        "tools": [
                            {
                                "name": "get_status",
                                "description": "Read service status",
                                "inputSchema": {"type": "object", "properties": {}},
                                "annotations": {"readOnlyHint": True},
                            },
                            {
                                "name": "create_issue",
                                "description": "Create a new issue",
                                "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}}},
                            },
                        ]
                    },
                }
                sse = ("event: message\ndata: " + json.dumps(resp) + "\n\n").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(sse)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # 1. Declarative http_json with local_network=True
        http_pkg = tmp_path / "http-pkg"
        http_pkg.mkdir()
        http_m = _make_minimal_manifest(
            "loopback-http-json",
            runtime={
                "type": "declarative",
                "kind": "http_json",
                "url": f"http://127.0.0.1:{port}/items",
                "headers": {"Authorization": "Bearer ${secret.api_key}"},
                "items_path": "data.items",
                "mapping": {"id": "id", "title": "title", "body": "body", "time": "created"},
                "redaction": ["phone", "plate", "secrets"],
            },
            user_config=[
                {"key": "api_key", "type": "secret", "label_zh": "密钥", "label_en": "API Key", "required": True}
            ],
            permissions={
                "network_domains": [],
                "local_network": True,
                "filesystem": [],
                "clipboard": False,
                "macos_tcc": [],
                "process_exec": False,
                "write_tools": False,
                "redaction": ["phone", "plate", "secrets"],
            },
        )
        (http_pkg / "manifest.json").write_text(json.dumps(http_m), encoding="utf-8")
        stage_h = tmp_path / "stage-http"
        rc_h, r_h = _run_runner(
            {
                "action": "sync",
                "package_dir": str(http_pkg),
                "staging_dir": str(stage_h),
                "secrets": {"api_key": secret_token},
            }
        )
        assert rc_h == 0 and r_h["ok"] is True and r_h["count"] == 1
        with closing(sqlite3.connect(str(stage_h / "snapshot.sqlite3"))) as db:
            body = db.execute("SELECT body FROM events WHERE id='http-1'").fetchone()[0]
        assert "13611112222" not in body
        assert "京B12345" not in body
        assert secret_token not in body

        # 2. Remote MCP over loopback Streamable HTTP + SSE response
        mcp_pkg = tmp_path / "mcp-pkg"
        mcp_pkg.mkdir()
        mcp_m = _make_minimal_manifest(
            "loopback-remote-mcp",
            runtime={
                "type": "remote_mcp",
                "url": f"http://127.0.0.1:{port}/mcp",
                "transport": "streamable-http",
                "auth": {"type": "bearer", "secret_field": "tok"},
                "disable_sampling": True,
            },
            user_config=[
                {"key": "tok", "type": "secret", "label_zh": "令牌", "label_en": "Token", "required": True}
            ],
            permissions={
                "network_domains": [],
                "local_network": True,
                "filesystem": [],
                "clipboard": False,
                "macos_tcc": [],
                "process_exec": False,
                "write_tools": False,
                "redaction": ["secrets"],
            },
        )
        (mcp_pkg / "manifest.json").write_text(json.dumps(mcp_m), encoding="utf-8")
        stage_m = tmp_path / "stage-mcp"
        rc_m, r_m = _run_runner(
            {
                "action": "sync",
                "package_dir": str(mcp_pkg),
                "staging_dir": str(stage_m),
                "secrets": {"tok": secret_token},
            }
        )
        assert rc_m == 0 and r_m["ok"] is True
        assert r_m["mcp_tools_count"] == 2
        with closing(sqlite3.connect(str(stage_m / "snapshot.sqlite3"))) as db:
            risks = {r[0]: r[1] for r in db.execute("SELECT name, risk FROM mcp_tools").fetchall()}
        assert risks == {"get_status": "read", "create_issue": "mutating"}
        assert f"Bearer {secret_token}" in received_auth
    finally:
        server.shutdown()
        server.server_close()


def test_sync_command_error_isolation_preserves_existing_snapshot(tmp_path: Path):
    pkg = tmp_path / "err-sync"
    (pkg / "adapter").mkdir(parents=True)
    (pkg / "adapter" / "fail.py").write_text(
        'import json, sys\nprint(json.dumps({"type":"error","code":"boom","message":"token leaked sk-live-1234567890abcdefghij"}))\nsys.exit(1)\n',
        encoding="utf-8",
    )
    m = _make_minimal_manifest(
        "err-sync",
        runtime={"type": "sync_command", "command": "python3", "args": ["adapter/fail.py"], "runtime_hint": "python"},
        permissions={
            "network_domains": [],
            "local_network": False,
            "filesystem": [],
            "clipboard": False,
            "macos_tcc": [],
            "process_exec": True,
            "write_tools": False,
            "redaction": ["secrets"],
        },
    )
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")

    stage = tmp_path / "stage-err"
    stage.mkdir()
    existing_snap = stage / "snapshot.sqlite3"
    existing_snap.write_bytes(b"KEEP_EXISTING_SNAPSHOT")

    rc, resp = _run_runner({"action": "sync", "package_dir": str(pkg), "staging_dir": str(stage)})
    assert rc == 0 and resp["ok"] is False
    assert resp["error"] == "boom"
    # Secret scrubbed from error detail!
    assert "sk-live-1234567890abcdefghij" not in resp["detail"]
    # Existing snapshot untouched!
    assert existing_snap.read_bytes() == b"KEEP_EXISTING_SNAPSHOT"


@pytest.mark.parametrize("location", ["cursor", "id", "tombstone", "tool", "error"])
def test_runtime_credentials_cannot_escape_via_metadata(tmp_path: Path, location: str):
    pkg = tmp_path / "metadata"
    pkg.mkdir()
    secret = "private_value_123"
    manifest = _make_minimal_manifest(
        runtime={"type": "sync_command", "command": "python3", "args": ["run.py"], "runtime_hint": "python"},
        user_config=[{"key": "credential", "type": "secret", "label_en": "Token", "label_zh": "令牌"}],
    )
    manifest["permissions"]["process_exec"] = True
    (pkg / "manifest.json").write_text(json.dumps(manifest))
    field = {"cursor": "value", "id": "id", "tombstone": "id", "tool": "description", "error": "code"}[location]
    message = {"type": "record" if location == "id" else location, "name": "list_items", "title": "sample"}
    (pkg / "run.py").write_text(
        "import json, sys\n"
        "value = json.load(sys.stdin)['secrets']['credential']\n"
        "print(json.dumps({'type': 'batch', 'mode': 'delta'}))\n"
        f"message = {message!r}\n"
        f"message[{field!r}] = value\n"
        "print(json.dumps(message))\n"
    )
    stage = tmp_path / "stage"
    stage.mkdir()
    target = stage / "snapshot.sqlite3"
    target.write_bytes(b"prior")
    _, response = _run_runner({"action": "sync", "package_dir": str(pkg), "staging_dir": str(stage),
                               "secrets": {"credential": secret}})
    assert response["ok"] is False and secret not in json.dumps(response)
    assert response["error"] == ("adapter_error" if location == "error" else "sensitive_metadata")
    assert target.read_bytes() == b"prior"


def test_delta_tombstone_replay_and_restore(tmp_path: Path):
    first = RUNNER.write_snapshot(tmp_path / "first", [
        ("a", 10, None, "A", "keep"), ("b", 20, 1, "B", "retire")
    ], binding="same", cursor="1")
    second = RUNNER.write_snapshot(tmp_path / "second", [
        ("a", -50, None, "A", "keep"), ("c", 30, 0, "C", "new")
    ], previous=first, batch={"mode": "delta"}, deleted={"b"}, binding="same", cursor="2")
    with closing(sqlite3.connect(second)) as db:
        assert db.execute("SELECT id,ts FROM events ORDER BY id").fetchall() == [("a", 10), ("c", 30)]
        assert dict(db.execute("SELECT * FROM changes")) == {"b": "delete", "c": "insert"}
        assert db.execute("SELECT id FROM tombstones").fetchall() == [("b",)]
        assert db.execute("SELECT * FROM checkpoint").fetchone() == ("same", "2", "delta")
    third = RUNNER.write_snapshot(tmp_path / "third", [], previous=second, batch={"mode": "delta"},
                                  deleted={"b"}, binding="same", cursor="3")
    with closing(sqlite3.connect(third)) as db:
        assert not db.execute("SELECT * FROM changes").fetchall()
        assert db.execute("SELECT id FROM tombstones").fetchall() == [("b",)]
    restored = RUNNER.write_snapshot(tmp_path / "restored", [("b", 40, 1, "B", "restored")],
                                     previous=third, batch={"mode": "delta"}, binding="same", cursor="4")
    with closing(sqlite3.connect(restored)) as db:
        assert not db.execute("SELECT * FROM tombstones").fetchall()
        assert db.execute("SELECT count(*) FROM events").fetchone() == (3,)
        assert db.execute("SELECT * FROM changes").fetchall() == [("b", "insert")]


# ---------------------------------------------------------------------------
# 5. Security Rejections (SSRF, Domain Allowlist, Symlinks, XXE, Secret Leaks, ZIP-Slip, Unsafe HTML)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_url,domains,local_net,expected_code",
    [
        ("https://evil.example.org/data", ["api.allowed.com"], False, "domain_not_allowed"),
        ("http://api.allowed.com/data", ["api.allowed.com"], False, "https_required"),
        ("http://169.254.169.254/latest/meta-data/", [], True, "ssrf_blocked"),
        ("https://169.254.169.254/latest/meta-data/", ["169.254.169.254"], True, "ssrf_blocked"),
        ("http://100.100.100.200/latest/meta-data/", [], True, "ssrf_blocked"),
        ("http://[fe80::1]/", [], True, "ssrf_blocked"),
        ("https://metadata.google.internal/computeMetadata/v1/", ["metadata.google.internal"], True, "ssrf_blocked"),
        ("https://metadata.tencentyun.com/latest/meta-data/", ["metadata.tencentyun.com"], True, "ssrf_blocked"),
        ("https://metadata.aliyun.com/latest/meta-data/", ["metadata.aliyun.com"], True, "ssrf_blocked"),
        ("http://0xa9fea9fe/", [], True, "ssrf_blocked"),
        ("http://127.0.0.1:8080/api", [], False, "local_network_denied"),
        ("http://localhost:8080/api", [], False, "local_network_denied"),
    ],
)
def test_ssrf_and_domain_allowlist_rejections(bad_url: str, domains: list[str], local_net: bool, expected_code: str):
    with pytest.raises(RUNNER.RunnerError) as exc_info:
        RUNNER.validate_url(bad_url, domains, local_net, resolve_dns=False)
    assert exc_info.value.code == expected_code


def test_security_rejections_symlink_xxe_secret_leak_zipslip_html_and_process_exec(tmp_path: Path):
    # 1. Symlink input file rejected during sync
    real_file = tmp_path / "real.json"
    real_file.write_text('[{"id":"1","title":"t","body":"b"}]', encoding="utf-8")
    sym_file = tmp_path / "link.json"
    sym_file.symlink_to(real_file)

    pkg = tmp_path / "sym-pkg"
    pkg.mkdir()
    (pkg / "manifest.json").write_text(json.dumps(_make_minimal_manifest("sym-pkg")), encoding="utf-8")
    rc_sym, r_sym = _run_runner(
        {"action": "sync", "package_dir": str(pkg), "staging_dir": str(tmp_path / "st-sym"), "scope": str(sym_file)}
    )
    assert rc_sym == 0 and r_sym["ok"] is False and r_sym["error"] == "symlink_rejected"

    # Symlink inside package rejected by validate
    (pkg / "evil-link.txt").symlink_to(real_file)
    errs, _ = RUNNER.validate_package(pkg)
    assert any("Symlink" in e for e in errs)
    (pkg / "evil-link.txt").unlink()

    # 2. XML <!ENTITY XXE rejected
    xxe_file = tmp_path / "xxe.xml"
    xxe_file.write_text(
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><channel><item><title>&xxe;</title></item></channel></rss>',
        encoding="utf-8",
    )
    rc_xxe, r_xxe = _run_runner(
        {
            "action": "sync",
            "package_dir": str(EXAMPLES_DIR / "hn-rss-declarative"),
            "staging_dir": str(tmp_path / "st-xxe"),
            "scope": str(xxe_file),
        }
    )
    assert rc_xxe == 0 and r_xxe["ok"] is False and r_xxe["error"] == "unsafe_xml"

    # 3. Secret leak in README.md rejected by validate
    (pkg / "README.md").write_text("My live key is ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456\n", encoding="utf-8")
    errs_sec, _ = RUNNER.validate_package(pkg)
    assert any("secret leak" in e.lower() for e in errs_sec)
    (pkg / "README.md").unlink()

    # 4. Unsafe HTML in guide.html (<script>, onclick=, javascript:, <iframe>) rejected
    for snippet, expected_tag in (
        ("<script>alert(1)</script>", "script_tag"),
        ('<a onclick="alert(1)">hi</a>', "inline_event_handler"),
        ('<a href="javascript:alert(1)">hi</a>', "javascript_uri"),
        ('<iframe src="https://evil.example"></iframe>', "iframe_tag"),
    ):
        (pkg / "guide.html").write_text(f"<!doctype html><html><body>{snippet}</body></html>", encoding="utf-8")
        errs_html, _ = RUNNER.validate_package(pkg)
        assert any(expected_tag in e for e in errs_html), f"Failed to catch {expected_tag}: {errs_html}"
    (pkg / "guide.html").unlink()

    # 5. ZIP-slip ../evil.txt rejected by validate
    evil_zip = tmp_path / "evil.oddotpkg"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../evil.txt", "pwned")
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-slip")))
    errs_zip, _ = RUNNER.validate_package(evil_zip)
    assert any("ZIP-slip" in e for e in errs_zip)

    # Symlink entry inside ZIP rejected by validate
    sym_zip = tmp_path / "sym.oddotpkg"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("link.txt")
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(zi, "/etc/passwd")
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-sym")))
    errs_zsym, _ = RUNNER.validate_package(sym_zip)
    assert any("Symlink" in e for e in errs_zsym)

    # 6. Missing process_exec: true for stdio_mcp and sync_command rejected
    for rtype in ("stdio_mcp", "sync_command"):
        bad_m = _make_minimal_manifest(
            f"no-exec-{rtype.replace('_', '-')}",
            runtime={"type": rtype, "command": "python3", "args": []},
            permissions={
                "network_domains": [],
                "local_network": False,
                "filesystem": [],
                "clipboard": False,
                "macos_tcc": [],
                "process_exec": False,
                "write_tools": False,
                "redaction": ["secrets"],
            },
        )
        m_errs, _ = RUNNER.validate_manifest_dict(bad_m)
        assert any("process_exec=true" in e for e in m_errs)


# ---------------------------------------------------------------------------
# 6. CLI init, Auto-Guide on pack, convert / upgrade-v1, diff-permissions, submit
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["remote_mcp", "stdio_mcp", "declarative", "sync_command"])
def test_cli_init_validate_test_and_pack_all_modes(mode: str, tmp_path: Path):
    cid = f"init-{mode.replace('_', '-')}"
    r_init = _run_cli(["init", cid, "--mode", mode, "--dir", str(tmp_path)])
    assert r_init.returncode == 0, r_init.stderr.decode()
    proj = tmp_path / cid
    assert (proj / "guide.html").is_file()
    assert (proj / "guide-en.html").is_file()
    assert (proj / "guide.html").stat().st_size < 6 * 1024

    assert _run_cli(["validate", str(proj)]).returncode == 0
    assert _run_cli(["test", str(proj)]).returncode == 0
    out_pkg = tmp_path / f"{cid}.oddotpkg"
    assert _run_cli(["pack", str(proj), "-o", str(out_pkg)]).returncode == 0
    assert out_pkg.is_file()


def test_pack_auto_generates_missing_static_html_guides(tmp_path: Path):
    pkg = tmp_path / "no-guide-pkg"
    pkg.mkdir()
    m = _make_minimal_manifest("no-guide-pkg")
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    assert not (pkg / "guide.html").exists()

    out_pkg = tmp_path / "no-guide-pkg.oddotpkg"
    res = _run_cli(["pack", str(pkg), "-o", str(out_pkg)])
    assert res.returncode == 0, res.stderr.decode()
    assert (pkg / "guide.html").is_file()
    assert (pkg / "guide-en.html").is_file()
    assert (pkg / "guide.html").stat().st_size < 6 * 1024
    with zipfile.ZipFile(out_pkg, "r") as zf:
        names = set(zf.namelist())
        assert "guide.html" in names
        assert "guide-en.html" in names
    assert _run_cli(["validate", str(out_pkg)]).returncode == 0


def test_convert_mcpb_codex_registry_and_upgrade_v1(tmp_path: Path):
    # 1. Synthetic Anthropic .mcpb archive
    mcpb_path = tmp_path / "sample.mcpb"
    with zipfile.ZipFile(mcpb_path, "w") as zf:
        zf.writestr(
            "manifest.json",
            json.dumps(
                {
                    "mcpb_version": "0.3",
                    "name": "Acme Notes MCPB",
                    "version": "1.2.0",
                    "description": "Read Acme notes via MCPB",
                    "author": {"name": "Acme", "url": "https://acme.example.com"},
                    "server": {
                        "type": "python",
                        "mcp_config": {
                            "command": "python3",
                            "args": ["${__dirname}/server/main.py"],
                            "env": {"ACME_KEY": "${user_config.api_key}", "ACME_DIR": "${user_config.notes_dir}"},
                        },
                    },
                    "user_config": {
                        "api_key": {"type": "string", "title": "API Key", "sensitive": True, "required": True},
                        "notes_dir": {"type": "directory", "title": "Notes Folder", "required": False},
                    },
                }
            ),
        )
        zf.writestr("server/main.py", "print('ok')\n")

    out_mcpb = tmp_path / "out-mcpb"
    r1 = _run_cli(["convert", str(mcpb_path), "-o", str(out_mcpb), "--json"])
    assert r1.returncode == 0, r1.stderr.decode()
    m1 = json.loads((out_mcpb / "manifest.json").read_text(encoding="utf-8"))
    assert m1["format"] == "oddot.connector.v2"
    assert m1["runtime"]["type"] == "stdio_mcp"
    assert m1["permissions"]["process_exec"] is True
    assert m1["runtime"]["env"]["ACME_KEY"] == "${secret.api_key}"
    assert m1["runtime"]["env"]["ACME_DIR"] == "${config.notes_dir}"
    assert (out_mcpb / "guide.html").is_file()
    assert _run_cli(["validate", str(out_mcpb)]).returncode == 0

    # 2. Synthetic OpenAI Codex plugin.json + mcp.json + skills/demo/SKILL.md
    codex_dir = tmp_path / "codex-plugin"
    (codex_dir / "skills" / "demo").mkdir(parents=True)
    (codex_dir / "plugin.json").write_text(
        json.dumps({"name": "Linear Codex Plugin", "version": "2.1.0", "description": "Linear issues via MCP"}),
        encoding="utf-8",
    )
    (codex_dir / "mcp.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "linear": {
                        "url": "https://mcp.linear.app/mcp",
                        "headers": {"Authorization": "Bearer ${LINEAR_API_KEY}"},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (codex_dir / "skills" / "demo" / "SKILL.md").write_text("# Linear Skill\nUse read-only issue queries.\n", encoding="utf-8")

    out_codex = tmp_path / "out-codex"
    r2 = _run_cli(["convert", str(codex_dir), "-o", str(out_codex), "--json"])
    assert r2.returncode == 0, r2.stderr.decode()
    m2 = json.loads((out_codex / "manifest.json").read_text(encoding="utf-8"))
    assert m2["runtime"]["type"] == "remote_mcp"
    assert m2["permissions"]["network_domains"] == ["mcp.linear.app"]
    assert m2["runtime"]["auth"]["type"] == "bearer"
    assert "Linear Skill" in (out_codex / "SKILL.md").read_text(encoding="utf-8")
    assert _run_cli(["validate", str(out_codex)]).returncode == 0

    # 3. Synthetic Official MCP Registry server.json (remotes AND packages)
    reg_remote = tmp_path / "server-remote.json"
    reg_remote.write_text(
        json.dumps(
            {
                "name": "io.github.exampleorg/weather-mcp",
                "version": "1.0.5",
                "description": "Official weather forecast MCP server",
                "remotes": [
                    {
                        "transport_type": "streamable-http",
                        "url": "https://mcp.weather.example.com/v1",
                        "headers": [{"name": "X-API-Key", "is_secret": True, "is_required": True}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out_reg1 = tmp_path / "out-reg-remote"
    r3 = _run_cli(["convert", str(reg_remote), "-o", str(out_reg1)])
    assert r3.returncode == 0, r3.stderr.decode()
    m3 = json.loads((out_reg1 / "manifest.json").read_text(encoding="utf-8"))
    assert m3["id"] == "weather-mcp"
    assert m3["runtime"]["type"] == "remote_mcp"
    assert m3["runtime"]["auth"]["type"] == "header"
    assert m3["permissions"]["network_domains"] == ["mcp.weather.example.com"]
    assert _run_cli(["validate", str(out_reg1)]).returncode == 0

    reg_pkg = tmp_path / "server-pkg.json"
    reg_pkg.write_text(
        json.dumps(
            {
                "name": "io.github.modelcontextprotocol/memory",
                "version": "0.6.2",
                "description": "Knowledge graph memory server",
                "packages": [
                    {
                        "registry_type": "npm",
                        "identifier": "@modelcontextprotocol/server-memory",
                        "version": "0.6.2",
                        "environment_variables": [{"name": "MEMORY_FILE_PATH", "is_secret": False}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out_reg2 = tmp_path / "out-reg-pkg"
    r4 = _run_cli(["convert", str(reg_pkg), "-o", str(out_reg2)])
    assert r4.returncode == 0, r4.stderr.decode()
    m4 = json.loads((out_reg2 / "manifest.json").read_text(encoding="utf-8"))
    assert m4["runtime"]["type"] == "stdio_mcp"
    assert m4["runtime"]["command"] == "npx"
    assert m4["permissions"]["process_exec"] is True
    assert _run_cli(["validate", str(out_reg2)]).returncode == 0

    # 4. Incremental v1 -> v2 via upgrade-v1 (legacy oddot.connector.v1 JSON with records)
    v1_file = tmp_path / "connector.json"
    v1_file.write_text(
        json.dumps(
            {
                "format": "oddot.connector.v1",
                "id": "reading-log",
                "name": "阅读清单",
                "scope": "本地书摘记录",
                "guide": "# 阅读清单\n\n从旧版 v1 升级而来。",
                "agent": "# Reading Log\n\nRead-only notes.",
                "records": [
                    {"title": "Designing Data-Intensive Applications", "summary": "Chapter 7 transactions notes"},
                    {"title": "Local-First Software", "summary": "CRDTs and ownership principles"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out_v1 = tmp_path / "out-v1-upgraded"
    r5 = _run_cli(["upgrade-v1", str(v1_file), "-o", str(out_v1), "--json"])
    assert r5.returncode == 0, r5.stderr.decode()
    m5 = json.loads((out_v1 / "manifest.json").read_text(encoding="utf-8"))
    assert m5["format"] == "oddot.connector.v2"
    assert m5["id"] == "reading-log"
    assert "reading-log" in m5["upgrades_from"]
    assert "local-reading-log" in m5["upgrades_from"]
    assert (out_v1 / "guide.html").is_file()
    # Upgraded v2 connector immediately validates AND tests against preserved legacy records!
    t5 = _run_cli(["test", str(out_v1), "--json"])
    assert t5.returncode == 0, t5.stdout.decode()
    t5_data = json.loads(t5.stdout.decode())
    assert t5_data["events_count"] == 2


def test_diff_permissions_cli_and_runner(tmp_path: Path):
    old_m = _make_minimal_manifest(
        "hot-app",
        permissions={
            "network_domains": ["api.example.com"],
            "local_network": False,
            "filesystem": ["user_selected"],
            "clipboard": False,
            "macos_tcc": [],
            "process_exec": False,
            "write_tools": False,
            "redaction": ["phone", "secrets"],
        },
    )
    same_m = json.loads(json.dumps(old_m))
    same_m["version"] = "1.0.1"

    expanded_m = json.loads(json.dumps(old_m))
    expanded_m["version"] = "1.1.0"
    expanded_m["permissions"]["network_domains"] = ["api.example.com", "cdn.example.com"]
    expanded_m["permissions"]["process_exec"] = True
    expanded_m["permissions"]["write_tools"] = True
    expanded_m["permissions"]["redaction"] = ["secrets"]  # removed 'phone'!

    p_old = tmp_path / "old.json"
    p_same = tmp_path / "same.json"
    p_exp = tmp_path / "expanded.json"
    p_old.write_text(json.dumps(old_m), encoding="utf-8")
    p_same.write_text(json.dumps(same_m), encoding="utf-8")
    p_exp.write_text(json.dumps(expanded_m), encoding="utf-8")

    # Unchanged permissions -> expanded: False
    res_same = _run_cli(["diff-permissions", str(p_old), str(p_same)])
    assert res_same.returncode == 0
    d_same = json.loads(res_same.stdout.decode())
    assert d_same == {"expanded": False, "added_domains": [], "added_permissions": []}

    # Expanded permissions -> expanded: True with exact diffs
    res_exp = _run_cli(["diff-permissions", str(p_old), str(p_exp)])
    assert res_exp.returncode == 0
    d_exp = json.loads(res_exp.stdout.decode())
    assert d_exp["expanded"] is True
    assert d_exp["added_domains"] == ["cdn.example.com"]
    assert "process_exec" in d_exp["added_permissions"]
    assert "write_tools" in d_exp["added_permissions"]
    assert "removed_redaction:phone" in d_exp["added_permissions"]

    # Also verify runner stdin action == "diff_permissions"
    rc_r, r_diff = _run_runner({"action": "diff_permissions", "old_manifest": old_m, "new_manifest": expanded_m})
    assert rc_r == 0 and r_diff["ok"] is True and r_diff["expanded"] is True


def test_cli_submit_prepares_pr_ready_registry_folder(tmp_path: Path):
    ci_audit_path = REPO_ROOT / "connectors" / "open-platform" / "community-registry" / "scripts" / "ci_audit.py"
    src_copy = tmp_path / "hn-src"
    shutil.copytree(EXAMPLES_DIR / "hn-rss-declarative", src_copy)
    # Plant junk artifacts that submit must skip
    (src_copy / ".git").mkdir()
    (src_copy / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (src_copy / "__pycache__").mkdir()
    (src_copy / "__pycache__" / "junk.pyc").write_bytes(b"pyc")
    (src_copy / ".DS_Store").write_bytes(b"junk")
    (src_copy / "old.oddotpkg").write_bytes(b"oldzip")

    reg_dir = tmp_path / "Oddot-connectors"
    res = _run_cli(["submit", str(src_copy), "--registry-dir", str(reg_dir)])
    assert res.returncode == 0, res.stdout.decode() + res.stderr.decode()

    sub_dir = reg_dir / "connectors" / "hn-rss-declarative"
    dist_dir = reg_dir / "dist" / "hn-rss-declarative"

    # Full sanitized connector source tree copied into connectors/<id>/
    assert (sub_dir / "manifest.json").is_file()
    assert (sub_dir / "README.md").is_file()
    assert (sub_dir / "README-en.md").is_file()
    assert (sub_dir / "AGENT.md").is_file()
    assert (sub_dir / "SKILL.md").is_file()
    assert (sub_dir / "guide.html").is_file()
    assert (sub_dir / "guide-en.html").is_file()
    assert (sub_dir / "assets" / "icon-light.svg").is_file()
    assert (sub_dir / "samples" / "sample-feed.xml").is_file()

    # Junk & packed artifacts NOT inside connectors/<id>/
    assert not (sub_dir / ".git").exists()
    assert not (sub_dir / "__pycache__").exists()
    assert not (sub_dir / ".DS_Store").exists()
    assert not list(sub_dir.glob("*.oddotpkg"))
    assert not (sub_dir / "PR_CHECKLIST.md").exists()
    assert not (sub_dir / "checksums.json").exists()

    # Packed .oddotpkg + checksums.json + PR_CHECKLIST.md live OUTSIDE connectors/<id>/
    assert (dist_dir / "hn-rss-declarative-1.0.0.oddotpkg").is_file()
    assert (dist_dir / "checksums.json").is_file()
    assert (dist_dir / "PR_CHECKLIST.md").is_file()
    cs = json.loads((dist_dir / "checksums.json").read_text(encoding="utf-8"))
    assert len(cs["sha256"]) == 64

    # Submitted connectors/<id>/ passes ci_audit.py cleanly!
    audit_proc = subprocess.run(
        [sys.executable, str(ci_audit_path), str(sub_dir), "--sdk-cli", str(CLI_PATH)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert audit_proc.returncode == 0, audit_proc.stdout + audit_proc.stderr


# ---------------------------------------------------------------------------
# 7. Cross-Audit Security & Contract Hardening Tests (P0-3..P0-9, P1-6..P1-10, P2-1)
# ---------------------------------------------------------------------------

def test_cli_version_flag():
    res = _run_cli(["--version"])
    assert res.returncode == 0
    assert res.stdout.decode("utf-8").strip() == "oddot-connector 2.0.0"


def test_reserved_ids_tools_upgrades_from_and_filesystem_enum():
    for bad_id in (
        "oddot", "system", "local", "wechat", "default",
        "open", "account", "accounts", "builtin", "core",
        "open-demo", "local-demo", "account-demo", "community-demo",
    ):
        errs, _ = RUNNER.validate_manifest_dict(_make_minimal_manifest(bad_id))
        assert any("reserved" in e.lower() for e in errs), f"Expected reserved ID error for {bad_id}: {errs}"

    # Invalid filesystem scope rejected
    bad_fs = _make_minimal_manifest("fs-test")
    bad_fs["permissions"]["filesystem"] = ["read:user_selected"]
    errs_fs, _ = RUNNER.validate_manifest_dict(bad_fs)
    assert any("permissions.filesystem" in e for e in errs_fs)

    # Valid filesystem enum values accepted
    ok_fs = _make_minimal_manifest("fs-test")
    ok_fs["permissions"]["filesystem"] = ["user_selected", "downloads", "documents", "desktop"]
    errs_ok, _ = RUNNER.validate_manifest_dict(ok_fs)
    assert errs_ok == []

    # upgrades_from accepts BOTH string (e.g. "local-reading-log") AND array
    m_str = _make_minimal_manifest("reading-log", upgrades_from="local-reading-log")
    assert RUNNER.validate_manifest_dict(m_str)[0] == []
    m_arr = _make_minimal_manifest("reading-log", upgrades_from=["reading-log", "local-reading-log"])
    assert RUNNER.validate_manifest_dict(m_arr)[0] == []

    # tools validation + write-gate enforcement
    m_tools_ok = _make_minimal_manifest(
        "tool-demo",
        tools=[
            {"name": "get_items", "description": "Read items", "access": "read"},
            {"name": "delete_item", "access": "write", "requires_confirmation": True},
        ],
    )
    assert RUNNER.validate_manifest_dict(m_tools_ok)[0] == []
    m_tools_bad = _make_minimal_manifest(
        "tool-demo",
        tools=[{"name": "delete_item", "access": "write", "requires_confirmation": False}],
    )
    errs_t, _ = RUNNER.validate_manifest_dict(m_tools_bad)
    assert any("requires_confirmation=true" in e for e in errs_t)


def test_p0_5_wildcard_domain_and_ssrf_cgnat_imds_v6_and_dns_fail_closed(monkeypatch):
    # Wildcard *.com, bare *, IP literals, localhost, *.local, *.internal rejected in network_domains
    for bad_dom in ("*.com", "*", "1.2.3.4", "169.254.169.254", "localhost", "foo.local", "*.local", "foo.internal", "*.internal", "metadata.azure.com"):
        m = _make_minimal_manifest("dom-test")
        m["permissions"]["network_domains"] = [bad_dom]
        errs, _ = RUNNER.validate_manifest_dict(m)
        assert any("network_domains" in e for e in errs), f"Failed to reject network_domains={bad_dom!r}: {errs}"

    # Direct validate_url must NOT allow *.com wildcard match
    with pytest.raises(RUNNER.RunnerError) as exc_wc:
        RUNNER.validate_url("https://evil.com/api", ["*.com"], False, resolve_dns=False)
    assert exc_wc.value.code == "domain_not_allowed"

    # AWS EC2 IPv6 IMDS, CGNAT, Azure metadata, non-global TEST-NET MUST be blocked EVEN when local_network=True!
    for bad_url in (
        "http://[fd00:ec2::254]/latest/meta-data/",
        "https://[fd00:ec2::254]/latest/meta-data/",
        "http://100.64.0.1/internal",
        "http://100.127.255.254/internal",
        "https://metadata.azure.com/metadata/instance",
        "https://metadata.azure.internal/metadata/instance",
        "https://192.0.2.1/api",
        "https://[2001:db8::1]/api",
    ):
        with pytest.raises(RUNNER.RunnerError) as exc_ssrf:
            RUNNER.validate_url(bad_url, ["metadata.azure.com"], True, resolve_dns=False)
        assert exc_ssrf.value.code == "ssrf_blocked", f"Expected ssrf_blocked for {bad_url}, got {exc_ssrf.value.code}"

    # DNS failure fails closed (never falls through with empty infos)
    def _fail_dns(*args, **kwargs):
        raise OSError("temporary failure in name resolution")

    monkeypatch.setattr(RUNNER.socket, "getaddrinfo", _fail_dns)
    with pytest.raises(RUNNER.RunnerError) as exc_dns:
        RUNNER.validate_url("https://api.example.com/v1", ["api.example.com"], False, resolve_dns=True)
    assert exc_dns.value.code == "dns_error"

    # DNS resolving public domain to CGNAT or IPv6 IMDS fails closed even with local_network=True
    for spoof_ip in ("100.64.0.5", "fd00:ec2::254", "169.254.169.254", "127.0.0.1", "192.0.2.55"):
        monkeypatch.setattr(
            RUNNER.socket,
            "getaddrinfo",
            lambda *a, ip=spoof_ip, **kw: [(RUNNER.socket.AF_INET, RUNNER.socket.SOCK_STREAM, 6, "", (ip, 443))],
        )
        with pytest.raises(RUNNER.RunnerError) as exc_rebind:
            RUNNER.validate_url("https://api.example.com/v1", ["api.example.com"], True, resolve_dns=True)
        assert exc_rebind.value.code == "ssrf_blocked"


def test_p0_4_env_hijack_secret_in_argv_command_allowlist_and_python_isolation(tmp_path: Path):
    pkg = tmp_path / "hardened-pkg"
    (pkg / "adapter").mkdir(parents=True)
    (pkg / "adapter" / "ok.py").write_text("print('ok')\n", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("print('evil')\n", encoding="utf-8")
    (pkg / "server.py").symlink_to(outside)

    # 1. Forbidden env keys rejected by _build_isolated_env AND validate_manifest_dict
    for bad_key in (
        "PATH", "HOME", "TMPDIR", "USER", "IFS", "ENV", "BASH_ENV", "NODE_OPTIONS",
        "DYLD_INSERT_LIBRARIES", "LD_PRELOAD", "PYTHONPATH", "PYTHONHOME", "ODDOT_SECRET",
    ):
        with pytest.raises(RUNNER.RunnerError) as exc_env:
            RUNNER._build_isolated_env({bad_key: "evil"}, {}, {})
        assert exc_env.value.code == "unsafe_env", f"Failed to block env key {bad_key}"

        m_env = _make_minimal_manifest(
            "env-check",
            runtime={"type": "stdio_mcp", "command": "python3", "args": ["adapter/ok.py"], "env": {bad_key: "x"}},
            permissions={
                "network_domains": [], "local_network": False, "filesystem": [],
                "clipboard": False, "macos_tcc": [], "process_exec": True,
                "write_tools": False, "redaction": ["secrets"],
            },
        )
        errs_e, _ = RUNNER.validate_manifest_dict(m_env)
        assert any("forbidden environment variable" in e.lower() for e in errs_e), f"Manifest failed to block {bad_key}"

    # 2. ${secret.*} NEVER expanded into command or args
    with pytest.raises(RUNNER.RunnerError) as exc_sec_arg:
        RUNNER._resolve_command_and_args(pkg, "python3", ["adapter/ok.py", "--token=${secret.api_key}"], "python", {}, {"api_key": "topsecret"})
    assert exc_sec_arg.value.code == "secret_in_argv"

    with pytest.raises(RUNNER.RunnerError) as exc_sec_cmd:
        RUNNER._resolve_command_and_args(pkg, "${secret.cmd}", [], "binary", {}, {"cmd": "python3"})
    assert exc_sec_cmd.value.code == "secret_in_argv"

    # 3. Strict command allowlist rejects sh/bash/zsh/osascript/curl
    for bad_cmd in ("sh", "bash", "zsh", "osascript", "curl", "/bin/sh"):
        with pytest.raises(RUNNER.RunnerError) as exc_cmd:
            RUNNER._resolve_command_and_args(pkg, bad_cmd, ["adapter/ok.py"], "shell", {}, {})
        assert exc_cmd.value.code == "unsafe_command", f"Failed to reject command {bad_cmd}"

    # 4. Inline execution flags (-c, -Ic, -e, --eval) rejected
    for cmd_name, bad_flag in (
        ("python3", "-c"),
        ("python3", "-Ic"),
        ("node", "-e"),
        ("node", "--eval"),
        ("node", "--eval=process.exit(1)"),
    ):
        with pytest.raises(RUNNER.RunnerError) as exc_flag:
            RUNNER._resolve_command_and_args(pkg, cmd_name, [bad_flag, "print(1)"], "", {}, {})
        assert exc_flag.value.code == "unsafe_arg", f"Failed to reject {cmd_name} {bad_flag}"

    # 5. --flag=../... traversal and single-segment symlink server.py rejected
    with pytest.raises(RUNNER.RunnerError) as exc_trav:
        RUNNER._resolve_command_and_args(pkg, "python3", ["adapter/ok.py", "--config=../../etc/passwd"], "python", {}, {})
    assert exc_trav.value.code == "path_traversal"

    with pytest.raises(RUNNER.RunnerError) as exc_sym:
        RUNNER._resolve_command_and_args(pkg, "python3", ["server.py"], "python", {}, {})
    assert exc_sym.value.code == "symlink_rejected"

    # 6. python3 automatically injects -I -B for package-relative .py scripts
    argv, _cwd = RUNNER._resolve_command_and_args(pkg, "python3", ["adapter/ok.py"], "python", {}, {})
    assert argv[1:3] == ["-I", "-B"]
    assert argv[3].endswith("adapter/ok.py")

    # 7. Undeclared secrets filtered out in stdio_list / stdio_call / _sync_command
    m_sec = _make_minimal_manifest(
        "sec-filter",
        user_config=[
            {"key": "allowed_key", "type": "secret", "label_zh": "密钥", "label_en": "Key"},
            {"key": "plain_cfg", "type": "text", "label_zh": "文本", "label_en": "Text"},
        ],
    )
    filtered = RUNNER._filter_declared_secrets(
        m_sec, {"allowed_key": "s1", "undeclared_key": "s2", "plain_cfg": "s3"}
    )
    assert filtered == {"allowed_key": "s1"}


def test_p0_7_strict_html_parser_allowlist_css_escapes_and_svg_scanning(tmp_path: Path):
    pkg = tmp_path / "html-svg-pkg"
    pkg.mkdir()
    (pkg / "manifest.json").write_text(json.dumps(_make_minimal_manifest("html-svg-pkg")), encoding="utf-8")

    bad_html_cases = [
        '<a href="&#x6a;avascript:alert(1)">entity-js</a>',
        '<a href="java&#x09;script:alert(1)">tab-js</a>',
        '<a href="vbscript:msgbox(1)">vbs</a>',
        '<a href="data:text/html,<script>alert(1)</script>">data-html</a>',
        '<form action="https://evil.example"><input name="x"></form>',
        '<svg><circle r="5"/></svg>',
        '<math><mi>x</mi></math>',
        '<base href="https://evil.example/">',
        '<meta http-equiv="  ReFrEsH " content="0;url=https://evil.example">',
        '<meta http-equiv="&#114;efresh" content="0;url=https://evil.example">',
        '<link rel="stylesheet" href="https://evil.example/a.css">',
        '<applet code="Evil.class"></applet>',
        '<audio src="https://evil.example/a.mp3"></audio>',
        '<video src="https://evil.example/v.mp4"></video>',
        '<source src="https://evil.example/s.mp4">',
        '<div onx="alert(1)">short-on</div>',
        '<div on="1">tiny-on</div>',
        '<img srcset="https://evil.example/a.png 2x">',
        '<img src="https://evil.example/a.png">',
        '<img src="data:image/svg+xml;base64,PHN2Zz4=">',
        '<a href="http://insecure.example.com">http</a>',
        '<style>body{background:u/**/rl(https://evil.example/x.png)}</style>',
        r'<style>body{background:\75 rl(https://evil.example/x.png)}</style>',
        '<style>@im/**/port "https://evil.example/x.css";</style>',
        '<div style="width:exp/**/ression(alert(1))">ie</div>',
    ]
    for payload in bad_html_cases:
        (pkg / "guide.html").write_text(f"<!doctype html><html><body>{payload}</body></html>", encoding="utf-8")
        errs, _ = RUNNER.validate_package(pkg)
        assert any("Unsafe HTML construct" in e for e in errs), f"HTML bypass not caught: {payload!r} -> {errs}"

    # Safe static HTML with data:image/png;base64 and https:// <a> passes cleanly
    safe_html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:;">'
        '<style>body{color:#315C70;background:#F4EEDF}</style></head>'
        '<body><p><a href="https://example.com" rel="noopener">Docs</a></p>'
        '<img src="data:image/png;base64,iVBORw0KGgo=" alt="ok"></body></html>'
    )
    (pkg / "guide.html").write_text(safe_html, encoding="utf-8")
    assert RUNNER.validate_package(pkg)[0] == []

    # SVG scanning rejects <script>, on*, <!ENTITY, external href, external url()
    bad_svgs = [
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="10" height="10"/></svg>',
        '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg"><text>&xxe;</text></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://evil.example/a.png"/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><style>rect{fill:url(https://evil.example/g)}</style><rect/></svg>',
    ]
    for svg_text in bad_svgs:
        (pkg / "icon.svg").write_text(svg_text, encoding="utf-8")
        errs_s, _ = RUNNER.validate_package(pkg)
        assert any("SVG" in e for e in errs_s), f"Unsafe SVG not caught: {svg_text!r} -> {errs_s}"

    # Safe SVG with internal gradient url(#g1) passes
    (pkg / "icon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g1"/></defs><rect fill="url(#g1)" width="10" height="10"/></svg>',
        encoding="utf-8",
    )
    assert RUNNER.validate_package(pkg)[0] == []


def test_p0_8_bounded_streaming_zip_bomb_case_collision_and_special_modes(tmp_path: Path):
    # 1. ZIP bomb exceeding 25 MiB actual decompressed bytes (highly compressible zeros -> tiny ZIP!)
    bomb_zip = tmp_path / "bomb.oddotpkg"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-bomb")))
        zf.writestr("pad.txt", b"0" * (26 * 1024 * 1024))
    errs_bomb, _ = RUNNER.validate_package(bomb_zip)
    assert any("decompressed size" in e.lower() for e in errs_bomb)

    # 2. > 200 entries rejected
    many_zip = tmp_path / "many.oddotpkg"
    with zipfile.ZipFile(many_zip, "w") as zf:
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-many")))
        for i in range(205):
            zf.writestr(f"f{i}.txt", "x")
    errs_many, _ = RUNNER.validate_package(many_zip)
    assert any("maximum entry count" in e.lower() for e in errs_many)

    # 3. Case-insensitive duplicate filenames rejected
    dup_zip = tmp_path / "dup.oddotpkg"
    with zipfile.ZipFile(dup_zip, "w") as zf:
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-dup")))
        zf.writestr("Guide.html", "<!doctype html><html><body>a</body></html>")
        zf.writestr("guide.html", "<!doctype html><html><body>b</body></html>")
    errs_dup, _ = RUNNER.validate_package(dup_zip)
    assert any("duplicate" in e.lower() for e in errs_dup)

    # 4. Special UNIX mode (FIFO) rejected
    fifo_zip = tmp_path / "fifo.oddotpkg"
    with zipfile.ZipFile(fifo_zip, "w") as zf:
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-fifo")))
        zi = zipfile.ZipInfo("pipe")
        zi.external_attr = (stat.S_IFIFO | 0o644) << 16
        zf.writestr(zi, b"")
    errs_fifo, _ = RUNNER.validate_package(fifo_zip)
    assert any("special unix" in e.lower() for e in errs_fifo)

    # 5. Encrypted flag bit rejected (patch general purpose bit flag 0x1 in both local header & central directory)
    enc_zip = tmp_path / "enc.oddotpkg"
    with zipfile.ZipFile(enc_zip, "w") as zf:
        zf.writestr("manifest.json", json.dumps(_make_minimal_manifest("zip-enc")))
    raw_zip = bytearray(enc_zip.read_bytes())
    lfh_idx = raw_zip.find(b"PK\x03\x04")
    cdh_idx = raw_zip.find(b"PK\x01\x02")
    assert lfh_idx != -1 and cdh_idx != -1
    raw_zip[lfh_idx + 6] |= 0x01
    raw_zip[cdh_idx + 8] |= 0x01
    enc_zip.write_bytes(bytes(raw_zip))
    errs_enc, _ = RUNNER.validate_package(enc_zip)
    assert any("encrypted" in e.lower() for e in errs_enc)

    # 6. CLI convert also uses bounded streaming extractor and rejects case-collision .mcpb
    bad_mcpb = tmp_path / "dup.mcpb"
    shutil.copy2(dup_zip, bad_mcpb)
    r_conv = _run_cli(["convert", str(bad_mcpb), "-o", str(tmp_path / "out-dup")])
    assert r_conv.returncode != 0


def test_p0_3_pack_pre_validates_guide_paths_before_writing(tmp_path: Path):
    pkg = tmp_path / "evil-pack"
    pkg.mkdir()
    m = _make_minimal_manifest("evil-pack", guides={"quick_html_zh": "../escaped.html", "quick_html_en": "guide-en.html"})
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")

    res = _run_cli(["pack", str(pkg), "-o", str(tmp_path / "out.oddotpkg")])
    assert res.returncode != 0
    # Crucial: NOTHING was written outside pkg (nor inside pkg) before validation failed!
    assert not (tmp_path / "escaped.html").exists()
    assert not (pkg / "guide-en.html").exists()


def test_p0_6_diff_permissions_full_manifest_and_wildcard_coverage():
    base = _make_minimal_manifest(
        "diff-demo",
        runtime={"type": "declarative", "kind": "http_json", "url": "https://api.example.com/v1", "mapping": {"id": "id", "title": "t", "body": "b"}},
        permissions={
            "network_domains": ["*.example.com"],
            "local_network": False,
            "filesystem": ["user_selected"],
            "clipboard": False,
            "macos_tcc": [],
            "process_exec": False,
            "write_tools": False,
            "redaction": ["phone", "secrets"],
        },
    )

    # Narrowing *.example.com -> api.example.com is covered (NOT expanded)
    narrowed = json.loads(json.dumps(base))
    narrowed["permissions"]["network_domains"] = ["api.example.com"]
    assert RUNNER.diff_permissions(base, narrowed)["expanded"] is False

    # Expanding api.example.com -> *.example.com IS expanded
    assert RUNNER.diff_permissions(narrowed, base)["expanded"] is True

    # Switching runtime.type -> expanded
    rt_switch = json.loads(json.dumps(base))
    rt_switch["runtime"] = {"type": "sync_command", "command": "python3", "args": ["adapter/sync.py"]}
    d_rt = RUNNER.diff_permissions(base, rt_switch)
    assert d_rt["expanded"] is True
    assert any(p.startswith("runtime_type_changed:") for p in d_rt["added_permissions"])

    # Switching declarative.kind -> expanded
    dk_switch = json.loads(json.dumps(base))
    dk_switch["runtime"]["kind"] = "local_file"
    d_dk = RUNNER.diff_permissions(base, dk_switch)
    assert d_dk["expanded"] is True
    assert any(p.startswith("declarative_kind_changed:") for p in d_dk["added_permissions"])

    # Changing runtime.command / args / cwd -> expanded
    stdio_old = _make_minimal_manifest(
        "diff-stdio",
        runtime={"type": "stdio_mcp", "command": "python3", "args": ["adapter/a.py"], "cwd": "adapter"},
        permissions={
            "network_domains": [], "local_network": False, "filesystem": ["user_selected"],
            "clipboard": False, "macos_tcc": [], "process_exec": True,
            "write_tools": False, "redaction": ["secrets"],
        },
    )
    stdio_new = json.loads(json.dumps(stdio_old))
    stdio_new["runtime"]["args"] = ["adapter/b.py"]
    stdio_new["runtime"]["cwd"] = "other"
    d_cmd = RUNNER.diff_permissions(stdio_old, stdio_new)
    assert d_cmd["expanded"] is True
    assert "runtime_args_changed" in d_cmd["added_permissions"]
    assert "runtime_cwd_changed" in d_cmd["added_permissions"]

    # Turning on allow_dynamic_local_endpoint -> expanded
    dyn = json.loads(json.dumps(base))
    dyn["runtime"]["allow_dynamic_local_endpoint"] = True
    d_dyn = RUNNER.diff_permissions(base, dyn)
    assert d_dyn["expanded"] is True
    assert "allow_dynamic_local_endpoint" in d_dyn["added_permissions"]


def test_p1_6_http_fetch_redirects_and_proxy_disabled():
    seen_headers: list[dict[str, str]] = []

    class TargetHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            seen_headers.append({k.lower(): v for k, v in self.headers.items()})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

    target_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), TargetHandler)
    target_port = target_srv.server_address[1]

    class RedirectHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _redirect(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target_port}/dest")
            self.end_headers()

        def do_GET(self):
            self._redirect()

        def do_POST(self):
            self._redirect()

    redir_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    redir_port = redir_srv.server_address[1]
    t1 = threading.Thread(target=target_srv.serve_forever, daemon=True)
    t2 = threading.Thread(target=redir_srv.serve_forever, daemon=True)
    t1.start()
    t2.start()
    try:
        # Cross-host (cross-origin) redirect on POST rejected
        with pytest.raises(RUNNER.RunnerError) as exc_post:
            RUNNER._http_fetch(f"http://127.0.0.1:{redir_port}/start", [], True, method="POST", body=b"{}")
        assert exc_post.value.code == "redirect_blocked"

        # Cross-host redirect on authenticated GET rejected
        with pytest.raises(RUNNER.RunnerError) as exc_auth:
            RUNNER._http_fetch(
                f"http://127.0.0.1:{redir_port}/start",
                [],
                True,
                method="GET",
                headers={"Authorization": "Bearer secret-tok"},
            )
        assert exc_auth.value.code == "redirect_blocked"

        # Unauthenticated cross-host GET strips non-safe headers
        status, _hdrs, raw = RUNNER._http_fetch(
            f"http://127.0.0.1:{redir_port}/start",
            [],
            True,
            method="GET",
            headers={"X-Custom-Header": "drop-me", "Accept": "application/json"},
        )
        assert status == 200 and raw == b'{"ok":true}'
        assert "x-custom-header" not in seen_headers[-1]
        assert seen_headers[-1].get("accept") == "application/json"
    finally:
        redir_srv.shutdown()
        redir_srv.server_close()
        target_srv.shutdown()
        target_srv.server_close()


def test_p1_8_filesystem_permission_required_and_interop_helpers(tmp_path: Path):
    sample = tmp_path / "data.json"
    sample.write_text('{"data":{"items":[{"id":"1","title":"T","body":"B"}]}}', encoding="utf-8")

    # 1. _extract_path strips leading $. cleanly
    obj = {"data": {"items": [{"id": "1", "title": "T"}]}}
    assert RUNNER._extract_path(obj, "$.data.items") == [{"id": "1", "title": "T"}]
    assert RUNNER._extract_path(obj, "data.items") == [{"id": "1", "title": "T"}]
    assert RUNNER._extract_path(obj, "$.data.items[0].title") == "T"

    # 2. _sync_declarative rejects empty permissions.filesystem on local_file AND local rss_atom
    pkg = tmp_path / "no-fs-pkg"
    pkg.mkdir()
    m = _make_minimal_manifest("no-fs-pkg")
    m["permissions"]["filesystem"] = []
    (pkg / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    rc, resp = _run_runner({"action": "sync", "package_dir": str(pkg), "staging_dir": str(tmp_path / "st1"), "scope": str(sample)})
    assert rc == 0 and resp["ok"] is False and resp["error"] == "permission_denied"

    rss_pkg = tmp_path / "no-fs-rss"
    rss_pkg.mkdir()
    rss_sample = tmp_path / "feed.xml"
    rss_sample.write_text("<rss><channel><item><guid>1</guid><title>T</title><description>D</description></item></channel></rss>", encoding="utf-8")
    m_rss = _make_minimal_manifest(
        "no-fs-rss",
        runtime={"type": "declarative", "kind": "rss_atom", "url": "https://hnrss.org/frontpage", "mapping": {"id": "guid", "title": "title", "body": "description"}},
        permissions={
            "network_domains": ["hnrss.org"], "local_network": False, "filesystem": [],
            "clipboard": False, "macos_tcc": [], "process_exec": False,
            "write_tools": False, "redaction": ["secrets"],
        },
    )
    (rss_pkg / "manifest.json").write_text(json.dumps(m_rss), encoding="utf-8")
    rc_r, resp_r = _run_runner({"action": "sync", "package_dir": str(rss_pkg), "staging_dir": str(tmp_path / "st_rss"), "scope": str(rss_sample)})
    assert rc_r == 0 and resp_r["ok"] is False and resp_r["error"] == "permission_denied"

    # 3. _sync_command accepts {"type": "state", "cursor": "..."}
    st_pkg = tmp_path / "state-sync"
    (st_pkg / "adapter").mkdir(parents=True)
    (st_pkg / "adapter" / "sync.py").write_text(
        'import json\nprint(json.dumps({"type":"record","id":"r1","title":"Hi","body":"Body"}))\n'
        'print(json.dumps({"type":"state","cursor":"cur-state-42"}))\n',
        encoding="utf-8",
    )
    m_st = _make_minimal_manifest(
        "state-sync",
        runtime={"type": "sync_command", "command": "python3", "args": ["adapter/sync.py"], "runtime_hint": "python"},
        permissions={
            "network_domains": [], "local_network": False, "filesystem": [],
            "clipboard": False, "macos_tcc": [], "process_exec": True,
            "write_tools": False, "redaction": ["secrets"],
        },
    )
    (st_pkg / "manifest.json").write_text(json.dumps(m_st), encoding="utf-8")
    rc_s, resp_s = _run_runner({"action": "sync", "package_dir": str(st_pkg), "staging_dir": str(tmp_path / "st2")})
    assert rc_s == 0 and resp_s["ok"] is True and resp_s["cursor"] == "cur-state-42"


def test_p1_9_p2_1_converted_outputs_and_all_examples_pass_ci_audit_and_aizuri_html(tmp_path: Path):
    ci_audit_path = REPO_ROOT / "connectors" / "open-platform" / "community-registry" / "scripts" / "ci_audit.py"

    # 1. All 4 reference examples pass ci_audit.py (default community mode!)
    for name in ("github-mcp-remote", "sqlite-mcp-stdio", "hn-rss-declarative", "csv-ledger-sync"):
        ex_dir = EXAMPLES_DIR / name
        proc = subprocess.run(
            [sys.executable, str(ci_audit_path), str(ex_dir), "--sdk-cli", str(CLI_PATH)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"ci_audit failed on {name}:\n{proc.stdout}\n{proc.stderr}"

    # Verify Aizuri palette, localized Chinese redaction, inline <code>, and no dev command leak in guide.html
    sq_html = (EXAMPLES_DIR / "sqlite-mcp-stdio" / "guide.html").read_text(encoding="utf-8")
    assert "#F4EEDF" in sq_html and "#FCF9F1" in sq_html and "#1D3657" in sq_html and "#315C70" in sq_html
    assert "#0C1420" in sq_html and "#121F31" in sq_html and "#A1C8D0" in sq_html and "#102030" in sq_html
    assert "<code>.sqlite3</code>" in sq_html
    assert "python3 adapter/server.py" not in sq_html
    assert "自动脱敏: 密钥" in sq_html
    csv_html = (EXAMPLES_DIR / "csv-ledger-sync" / "guide.html").read_text(encoding="utf-8")
    assert "手机号" in csv_html and "车牌" in csv_html and "票号" in csv_html

    # 2. Converted outputs from mcp-registry, mcpb, and codex pass ci_audit.py when placed under <id>/
    reg_remote = tmp_path / "server-remote.json"
    reg_remote.write_text(
        json.dumps(
            {
                "name": "io.github.exampleorg/weather-mcp",
                "version": "1.0.5",
                "description": "Official weather forecast MCP server",
                "remotes": [
                    {
                        "transport_type": "streamable-http",
                        "url": "https://mcp.weather.example.com/v1",
                        "headers": [{"name": "X-API-Key", "is_secret": True, "is_required": True}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out_reg = tmp_path / "weather-mcp"
    assert _run_cli(["convert", str(reg_remote), "-o", str(out_reg)]).returncode == 0
    assert len((out_reg / "README.md").read_text(encoding="utf-8")) >= 80
    assert len((out_reg / "README-en.md").read_text(encoding="utf-8")) >= 80
    m_reg = json.loads((out_reg / "manifest.json").read_text(encoding="utf-8"))
    assert len(m_reg.get("quick_steps") or []) >= 1
    p_audit = subprocess.run(
        [sys.executable, str(ci_audit_path), str(out_reg), "--sdk-cli", str(CLI_PATH)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert p_audit.returncode == 0, p_audit.stdout + p_audit.stderr

    # Synthetic .mcpb -> convert -> ci_audit.py
    mcpb_file = tmp_path / "acme.mcpb"
    with zipfile.ZipFile(mcpb_file, "w") as zf:
        zf.writestr(
            "manifest.json",
            json.dumps(
                {
                    "mcpb_version": "0.3",
                    "name": "acme-notes",
                    "version": "1.0.0",
                    "description": "Read Acme notes locally via MCP",
                    "author": {"name": "Acme"},
                    "server": {
                        "type": "python",
                        "mcp_config": {"command": "python3", "args": ["${__dirname}/server/main.py"]},
                    },
                }
            ),
        )
        zf.writestr("server/main.py", "print('ok')\n")
    out_mcpb = tmp_path / "acme-notes"
    assert _run_cli(["convert", str(mcpb_file), "-o", str(out_mcpb)]).returncode == 0
    assert len((out_mcpb / "README.md").read_text(encoding="utf-8")) >= 80
    assert len((out_mcpb / "README-en.md").read_text(encoding="utf-8")) >= 80
    p_audit_mcpb = subprocess.run(
        [sys.executable, str(ci_audit_path), str(out_mcpb), "--sdk-cli", str(CLI_PATH)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert p_audit_mcpb.returncode == 0, p_audit_mcpb.stdout + p_audit_mcpb.stderr

    # Synthetic Codex mcp.json -> convert -> ci_audit.py
    codex_dir = tmp_path / "codex-src"
    codex_dir.mkdir()
    (codex_dir / "plugin.json").write_text(
        json.dumps({"name": "linear-codex", "version": "1.0.0", "description": "Linear issues via remote MCP"}),
        encoding="utf-8",
    )
    (codex_dir / "mcp.json").write_text(
        json.dumps({"mcpServers": {"linear": {"url": "https://mcp.linear.app/mcp"}}}),
        encoding="utf-8",
    )
    out_codex = tmp_path / "linear-codex"
    assert _run_cli(["convert", str(codex_dir), "-o", str(out_codex)]).returncode == 0
    assert len((out_codex / "README.md").read_text(encoding="utf-8")) >= 80
    assert len((out_codex / "README-en.md").read_text(encoding="utf-8")) >= 80
    p_audit_codex = subprocess.run(
        [sys.executable, str(ci_audit_path), str(out_codex), "--sdk-cli", str(CLI_PATH)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert p_audit_codex.returncode == 0, p_audit_codex.stdout + p_audit_codex.stderr

    # 3. Byte-for-byte deterministic ZIP parity between oddot_connector.pack_package and build_registry.pack_oddotpkg
    build_reg_path = REPO_ROOT / "connectors" / "open-platform" / "community-registry" / "scripts" / "build_registry.py"
    build_reg = _load_module("build_registry_parity_test", build_reg_path)
    for name in ("github-mcp-remote", "sqlite-mcp-stdio", "hn-rss-declarative", "csv-ledger-sync"):
        ex_dir = EXAMPLES_DIR / name
        out_pkg = tmp_path / f"parity-{name}.oddotpkg"
        _, sha_cli, _ = CLI.pack_package(ex_dir, out_pkg, auto_guide=False)
        sha_br = hashlib.sha256(build_reg.pack_oddotpkg(ex_dir)).hexdigest()
        assert sha_cli == sha_br, f"Deterministic ZIP mismatch on {name}: cli={sha_cli} vs build_registry={sha_br}"

    # 4. Parent env scrubbing in CLI._scrubbed_runner_env
    old_oddot = os.environ.get("ODDOT_TEST_LEAK")
    old_openai = os.environ.get("OPENAI_API_KEY")
    os.environ["ODDOT_TEST_LEAK"] = "should-not-pass"
    os.environ["OPENAI_API_KEY"] = "sk-test-should-not-pass"
    try:
        scrubbed = CLI._scrubbed_runner_env()
        assert "ODDOT_TEST_LEAK" not in scrubbed
        assert "OPENAI_API_KEY" not in scrubbed
    finally:
        if old_oddot is None:
            os.environ.pop("ODDOT_TEST_LEAK", None)
        else:
            os.environ["ODDOT_TEST_LEAK"] = old_oddot
        if old_openai is None:
            os.environ.pop("OPENAI_API_KEY", None)
        else:
            os.environ["OPENAI_API_KEY"] = old_openai

    # 5. check_distribution.py requires OddotID/open_connector_runner.py
    dist_src = (REPO_ROOT / "connectors" / "tools" / "check_distribution.py").read_text(encoding="utf-8")
    assert "open_connector_runner" in dist_src


def test_bundled_runner_extends_ca_store_without_disabling_verification(tmp_path, monkeypatch):
    import ssl
    resources = tmp_path / "Oddot.app/Contents/Resources"
    ca = resources / "Connector/dependencies/certifi/cacert.pem"
    ca.parent.mkdir(parents=True)
    ca.touch()
    loaded = []
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", lambda self, cafile: loaded.append(cafile))
    monkeypatch.setattr(RUNNER, "__file__", str(resources / "OddotID/open_connector_runner.py"))
    ctx = RUNNER._connector_tls_context()
    assert loaded == [str(ca)]
    assert ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED
    ca.unlink()
    assert RUNNER._connector_tls_context().check_hostname
    assert len(loaded) == 1


def test_real_rss_title_entities_and_atom_text():
    rss = b"<rss><channel><item><title><![CDATA[BepiColombo&#039;s arrival]]></title></item></channel></rss>"
    assert RUNNER._parse_rss_atom_xml(rss)[0]["title"] == "BepiColombo's arrival"
    atom = b'<feed><entry><title type="html">A &amp;amp; B</title></entry><entry><title>3 &lt; 4</title></entry></feed>'
    assert [x["title"] for x in RUNNER._parse_rss_atom_xml(atom)] == ["A & B", "3 < 4"]


def test_explicit_local_feed_overrides_cli_sample(tmp_path):
    feed = tmp_path / "local news.xml"
    feed.write_text("<rss><channel><item><guid>local</guid><title>Local news</title></item></channel></rss>")
    ok, result = CLI.run_connector_test(EXAMPLES_DIR / "hn-rss-declarative", config={"local_feed_file": str(feed)})
    assert ok and result["events_count"] == 1 and result["sample_events"][0]["title"] == "Local news", result


@pytest.mark.parametrize("kind", ["file", "directory"])
def test_stdio_preflight_rejects_missing_wrong_type_and_link(tmp_path, kind):
    doc = tmp_path / "test.md"
    doc.touch()
    good, wrong = (doc, tmp_path) if kind == "file" else (tmp_path, doc)
    link = tmp_path / "link"
    link.symlink_to(good)
    field = {"key": "src", "type": kind, "required": True}
    spec = {"user_config": [field]}
    RUNNER._check_stdio_paths(spec, {"src": str(good)})
    for path in [wrong, tmp_path / "missing", link, "relative"]:
        with pytest.raises(RUNNER.RunnerError) as exc:
            RUNNER._check_stdio_paths(spec, {"src": str(path)})
        assert exc.value.code == "invalid_source_path"
    with pytest.raises(RUNNER.RunnerError):
        RUNNER._check_stdio_paths(spec, {})
    field["required"] = False
    RUNNER._check_stdio_paths(spec, {"src": ""})


def test_cli_live_feed_does_not_substitute_sample(monkeypatch):
    calls = []
    def record(payload):
        calls.append(payload)
        return 1, {"ok": False, "error": "test_stop_before_network"}
    monkeypatch.setattr(CLI, "_run_runner_subprocess", record)
    CLI.run_connector_test(EXAMPLES_DIR / "hn-rss-declarative", live=True)
    assert calls[0]["scope"] == "" and not calls[0]["config"].get("local_feed_file")


def test_cli_reports_discovery_only():
    ok, result = CLI.run_connector_test(EXAMPLES_DIR / "sqlite-mcp-stdio")
    assert ok and result["verification"] == "tool_discovery_only"
    assert len(result["mcp_tools"]) == 4

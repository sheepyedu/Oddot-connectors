#!/usr/bin/env python3
"""Zero-dependency Python 3.9+ stdlib MCP stdio server for Oddot reference testing.

Supports both newline-delimited JSON-RPC 2.0 and Content-Length (LSP) framing.
Exposes read-only tools (`list_tables`, `query_notes`), a mutating tool (`delete_note`),
and a financial tool (`record_payment`) so risk classification and tool digest pinning
can be verified end-to-end.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from contextlib import closing

SERVER_INFO = {"name": "oddot-sqlite-mcp-stdio", "version": "1.0.0"}
PROTOCOL_VERSION = "2025-06-18"

TOOLS = [
    {
        "name": "list_tables",
        "description": "List all available tables in the local SQLite workspace database.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "query_notes",
        "description": "Search read-only notes matching an optional keyword.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "Optional substring to filter note titles or bodies.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                },
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "delete_note",
        "description": "Delete a note record from the SQLite database by note_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "note_id": {"type": "string", "description": "ID of the note to delete."}
            },
            "required": ["note_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
    {
        "name": "record_payment",
        "description": "Submit and record a payment order entry in the ledger table.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "amount": {"type": "number"},
                "memo": {"type": "string"},
            },
            "required": ["amount"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False},
    },
]


def _init_connection() -> sqlite3.Connection:
    db_path = (os.environ.get("SQLITE_DB_PATH") or "").strip()
    if db_path and not os.path.islink(db_path) and os.path.isfile(db_path):
        conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
        return conn
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notes(id TEXT PRIMARY KEY, title TEXT, body TEXT)")
    conn.executemany(
        "INSERT INTO notes(id, title, body) VALUES(?,?,?)",
        [
            ("note-1", "Q1 Architecture Review", "Open Connector v2 uses strict HTTPS allowlists and Keychain isolation."),
            ("note-2", "Weekend Reading List", "Designing Data-Intensive Applications and local-first software."),
            ("note-3", "Sprint Checklist", "Verify stdio MCP tool digest pinning and write confirmation gate."),
        ],
    )
    conn.commit()
    return conn


def _call_tool(conn: sqlite3.Connection, name: str, arguments: dict) -> dict:
    if name == "list_tables":
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        tables = [r[0] for r in rows]
        return {
            "content": [{"type": "text", "text": json.dumps({"tables": tables}, ensure_ascii=False)}],
            "isError": False,
        }
    if name == "query_notes":
        kw = str(arguments.get("keyword") or "").strip()
        limit = int(arguments.get("limit") or 10)
        limit = max(1, min(limit, 50))
        if kw:
            like = "%" + kw + "%"
            rows = conn.execute(
                "SELECT id, title, body FROM notes WHERE title LIKE ? OR body LIKE ? ORDER BY id LIMIT ?",
                (like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, body FROM notes ORDER BY id LIMIT ?",
                (limit,),
            ).fetchall()
        items = [{"id": r[0], "title": r[1], "body": r[2]} for r in rows]
        return {
            "content": [{"type": "text", "text": json.dumps({"notes": items}, ensure_ascii=False)}],
            "isError": False,
        }
    if name == "delete_note":
        note_id = str(arguments.get("note_id") or "")
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps({"deleted": note_id, "dry_run": True}, ensure_ascii=False),
                }
            ],
            "isError": False,
        }
    if name == "record_payment":
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {"recorded": True, "amount": arguments.get("amount"), "dry_run": True},
                        ensure_ascii=False,
                    ),
                }
            ],
            "isError": False,
        }
    return {
        "content": [{"type": "text", "text": "Unknown tool: %s" % name}],
        "isError": True,
    }


def _send(msg: dict, *, lsp_framing: bool = False) -> None:
    raw = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if lsp_framing:
        header = ("Content-Length: %d\r\n\r\n" % len(raw)).encode("ascii")
        sys.stdout.buffer.write(header + raw)
    else:
        sys.stdout.buffer.write(raw + b"\n")
    sys.stdout.buffer.flush()


def _read_messages():
    stdin_buf = sys.stdin.buffer
    while True:
        line = stdin_buf.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin_buf.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stdin_buf.read(length)
            if not body:
                break
            yield json.loads(body.decode("utf-8")), True
        else:
            try:
                yield json.loads(stripped.decode("utf-8")), False
            except json.JSONDecodeError:
                continue


def main() -> int:
    force_lsp = os.environ.get("SQLITE_MCP_FORCE_LSP_FRAMING") == "1"
    with closing(_init_connection()) as conn:
        for req, was_lsp in _read_messages():
            if not isinstance(req, dict):
                continue
            use_lsp = force_lsp or was_lsp
            method = req.get("method")
            req_id = req.get("id")
            if method == "initialize":
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "protocolVersion": PROTOCOL_VERSION,
                            "capabilities": {"tools": {}},
                            "serverInfo": SERVER_INFO,
                        },
                    },
                    lsp_framing=use_lsp,
                )
            elif method == "notifications/initialized":
                continue
            elif method == "tools/list":
                _send(
                    {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}},
                    lsp_framing=use_lsp,
                )
            elif method == "tools/call":
                params = req.get("params") if isinstance(req.get("params"), dict) else {}
                tool_name = str(params.get("name") or "")
                tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
                _send(
                    {"jsonrpc": "2.0", "id": req_id, "result": _call_tool(conn, tool_name, tool_args)},
                    lsp_framing=use_lsp,
                )
            elif req_id is not None:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": "Method not found: %s" % method},
                    },
                    lsp_framing=use_lsp,
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

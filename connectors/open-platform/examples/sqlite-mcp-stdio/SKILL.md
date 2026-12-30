---
name: sqlite-mcp-stdio
description: Query local SQLite notes and tables offline via a stdlib Stdio MCP server.
---

# Local SQLite MCP Skill

- Use `list_tables` first to discover available tables.
- Use `query_notes` with a short `keyword` to search local records.
- `delete_note` (mutating) and `record_payment` (financial) always require explicit user confirmation.

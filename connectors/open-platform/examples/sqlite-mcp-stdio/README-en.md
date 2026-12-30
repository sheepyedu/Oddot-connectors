# Local SQLite MCP (Stdio)

Zero-dependency Python stdlib Stdio MCP reference connector. Demonstrates offline JSON-RPC 2.0 `initialize`, `tools/list`, and `tools/call` along with automatic `read` / `mutating` / `financial` risk classification and canonical SHA-256 tool digest pinning.

## Exposed Tools

- `list_tables` (`read`): list tables in the SQLite workspace
- `query_notes` (`read`): keyword search across local notes
- `delete_note` (`mutating`): delete a note by ID (guarded by confirmation)
- `record_payment` (`financial`): submit a payment ledger entry (guarded by high-risk confirmation)

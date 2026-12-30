# GitHub Remote MCP

Connect Oddot to GitHub's official Streamable HTTP MCP server (`https://api.githubcopilot.com/mcp/`) to query repositories, issues, and pull requests.

## 2-Click Setup

1. Click **Create GitHub Token** to generate a minimal read-only Fine-Grained PAT.
2. Paste the token (or a full `mcpServers` JSON snippet via smart paste) into Oddot and click Connect.

## Security & Privacy

- Strict HTTPS allowlist restricted to `api.githubcopilot.com`.
- Credentials stay isolated in macOS Keychain and are never echoed to logs or SQLite snapshots.
- Sampling is disabled (`disable_sampling: true`) and write tools remain disabled by default.

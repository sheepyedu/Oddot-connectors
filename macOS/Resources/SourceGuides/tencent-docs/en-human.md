# Tencent Docs

Recent document index and official remote MCP tools

> **Channel**: Official (built-in) · **Estimated clicks**: 2–3 · **Official portal**: https://docs.qq.com/open/auth/mcp.html

## Setup steps

![Tencent Docs setup workflow](../../GuideImages/tencent-docs/en.svg)

![Tencent Docs official portal screenshot](../../GuideImages/tencent-docs/portal.png)

![Oddot setup screen](../../GuideImages/tencent-docs/ui-zh.png)

1. Tencent Docs · Visit https://docs.qq.com/open/auth/mcp.html with QQ or WeChat and generate a 1-year personal MCP token.

2. Oddot · Open Tencent Docs in Oddot and paste your personal MCP token. The official remote MCP endpoint is preset, and your token stays only in macOS Keychain.

3. Connect and sync · Click Connect and sync to index your recent online documents and verify the count and timestamp.

4. Home chat tools · Once connected, call Tencent Docs official remote MCP tools from Home chat to read or edit docs, spreadsheets, mind maps and flowcharts. Any write operation requires your explicit confirmation first.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Refreshes your recent document index every 20 minutes while Oddot runs; document contents are fetched on demand in chat.
- When "Use in Oddot" is enabled, synced index entries can inform search, Dreaming and reviews, and may be sent to your selected model.
- Pause or disconnect anytime in details to clear local credentials and snapshots, and revoke unused or expiring tokens on Tencent Docs.

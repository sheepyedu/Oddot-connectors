# Local Market MCP

Local FinanceMCP, AKShare-One or akshare-mcp read-only bridge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community self-hosted bridge · **Estimated clicks**: 2 · **Project**: https://github.com/guangxiangdebizi/FinanceMCP

## Setup steps

![Local Market MCP setup workflow](../../GuideImages/finance-local/en.svg)

![Oddot setup screen](../../GuideImages/finance-local/ui-zh.png)

1. Start a local market MCP server · Run `FinanceMCP` (`:3000/mcp`), `AKShare-One` (`:8081/mcp`) or `akshare-mcp` (`:8000/mcp`) on your Mac or trusted LAN with upstream data credentials kept inside your local process (or double-click the bundled `.command` script to probe running ports).

2. 1-click auto-detected port fill in Oddot · Open Local Market MCP: Oddot automatically probes localhost `:3000`, `:8081` and `:8000` on open and displays green 1-click fill chips for any running server (presets for `FinanceMCP :3000/mcp`, `AKShare-One :8081/mcp` and `Local :8000/mcp` are also available; optional local token supports Smart paste).

3. Verify read-only tools · Check the third-party confirmation and click Connect and sync to validate connectivity and load read-only market and filing tools.

4. Query quotes & filings in Home chat · Enable Use in Oddot to compare equities, funds, macro indicators and public financial statements.

## Privacy & security

- Self-hosted local/LAN bridge: Restricts endpoints to loopback, private LAN or `.local` hosts only (blocks untrusted public hosts and cloud metadata IPs to prevent SSRF).
- Strictly read-only: Never connects to brokerage trading accounts and never places orders, cancels trades or transfers funds.
- Research disclaimer: Quotes and financial metrics are for personal research only and are not investment advice; data may be delayed — always verify against official exchange filings.

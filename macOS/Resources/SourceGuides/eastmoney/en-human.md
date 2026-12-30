# Eastmoney Miaoxiang

Equities, funds, bonds, stock screening, research and filings

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://ai.eastmoney.com/skills

## Setup steps

![Eastmoney Miaoxiang setup workflow](../../GuideImages/eastmoney/en.svg)

![Eastmoney Miaoxiang official portal screenshot](../../GuideImages/eastmoney/portal.png)

![Oddot setup screen](../../GuideImages/eastmoney/ui-zh.png)

1. Eastmoney Miaoxiang portal · Sign in at https://mxapi.eastmoney.com, open key management and copy your personal API key.

2. Oddot · Open Eastmoney Miaoxiang in Oddot and paste your API key. Oddot connects directly to the official remote MCP (https://mxapi.eastmoney.com/mxds/mcp) and stores your key only in macOS Keychain.

3. Verify connection · Confirm the third-party notice and click Connect and sync to check connectivity and available market, screening, research and filing tools.

4. Home chat research · Query quotes for equities, funds and bonds, run multi-factor stock screens, and search broker research reports and corporate filings directly in Home chat.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Strictly read-only market and research queries: never links to brokerage funding accounts and cannot place trades or transfer funds. All returned data is informational only and is not investment advice.
- Your API key stays only in macOS Keychain; only the tickers, filter rules or keywords from your query are sent to the official endpoint.
- Pause or disconnect anytime in details to clear the local key, and rotate or disable keys in the Eastmoney Miaoxiang console.

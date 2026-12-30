# SMZDM Haina Deals

Official Haina MCP/REST deal search and local price watchlist import

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2 · **Official portal**: https://ai.zhidemai.com/skills

## Setup steps

![SMZDM Haina Deals setup workflow](../../GuideImages/smzdm/en.svg)

![SMZDM Haina Deals official portal screenshot](../../GuideImages/smzdm/portal.png)

![Oddot setup screen](../../GuideImages/smzdm/ui-zh.png)

1. Get an official Haina API key or local watchlist · Visit SMZDM Haina Skills (https://ai.zhidemai.com/skills) to obtain an official `x-api-key`, or double-click the bundled `.command` script to place a local JSON/CSV deal watchlist in `~/Documents/Oddot-Imports/smzdm/` (includes `sample-smzdm.json`).

2. Connect in Oddot with Smart paste · Open SMZDM Haina Deals: click Smart paste to extract your `x-api-key` from an MCP JSON, `curl` snippet or raw key and leave scope blank to connect directly to `https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp`. For local watchlists, Oddot auto-detects the import folder on open or accepts drag-and-drop.

3. Verify connection & price fields · Check the third-party confirmation and click Connect and sync. Oddot validates Haina read-only deal tools and keeps page price, coupon conditions and estimated final price strictly separate.

4. Compare deals read-only in Home chat · Enable Use in Oddot to compare product deals and coupon thresholds; click through to the merchant checkout page to confirm live pricing before buying.

## Privacy & security

- Official channel: Connects to official SMZDM Haina Streamable HTTP MCP (`https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp`, `x-api-key` header) or imports local user-provided watchlists without web scraping.
- Read-only & price accuracy: Strictly read-only — never places orders or claims coupons automatically. Page prices, coupon rules and estimated final prices remain distinct; verify live checkout totals on the store page.
- Credential & file safety: Keys stay in macOS Keychain with HTTPS allowlists and no redirects; local imports reject symlinks and files >64 MiB. Disconnect anytime to clear credentials and cache.

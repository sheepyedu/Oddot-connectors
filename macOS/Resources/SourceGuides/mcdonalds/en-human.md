# McDonald's

Nearby stores, menus, coupons, pricing and ordering

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://open.mcd.cn/mcp

## Setup steps

![McDonald's setup workflow](../../GuideImages/mcdonalds/en.svg)

![McDonald's official portal screenshot](../../GuideImages/mcdonalds/portal.png)

![Oddot setup screen](../../GuideImages/mcdonalds/ui-zh.png)

1. McDonald's MCP portal · Visit https://open.mcd.cn/mcp, sign in and copy your free personal MCP token.

2. Oddot · Open McDonald's in Oddot and paste the MCP token. Oddot connects directly to the official endpoint (https://mcp.mcd.cn) and saves your token only in macOS Keychain.

3. Verify connection · Click Connect and sync to confirm server connectivity and available tools.

4. Browse, price and confirm actions · Checking nearby stores, live menus and prices runs automatically. Before claiming coupons or creating an actual order, Oddot displays a confirmation dialog; payment must be completed in the McDonald's app.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Oddot never charges automatically and never stores payment credentials; final payment always takes place in the official McDonald's app.
- Your MCP token is saved only in macOS Keychain. Pause or disconnect anytime in details, and revoke or rotate tokens at https://open.mcd.cn/mcp.

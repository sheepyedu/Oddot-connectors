# Tianyancha

Company graph, equity penetration and due diligence

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2 · **Official portal**: https://open.tianyancha.com

## Setup steps

![Tianyancha setup workflow](../../GuideImages/tianyancha/en.svg)

![Tianyancha official portal screenshot](../../GuideImages/tianyancha/portal.png)

![Oddot setup screen](../../GuideImages/tianyancha/ui-zh.png)

1. Get credentials from Tianyancha Open Platform · Sign in at https://open.tianyancha.com to obtain an OAuth Bearer token or static API key (or double-click the bundled `.command` script).

2. Select `/mcp` or `/v1` preset & Smart paste · Open Tianyancha in Oddot: choose `OAuth (/mcp)` (blank scope -> `https://mcp.tianyancha.com/mcp`) for OAuth Bearer tokens, or click `API Key (/v1)` (`https://mcp.tianyancha.com/v1`) for static keys, then click Smart paste to fill credentials into macOS Keychain.

3. Verify connection · Check the third-party confirmation and click Connect and sync to load the read-only company graph and due-diligence tools.

4. Query equity graphs in Home chat · Look up company profiles, multi-layer ownership penetration, beneficial owners and compliance risks by company name or credit code.

## Privacy & security

- Official remote MCP channel: Supports both official endpoints — OAuth Bearer (`https://mcp.tianyancha.com/mcp`) and static API key (`https://mcp.tianyancha.com/v1`) — with HTTPS allowlists and no redirects.
- Read-only & quota limits: Strictly read-only lookups; available datasets and usage quotas follow your Tianyancha Open Platform plan.
- Keychain security: Credentials stay in macOS Keychain and only explicitly requested queries are sent; disconnect anytime and rotate tokens at https://open.tianyancha.com.

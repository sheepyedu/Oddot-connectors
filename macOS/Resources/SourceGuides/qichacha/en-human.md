# Qichacha

Company registry, judicial risk, IP and executive lookup

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2 · **Official portal**: https://agent.qcc.com

## Setup steps

![Qichacha setup workflow](../../GuideImages/qichacha/en.svg)

![Qichacha official portal screenshot](../../GuideImages/qichacha/portal.png)

![Oddot setup screen](../../GuideImages/qichacha/ui-zh.png)

1. Get a Qichacha MCP token · Sign in at https://agent.qcc.com to obtain your Bearer token (personal accounts include the 5 core databases covering registry, risk, operations, IP and executives), or double-click the bundled `.command` script.

2. Pick a sub-endpoint & Smart paste · Open Qichacha in Oddot: leave scope blank for default `/mcp/company/stream`, or click one-click presets for `/mcp/risk/stream` (Risk), `/mcp/ipr/stream` (IPR) or `/mcp/operation/stream` (Operation), then click Smart paste to fill your token (saved to Keychain).

3. Verify connection · Check the third-party confirmation and click Connect and sync to load the verified read-only tool catalog.

4. Run company due diligence in Home chat · Query company registry profiles, litigation/dishonest risks, trademarks/patents and executive affiliations on demand.

## Privacy & security

- Official remote MCP channel: Connects directly to `https://agent.qcc.com` sub-endpoints (`/mcp/company/stream`, `/mcp/risk/stream`, `/mcp/ipr/stream`, `/mcp/operation/stream`) with HTTPS allowlists and redirects blocked.
- Account tiers & quotas: Core 5 databases are available on personal accounts; advanced datasets and quotas follow your Qichacha account tier.
- Read-only & Keychain security: Strictly read-only public business lookups; tokens stay in macOS Keychain and can be revoked anytime at https://agent.qcc.com.

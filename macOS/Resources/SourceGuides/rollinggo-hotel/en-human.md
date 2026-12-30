# RollingGo Hotel

Live hotel prices, room policies and filter tags

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2 · **Official portal**: https://rollinggo.store/apply

## Setup steps

![RollingGo Hotel setup workflow](../../GuideImages/rollinggo-hotel/en.svg)

![RollingGo Hotel official portal screenshot](../../GuideImages/rollinggo-hotel/portal.png)

![Oddot setup screen](../../GuideImages/rollinggo-hotel/ui-zh.png)

1. Apply for a free RollingGo API key · Visit https://rollinggo.store/apply to register and get a free API key (or double-click the bundled `.command` script).

2. Pick endpoint node & Smart paste · Open RollingGo Hotel in Oddot, select your service endpoint — Mainland (`https://mcp.rollinggo.cn/mcp`) or Other regions (`https://mcp.rollinggo.ai/mcp`) — then click Smart paste to extract your API key from JSON, `curl` or raw text (saved to macOS Keychain).

3. Verify connection · Check the third-party confirmation and click Connect and sync to load the official hotel search tools.

4. Search read-only & confirm bookings · Search live room prices, refund policies and amenity filters in Home chat automatically; any booking or payment tool is strictly confirmation-gated and completed externally via Alipay.

## Privacy & security

- Official remote MCP channel: Free key via https://rollinggo.store/apply supporting both official endpoints (`mcp.rollinggo.cn` and `mcp.rollinggo.ai`) with HTTPS allowlists and no redirects.
- Financial confirmation gate: Price and policy lookups run read-only; any booking or checkout requires explicit user confirmation and external Alipay payment — Oddot never charges automatically.
- Credential safety: API keys stay in macOS Keychain; disconnect anytime to remove local keys and cache.

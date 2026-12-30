# Luckin Coffee

In-store pickup lookup, menu pricing and confirmed ordering

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://open.lkcoffee.com/mcp

## Setup steps

![Luckin Coffee setup workflow](../../GuideImages/luckin-coffee/en.svg)

![Luckin Coffee official portal screenshot](../../GuideImages/luckin-coffee/portal.png)

![Oddot setup screen](../../GuideImages/luckin-coffee/ui-zh.png)

1. Luckin Open Platform · Sign in with your Luckin account at https://open.lkcoffee.com/mcp, enable personal MCP access and copy your token (tokens remain valid for roughly 30 days and require periodic renewal).

2. Oddot · Open Luckin Coffee in Oddot and paste your personal MCP token. Oddot connects directly to Luckin's official remote MCP (https://gwmcp.lkcoffee.com/order/user/mcp) and saves your token only in macOS Keychain.

3. Verify connection · Confirm the third-party notice and click Connect and sync to confirm connectivity and available store, menu and order tools.

4. Browse, price and order pickup · Looking up nearby pickup stores, drink customizations, coupon pricing and pickup codes runs automatically in Home chat; only in-store pickup is supported (delivery is not supported). Before creating any order, Oddot always shows a confirmation dialog to review store, items and total; payment is completed via the official checkout link or Luckin app.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Pickup-only scope and payment: Only in-store pickup ordering is supported (no delivery). Oddot never charges automatically; final payment always happens in the official checkout page or Luckin app.
- Token renewal: Personal Luckin MCP tokens expire after approximately 30 days. Regenerate a fresh token on the official portal and update it in Oddot when needed; Oddot never stores your account password.
- Your token stays only in macOS Keychain. Pause or disconnect anytime in details, and revoke old tokens on Luckin's open platform.

# Didi Ride

Live ride hailing, fare estimates, trip status and routes

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://mcp.didichuxing.com

## Setup steps

![Didi Ride setup workflow](../../GuideImages/didi-ride/en.svg)

![Didi Ride official portal screenshot](../../GuideImages/didi-ride/portal.png)

![Oddot setup screen](../../GuideImages/didi-ride/ui-zh.png)

1. Didi MCP portal · Sign in with your personal Didi account at https://mcp.didichuxing.com to activate and copy your personal MCP key (note the distinction between the official sandbox and production endpoints; production calls create real trips and charges).

2. Oddot · Open Didi Ride in Oddot and paste your personal MCP key. Oddot connects directly to Didi's official remote MCP (https://mcp.didichuxing.com/mcp-servers) and stores your key only in macOS Keychain.

3. Verify connection · Confirm the third-party notice and click Connect and sync to verify connectivity and available ride tools.

4. Estimates and confirmed rides · Checking vehicle options, fare estimates, route plans and active trip status runs automatically in Home chat. Before placing or canceling any real ride order, Oddot always displays a high-risk confirmation dialog so you can review pickup, destination, car tier and estimated fare.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Auto-pay risk notice: Didi MCP is bound to your personal Didi account. If password-free payment or pay-after-ride is enabled on your Didi app, WeChat Pay or Alipay account, completed rides will be charged automatically through that channel. Always verify every confirmation prompt carefully to avoid unintended bookings or cancellation fees.
- Oddot never stores your payment passwords or card credentials, and every booking or cancellation is gated behind mandatory manual confirmation.
- Your MCP key is stored only in macOS Keychain. Pause or disconnect anytime in details to clear local credentials, and rotate or revoke your key on Didi's portal.

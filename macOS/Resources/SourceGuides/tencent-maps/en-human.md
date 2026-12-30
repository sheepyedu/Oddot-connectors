# Tencent Maps

Official Tencent Location MCP, place search and geocoding

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://lbs.qq.com/dev/console/application/mine

## Setup steps

![Tencent Maps setup workflow](../../GuideImages/tencent-maps/en.svg)

![Tencent Maps official portal screenshot](../../GuideImages/tencent-maps/portal.png)

![Oddot setup screen](../../GuideImages/tencent-maps/ui-zh.png)

1. Tencent Location Console · Sign in at https://lbs.qq.com/dev/console/application/mine, create an app key, enable WebServiceAPI and official MCP access, and review your daily quota settings. You can also double-click the bundled `.command` helper script from the kit for guided setup.

2. Connect in Oddot · Open Tencent Maps in Oddot and paste your Tencent Location key (or a Bearer token prefixed with `Bearer `). Your credential is stored only in macOS Keychain.

3. Verify connection · Confirm the third-party notice and click Connect and sync to connect directly to the official remote MCP (`https://mcp.map.qq.com/mcp`) and inspect available tools.

4. Search places and geocode · Run read-only POI searches and forward or reverse geocoding via official `apis.map.qq.com` endpoints. Oddot clearly separates auth failures (status 110/111/120), quota limits (121), empty payloads, and valid zero-match queries.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Integration type: Official Tencent Location Services remote MCP (`https://mcp.map.qq.com/mcp`) and read-only WebService API (`https://apis.map.qq.com`), over HTTPS with no third-party proxy.
- Privacy boundary: Only the place or coordinate in your current question is sent. Oddot never collects location history and never infers home addresses or personal trips.
- Quota & errors: Request quotas and IP/domain allowlists follow your Tencent console configuration. Status 121 halts cleanly without leaking credentials.
- Your key stays in macOS Keychain and is redacted from summaries and errors. Disconnect anytime in Oddot and revoke or rotate the key in Tencent's console.

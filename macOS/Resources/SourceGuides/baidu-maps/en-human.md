# Baidu Maps

Live routes, nearby POI search, geocoding and travel lookup

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://lbsyun.baidu.com/apiconsole/key

## Setup steps

![Baidu Maps setup workflow](../../GuideImages/baidu-maps/en.svg)

![Baidu Maps official portal screenshot](../../GuideImages/baidu-maps/portal.png)

![Oddot setup screen](../../GuideImages/baidu-maps/ui-zh.png)

1. Baidu Maps Open Platform · Sign in at https://lbsyun.baidu.com/apiconsole/key to create a Server-type AK, or obtain a Map Agent Plan Bearer token from Baidu Maps MCP console. You can also double-click the bundled `.command` helper script in the downloadable kit to open the portal and check format offline.

2. Connect in Oddot · Open Baidu Maps in Oddot and paste your Map Agent Plan token (sent via Authorization Bearer) or your 32-character Server AK (auto-detected for server AK mode; enter `ak` in the optional scope field if you want to force AK mode).

3. Verify connection · Confirm the third-party notice and click Connect and sync to verify connectivity with the official remote MCP (`https://mcp.map.baidu.com/mcp`) and list available tools.

4. Query from Home chat · Ask for route planning, nearby POI lookup, geocoding and transit references in Home chat, backed by official MCP tools and Place v2 read-only REST fallback.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Integration type: Official Baidu Maps Remote Streamable HTTP MCP (`https://mcp.map.baidu.com/mcp`) and official Place v2 read-only REST API (`https://api.map.baidu.com`).
- Location privacy: Oddot sends only the place or route mentioned in your current prompt. It never reads device location history and never infers your home or workplace address from a single query.
- Credential hygiene: Your token or AK is stored only in macOS Keychain. Query parameters are automatically redacted from summaries and errors, and never logged in plaintext.
- Pause or disconnect anytime in Oddot to remove local credentials, and rotate or revoke your key in the Baidu Maps LBS console.

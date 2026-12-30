# Amap Maps

Routes, nearby places, geocoding and navigation links

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://lbs.amap.com

## Setup steps

![Amap Maps setup workflow](../../GuideImages/amap-maps/en.svg)

![Amap Maps official portal screenshot](../../GuideImages/amap-maps/portal.png)

![Oddot setup screen](../../GuideImages/amap-maps/ui-zh.png)

1. Amap Open Platform · Sign in at https://lbs.amap.com, create an app in the console and apply for a Web Service API key.

2. Oddot · Open Amap Maps in Oddot and paste the Web Service API key. Oddot connects directly to Amap's official remote MCP (https://mcp.amap.com/mcp) and stores your key only in macOS Keychain.

3. Verify connection · Click Connect and sync to confirm server connectivity and available tools.

4. Home chat tools · Ask Oddot in Home chat for live route planning, nearby POI search, geocoding coordinates, and deep links to launch navigation or ride-hailing in Amap.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Connects directly to Amap's official remote MCP on demand without reading private device location history.
- Your API key is stored only in macOS Keychain; only the places and route criteria in your query are sent to Amap.
- Pause or disconnect anytime in details to clear the local key, and manage or rotate keys in the Amap console.

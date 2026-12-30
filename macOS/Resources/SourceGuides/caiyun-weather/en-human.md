# Caiyun Weather

Live weather, air quality, forecasts and alerts

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://platform.caiyunapp.com

## Setup steps

![Caiyun Weather setup workflow](../../GuideImages/caiyun-weather/en.svg)

![Caiyun Weather official portal screenshot](../../GuideImages/caiyun-weather/portal.png)

![Oddot setup screen](../../GuideImages/caiyun-weather/ui-zh.png)

1. Caiyun Open Platform · Sign in at https://platform.caiyunapp.com, create an app and obtain your API key.

2. Oddot · Open Caiyun Weather in Oddot and paste your API key. Oddot connects directly to Caiyun's official remote MCP (https://mcp-weather.caiyunapp.com/mcp) and saves your key only in macOS Keychain.

3. Verify connection · Click Connect and sync to check server connectivity and tool availability.

4. Home chat queries · Query live weather, AQI, precipitation forecasts and severe weather alerts by latitude and longitude. The free tier supports 3-day forecasts and pairs smoothly with Amap Maps geocoding for place lookups.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Read-only weather queries only; Oddot never reads or uploads your device location history.
- Your API key stays strictly in macOS Keychain; only requested coordinates are sent to Caiyun.
- Pause or disconnect anytime in details to clear the local key, and manage quotas on the Caiyun platform.

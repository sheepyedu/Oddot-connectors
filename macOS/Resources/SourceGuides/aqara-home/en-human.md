# Aqara Home

Smart home devices, scenes, automations and energy lookup

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2 · **Official portal**: https://developer.aqara.com

## Setup steps

![Aqara Home setup workflow](../../GuideImages/aqara-home/en.svg)

![Oddot setup screen](../../GuideImages/aqara-home/ui-zh.png)

1. Match account region & get token · Sign in to the Aqara portal matching your account region (`https://developer.aqara.com` for China accounts or `https://agent.aqara.com/login` for other regions) to generate an MCP token, or double-click the bundled `.command` script.

2. Select matching region & Smart paste · Open Aqara Home in Oddot, pick **China (`ai-echo.aqara.cn`)** (`https://ai-echo.aqara.cn/echo/mcp`) or **Other regions (`agent.aqara.com`)** (`https://agent.aqara.com/open/mcp`) so it matches your account, then click Smart paste to fill your token into macOS Keychain.

3. Verify connection · Check the third-party confirmation and click Connect and sync. If authentication fails (401), verify the selected service region matches your Aqara account region.

4. Read sensors & confirm device actions · Device status, sensor readings and energy lookups run read-only; turning devices on/off, triggering scenes or editing automations always requires explicit confirmation.

## Privacy & security

- Official dual-region MCP channel: Connects directly to official Aqara endpoints (`ai-echo.aqara.cn` or `agent.aqara.com`) with HTTPS allowlists and redirects blocked.
- Physical safety confirmation gate: Status and energy queries are read-only; all control, scene and lock/alarm actions require explicit user confirmation. Avoid putting door locks or alarm disarm in automated scenes.
- Credential safety: Oddot never stores your Aqara password; tokens stay in macOS Keychain and can be revoked anytime on the Aqara portal.

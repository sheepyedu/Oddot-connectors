# DingTalk

Organization tasks, calendar & docs (Cloud / Local / MCP modes)

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / Local / Bridge · **Estimated clicks**: 2–3 · **Official portal**: https://open-dev.dingtalk.com

## Setup steps

![DingTalk setup workflow](../../GuideImages/dingtalk/en.svg)

![DingTalk official portal screenshot](../../GuideImages/dingtalk/portal.png)

![Oddot setup screen](../../GuideImages/dingtalk/ui-zh.png)

1. Pick one of 3 supported modes · Open DingTalk in Oddot and switch the segmented control: **Cloud OpenAPI** (requires organization admin read-only scopes at https://open-dev.dingtalk.com), **Local export** (offline JSON/JSONL snapshots, no admin approval needed), or **Local MCP bridge** (local/LAN DingTalk MCP server).

2. Configure your chosen mode · **Cloud OpenAPI**: enter your `unionId`, pick scope (To-dos / Calendar / All), and click Smart paste to fill the organization access token. **Local export**: auto-detects `~/Documents/Oddot-Imports/dingtalk/` on open, accepts drag-and-drop, or run the bundled `.command` script (`sample-dingtalk.jsonl` included; leave token blank). **Local MCP bridge**: click the `http://127.0.0.1:8080/mcp` preset.

3. Confirm scope and sync · Check the third-party confirmation and click Connect and sync, then verify record count and timestamp.

4. Search tasks & schedules · Enable Use in Oddot to query synced DingTalk tasks, calendar items and document metadata in Home chat.

## Privacy & security

- Official 3-mode compliance: Cloud OpenAPI calls only approved read-only DingTalk endpoints (never reads local chat databases); Local export runs 100% offline; Local MCP bridge allows loopback/LAN hosts only to prevent SSRF.
- Enterprise governance: Refreshes every 20 minutes while Oddot runs; verify organization data policy before enabling Use in Oddot with external models.
- Credential & file safety: Tokens stay in macOS Keychain; local imports reject symlinks and files >64 MiB. Disconnect anytime and revoke app permissions in the DingTalk console.

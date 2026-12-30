# Weibo

Official weibo-cli local export and OpenAPI read-only feed and search

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://open.weibo.com/cli

## Setup steps

![Weibo setup workflow](../../GuideImages/weibo/en.svg)

![Weibo official portal screenshot](../../GuideImages/weibo/portal.png)

![Oddot setup screen](../../GuideImages/weibo/ui-zh.png)

1. Choose an official read-only mode · This connector supports two official paths: Mode A imports local JSON/JSONL exported by the official weibo-cli tool (https://open.weibo.com/cli); Mode B connects directly to official Weibo OpenAPI read-only endpoints with your OAuth access token.

2. Run the helper script (recommended) · Open the kit and double-click the Weibo CLI helper `.command` file to sign in via official weibo-cli and export your timeline, hot topics, or search results to ~/Documents/Oddot-Imports/weibo/latest.json.

3. Configure in Oddot · Open Weibo in Oddot: for local export, select ~/Documents/Oddot-Imports/weibo/ or latest.json (no token needed); for OpenAPI mode, paste your OAuth access token and optionally enter `hot` or a search keyword as scope.

4. Sync and search read-only · Confirm the third-party notice and click Connect and sync. Once synced, you can review timeline posts, trending topics, and run read-only Weibo searches from Home chat.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/weibo/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-weibo.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Official read-only access: Uses only official weibo-cli exports or official Weibo OpenAPI endpoints (https://api.weibo.com). Posting, reposting, commenting, liking, and following are strictly unsupported.
- Platform compliance: If authentication expires, rate/credit quotas are reached, or a verification challenge occurs, Oddot stops cleanly and preserves your previous local cache without bypassing platform checks.
- Local storage: OAuth tokens stay strictly in macOS Keychain, and sensitive URL query parameters are stripped during parsing. Disconnect anytime to clear cached snapshots.

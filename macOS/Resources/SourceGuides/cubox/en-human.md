# Cubox

Bookmarks, highlights import and Pro API read-later save

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://cubox.pro

## Setup steps

![Cubox setup workflow](../../GuideImages/cubox/en.svg)

![Cubox official portal screenshot](../../GuideImages/cubox/portal.png)

![Oddot setup screen](../../GuideImages/cubox/ui-zh.png)

1. Prepare Cubox API or export · Sign in at https://cubox.pro or https://cubox.cc. To save links via the Open API, a Cubox Pro subscription is required: enable API Extension under Preferences -> Extensions & Automation and copy your personal API URL or token (up to 500 calls/day). To import existing bookmarks and highlights, export your backup file from Cubox.

2. Oddot · Open Cubox in Oddot, paste your Pro Open API credential, or select your local exported bookmarks and highlights file. API credentials are stored only in macOS Keychain.

3. Connect and sync · Confirm the third-party notice and click Connect and sync to parse imported bookmarks and highlights locally or verify Open API connectivity, then review the synced count and timestamp.

4. Search highlights and save read-later · Enable "Use in Oddot" to search imported bookmarks and annotations in Home chat. Before saving any link or snippet to Cubox read-later via API, Oddot asks for your confirmation first.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/cubox/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-cubox.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Pro plan and 500/day limit: Cubox Open API requires a Pro membership and allows up to 500 calls per day. Free accounts can still import existing bookmarks and highlights one-way from local export files.
- Your personal API URL grants write access to your read-later inbox and stays only in macOS Keychain; never share it publicly. Exported files are parsed locally on your Mac with no third-party relay.
- Pause or disconnect anytime in details to clear local credentials and snapshots, and reset or disable the API extension at https://cubox.pro.

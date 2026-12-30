# flomo Notes

Free local HTML/ZIP export import or official remote MCP search

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://v.flomoapp.com/mine/?source=export

## Setup steps

![flomo Notes setup workflow](../../GuideImages/flomo/en.svg)

![flomo Notes official portal screenshot](../../GuideImages/flomo/portal.png)

![Oddot setup screen](../../GuideImages/flomo/ui-zh.png)

1. Choose your mode · Free local export works for every flomo account with no PRO membership required: open flomo web settings, export your official HTML ZIP archive, or double-click the helper script in the downloadable kit to locate the latest export in `~/Downloads` and copy it into `~/Documents/Oddot-Imports/flomo/`. For live cloud search, obtain your official flomo MCP credential instead.

2. Configure in Oddot · Open flomo Notes in Oddot. For local import, paste the path to your `.zip`, `.html`, or `.json` export file (no credential needed). For official remote MCP, paste your personal MCP credential; Oddot connects directly to `https://flomoapp.com/mcp` and stores it only in macOS Keychain.

3. Connect and sync · Confirm the third-party notice and click Connect and sync. Local mode parses official memo cards, timestamps and `#tags` offline with SHA-256 deduplication; remote MCP mode verifies connectivity and discovers available tools.

4. Search and write gate · Enable Use in Oddot to search memos and tags in Home chat. Read-only search runs automatically, while any memo creation, edit or deletion tool is classified as write and requires explicit user confirmation.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/flomo/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-flomo.html`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Official sources only: Supports flomo's Official Local Export (free for all accounts) and flomo's Official Remote MCP (`https://flomoapp.com/mcp`). No unofficial scraping or login bypass is ever used.
- Local exports are parsed completely offline on your Mac with symlink and archive-size guards; remote MCP credentials remain strictly in macOS Keychain.
- Limitations & ToS: Remote MCP availability and quotas follow flomo's official service terms and membership tiers; local HTML/ZIP export remains available without a paid plan.
- Pause or disconnect anytime in Oddot to wipe local credentials and cached snapshots, and revoke remote MCP credentials in your flomo account settings.

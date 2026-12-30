# Ximalaya (Xiaoya Skill)

Xiaoya API subscriptions & listening history, or offline podcast import

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://www.ximalaya.com/xiaoya-skill/index.html

## Setup steps

![Ximalaya (Xiaoya Skill) setup workflow](../../GuideImages/ximalaya/en.svg)

![Ximalaya (Xiaoya Skill) official portal screenshot](../../GuideImages/ximalaya/portal.png)

![Oddot setup screen](../../GuideImages/ximalaya/ui-zh.png)

1. Get an API key or prepare local files · Double-click the bundled `.command` helper script to open the official Xiaoya Skill portal (`https://www.ximalaya.com/xiaoya-skill/index.html`) for a personal read-only key, or place exported JSON/CSV/OPML lists into `~/Documents/Oddot-Imports/ximalaya/`.

2. Bind key or pick local file · Open Ximalaya in Oddot and paste your Xiaoya API key directly into the credential field (stored only in macOS Keychain; never save keys to plain files). For offline import, select the local folder or file instead.

3. Connect and sync · Confirm the third-party notice and click Connect and sync to fetch subscribed albums and recent listening history via official read-only endpoints or local files.

4. Accurate playback recall · Oddot deduplicates by `album_id + track_id` and records playback progress strictly when explicitly returned by the API or export file, never fabricating missing progress.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/ximalaya/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-ximalaya.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Integration type: Official Xiaoya Skill Read-Only API (`api.ximalaya.com` / `www.ximalaya.com`) with an offline Local Export fallback (JSON/CSV/OPML).
- Data fidelity & compliance: Connects only to allowlisted official HTTPS hosts, never requests passwords or cookies, never downloads copyrighted audio streams, and never invents playback positions.
- Credentials stay strictly in macOS Keychain. Pause or disconnect anytime in details to clear local credentials and cached history, and revoke keys on Ximalaya's portal.

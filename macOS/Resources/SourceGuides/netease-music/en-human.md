# NetEase Cloud Music

Official ncm-cli exports or CSV/JSON/M3U8 playlist read-only import

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://github.com/NetEase/skills

## Setup steps

![NetEase Cloud Music setup workflow](../../GuideImages/netease-music/en.svg)

![NetEase Cloud Music official portal screenshot](../../GuideImages/netease-music/portal.png)

![Oddot setup screen](../../GuideImages/netease-music/ui-zh.png)

1. Launch the export helper · Double-click the bundled `.command` helper script to create `~/Documents/Oddot-Imports/netease-music/` and inspect the included `sample-netease-music.json` template.

2. Export via ncm-cli or playlist fallback · If you have official partner credentials for `NetEase/skills` (`ncm-cli`), export selected playlists, daily recommendations and liked summary to JSON/JSONL. Without partner credentials, drop any standard CSV, JSON or M3U8 playlist file into the import folder.

3. Index in Oddot · Open NetEase Cloud Music in Oddot, select your exported file or `~/Documents/Oddot-Imports/netease-music/`, confirm the third-party notice and click Connect and sync.

4. Review playlists and taste · Oddot deduplicates tracks by `playlist_id + track_id` and builds searchable playlist overviews, track metadata and listening preference summaries.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/netease-music/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-netease-music.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Integration type: Official Partner CLI Local Export (`NetEase/skills` `ncm-cli`) with a standard CSV/JSON/M3U8 local playlist fallback for users without partner platform credentials.
- Strictly read-only scope: Indexes playlist and track metadata only; audio playback controls, likes, comments and playlist edits are disabled, and no browser cookies or passwords are ever collected.
- All imported records stay locally on your Mac. Pause or disconnect anytime in details to clear the local index.

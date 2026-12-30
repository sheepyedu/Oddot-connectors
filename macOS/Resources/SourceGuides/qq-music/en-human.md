# QQ Music

Official Skills API stats, recommendations & playlist metadata

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API · **Estimated clicks**: 2 · **Official portal**: https://y.qq.com/n/ryqq_v2/qqmusic_skills

## Setup steps

![QQ Music setup workflow](../../GuideImages/qq-music/en.svg)

![QQ Music official portal screenshot](../../GuideImages/qq-music/portal.png)

![Oddot setup screen](../../GuideImages/qq-music/ui-zh.png)

1. Get an official Skills API key · Visit the official QQ Music Skills portal (https://y.qq.com/n/ryqq_v2/qqmusic_skills) to generate a personal API key, or double-click the bundled `.command` script (includes `sample-qq-music.json`).

2. Connect in Oddot with Smart paste · Open QQ Music and click Smart paste to fill your API key (stored in macOS Keychain). Optionally enter comma-separated playlist IDs for metadata sync, or drag and drop / auto-detect local JSON/JSONL skill exports from `~/Documents/Oddot-Imports/qq-music/`.

3. Sync via official gateway · Check the third-party confirmation and click Connect and sync. Oddot connects to official Tencent Music hosts (`https://a.y.qq.com` / `https://y.qq.com`) to fetch aggregated daily/weekly/monthly listening stats, recommendations and playlist metadata.

4. Official vs Community connector · This official connector returns aggregated stats and recommendations only (no per-track play logs). To import your full personal playlists offline, use the separate `qq-music-community` connector with open-source `qq-music-cli`.

## Privacy & security

- Official channel: Uses official Tencent Music Skills (`https://y.qq.com/n/ryqq_v2/qqmusic_skills`, endpoints on `https://a.y.qq.com` / `https://y.qq.com`) or local official exports; strictly read-only, never alters playlists or controls playback.
- Clear data boundaries: Aggregated listening stats, personalized recommendations and playlist metadata are tagged separately so recommendations are never presented as play history.
- Credential & upgrade safety: API keys stay in macOS Keychain with HTTPS allowlists and no redirects; on auth, rate or `qq_music_upgrade` errors, prior snapshots are preserved. Disconnect anytime and revoke keys on the official portal.

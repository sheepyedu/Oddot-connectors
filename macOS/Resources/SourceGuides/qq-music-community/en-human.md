# QQ Music Playlists (Community)

Offline read-only import of personal playlists from community qq-music-cli

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community bridge (offline import) · **Estimated clicks**: 2–3 · **Project**: https://github.com/jinhuang712/qq-music-cli

## Setup steps

![QQ Music Playlists (Community) setup workflow](../../GuideImages/qq-music-community/en.svg)

![Oddot setup screen](../../GuideImages/qq-music-community/ui-zh.png)

1. Official vs Community connector · This Community connector offline-imports personal playlists exported outside Oddot with open-source `jinhuang712/qq-music-cli` (https://github.com/jinhuang712/qq-music-cli) or standard JSON/CSV/M3U8 files. For official Tencent Music listening stats and recommendations, use the official `qq-music` connector instead.

2. Stage playlist exports · Double-click the bundled `.command` helper script to export via `qq-music-cli` into `~/Documents/Oddot-Imports/qq-music-community/`, or preview offline with `sample-qq-music-community.json`.

3. Auto-detect or drag-and-drop in Oddot · Open QQ Music Playlists (Community): files in `~/Documents/Oddot-Imports/qq-music-community/` are auto-detected on open, or drag and drop JSON/CSV/M3U8 files directly onto the window. Oddot never asks for your QQ Music password or cookies.

4. Offline deduplicated indexing · Check the third-party confirmation and click Connect and sync. Tracks are deduplicated locally by song MID/ID + playlist ID.

## Privacy & security

- Third-party Community notice: Imports local files produced outside Oddot by `jinhuang712/qq-music-cli` and is NOT an official Tencent Music API. Community tools rely on unofficial interfaces that may change without notice.
- 100% offline & read-only: Oddot makes zero network calls, stores no passwords or cookies, and never controls playback or edits playlists. If verification triggers during export, the helper stops cleanly and preserves prior files.
- File guards: Symlinks and files over 64 MiB are rejected; UTF-8 and GB18030 are supported. Disconnect anytime to clear the local index.

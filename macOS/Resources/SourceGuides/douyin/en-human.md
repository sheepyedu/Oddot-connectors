# Douyin (Open CLI & Share)

Official douyin-open-cli exports, transcripts and shared video links

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://developer.open-douyin.com

## Setup steps

![Douyin (Open CLI & Share) setup workflow](../../GuideImages/douyin/en.svg)

![Douyin (Open CLI & Share) official portal screenshot](../../GuideImages/douyin/portal.png)

![Oddot setup screen](../../GuideImages/douyin/ui-zh.png)

1. Download the kit · Double-click the bundled helper script the bundled `.command` helper script (included alongside `sample-douyin.json`) to create the standard folder `~/Documents/Oddot-Imports/douyin/`.

2. Export via CLI or gather share links · If you have Douyin Open Platform access, run the official `douyin-open-cli` to export works, favorites and transcripts to JSON/JSONL/CSV. Alternatively, paste shared Douyin links or share notes into the helper script to save `latest.json`.

3. Import in Oddot · Open the Douyin connector in Oddot, select `~/Documents/Oddot-Imports/douyin/latest.json` (or paste share links directly), confirm the third-party notice and click Connect and sync.

4. Search and review · Oddot deduplicates entries by `aweme_id` and indexes titles, creators, tags and transcripts. If a single transcript request returns an error, remaining video metadata is preserved cleanly without failing the batch.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/douyin/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-douyin.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Integration type: Official CLI Local Export (`douyin-open-cli`) plus user-provided share link import; does not bundle archived third-party scrapers.
- Compliance boundary: Never requests browser cookies or passwords, and never bypasses login walls, CAPTCHAs or platform anti-bot protections. If official API access is unavailable for personal accounts, use the local share-link workflow.
- All imported records stay locally on your Mac. Pause or disconnect anytime in details to remove the local index.

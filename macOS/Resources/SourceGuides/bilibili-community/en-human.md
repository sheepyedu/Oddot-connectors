# Bilibili Watchlist & Creator

Import Bilibili share links (?p=&t=) & approved bilibili/toy creator exports

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community · **Estimated clicks**: 2–3 · **Project**: https://github.com/bilibili/toy

## Setup steps

![Bilibili Watchlist & Creator setup workflow](../../GuideImages/bilibili-community/en.svg)

![Oddot setup screen](../../GuideImages/bilibili-community/ui-zh.png)

1. Prepare watchlist or creator export · Double-click the kit helper to paste shared Bilibili links (including `?p=` episode and `?t=` timestamp) with notes into `~/Documents/Oddot-Imports/bilibili-community/`, or copy an official `bilibili/toy` or approved creator OpenAPI metrics JSON there.

2. Select the local file or folder · Open Bilibili Watchlist & Creator in Oddot and pick your local JSON, JSONL, CSV, TXT, or Markdown file or folder (complements Bilibili Shelf).

3. Episode & timestamp indexing · Click Connect and sync. Watchlist items deduplicate by `(bvid, page)` while preserving episode numbers, formatted timestamps (e.g., `02:05`), and personal notes; creator exports cleanly index real view/like/coin/favorite metrics.

4. Search and revisit · Verify the imported count; enable "Use in Oddot" to jump straight back to specific course episodes, timestamped notes, or creator metrics in Home chat.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/bilibili-community/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-bilibili-community.json`).

## Privacy & security

- Source type: Dual offline edition complementing Bilibili Shelf — Mode 1 parses personal share links offline; Mode 2 parses Official `bilibili/toy` or approved Creator OpenAPI local JSON exports.
- Runs 100% offline on your Mac with zero Bilibili sign-in, zero SESSDATA/cookies, zero passwords, and zero built-in scrapers, respecting platform Terms of Service.
- Distinct episodes of the same BV video (e.g., P1 vs P2) remain cleanly separated with their own bookmark timestamps and notes.
- Pause or disconnect anytime in details to clear locally indexed records.

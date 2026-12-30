# Xianyu Local Notes

Strictly offline Xianyu listings, quotes, trade logs & local price stats

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/xianyu/`

## Setup steps

![Xianyu Local Notes setup workflow](../../GuideImages/xianyu/en.svg)

![Oddot setup screen](../../GuideImages/xianyu/ui-zh.png)

1. Gather your personal notes · Save your own listing drafts, price quotes, or completed trade logs as `.json`, `.jsonl`, `.csv`, `.txt`, or `.md` files—no scraper or account login is used.

2. Run the helper script · Double-click the bundled `.command` helper script in the kit to copy your notes into `~/Documents/Oddot-Imports/xianyu/` or quickly log a new quote/trade directly in Terminal.

3. Import locally in Oddot · Open Xianyu Local Notes in Oddot, select your local folder, and click Connect and sync. Processing is 100% offline with zero network traffic.

4. View local price comparisons · When a category or tag has two or more local quotes, Oddot computes local min, median, and max prices; any URLs you provide stay strictly as clickable reference bookmarks.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/xianyu/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-xianyu.json`).

## Privacy & security

- Full compliance with Xianyu's 2026-10-07 Community Legal Notice: strictly zero scraping, zero auto-login, zero auto-reply, zero automation, and zero network requests.
- User-authored data only: Oddot processes only the local files you explicitly supply. Reference URLs are sanitized of sensitive query parameters and are never fetched by Oddot.
- Strict offline guardrails: HTTP/HTTPS URLs passed as scope are rejected immediately, along with symlinks and files over 64 MiB.

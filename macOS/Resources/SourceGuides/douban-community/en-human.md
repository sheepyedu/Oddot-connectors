# Douban Marks (Community)

Local Douban CSV/JSON archive and public RSS incremental merge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community · **Estimated clicks**: 2–3 · **Project**: https://github.com/cosformula/douban-sync-skill

## Setup steps

![Douban Marks (Community) setup workflow](../../GuideImages/douban-community/en.svg)

![Oddot setup screen](../../GuideImages/douban-community/ui-zh.png)

1. Prepare your local archive · Double-click the bundled `.command` helper script in the kit to copy your existing Douban CSV, JSON, or JSONL exports (including `cosformula/douban-sync-skill` formats) into `~/Documents/Oddot-Imports/douban-community/`, or save your public RSS feed locally.

2. Select path or combined scope · Open Douban Marks (Community) in Oddot and pick your local file or folder. To incrementally merge new public marks, fill the separate optional public RSS field with `https://www.douban.com/feed/people/<your-id>/interests` (Oddot joins both fields automatically).

3. Non-destructive merge & dedup · Click Connect and sync. Oddot normalizes books, movies, music, and games by `(category, subject_id)`, mapping status, 1–5 rating, comments, tags, and dates. Public RSS updates or appends recent marks without ever deleting historical local CSV entries.

4. Review before chat use · Verify record counts and sample entries, then enable "Use in Oddot" only when you want your reading and watching history searchable in chat.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/douban-community/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-douban.csv`).

## Privacy & security

- Third-party community connector: This is an independent community archive adapter (referencing `cosformula/douban-sync-skill`), not an official Douban API.
- Local-first and offline by default: Zero account login, zero cookie or password storage, zero scraper risk. Local reads reject symlinks, enforce a 64 MiB limit, and handle UTF-8 and GB18030 cleanly.
- Strict public RSS allowlist: Optional RSS fetching only permits HTTPS to `www.douban.com` under `/feed/people/<uid>/interests`, with redirects disabled and an 8 MiB response cap.
- No anti-bot bypass: Oddot never bypasses CAPTCHAs, verification walls, or login checks. If Douban rate-limits or blocks a feed, sync stops cleanly and preserves your previous cache.

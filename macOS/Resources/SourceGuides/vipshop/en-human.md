# Vipshop Orders

Offline Vipshop order import separating full refunds & partial returns

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/vipshop/`

## Setup steps

![Vipshop Orders setup workflow](../../GuideImages/vipshop/en.svg)

![Oddot setup screen](../../GuideImages/vipshop/ui-zh.png)

1. Prepare local order exports · Export or organize your Vipshop orders and return records from "My Orders" into `.csv`, `.xlsx`, `.json`, or `.jsonl` files on your Mac.

2. Run the helper script · Double-click the bundled `.command` helper script in the kit to copy your files into `~/Documents/Oddot-Imports/vipshop/`, or copy `sample-vipshop.json` to preview first.

3. Sync locally in Oddot · Open Vipshop Orders in Oddot, paste the staged folder or file path, and click Connect and sync. Everything runs strictly offline with no account login.

4. Review refunds & deadlines · Oddot distinguishes full-order refunds from partial item returns at exact cent precision and shows a return deadline only when explicitly present in your source file.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/vipshop/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-vipshop.json`).

## Privacy & security

- Source disclaimer: Pure local offline file importer processing user-provided order and return files only—no scraping, no browser automation, and no remote API access.
- No fabricated return deadlines: Oddot never guesses or computes a return deadline when absent from the source order, preventing misleading after-sales dates.
- Zero network & safety guards: Zero web traffic, zero ban risk; order IDs are masked as `123****5678`, and symlinks or files above 64 MiB are rejected.

# Ele.me & Taobao Flash

Offline import of Ele.me & Taobao Flash orders with near-duplicate warnings

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/eleme/`

## Setup steps

![Ele.me & Taobao Flash setup workflow](../../GuideImages/eleme/en.svg)

![Oddot setup screen](../../GuideImages/eleme/ui-zh.png)

1. Prepare your order files · Save your personal Ele.me or Taobao Flash order records as JSON, JSONL, CSV, XLSX, TXT, or Markdown files; both channels can live in the same folder.

2. Run the one-click helper · Download the kit and double-click the Ele.me & Taobao Flash `.command` helper script to safely stage your files under ~/Documents/Oddot-Imports/eleme/ and copy the path to your clipboard.

3. Select the local path in Oddot · Open Ele.me & Taobao Flash in Oddot and select ~/Documents/Oddot-Imports/eleme/ or a single file. No account login is needed.

4. Channel tagging & duplicate guard · Confirm the third-party notice and click Connect and sync. Oddot explicitly labels each order as Ele.me or Taobao Flash, deduplicates exact order_id matches, and keeps both records with an explicit near-duplicate confirmation warning whenever amount (within ¥1) and timestamp (within 10 minutes) match without a matching order_id or across channels.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/eleme/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-eleme.json`).

## Privacy & security

- Local offline import of user-provided files: zero network requests, zero login, zero scraping, and zero account-ban risk.
- Non-destructive duplicate protection: Cross-channel or ID-less near-duplicates are never silently dropped; both entries are preserved with a clear review warning so you never double-count spending.
- Local file safety: Symlinks and files larger than 64 MiB are rejected; UTF-8 and GB18030 files are supported. Disconnect anytime to delete the local snapshot.

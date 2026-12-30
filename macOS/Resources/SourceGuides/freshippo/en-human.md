# Freshippo Receipts

Offline Freshippo receipts with automatic per-500g and per-L unit pricing

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/freshippo/`

## Setup steps

![Freshippo Receipts setup workflow](../../GuideImages/freshippo/en.svg)

![Oddot setup screen](../../GuideImages/freshippo/ui-zh.png)

1. Prepare your digital receipts · Save your personal Freshippo receipts or grocery order records as JSON, JSONL, CSV, XLSX, TXT, or Markdown files with store, date, item name, weight/volume, unit, and actual paid price.

2. Run the one-click helper · Download the kit and double-click the Freshippo `.command` helper script to place your receipt files in ~/Documents/Oddot-Imports/freshippo/ (or try the included sample file).

3. Select the local path in Oddot · Open Freshippo Receipts in Oddot and pick ~/Documents/Oddot-Imports/freshippo/ or a single receipt file. No account login is required.

4. Unified unit-price math · Confirm the third-party notice and click Connect and sync. Oddot locally parses g, kg, jin, liang, ml, and L specs and automatically computes unified unit prices (CNY/500g for mass or CNY/L for volume) for easy cross-order comparison.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/freshippo/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-freshippo.json`).

## Privacy & security

- Local offline import of user-provided files (personal receipts): zero network requests, zero login, zero scraping, and zero account-ban risk.
- Transparent pricing calculation: Unified unit prices are computed strictly from stated weight/volume and actual paid price; count-only items and freebies are never guessed.
- Local file safety: Symlinks and files over 64 MiB are rejected; UTF-8 and GB18030 files are supported. Disconnect anytime to remove the local snapshot.

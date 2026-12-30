# Taobao / Tmall Orders

Offline import of Taobao orders, sub-orders & refunds (CSV/XLSX/Reflow)

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/taobao/`

## Setup steps

![Taobao / Tmall Orders setup workflow](../../GuideImages/taobao/en.svg)

![Oddot setup screen](../../GuideImages/taobao/ui-zh.png)

1. Prepare a local order export · Export or save your order history from Taobao "Bought Items" as `.csv` or `.xlsx`, or optionally use a third-party open-source exporter such as `FaustDream/Reflow` on GitHub to save local JSON/CSV files.

2. Run the helper script · Double-click the bundled `.command` helper script in the kit to copy your export file (or folder) into `~/Documents/Oddot-Imports/taobao/`, or copy `sample-taobao.json` to preview offline first.

3. Connect in Oddot · Open Taobao / Tmall Orders in Oddot — Oddot auto-detects `~/Documents/Oddot-Imports/taobao/` on open (or drag and drop your files onto the window), then click Connect and sync. No Taobao account login or network connection is needed.

4. Review orders & linked refunds · Verify deduplicated sub-orders, tracking numbers, and refunds linked back to their parent orders without overwriting original purchase details.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/taobao/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-taobao.json`).

## Privacy & security

- Source disclaimer: Oddot acts strictly as a 100% offline local file importer. It reads both manual exports and files you choose to export outside Oddot using third-party community tools such as `FaustDream/Reflow`. Third-party tools run independently outside Oddot and are subject to platform terms.
- Zero network, zero login, zero ban risk: Oddot never scrapes Taobao, never accesses cookies or credentials, and never bypasses CAPTCHAs or anti-bot checks.
- Masking & file guards: Order IDs are masked as `123****5678` in display while maintaining stable local deduplication keys; symlinks and files over 64 MiB are rejected.

# Dewu Orders & Auth

Offline archive of Dewu orders & verbatim authentication certificates

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/dewu/`

## Setup steps

![Dewu Orders & Auth setup workflow](../../GuideImages/dewu/en.svg)

![Oddot setup screen](../../GuideImages/dewu/ui-zh.png)

1. Prepare orders & certificates · Save your personal Dewu order details and original authentication certificates as JSON, JSONL, CSV, XLSX, TXT, or Markdown files (combined or in separate files in one folder).

2. Run the one-click helper · Download the kit and double-click the Dewu `.command` helper script to copy your files cleanly into ~/Documents/Oddot-Imports/dewu/ (or load the included sample file to preview).

3. Select the local path in Oddot · Open Dewu Orders & Auth in Oddot and select ~/Documents/Oddot-Imports/dewu/ or a specific file. No Dewu login or credentials are required.

4. Link price & verbatim verdict · Confirm the third-party notice and click Connect and sync. Oddot links purchase prices and certificates strictly by (sku_code, size, purchase_time) and quotes the authentication verdict strictly verbatim from your original certificate.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/dewu/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-dewu.json`).

## Privacy & security

- 100% local offline import (user-provided orders & certificates): zero network requests, zero login, zero scraping, and zero account-ban risk.
- Strictly verbatim verdicts: Authentication results are quoted word-for-word from your original certificate and never paraphrased or fabricated. Orders without a matching certificate explicitly state that no verdict was inferred.
- Local file safety: Symlinks and files over 64 MiB are rejected; UTF-8 and GB18030 files are supported. Disconnect anytime to remove the local snapshot.

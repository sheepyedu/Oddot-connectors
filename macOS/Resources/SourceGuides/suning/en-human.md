# Suning Appliances & Warranty

Offline archive of Suning appliance orders, invoices & warranty certificates

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/suning/`

## Setup steps

![Suning Appliances & Warranty setup workflow](../../GuideImages/suning/en.svg)

![Oddot setup screen](../../GuideImages/suning/ui-zh.png)

1. Gather appliance documents · Organize your Suning appliance orders, electronic invoices, and warranty or installation records as JSON, JSONL, CSV, XLSX, TXT, or Markdown files in one file or folder.

2. Run the one-click helper · Download the kit and double-click the Suning `.command` helper script to copy your documents into ~/Documents/Oddot-Imports/suning/ (or load the included sample file to test).

3. Select the local path in Oddot · Open Suning Appliances & Warranty in Oddot and select ~/Documents/Oddot-Imports/suning/ or a single file. No Suning login or credentials are required.

4. Link by model & audit gaps · Confirm the third-party notice and click Connect and sync. Oddot links orders, invoices, and warranty records by (model, order_id), extracts warranty period and installation date strictly from source documents, and explicitly flags any missing field as missing (add proof).

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/suning/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-suning.json`).

## Privacy & security

- Local offline import of user-provided files (personal warranty docs): zero network requests, zero login, zero scraping, and zero account-ban risk.
- No guessed warranty or install dates: Oddot never substitutes purchase or invoice dates for installation dates and never invents default warranty periods; missing fields are explicitly flagged so you can complete your after-sales archive.
- Local file safety: Symlinks and files over 64 MiB are rejected; UTF-8 and GB18030 files are supported. Disconnect anytime to delete the local snapshot.

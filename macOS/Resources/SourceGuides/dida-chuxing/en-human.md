# Dida Chuxing Archive

Offline Dida trips & fares with strict plate and phone redaction

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/dida-chuxing/`

## Setup steps

![Dida Chuxing Archive setup workflow](../../GuideImages/dida-chuxing/en.svg)

![Oddot setup screen](../../GuideImages/dida-chuxing/ui-zh.png)

1. Export selected trip records · Save the personal Dida Chuxing hitch or taxi trip records you want to archive or reimburse as `.txt`, `.eml`, `.csv` or `.json` files.

2. Stage files with the helper · Double-click the bundled `.command` helper script to open `~/Documents/Oddot-Imports/dida-chuxing/` and copy your selected trip files safely into place.

3. Bind in Oddot · Open Dida Chuxing Archive in Oddot, choose the local folder or file, verify the offline read-only scope and click Connect and sync.

4. Review redacted trips & totals · Oddot summarizes trip times, origins, destinations and fares while automatically replacing all Chinese license plates and phone numbers with `[masked plate]` and `[masked phone]`.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/dida-chuxing/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-dida-chuxing.json`).

## Privacy & security

- Source type: Pure Official Local Export Import. Runs 100% offline on your Mac with zero account login, zero network calls and zero scraping.
- Mandatory PII redaction: Scans both structured fields and free text to strip all petrol and EV Chinese license plates as well as mobile and contact phone numbers before saving local snapshots.
- Safe file handling: Rejects symlinks and oversized files, never modifies original exports and lets you disable Use in Oddot or disconnect anytime.

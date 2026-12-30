# 12306 Personal Trips

Import 12306 ticket emails or connect local 12306-mcp bridge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Offline import / Community bridge · **Estimated clicks**: 2–3 · **Project**: https://github.com/Joooook/12306-mcp

## Setup steps

![12306 Personal Trips setup workflow](../../GuideImages/rail-12306-trips/en.svg)

![12306 Personal Trips project portal screenshot](../../GuideImages/rail-12306-trips/portal.png)

![Oddot setup screen](../../GuideImages/rail-12306-trips/ui-zh.png)

1. Stage official 12306 emails (zero risk) · Save your 12306 booking, reschedule and refund notification emails as `.eml`, `.txt`, `.json` or `.csv` files, or double-click the bundled `.command` helper script: choose `[1]` to stage emails into `~/Documents/Oddot-Imports/rail-12306-trips/` (with `sample-12306-booking.eml` and `sample-12306-refund.eml` included for offline preview), or `[2]` to launch the optional local `Joooook/12306-mcp` server on `127.0.0.1`. Complements anonymous `rail-12306` ticket lookup.

2. Connect in Oddot · Open 12306 Personal Trips: files in `~/Documents/Oddot-Imports/rail-12306-trips/` are auto-detected on open, or drag and drop `.eml` files directly onto the window (or click Auto-detect / Choose). For local bridge mode, click the preset for `http://127.0.0.1:8080/mcp`.

3. Confirm scope and sync · Check the third-party confirmation and click Connect and sync.

4. Verify merged trip status · Oddot merges notifications chronologically per order so a refunded ticket is never resurrected by an older booking email, while masking order numbers (`E****1234`), 18-digit national IDs and phone numbers.

## Privacy & security

- Source type: Mode 1 is Official Local Email Import (100% offline, zero login); Mode 2 is an optional Third-Party Community GitHub Bridge (`Joooook/12306-mcp`) run locally by you.
- No login & PII masking: Never requests 12306 credentials, never bypasses CAPTCHAs or books tickets. Order numbers, 18-digit IDs and phone numbers are masked before storage; MCP endpoints are restricted to loopback/LAN to prevent SSRF.
- File guards & caveat: Symlinks and files over 64 MiB are rejected. Local `12306-mcp` queries are read-only; if results are empty or fail, always verify directly on official 12306 channels.

# Umetrip Calendar Trips

1-click Apple Calendar scan or offline Umetrip .ics / JSON / CSV

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Official reference**: https://www.umetrip.com

## Setup steps

![Umetrip Calendar Trips setup workflow](../../GuideImages/umetrip/en.svg)

![Oddot setup screen](../../GuideImages/umetrip/ui-zh.png)

1. Fastest path: 1-click Apple Calendar scan (no `.ics` export needed) · If you tapped Add to Calendar in the Umetrip app, simply open Umetrip Calendar Trips in Oddot and click **Scan Apple Calendar for Umetrip flights** — Oddot scans flights from -180 days to +365 days and stages `apple-calendar-umetrip.json` automatically.

2. Alternative: drag-and-drop `.ics` / JSON / CSV · Drag any exported `.ics`, JSON or CSV flight file directly onto the Oddot window (files in `~/Documents/Oddot-Imports/umetrip/` auto-detect on open; or double-click the bundled `.command` helper with `sample-umetrip.ics`).

3. Confirm and sync offline · Check the third-party confirmation and click Connect and sync with zero network calls and zero Umetrip login.

4. Review deduplicated scheduled flights · Oddot unfolds RFC 5545 lines, extracts flight numbers, airports, terminals and local scheduled times, and deduplicates strictly by `(flight_no, origin, local_date)`.

## Privacy & security

- 100% local offline parser: Both Apple Calendar scan and `.ics`/JSON/CSV imports run locally with zero network requests, zero Umetrip login and zero scraping.
- Honesty boundary: Calendar entries contain scheduled times and terminals only; Oddot never fabricates live delays, gate changes or check-in states — always check Umetrip or your airline before departure.
- Permissions & file safety: Calendar access is requested only when you click Scan; local files reject symlinks, enforce size limits, and never modify your original `.ics` files.

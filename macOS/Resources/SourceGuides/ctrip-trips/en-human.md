# Ctrip Personal Trips

Offline Ctrip flight, hotel & train confirmations with status merge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/ctrip-trips/`

## Setup steps

![Ctrip Personal Trips setup workflow](../../GuideImages/ctrip-trips/en.svg)

![Oddot setup screen](../../GuideImages/ctrip-trips/ui-zh.png)

1. Save Ctrip confirmations · Save your Ctrip flight, hotel or train confirmation emails/files (`.eml`, `.html`, `.json`, `.csv`) from https://my.ctrip.com or your mailbox, or double-click the bundled `.command` script to stage them into `~/Documents/Oddot-Imports/ctrip-trips/` (includes `sample-ctrip-trips.json`). For online travel planning search, use the separate official `ctrip-wendao` connector.

2. Auto-detect or drag-and-drop in Oddot · Open Ctrip Personal Trips: files in `~/Documents/Oddot-Imports/ctrip-trips/` are auto-detected on open, or drag and drop confirmation files directly onto the window. Zero login and zero network calls.

3. Parse & merge offline · Check the third-party confirmation and click Connect and sync to extract flights, hotel stays, trains and cancellation updates.

4. Review cancel-first trips · Multiple notifications for the same order merge monotonically (cancellation always wins), while masking order numbers, IDs and phone numbers.

## Privacy & security

- 100% local offline parser: Zero network requests, zero Ctrip login and zero scraping; complements online `ctrip-wendao` search.
- Cancel-first merge & PII masking: Masks order IDs, national IDs and phone numbers before storage so cancelled bookings are never resurrected by older confirmation emails.
- File safety: Rejects symlinks and files over 64 MiB; supports UTF-8 and GB18030. Disconnect anytime to wipe the local index.

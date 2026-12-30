# Qunar Confirmations

Offline Qunar flight & hotel confirmations with cancel-first merge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Import folder**: `~/Documents/Oddot-Imports/qunar/`

## Setup steps

![Qunar Confirmations setup workflow](../../GuideImages/qunar/en.svg)

![Oddot setup screen](../../GuideImages/qunar/ui-zh.png)

1. Save personal confirmations · Export your Qunar flight and hotel confirmations plus any change or cancellation notices as `.eml`, `.html`, `.json`, `.jsonl`, `.csv` or `.txt` files.

2. Stage files with the helper · Double-click the bundled `.command` helper script to open `~/Documents/Oddot-Imports/qunar/` and copy your confirmations cleanly into place.

3. Bind in Oddot · Open Qunar Confirmations in Oddot, select your folder or file, review the local read-only scope and click Connect and sync.

4. Review merged itineraries & policies · Oddot extracts flight segments, hotel stays and refund/change terms, merges updates per order so older confirmations never resurrect cancelled bookings, and masks order IDs to `****1234`.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/qunar/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-qunar.json`).

## Privacy & security

- Source type: Pure Official Local Export Import. All parsing runs 100% offline on your Mac with zero network calls, no Qunar sign-in and no cookie extraction.
- Privacy & file safety: Rejects symlinks, caps file size at 64 MiB, masks order IDs to `****1234` and redacts ID numbers and phone numbers before writing local snapshots.
- Accuracy reminder: Merged status reflects only the confirmations you import; always verify boarding gates, last-minute schedule changes and refund fees in the official Qunar app or directly with the airline or hotel.

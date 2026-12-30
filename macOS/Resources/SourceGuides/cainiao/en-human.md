# Cainiao Parcel & Station

Offline Cainiao arrival notices, masked pickup codes & auto-clear

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Official reference**: https://www.cainiao.com

## Setup steps

![Cainiao Parcel & Station setup workflow](../../GuideImages/cainiao/en.svg)

![Oddot setup screen](../../GuideImages/cainiao/ui-zh.png)

1. Copy on iPhone, 1-click Import clipboard on Mac (fastest) · Copy a Cainiao station arrival or pickup SMS on your iPhone or Mac, open Cainiao Parcel & Station in Oddot, and click **Import clipboard** — or paste directly into the inline input box, or leave it blank to connect in on-demand Home chat mode.

2. Or drag-and-drop batch files · Drop `.json`, `.jsonl`, `.csv` or `.txt` files onto the window (files in `~/Documents/Oddot-Imports/cainiao/` auto-detect on open; or double-click the bundled `.command` helper with `sample-cainiao.json`). Zero login and zero API key needed.

3. Deduplicate & mask pickup codes offline · Check the third-party confirmation and click Connect and sync. Oddot merges notices by carrier + waybill, extracts station address and deadline, and masks pickup codes by default.

4. Track pending pickups & auto-wipe collected codes · Enable Use in Oddot to check pending pickups or invoke `cainiao_parse_notice` in Home chat; once a picked-up or signed notice is imported, the original pickup code is permanently wiped.

## Privacy & security

- Data source disclosure: Local offline import of user-provided waybills and notices — 100% offline local parsing on your Mac with zero network calls and zero scraping.
- Default pickup-code masking: Uncollected pickup codes are masked by default (e.g. `**48`) to prevent accidental exposure in chat summaries unless you explicitly request reveal.
- Auto-clear after pickup: Once marked picked up or signed, the pickup code is permanently erased even if reveal is requested; 11-digit phone numbers are also masked.
- File & privacy guards: Never reads your macOS Messages database; rejects symlinks and files >64 MiB; disconnect anytime to clear local snapshots.

# Kuaishou (Shares & Creator Export)

Offline Kuaishou shared videos, personal tags & approved creator OpenAPI exports

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/kuaishou/`

## Setup steps

![Kuaishou (Shares & Creator Export) setup workflow](../../GuideImages/kuaishou/en.svg)

![Oddot setup screen](../../GuideImages/kuaishou/ui-zh.png)

1. Prepare share links or creator export · Double-click the kit helper to paste Kuaishou share links with personal tags/notes into `~/Documents/Oddot-Imports/kuaishou/`, or place an approved Kuaishou Open Platform (open.kuaishou.com) creator JSON/CSV export in that folder.

2. Select the local file or folder · Open Kuaishou in Oddot and pick the local JSON, JSONL, CSV, TXT, or Markdown file (or folder).

3. Local deduplicated indexing · Click Connect and sync. Oddot extracts `photo_id`/work IDs from `kuaishou.com/short-video/<id>` or structured fields, deduplicates works non-destructively, preserves your tags/notes, and warns clearly if creator OpenAPI scopes are missing.

4. Search and revisit · Review the imported count; enable "Use in Oddot" to search your saved Kuaishou clips and notes in Home chat.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/kuaishou/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-kuaishou.json`).

## Privacy & security

- Source type: Offline Personal Share Import + Approved Official Kuaishou OpenAPI local export parser. Zero archived scrapers, zero reverse-engineered signers, and zero cookie harvesters are included.
- Runs 100% offline on your Mac without Kuaishou login, passwords, or session cookies, staying compliant with platform terms and preventing account risk.
- If your creator account does not yet hold approved `user_video_info` scopes, use the zero-risk personal share-link import mode anytime.
- Pause or disconnect anytime in details to clear locally indexed Kuaishou records.

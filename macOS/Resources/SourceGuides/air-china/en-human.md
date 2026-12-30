# Air China E-Itinerary

Offline Air China notices & OFD/XML receipts with reissue linking

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/air-china/`

## Setup steps

![Air China E-Itinerary setup workflow](../../GuideImages/air-china/en.svg)

![Oddot setup screen](../../GuideImages/air-china/ui-zh.png)

1. Download official notices & receipts · Save your Air China ticketing or exchange notifications (`.eml`/`.txt`) and official e-ticket itinerary receipts (`.ofd`/`.xml`/`.json`/`.csv`) from the Air China website, app or email.

2. Stage with the helper · Double-click the bundled `.command` helper script to copy your files into `~/Documents/Oddot-Imports/air-china/`.

3. Bind in Oddot · Open Air China E-Itinerary in Oddot, select your staged folder or file, verify the offline read-only scope and click Connect and sync.

4. Review flights & reissue chains · Oddot parses `.ofd` and `.xml` offline using standard libraries, masks 13-digit ticket numbers to `999-****5678` and links exchanged tickets (`old ticket -> new ticket`) for clear change tracking.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/air-china/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-air-china.json`).

## Privacy & security

- Source type: Pure Official Local Export Import. Parses `.ofd`, `.xml`, `.eml` and structured files 100% offline on your Mac with zero PhoenixMiles login and zero network calls.
- Ticket & document safety: Masks all 13-digit ticket numbers to tail digits (`999-****5678`), redacts ID and phone numbers, rejects symlinks and enforces strict ZIP/OFD size and XML entity guards.
- Reimbursement notice: Always retain official original e-itinerary files for accounting and confirm final change fees or refund amounts directly with Air China.

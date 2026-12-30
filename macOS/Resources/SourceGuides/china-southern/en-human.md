# China Southern E-Itinerary

Offline CZ 784 receipts & notices; flags agency/intl tickets

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/china-southern/`

## Setup steps

![China Southern E-Itinerary setup workflow](../../GuideImages/china-southern/en.svg)

![Oddot setup screen](../../GuideImages/china-southern/ui-zh.png)

1. Download official notices & receipts · Save your China Southern ticketing or change notices (`.eml`/`.txt`) and `784-` e-ticket itinerary receipts (`.ofd`/`.xml`/`.json`/`.csv`) from the China Southern portal, app or email.

2. Stage with the helper · Double-click the bundled `.command` helper script to open `~/Documents/Oddot-Imports/china-southern/` and copy your files cleanly into place.

3. Bind in Oddot · Open China Southern E-Itinerary in Oddot, select your local folder or file, confirm the offline read-only scope and click Connect and sync.

4. Review reconciled tickets & channel flags · Oddot reconciles notices and receipts by `(ticket_tail, date)`, validates the `784` prefix for direct mainland receipts, and explicitly flags agency-issued or international tickets for separate channel verification.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/china-southern/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-china-southern.json`).

## Privacy & security

- Source type: Pure Official Local Export Import. Runs 100% offline on your Mac with zero Sky Pearl login, zero network requests and zero scraping.
- Privacy & archive guards: Masks ticket numbers to `784-****5678`, redacts ID and phone numbers, rejects symlinks and enforces OFD/ZIP decompression and XML entity safety limits.
- Issuing channel notice: Agency/OTA purchases and international/regional segments follow different receipt rules from direct `784` mainland e-itineraries; verify directly with your issuing channel when flagged.

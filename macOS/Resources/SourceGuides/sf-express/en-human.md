# SF Express

Offline SF waybill & SMS parser with phone masking and tracking link

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Official tracking**: https://www.sf-express.com/chn/sc/waybill

## Setup steps

![SF Express setup workflow](../../GuideImages/sf-express/en.svg)

![Oddot setup screen](../../GuideImages/sf-express/ui-zh.png)

1. Copy on iPhone, 1-click Import clipboard on Mac (fastest) · Copy an SF Express SMS notice or `SF` waybill number on your iPhone (via Universal Clipboard) or Mac, open SF Express in Oddot, and click **Import clipboard** — or paste directly into the inline input box, or leave it blank to connect in on-demand Home chat parsing mode.

2. Or drag-and-drop batch files · Drop `.json`, `.jsonl`, `.csv` or `.txt` files onto the Oddot window (files in `~/Documents/Oddot-Imports/sf-express/` auto-detect on open; or double-click the bundled `.command` helper with `sample-sf-express.json`). No login or API key needed.

3. Parse & mask phones offline · Check the third-party confirmation and click Connect and sync. Oddot extracts `SF` waybills, deduplicates parcel status updates and masks 11-digit mobile numbers (`138****8000`).

4. Official tracking & on-demand tool · Enable Use in Oddot to invoke `sf_express_parse_waybill` on demand in Home chat or open the official tracking link (https://www.sf-express.com/chn/sc/waybill); for live carrier routes with your explicit phone last-4 consent, pair with `kuaidi100`.

## Privacy & security

- Data source disclosure: Local offline import of user-provided waybills and notices — runs 100% offline on your Mac with zero network requests and zero scraping.
- Compliance boundary: Official SF live tracking requires official human verification or last-4 phone confirmation; Oddot never bypasses CAPTCHAs or scans your full Messages database.
- Masking & file guards: Masks 11-digit phone numbers before storage; rejects symlinks and files >64 MiB; supports UTF-8 and GB18030.
- Full control: Disconnect anytime to clear the local snapshot and manage files in `~/Documents/Oddot-Imports/sf-express/`.

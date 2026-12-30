# Invoices & OFD

Offline OFD and e-invoice parsing, dedup and expense summary

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/cn-invoices/`

## Setup steps

![Invoices & OFD setup workflow](../../GuideImages/cn-invoices/en.svg)

![Oddot setup screen](../../GuideImages/cn-invoices/ui-zh.png)

1. Gather local invoice files · Place your downloaded e-invoices (`.ofd`, `.pdf` and `.xml`) from email or merchants into a local folder on your Mac.

2. Select in Oddot · Open Invoices & OFD in Oddot and pick that local folder or invoice files. No portal sign-in and no network requests are needed.

3. Offline parse and dedup · Click Connect and sync. Oddot parses issue dates, seller/buyer headers, pre-tax amounts, tax totals and line items locally, and automatically deduplicates by 20-digit e-invoice numbers.

4. Review reimbursement totals · Check parsed counts and duplicate warnings; only enable chat use if you want Oddot to summarize expense batches by date, vendor or tax rate.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/cn-invoices/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-cn-invoices.json`).

## Privacy & security

- 100% local offline import: zero account login, zero built-in scrapers, zero plaintext passwords stored and zero account-ban risk.
- To protect financial privacy, parsed invoices are excluded from automatic Dreaming by default and are only searchable if you turn on "Use in Oddot".
- Original invoice files are never modified; disconnect anytime in details to clear the local index.

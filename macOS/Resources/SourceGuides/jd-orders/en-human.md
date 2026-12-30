# JD Orders & Warranty

Offline import of JD orders, split packages, invoices & warranty links

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/jd-orders/`

## Setup steps

![JD Orders & Warranty setup workflow](../../GuideImages/jd-orders/en.svg)

![Oddot setup screen](../../GuideImages/jd-orders/ui-zh.png)

1. Prepare a local order export · Save your JD Order Center history as `.csv`, `.xlsx`, or `.json`, or optionally use a third-party open-source exporter such as `jd_order_exporter` or `FaustDream/Reflow` outside Oddot.

2. Run the helper script · Double-click the bundled `.command` helper script in the kit to stage your files safely in `~/Documents/Oddot-Imports/jd-orders/` (or copy the sample file to try it offline).

3. Import in Oddot · Open JD Orders & Warranty in Oddot, paste the staged folder or file path, and click Connect and sync. Parsing runs 100% locally with zero network calls.

4. Look up invoices & warranties · Parent orders and split child packages stay linked, with electronic invoice numbers, warranty periods, warranty links, and refunds mapped directly to each SKU.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/jd-orders/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-jd-orders.json`).

## Privacy & security

- Source disclaimer: Oddot only reads local files you provide. Optional third-party community exporters (`jd_order_exporter`, `FaustDream/Reflow`) operate outside Oddot at your discretion and remain subject to platform terms.
- Zero network, zero scraping, zero account risk: Oddot never logs into JD, never reads browser cookies, and never contacts remote servers.
- Privacy & safety guards: Parent and child order IDs are masked (`123****5678`), invoice/warranty URLs are stripped of sensitive query parameters and stored only as reference text, and symlinks or files above 64 MiB are blocked.

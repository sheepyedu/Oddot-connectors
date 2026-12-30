# Meituan Delivery & Deals

Offline import of Meituan receipts, vouchers & invoices with code masking

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/meituan/`

## Setup steps

![Meituan Delivery & Deals setup workflow](../../GuideImages/meituan/en.svg)

![Oddot setup screen](../../GuideImages/meituan/ui-zh.png)

1. Prepare your own receipts · Export or save your personal Meituan takeout receipts, group-buy voucher records, or electronic invoices as JSON, JSONL, CSV, XLSX, TXT, or Markdown files.

2. Run the one-click helper · Download the kit and double-click the Meituan `.command` helper script to safely copy your files into ~/Documents/Oddot-Imports/meituan/ (or load the built-in sample file to preview).

3. Select the local path in Oddot · Open Meituan Delivery & Deals in Oddot and pick ~/Documents/Oddot-Imports/meituan/ or a specific file. Oddot never asks for your Meituan login, password, or cookies.

4. Offline parsing & redaction · Confirm the third-party notice and click Connect and sync. Oddot extracts stores, actual paid amounts, fulfillment and expiry dates, merges status updates for the same order or voucher, and strictly masks all redemption/voucher codes as [masked code].

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/meituan/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-meituan.json`).

## Privacy & security

- Local offline import of user-provided files: zero network requests, zero login, zero scraping, and zero account-ban risk. All files stay strictly on your Mac.
- Strict redemption-code masking: Voucher, redemption, and exchange codes are redacted in both structured fields and free-text notes so unused deals are never leaked into search indexes or chat prompts.
- Local file safety: Symlinks and files over 64 MiB are rejected; UTF-8 and GB18030 encodings are supported. Disconnect anytime to remove the local snapshot while keeping your original files intact.

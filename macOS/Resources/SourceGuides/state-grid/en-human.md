# State Grid Power

Offline electricity bills & SQLite snapshots with TOU breakdown

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 2 · **Official reference**: https://www.95598.cn

## Setup steps

![State Grid Power setup workflow](../../GuideImages/state-grid/en.svg)

![Oddot setup screen](../../GuideImages/state-grid/ui-zh.png)

1. Prepare local electricity snapshots · Save State Grid billing tables as `.xlsx`, `.csv`, `.json` or `.jsonl`, or point to a local `.sqlite`/`.db` database produced by `sgcc_electricity_new` (opened strictly read-only). Double-click the bundled `.command` script to stage files into `~/Documents/Oddot-Imports/state-grid/` (includes `sample-state-grid.csv`).

2. Auto-detect, Scan Downloads or drag-and-drop · Open State Grid Power in Oddot: files in `~/Documents/Oddot-Imports/state-grid/` auto-detect on open, click **Scan Downloads** to pick a recent export, or drag and drop `.xlsx`/`.csv`/`.json`/`.sqlite` files onto the window. Zero login, zero SMS codes, zero network.

3. Parse tiered & peak/valley usage offline · Check the third-party confirmation and click Connect and sync to extract billing periods, total kWh, sharp/peak/flat/valley TOU splits, tier progress and balance.

4. Review seasonal power trends · Verify period counts and optionally enable Use in Oddot to compare seasonal bills and remaining tier allowances.

## Privacy & security

- 100% local offline import: Parses `.xlsx`, `.csv`, `.json`, `.jsonl` and read-only `sgcc_electricity_new` SQLite databases (`mode=ro`); zero login, zero network and zero scraping.
- File & safety guards: Never performs bill payment; rejects symlinks and files >64 MiB; supports UTF-8 and GB18030.
- Local control: Utility account numbers and bills remain strictly on your Mac; disconnect anytime to remove the local index.

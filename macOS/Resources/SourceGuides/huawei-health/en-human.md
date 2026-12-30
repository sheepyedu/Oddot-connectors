# Huawei Health

Local privacy export parser & official HMS read-only daily steps

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official export / HMS API · **Estimated clicks**: 2 · **Official portal**: https://developer.huawei.com/consumer/cn/hms/huawei-healthkit/

## Setup steps

![Huawei Health setup workflow](../../GuideImages/huawei-health/en.svg)

![Oddot setup screen](../../GuideImages/huawei-health/ui-zh.png)

1. Export from Huawei Privacy Center (available immediately) · Request your official data archive (ZIP/JSON/CSV) in Huawei Privacy Center or Huawei Health App (Me → Privacy Management → Export Personal Data). If the Privacy Center ZIP is password-protected, unzip it in Finder first (or provide the password where supported; Oddot never stores ZIP passwords). You can also double-click the bundled `.command` script (`sample-huawei-health.json` included).

2. Auto-detect, Scan Downloads or connect HMS REST · Open Huawei Health in Oddot: files in `~/Documents/Oddot-Imports/huawei-health/` auto-detect on open, click **Scan Downloads** to pick your recent export, or drag and drop the extracted folder/files. If you have approved HMS Health Kit access, leave the local path blank and click Smart paste to enter your read-only Bearer token (`health-api.cloud.huawei.com`).

3. Sync with double-count protection · Check the third-party confirmation and click Connect and sync. If `zip_encrypted` is reported, unzip the archive in Finder and choose the extracted folder.

4. Review device-separated trends · Oddot aggregates daily steps by `(local_date, device)` to prevent watch + phone double-counting while preserving original timezone offsets, sleep and workout summaries.

## Privacy & security

- Official dual-mode channel: Mode 1 parses official local Privacy Center exports 100% offline; Mode 2 uses official HMS Health Kit read-only steps aggregation (`https://health-api.cloud.huawei.com/healthkit/v1/sampleSet:polymerize`).
- Privacy & archive guards: Never persists ZIP passwords; rejects symlinks, Zip Slip paths and archives >64 MiB; health data stays strictly local unless you enable Use in Oddot.
- Non-medical disclaimer: Step, sleep and workout summaries are for personal tracking only and do not constitute medical advice or diagnosis.

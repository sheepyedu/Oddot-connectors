# Bills & Subscriptions

Offline WeChat & Alipay bill parsing and renewal audit

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/cn-bills/`

## Setup steps

![Bills & Subscriptions setup workflow](../../GuideImages/cn-bills/en.svg)

![Oddot setup screen](../../GuideImages/cn-bills/ui-zh.png)

1. Export official bills · Export your `.xlsx` or `.csv` statement from the official WeChat or Alipay app, transfer it to your Mac and unzip if archived.

2. Select in Oddot · Open Bills & Subscriptions in Oddot and select the exported bill file. No account login and no network access are required.

3. Offline parsing · Click Connect and sync. Oddot dynamically detects table headers locally, parses transactions, identifies recurring subscriptions and flags price increases.

4. Review audit results · Check the parsed count and detected renewals; only enable chat use if you explicitly want Oddot to search your spending history.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/cn-bills/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-cn-bills.csv`).

## Privacy & security

- 100% local offline parsing: zero network requests, zero account login and zero account-ban risk. Files are processed strictly on your Mac.
- To protect financial privacy, parsed bills are excluded from automatic Dreaming by default and are only searchable if you turn on "Use in Oddot".
- Disconnect anytime in details to remove the local snapshot; original bill files stay under your control.

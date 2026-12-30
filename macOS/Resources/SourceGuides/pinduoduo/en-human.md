# Pinduoduo Orders

Offline Pinduoduo group-buy orders & refunds with amount-conflict review

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local offline · **Estimated clicks**: 1–2 · **Import folder**: `~/Documents/Oddot-Imports/pinduoduo/`

## Setup steps

![Pinduoduo Orders setup workflow](../../GuideImages/pinduoduo/en.svg)

![Oddot setup screen](../../GuideImages/pinduoduo/ui-zh.png)

1. Prepare local order exports · Collect your manually recorded Pinduoduo order spreadsheets (`.csv` / `.xlsx`) or optional local JSON/JSONL files exported outside Oddot with a third-party open-source tool such as `FaustDream/Reflow`.

2. Run the helper script · Double-click the bundled `.command` helper script in the kit to copy your files into `~/Documents/Oddot-Imports/pinduoduo/`, or try `sample-pinduoduo.json` offline first.

3. Sync locally in Oddot · Open Pinduoduo Orders in Oddot, paste the staged path, and click Connect and sync. Everything runs strictly offline with no account login.

4. Review group-buy & conflicts · Inspect group-buy status, exact cent-level paid amounts, and linked refunds. Whenever two files report conflicting paid amounts for the same order, Oddot keeps every value and flags it for manual review.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/pinduoduo/` on open; accepts file/folder drag-and-drop; includes 1-click **Scan Downloads**; plus the bundled `.command` helper script (preview with `sample-pinduoduo.json`).

## Privacy & security

- Source disclaimer: Oddot is a pure offline file importer supporting manual spreadsheets and files exported outside Oddot via optional third-party community tools (`FaustDream/Reflow`). Third-party tools are unaffiliated with Oddot and subject to platform policies.
- Financial integrity: Monetary amounts are compared at exact integer cents; conflicting paid figures are never silently overwritten and are excluded from confirmed totals until reviewed.
- Zero network & safety guards: Zero web requests, zero login, zero ban risk. Order IDs are masked (`123****5678`), and symlinks or files over 64 MiB are rejected.

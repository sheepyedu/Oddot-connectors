# Fliggy FlyAI

Read-only flight, hotel and attraction search via CLI or MCP

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2–3 · **Official portal**: https://open.fly.ai

## Setup steps

![Fliggy FlyAI setup workflow](../../GuideImages/fliggy/en.svg)

![Fliggy FlyAI official portal screenshot](../../GuideImages/fliggy/portal.png)

![Oddot setup screen](../../GuideImages/fliggy/ui-zh.png)

1. Choose official remote MCP or CLI snapshot · Option A (Remote MCP): Visit Fliggy FlyAI (https://open.fly.ai) to obtain your official API key. Option B (Official CLI snapshot): Double-click the bundled `.command` helper to run a single on-demand `flyai` CLI lookup into `~/Documents/Oddot-Imports/fliggy/` (includes `sample-fliggy.json`).

2. Connect in Oddot with Smart paste or Auto-detect · Open Fliggy FlyAI: click Smart paste to fill your API key and connect to `https://flyai.open.fliggy.com/mcp` (alternate preset `https://mcp.fliggy.com/mcp`). For local CLI snapshots, Oddot auto-detects `~/Documents/Oddot-Imports/fliggy/` on open or accepts drag-and-drop.

3. Sync structured prices & refund policies · Check the third-party confirmation and click Connect and sync to index dates, reference fares, currencies, refund terms and verified official Fliggy links.

4. Compare read-only & book officially · Compare options in Home chat; complete any booking or payment directly on the verified Fliggy page.

## Privacy & security

- Official channel: Portal at `https://open.fly.ai`, official remote MCP at `https://flyai.open.fliggy.com/mcp` (alternate `https://mcp.fliggy.com/mcp`), plus official `flyai` CLI local snapshots.
- HTTP 451 / 429 circuit breaker: Use on-demand manual queries only; on HTTP 451 or 429 Oddot stops immediately without retrying and preserves prior cache.
- Financial gate & link allowlist: Any booking, seat-lock or payment tool is financial-gated; only verified `fliggy.com`, `alitrip.com`, `taobao.com` and `tmall.com` HTTPS links are allowed.
- Security: Keys stay in macOS Keychain; local snapshots reject symlinks and files >64 MiB. Disconnect anytime to wipe local credentials and cache.

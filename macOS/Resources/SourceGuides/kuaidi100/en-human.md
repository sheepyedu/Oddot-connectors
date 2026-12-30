# Kuaidi100

Live parcel tracking, transit estimates and pickup SMS parsing

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://api.kuaidi100.com

## Setup steps

![Kuaidi100 setup workflow](../../GuideImages/kuaidi100/en.svg)

![Kuaidi100 official portal screenshot](../../GuideImages/kuaidi100/portal.png)

![Oddot setup screen](../../GuideImages/kuaidi100/ui-zh.png)

1. Kuaidi100 Open Platform · Sign in at https://api.kuaidi100.com and copy your API key from the console (new accounts typically include a 100-parcel trial quota; check your console for exact balance and eligible endpoints).

2. Oddot · Open Kuaidi100 in Oddot and paste your API key. Oddot connects directly to Kuaidi100's official remote MCP (https://api.kuaidi100.com/mcp/streamable) and stores your key only in macOS Keychain.

3. Verify connection · Confirm the third-party notice and click Connect and sync to verify connectivity and available logistics tools.

4. Track parcels and parse pickup SMS locally · Provide a tracking number in Home chat to check live transit routes, delivery time estimates and shipping rates, or paste a pickup SMS to extract courier, tracking number and pickup code locally.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Trial quota notice: New accounts typically receive around 100 trial parcel queries; actual balance and billing rules follow the Kuaidi100 console. Quota is consumed only when you run a lookup.
- Read-only tracking and text parsing: Oddot never scans your full SMS inbox or address book; only the tracking numbers, carrier codes or SMS snippets you provide are sent.
- Your API key is stored only in macOS Keychain. Pause or disconnect anytime in details to clear the local key, and manage plans or rotate keys in the Kuaidi100 console.

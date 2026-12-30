# Ctrip Wendao

Read-only flight, hotel, attraction and itinerary search

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API · **Estimated clicks**: 2 · **Official portal**: https://www.ctrip.com/wendao/openclaw

## Setup steps

![Ctrip Wendao setup workflow](../../GuideImages/ctrip-wendao/en.svg)

![Ctrip Wendao official portal screenshot](../../GuideImages/ctrip-wendao/portal.png)

![Oddot setup screen](../../GuideImages/ctrip-wendao/ui-zh.png)

1. Get a personal Ctrip Wendao token · Sign in at https://www.ctrip.com/wendao/openclaw to generate and copy your personal API token (or double-click the bundled `.command` script).

2. Connect in Oddot with Smart paste · Open Ctrip Wendao and click Smart paste to fill your token (saved to macOS Keychain). Oddot connects directly to the official read-only endpoint (`https://wendao-skill-prod.ctrip.com/api/v1/query`).

3. Verify connection · Check the third-party confirmation and click Connect and sync to verify `query_travel` availability.

4. Search travel guides (distinct from `ctrip-trips`) · Ask Home chat for reference fares, hotel details, attractions and multi-day itineraries. To offline-archive your personal Ctrip booking confirmations and refund states, use the separate offline `ctrip-trips` connector.

## Privacy & security

- Official read-only channel: Authorized via `https://www.ctrip.com/wendao/openclaw`. Strictly read-only — cannot book, pay, cancel or read private orders or ID numbers.
- Distinction from `ctrip-trips`: `ctrip-wendao` searches public travel planning info online; `ctrip-trips` offline-parses your personal Ctrip confirmation emails and orders.
- Credential safety: Personal tokens stay in macOS Keychain with HTTPS allowlists and no redirects; disconnect anytime and rotate tokens on the Ctrip Wendao portal.

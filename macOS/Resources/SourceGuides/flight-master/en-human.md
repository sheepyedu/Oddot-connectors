# Flight Master DAST

Read-only flight status, delay prediction and airport weather

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2 · **Official console**: https://dast.133.cn

## Setup steps

![Flight Master DAST setup workflow](../../GuideImages/flight-master/en.svg)

![Flight Master DAST official portal screenshot](../../GuideImages/flight-master/portal.png)

![Oddot setup screen](../../GuideImages/flight-master/ui-zh.png)

1. Get an API key from the DAST console · Sign in at the Flight Master DAST console (https://dast.133.cn) to copy your official API key, or double-click the bundled `.command` helper to probe a local proxy or stage offline snapshots in `~/Documents/Oddot-Imports/flight-master/` (includes `sample-flight-master.json`).

2. Connect in Oddot with Smart paste · Open Flight Master DAST: click Smart paste to fill your token and leave scope blank (or click the official preset) to connect directly via Streamable HTTP MCP to `https://fly.huoli.com/mcp/dast_mcp`. Local proxies use `http://127.0.0.1:8080/mcp`; local snapshots auto-detect on open or accept drag-and-drop.

3. Verify read-only flight tools · Check the third-party confirmation and click Connect and sync to validate connectivity and load read-only flight, delay and airport weather tools.

4. Query live status & delay forecasts · Ask Home chat for flight status, gates, on-time statistics, airport weather and delay predictions (each prediction includes an observation timestamp and source label).

## Privacy & security

- Official channel: Console at `https://dast.133.cn` with official Streamable HTTP MCP at `https://fly.huoli.com/mcp/dast_mcp`, plus optional loopback/LAN `aviation-data-mcp` proxy and offline JSON snapshots.
- Read-only & attribution: Strictly read-only flight lookup (any booking or ticketing tool is financial-gated). Always verify live boarding gates and delays with your airline or airport.
- Security & revocation: Keys stay in macOS Keychain with HTTPS allowlists and no redirects; local files reject symlinks and >64 MiB. Disconnect anytime and rotate keys at `dast.133.cn`.

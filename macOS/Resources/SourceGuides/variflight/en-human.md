# VariFlight

Live flight status, airport weather and rail-air trips

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://ai.variflight.com

## Setup steps

![VariFlight setup workflow](../../GuideImages/variflight/en.svg)

![VariFlight official portal screenshot](../../GuideImages/variflight/portal.png)

![Oddot setup screen](../../GuideImages/variflight/ui-zh.png)

1. VariFlight AI Open Platform · Sign in at https://ai.variflight.com and copy your API key (new accounts include trial quota).

2. Oddot · Open VariFlight in Oddot and paste your API key. Oddot connects directly to VariFlight's official remote MCP and saves your key only in macOS Keychain.

3. Verify connection · Click Connect and sync to confirm connectivity and available tools.

4. Home chat queries · Query live flight status, on-time rates, airport weather and rail-air transfer options in Home chat. Oddot applies default result-count and summary limits to help conserve your quota.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Strictly read-only queries; ticket booking, changes and payments are not supported.
- Your API key is stored only in macOS Keychain, and quota usage is tracked in the VariFlight console.
- Pause or disconnect anytime in details to clear the local key, and manage keys at https://ai.variflight.com.

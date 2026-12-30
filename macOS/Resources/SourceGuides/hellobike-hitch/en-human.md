# Hellobike Hitch

Local and intercity carpool routes, estimates and matching

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://open.hellobike.com

## Setup steps

![Hellobike Hitch setup workflow](../../GuideImages/hellobike-hitch/en.svg)

![Oddot setup screen](../../GuideImages/hellobike-hitch/ui-zh.png)

1. Hellobike Open Platform · Obtain an approved API key or authorization token through Hellobike's official open platform or authorized MCP onboarding channel.

2. Oddot · Open Hellobike Hitch in Oddot and paste your credential. Oddot connects directly to Hellobike's official remote MCP (https://hellohitchapi.hellobike.com/ai-openplatform/mcp) and stores credentials only in macOS Keychain.

3. Verify connection · Confirm the third-party notice and click Connect and sync to confirm connectivity and available carpool tools.

4. Match rides and confirm bookings · Searching local or intercity carpool routes, fare estimates, departure windows and driver matches runs automatically in Home chat. Before posting a trip, booking or canceling, Oddot always displays a confirmation prompt to verify pickup, drop-off, time and fare; payment and safety tools complete in the official Hellobike app or mini-program.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Route lookup, pricing estimates and driver matching are read-only. Posting or booking any ride always requires explicit confirmation; Oddot never charges automatically and never stores payment details.
- For intercity trips, review driver details and trip-safety controls inside the official Hellobike app before departure.
- Credentials remain only in macOS Keychain. Pause or disconnect anytime in details, and rotate or disable credentials on Hellobike's open platform.

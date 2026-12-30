# QWeather

Dedicated host live weather, hourly/multi-day forecasts and alerts

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API · **Estimated clicks**: 3 · **Official console**: https://console.qweather.com

## Setup steps

![QWeather setup workflow](../../GuideImages/qweather/en.svg)

![QWeather official portal screenshot](../../GuideImages/qweather/portal.png)

![Oddot setup screen](../../GuideImages/qweather/ui-zh.png)

1. Copy your dedicated host from QWeather Console · Sign in at https://console.qweather.com, copy your assigned dedicated API host ending in `.qweatherapi.com` (legacy public hosts are disabled), and prepare either a project API key or Ed25519 JWT credentials.

2. Fill the two dedicated fields · Open QWeather in Oddot and fill **Dedicated host** (e.g. `abc123.re.qweatherapi.com`) and **Default city or lon,lat** (e.g. `Beijing` or `116.41,39.92`, required).

3. Use API Key or 1-click Ed25519 keypair generation · Under `API Key`, click Smart paste to fill your key from JSON, `curl` or raw text. Under `Ed25519 JWT`, click **Generate Ed25519 keypair** — Oddot fills the PKCS#8 private PEM locally and copies the public PEM to your clipboard to paste into the QWeather Console, then enter Project ID (`sub`) and Credential ID (`kid`).

4. Connect and query forecasts · Check the third-party confirmation and click Connect and sync to query live weather, hourly/multi-day forecasts, alerts, AQI and lifestyle indices in Home chat.

## Privacy & security

- Official dedicated host & Ed25519 JWT: Connects exclusively to your `.qweatherapi.com` host (blocking legacy public or unofficial hosts). Private keys and API keys are stored strictly in macOS Keychain.
- Read-only & location privacy: Never accesses device location history; sends only the default city or locations explicitly mentioned in chat.
- Quotas & revocation: Quotas follow https://console.qweather.com; disconnect anytime to clear Keychain credentials and revoke public keys or API keys in the console.

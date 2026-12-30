# Google Workspace

Choose one service per connection with built-in browser PKCE OAuth.

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://console.cloud.google.com/auth/clients

## Setup steps

![Google Workspace setup workflow](../../GuideImages/google-workspace/en.svg)

![Oddot setup screen](../../GuideImages/google-workspace/ui-zh.png)

1. Google Cloud · Create a project at https://console.cloud.google.com/ and enable the Drive, Calendar or Gmail API.

2. Google Auth Platform · Configure Audience and publish the app to avoid 7-day test expiry. Create a Desktop app OAuth client and download its JSON.

3. Oddot · Select Drive, Gmail or Calendar. Under Browser OAuth choose the JSON (or enter Client ID) and click Authorize with Google.

4. Google · Complete read-only consent in your browser; Oddot saves the refresh token in Keychain automatically.

5. Oddot · Confirm below and click Connect and sync. Manual token/JSON entry remains available as a fallback.

## Privacy & security

Refreshes every 20 minutes while Oddot runs. When enabled, matching records may be sent to your selected model for search or review. Pause or disconnect in details.

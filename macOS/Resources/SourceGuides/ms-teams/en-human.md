# Microsoft Teams

Read a selected chat or channel and its replies with built-in browser PKCE OAuth.

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://entra.microsoft.com/

## Setup steps

![Microsoft Teams setup workflow](../../GuideImages/ms-teams/en.svg)

![Oddot setup screen](../../GuideImages/ms-teams/ui-zh.png)

1. Microsoft Entra · Register a public desktop app at https://entra.microsoft.com/ with redirect URI http://localhost.

2. Graph · Add delegated Chat.Read or ChannelMessage.Read.All plus offline_access. Obtain admin consent if required.

3. Teams · Copy a channel link (with groupId) or chat link and paste it into Oddot.

4. Oddot · Under Browser OAuth enter your Client ID and click Authorize with Microsoft. Oddot saves renewable credentials in Keychain.

5. Oddot · Confirm below and click Connect and sync. Manual token/JSON remains available as a fallback.

## Privacy & security

Refreshes every 20 minutes while Oddot runs. When enabled, matching records may be sent to your selected model for search or review. Pause or disconnect in details.

# Dida365 / TickTick

Projects, inbox, tasks, subtasks and due dates

> **Channel**: Official API (built-in) · **Estimated clicks**: 2–3 · **Developer portal**: https://developer.dida365.com/manage

## Setup steps

![Dida365 / TickTick setup workflow](../../GuideImages/dida365/en.svg)

![Oddot setup screen](../../GuideImages/dida365/ui-zh.png)

1. Pick service host & fastest auth shortcut · Open Dida365 / TickTick in Oddot and select `dida365.com` or `ticktick.com`. Fastest path: switch to **Manual access token**, sign in to web Dida365 / TickTick, open **Settings → Account → API Token**, and copy your personal token (no OAuth app needed).

2. Or use Browser OAuth · Under **Browser OAuth**, create an app in the developer portal (`developer.dida365.com/manage` or `developer.ticktick.com/manage`), click Copy in Oddot to set the Redirect URI to `http://127.0.0.1:18765/callback` (minimal read-only scope `tasks:read`), enter Client ID and Client Secret, and click Authorize in browser.

3. Save token to Keychain · Manual token mode supports Smart paste; Oddot connects directly to official OpenAPI v1 and stores credentials exclusively in macOS Keychain.

4. Connect and sync · Click Connect and sync to import your Inbox, projects, tasks, subtasks and due dates, then verify the record count and timestamp.

## Privacy & security

- Official OpenAPI v1 channel: Requests minimal read-only scope `tasks:read` with loopback callback `http://127.0.0.1:18765/callback` and connects only to `api.dida365.com/open/v1` or `api.ticktick.com/open/v1`.
- Keychain-only credentials: Tokens never leave your Mac except to the selected official host.
- Sync & revocation: Refreshes every 20 minutes while Oddot runs; disconnect anytime to wipe Keychain credentials and local cache, and revoke tokens in web Settings → Account.

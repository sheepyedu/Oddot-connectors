# WeCom

Scan with WeCom to pair a read-only bot for selected work data

> **Channel**: Official API (built-in) · **Estimated clicks**: 2–3 · **Official portal**: https://developer.work.weixin.qq.com

## Setup steps

![WeCom setup workflow](../../GuideImages/wecom/en.svg)

![Oddot setup screen](../../GuideImages/wecom/ui-zh.png)

1. Scan with WeCom · Open WeCom in Oddot, click **Scan with WeCom**, and scan the QR code in mobile WeCom within 5 minutes. Confirm the organization, bot and scopes on your phone — no password, verification code or browser cookie is needed.

2. Choose read-only scopes · Select at least one scope with data (To-dos is selected by default; Calendar, Meetings, Document index and Bot sessions are optional). Uncheck any scope your organization has not enabled.

3. Connect and sync · Click Connect and sync, then check the sync timestamp, record count and Recent local records.

4. Renew or switch organizations · WeCom bot authorizations typically expire every 7 days and Oddot warns ahead of expiry. Always click Disconnect before re-scanning or switching organizations.

## Data included

- To-dos: open and completed items created within the last 30 calendar days.

- Calendar & meetings: schedules from the past 21 days, today and the next 7 days (no recordings or transcripts).

- Document index: titles, types, timestamps and links for documents accessed in the past 30 days (no document bodies).

- Bot sessions: recent bot session titles and timestamps only — never sends messages or reads employee chat text.

## Privacy & security

- Official read-only channel: Oddot calls read-only query APIs only, never sends messages, and never reads employee direct/group chat bodies for organizations over 10 members. The bundled official WeCom client reports calling process names to WeCom.
- Encrypted local storage: Authorization state is stored encrypted in a dedicated local directory on your Mac; protect your macOS user account.
- Refresh & removal: Refreshes every 20 minutes while Oddot runs and retains prior snapshots if a scope change fails. Pause via Use in Oddot, or click Disconnect and revoke the bot in WeCom.

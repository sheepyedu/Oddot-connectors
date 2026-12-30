# WeRead

Bookshelf, highlights and reading notes via official gateway

> **Channel**: Official (built-in) · **Estimated clicks**: 2–3 · **Official portal**: https://weread.qq.com/r/weread-skills

## Setup steps

![WeRead setup workflow](../../GuideImages/weread/en.svg)

![WeRead official portal screenshot](../../GuideImages/weread/portal.png)

![Oddot setup screen](../../GuideImages/weread/ui-zh.png)

1. WeRead · Visit https://weread.qq.com/r/weread-skills, scan with WeChat and generate an API key starting with `wrk-` (free accounts work; no paid membership required).

2. Oddot · Open WeRead in Oddot and paste the `wrk-` API key. The official gateway endpoint is preset, and your key is stored only in macOS Keychain.

3. Oddot · Click Connect and sync, then verify the sync time and record count for your bookshelf, highlights and notes.

4. Document import · To import a Markdown note into your personal WeRead bookshelf, ask Oddot in Home chat; Oddot always asks for your confirmation before uploading.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Reads your bookshelf, highlights, thoughts and reading notes via the official gateway. Encrypted full book text is never read.
- Refreshes every 20 minutes while Oddot runs. When "Use in Oddot" is enabled, synced records can inform memory search, Dreaming and reviews, and may be sent to your selected model.
- Pause or disconnect anytime in details to clear local credentials and snapshots, and revoke the old key on WeRead.

# Yuque

Knowledge bases, docs and notes via paid or team API token

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://www.yuque.com/settings/tokens

## Setup steps

![Yuque setup workflow](../../GuideImages/yuque/en.svg)

![Yuque official portal screenshot](../../GuideImages/yuque/portal.png)

![Oddot setup screen](../../GuideImages/yuque/ui-zh.png)

1. Create a Yuque API token · Using Yuque OpenAPI tokens requires a paid personal membership or an enterprise space team token. Paid personal accounts can create a token at https://www.yuque.com/settings/tokens; enterprise spaces can generate a team token under Team Settings -> Developer -> Tokens with minimal required scopes.

2. Oddot · Open Yuque in Oddot and paste the API token (enter your custom enterprise space host or scope if applicable). Oddot connects directly to Yuque's official OpenAPI and saves tokens only in macOS Keychain.

3. Connect and sync · Confirm the third-party notice and click Connect and sync to index accessible knowledge bases, documents and notes, then check the record count and sync timestamp.

4. Search and review · Enable "Use in Oddot" to search synced Yuque knowledge bases and documents in Home chat (strictly read-only sync; never modifies your Yuque docs).

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Plan requirement: Personal OpenAPI tokens require a paid Yuque membership, and organization workspaces require an enterprise space team token; free personal accounts cannot call the OpenAPI directly.
- Oddot reads only the knowledge bases, documents and notes permitted by your token and never stores your Yuque password or browser cookies.
- Tokens stay only in macOS Keychain. Pause or disconnect anytime in details to clear local credentials and snapshots, and revoke old tokens in Yuque settings.

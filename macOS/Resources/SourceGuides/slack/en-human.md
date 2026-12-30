# Slack

Read message history for one authorized conversation.

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://api.slack.com/apps

## Setup steps

![Slack setup workflow](../../GuideImages/slack/en.svg)

![Oddot setup screen](../../GuideImages/slack/ui-zh.png)

1. Slack · Create an app for your workspace at https://api.slack.com/apps.

2. Slack · Add the relevant history scope in OAuth & Permissions. Use channels:history, groups:history, im:history or mpim:history.

3. Slack · Install the app, invite it to the channel and copy the link and OAuth token.

4. Oddot · Enter the channel link or ID and token. Sync and check the count. Thread replies are not fetched separately.

5. Oddot · If rate-limited, wait before retrying. Reinstall the app after changing scopes.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

Refreshes every 20 minutes while Oddot runs. When enabled, matching records may be sent to your selected model for search or review. Pause or disconnect in details.

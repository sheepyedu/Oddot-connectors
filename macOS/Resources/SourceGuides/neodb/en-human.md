# NeoDB

Personal books, movies, music, games and podcasts via REST API

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://neodb.social/developer/

## Setup steps

![NeoDB setup workflow](../../GuideImages/neodb/en.svg)

![Oddot setup screen](../../GuideImages/neodb/ui-zh.png)

1. Create an access token · Sign in to official NeoDB (`https://neodb.social`) and generate a personal Access Token in account developer settings.

2. Bind in Oddot · Open NeoDB in Oddot and paste your personal Access Token. Oddot connects directly to the official NeoDB REST API (`neodb.social`) and stores the token only in macOS Keychain.

3. Connect and sync · Click Connect and sync to pull your wishlist, in-progress, completed and dropped shelves, ratings, tags and short reviews across books, movies, music, games and podcasts.

4. Review and search · Check the synced count and timestamp; when "Use in Oddot" is enabled, you can search and revisit your media log in Home chat.

> Quick-start tip: Oddot supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Read-only sync of your personal shelves and short reviews; Oddot never stores your NeoDB password and never edits or publishes posts on your behalf.
- Refreshes every 20 minutes while Oddot runs. When "Use in Oddot" is enabled, synced records may be sent to your selected model for search, Dreaming and reviews.
- Pause or disconnect anytime in details to clear local tokens and snapshots, and revoke the Access Token in your NeoDB account settings.

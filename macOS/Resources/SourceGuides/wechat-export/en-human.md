# WeChat

Read selected chats from an authorized export or local bridge file

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community / Local import · **Estimated clicks**: 3 · **Import folder**: `~/Documents/Oddot-Imports/wechat-export/`

## Setup steps

![WeChat setup workflow](../../GuideImages/wechat-export/en.svg)

![Oddot setup screen](../../GuideImages/wechat-export/ui-zh.png)

1. Prepare an authorized export or bridge file · Prepare a CSV, JSON, JSONL or ChatLab export you are authorized to read (up to 64 MB), or double-click the bundled `.command` helper to place files in `~/Documents/Oddot-Imports/wechat-export/` (includes `sample-wechat-export.jsonl`).

2. Auto-detect, drag-and-drop or use bridge file · Open WeChat in Oddot: files in `~/Documents/Oddot-Imports/wechat-export/` auto-detect on open, or drag and drop your export onto the window, click Choose file, or click **Use bridge file** if `~/.local/share/oddot-wechat-bridge/messages.jsonl` already exists.

3. Review and select chat scope · Load the conversation list and check only the direct chats or groups you want to include. Never import unauthorized conversations.

4. Connect and sync · Check the third-party confirmation and click Connect and sync, then verify message count and timestamp. Re-sync anytime after updating your export file.

## Privacy & security

- Scoped local import: Oddot reads only the local export or bridge file you select and enforces your chosen conversation allowlist before storing snapshots. The kit contains no extraction or decryption tools.
- File guards: Rejects symlinks and files over 64 MiB; scheduled refreshes reuse your last confirmed chat selection.
- Control & removal: When Use in Oddot is enabled, selected records may be sent to your chosen model for search and review; adjust scope, pause or disconnect anytime.

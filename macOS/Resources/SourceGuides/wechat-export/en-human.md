# WeChat

Read selected chats from an authorized export or local bridge file

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community / Local import · **Estimated clicks**: 3 · **Import folder**: `~/Documents/Oddot-Imports/wechat-export/`

## Setup steps

![WeChat setup workflow](../../GuideImages/wechat-export/en.svg)

![Oddot setup screen](../../GuideImages/wechat-export/ui-zh.png)

1. Prepare an authorized export or bridge file · Prepare an authorized export file or folder (up to 64 MiB per file), or double-click the bundled `.command` helper to place files in `~/Documents/Oddot-Imports/wechat-export/` (includes `sample-wechat-export.jsonl`).

2. Auto-detect, drag-and-drop or use bridge file · Open WeChat in Oddot: files in `~/Documents/Oddot-Imports/wechat-export/` auto-detect on open, or drag and drop your export onto the window, click Choose file, or click **Use bridge file** if `~/.local/share/oddot-wechat-bridge/messages.jsonl` already exists.

3. Review and select chat scope · Load the conversation list and check only the direct chats or groups you want to include. Never import unauthorized conversations.

4. Connect and sync · Check the third-party confirmation and click Connect and sync, then verify message count and timestamp. Re-sync anytime after updating your export file.

## Optional multimodal processing

Select a single `.jsonl`, `.json`, `.txt`, `.csv` or `.zip` file, or choose an export directory. For example, keep `messages.jsonl` beside its `media/`, `images/`, `voice/` and `video/` folders. Preserve relative paths. Check the chat list and sync only approved conversations.

Multimodal is off by default for this connector. Text sync works without packs. In its panel, choose Enable multimodal to check Text recognition (OCR), Video frames, Transcription and Rich messages & files. If any pack is missing, click Start download to open Connectors → Media (Media processing) and download missing packs. Multimodal turns on once all four are ready. Choose Disable multimodal for text-only sync.

Your Mac processes one job at a time. Media shows a live pending count per pack. By default, Oddot saves only redacted extracted text and retains no original images, audio or video. Completed results are added in batches as new records for search and Dreaming within your permissions. Turning off Use in Oddot leaves the connection under In use with the switch off. There is no separate Connected tab.

## Privacy & security

- Scoped local import: Oddot reads only the local export, export folder or bridge file you select and enforces your chosen conversation allowlist before storing snapshots. The kit contains no extraction or decryption tools.
- File guards: Rejects symlinks and files over 64 MiB; scheduled refreshes reuse your last confirmed chat selection.
- Control & removal: When Use in Oddot is enabled, selected records may be sent to your chosen model for search and review; adjust scope, pause or disconnect anytime.

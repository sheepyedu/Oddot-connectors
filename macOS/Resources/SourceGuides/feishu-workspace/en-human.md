# Feishu Workspace

Read-only calendar, tasks, Docx, Wiki, Minutes and video meeting records

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://open.feishu.cn/app

## Setup steps

![Feishu Workspace setup workflow](../../GuideImages/feishu-workspace/en.svg)

![Feishu Workspace official portal screenshot](../../GuideImages/feishu-workspace/portal.png)

![Oddot setup screen](../../GuideImages/feishu-workspace/ui-zh.png)

1. Export via lark-cli or prepare OpenAPI · Double-click the helper script in the downloadable kit to run official `lark-cli` read-only exports for Calendar, Drive/Docs and Tasks into `~/Documents/Oddot-Imports/feishu-workspace/latest.jsonl`. Alternatively, obtain a read-only user access credential from an authorized app on Feishu Open Platform.

2. Configure in Oddot · Open Feishu Workspace in Oddot. For local export mode, provide the path to `latest.jsonl` or its folder (no secret required). For OpenAPI mode, paste your read-only user credential and optionally set scope to `calendar,docs,tasks` (blank syncs all three).

3. Connect and sync · Confirm the third-party notice and click Connect and sync. Calendar events are deduplicated by tenant plus event ID alongside accessible document text and tasks, complementing the built-in Feishu IM connector.

4. Query in Home chat · Enable Use in Oddot to review schedules, recent docs and task deadlines in Home chat. All sync operations are strictly read-only and never alter your workspace items.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/feishu-workspace/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-feishu-workspace.jsonl`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Optional multimodal processing

Local mode reads calendar, document and task text from JSON/JSONL. With multimodal enabled, select local images, PDF, DOCX, audio or video, or keep relative local paths in the exported `attachments` field. For document images through OpenAPI, also append `,images` to the selected document scope.

Multimodal is off by default for this connector. Text sync works without packs. In its panel, choose Enable multimodal to check Text recognition (OCR), Video frames, Transcription and Rich messages & files. If any pack is missing, click Start download to open Connectors → Media (Media processing) and download missing packs. Multimodal turns on once all four are ready. Choose Disable multimodal for text-only sync.

Your Mac processes one job at a time. Media shows a live pending count per pack. By default, Oddot saves only redacted extracted text and retains no original images, audio or video. Completed results are added in batches as new records for search and Dreaming within your permissions. Turning off Use in Oddot leaves the connection under In use with the switch off. There is no separate Connected tab.

## Document and meeting scope

- The default OpenAPI selection is `calendar,docs,tasks`. Drive listings include readable Docx text. To select specific records, use `docx=ID,wiki=NODE,minutes=TOKEN,vc=MEETING_ID`. Replace the values with case-sensitive identifiers and keep only the entries you want. Wiki nodes must point to Docx. With multimodal enabled, append `,images` to queue embedded images from the first 100 blocks of each selected document.
- Minutes includes summaries, action items and transcripts. VC includes the topic, time and accessible notes and transcript documents. Grant the corresponding read permissions. Limited access or a request cap can yield partial results. Long text is split into searchable sections up to about 360,000 characters per item.
- JSON/JSONL imports accept `docs`, `wiki`, `minutes` and `meetings` arrays with inline `raw_content`, `summary` or `transcript`. Include transcript text in the export. Use relative paths for local attachments. Remote links in these records are never opened.
- Select M4A, OGG, WAV, MP3, MP4 or MOV recordings directly. In folders, prefix recordings that have no matching export reference with `minutes-` or `vc-`. Missing dates fall back to the file modification time.
- Enable `feishu-workspace` separately in the privacy filter to review the final text with the paired local program before saving the snapshot.

## Privacy & security

- Official sources only: Uses official `lark-cli` local exports or official read-only Feishu OpenAPI (`https://open.feishu.cn/open-apis/...`). Never reads private desktop databases or automates web logins.
- Strict read-only design: OpenAPI calls issue HTTP `GET` requests only (Calendar, Tasks, Drive, Docx, Wiki, Minutes and VC), credentials stay in macOS Keychain, and local file reads reject symlinks and oversized files.
- Enterprise compliance: Accessing tenant calendars, documents and tasks must comply with your organization's admin policies; once enabled for Oddot, synced excerpts may be sent to your chosen AI model.
- Pause to keep the connection. Disconnect to clear local credentials and snapshots. Revoke app access separately in Feishu Open Platform or `lark-cli`.

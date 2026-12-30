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

## Document and meeting scope

- The default OpenAPI selection is `calendar,docs,tasks`. Drive listings include readable Docx text. To select specific records, use `docx=ID,wiki=NODE,minutes=TOKEN,vc=MEETING_ID`. Replace the values with case-sensitive identifiers and keep only the entries you want. Wiki nodes must point to Docx. Append `,images` to read up to six embedded images from the first 100 blocks of selected documents per sync.
- Minutes includes summaries, action items and transcripts. VC includes the topic, time and accessible notes and transcript documents. Grant the corresponding read permissions. Limited access or a request cap can yield partial results. Long text is split into searchable sections up to about 360,000 characters per item.
- JSON/JSONL imports accept `docs`, `wiki`, `minutes` and `meetings` arrays with inline `raw_content`, `summary` or `transcript`. Include transcript text in the export. Paths and download links in these records are never opened.
- Select an M4A, OGG, WAV, MP3, MP4 or MOV recording directly. For folder imports, name recordings with a `minutes-` or `vc-` prefix. Up to six recordings of at most 16 MiB each are analyzed locally. Video frames and up to two minutes of speech are sampled. If speech models are unavailable, file details and readable frame text remain. Missing dates fall back to the export file modification time.
- Enable `feishu-workspace` separately in the privacy filter to review the final text with the paired local program before saving the snapshot.

## Privacy & security

- Official sources only: Uses official `lark-cli` local exports or official read-only Feishu OpenAPI (`https://open.feishu.cn/open-apis/...`). Never reads private desktop databases or automates web logins.
- Strict read-only design: OpenAPI calls issue HTTP `GET` requests only (Calendar, Tasks, Drive, Docx, Wiki, Minutes and VC), credentials stay in macOS Keychain, and local file reads reject symlinks and oversized files.
- Enterprise compliance: Accessing tenant calendars, documents and tasks must comply with your organization's admin policies; once enabled for Oddot, synced excerpts may be sent to your chosen AI model.
- Pause or disconnect anytime in Oddot to clear local credentials and snapshots, and revoke app access in Feishu Open Platform or `lark-cli`.

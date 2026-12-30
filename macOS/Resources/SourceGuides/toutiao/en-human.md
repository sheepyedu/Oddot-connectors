# Toutiao (Bookmarks & Hot Bridge)

Personal shared articles/notes or optional local read-only hot-news MCP bridge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community · **Estimated clicks**: 2–3 · **Project**: https://github.com/xiedeming/ai-news-mcp

## Setup steps

![Toutiao (Bookmarks & Hot Bridge) setup workflow](../../GuideImages/toutiao/en.svg)

![Oddot setup screen](../../GuideImages/toutiao/ui-zh.png)

1. Choose your import mode · Double-click the kit helper to organize personal shared Toutiao links and reading notes into `~/Documents/Oddot-Imports/toutiao/`, or optionally run the community `xiedeming/ai-news-mcp` bridge locally for public hot-news queries.

2. Select local files or local bridge · Open Toutiao in Oddot and pick your local JSON/JSONL/CSV/TXT/Markdown export, or enter your local/LAN MCP URL (such as `http://127.0.0.1:8080/mcp`).

3. Strict separation of personal vs hot-board · Click Connect and sync. Personal shares deduplicate by `article_id`/`group_id` as personal notes (`mine=1`); public hot-board items are strictly isolated (`mine=0`), prefixed as public hot-board, and stamped with explicit fetch times.

4. Search and review · Verify imported items or read-only MCP tools; enable "Use in Oddot" to query your own notes without mixing in public trending feeds.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/toutiao/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-toutiao.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Source type: Mode 1 uses Offline Personal Share Import; Mode 2 uses an optional Third-Party Community GitHub Bridge (`xiedeming/ai-news-mcp`) restricted to local/LAN read-only public hot news.
- Strict isolation: Public hot-board entries never pollute personal reading logs and cannot overwrite personal notes sharing the same article ID.
- Network guardrails: Local MCP endpoints strictly block public hosts and metadata IPs (169.254.0.0/16, fe80::/10, 100.100.100.200), never bypass CAPTCHAs or login checks, and never store Toutiao cookies or passwords.
- Pause or disconnect anytime in details to erase local indexed entries.

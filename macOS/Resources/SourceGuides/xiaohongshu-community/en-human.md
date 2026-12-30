# Xiaohongshu Notes (Community)

Safe offline share import or optional local read-only MCP bridge

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community · **Estimated clicks**: 2–3 · **Project**: https://github.com/xpzouying/xiaohongshu-mcp

## Setup steps

![Xiaohongshu Notes (Community) setup workflow](../../GuideImages/xiaohongshu-community/en.svg)

![Oddot setup screen](../../GuideImages/xiaohongshu-community/ui-zh.png)

1. Collect shares safely offline (default) · Double-click the bundled `.command` helper script in the kit to paste mobile share snippets, note URLs, tags, and your own personal notes into `~/Documents/Oddot-Imports/xiaohongshu-community/notes.jsonl` with zero account risk.

2. Select your archive in Oddot · Open Xiaohongshu Notes (Community) in Oddot and select that local folder or any JSON, JSONL, CSV, TXT, or Markdown archive, then click Connect and sync.

3. Dedup & link-rot protection · Oddot deduplicates by `note_id` or normalized URL hash while preserving both the original link and your personal notes locally, so your takeaways survive even if a shared link later expires.

4. Optional self-hosted local MCP bridge (advanced) · If you self-host `xiaohongshu-mcp` locally, you may point the scope to a loopback or LAN URL (such as `http://127.0.0.1:18060/mcp`). Only strictly read-only inspection tools stay `read`; all write and login tools are hard-locked as `write`.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/xiaohongshu-community/` on open; accepts file/folder drag-and-drop; includes 1-click **Import clipboard**; plus the bundled `.command` helper script (preview with `sample-xiaohongshu.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Third-party community connector: Not an official Xiaohongshu API. Safe local share import is the default because it requires zero login, zero cookie extraction, and zero scraping, keeping account risk at zero.
- Honest risk disclosure for community bridges: Self-hosted automation bridges carry real platform anti-automation risks documented in `xiaohongshu-mcp` issues #632 and #720 and `OpenCLI` issues #677 and #962, including verification walls, session drops, rate limits, and potential account restrictions. Prefer safe offline import unless you explicitly accept those risks.
- Hard security guardrail: Local MCP mode validates loopback/LAN addresses only (blocking cloud metadata and non-LAN HTTP) and unconditionally classifies every `publish`, `post`, `comment`, `reply`, `like`, `collect`, `favorite`, `follow`, `delete`, and `login` tool as `write` so silent mutation is impossible.
- Zero CAPTCHA bypass: Oddot never bypasses CAPTCHAs, anti-bot walls, or login restrictions. On any verification or rate-limit failure, sync stops cleanly and preserves prior cache.

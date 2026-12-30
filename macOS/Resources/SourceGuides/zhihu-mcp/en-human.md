# Zhihu MCP & Collections

Official Zhihu MCP search, public collections check & local import

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2–3 · **Official portal**: https://developer.zhihu.com/profile

## Setup steps

![Zhihu MCP & Collections setup workflow](../../GuideImages/zhihu-mcp/en.svg)

![Zhihu MCP & Collections official portal screenshot](../../GuideImages/zhihu-mcp/portal.png)

![Oddot setup screen](../../GuideImages/zhihu-mcp/ui-zh.png)

1. Get official Zhihu MCP token or local snapshots · Open the Zhihu Developer Profile (https://developer.zhihu.com/profile) to copy your official Bearer token, or double-click the bundled `.command` script to stage collection/answer JSON/JSONL files into `~/Documents/Oddot-Imports/zhihu-mcp/` (includes `sample-zhihu-mcp.json`). Unlike the lightweight REST `zhihu-open` connector, `zhihu-mcp` provides full remote SSE MCP, public collection pagination verification and local snapshot import.

2. Connect in Oddot with Smart paste · Open Zhihu MCP & Collections: click Smart paste to fill your Bearer token and leave scope blank to connect via Legacy SSE + Bearer to `https://developer.zhihu.com/api/mcp/global_search/v1/sse`. For public collections, enter `collections` or `collection:<ID>`. For local files, Oddot auto-detects `~/Documents/Oddot-Imports/zhihu-mcp/` on open or accepts drag-and-drop.

3. Verify pagination integrity · Check the third-party confirmation and click Connect and sync. Public collection sync compares reported totals against fetched items and clearly flags truncated pagination while preserving fetched records.

4. Read-only Home search · Enable Use in Oddot to search Zhihu Q&A, articles and synced collections in Home chat; any posting, commenting, liking or following tool requires explicit confirmation.

## Privacy & security

- Official channel & distinction: Connects to official Zhihu Legacy SSE MCP (`https://developer.zhihu.com/api/mcp/global_search/v1/sse`, Bearer auth), official OpenAPI public collections (`https://openapi.zhihu.com`), or local JSON/JSONL snapshots. Use `zhihu-open` if you only need lightweight REST trending/search.
- Private collection boundary: Private collections are excluded unless explicitly authorized by Zhihu; Oddot never logs in via browser cookies or bypasses CAPTCHAs.
- Credential & pagination safety: Bearer tokens stay in macOS Keychain; pagination links enforce official HTTPS allowlists with redirects disabled; local imports reject symlinks and >64 MiB files.
- Quota & revocation: Rate limits follow Zhihu Developer terms; disconnect anytime to wipe Keychain credentials and cache.

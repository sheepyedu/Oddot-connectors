# Zhihu Open

Read-only Q&A search, trending topics and public content

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API · **Estimated clicks**: 2 · **Official portal**: https://openapi.zhihu.com

## Setup steps

![Zhihu Open setup workflow](../../GuideImages/zhihu-open/en.svg)

![Oddot setup screen](../../GuideImages/zhihu-open/ui-zh.png)

1. Get official OpenAPI credentials · Sign in at Zhihu Open Platform (https://openapi.zhihu.com) and copy your API Key / Access Secret (or double-click the bundled `.command` script). For full official remote SSE MCP, public collection pagination verification and local snapshots, use the `zhihu-mcp` connector instead.

2. Connect in Oddot with Smart paste · Open Zhihu Open and click Smart paste to fill credentials from a JSON snippet, `curl` command or raw key; optionally enter a search keyword (leave blank to sync the trending billboard). Credentials stay in macOS Keychain.

3. Verify connection · Check the third-party confirmation and click Connect and sync to verify connectivity to `https://openapi.zhihu.com`.

4. Read-only Home lookup · Once connected, ask Home chat to run `search_zhihu` for public Q&A, trending topics and discussion summaries.

## Privacy & security

- Official REST channel: Connects directly to official Zhihu OpenAPI (`https://openapi.zhihu.com`) for lightweight public search and trending topics; use `zhihu-mcp` for full official remote MCP and public collections.
- Strictly public & read-only: Never posts, comments, likes, follows or reads private messages, drafts or private collections.
- Security & revocation: Credentials stay in macOS Keychain with strict HTTPS allowlists and redirects blocked. Quotas follow Zhihu Open Platform terms; disconnect anytime and rotate keys at https://openapi.zhihu.com.

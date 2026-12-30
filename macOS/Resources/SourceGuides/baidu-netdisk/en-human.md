# Baidu Netdisk (Read-Only MCP)

Official read-only MCP & folder OpenAPI search; all write tools gated

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2–3 · **Official portal**: https://pan.baidu.com/union/doc/

## Setup steps

![Baidu Netdisk (Read-Only MCP) setup workflow](../../GuideImages/baidu-netdisk/en.svg)

![Baidu Netdisk (Read-Only MCP) official portal screenshot](../../GuideImages/baidu-netdisk/portal.png)

![Oddot setup screen](../../GuideImages/baidu-netdisk/ui-zh.png)

1. Prepare a dedicated read-only folder & token · Create a scoped subfolder in Baidu Netdisk (e.g. `/Oddot-ReadOnly`) rather than exposing the full drive; get an official MCP access token via https://pan.baidu.com/union/doc/ or double-click the bundled `.command` script (includes `sample-baidu-netdisk.json`).

2. Connect in Oddot with Smart paste · Open Baidu Netdisk (Read-Only MCP): click Smart paste to extract your token from a config snippet, URL or raw key and select the official remote SSE endpoint (`https://mcp-pan.baidu.com/sse`). You can also choose a local proxy (`http://127.0.0.1:8080/mcp`), enter a scoped folder path (e.g. `/Oddot-ReadOnly`), or drag and drop / auto-detect local JSON manifests from `~/Documents/Oddot-Imports/baidu-netdisk/`.

3. Verify the 9 read-only tools · Check the third-party confirmation and click Connect and sync. Oddot allows only the 9 official read-only tools automatically: `file_list`, `file_doc_list`, `file_image_list`, `file_video_list`, `file_meta`, `file_keyword_search`, `file_semantics_search`, `user_info`, and `get_quota`.

4. Search safely with fail-closed write gates · Enable Use in Oddot to search files and metadata in Home chat; every upload, create, share-link, move, copy, rename or delete tool is strictly write-gated and never runs silently.

## Privacy & security

- Official read-only channel: Uses official Baidu Netdisk remote SSE MCP (`https://mcp-pan.baidu.com/sse`), folder-scoped OpenAPI (`https://pan.baidu.com/rest/2.0/xpan/file`), a local loopback/LAN proxy, or local JSON snapshots.
- Fail-closed 9-tool allowlist: Only `file_list`, `file_doc_list`, `file_image_list`, `file_video_list`, `file_meta`, `file_keyword_search`, `file_semantics_search`, `user_info` and `get_quota` run as read-only; every write, share or unknown tool is write-gated.
- Credential & file safety: Access tokens stay in macOS Keychain and are scrubbed from URLs and logs; local manifests reject symlinks and files >64 MiB; redirects and cloud metadata IPs are blocked.
- Revocation: Disconnect anytime to remove local credentials and snapshots, and revoke the token in the Baidu Netdisk developer console.

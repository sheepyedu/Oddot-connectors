# Tencent Meeting MCP

Official local/remote MCP & meeting snapshots with write gates

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official API / MCP · **Estimated clicks**: 2–3 · **Official portal**: https://meeting.tencent.com/ai-skill/

## Setup steps

![Tencent Meeting MCP setup workflow](../../GuideImages/tencent-meeting-mcp/en.svg)

![Tencent Meeting MCP official portal screenshot](../../GuideImages/tencent-meeting-mcp/portal.png)

![Oddot setup screen](../../GuideImages/tencent-meeting-mcp/ui-zh.png)

1. Get official MCP credentials or local snapshots · Open the official Tencent Meeting AI Skill portal (https://meeting.tencent.com/ai-skill/) to generate your MCP token (`X-Tencent-Meeting-Token` header or Bearer), or double-click the bundled `.command` script to detect a local proxy or stage JSON/JSONL snapshots into `~/Documents/Oddot-Imports/tencent-meeting-mcp/` (includes `sample-tencent-meeting-mcp.json`).

2. Connect in Oddot with Smart paste · Open Tencent Meeting MCP: click Smart paste to auto-extract token and URL from an `mcpServers` JSON or `curl` snippet (connects to `https://mcp.meeting.tencent.com/mcp` by default, with `wemeet-open/v1` and `http://127.0.0.1:8080/mcp` presets). For local snapshots, Oddot auto-detects the import folder on open or accepts drag-and-drop.

3. Verify tool catalog & write gates · Check the third-party confirmation and click Connect and sync. Read-only schedule, recording and summary queries run directly, while booking, editing, cancelling, ending or inviting actions are write-gated.

4. Pair with local recordings · Complements the built-in local Tencent Meeting connector: snapshots separate recurring occurrences by meeting ID + sub-meeting/start time, preserve host/transcript access flags, and require explicit confirmation before any mutation.

## Privacy & security

- Official channel: Connects to official Tencent Meeting remote MCP (`https://mcp.meeting.tencent.com/mcp`, `X-Tencent-Meeting-Token` or Bearer), a local official proxy, or local exported JSON/JSONL snapshots.
- Mandatory write confirmation: All `book`, `create`, `schedule`, `modify`, `update`, `cancel`, `delete`, `end`, `invite` and `reschedule` tools are classified as mutating and blocked without explicit user confirmation.
- Credential & field protection: Tokens stay in macOS Keychain; meeting passcodes are ignored during snapshot parsing; symlinks, >64 MiB files, redirects and cloud metadata IPs are blocked.
- Enterprise permissions: Transcript and recording access follows organization and host policies. Disconnect anytime to wipe Keychain credentials and cache, and revoke tokens at `meeting.tencent.com/ai-skill/`.

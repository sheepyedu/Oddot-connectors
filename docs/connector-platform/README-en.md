<p align="center"><a href="README.md">Chinese (zh-CN)</a> · <strong>English</strong></p>

# Oddot Open Connector Platform

Welcome to the **Oddot Open Connector Platform** developer portal.

Oddot's open connector architecture enables individual developers, teams, and service providers to connect external SaaS apps, local services, personal exports, and existing MCP servers into Oddot using one portable, security-first format — **`.oddotpkg` (`oddot.connector.v2`)** — and publish them via [sheepyedu/Oddot-connectors](https://github.com/sheepyedu/Oddot-connectors) to the Oddot Catalog (`https://syhy.work/oddot-connectors/`) for 1-click installation.

---

## Platform Architecture

Oddot natively imports **`.oddotpkg`** bundles as well as **Anthropic `.mcpb` / `.dxt`**, **OpenAI Codex `plugin.json` & `mcp.json`**, **Official MCP Registry `server.json`**, and **legacy `oddot.connector.v1`** JSON/Markdown definitions. Every connector runs behind Oddot's native Swift security host with Keychain secret isolation, explicit least-privilege permissions, PII redaction, and atomic SQLite snapshots.

```mermaid
flowchart TB
    subgraph Ecosystem["External Ecosystem & Bundles"]
        PKG[".oddotpkg (oddot.connector.v2)"]
        MCPB["Anthropic .mcpb / .dxt"]
        CODEX["Codex plugin.json / mcp.json"]
        REG["MCP Registry server.json"]
        V1["Legacy oddot.connector.v1 JSON / .md"]
    end

    subgraph Entry["Install & Discovery"]
        UI["Oddot Import Dropzone / Double-Click"]
        LINK["Deep-Link: install (Catalog) / import (External HTTPS)"]
        MKT["Oddot Catalog (syhy.work/oddot-connectors)"]
    end

    subgraph Host["Oddot Swift Host"]
        VERIFY["Ed25519 Signature / SHA-256 / Zip-Slip / 25 MiB Guard"]
        FORM["Native user_config Renderer (Smart Paste / Port Probe / Clipboard)"]
        GATE["Least-Privilege Permissions, macOS TCC & Write Confirmation"]
        KC["macOS Keychain Secret Vault"]
    end

    subgraph Runtime["4 Runtime Modes"]
        RMCP["1. remote_mcp (streamable-http / sse)"]
        SMCP["2. stdio_mcp (Local Subprocess JSON-RPC 2.0)"]
        DECL["3. declarative (Zero-Code HTTP / RSS / File / Clipboard)"]
        SYNC["4. sync_command (Any-Language JSONL Sync Protocol)"]
    end

    subgraph Data["Oddot Memory & Agent Surface"]
        SQL["Atomic snapshot.sqlite3 (events.ts epoch ms) + PII Redaction"]
        LIVE["LiveMCP Pinned Tool Registry"]
        APP["Oddot Home Chat, Dreaming & Work Agents"]
    end

    PKG --> UI
    MCPB --> UI
    CODEX --> UI
    REG --> UI
    V1 --> UI
    MKT --> LINK
    LINK --> VERIFY
    UI --> VERIFY

    VERIFY --> FORM
    FORM --> KC
    FORM --> GATE
    KC --> Runtime
    GATE --> Runtime

    RMCP --> LIVE
    SMCP --> LIVE
    RMCP --> SQL
    SMCP --> SQL
    DECL --> SQL
    SYNC --> SQL

    SQL --> APP
    LIVE --> APP
```

---

## Comparing the 4 Runtime Modes

Choose the lightest `runtime.type` that fits your integration in `manifest.json`:

| Criterion | `remote_mcp` | `stdio_mcp` | `declarative` | `sync_command` |
| :--- | :--- | :--- | :--- | :--- |
| **Code required** | Zero code (JSON manifest only) | Reuse existing local MCP server | **Zero code** (mapping rules only) | Small script/binary in any language |
| **Transport / Protocol** | `streamable-http` or `sse` | JSON-RPC 2.0 over stdio (`python`, `node`, `npx`, `uvx`, `binary`) | `kind`: `http_json`, `rss_atom`, `local_file`, or `clipboard` | Oddot JSONL Sync Protocol (`oddot.sync.v1`) |
| **Data model** | Live on-demand tools + catalog snapshot | Live local tools + catalog snapshot | Snapshot written to `snapshot.sqlite3` | Incremental cursor sync written to `snapshot.sqlite3` |
| **Authentication** | `none`, `bearer`, `header`, `query`, `oauth2` (`secret_field`) | `${secret.key}` in `env` only (never in `command`/`args`) | None or Keychain `${secret.key}` in `headers`/`query` | `secrets` JSON object passed over `stdin` |
| **Best suited for** | Official cloud MCP endpoints (maps, docs, SaaS) | Existing CLI/Node/Python MCP servers | RSS feeds, simple REST APIs, CSV/JSON files, clipboard text | Complex parsers (invoices, spreadsheets, local DBs, incremental APIs) |
| **Built-in guards** | Domain allowlist, validated redirects, `disable_sampling`, SHA-256 tool pinning | Minimal env, no secrets in `command`/`args`, write-tool confirmation | SSRF guard, symlink/XXE/size caps, automatic PII redaction | Isolated process, atomic swap, prior snapshot preserved on error |

---

## Ecosystem Interoperability

You do not need to rewrite existing MCP or Codex integrations to ship on Oddot:

| Source Format | Direct Import in Oddot | Upgrade via CLI SDK |
| :--- | :--- | :--- |
| **`.oddotpkg`** (`oddot.connector.v2`) | Drag into Import, double-click, or Deep-Link | Native format |
| **Anthropic `.mcpb` / `.dxt`** | Drag into Import or double-click | `oddot-connector convert server.mcpb` |
| **OpenAI Codex `plugin.json` / `mcp.json`** | Drag into Import | `oddot-connector convert plugin.json` |
| **Official MCP Registry `server.json`** | Drag into Import | `oddot-connector convert server.json` |
| **Legacy `oddot.connector.v1` JSON / `.md`** | Fully backward compatible | `oddot-connector upgrade-v1 legacy.json` |

---

## 5-Minute Quickstart

The official CLI SDK lives at `connectors/open-platform/oddot-connector` (zero third-party dependencies; Python 3.9+ stdlib).

### 1. Scaffold a Connector

Pick one of the four modes (`remote_mcp`, `stdio_mcp`, `declarative`, or `sync_command`):

```bash
oddot-connector --version
oddot-connector init hackernews-feed --mode declarative
cd hackernews-feed
```

This creates the standard `.oddotpkg` scaffold directory:

```text
hackernews-feed/
├── manifest.json
├── assets/
│   ├── icon-light.svg
│   └── icon-dark.svg
├── README.md
├── README-en.md
├── AGENT.md
├── SKILL.md
├── guide.html
├── guide-en.html
└── samples/
    └── sample-data.json
```

(When initialized with `--mode stdio_mcp` or `--mode sync_command`, an `adapter/` directory with `server.py` or `sync.py` is also created.)

### 2. Author `manifest.json`

Every connector declares a `^[a-z][a-z0-9-]{1,47}$` identifier (mounted by the macOS host under runtime ID `open-<id>`), metadata, icons, guides, `hot_update`, runtime definition, declarative native `user_config`, and explicit `permissions`. (In bilingual catalog submissions, fill `name`, `scope`, and `*_zh` fields with Simplified Chinese text.)

```json
{
  "format": "oddot.connector.v2",
  "schema_version": 2,
  "id": "hackernews-feed",
  "version": "1.0.0",
  "name": "Hacker News Digest",
  "name_en": "Hacker News Digest",
  "scope": "Front-page stories via RSS",
  "scope_en": "Front-page stories via RSS",
  "author": {
    "name": "Your Name",
    "github": "your-github-handle",
    "url": "https://example.com"
  },
  "homepage": "https://news.ycombinator.com",
  "repository": "https://github.com/sheepyedu/Oddot-connectors",
  "license": "MIT",
  "category": "socialMedia",
  "declared_tier": "community",
  "keywords": ["news", "rss", "tech", "hackernews"],
  "estimated_clicks": 1,
  "quick_steps": [
    {
      "title_zh": "Confirm RSS URL and connect",
      "title_en": "Confirm RSS URL and connect",
      "detail_zh": "Keep the default front-page RSS URL (or paste your custom feed) and click Connect & Sync.",
      "detail_en": "Keep the default front-page RSS URL (or paste your custom feed) and click Connect & Sync.",
      "action_url": "https://hnrss.github.io/",
      "action_label_zh": "Browse Feeds",
      "action_label_en": "Browse Feeds"
    }
  ],
  "hot_update": {
    "channel": "catalog",
    "min_app_version": "0.11.0"
  },
  "icons": {
    "light": "assets/icon-light.svg",
    "dark": "assets/icon-dark.svg",
    "symbol": "newspaper.fill",
    "accent_hex": "#FF6600"
  },
  "guides": {
    "human_zh": "README.md",
    "human_en": "README-en.md",
    "agent_zh": "AGENT.md",
    "agent_en": "AGENT.md",
    "skill": "SKILL.md",
    "quick_html_zh": "guide.html",
    "quick_html_en": "guide-en.html"
  },
  "runtime": {
    "type": "declarative",
    "kind": "rss_atom",
    "url": "${config.feed_url}",
    "method": "GET",
    "file_extensions": [".xml", ".rss", ".atom"],
    "mapping": {
      "id": "guid",
      "title": "title",
      "body": "description",
      "time": "pubDate"
    },
    "redaction": ["secrets"]
  },
  "user_config": [
    {
      "key": "feed_url",
      "type": "url",
      "label_zh": "RSS Feed URL",
      "label_en": "RSS Feed URL",
      "default_value": "https://hnrss.org/frontpage",
      "required": true,
      "smart_paste": true,
      "portal_url": "https://hnrss.github.io/",
      "portal_label_zh": "Browse Feeds",
      "portal_label_en": "Browse Feeds"
    }
  ],
  "permissions": {
    "network_domains": ["hnrss.org"],
    "local_network": false,
    "filesystem": [],
    "clipboard": false,
    "macos_tcc": [],
    "process_exec": false,
    "write_tools": false,
    "redaction": ["secrets"]
  }
}
```

### 3. Need Custom Parsing? Use `sync_command` (JSONL Protocol)

For arbitrary file formats or incremental APIs, set `"type": "sync_command"` and write a script in any language that reads one JSON payload from `stdin` (`oddot.sync.v1`) and streams newline-delimited JSON objects to `stdout`:

```python
#!/usr/bin/env python3
import json
import sys
from datetime import datetime, timezone

req = json.loads(sys.stdin.read())
# req keys: protocol ("oddot.sync.v1"), connector_id ("<slug>"), scope, config, secrets, cursor, package_dir

print(json.dumps({
    "type": "record",
    "id": "item-001",
    "title": "Sample Event",
    "body": f"Synced scope: {req.get('scope', '')}",
    "time": datetime.now(timezone.utc).isoformat(),
    "mine": True,
}, ensure_ascii=False))

print(json.dumps({
    "type": "cursor",
    "value": "2026-12-30T00:00:00Z",
}))
```

Oddot ingests the stream (note: `{"type": "cursor", "value": "..."}` is the canonical cursor event; `"state"` is accepted only as a compatibility alias), applies declared PII redaction rules, and atomically writes `snapshot.sqlite3` with table `events(id, ts, mine, title, body)` where `ts` is **Unix epoch milliseconds**. On any `{"type":"error","code":"...","message":"..."}` event or non-zero exit, Oddot preserves the last-known-good snapshot untouched.

### 4. Validate, Test, Diff, and Pack

```bash
# Schema, permissions, icon, static HTML safety & secret-leak checks
oddot-connector validate . [--json]

# Run in a local sandbox and inspect emitted records & SQLite output
oddot-connector test . [--config '{}'] [--secrets '{}'] [--scope ./samples/sample-feed.xml] [--live] [--json]

# Compare permissions before publishing an update
oddot-connector diff-permissions ./v1.0.0/manifest.json ./v1.1.0/manifest.json

# Create a portable, zip-slip-safe .oddotpkg archive (auto-generates <6 KiB target zero-JS guide.html & guide-en.html)
oddot-connector pack . -o hackernews-feed.oddotpkg [--no-auto-guide] [--json]
```

For RSS, explicit file selections take priority over bundled samples. Use `--live` with no file or scope to test the URL. A feed without a sample may access the network even without this flag. The runner connects directly and validates the server certificate.

A successful stdio MCP test verifies local path selection and tool discovery. It does not invoke a tool. Check `verification: tool_discovery_only`, then test a read-only call with a known result as shown in the [walkthrough](QUICKSTART.md#验证形态-c-的实际检索结果).

### 5. Modular Hot-Updates & Incremental v1 -> v2 Upgrades

- **Modular Hot-Updates**: Connector updates ship independently of Oddot desktop app releases. Bump `version` (SemVer) and merge your PR -> `publish-catalog.yml` updates `index-v2.json`, `.oddotpkg`, and optional Ed25519 signature sidecar `packages/<id>.oddotpkg.sig` -> Oddot detects the update and runs an automatic **Permission Diff Check**:
  - **Zero new permissions** -> 1-click seamless hot-update preserving Keychain secrets, `user_config`, sync schedules, and `snapshot.sqlite3`.
  - **Expanded permissions** -> explicit user re-approval modal highlighting every newly requested permission before upgrading.
- **Incremental v1 -> v2 Upgrade**: Existing `oddot.connector.v1` JSON snapshots, Markdown guides, and curated connectors keep working seamlessly. Upgrade any v1 package via `oddot-connector upgrade-v1 <legacy.json>` (or `oddot-connector convert <legacy.json>`) with `upgrades_from` to preserve user data, credentials, and schedules.
- **Minimum-Click UX & Zero-JS `guide.html`**: Declare `estimated_clicks` (target 1-2) and 1-4 crisp `quick_steps` with direct portal links; `oddot-connector pack` automatically emits self-contained `guide.html` and `guide-en.html` (target `< 6 KiB`, hard cap `32 KiB`, zero JavaScript, zero external assets, XSS-audited by CI).

### 6. Install Locally in Oddot

Choose any of the install paths:

1. **Drag & Drop**: Open Oddot, navigate to **Connectors -> Import**, and drop `hackernews-feed.oddotpkg` onto the dropzone.
2. **Double-Click**: Double-click `hackernews-feed.oddotpkg` (or any `.mcpb` bundle) in Finder.
3. **Catalog Deep-Link** (once published): Open `oddot://connector/install?id=hackernews-feed&market=oddot`.
4. **External HTTPS Import Deep-Link**: Open `oddot://connector/import?url=<https-url>` (Oddot prompts you to confirm the remote host before downloading).

Oddot displays a security preview card showing the publisher identity, trust badge, requested permissions, and guides before installation.

### 7. Publish to the Oddot Community Catalog

```bash
oddot-connector submit . --registry-dir /path/to/Oddot-connectors
```

`oddot-connector submit` validates, runs `test`, packs a deterministic `.oddotpkg`, and prepares `manifest.json`, `checksums.json`, and `PR_CHECKLIST.md`. Next, copy your connector source directory into `connectors/<id>/` in your fork of `https://github.com/sheepyedu/Oddot-connectors` and open a Pull Request using `git` and `gh pr create`:
1. Automated CI (`validate-pr.yml`) runs `scripts/ci_audit.py`, performs a deterministic dry-run pack (`scripts/build_registry.py --only <id>`), and posts an audit summary with `SHA256SUMS.txt`.
2. After maintainer review and merge to `main`, `publish-catalog.yml` builds deterministic `.oddotpkg` archives, emits optional Ed25519 sidecars `packages/<id>.oddotpkg.sig`, and publishes `index-v2.json` to `https://syhy.work/oddot-connectors/`.
3. Your connector goes live with 1-click install via `oddot://connector/install?id=<id>&market=oddot`.

---

## Core Contract Cheat Sheet

### Categories (`category`)

| Value | English Label | SF Symbol |
| :--- | :--- | :--- |
| `office` | Work & Notes | `doc.text` |
| `mapsTravel` | Maps & Travel | `map` |
| `commerceLife` | Shopping & Life | `bag` |
| `socialMedia` | Social & Media | `sparkles` |
| `financeBills` | Finance & Bills | `yensign.circle` |
| `smartHealth` | Smart & Health | `house` |

### Trust Tiers (`declared_tier`)

| Tier | Meaning | Verification |
| :--- | :--- | :--- |
| `official` | Official provider API / remote MCP or Apple native channel | Maintainer-approved only; community PRs cannot self-assign `official` |
| `localOffline` | 100% local offline file/clipboard/export parser with zero network egress | Enforced by CI (`network_domains: []`, `local_network: false`) |
| `community` | Community-authored connector or local bridge | Default tier for open-source community PRs |

### Native `user_config` Field Types

Oddot renders native macOS SwiftUI controls automatically from `user_config`:

- `text` — single-line text input (supports `smart_paste`)
- `secret` — masked credential field stored exclusively in macOS Keychain (supports `smart_paste` & `portal_url`)
- `url` — HTTPS or local endpoint URL field (supports `smart_paste` & `portal_url`)
- `directory` — native folder picker
- `file` — native file picker (pair with `runtime.file_extensions` such as `[".json", ".csv"]`)
- `select` — native picker with localized `options` (`[{value, label_zh, label_en}]`)
- `toggle` — boolean switch
- `clipboard` — 1-click import from macOS / iPhone Universal Clipboard
- `local_port_probe` — fast loopback probe across integer `probe_ports` and `probe_path` for 1-click local server discovery

### Package Limits & Security Baseline

- **Unified size caps**: Community PR policy is **10 MiB / 200 files** (max 2 MiB per file, 256 KiB `manifest.json`); macOS host hard ceiling is **25 MiB / 200 files**; `guide.html` / `guide-en.html` target is **< 6 KiB** (hard cap **32 KiB**).
- **Zero hardcoded secrets**: CI and host import reject private keys, API tokens, or passwords in manifests, adapters, guides, or samples.
- **Placeholder syntax**: Use dot syntax `${config.key}` and `${secret.key}` only (never colon `${secret:key}`; never place `${secret.*}` inside `command` or `args`).
- **SSRF & network isolation**: Public requests require HTTPS and explicit `network_domains` (exact host or `*.example.com` with >=2 labels after `*.`; no `*.com`, no `*`, no IP literals). Redirect targets are re-validated (auth headers stripped cross-host, max 3 hops), and cloud metadata IPs (`169.254.0.0/16`, `fe80::/10`, `100.100.100.200`) and credentialed URLs are blocked.
- **Filesystem scopes**: Unified 4 canonical values in `permissions.filesystem`: `user_selected`, `downloads`, `documents`, `desktop`.
- **No symlinks / no XXE / no zip-slip**: File and archive readers reject symlinks, XML `<!ENTITY`/`<!DOCTYPE` declarations, path traversal (`..`), and oversized payloads.
- **Write & payment confirmation**: Set `permissions.write_tools` (`boolean`) and optionally declare per-tool metadata in top-level `tools` (`[{"name", "description"?, "access"?: "read"|"write", "requires_confirmation"?: bool}]`). Mutating/financial tools always require explicit native confirmation.
- **Built-in PII redaction**: Declare `permissions.redaction` flags (`phone`, `pickup_code`, `plate`, `ticket`, `gps`, `secrets`) so sensitive fields are scrubbed before storage.
- **Roadmap items**: Interactive browser OAuth 2.1 PKCE login flow (beyond stored Keychain bearer tokens) and automated `revoked.json` feed revocation are currently on the **Roadmap**.

---

## Complete Documentation Index

The deep-dive specification documents below are authored primarily in Simplified Chinese alongside English JSON schemas, CLI commands, and code snippets:

| Document | Scope |
| :--- | :--- |
| [README.md](README.md) | Platform overview, architecture diagram, and navigation (zh-CN) |
| [README-en.md](README-en.md) | English developer portal overview and quickstart (this document) |
| [QUICKSTART.md](QUICKSTART.md) | Hands-on 5-minute walkthrough with runnable examples for all 4 runtime modes |
| [MANIFEST_SPEC.md](MANIFEST_SPEC.md) | Full `oddot.connector.v2` schema, `user_config`, JSONL Sync Protocol (`oddot.sync.v1`), error codes & v1 compatibility |
| [CODEX_AND_MCPB_GUIDE.md](CODEX_AND_MCPB_GUIDE.md) | Direct import & CLI conversion for `.mcpb`/`.dxt`, Codex `plugin.json`/`mcp.json`, MCP Registry `server.json`, write gates & OAuth 2.1 roadmap |
| [PERMISSIONS_AND_SECURITY.md](PERMISSIONS_AND_SECURITY.md) | Least-privilege permissions, macOS TCC guide, Keychain isolation, SSRF/symlink/XXE/zip-slip defenses, PII redaction & audit checklist |
| [UI_AND_ICONS_GUIDE.md](UI_AND_ICONS_GUIDE.md) | Dual-theme icons (Aizuri & Flow palettes), `app_bundle_ids`, 1-2 click UX patterns & bilingual guide templates |
| [COMMUNITY_SUBMISSION.md](COMMUNITY_SUBMISSION.md) | Fork & PR workflow to `sheepyedu/Oddot-connectors`, `validate-pr.yml` checks, Ed25519 signing (`publish-catalog.yml`) & incident response |

[Media requests, sync batches and examples](MEDIA_AND_SYNC.md)

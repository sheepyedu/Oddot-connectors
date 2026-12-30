# Health & PHR

Local Mirobody, Apple Health, Garmin & checkup report archive

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Local archive / Self-hosted MCP · **Estimated clicks**: 2 · **Apple guide**: https://support.apple.com/111776

## Setup steps

![Health & PHR setup workflow](../../GuideImages/health-phr/en.svg)

![Oddot setup screen](../../GuideImages/health-phr/ui-zh.png)

1. Prepare local health exports or Mirobody · Supports Apple Health `export.zip` (parsed directly without manual unzipping), `export.xml`, Garmin CSV/JSON, Markdown checkup reports (`.md`, e.g. parsed locally with MinerU `>=4.5.3` `basic` mode and human-verified), or a folder of files; or run self-hosted Mirobody MCP (`:8080/mcp`) or the bundled `.command` script (includes `sample-health-phr.xml`).

2. Auto-detect, Scan Downloads or drag-and-drop · Open Health & PHR in Oddot: files in `~/Documents/Oddot-Imports/health-phr/` auto-detect on open, click **Scan Downloads** to find a recent `export.zip`, or drag and drop files/folders onto the window. Running local Mirobody `:8080` servers also appear as 1-click chips.

3. Sync with timezone preservation · Check the third-party confirmation and click Connect and sync; original local timezone offsets are strictly preserved.

4. Review personal health trends · Verify record counts and report dates; enable Use in Oddot only if you want summaries available in personal chat for visit prep.

## Privacy & security

- 100% local & isolated from Work: Health archives stay on your Mac, never upload to third-party health clouds, and stay excluded from Work contexts unless you explicitly enable Use in Oddot.
- Archive & SSRF safety: Direct `export.zip` parsing enforces strict uncompressed-size limits and blocks symlinks/Zip Slip; local MCP bridges allow loopback/LAN hosts only.
- Non-medical disclaimer: Summaries are for personal recordkeeping only and are not medical advice, diagnosis or treatment. Always rely on original lab reports and licensed clinicians.

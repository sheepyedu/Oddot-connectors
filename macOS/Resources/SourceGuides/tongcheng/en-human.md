# Tongcheng Travel & TMC

Personal offline trip imports or Enterprise Tongcheng TMC MCP

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Official channel · **Estimated clicks**: 2–3 · **Official portal**: https://tmc.ly.com

## Setup steps

![Tongcheng Travel & TMC setup workflow](../../GuideImages/tongcheng/en.svg)

![Oddot setup screen](../../GuideImages/tongcheng/ui-zh.png)

1. Choose your mode · For Personal Mode, save Tongcheng flight/hotel booking, ticketing or cancellation notices (`.eml`/`.json`/`.csv`/`.txt`); for Enterprise TMC Mode, obtain your official Tongcheng TMC MCP URL (`https://tmc.ly.com/...`) or local TMC proxy endpoint and tenant credentials from your corporate travel admin.

2. Run the helper script · Double-click the bundled `.command` script to stage personal files into `~/Documents/Oddot-Imports/tongcheng/` or copy your Enterprise TMC MCP URL to the clipboard.

3. Bind in Oddot · Open Tongcheng Travel & TMC in Oddot, enter either your local folder (Personal Mode) or your TMC MCP endpoint and tenant credentials (Enterprise Mode), and click Connect and sync.

4. Review trips & tool permissions · Personal Mode distinguishes booked, ticketed and cancelled states with cancellation precedence; Enterprise TMC Mode connects read-only and classifies all booking, ticketing, payment and approval tools as write actions requiring explicit confirmation.

> Quick-start tip: Oddot auto-detects `~/Documents/Oddot-Imports/tongcheng/` on open; accepts file/folder drag-and-drop; plus the bundled `.command` helper script (preview with `sample-tongcheng.json`); supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Source type: Strictly separated Dual Mode — Official Local Export Import (Personal Mode, 100% offline) and Official API/MCP or Local/LAN TMC Proxy (Enterprise Mode, restricted to `tmc.ly.com` / `open.tmc.ly.com` HTTPS or validated local/LAN addresses).
- Financial & write protection: Any MCP tool that books, issues tickets, pays, cancels or approves expenses is classified as `write` so Oddot requires explicit confirmation before execution.
- Credential & PII safety: Helper scripts never save plaintext credentials to disk; personal order numbers are masked to `****1234` and ID/phone numbers are redacted locally.

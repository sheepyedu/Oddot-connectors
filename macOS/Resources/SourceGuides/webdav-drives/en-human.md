# WebDAV Drives

Read-only search via local OpenList or Quark WebDAV

Third-party connector. Verify the publisher and permissions to protect your privacy.

> **Channel**: Community · **Estimated clicks**: 2–3 · **Project**: https://github.com/OpenListTeam/OpenList

## Setup steps

![WebDAV Drives setup workflow](../../GuideImages/webdav-drives/en.svg)

![WebDAV Drives project portal screenshot](../../GuideImages/webdav-drives/portal.png)

![Oddot setup screen](../../GuideImages/webdav-drives/ui-zh.png)

1. Run a local or LAN bridge · Deploy OpenList or a local Quark WebDAV bridge on your own Mac or LAN host. When mounting Aliyun Drive in OpenList, configure the recommended `api.oplist.org.cn` token endpoint inside OpenList.

2. Create a read-only user · Create a dedicated read-only WebDAV user inside your local OpenList or bridge and restrict its base path to the exact folders you want to search.

3. Bind in Oddot · Open WebDAV Drives in Oddot and enter your localhost or LAN WebDAV URL, subpath and read-only credentials. Credentials stay strictly in macOS Keychain.

4. Connect and search · Click Connect and sync to index directory listings and small text files (`.md`/`.txt`/`.json`) into a local read-only snapshot for Home chat search.

> Quick-start tip: Oddot auto-probes local ports (`127.0.0.1:5244/dav/`) on open with 1-click fill chips; supports 1-click **Smart paste** (paste a full `mcpServers` JSON, `curl` command or URL with query parameters to auto-extract credentials).

## Privacy & security

- Connects only to your local or LAN OpenList or Quark WebDAV bridge; Oddot never uses unknown public relays and never asks for your cloud drive passwords directly.
- Strictly read-only: Oddot only lists and reads files and NEVER performs uploads, writes, renames, moves or deletions on your cloud drives.
- Pause or disconnect anytime in details to clear local credentials and cached directory listings, and disable the read-only account in OpenList anytime.

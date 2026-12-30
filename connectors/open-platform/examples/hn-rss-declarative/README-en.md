# Hacker News RSS (Declarative)

Zero-code declarative `rss_atom` connector for Hacker News RSS feeds and local `.xml` feed snapshots.

## Security & Privacy

- Zero subprocess execution (`process_exec: false`), strict allowlist limited to `hnrss.org`.
- Rejects XML `<!ENTITY` XXE payloads and symlinks.
- Automatically redacts phone numbers, pickup codes, GPS coordinates, and secrets prior to SQLite storage.

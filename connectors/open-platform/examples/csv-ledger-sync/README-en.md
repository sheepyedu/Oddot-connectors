# Local CSV Ledger Sync

Offline `sync_command` reference connector implementing Oddot's JSONL Sync Protocol (`oddot.sync.v1`) with incremental cursor tracking and automatic PII redaction for phone numbers, license plates, and e-ticket numbers.

## Privacy & Incremental Sync

- Completely offline (`network_domains: []`, `local_network: false`).
- Rejects symlinks via `O_NOFOLLOW` and caps input file sizes.
- Tracks incremental `tx_id` cursors across sync runs.

#!/usr/bin/env python3
"""Oddot JSONL Sync Protocol (oddot.sync.v1) adapter for local CSV ledgers.

Reads a single JSON request on stdin (`protocol`, `config`, `cursor`, `scope`),
parses the chosen CSV safely (rejecting symlinks via O_NOFOLLOW), skips records
at or before `cursor`, and emits JSONL `record` + `cursor` messages on stdout.
"""
from __future__ import annotations

import csv
import io
import json
import os
import stat
import sys

MAX_CSV_BYTES = 32 * 1024 * 1024


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _safe_read_csv(path: str) -> str:
    if os.path.islink(path):
        raise ValueError("symlink_rejected")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("not_regular_file")
        if st.st_size > MAX_CSV_BYTES:
            raise ValueError("file_too_large")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_CSV_BYTES:
                raise ValueError("file_too_large")
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def main() -> int:
    try:
        req = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        _emit({"type": "error", "code": "invalid_stdin", "message": "Malformed sync request"})
        return 1

    if req.get("protocol") != "oddot.sync.v1":
        _emit({"type": "error", "code": "protocol_mismatch", "message": "Expected oddot.sync.v1"})
        return 1

    cfg = req.get("config") if isinstance(req.get("config"), dict) else {}
    target = str(cfg.get("csv_path") or req.get("scope") or "").strip()
    if not target:
        _emit({"type": "error", "code": "missing_csv_path", "message": "No CSV ledger path provided"})
        return 1

    try:
        text = _safe_read_csv(target)
    except (OSError, ValueError) as exc:
        _emit({"type": "error", "code": "read_failed", "message": str(exc)})
        return 1

    cursor = str(req.get("cursor") or "").strip()
    _emit({"type": "batch", "mode": "delta"})
    reader = csv.DictReader(io.StringIO(text))
    latest_cursor = cursor

    for idx, row in enumerate(reader, 1):
        tx_id = (row.get("tx_id") or ("tx-%04d" % idx)).strip()
        if cursor and tx_id <= cursor:
            continue
        date_str = (row.get("date") or "").strip()
        merchant = (row.get("merchant") or "Entry").strip()
        category = (row.get("category") or "General").strip()
        amount = (row.get("amount") or "0.00").strip()
        currency = (row.get("currency") or "CNY").strip()
        note = (row.get("note") or "").strip()
        direction = (row.get("direction") or "out").strip().lower()

        title = "%s · %s %s (%s)" % (merchant, amount, currency, category)
        body = "Category: %s | Amount: %s %s | Note: %s" % (category, amount, currency, note)
        _emit(
            {
                "type": "record",
                "id": tx_id,
                "time": date_str,
                "mine": 1 if direction in ("out", "expense", "mine") else 0,
                "title": title,
                "body": body,
            }
        )
        if not latest_cursor or tx_id > latest_cursor:
            latest_cursor = tx_id

    if latest_cursor:
        _emit({"type": "cursor", "value": latest_cursor})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

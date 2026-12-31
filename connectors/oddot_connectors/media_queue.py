"""Deferred, opt-in attachment processing. The queue contains references and text only."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import time
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

from . import media, runtime_env

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    pack TEXT NOT NULL,
    media_kind TEXT NOT NULL,
    locator_json TEXT NOT NULL,
    message_time_ms INTEGER NOT NULL,
    chat_title TEXT NOT NULL DEFAULT '',
    sender TEXT NOT NULL DEFAULT '',
    mine INTEGER,
    direct_key TEXT,
    scope_key TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at INTEGER NOT NULL DEFAULT 0,
    enqueued_at INTEGER NOT NULL,
    started_at INTEGER,
    finished_at INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_pack_status ON jobs(pack, status, retry_at, enqueued_at);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source, source_ref);
CREATE TABLE IF NOT EXISTS results (
    source TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    pack TEXT NOT NULL,
    media_kind TEXT NOT NULL,
    message_time_ms INTEGER NOT NULL,
    chat_title TEXT NOT NULL DEFAULT '',
    sender TEXT NOT NULL DEFAULT '',
    mine INTEGER,
    direct_key TEXT,
    scope_key TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    extracted_text TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    committed_batch_id INTEGER,
    committed_at INTEGER,
    PRIMARY KEY (source, source_ref, pack)
);
CREATE INDEX IF NOT EXISTS idx_results_source_committed ON results(source, committed_batch_id, message_time_ms);
CREATE TABLE IF NOT EXISTS staged_results (
    source TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    pack TEXT NOT NULL,
    media_kind TEXT NOT NULL,
    message_time_ms INTEGER NOT NULL,
    chat_title TEXT NOT NULL DEFAULT '',
    sender TEXT NOT NULL DEFAULT '',
    mine INTEGER,
    direct_key TEXT,
    scope_key TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL,
    extracted_text TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (source, source_ref, pack)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
PACK_KINDS = {
    "ocr": "image",
    "frames": "video",
    "transcribe": "audio",
    "document": "file",
}
LOCATORS = {
    "local_file": {"path", "root", "mtime", "size"},
    "wechat_archive_entry": {"archive_path", "member", "file_name", "mtime", "size"},
    "wechat_snapshot": {
        "base",
        "shard",
        "table",
        "peer",
        "server",
        "local",
        "time",
        "local_type",
        "media_hint",
        "file_name",
    },
    "feishu_im": {
        "message_id",
        "chat_id",
        "file_key",
        "resource_type",
        "file_name",
        "account_dir",
        "revision",
    },
    # This is the opaque document block ID, never the bearer credential.
    "feishu_drive_media": {"token", "api_base"},
}


def _now():
    return time.time_ns() // 1_000_000


def _hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def queue_path(data_home=None):
    return media.private_folder(data_home) / "media-queue-v1.sqlite3"


def connect(data_home=None):
    media.private_folder(data_home, create=True)
    path = queue_path(data_home)
    # Do not open and close an existing SQLite file here. Closing an unrelated
    # descriptor can release the process's advisory locks on other connections.
    try:
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(path) + suffix)
        try:
            info = candidate.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("unsafe_queue")
            if stat.S_IMODE(info.st_mode) != 0o600:
                os.chmod(candidate, 0o600, follow_symlinks=False)
        except FileNotFoundError:
            if not suffix:
                raise
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.executescript(SCHEMA)
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def _write(db):
    if db.in_transaction:
        # Snapshot reconciliation owns the surrounding transaction.
        yield
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield


def _locator(source, locator):
    kind = locator["kind"]
    allowed = {
        "feishu": ("feishu_im",),
        "feishu-workspace": ("local_file", "feishu_drive_media"),
        "wechat": ("wechat_snapshot",),
        "wechat-export": ("local_file", "wechat_archive_entry"),
    }
    if (
        kind not in allowed[media.provider(source)]
        or set(locator) - LOCATORS[kind] - {"kind"}
        or any(type(v) not in (str, int, float) for v in locator.values())
    ):
        raise ValueError("invalid_locator")
    if kind == "wechat_snapshot":
        if (
            not all(type(locator.get(k)) is int for k in ("server", "local", "time"))
            or not all(
                isinstance(locator.get(k), str) and locator[k]
                for k in ("base", "shard", "table", "peer")
            )
            or not re.fullmatch(r"Msg_[a-f0-9]{32}", locator["table"])
            or not re.fullmatch(r"message_[0-9]+\.db", locator["shard"])
            or len(locator["peer"]) > 512
            or ("local_type" in locator and type(locator["local_type"]) is not int)
        ):
            raise ValueError("invalid_locator")
        for key in ("media_hint", "file_name"):
            hint = locator.get(key, "")
            if (
                not isinstance(hint, str)
                or len(hint) > 255
                or "/" in hint
                or "\\" in hint
                or "data:" in hint.lower()
                or re.fullmatch(r"[A-Za-z0-9+]{64,}={0,2}", hint)
            ):
                raise ValueError("invalid_locator")
    encoded = json.dumps(
        locator,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    if len(encoded) > 16384 or any(
        isinstance(v, str) and "\0" in v for v in locator.values()
    ):
        raise ValueError("invalid_locator")
    return encoded


def enqueue(
    source,
    source_ref,
    pack,
    media_kind,
    locator,
    message_time_ms,
    *,
    chat_title="",
    sender="",
    mine=None,
    direct_key=None,
    scope_key="",
    data_home=None,
    db=None,
    retry_denied=False,
):
    """Schedule a pointer and return only its identity and state, never its content."""
    source = media.canonical_source(source)
    if pack not in PACK_KINDS or not source_ref or "\0" in source_ref:
        raise ValueError("invalid_job")
    encoded = _locator(source, locator)
    job_id = _hash(f"{source}\0{source_ref}\0{pack}\0{_hash(encoded)}")[:32]
    connection = closing(connect(data_home)) if db is None else nullcontext(db)
    with connection as conn, _write(conn):
        current = conn.execute(
            """
            SELECT status FROM jobs WHERE job_id=? AND scope_key=?
        """,
            (job_id, scope_key),
        ).fetchone()
        if current:
            if retry_denied and current[0] in ("denied", "failed"):
                conn.execute(
                    """UPDATE jobs SET status='pending',attempts=0,retry_at=0,
                       started_at=NULL,finished_at=NULL,error=NULL WHERE job_id=?""",
                    (job_id,),
                )
                return {"job_id": job_id, "status": "pending", "pack": pack}
            return {"job_id": job_id, "status": current[0], "pack": pack}
        # Upgrading the locator format alone must not retire usable evidence.
        # Only the exact previous job for an unedited parent is eligible. A
        # matching completion time ties this job to its published result (a
        # replacement job may otherwise be accompanied by an older result).
        if (
            locator["kind"] == "feishu_im"
            and type(locator.get("revision")) is int
            and locator["revision"] == message_time_ms > 0
            and scope_key
            and scope_key == locator.get("chat_id")
        ):
            legacy = _locator(
                source, {k: v for k, v in locator.items() if k != "revision"}
            )
            old_id = _hash(f"{source}\0{source_ref}\0{pack}\0{_hash(legacy)}")[:32]
            upgraded = conn.execute(
                """UPDATE jobs SET job_id=?,locator_json=?
                   WHERE job_id=? AND locator_json=? AND status='done' AND error IS NULL
                     AND source=? AND source_ref=? AND pack=? AND scope_key=?
                     AND message_time_ms=? AND media_kind=? AND mine IS ? AND direct_key IS ?
                     AND EXISTS (SELECT 1 FROM results r
                         WHERE r.source=jobs.source AND r.source_ref=jobs.source_ref
                           AND r.pack=jobs.pack AND r.scope_key=jobs.scope_key
                           AND r.message_time_ms=jobs.message_time_ms AND r.media_kind=jobs.media_kind
                           AND r.created_at=jobs.finished_at AND r.committed_batch_id IS NOT NULL)
                     AND NOT EXISTS (SELECT 1 FROM staged_results s
                         WHERE s.source=jobs.source AND s.source_ref=jobs.source_ref AND s.pack=jobs.pack)""",
                (
                    job_id,
                    encoded,
                    old_id,
                    legacy,
                    source,
                    source_ref,
                    pack,
                    scope_key,
                    message_time_ms,
                    media_kind,
                    mine,
                    direct_key,
                ),
            ).rowcount
            if upgraded:
                return {"job_id": job_id, "status": "done", "pack": pack}
        # A new IM attachment can have the same message ID and creation time.
        # Revoke the old evidence even if its replacement later fails.
        if media.provider(source) == "feishu":
            _invalidate(conn, source, source_ref, pack)
        for table in ("jobs", "staged_results"):
            conn.execute(
                f"DELETE FROM {table} WHERE source=? AND source_ref=? AND pack=?",
                (source, source_ref, pack),
            )
        conn.execute(
            "DELETE FROM results WHERE source=? AND source_ref=? AND pack=? AND committed_batch_id IS NULL",
            (source, source_ref, pack),
        )
        conn.execute(
            """
            INSERT INTO jobs(job_id,source,source_ref,pack,media_kind,locator_json,message_time_ms,
                             chat_title,sender,mine,direct_key,scope_key,enqueued_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
            (
                job_id,
                source,
                source_ref,
                pack,
                media_kind,
                encoded,
                int(message_time_ms),
                chat_title[:500],
                sender[:200],
                mine,
                direct_key,
                scope_key,
                _now(),
            ),
        )
    return {"job_id": job_id, "status": "pending", "pack": pack}


def get_committed_text(source, source_ref, pack=None, data_home=None):
    """Explicit transient display only. Do not create a store or read staged rows."""
    source = media.canonical_source(source)
    granted = media.authorized_packs(source, data_home)
    if not granted:
        return None
    path = queue_path(data_home)
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            info = Path(str(path) + suffix).lstat()
        except FileNotFoundError:
            if not suffix:
                return None
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unsafe_queue")
    with closing(
        sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0.3)
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        rows = db.execute(
            """
            SELECT pack,extracted_text FROM results WHERE source=? AND source_ref=?
            AND committed_batch_id IS NOT NULL AND (? IS NULL OR pack=?)
            AND (source<>'feishu-workspace' OR NOT EXISTS (
                SELECT 1 FROM jobs j WHERE j.source=results.source AND j.source_ref=results.source_ref
                AND j.pack=results.pack AND j.status<>'done'))
            ORDER BY pack
        """,
            (source, source_ref, pack, pack),
        )
        return "\n".join(text for op, text in rows if op in granted) or None


def _meta(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, str(value)))


def _bump(db, source):
    db.execute(
        """INSERT INTO meta(key,value) VALUES(?, '1') ON CONFLICT(key)
                  DO UPDATE SET value=CAST(meta.value AS INTEGER)+1""",
        ("source_gen:" + source,),
    )


def _invalidate(db, source, source_ref, pack):
    if db.execute(
        """DELETE FROM results WHERE source=? AND source_ref=? AND pack=?
           AND committed_batch_id IS NOT NULL""",
        (source, source_ref, pack),
    ).rowcount:
        _bump(db, source)


def _status(db):
    packs = {
        p: {
            "pending": 0,
            "processing": 0,
            "done": 0,
            "failed": 0,
            "denied": 0,
            "skipped": 0,
        }
        for p in PACK_KINDS
    }
    for pack, state, count in db.execute(
        "SELECT pack,status,count(*) FROM jobs GROUP BY pack,status"
    ):
        if pack in packs and state in packs[pack]:
            packs[pack][state] = count
    meta = dict(db.execute("SELECT key,value FROM meta"))
    return {
        "packs": packs,
        "total_pending": sum(p["pending"] for p in packs.values()),
        "total_processing": sum(p["processing"] for p in packs.values()),
        "staged_results": db.execute(
            "SELECT (SELECT count(*) FROM staged_results) + "
            "(SELECT count(*) FROM results WHERE committed_batch_id IS NULL)"
        ).fetchone()[0],
        **{
            k: int(meta.get(k, 0))
            for k in ("last_batch_id", "last_batch_at", "last_result_at")
        },
    }


def status(data_home=None):
    with closing(connect(data_home)) as db, db:
        db.execute("BEGIN")
        return _status(db)


def _discard_inactive_drafts(db, data_home):
    """Do not publish work if access was withdrawn after extraction."""
    for source, pack in db.execute("""
        SELECT source,pack FROM staged_results
        UNION SELECT source,pack FROM results WHERE committed_batch_id IS NULL
    """).fetchall():
        if media.provider(source) not in ("feishu", "feishu-workspace"):
            continue
        if pack in media.authorized_packs(source, data_home):
            continue
        # Older stores may have no job for an unpublished result. Preserve
        # those migrations only while the source itself remains usable.
        backed = (
            """ AND EXISTS (SELECT 1 FROM jobs j WHERE j.source=?
            AND j.pack=? AND j.source_ref={table}.source_ref)"""
            if media.usage_enabled(source, data_home)
            else ""
        )
        args = (source, pack)
        db.execute(
            """
            UPDATE jobs SET status='skipped',error=NULL,started_at=NULL,finished_at=NULL,retry_at=0
            WHERE source=? AND pack=? AND source_ref IN (
                SELECT source_ref FROM staged_results WHERE source=? AND pack=?
                UNION SELECT source_ref FROM results WHERE source=? AND pack=? AND committed_batch_id IS NULL)
        """,
            args * 3,
        )
        for table in ("staged_results", "results"):
            where = " AND committed_batch_id IS NULL" if table == "results" else ""
            db.execute(
                f"DELETE FROM {table} WHERE source=? AND pack=?"
                + where
                + backed.format(table=table),
                args * (2 if backed else 1),
            )


def commit_batch(data_home=None):
    with closing(connect(data_home)) as db, _write(db):
        _discard_inactive_drafts(db, data_home)
        row = db.execute("SELECT value FROM meta WHERE key='last_batch_id'").fetchone()
        batch = int(row[0]) if row else 0
        now = _now()
        counts = dict(
            db.execute("""
            SELECT source,count(*) FROM (
                SELECT source,source_ref,pack FROM staged_results
                UNION SELECT source,source_ref,pack FROM results WHERE committed_batch_id IS NULL
            ) GROUP BY source
        """)
        )
        count = sum(counts.values())
        if count:
            batch += 1
            db.execute(
                "UPDATE results SET committed_batch_id=?,committed_at=? WHERE committed_batch_id IS NULL",
                (batch, now),
            )
            db.execute(
                """
                INSERT OR REPLACE INTO results(source,source_ref,pack,media_kind,message_time_ms,
                    chat_title,sender,mine,direct_key,scope_key,content_hash,extracted_text,created_at,
                    committed_batch_id,committed_at)
                SELECT source,source_ref,pack,media_kind,message_time_ms,chat_title,sender,mine,
                    direct_key,scope_key,content_hash,extracted_text,created_at,?,? FROM staged_results
            """,
                (batch, now),
            )
            db.execute("DELETE FROM staged_results")
            for source in counts:
                _bump(db, source)
            _meta(db, "last_batch_id", batch)
            _meta(db, "last_batch_at", now)
        return {"batch_id": batch, "committed": count}


def clear_source(source, data_home=None):
    source = media.canonical_source(source)
    with closing(connect(data_home)) as db, _write(db):
        _bump(db, source)
        return {
            table: db.execute(f"DELETE FROM {table} WHERE source=?", (source,)).rowcount
            for table in ("jobs", "staged_results", "results")
        }


def reconcile(source, candidates, *, retain=None, data_home=None, retry_scopes=()):
    """Publish a fully validated snapshot and revoke removed references in one write.

    retain(ref, pack, scope) protects untouched records in incremental IM syncs.
    A removed claim cannot later stage text, even if a decoder is still running.
    """
    source = media.canonical_source(source)
    candidates = list(candidates)
    if not candidates and not queue_path(data_home).exists():
        return
    with closing(connect(data_home)) as db, _write(db):
        current = {(j["source_ref"], j["pack"]) for j in candidates}
        removed = set()
        published_keys = set()
        for table in ("jobs", "staged_results", "results"):
            published = "committed_batch_id IS NOT NULL" if table == "results" else "0"
            for ref, pack, scope, committed in db.execute(
                f"SELECT source_ref,pack,scope_key,{published} FROM {table} WHERE source=?",
                (source,),
            ):
                if committed:
                    published_keys.add((source, ref, pack))
                if (ref, pack) not in current and not (
                    retain and retain(ref, pack, scope)
                ):
                    removed.add((source, ref, pack))
        for table in ("jobs", "staged_results", "results"):
            db.executemany(
                f"DELETE FROM {table} WHERE source=? AND source_ref=? AND pack=?",
                removed,
            )
        if not published_keys.isdisjoint(removed):
            _bump(db, source)
        if candidates:
            granted = media.authorized_packs(source, data_home)
            for job in candidates:
                if job["pack"] in granted:
                    enqueue(
                        source,
                        **job,
                        db=db,
                        retry_denied=job.get("scope_key") in retry_scopes,
                    )


def _recover_skipped(db, source, pack, data_home):
    with _write(db):
        pairs = db.execute(
            """
            SELECT DISTINCT source,pack FROM jobs WHERE status='skipped' AND error IS NULL
            AND (? IS NULL OR source=?) AND (? IS NULL OR pack=?)
        """,
            (source, source, pack, pack),
        ).fetchall()
        for key, operation in pairs:
            if operation in media.available_packs(key, data_home):
                db.execute(
                    """UPDATE jobs SET status='pending',attempts=0,started_at=NULL,
                              finished_at=NULL,retry_at=0 WHERE source=? AND pack=?
                              AND status='skipped' AND error IS NULL""",
                    (key, operation),
                )


def _claim(db, source, pack):
    with _write(db):
        now = _now()
        db.execute(
            """UPDATE jobs SET status='pending',started_at=NULL,retry_at=0
                      WHERE status='processing' AND coalesce(started_at,0)<?""",
            (now - 300_000,),
        )
        # Concurrent coordinator launches must also serialize the native decoders.
        if db.execute(
            "SELECT 1 FROM jobs WHERE status='processing' LIMIT 1"
        ).fetchone():
            return None
        row = db.execute(
            """
            SELECT job_id FROM jobs WHERE status='pending' AND retry_at<=?
            AND (? IS NULL OR source=?) AND (? IS NULL OR pack=?)
            ORDER BY enqueued_at,rowid LIMIT 1
        """,
            (now // 1000, source, source, pack, pack),
        ).fetchone()
        if not row:
            return None
        # Distinct leases even when a clear and re-enqueue recreate the same
        # job in one millisecond. Keep crash recovery tied to wall-clock time.
        prior = db.execute(
            "SELECT value FROM meta WHERE key='last_claim_ms'"
        ).fetchone()
        if prior and abs(int(prior[0]) - now) < 300_000:
            now = max(now, int(prior[0]) + 1)
        _meta(db, "last_claim_ms", now)
        db.execute(
            "UPDATE jobs SET status='processing', started_at=?,attempts=attempts+1,error=NULL WHERE job_id=?",
            (now, row[0]),
        )
        return db.execute("SELECT * FROM jobs WHERE job_id=?", (row[0],)).fetchone()


def _account_resource():
    """Child entry point. Select the profile before anything imports the OAuth store."""
    from . import accounts

    locator, source, slot, root, pack = json.load(sys.stdin)
    if slot and not accounts.select([slot, "--cli", "feishu", "sync"]):
        sys.exit(77)
    from .feishu.transport import Problem

    try:
        raw = _feishu_im(locator, source, Path(root), pack)
    except PermissionError:
        sys.exit(77)
    except Problem as exc:
        sys.exit(77 if str(exc) in DENIED else 1)
    if not 0 < len(raw) <= media.LIMIT:
        sys.exit(77)
    sys.stdout.buffer.write(raw)


DENIED = {
    "http_401",
    "http_403",
    "http_404",
    "forbidden",
    "permission_denied",
    "wrong_profile",
    "response_size",
    "unsupported_route",
    "unsafe_path",
}


def _binding_revision(home, source):
    if media.provider(source) != "feishu":
        return None
    folder = (
        home
        if source == "feishu"
        else home / "Accounts" / media.canonical_source(source)
    ) / "feishu"
    # Do not read credentials. Binding changes replace or touch one of these
    # markers under sync.lock; token refresh alone does not invalidate a job.
    revision = []
    for name in (
        "settings.json",
        "use-token",
        "global-cli.json",
        "cli-disconnected",
        "oauth-success.json",
    ):
        try:
            info = (folder / name).lstat()
            revision.append((info.st_ino, info.st_mtime_ns))
        except FileNotFoundError:
            revision.append(None)
    return tuple(revision)


def _feishu_im(locator, source, home, pack):
    """Use the account's saved auth, after checking local scope and the current identity."""
    from . import accounts
    from .feishu import FeishuConnector
    from .wechat_media import regular

    account = (
        source.replace("feishu@", "account-feishu-") if source != "feishu" else None
    )
    folder = (home / "Accounts" / account if account else home) / "feishu"
    if (
        pack not in media.available_packs(source, home)
        or Path(locator["account_dir"]) != folder.resolve()
        or folder.is_symlink()
        or (folder / "paused").exists()
    ):
        raise PermissionError
    if account != accounts.active or home != runtime_env.data_home():
        # Account selection must precede imports of the global OAuth store. A
        # separate interpreter also keeps a multi-job drain from mixing profiles.
        import subprocess

        package = Path(__file__).resolve().parents[1]
        code = (
            "import sys; sys.path.insert(0,sys.argv[1]); sys.path.append(sys.argv[2]);"
            "from oddot_connectors.media_queue import _account_resource; _account_resource()"
        )
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                code,
                str(package),
                str(package.parent / "dependencies"),
            ],
            input=json.dumps([locator, source, account, str(home), pack]).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=140,
            check=False,
            env={**os.environ, "ODDOT_DATA_HOME": str(home)},
        )
        if proc.returncode == 77:
            raise PermissionError
        if proc.returncode:
            raise RuntimeError("provider")
        return proc.stdout
    revision = _binding_revision(home, source)
    cfg = json.loads(regular(folder / "settings.json", 1024 * 1024))
    cid = locator["chat_id"]
    if cid in cfg["exclude"] or (
        cfg.get("scope", "selected" if cfg["include"] else "all") != "all"
        and cid not in cfg["include"]
    ):
        raise PermissionError
    if (folder / "use-token").exists():
        from . import auth

        auth.use_app_vault()
    client = FeishuConnector(folder)
    with closing(client.connect()) as db:
        if not db.execute(
            """SELECT 1 FROM messages m JOIN chats c ON c.id=m.chat
                WHERE m.id=? AND m.chat=? AND c.active AND NOT m.deleted
                  AND m.sender NOT IN ('','unknown') AND m.updated=coalesce(?,m.updated)""",
            (locator["message_id"], cid, locator.get("revision")),
        ).fetchone():
            raise PermissionError
    app, uid, _ = client.transport.identity()
    if (
        cfg["app"] != app
        or cfg["user"] != uid
        or revision != _binding_revision(home, source)
        or pack not in media.available_packs(source, home)
    ):
        raise PermissionError
    data = client.transport.resource(
        locator["message_id"], locator["file_key"], locator["resource_type"]
    )
    if revision != _binding_revision(home, source) or pack not in media.available_packs(
        source, home
    ):
        raise PermissionError
    return data


def _drive_media(locator, home):
    from urllib.request import Request, build_opener

    from keyring.backends.macOS import Keyring

    from .feishu.transport import NoRedirect
    from .oddot.silent import disable_prompts

    base, token = locator["api_base"], locator["token"]
    if base not in (
        "https://open.feishu.cn/open-apis",
        "https://open.larksuite.com/open-apis",
    ):
        raise PermissionError
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
        raise PermissionError
    disable_prompts()
    account = _hash(str(home.absolute()) + "\0feishu-workspace")
    secret = Keyring().get_password(runtime_env.KEYCHAIN_PREFIX + ".source", account)
    if not secret or "ocr" not in media.available_packs("feishu-workspace", home):
        raise PermissionError
    bearer = re.sub(r"(?i)^bearer\s+", "", secret.strip())
    request = Request(
        f"{base}/drive/v1/medias/{token}/download",
        headers={"Authorization": "Bearer " + bearer},
    )
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        if "json" in response.headers.get("Content-Type", "").lower():
            raise PermissionError
        return response.read(media.LIMIT + 1)


def _load(job, home):
    from . import wechat_media as wm

    loc = json.loads(job["locator_json"])
    _locator(job["source"], loc)
    kind = loc["kind"]
    name = loc.get("file_name", "")
    if kind == "local_file":
        name = Path(loc["path"])
        root = Path(loc.get("root", name.parent))
        if (
            not name.is_absolute()
            or ".." in name.parts
            or not name.is_relative_to(root)
        ):
            raise PermissionError
        raw = wm.regular(name, media.LIMIT, expected=loc)
    elif kind == "wechat_archive_entry":
        from .wechat import Archive

        archive = Archive(wm.regular(loc["archive_path"], 64 * wm.MIB, expected=loc))
        name = loc["member"]
        raw = archive.load(name)
    elif kind == "wechat_snapshot":
        label = wm.LABELS[PACK_KINDS[job["pack"]]]
        raw, name = wm.snapshot_file(label, loc)
    elif kind == "feishu_im":
        raw = _feishu_im(loc, job["source"], home, job["pack"])
    else:
        raw = _drive_media(loc, home)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= media.LIMIT:
        raise PermissionError
    return raw, Path(name).suffix.lower()


def _extract(job, home, packs):
    from .feishu import content

    if job["source"] == "wechat":
        from . import wechat_media as wm
        from .wechat_local import _import_scope, _included

        loc = json.loads(job["locator_json"])
        _locator("wechat", loc)
        peer = loc["peer"]
        expected = ("group:id:" if peer.endswith("@chatroom") else "direct:id:") + peer
        if (
            job["scope_key"] != expected
            or (home / "wechat/paused").exists()
            or not _included(_import_scope(home / "wechat"), peer)
        ):
            raise PermissionError
        if recognized := wm.snapshot_recognition(loc, job["pack"]):
            return recognized
    raw, suffix = _load(job, home)
    kind = PACK_KINDS[job["pack"]]
    if kind == "file" and suffix in content.TEXT_FILES:
        # A binary renamed to a text extension must not be indexed as lossy UTF-8.
        try:
            raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise PermissionError from None
    if job["source"].startswith("wechat"):
        from . import wechat_media as wm
        from .wechat_content import clean

        if kind != "file" and (
            not content.NATIVE.is_file()
            or raw.startswith((b"#!SILK_V3", b"\x02#!SILK_V3"))
        ):
            text = "\n".join(
                wm._decode(
                    wm.LABELS[kind],
                    raw,
                    time.monotonic() + 10,
                    packs=packs & {job["pack"], "ocr"},
                )
            )
        else:
            text = content.extract(raw, kind, suffix, capabilities=packs)
        return clean(text)
    text = content.redact(
        content.extract(raw, kind, suffix, capabilities=packs)
    ).strip()
    if text:
        if job["pack"] not in media.authorized_packs(job["source"], home):
            return ""
        from . import filter_gate

        # Converted text must pass the same configured privacy gateway as base messages.
        provider = media.provider(job["source"])
        rows, _ = filter_gate.apply_filter(
            home,
            provider,
            [{"id": job["source_ref"], "body": text, "rev": _hash(text)}],
            scope=job["source"],
            record_type="media",
        )
        if not rows:
            raise PermissionError
        text = content.redact(rows[0]["body"])
    return text[: content.MAX_TEXT]


def _finish(db, job, state, text="", error=None, *, home=None, binding=None):
    with _write(db):
        if job["pack"] not in media.authorized_packs(job["source"], home):
            state, error = "skipped", None
        elif binding is not None and binding != _binding_revision(home, job["source"]):
            state, error = "denied", "denied"
        now = _now()
        retry = (
            now // 1000 + 30 * 2 ** (job["attempts"] - 1) if state == "pending" else 0
        )
        changed = db.execute(
            """
            UPDATE jobs SET status=?,finished_at=?,retry_at=?,error=?
            WHERE job_id=? AND status='processing' AND started_at=? AND attempts=? AND enqueued_at=?
        """,
            (
                state,
                None if retry else now,
                retry,
                error,
                job["job_id"],
                job["started_at"],
                job["attempts"],
                job["enqueued_at"],
            ),
        ).rowcount
        if not changed:  # Cleared, replaced or reclaimed during extraction.
            return "skipped"
        if state == "done":
            db.execute(
                """
                INSERT OR REPLACE INTO staged_results(source,source_ref,pack,media_kind,message_time_ms,
                    chat_title,sender,mine,direct_key,scope_key,content_hash,extracted_text,created_at)
                SELECT source,source_ref,pack,media_kind,message_time_ms,chat_title,sender,mine,
                    direct_key,scope_key,?,?,? FROM jobs WHERE job_id=?
            """,
                (_hash(text), text, now, job["job_id"]),
            )
            _meta(db, "last_result_at", now)
        elif job["source"] == "feishu-workspace" and state in (
            "denied",
            "failed",
            "skipped",
        ):
            # The replacement cannot be published. Never let an obsolete
            # attachment regain visibility when its parent keeps the same ID.
            _invalidate(db, job["source"], job["source_ref"], job["pack"])
        return state


def drain(data_home=None, *, limit=1, source=None, pack=None):
    from urllib.error import HTTPError

    from .feishu.transport import Problem

    home = Path(data_home) if data_home is not None else media.data_home()
    if source is not None:
        source = media.canonical_source(source)
    items = []
    with closing(connect(home)) as db:
        _recover_skipped(db, source, pack, data_home)
        for _ in range(limit):
            job = _claim(db, source, pack)
            if not job:
                break
            text, error, state = "", None, "skipped"
            binding = None
            try:
                packs = media.available_packs(job["source"], data_home)
                if job["pack"] in packs:
                    binding = _binding_revision(home, job["source"])
                    text = _extract(job, home, packs)
                    if text and job["pack"] in media.available_packs(
                        job["source"], data_home
                    ):
                        state = "done"
                    elif not text:
                        error = "empty"
            except Exception as exc:  # noqa: BLE001 - never persist paths or provider diagnostics
                denied = (
                    isinstance(exc, PermissionError)
                    or isinstance(exc, HTTPError)
                    and exc.code in (401, 403, 404)
                    or isinstance(exc, Problem)
                    and str(exc) in DENIED
                )
                state = (
                    "denied"
                    if denied
                    else ("pending" if job["attempts"] < 3 else "failed")
                )
                error = "denied" if denied else "unavailable"
            state = _finish(db, job, state, text, error, home=home, binding=binding)
            items.append(
                {"job_id": job["job_id"], "pack": job["pack"], "status": state}
            )
        return {"processed": len(items), "jobs": items, "status": _status(db)}


def main(argv=None):
    # The signed interpreter starts with -I -S. Use only the dependencies
    # shipped next to its Connector/modules payload for Keychain and OAuth.
    package = Path(__file__).resolve().parents[1]
    if package.name == "modules" and package.parent.name == "Connector":
        sys.path.append(str(package.parent / "dependencies"))
    parser = argparse.ArgumentParser(prog="oddot_connectors.media_queue")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("status", "drain", "commit-batch", "clear-source", "set-enabled"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--data-home", type=Path)
        if action in ("drain", "set-enabled", "clear-source"):
            cmd.add_argument("--source", required=action != "drain")
        if action == "drain":
            cmd.add_argument("--limit", type=int, default=1)
            cmd.add_argument("--pack", choices=PACK_KINDS)
        if action == "set-enabled":
            cmd.add_argument("--enabled", choices=("true", "false"), required=True)
    args = parser.parse_args(argv)
    try:
        if args.data_home is not None:
            os.environ["ODDOT_DATA_HOME"] = str(args.data_home.expanduser().absolute())
        home = media.data_home()
        if args.command == "status":
            result = status(home)
        elif args.command == "drain":
            result = drain(home, limit=args.limit, source=args.source, pack=args.pack)
        elif args.command == "commit-batch":
            result = commit_batch(home)
        elif args.command == "clear-source":
            result = clear_source(args.source, home)
        else:
            result = media.set_multimodal_enabled(
                args.source, args.enabled == "true", home
            )
            if args.enabled == "true" and queue_path(home).exists():
                with closing(connect(home)) as db:
                    _recover_skipped(
                        db, media.canonical_source(args.source), None, home
                    )
    except (ValueError, sqlite3.Error, OSError):
        print(json.dumps({"error": "media_storage"}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())

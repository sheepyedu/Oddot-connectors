"""Feishu history and incremental reconciliation."""

from __future__ import annotations

import concurrent.futures
import contextlib
import fcntl
import json
import os
import sqlite3
import tempfile
import time
from importlib.util import find_spec
from pathlib import Path

from .. import accounts, filter_gate, media
from .content import Enrichment
from .extra import supplement
from .query import Reader
from .transport import DEFAULT_HOME, OfficialCLI, Problem, Transport

# Legacy detached reader.pyz packages only the text reader and media.py.
# Never fall back to an interpreter or modules outside that isolated payload.
HAS_QUEUE = find_spec("oddot_connectors.media_queue") is not None


def atomic(path, value):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(value, f)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def pages(get, path, **params):
    seen = set()
    while True:
        d = get(path, **params)
        yield from d.get("items") or []
        if not d.get("has_more"):
            return
        t = d.get("page_token")
        if not t or t in seen:
            raise Problem("pagination")
        params["page_token"] = t
        seen.add(t)


def init(db, uid):
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=30000")
    db.executescript("""
    PRAGMA secure_delete=ON;
    CREATE TABLE IF NOT EXISTS account(uid TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY,name TEXT,mode TEXT,external INTEGER,active INTEGER,synced INTEGER DEFAULT 0,members INTEGER DEFAULT 0,error TEXT);
    CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY,name TEXT);
    CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,chat TEXT,ts INTEGER,updated INTEGER,sender TEXT,mine INTEGER,kind TEXT,text TEXT,deleted INTEGER,parent TEXT,thread TEXT);
    CREATE TABLE IF NOT EXISTS media_pending(id TEXT PRIMARY KEY, chat TEXT, rev INTEGER, status TEXT, retry_at INTEGER);
    CREATE TABLE IF NOT EXISTS media_scans(chat TEXT PRIMARY KEY,packs TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS checked(id TEXT PRIMARY KEY,at INTEGER);
    CREATE TABLE IF NOT EXISTS quotes(wrapper TEXT, ref TEXT, ts INTEGER, sender TEXT, kind TEXT, text TEXT, PRIMARY KEY(wrapper,ref));
    CREATE INDEX IF NOT EXISTS by_chat ON messages(chat,ts);
    CREATE INDEX IF NOT EXISTS by_time ON messages(ts);
    """)
    identity = db.execute("SELECT uid FROM account").fetchone()
    if identity and identity[0] != uid:
        raise Problem("account_changed")
    db.execute("INSERT OR IGNORE INTO account VALUES(?)", (uid,))
    db.commit()


def save(db, m, cid, uid):
    if m.get("chat_id") != cid:
        raise Problem("chat_mismatch")
    info = m.get("sender")
    sender = info.get("id") if isinstance(info, dict) else None
    sender = sender.strip() if isinstance(sender, str) else ""
    if not sender and not m.get("deleted"):
        sender = "unknown"
    for mention in m.get("mentions") or []:
        if (
            not m.get("deleted")
            and str(mention.get("id", "")).startswith("ou_")
            and mention.get("name")
        ):
            db.execute(
                "INSERT OR IGNORE INTO people VALUES(?,?)",
                (mention["id"], mention["name"]),
            )
    ts = int(m["create_time"])
    db.execute(
        """INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(id) DO UPDATE SET updated=excluded.updated,kind=excluded.kind,text=excluded.text,
    sender=CASE WHEN excluded.deleted OR excluded.sender='unknown'
                THEN messages.sender ELSE excluded.sender END,
    mine=CASE WHEN excluded.deleted OR excluded.sender='unknown'
              THEN messages.mine ELSE excluded.mine END,
    deleted=excluded.deleted,parent=excluded.parent,thread=excluded.thread
    WHERE messages.deleted=0 AND (excluded.deleted OR excluded.updated>=messages.updated)""",
        (
            m["message_id"],
            cid,
            ts,
            int(m.get("update_time") or ts),
            sender,
            int(sender == uid),
            m["msg_type"],
            m["body"],
            int(bool(m.get("deleted"))),
            m.get("parent_id") or m.get("root_id"),
            m.get("thread_id"),
        ),
    )


class FeishuConnector(Reader):
    """Each application/user pair owns a separate directory."""

    def __init__(self, home=DEFAULT_HOME, transport: Transport | None = None, *, source=None):
        super().__init__(home)
        slot = self.home.parent.name
        self.source = media.canonical_source(source or (slot if accounts.batch_provider(slot) == "feishu" else None) or (
            accounts.active if accounts.provider == "feishu" else "feishu"
        ))
        if transport is None and (self.home/"use-token").exists():
            from ..auth import load
            from .oauth import get_token
            from .transport import UserTokenHTTP
            creds=load("feishu","default")
            transport = UserTokenHTTP(
                creds["app"],
                lambda force_refresh=False: get_token(
                    self.home, force_refresh=force_refresh
                ),
            )
        self.transport = transport or OfficialCLI(self.home)

    def pages(self, path, **params):
        return pages(self.transport.get, path, **params)

    @contextlib.contextmanager
    def locked(self):
        self.check_paths()
        self.home.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(self.home / "sync.lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(fd, "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Problem("sync_busy") from None
            yield

    def discover(self):
        app, uid, name = self.transport.identity()
        chats = [
            {k: c.get(k) for k in ("chat_id", "name", "chat_mode", "external")}
            for c in self.pages(
                "chats", types="group,p2p", sort_type="ByActiveTimeDesc", page_size=100
            )
            if c.get("chat_status") == "normal" and c.get("p2p_target_type") != "bot"
        ]
        return {"app": app, "user": uid, "name": name, "chats": chats}

    def bind(self, *, all_chats=False, include=(), exclude=()):
        with self.locked():
            if bool(include) == bool(all_chats):
                raise Problem("choose_all_or_list")
            info = self.discover()
            ids = {c["chat_id"] for c in info["chats"]}
            if not set(include) <= ids or set(include) & set(exclude):
                raise Problem("invalid_selection")
            old = self.home / "settings.json"
            if old.exists():
                prior = json.loads(old.read_text())
                if any(prior[k] != info[k] for k in ["app", "user"]):
                    raise Problem("wrong_profile")
            cfg = {
                "app": info["app"],
                "user": info["user"],
                "include": list(include),
                "exclude": list(exclude),
                "scope": "all" if all_chats else "selected",
            }
            # Hide deselected history immediately, even before the next successful pull.
            if self.db.exists():
                with contextlib.closing(sqlite3.connect(self.db)) as db:
                    init(db, info["user"])
                    # Rebinding is an explicit grant change. Recheck refused
                    # attachments only after the new scope has been verified.
                    db.execute("UPDATE media_pending SET status='retry',retry_at=0 WHERE status='denied'")
                    db.execute("DELETE FROM media_scans")
                    db.execute("UPDATE chats SET active=0")
                    db.commit()
            atomic(old, cfg)
            selected = (ids if all_chats else set(include)) - set(exclude)
            if HAS_QUEUE and self.db.exists():
                from .. import media_queue
                media_queue.reconcile(self.source, (), retain=lambda ref, pack, scope: scope in selected)
            return {
                "connected": True,
                "scope": cfg["scope"],
                "selected": len(selected),
            }

    def sync(self, full=False):
        with self.locked():
            if (self.home / "paused").exists():
                return {"paused": True}
            try:
                result = self._sync(full)
            except Exception as exc:
                code = str(exc) if isinstance(exc, (Problem, filter_gate.FilterUnavailableError)) else type(exc).__name__
                atomic(
                    self.home / "status.json",
                    {"time": int(time.time()), "errors": [code]},
                )
                raise
            atomic(self.home / "status.json", dict(time=int(time.time()), **result))
            filter_gate.after_sync("feishu", records=result["total"])
            return result

    def _sync(self, full):
        settings = self.home / "settings.json"
        if not settings.exists():
            raise Problem("not_bound")
        cfg = json.loads(settings.read_text())
        # Compatibility with the first deployment, where [] meant all chats.
        if "scope" not in cfg:
            cfg["scope"] = "selected" if cfg["include"] else "all"
        if cfg["scope"] not in ("all", "selected") or (
            cfg["scope"] == "selected" and not cfg["include"]
        ):
            raise Problem("invalid_scope")
        app, uid, name = self.transport.identity()
        if not uid or uid != cfg["user"] or app != cfg["app"]:
            raise Problem("wrong_profile")
        self.enrichment = Enrichment(self.transport, source=self.source, home=self.home)
        if not HAS_QUEUE:
            self.enrichment.capabilities = set()
        end = int(time.time())
        self.db.touch(mode=0o600, exist_ok=True)
        with contextlib.closing(sqlite3.connect(self.db, timeout=30)) as db:
            init(db, uid)
            chats = {
                c["chat_id"]: c
                for c in self.pages(
                    "chats",
                    types="group,p2p",
                    sort_type="ByActiveTimeDesc",
                    page_size=100,
                )
                if c.get("chat_status") == "normal"
                and c.get("p2p_target_type") != "bot"
                and c["chat_id"] not in cfg["exclude"]
                and (cfg["scope"] == "all" or c["chat_id"] in cfg["include"])
            }
            db.execute("UPDATE chats SET active=0")
            for cid, c in chats.items():
                db.execute(
                    """INSERT INTO chats(id,name,mode,external,active) VALUES(?,?,?,?,1)
                  ON CONFLICT(id) DO UPDATE SET name=excluded.name,mode=excluded.mode,external=excluded.external,active=1""",
                    (
                        cid,
                        c.get("name") or cid,
                        c["chat_mode"],
                        int(c.get("external", False)),
                    ),
                )
                if c.get("p2p_target_id") and c.get("name"):
                    db.execute(
                        "INSERT OR REPLACE INTO people VALUES(?,?)",
                        (c["p2p_target_id"], c["name"]),
                    )
            db.execute("INSERT OR REPLACE INTO people VALUES(?,?)", (uid, name))
            # Only successful queue publication completes a scan. This covers
            # old text-only profiles, added packs, rebinds and interrupted syncs.
            capabilities = self.enrichment.capabilities
            packs = ",".join(sorted(capabilities))
            # Explicit renewal (OAuth or CLI) publishes a fresh success marker.
            # Token rotation does not. Retry refused jobs only on a verified
            # renewal, selection change, requested full scan or new coverage.
            if capabilities:
                try:
                    grant = (self.home / "oauth-success.json").lstat()
                    packs += f":{grant.st_ino}:{grant.st_mtime_ns}"
                except FileNotFoundError:
                    pass
            backfill = {cid for (cid,) in db.execute("""
                SELECT c.id FROM chats c LEFT JOIN media_scans s ON s.chat=c.id
                WHERE c.active AND coalesce(s.packs,'')<>? AND EXISTS (
                    SELECT 1 FROM messages m WHERE m.chat=c.id AND NOT m.deleted
                    AND m.kind IN ('audio','image','media','video','file','post'))
            """, (packs,))} if capabilities else set()
            # Migrate due legacy retries through the authorized message API.
            db.execute("""DELETE FROM media_pending WHERE NOT EXISTS (
                SELECT 1 FROM messages m JOIN chats c ON m.chat=c.id WHERE m.id=media_pending.id
                AND m.updated=media_pending.rev AND c.active AND NOT m.deleted)""")
            if self.enrichment.capabilities:
                due = db.execute("""SELECT id,chat FROM media_pending
                    WHERE retry_at<=? AND status IN ('deferred','retry')
                    ORDER BY retry_at,id LIMIT 12""", (end,)).fetchall()
                for mid, cid in due:
                    try:
                        items = self.transport.get("messages/" + mid).get("items") or []
                        if items and items[0].get("message_id")==mid and items[0].get("chat_id")==cid:
                            self.save_batch(db,[items[0]],cid,uid)
                        else:
                            db.execute("UPDATE media_pending SET retry_at=? WHERE id=?", (end+3600,mid))
                    except Problem as error:
                        if str(error) in ("http_403","http_404","permission_denied"):
                            db.execute("UPDATE media_pending SET status='denied' WHERE id=?", (mid,))
                        else:
                            db.execute("UPDATE media_pending SET retry_at=? WHERE id=?", (end+3600,mid))
            db.commit()
            db.execute(
                "CREATE TABLE IF NOT EXISTS audits(id TEXT PRIMARY KEY,at INTEGER)"
            )
            # Re-check one older history per day, in addition to the rolling overlap.
            due = (
                db.execute("SELECT coalesce(max(at),0) FROM audits").fetchone()[0]
                < end - 86400
            )
            audit_id = None
            if due and not full:
                row = db.execute(
                    "SELECT c.id FROM chats c LEFT JOIN audits a ON a.id=c.id WHERE c.active ORDER BY coalesce(a.at,0),c.id LIMIT 1"
                ).fetchone()
                if row:
                    audit_id = row[0]
            before = db.execute("SELECT count(*) FROM messages").fetchone()[0]
            gated = filter_gate.enabled(filter_gate.root_for(self.home), "feishu")

            def needs_history(chat):
                return full or chat["chat_id"] == audit_id or chat["chat_id"] in backfill

            if gated:
                # One publication transaction across chat pages, replies and forwards.
                db.execute("BEGIN IMMEDIATE")
                result = [self.pull(c, uid, end, needs_history(c), db)
                          for c in chats.values()]
            else:
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                    result = list(
                        pool.map(
                            lambda c: self.pull(c, uid, end, needs_history(c)),
                            chats.values(),
                        )
                    )
            failed = {cid for cid, (_, issues) in zip(chats, result) if issues}
            extra = supplement(
                db, uid, end, full, self.transport.get, self.pages, self.save_batch,
                self.enrichment.render, Problem, self.home, gated, backfill, failed,
            )
            for cid, (_, errs) in zip(chats, result):
                if (full or cid == audit_id) and not errs:
                    db.execute("INSERT OR REPLACE INTO audits VALUES(?,?)", (cid, end))
            db.commit()
            errors = extra + [e for _, es in result for e in es]
            if HAS_QUEUE:
                # A failed page in one chat must not lose media from other
                # chats whose text cursor has already been committed.
                self.enrichment.publish(db, failed=failed, retry=set(chats) if full else backfill)
                if capabilities and media.available_packs(self.source) == capabilities:
                    db.executemany("INSERT OR REPLACE INTO media_scans VALUES(?,?)",
                                   ((cid, packs) for cid in chats if cid not in failed))
                    db.commit()
            total = db.execute("SELECT count(*) FROM messages").fetchone()[0]
            return {
                "chats": len(chats),
                "seen": sum(n for n, _ in result),
                "new": total - before,
                "errors": errors,
                "total": total,
            }

    def save_batch(self, db, rows, cid, uid):
        if any(m.get("chat_id") != cid for m in rows):
            raise Problem("chat_mismatch")
        # Never send resource identifiers to a filter. Schedule only after its decision.
        originals = {m["message_id"]: m for m in rows}
        rows = [dict(m, body=self.enrichment.render(m, db)) for m in rows]
        kept, dropped = filter_gate.apply_filter(
            filter_gate.root_for(self.home), "feishu", rows, scope=uid, record_type="message",
            record_id=lambda m: m["message_id"],
            revision=lambda m: m.get("update_time") or m["create_time"],
        )
        if dropped:
            # A withdrawn parent is no longer discovered by the thread poll.
            # Purge the now-unreachable cached replies and their forwarded quotes.
            db.execute("CREATE TEMP TABLE IF NOT EXISTS revoked(id TEXT PRIMARY KEY)")
            db.execute("DELETE FROM revoked")
            db.executemany("INSERT INTO revoked VALUES(?)", ((key,) for key in dropped))
            dropped = {key for (key,) in db.execute("""
                WITH RECURSIVE removed(id) AS (
                    SELECT id FROM revoked UNION
                    SELECT m.id FROM messages m JOIN removed r ON m.parent=r.id
                ) SELECT id FROM removed
            """)}
            db.executemany("DELETE FROM messages WHERE id=?", ((key,) for key in dropped))
            db.executemany("DELETE FROM quotes WHERE wrapper=? OR ref=?",
                           ((key, key) for key in dropped))
            db.executemany("DELETE FROM media_pending WHERE id=?", ((key,) for key in dropped))
            db.executemany("DELETE FROM checked WHERE id=?", ((key,) for key in dropped))
        # Invalidate within the text transaction, before its cursor can move.
        # A crash before queue publication then forces a replay of this chat.
        if any(m["msg_type"] in ("audio", "image", "media", "video", "file", "post") for m in kept):
            db.execute("DELETE FROM media_scans WHERE chat=?", (cid,))
        for m in kept:
            save(db, m, cid, uid)
            if (self.enrichment.capabilities and not m.get("deleted")
                    and m["msg_type"] in ("audio", "image", "media", "video", "file", "post")):
                self.enrichment.collect(originals[m["message_id"]], db, uid)

    def pull(self, c, uid, end, full, shared=None):
        cid = c["chat_id"]
        connection = (contextlib.nullcontext(shared) if shared is not None else
                      contextlib.closing(sqlite3.connect(self.db, timeout=30)))
        with connection as db:
            if shared is None:
                db.execute("PRAGMA busy_timeout=30000")
            last, members = db.execute(
                "SELECT synced,members FROM chats WHERE id=?", (cid,)
            ).fetchone()
            issues = []
            count = 0
            if c["chat_mode"] == "group" and end - members >= 86400:
                try:
                    people = [
                        (m["member_id"], m["name"])
                        for m in self.pages(
                            "chats/" + cid + "/members",
                            page_size=100,
                            member_id_type="open_id",
                        )
                        if m.get("name")
                    ]
                    db.executemany("INSERT OR REPLACE INTO people VALUES(?,?)", people)
                    db.execute("UPDATE chats SET members=? WHERE id=?", (end, cid))
                    if shared is None:
                        db.commit()
                except Problem as exc:
                    issues.append("members:" + str(exc))
            kw = {
                "container_id_type": "chat",
                "container_id": cid,
                "page_size": 50,
                "sort_type": "ByCreateTimeDesc",
                "end_time": str(end),
            }
            if last and not full:
                kw["start_time"] = str(max(0, last - 7200))
            try:
                for batch in filter_gate.chunks(self.pages("messages", **kw), 50):
                    self.save_batch(db, batch, cid, uid)
                    count += len(batch)
                    if shared is None:
                        db.commit()
                db.execute("UPDATE chats SET synced=? WHERE id=?", (end, cid))
            except Problem as exc:
                issues.append("messages:" + str(exc))
            db.execute("UPDATE chats SET error=? WHERE id=?", (",".join(issues), cid))
            if shared is None:
                db.commit()
            return count, issues

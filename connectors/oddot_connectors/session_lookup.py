"""Local Home history. No model calls, arbitrary file arguments or imported messages."""

import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import filter_gate, runtime_env
from .codex import reader
from .local_agents import sources
from .oddot.timing import preference

PROVIDERS = ("codex", *sources.PROVIDERS)
PAGE = 5
MAX_SCAN = 128
MAX_TEXT = 4000
ERRORS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    RuntimeError,
    sqlite3.Error,
    OverflowError,
    AttributeError,
    IndexError,
)


def folder(root, source):
    return root / ("codex" if source == "codex" else "local_agents")


def access(root, source):
    if source not in PROVIDERS:
        return None
    rule = preference(root, source)
    base = folder(root, source)
    grant = rule.get("sessionAccess")
    if (
        not isinstance(grant, str)
        or not grant
        or not rule.get("enabled", True)
        or source == "orca"
        and rule.get("orcaLink") is not True
        or base.is_symlink()
        or (base / "paused").exists()
        or not sources.exists(base / "refs.sqlite3", root)
    ):
        return None
    # Approval of a locator is never approval of its transcript.
    if filter_gate.enabled(root, source) or (
        source != "codex" and filter_gate.enabled(root, "local_agents")
    ):
        return None
    return grant


def entries(root, source, uid=None, offset=0, limit=MAX_SCAN + 1, *, ids_only=False):
    with sources.ro(folder(root, source) / "refs.sqlite3") as db:
        db.row_factory = sqlite3.Row
        db.create_function("internal_project", 1, reader.internal_project)
        if source == "codex":
            sql = """SELECT id,cwd project,updated,history,rollout FROM threads
                     WHERE host='local' AND subagent=0 AND NOT internal_project(cwd)"""
            params = []
        else:
            sql = """SELECT r.*,(SELECT id FROM links WHERE label='orca' AND alias=r.id AND kind=r.origin LIMIT 1) native
                     FROM refs r WHERE kind=? AND parent IS NULL AND origin!='orca-only' AND NOT internal_project(project)"""
            params = [source]
        if uid:
            sql += " AND id=?"
            params.append(uid)
        sql += " ORDER BY updated DESC,id LIMIT ? OFFSET ?"
        if ids_only:
            sql = "SELECT id FROM (" + sql + ")"
        return [dict(r) for r in db.execute(sql, (*params, limit, offset))]


def locations(home, source, r):
    """A ref is a candidate only. Resolve below the provider's own root."""
    uid = r["id"]
    if not sources.ID.fullmatch(uid):
        raise ValueError("bad_id")
    if source == "codex":
        base = home / ".codex"
        history = Path(r["history"]) if r["history"] else None
        log = Path(r["rollout"]) if r["rollout"] else None
        if history and (
            history.parent != base
            or not re.fullmatch(r"thread_history_\d+\.sqlite", history.name)
        ):
            raise ValueError("invalid_history")
        if log:
            match = reader.ROLLOUT.fullmatch(log.name)
            if (
                not match
                or match[1] != uid
                or not any(
                    log.is_relative_to(base / n)
                    for n in ("sessions", "archived_sessions")
                )
            ):
                raise ValueError("invalid_log")
        # A rotated rollout may be gone while the authorized projection remains.
        if log and history and not log.exists() and not log.is_symlink():
            log = None
        paths = [p for p in (history, log) if p]
    elif source == "claude":
        log = Path(r["path"] or "")
        if not sources.is_claude_log(log, home) or log.name != uid + ".jsonl":
            raise ValueError("invalid_claude")
        paths = [log]
    elif source == "antigravity":
        origin = r["origin"]
        path = Path(r["lookup"] or "")
        if origin not in ("antigravity", "antigravity-cli") or not (
            sources.is_ag_transcript(path, home, origin, uid)
            or path == home / ".gemini" / origin / "conversation_summaries.db"
        ):
            raise ValueError("invalid_antigravity")
        paths = [path]
    elif source == "orca":
        paths = [home / "Library/Application Support/orca/agent-session-domain.db"]
    else:
        raise ValueError("source")
    if not paths or any(".." in p.parts or not sources.exists(p, home) for p in paths):
        raise ValueError("unavailable")
    return paths


def revision(paths, row, grant):
    stamps = []
    for p in paths:
        for part in (
            [p, Path(str(p) + "-wal")] if p.suffix in (".sqlite", ".db") else [p]
        ):
            if part.is_symlink():
                raise ValueError("link")
            try:
                stat = part.stat()
            except FileNotFoundError:
                stamps.append(None)
                continue
            if part != p and not stat.st_size:
                stamps.append(None)
                continue
            stamps.append(
                (
                    stat.st_dev,
                    stat.st_ino,
                    stat.st_size,
                    stat.st_mtime_ns,
                    stat.st_ctime_ns,
                )
            )
    return hashlib.sha256(
        json.dumps([grant, row, stamps], sort_keys=True).encode()
    ).hexdigest()[:24]


def messages(source, row, paths, after=-1):
    uid = row["id"]
    if source == "codex":
        history = Path(row["history"]) if row["history"] else None
        log = paths[-1] if paths[-1] != history else None
        with closing(
            reader.native_messages(history, uid, log, after, seek=True)
        ) as stream:
            for pos, stamp, (role, text) in stream:
                yield pos, role, stamp, text
        return
    if source == "claude":
        problems = Counter()
        yield from sources.claude_messages(paths[0], uid, after, problems)
        if problems:
            raise ValueError("partial_log")
    elif source == "antigravity":
        yield from sources.ag_messages(paths[0], uid, after)
    else:
        yield from sources.orca_messages(
            paths[0], uid, row["origin"], row["native"], after
        )


def visible(text):
    if "<appshot " in text or "<system-reminder>" in text or "-----BEGIN " in text:
        return ""
    if text.lstrip().startswith(
        (
            "<environment_context>",
            "<permissions instructions>",
            "# AGENTS.md",
            "<turn_aborted>",
        )
    ):
        return ""
    return reader.clean(text.strip())


def short(text, size):
    return " ".join(text.split()).encode()[:size].decode("utf-8", "ignore").strip()


def preview(stream, deadline):
    # No model and no claim that an assistant report is a verified outcome.
    first = latest = reply = ""
    partial = False
    for i, (_, role, _, raw) in enumerate(stream):
        if i >= 160 or time.monotonic() > deadline:
            partial = True
            break
        text = visible(raw)
        if not text:
            continue
        if role == "user":
            first = first or short(text, 140)
            latest = short(text, 150)
            reply = ""
        elif role == "assistant" and latest:
            reply = short(text, 170)
    return {
        k: v
        for k, v in (
            ("first", first),
            ("user", latest if latest != first else ""),
            ("assistant", reply),
            ("coverage", "partial" if partial and first else ""),
        )
        if v
    }


def refresh(root, home, source):
    """Optional, bounded cache in the private provider folder. Sync succeeds independently."""
    base = folder(root, source)
    if source not in PROVIDERS or base.is_symlink():
        return
    path = base / (source + ".briefs.sqlite3")
    grant = access(root, source)
    if not grant:
        path.unlink(missing_ok=True)
        return
    if path.is_symlink():
        return
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600))
    with closing(sqlite3.connect(path, timeout=0.1)) as db, db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute(
            "CREATE TABLE IF NOT EXISTS briefs(id TEXT PRIMARY KEY, version TEXT, updated INTEGER, summary TEXT) WITHOUT ROWID"
        )
        until = time.monotonic() + 0.35
        for row in entries(root, source, limit=32):
            if time.monotonic() > until:
                break
            try:
                paths = locations(home, source, row)
                rev = revision(paths, row, grant)
                if db.execute(
                    "SELECT 1 FROM briefs WHERE id=? AND version=?", (row["id"], rev)
                ).fetchone():
                    continue

                with closing(messages(source, row, paths)) as stream:
                    brief = preview(stream, until)
                if (
                    brief
                    and rev == revision(paths, row, grant)
                    and grant == access(root, source)
                ):
                    db.execute(
                        "INSERT OR REPLACE INTO briefs VALUES(?,?,?,?)",
                        (
                            row["id"],
                            rev,
                            row["updated"],
                            json.dumps(
                                brief, ensure_ascii=False, separators=(",", ":")
                            ),
                        ),
                    )
            except ERRORS:
                continue
        # Purge withdrawn locators as well as rows outside the rolling window.
        retained = {r["id"] for r in entries(root, source, limit=2500, ids_only=True)}
        removed = [
            r for r in db.execute("SELECT id FROM briefs") if r[0] not in retained
        ]
        db.executemany("DELETE FROM briefs WHERE id=?", removed)
        if grant != access(root, source):
            db.execute("DELETE FROM briefs")


def warm(root, home, source):
    try:
        refresh(root, home, source)
    except ERRORS:
        # Cache is disposable. A missing entry always falls back to source.
        pass


def cached(root, source, uid, rev):
    path = folder(root, source) / (source + ".briefs.sqlite3")
    try:
        if sources.exists(path, root):
            with sources.ro(path) as db:
                row = db.execute(
                    "SELECT summary FROM briefs WHERE id=? AND version=?", (uid, rev)
                ).fetchone()
                if row:
                    return json.loads(row[0])
    except ERRORS:
        pass
    return {}


def inspect_session(paths, source, row, request, ref, brief, at, deadline, room):
    """Read a single page without transferring raw paths or tool events."""
    query = request.get("query", "").casefold()
    project = visible(Path(row["project"] or "").name)[:140]
    direct = "ref" in request
    day = request.get("day")
    label = {"source": source, "project": project, "ref": ref}
    if (
        not direct
        and not day
        and not request.get("exact")
        and (
            not query
            or query in project.casefold()
            or any(query in v.casefold() for v in brief.values())
        )
    ):
        if not brief:
            try:
                with closing(messages(source, row, paths)) as stream:
                    brief = preview(stream, deadline)
            except ERRORS:
                pass
        return [
            {
                **label,
                "updated_ms": row["updated"],
                "preview": brief,
                "match": "locator" if not brief else "preview",
            }
        ], None
    hits = []
    start, skip = at
    chars = 0
    with closing(messages(source, row, paths, start - 1)) as stream:
        for pos, role, stamp, raw in stream:
            if pos < start:
                continue
            if (
                len(hits) >= room
                or chars >= MAX_TEXT
                or (pos > start and time.monotonic() > deadline)
            ):
                return hits, [pos, 0]
            if day and (
                not stamp
                or datetime.fromtimestamp(stamp / 1000).date().isoformat() != day
            ):
                continue
            text = visible(raw)
            if not text:
                continue
            if direct:
                begin = skip if pos == start else 0
            else:
                index = text.casefold().find(query)
                if index < 0:
                    continue
                begin = max(0, index - 100)
            end = min(len(text), begin + (MAX_TEXT - chars if direct else 440))
            hits.append(
                {
                    **label,
                    "match": "original",
                    "role": role,
                    "position": pos,
                    "time_ms": stamp or None,
                    "time_precision": "message" if stamp else "unknown",
                    "excerpt": text[begin:end],
                    "truncated": begin > 0 or end < len(text),
                }
            )
            chars += end - begin
            if direct and end < len(text):
                return hits, [pos, end]
    return hits, None


def lookup(root, home, grants, request, resume=None):
    """The parent keeps continuation state private to the active Home turn."""
    if not isinstance(request, dict) or set(request) - {
        "query",
        "source",
        "ref",
        "around",
        "day",
        "exact",
    }:
        raise ValueError("invalid_arguments")
    query = request.get("query", "")
    if (
        not isinstance(query, str)
        or len(query) > 200
        or type(request.get("exact", False)) is not bool
    ):
        raise ValueError("invalid_arguments")
    if "day" in request:
        datetime.strptime(request["day"], "%Y-%m-%d")
    if "ref" in request:
        if (
            set(request) - {"ref", "around"}
            or type(request.get("around", 0)) is not int
            or not 0 <= request.get("around", 0) < 2**63
        ):
            raise ValueError("invalid_arguments")
        source, uid, wanted = request["ref"].split(":")
        if not sources.ID.fullmatch(uid):
            raise ValueError("invalid_ref")
    else:
        if "around" in request or request.get("exact") and not query:
            raise ValueError("invalid_arguments")
        source, uid = request.get("source"), None
    selected = [source] if source else sorted(grants)
    if not selected or any(
        not grants.get(s) or access(root, s) != grants[s] for s in selected
    ):
        return {"status": "denied", "error": "session_access_required"}

    def stamps():
        return [
            revision([folder(root, s) / "refs.sqlite3"], s, grants[s]) for s in selected
        ]

    signature = stamps()
    if resume and resume["scope"] != signature:
        return {"status": "stale", "error": "sync_changed"}
    offsets = resume["offsets"] if resume else dict.fromkeys(selected, 0)
    now = time.monotonic() + 1.2
    queue = []
    for s in selected:
        start = offsets[s]
        if start is None:
            continue
        rows = entries(root, s, uid, start, 1 if uid else MAX_SCAN + 1)
        if not rows:
            offsets[s] = None
        for i, row in enumerate(rows):
            queue.append((i, s, row, i == len(rows) - 1 and len(rows) <= MAX_SCAN))
    if uid and not queue:
        return {"status": "stale", "error": "session_not_found"}
    hits = []
    checked = 0
    unavailable = resume["unavailable"] if resume else 0
    page = resume.get("page") if resume else None
    if page:
        queue.sort(key=lambda q: q[1] != page[0])
    else:
        queue.sort(key=lambda q: -(q[2]["updated"] or 0))
    for i, s, r, last in queue:
        if (
            len(hits) >= PAGE
            or checked >= MAX_SCAN
            or checked
            and time.monotonic() >= now
        ):
            break
        try:
            paths = locations(home, s, r)
            rev = revision(paths, r, grants[s])
            ref = f"{s}:{r['id']}:{rev}"
            if uid and rev != wanted or page and page[1] != ref:
                return {"status": "stale", "error": "session_changed"}
            at = page[2] if page else [request.get("around", 0), 0]
            brief = cached(root, s, r["id"], rev) if not uid else {}
            result, more = inspect_session(
                paths, s, r, request, ref, brief, at, now, PAGE - len(hits)
            )
            if rev != revision(locations(home, s, r), r, grants[s]):
                return {"status": "stale", "error": "session_changed"}
            page = None
            hits.extend(result)
            if more:
                page = [s, ref, more]
                break
        except ERRORS:
            if uid or page:
                return {"status": "unavailable", "error": "session_unavailable"}
            unavailable += 1
        offsets[s] = None if last else offsets[s] + 1
        checked += 1
    if signature != stamps() or any(access(root, s) != grants[s] for s in selected):
        return {"status": "stale", "error": "access_changed"}
    partial = any(offset is not None for offset in offsets.values())
    result = {
        "status": "partial" if partial or unavailable else "ok",
        "items": hits,
        "checked": checked,
        "unavailable": unavailable,
    }
    if partial:
        result["_next"] = {
            "scope": signature,
            "offsets": offsets,
            "page": page,
            "unavailable": unavailable,
        }
    return result


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read(16385))
        result = lookup(
            runtime_env.data_home(),
            Path.home(),
            payload["grants"],
            payload["request"],
            payload.get("resume"),
        )
    except ERRORS:
        result = {"status": "unavailable", "error": "invalid_request_or_source"}
    print(json.dumps(result, ensure_ascii=False))
    return 0

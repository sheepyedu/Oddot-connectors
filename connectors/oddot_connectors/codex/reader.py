"""Read-only source adapter. Also sent via stdin to Python on the selected SSH host."""

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

UUID = re.compile(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")
ROLLOUT = re.compile(r"rollout-.*-(" + UUID.pattern + r")\.jsonl(?:\.zst)?$")


def _ms(value):
    if not value:
        return 0
    if isinstance(value, str) and not value.isdigit():
        try:
            return int(datetime.fromisoformat(value).timestamp() * 1000)
        except ValueError:
            return 0
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 0
    return n if n >= 10**11 else n * 1000


@contextmanager
def _rollout_lines(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        if path.suffix != ".zst":
            yield f
            return
        try:
            from compression import zstd
        except ImportError:
            if not shutil.which("zstd"):
                raise RuntimeError("zstd_unavailable") from None
            with subprocess.Popen(
                ["zstd", "-dcq"],
                stdin=f,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    yield proc.stdout
                finally:
                    proc.stdout.close()
                if proc.wait():
                    raise RuntimeError("invalid_zstd")
        else:
            with zstd.open(f, "rb") as stream:
                yield stream


def _rollout_records(path, start=None):
    # MCP uses a seekable JSONL position. Keep ordinal cursors for the existing
    # CLI and for compressed logs which do not support random access.
    with _rollout_lines(path) as stream:
        if start:
            stream.seek(start - 1)
            if stream.read(1) != b"\n":
                raise ValueError("invalid_position")
        pos = start or 0
        while line := stream.readline(8 * 1024 * 1024 + 1):
            if len(line) > 8 * 1024 * 1024:
                raise ValueError("oversize_rollout")
            offset, pos = pos, pos + len(line)
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                if not line.endswith(b"\n"):
                    break
                raise ValueError("invalid_rollout") from None
            if isinstance(row, dict) and isinstance(row.get("payload"), dict):
                yield offset, row


def _rollout_meta(path):
    try:
        with closing(_rollout_records(path)) as events:
            _, first = next(events, (0, {}))
        return first["payload"] if first.get("type") == "session_meta" else {}
    except (OSError, ValueError, RuntimeError):
        return {}


def _find_rollouts(native):
    paths = {}
    for name in ("sessions", "archived_sessions"):
        folder = native / name
        if folder.is_symlink() or not folder.is_dir():
            continue
        for p in folder.rglob("rollout-*.jsonl*"):
            m = ROLLOUT.fullmatch(p.name)
            if (
                m
                and not p.is_symlink()
                and p.is_file()
                and (
                    m[1] not in paths
                    or paths[m[1]].stat().st_mtime_ns < p.stat().st_mtime_ns
                )
            ):
                paths[m[1]] = p
    return paths


def _visible(item):
    if (
        item.get("hidden")
        or item.get("thought")
        or item.get("isThought")
        or item.get("phase") not in (None, "final_answer")
    ):
        return None
    kind = item.get("type")
    if kind == "message":
        role = item.get("role")
        content = item.get("content")
    elif kind in ("userMessage", "user_message"):
        role = "user"
        content = item.get("content", item.get("message"))
    elif kind in ("agentMessage", "agent_message"):
        role = "assistant"
        content = item.get("text", item.get("message"))
    else:
        return None
    if role not in ("user", "assistant") or item.get("hidden"):
        return None
    if isinstance(content, list):
        content = "\n".join(
            b["text"]
            for b in content
            if isinstance(b, dict)
            and not (b.get("hidden") or b.get("thought") or b.get("isThought"))
            and b.get("type") in ("text", "input_text", "output_text")
            and isinstance(b.get("text"), str)
        )
    if isinstance(content, str) and content.strip() and "\x00" not in content:
        if role == "user" and content.lstrip().startswith(
            ("# Applications mentioned by the user:", "# Files mentioned by the user:")
        ):
            _, sep, question = content.partition("\n## My request:\n")
            if sep:
                content = question.strip()
        if not content or "<appshot " in content or "<system-reminder>" in content:
            return None
        if role == "user" and content.lstrip().startswith(
            (
                "<environment_context>",
                "<permissions instructions>",
                "# AGENTS.md instructions for ",
                "<turn_aborted>",
            )
        ):
            return None
        return role, clean(content)
    return None


def internal_project(path):
    # Mirror DreamInputs.isInternalProject for both application profiles.
    return bool(
        re.search(
            r"/(?:Library/Application Support|AppData/(?:Local|Roaming))/(?:Oddot(?:-DeepSeek)?|Jarvis)(?:/|$)|/(?:Oddot(?:-DS)?|Jarvis)-(?:Claude-)?(?:QA|Home|Memory|Test|Assistant|Dream|Peer)-",
            str(path or "").replace(chr(92), "/"),
            re.IGNORECASE,
        )
    )


def _log_messages(path, start=None):
    # Adjacent response/event records can represent one turn with different
    # formatting. Prefer the canonical record, never suppress a whole role.
    pending = None
    for n, (offset, row) in enumerate(_rollout_records(path, start)):
        kind = row.get("type")
        if kind not in ("response_item", "event_msg"):
            continue
        pair = _visible(row["payload"])
        if not pair:
            continue
        stamp = _ms(row.get("timestamp"))
        current = (n if start is None else offset, stamp, pair)
        if pending:
            other, old = pending
            if (
                other != kind
                and old[2][0] == pair[0]
                and (old[2] == pair or stamp and stamp == old[1])
            ):
                yield current if kind == "response_item" else old
                pending = None
                continue
            yield old
        pending = (kind, current)
    if pending:
        yield pending[1]


def native_messages(history, uid, rollout, after=-1, *, seek=False):
    """Use the projection for this thread only. An empty projection may lag its log."""
    if history:
        with connect(history) as db:
            db.execute("BEGIN")
            where = "FROM thread_items WHERE thread_id=? AND item_type IN ('userMessage','agentMessage')"
            if db.execute("SELECT 1 " + where + " LIMIT 1", (uid,)).fetchone():
                sql = (
                    "SELECT rollout_ordinal,item_type,created_at_ms,item_json " + where
                )
                for pos, kind, stamp, raw in db.execute(
                    sql + " AND rollout_ordinal>? ORDER BY rollout_ordinal",
                    (uid, after),
                ):
                    item = json.loads(raw)
                    if not isinstance(item, dict) or item.get("type", kind) != kind:
                        continue
                    item["type"] = kind
                    pair = _visible(item)
                    if pair:
                        yield pos, stamp, pair
                return
    if rollout:
        start = after + 1 if seek and rollout.suffix == ".jsonl" else None
        for pos, stamp, pair in _log_messages(rollout, start):
            if pos > after:
                yield pos, stamp, pair
        return
    if not history:
        raise RuntimeError("history_unavailable")


def connect(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=4)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("PRAGMA trusted_schema=OFF")
    return closing(db)


def versioned(folder, prefix):
    files = [
        p
        for p in folder.glob(prefix + "_*.sqlite")
        if p.stem[len(prefix) + 1 :].isdigit() and p.is_file()
    ]
    return max(files, key=lambda f: int(f.stem.rsplit("_", 1)[1]), default=None)


def sources(home):
    native = home / ".codex"
    orca = home / (
        "Library/Application Support/orca" if sys.platform == "darwin" else ".orca"
    )
    return native, orca, orca / "agent-session-domain.db"


def mappings(db):
    # Only relationships for the Codex provider and the current chat epoch.
    return db.execute("""
        SELECT r.session_id, r.adopted_native_id,
               json_extract(r.record_json,'$.createdAt'),json_extract(r.record_json,'$.updatedAt'),
               EXISTS(SELECT 1 FROM journal_items i WHERE i.session_id=s.session_id
               AND i.epoch=s.epoch AND i.kind='message' AND i.message_role IN ('user','assistant')
               AND i.hidden=0 AND i.root=1 AND i.subagent_row=0)
        FROM agent_session_records r LEFT JOIN journal_chat_state s ON s.session_id=r.session_id
        WHERE json_extract(r.record_json,'$.provider')='codex'
        """)


def scan(home, *, include_orca=True):
    native, orca, journal = sources(home)
    state = versioned(native, "state")
    history = versioned(native, "thread_history")
    paths = _find_rollouts(native)
    if not state and not paths and not (include_orca and journal.is_file()):
        raise RuntimeError("no_source")
    available = set()
    if history:
        with connect(history) as db:
            available = {
                r[0]
                for r in db.execute(
                    "SELECT thread_id FROM thread_history_projection_state"
                )
            }
    rows = {}
    if state:
        with connect(state) as db:
            for uid, cwd, created, updated, archived, source, declared in db.execute(
                "SELECT id,cwd,created_at,updated_at,archived,source,rollout_path FROM threads"
            ):
                if not UUID.fullmatch(uid):
                    raise ValueError("unknown_thread_id")
                p = paths.get(uid)
                rows[uid] = {
                    "id": uid,
                    "cwd": cwd,
                    "created": created * 1000,
                    "updated": updated * 1000,
                    "archived": int(bool(archived)),
                    "subagent": int("subagent" in source.lower()),
                    "rollout": str(p) if p else None,
                    "bytes": p.stat().st_size if p else 0,
                    "history": str(history) if uid in available else None,
                    "resolved": int(bool(p) and str(p) != declared),
                }
    for uid, p in paths.items():
        if uid in rows:
            continue
        meta = _rollout_meta(p)
        st = p.stat()
        mtime_ms = st.st_mtime_ns // 1_000_000
        created = _ms(meta.get("createdAt") or meta.get("timestamp")) or mtime_ms
        updated = max(_ms(meta.get("updatedAt")), mtime_ms)
        archived = int("archived_sessions" in p.relative_to(native).parts)
        rows[uid] = {
            "id": uid,
            "cwd": meta.get("cwd"),
            "created": created,
            "updated": updated,
            "archived": archived,
            "subagent": int("subagent" in str(meta.get("source") or "").lower()),
            "rollout": str(p),
            "bytes": st.st_size,
            "history": str(history) if uid in available else None,
            "resolved": 0,
        }
    links = []
    empty = 0
    if include_orca and journal.is_file():
        with connect(journal) as db:
            for sid, uid, created, updated, visible in mappings(db):
                if not visible:
                    empty += 1
                    continue
                if not UUID.fullmatch(sid) or (uid and not UUID.fullmatch(uid)):
                    raise ValueError("unknown_journal_id")
                key = uid or "orca:" + sid
                if key not in rows:
                    rows[key] = {
                        "id": key,
                        "cwd": None,
                        "created": created,
                        "updated": updated,
                        "archived": 0,
                        "subagent": 0,
                        "rollout": None,
                        "bytes": 0,
                        "history": str(history) if uid in available else None,
                        "resolved": 0,
                    }
                links.append({"session": sid, "id": key, "journal": str(journal)})
    # Never read the attachment index, which may itself contain large text excerpts.
    files = []
    codex_sessions = {l["session"] for l in links}
    for root, provider in [
        (native / "attachments", "codex"),
        (orca / "agent-session-attachments", "orca"),
    ]:
        if provider == "orca" and not include_orca:
            continue
        if root.is_symlink():
            continue
        for path in root.glob("*/*"):
            if provider == "orca" and path.parent.name not in codex_sessions:
                continue
            if (
                not path.parent.is_symlink()
                and not path.is_symlink()
                and path.is_file()
                and UUID.fullmatch(path.parent.name)
            ):
                files.append(
                    {
                        "path": str(path),
                        "provider": provider,
                        "bytes": path.stat().st_size,
                    }
                )
    return {
        "threads": list(rows.values()),
        "links": links,
        "files": files,
        "empty_orca": empty,
        "has_state": bool(state),
        "has_orca": include_orca and journal.is_file(),
        "orca_skipped": not include_orca,
        "has_history": bool(history),
    }


def clean(text):
    # Conservative suppression of typical secret assignments. Not a DLP guarantee.
    return re.sub(
        r"(?i)(?:bearer\s+|(?:password|api[_-]?key|token|secret)\s*[:=]\s*[\"']?)[^\s\"']+|(?:sk-|ghp_|github_pat_)[\w-]{12,}",
        "[redacted]",
        text,
    )


def page(home, request):
    uid = request["id"]
    via = request["via"]
    after, limit, chars = (request[k] for k in ("after", "limit", "chars"))
    skip = request.get("skip", 0)
    if not (
        0 <= skip
        and (skip == 0 or limit == 1)
        and UUID.fullmatch(uid)
        and via in ("orca", "codex")
        and -1 <= after < 2**63
        and 1 <= limit <= 50
        and 1 <= chars <= 4000
    ):
        raise ValueError("invalid_page")
    native, _, journal = sources(home)
    if via == "orca":
        path = journal
        sql = """SELECT i.ordinal,i.message_role,NULL,i.payload_json FROM journal_items i
            JOIN journal_chat_state s USING(session_id,epoch)
            JOIN agent_session_records r ON r.session_id=i.session_id
            WHERE i.session_id=? AND json_extract(r.record_json,'$.provider')='codex'
              AND i.hidden=0 AND i.root=1 AND i.subagent_row=0 AND i.kind='message'
              AND i.message_role IN ('user','assistant') AND i.ordinal>?
            ORDER BY i.ordinal LIMIT ?"""
    else:
        path = versioned(native, "thread_history")
        registry = versioned(native, "state")
        known = False
        if path and registry:
            with connect(registry) as state:
                known = bool(
                    state.execute("SELECT 1 FROM threads WHERE id=?", (uid,)).fetchone()
                )
        if known:
            with connect(path) as db:
                known = bool(
                    db.execute(
                        "SELECT 1 FROM thread_items WHERE thread_id=? AND item_type IN ('userMessage','agentMessage') LIMIT 1",
                        (uid,),
                    ).fetchone()
                )
        rollout = None if known else _find_rollouts(native).get(uid)
        if not known and not rollout:
            raise RuntimeError("history_unavailable" if not path else "missing_thread")
        output = []
        with closing(
            native_messages(path if known else None, uid, rollout, after)
        ) as stream:
            for pos, stamp, (role, text) in stream:
                if len(output) == limit:
                    return {"messages": output, "next": output[-1]["position"]}
                output.append(
                    {
                        "position": pos,
                        "role": role,
                        "at_ms": stamp,
                        "text": text[skip : skip + chars],
                        "truncated": len(text) > skip + chars,
                        "next_char": skip + chars if len(text) > skip + chars else None,
                    }
                )
        return {"messages": output, "next": None}
    output = []
    with connect(path) as db:
        db.execute("BEGIN")
        mapping = db.execute(
            "select adopted_native_id from agent_session_records where session_id=?",
            (uid,),
        ).fetchone()
        if not mapping or (mapping[0] or "orca:" + uid) != request["native"]:
            raise RuntimeError("stale_mapping")
        for pos, role, stamp, raw in db.execute(sql, (uid, after, limit + 1)):
            if len(output) == limit:
                return {"messages": output, "next": output[-1]["position"]}
            item = json.loads(raw)
            body = item["body"]
            if body.get("role") != role:
                raise ValueError("unexpected_role")
            blocks = body.get("blocks", [])
            stamp = item.get("observedAt")
            text = clean(
                "\n".join(
                    b["text"]
                    for b in blocks
                    if isinstance(b, dict)
                    and b.get("type") == "text"
                    and isinstance(b.get("text"), str)
                )
            )
            output.append(
                {
                    "position": pos,
                    "role": role,
                    "at_ms": stamp,
                    "text": text[skip : skip + chars],
                    "truncated": len(text) > skip + chars,
                    "next_char": skip + chars if len(text) > skip + chars else None,
                }
            )
    return {"messages": output, "next": None}


def run(request, include_orca=False):
    if request is None:
        return scan(Path.home(), include_orca=include_orca)
    if not include_orca and request.get("via") == "orca":
        raise ValueError("orca_disconnected")
    return page(Path.home(), request)

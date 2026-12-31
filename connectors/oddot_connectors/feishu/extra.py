"""Supplement chat history with thread replies and explicitly attributed forwarded quotes."""


from contextlib import nullcontext

from .. import filter_gate


def supplement(db, uid, end, full, get, pages, save_batch, body, Problem, home, gated,
               backfill=(), failed=None):
    db.execute("""DELETE FROM quotes WHERE NOT EXISTS (
        SELECT 1 FROM messages m WHERE m.id=quotes.wrapper AND m.deleted=0 AND m.kind='merge_forward'
    ) OR EXISTS (SELECT 1 FROM messages m WHERE m.id=quotes.ref AND m.deleted=1)""")
    errors = []
    # Parent and reply rows can share a thread. Poll only once per thread.
    threads = db.execute("""SELECT m.thread,m.chat,max(m.ts),coalesce(c.at,0) FROM messages m
        JOIN chats h ON h.id=m.chat LEFT JOIN checked c ON c.id=m.thread
        WHERE h.active AND m.thread IS NOT NULL AND m.thread!='' AND NOT m.deleted GROUP BY m.thread,m.chat""").fetchall()
    for thread, cid, ts, at in threads:
        if not full and cid not in backfill and end - at < (1100 if ts > 1000 * (end - 86400) else 86400):
            continue
        try:
            replies = pages(
                "messages", container_id_type="thread", container_id=thread, page_size=50,
            )
            for batch in filter_gate.chunks(replies, 50):
                save_batch(db, batch, cid, uid)
            db.execute("INSERT OR REPLACE INTO checked VALUES(?,?)", (thread, end))
            if not gated:
                db.commit()
        except Problem as e:
            if failed is not None:
                failed.add(cid)
            errors.append("thread:" + str(e))
    wrappers = db.execute(
        """SELECT m.id,m.chat FROM messages m JOIN chats h ON m.chat=h.id
        LEFT JOIN checked c ON c.id=m.id WHERE h.active AND NOT m.deleted AND m.kind='merge_forward'
        AND (c.at IS NULL OR ? OR m.updated>c.at*1000)""",
        (full,),
    ).fetchall()
    for mid, chat in wrappers:
        try:
            items = get("messages/" + mid)["items"]
            if not items or items[0]["message_id"] != mid or items[0].get("chat_id") not in (None, chat):
                raise Problem("forward_mismatch")
            if items[0].get("deleted"):
                db.execute("UPDATE messages SET deleted=1,text='' WHERE id=?", (mid,))
                db.execute("DELETE FROM quotes WHERE wrapper=?", (mid,))
                continue
            parents = {mid}
            rows = []
            for m in items[1:]:
                if m.get("deleted") or m.get("upper_message_id") not in parents:
                    continue
                if db.execute("SELECT 1 FROM messages WHERE id=? AND deleted", (m["message_id"],)).fetchone():
                    continue
                if m["msg_type"] == "merge_forward":
                    parents.add(m["message_id"])
                rows.append((mid, m["message_id"], int(m["create_time"]),
                             (m.get("sender") or {}).get("id", ""), m["msg_type"], body(m)))
            kept, _ = filter_gate.filter_tuples(
                home, "feishu", rows, "wrapper ref ts sender kind text",
                scope=(uid, mid), record_type="quote", key=1, rev=2,
            )
            with nullcontext() if gated else db:
                db.execute("DELETE FROM quotes WHERE wrapper=?", (mid,))
                db.executemany("INSERT OR REPLACE INTO quotes VALUES(?,?,?,?,?,?)", kept)
                db.execute("INSERT OR REPLACE INTO checked VALUES(?,?)", (mid, end))
        except Problem as e:
            if failed is not None:
                failed.add(chat)
            errors.append("quote:" + str(e))
    return errors

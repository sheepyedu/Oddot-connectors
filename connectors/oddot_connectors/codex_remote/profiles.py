"""Desktop Remote Servers is the authority for opted-in subscriptions.

The CLI can also own servers. Their SSH options and roots are never implicitly
replaced. The desktop file is replaced atomically by RemoteHostStore.
"""

import json
import uuid

TABLES = ("messages", "files", "threads", "cursors", "runs")
SCHEMA = """
CREATE TABLE IF NOT EXISTS desktop_hosts(server_id TEXT PRIMARY KEY, account TEXT);
CREATE TABLE IF NOT EXISTS inactive_roots(
 server_id TEXT, codex_dir TEXT, bucket TEXT UNIQUE, resolved_dir TEXT,
 identity TEXT, last_ok TEXT, PRIMARY KEY(server_id,codex_dir));
"""


def read(home):
    path = home.parent / "remote" / "hosts-v1.json"
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("unsafe_settings")
    try:
        hosts = json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}
    if not isinstance(hosts, list):
        raise TypeError("invalid_settings")
    result = {}
    for host in hosts:
        sid = host["id"]
        if str(uuid.UUID(sid)) != sid.lower() or sid in result:
            raise ValueError("invalid_settings")
        # A disabled host must not be contacted even if SQLite still says enabled.
        if (
            host.get("sshEnabled") is not True
            or host.get("syncRemoteCodex") is not True
        ):
            result[sid] = None
            continue
        alias = host.get("sshAlias") or ""
        port = host.get("port", 22)
        result[sid] = {
            "server_id": sid,
            "label": host["label"],
            "ssh_host": alias or host["hostname"],
            "ssh_port": None if alias or port == 22 else port,
            "ssh_user": None if alias else host.get("username") or None,
            "identity_file": None if alias else host.get("identityFile") or None,
            "proxy_jump": None if alias else host.get("proxyJump") or None,
            "codex_dir": host["codexDataDir"],
        }
    return result


def matches(home, server):
    """Also check saved settings for offline reads before the next sync tick."""
    sid = server["server_id"]
    settings = read(home)
    if sid not in settings:
        return not server["managed"]
    config = settings[sid]
    return bool(config) and all(
        server[key] == value for key, value in config.items() if key != "label"
    )


def switch_root(db, old, directory):
    """Park the prior root without losing its local history. Only active rows
    have a matching server and can participate in search, filtering or Dreaming.
    Moving the identifiers and rotating the generation is one SQLite transaction.
    """
    sid = old["server_id"]
    if old["resolved_dir"] or old["last_ok"]:
        bucket = "@inactive/" + uuid.uuid4().hex
        db.execute(
            """INSERT INTO inactive_roots
               SELECT server_id,codex_dir,?,resolved_dir,identity,last_ok
               FROM servers JOIN bindings USING(server_id) WHERE server_id=?""",
            (bucket, sid),
        )
        for table in TABLES:
            db.execute(
                f"UPDATE {table} SET server_id=? WHERE server_id=?", (bucket, sid)
            )
    saved = db.execute(
        "SELECT * FROM inactive_roots WHERE server_id=? AND codex_dir=?",
        (sid, directory),
    ).fetchone()
    if saved:
        for table in TABLES:
            db.execute(
                f"UPDATE {table} SET server_id=? WHERE server_id=?",
                (sid, saved["bucket"]),
            )
        db.execute("DELETE FROM inactive_roots WHERE bucket=?", (saved["bucket"],))
    # The restored rows are available to incremental sync, but invisible to
    # readers (including Dreaming) until this root and account are verified.
    # runs.at keeps the original successful sync time across failed attempts.
    db.execute(
        """UPDATE servers SET codex_dir=?,resolved_dir=?,last_ok=NULL,last_error=NULL
           WHERE server_id=?""",
        (directory, saved and saved["resolved_dir"], sid),
    )
    db.execute(
        "UPDATE bindings SET epoch=?,identity=? WHERE server_id=?",
        (uuid.uuid4().hex, saved and saved["identity"], sid),
    )


def forget(db, sid, *, remove=False):
    for table in TABLES:
        db.execute(
            f"""DELETE FROM {table} WHERE server_id=? OR server_id IN
                (SELECT bucket FROM inactive_roots WHERE server_id=?)""",
            (sid, sid),
        )
    db.execute("DELETE FROM inactive_roots WHERE server_id=?", (sid,))
    if remove:
        db.execute("DELETE FROM desktop_hosts WHERE server_id=?", (sid,))
    else:
        # Reset the binding, but never convert a desktop subscription into a
        # CLI subscription that can outlive removal of its saved SSH settings.
        db.execute("UPDATE desktop_hosts SET account=NULL WHERE server_id=?", (sid,))

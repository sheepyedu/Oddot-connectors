"""Phase 2 battle-hardening regression suite for Oddot's 21 core built-in connectors.

Strictly offline, synthetic fixtures only. No real user profiles, Keychain, or network access.
"""

from __future__ import annotations

import base64
import contextlib
import errno
import io
import json
import shutil
import socketserver
import sqlite3
import ssl
import struct
import subprocess
import time
import zipfile
from contextlib import closing
from datetime import UTC, datetime
from email.message import EmailMessage
from threading import Thread
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError, URLError

import pytest
import trustme
from openpyxl import Workbook

from oddot_connectors import catalog, codex, core, mac, mail, wecom, zoom
from oddot_connectors.browser import BrowserConnector
from oddot_connectors.browser import Problem as BrowserProblem
from oddot_connectors.codex import reader as codex_reader
from oddot_connectors.core import Item, Store
from oddot_connectors.feishu import FeishuConnector, OfficialCLI, Problem as FeishuProblem
from oddot_connectors.feishu import UserTokenHTTP as FeishuHTTP
from oddot_connectors.github import GitHubConnector
from oddot_connectors.github import Problem as GitHubProblem
from oddot_connectors.github import UserTokenHTTP as GitHubHTTP
from oddot_connectors.github import api as gh_api
from oddot_connectors.github import service as gh_service
from oddot_connectors.gmail import Gmail
from oddot_connectors.local_agents import LocalAgents, sources as la_sources
from oddot_connectors.messages import MessagesConnector
from oddot_connectors.messages import engine as msg_engine
from oddot_connectors.notion import Notion
from oddot_connectors.tencent_meeting import Local as TMLocal
from oddot_connectors.tencent_meeting import Problem as TMProblem
from oddot_connectors.tencent_meeting.report import Reports as TMReports
from oddot_connectors.wechat import inspect_file as wechat_inspect
from oddot_connectors.whatsapp import Problem as WAProblem
from oddot_connectors.whatsapp import WhatsAppConnector
from oddot_connectors.x import XConnector
from oddot_connectors.zoom import Local as ZoomLocal
from oddot_connectors.zoom import Zoom, oauth as zoom_oauth
from oddot_connectors.zoom import __main__ as zoom_cli


# ---------------------------------------------------------------------------
# 1. Zoom hardening
# ---------------------------------------------------------------------------


def test_zoom_usage_iso_string_and_numeric_timestamps(tmp_path, monkeypatch):
    root = tmp_path / "Zoom"
    root.mkdir()
    db = Store(tmp_path / "store")
    t0 = 1766138400  # 2025-12-19T10:00:00+00:00
    monkeypatch.setattr(zoom, "bounds", lambda kind: (t0, t0 + 3600))

    class UsageProvider:
        def identity(self):
            return "test-usage"

        def items(self, limit, previous):
            yield Item(
                "iso-z",
                core.utc(t0 + 60),
                "us.zoom.xos",
                "",
                meta={
                    "bundle_id": "us.zoom.xos",
                    "start": datetime.fromtimestamp(t0 + 60, UTC)
                    .isoformat()
                    .replace("+00:00", "Z"),
                    "end": datetime.fromtimestamp(t0 + 180, UTC).isoformat(),
                    "seconds": 120,
                },
            )
            yield Item(
                "legacy-num",
                core.utc(t0 + 300),
                "us.zoom.xos",
                "",
                meta={
                    "bundle_id": "us.zoom.xos",
                    "start": t0 + 300,
                    "end": float(t0 + 420),
                    "seconds": 120,
                },
            )

    db.sync(
        "usage:default",
        UsageProvider(),
        full=True,
        options={"start": mac.local(t0), "end": mac.local(t0 + 3600), "exclude": []},
    )
    items = list(ZoomLocal(root, usage=True, store=db).items(50, {}))
    assert len(items) == 2
    assert {i.id for i in items} == {"usage-iso-z", "usage-legacy-num"}
    assert all(i.meta["seconds"] == 120.0 for i in items)
    with pytest.raises(ValueError):
        zoom._ts_val("2026-12-19T10:00:00")
    with pytest.raises(TypeError):
        zoom._ts_val(None)


def test_zoom_oauth_relaxed_scopes_and_eaddrinuse(monkeypatch):
    class ExtraReadResponse:
        status_code = 200

        def json(self):
            return {
                "scope": f"{zoom_oauth.MEETINGS} user:read:user meeting:read:meeting openid",
                "access_token": "tok",
                "refresh_token": "ref",
                "expires_in": 3600,
            }

    monkeypatch.setattr(zoom_oauth.requests, "post", lambda *a, **kw: ExtraReadResponse())
    creds = zoom_oauth.exchange("cid", {})
    assert "meeting:read:meeting" in creds["scopes"] and "openid" in creds["scopes"]

    class WriteResponse:
        status_code = 200

        def json(self):
            return {
                "scope": f"{zoom_oauth.MEETINGS} user:read:user meeting:write:meeting",
                "access_token": "tok",
                "refresh_token": "ref",
                "expires_in": 3600,
            }

    monkeypatch.setattr(zoom_oauth.requests, "post", lambda *a, **kw: WriteResponse())
    with pytest.raises(RuntimeError, match="zoom_scope_mismatch"):
        zoom_oauth.exchange("cid", {})

    def busy_server(*a, **kw):
        raise OSError(errno.EADDRINUSE, "Address already in use")

    monkeypatch.setattr(zoom_oauth, "HTTPServer", busy_server)
    with pytest.raises(RuntimeError, match="^zoom_oauth_busy$"):
        zoom_oauth.login("default", "cid")


def test_zoom_cloud_http_401_retries_once_with_force_refresh(tmp_path, monkeypatch):
    db = Store(tmp_path / "store")
    calls = []

    def get_creds(profile, *, force_refresh=False):
        calls.append(force_refresh)
        return {
            "access": "fresh-tok" if force_refresh else "stale-tok",
            "refresh": "refresh-tok",
            "scopes": [zoom_oauth.MEETINGS, "user:read:user"],
        }

    monkeypatch.setattr(zoom_oauth, "get_credentials", get_creds)

    def fake_request(self, path, params=None):
        if self.session.headers["Authorization"] == "Bearer stale-tok":
            raise RuntimeError("http_401")
        if path == "/users/me":
            return {"id": "u1", "email": "u1@example.test"}
        return {"meetings": []}

    monkeypatch.setattr(Zoom, "request", fake_request)
    res = zoom_cli.run(zoom_cli.parser().parse_args(["sync", "--days", "7"]), db=db)
    assert res["records"] == 0
    assert calls == [False, True]

    # Without a refresh token, do not retry
    calls.clear()
    monkeypatch.setattr(
        zoom_oauth,
        "get_credentials",
        lambda p, *, force_refresh=False: (
            calls.append(force_refresh)
            or {"access": "stale-tok", "refresh": "", "scopes": [zoom_oauth.MEETINGS]}
        ),
    )
    with pytest.raises(RuntimeError, match="^http_401$"):
        zoom_cli.run(zoom_cli.parser().parse_args(["probe", "--days", "7"]), db=db)
    assert calls == [False]


def test_zoom_local_includes_saved_closed_caption_txt(tmp_path):
    root = tmp_path / "Zoom"
    meeting = root / "2026-12-19 Weekly"
    meeting.mkdir(parents=True)
    (meeting / "meeting_saved_closed_caption.txt").write_text(
        "Alice: discussed roadmap password: secret123 https://zoom.us/j/1234567890",
        encoding="utf-8",
    )
    items = list(ZoomLocal(root).items(20, {}))
    assert len(items) == 1
    assert items[0].meta["kind"] == "captions"
    assert "discussed roadmap" in items[0].body
    assert "secret123" not in items[0].body
    assert "1234567890" not in items[0].body


# ---------------------------------------------------------------------------
# 2. Mail & Gmail hardening
# ---------------------------------------------------------------------------


def test_mail_maxline_large_inbox_and_netease_id(monkeypatch):
    assert mail.imaplib._MAXLINE >= 16 * 1024 * 1024

    server = MagicMock()
    server.capabilities = ("IMAP4REV1", "ID")
    order = []

    def login_fn(u, p):
        order.append("LOGIN")
        return ("OK", [])

    def xatom_fn(name, arg):
        order.append(("XATOM", name, arg))
        return ("OK", [])

    def select_fn(folder, readonly=True):
        order.append("SELECT")
        return ("OK", [b"12000"])

    server.login.side_effect = login_fn
    server.xatom.side_effect = xatom_fn
    server.select.side_effect = select_fn
    server.response.return_value = ("UIDVALIDITY", [b"42"])
    server.uid.return_value = ("OK", [b""])

    factory = MagicMock()
    factory.return_value.__enter__.return_value = server
    monkeypatch.setattr("oddot_connectors.mail._VerifiedIMAP", factory)

    client = mail.Imap("imap.163.com", "alice@163.com", "authcode")
    assert list(client.items(10, {})) == []
    assert order[0] == "LOGIN"
    assert order[1][0] == "XATOM" and order[1][1] == "ID" and '"Oddot"' in order[1][2]
    assert order[2] == "SELECT"
    # 12000 - max(10*4, 200) + 1 == 11801
    server.uid.assert_called_once_with("SEARCH", None, "11801:*")

    # Even if xatom raises AttributeError / IMAP4.error, sync continues cleanly
    server.xatom.side_effect = mail.imaplib.IMAP4.error("NO unsupported")
    server.uid.reset_mock()
    server.uid.side_effect = [RuntimeError("imap_failed"), ("OK", [b""])]
    assert list(client.items(10, {})) == []
    assert server.uid.call_count == 2
    assert server.uid.call_args_list[1].args == ("SEARCH", None, "ALL")


def test_mail_loopback_tls_imap_requires_rfc2971_id():
    ca = trustme.CA()
    srv_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca.issue_cert("127.0.0.1").configure_cert(srv_ctx)
    cli_ctx = ssl.create_default_context()
    ca.configure_trust(cli_ctx)

    msg = EmailMessage()
    msg["From"] = "bob@163.com"
    msg["Subject"] = "NetEase Test"
    msg.set_content("hello 163")
    raw_mail = msg.as_bytes()
    seen_id = []

    class NetEaseHandler(socketserver.StreamRequestHandler):
        def setup(self):
            self.request.settimeout(5)
            self.request = srv_ctx.wrap_socket(self.request, server_side=True)
            super().setup()

        def handle(self):
            self.wfile.write(b"* OK 163 test\r\n")
            for line in self.rfile:
                tag, cmd = line.rstrip().split(b" ", 1)
                if cmd == b"CAPABILITY":
                    self.wfile.write(b"* CAPABILITY IMAP4rev1 ID\r\n")
                elif cmd.startswith(b"LOGIN "):
                    pass
                elif cmd.startswith(b"ID "):
                    seen_id.append(cmd)
                    self.wfile.write(b'* ID ("name" "163")\r\n')
                elif cmd.startswith(b"EXAMINE "):
                    if not seen_id:
                        self.wfile.write(tag + b" NO Unsafe Login\r\n")
                        continue
                    self.wfile.write(b"* 1 EXISTS\r\n* OK [UIDVALIDITY 7] ok\r\n")
                elif cmd == b"UID SEARCH ALL":
                    self.wfile.write(b"* SEARCH 5\r\n")
                elif cmd == b"UID FETCH 5 (UID BODY.PEEK[])":
                    self.wfile.write(
                        b"* 1 FETCH (UID 5 BODY[] {%d}\r\n" % len(raw_mail)
                        + raw_mail
                        + b")\r\n"
                    )
                elif cmd == b"LOGOUT":
                    self.wfile.write(b"* BYE\r\n")
                    return
                self.wfile.write(tag + b" OK done\r\n")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), NetEaseHandler) as srv:
        t = Thread(target=srv.serve_forever, args=(0.05,), daemon=True)
        t.start()
        try:
            imap = mail.Imap(
                "127.0.0.1",
                "alice",
                "pw",
                port=srv.server_address[1],
                context=cli_ctx,
            )
            (item,) = imap.items(5, {})
            assert item.title == "NetEase Test" and item.body == "hello 163"
            assert seen_id and b"Oddot" in seen_id[0]
        finally:
            srv.shutdown()
            t.join()


def test_mail_chinese_gb18030_charset_and_malformed_headers():
    # GB18030 body with broken declared charset & GB18030-only character 镕
    body_text = "项目评审：朱镕基与中文编码测试"
    raw = (
        b"From: =?x-bad-charset?B?5byg5LiJ?= <sender@example.cn>\r\n"
        b"Subject: =?gb2312?B?INVALID@@@BASE64?=\r\n"
        b'Content-Type: text/plain; charset="x-unknown-gb"\r\n'
        b"Content-Transfer-Encoding: base64\r\n\r\n"
        + base64.b64encode(body_text.encode("gb18030"))
    )
    item = mail.parse(raw, "u1")
    assert item.body == body_text

    # gb2312 declared charset containing GB18030-only char (strict gb2312 fails -> gb18030 succeeds)
    raw2 = (
        b"From: sender@example.cn\r\n"
        b"Subject: GB18030 fallback\r\n"
        b'Content-Type: text/plain; charset="gb2312"\r\n'
        b"Content-Transfer-Encoding: base64\r\n\r\n"
        + base64.b64encode("测试镕字".encode("gb18030"))
    )
    assert mail.parse(raw2, "u2").body == "测试镕字"


def test_mail_eml_case_insensitive_and_broken_symlink(tmp_path):
    raw = b"From: a@example.com\r\nSubject: Hi\r\n\r\nbody"
    (tmp_path / "ONE.EML").write_bytes(raw)
    (tmp_path / "two.eml").write_bytes(raw + b"2")
    (tmp_path / "broken.eml").symlink_to(tmp_path / "does-not-exist.eml")
    items = list(mail.Eml(tmp_path).items(10, {}))
    assert len(items) == 2

    # Valid symlink pointing to a real file must still be rejected
    (tmp_path / "linked.eml").symlink_to(tmp_path / "two.eml")
    with pytest.raises(ValueError):
        list(mail.Eml(tmp_path).items(10, {}))


def test_gmail_skips_individual_http_404():
    g = Gmail("tok")
    raw_msg = base64.urlsafe_b64encode(
        b"From: a@example.com\r\nSubject: Ok\r\n\r\nhello"
    ).decode()

    def req(path, params=None):
        if path == "/profile":
            return {"emailAddress": "me@example.com"}
        if path == "/messages":
            return {"messages": [{"id": "m1"}, {"id": "gone"}, {"id": "m2"}]}
        if path == "/messages/gone":
            raise RuntimeError("http_404")
        return {
            "raw": raw_msg,
            "threadId": "t-" + path.rsplit("/", 1)[1],
            "internalDate": "1700000000000",
            "labelIds": [],
        }

    g.request = req
    g.identity()
    items = list(g.items(2, {}))
    assert [i.id for i in items] == ["m1", "m2"]


# ---------------------------------------------------------------------------
# 3. Feishu hardening
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("trigger", ["http_401", 99991663, 99991668, 99991677])
def test_feishu_user_token_http_force_refresh_once(trigger, monkeypatch):
    monkeypatch.setattr("oddot_connectors.feishu.transport.time.sleep", lambda _: None)
    tokens = []

    def provider(force_refresh=False):
        tok = "fresh" if force_refresh else "stale"
        tokens.append((force_refresh, tok))
        return tok

    http = FeishuHTTP("cli_demo", provider)

    def opener(req, timeout):
        auth_hdr = req.get_header("Authorization")
        if auth_hdr == "Bearer stale":
            if trigger == "http_401":
                raise HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b""))
            return io.BytesIO(json.dumps({"code": trigger, "msg": "expired"}).encode())
        return io.BytesIO(
            json.dumps({"code": 0, "data": {"open_id": "ou_1", "name": "Me"}}).encode()
        )

    http._open = opener
    assert http.identity() == ("cli_demo", "ou_1", "Me")
    assert tokens == [(False, "stale"), (True, "fresh")]


def test_feishu_user_token_http_transient_retry_and_cap(monkeypatch):
    sleeps = []
    monkeypatch.setattr("oddot_connectors.feishu.transport.time.sleep", sleeps.append)
    http = FeishuHTTP("cli_demo", lambda force_refresh=False: "good-tok")
    attempts = [0]

    def opener(req, timeout):
        attempts[0] += 1
        if attempts[0] == 1:
            raise HTTPError(
                req.full_url,
                429,
                "Too Many Requests",
                {"Retry-After": "99"},
                io.BytesIO(b"not-json"),
            )
        if attempts[0] == 2:
            raise URLError("temporary dns glitch")
        return io.BytesIO(
            json.dumps({"code": 0, "data": {"open_id": "ou_1", "name": "Me"}}).encode()
        )

    http._open = opener
    assert http.identity() == ("cli_demo", "ou_1", "Me")
    assert attempts[0] == 3
    assert sleeps[0] == 3.0  # Retry-After capped at 3s
    assert len(sleeps) == 2


@pytest.mark.parametrize("code", ["99991672", "99991663", "99991668"])
def test_feishu_official_cli_no_retry_on_permanent_codes(tmp_path, monkeypatch, code):
    monkeypatch.setattr("oddot_connectors.feishu.transport.time.sleep", lambda _: None)
    calls = []

    def fake_run(*a, **kw):
        calls.append(a)
        return subprocess.CompletedProcess(
            a[0], 1, stdout=json.dumps({"ok": False, "error": {"code": code}}).encode()
        )

    monkeypatch.setattr("oddot_connectors.feishu.transport.subprocess.run", fake_run)
    cli = OfficialCLI(tmp_path)
    with pytest.raises(FeishuProblem):
        cli.call("whoami")
    assert len(calls) == 1


def test_feishu_sync_enables_wal_and_handles_concurrent_chats(tmp_path):
    class MultiChat:
        def identity(self):
            return "cli_demo", "ou_self", "Me"

        def get(self, path, **params):
            if path == "chats":
                return {
                    "items": [
                        {
                            "chat_id": f"oc_{i}",
                            "chat_mode": "p2p",
                            "name": f"Chat {i}",
                            "chat_status": "normal",
                            "p2p_target_type": "user",
                        }
                        for i in range(6)
                    ]
                }
            cid = params["container_id"]
            return {
                "items": [
                    {
                        "message_id": f"om_{cid}_{j}",
                        "chat_id": cid,
                        "sender": {"id": "ou_self"},
                        "msg_type": "text",
                        "body": {"content": '{"text":"hi"}'},
                        "create_time": str(1720000000000 + j),
                    }
                    for j in range(5)
                ]
            }

    c = FeishuConnector(tmp_path, MultiChat())
    c.bind(all_chats=True)
    res = c.sync()
    assert not res["errors"] and res["total"] == 30
    with closing(sqlite3.connect(c.db)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


# ---------------------------------------------------------------------------
# 4. Browser hardening
# ---------------------------------------------------------------------------


def _make_chrome_db(path, title="Paper", wal=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        if wal:
            db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE urls(id INTEGER PRIMARY KEY,url,title,hidden DEFAULT 0);
        CREATE TABLE visits(id INTEGER PRIMARY KEY,url,visit_time INTEGER,visit_duration,originator_cache_guid,transition);
        """)
        db.execute(
            "INSERT INTO urls VALUES(1,'https://arxiv.org/abs/2401.12345',?,0)",
            (title,),
        )
        db.execute(
            "INSERT INTO visits VALUES(1,1,?,0,'',0x20000000)",
            ((1735689600 + 11644473600) * 10**6,),
        )


def _make_safari_db(path, title="Docs", wal=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        if wal:
            db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE history_items(id INTEGER PRIMARY KEY,url);
        CREATE TABLE history_visits(id INTEGER PRIMARY KEY,history_item,visit_time REAL,title,load_successful,http_non_get,synthesized,redirect_destination);
        INSERT INTO history_items VALUES(1,'https://docs.example.org/guide');
        """)
        db.execute(
            "INSERT INTO history_visits VALUES(1,1,?,?,1,0,0,NULL)",
            (1735689600 - 978307200, title),
        )


def test_browser_live_wal_temp_copy_chromium_and_safari(tmp_path):
    lib = tmp_path / "Library"
    cp = lib / "Application Support/Google/Chrome/Default/History"
    sp = lib / "Safari/History.db"
    _make_chrome_db(cp, title="Initial Chrome", wal=True)
    _make_safari_db(sp, title="Initial Safari", wal=True)
    c = BrowserConnector(tmp_path / "cache", lib)

    # Simulate live Chrome holding EXCLUSIVE lock with uncheckpointed WAL commit + uncommitted write
    c_lock = sqlite3.connect(cp)
    c_lock.execute("PRAGMA wal_autocheckpoint=0")
    c_lock.execute("PRAGMA locking_mode=EXCLUSIVE")
    c_lock.execute("UPDATE urls SET title='Live WAL Chrome' WHERE id=1")
    c_lock.commit()
    c_lock.execute("BEGIN EXCLUSIVE")
    c_lock.execute("UPDATE urls SET title='Uncommitted Chrome' WHERE id=1")

    # Simulate live Safari holding EXCLUSIVE lock on WAL DB
    s_lock = sqlite3.connect(sp)
    s_lock.execute("PRAGMA wal_autocheckpoint=0")
    s_lock.execute("PRAGMA locking_mode=EXCLUSIVE")
    s_lock.execute("UPDATE history_visits SET title='Live WAL Safari' WHERE id=1")
    s_lock.commit()
    s_lock.execute("BEGIN EXCLUSIVE")
    s_lock.execute("UPDATE history_visits SET title='Uncommitted Safari' WHERE id=1")

    try:
        assert c.probe("chrome:Default")["mode"] == "temp_copy"
        assert c.probe("safari:Default")["mode"] == "temp_copy"
        c.bind(["chrome:Default", "safari:Default"])
        res = c.sync()
        assert not res["errors"]
        titles = {r["title"] for r in c.search()}
        assert titles == {"Live WAL Chrome", "Live WAL Safari"}
    finally:
        c_lock.rollback()
        c_lock.close()
        s_lock.rollback()
        s_lock.close()


def test_browser_discovers_arc_comet_dia_vivaldi(tmp_path):
    lib = tmp_path / "Library"
    _make_chrome_db(lib / "Application Support/Google/Chrome/Default/History", "Chrome")
    _make_chrome_db(lib / "Application Support/Arc/User Data/Default/History", "Arc")
    _make_chrome_db(lib / "Application Support/Comet/Default/History", "Comet")
    _make_chrome_db(lib / "Application Support/Dia/User Data/Profile 1/History", "Dia")
    _make_chrome_db(lib / "Application Support/Vivaldi/Default/History", "Vivaldi")
    c = BrowserConnector(tmp_path / "cache", lib)
    found = set(c.discover())
    assert found == {
        "chrome:Default",
        "arc:Default",
        "comet:Default",
        "dia:Profile 1",
        "vivaldi:Default",
    }
    assert {"arc", "comet", "dia", "vivaldi"} <= set(catalog.BROWSER["browsers"])
    c.bind(sorted(found))
    assert not c.sync()["errors"]
    assert len(c.search()) == 5


# ---------------------------------------------------------------------------
# 5. Messages & WhatsApp hardening
# ---------------------------------------------------------------------------


def _make_sonoma_chat_db(path, wal=False):
    with closing(sqlite3.connect(path)) as db, db:
        if wal:
            db.execute("PRAGMA journal_mode=WAL")
        # Deliberately omit schedule_state (macOS Sonoma 14 schema)
        db.executescript("""
        CREATE TABLE message(guid,text,date,is_from_me,service,handle_id,attributedBody,
            date_retracted DEFAULT 0,is_spam DEFAULT 0,is_sent DEFAULT 1,is_finished DEFAULT 1,
            is_system_message DEFAULT 0);
        CREATE TABLE handle(id);
        CREATE TABLE chat(guid,display_name,chat_identifier,is_blackholed DEFAULT 0,style DEFAULT 45);
        CREATE TABLE chat_message_join(message_id,chat_id);
        CREATE TABLE chat_recoverable_message_join(message_id);
        INSERT INTO handle VALUES('+15550100999');
        INSERT INTO chat(guid,display_name,chat_identifier) VALUES('c1','SonomaChat','c1');
        INSERT INTO message(guid,text,date,is_from_me,service,handle_id)
            VALUES('g1','hello sonoma',800000000000000000,0,'iMessage',1);
        INSERT INTO chat_message_join VALUES(1,1);
        """)


def test_messages_sonoma_14_and_wal_temp_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(msg_engine, "READONLY_TIMEOUT", 0.05)
    p = tmp_path / "chat.db"
    _make_sonoma_chat_db(p, wal=True)
    c = MessagesConnector(tmp_path / "cache", p)

    # Hold exclusive lock on WAL DB
    lock = sqlite3.connect(p)
    lock.execute("PRAGMA wal_autocheckpoint=0")
    lock.execute("PRAGMA locking_mode=EXCLUSIVE")
    lock.execute(
        "INSERT INTO message(guid,text,date,is_from_me,service,handle_id) "
        "VALUES('g2','from wal',800000001000000000,1,'iMessage',1)"
    )
    lock.execute("INSERT INTO chat_message_join VALUES(2,1)")
    lock.commit()
    lock.execute("BEGIN EXCLUSIVE")
    try:
        assert c.probe()["services"] == {"iMessage": 2}
        c.bind(all_chats=True)
        res = c.sync()
        assert res["changed_or_new"] == 2
        bodies = {r["body"] for r in c.search()}
        assert bodies == {"hello sonoma", "from wal"}
    finally:
        lock.rollback()
        lock.close()


def test_whatsapp_wal_temp_copy_and_busy_mapping(tmp_path, monkeypatch):
    monkeypatch.setattr(msg_engine, "READONLY_TIMEOUT", 0.05)
    c = WhatsAppConnector(tmp_path / "cache", tmp_path / "ChatStorage.sqlite")
    with closing(sqlite3.connect(c.source)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE Z_METADATA(Z_UUID);
        INSERT INTO Z_METADATA VALUES('wa-store');
        CREATE TABLE ZWACHATSESSION(Z_PK INTEGER PRIMARY KEY,ZCONTACTJID,ZPARTNERNAME,ZHIDDEN,ZREMOVED,ZARCHIVED);
        INSERT INTO ZWACHATSESSION VALUES(1,'11@lid','Alex',0,0,0);
        CREATE TABLE ZWAGROUPMEMBER(Z_PK,ZCHATSESSION,ZMEMBERJID,ZCONTACTNAME);
        CREATE TABLE ZWAMESSAGE(ZCHATSESSION,ZISFROMME,ZTEXT,ZSTANZAID,ZMESSAGEDATE DEFAULT 819369023.095,
         ZMESSAGETYPE DEFAULT 0,ZGROUPEVENTTYPE DEFAULT 0,ZMESSAGEERRORSTATUS DEFAULT 0,ZGROUPMEMBER,ZFROMJID,ZPUSHNAME);
        INSERT INTO ZWAMESSAGE(ZCHATSESSION,ZISFROMME,ZTEXT,ZSTANZAID) VALUES(1,0,'hi wa','s1');
        """)

    lock = sqlite3.connect(c.source)
    lock.execute("PRAGMA wal_autocheckpoint=0")
    lock.execute("PRAGMA locking_mode=EXCLUSIVE")
    lock.execute(
        "INSERT INTO ZWAMESSAGE(ZCHATSESSION,ZISFROMME,ZTEXT,ZSTANZAID) VALUES(1,1,'wal wa','s2')"
    )
    lock.commit()
    lock.execute("BEGIN EXCLUSIVE")
    try:
        assert c.probe()["visible_chats"] == 1
        c.bind(True)
        assert c.sync()["available"] == 2
    finally:
        lock.rollback()
        lock.close()

    # Persistent SQLITE_BUSY surfaces clean Problem("whatsapp_busy"), never raw OperationalError
    busy_err = sqlite3.OperationalError("database is locked")
    busy_err.sqlite_errorcode = sqlite3.SQLITE_BUSY
    monkeypatch.setattr(
        "oddot_connectors.whatsapp.readonly",
        lambda *a, **kw: (_ for _ in ()).throw(busy_err),
    )
    with pytest.raises(WAProblem, match="^whatsapp_busy$"):
        c.probe()


# ---------------------------------------------------------------------------
# 6. Notion hardening
# ---------------------------------------------------------------------------


def test_notion_null_guards_v2_param_and_per_page_skip(monkeypatch):
    monkeypatch.setattr("oddot_connectors.notion.time.sleep", lambda _: None)
    n = Notion("tok")
    seen_params = []

    def fake_req(path, **kwargs):
        if path == "/search":
            return {
                "results": [
                    {
                        "id": "p-null",
                        "url": None,
                        "parent": None,
                        "created_time": None,
                        "last_edited_time": "2026-12-19T00:00:00Z",
                        "last_edited_by": None,
                        "properties": None,
                    },
                    {
                        "id": "p-403",
                        "url": "https://notion.so/403",
                        "parent": {},
                        "created_time": "t",
                        "last_edited_time": "2026-12-19T00:00:01Z",
                        "properties": {},
                    },
                    {
                        "id": "p-404",
                        "url": "https://notion.so/404",
                        "parent": {},
                        "created_time": "t",
                        "last_edited_time": "2026-12-19T00:00:02Z",
                        "properties": {},
                    },
                    {
                        "id": "p-ok",
                        "url": "https://notion.so/ok",
                        "parent": {},
                        "created_time": "t",
                        "last_edited_time": "2026-12-19T00:00:03Z",
                        "properties": {
                            "Title": {"type": "title", "title": [{"plain_text": "Spec"}]},
                            "Tags": {
                                "type": "multi_select",
                                "multi_select": [{"id": "missing-name"}, {"name": "v2"}],
                            },
                        },
                    },
                ],
                "has_more": False,
            }
        seen_params.append((path, kwargs.get("params")))
        if path == "/pages/p-403/markdown":
            raise RuntimeError("http_403")
        if path == "/pages/p-404/markdown":
            raise RuntimeError("http_404")
        if path == "/pages/p-null/markdown":
            return {"markdown": None}
        return {"markdown": "# Hello v2"}

    n.request = fake_req
    items = list(n.items(10, {}))
    assert [i.id for i in items] == ["p-null", "p-ok"]
    assert items[0].actor == "" and items[0].body == "" and items[0].title == ""
    assert items[1].meta["properties"]["Tags"] == ["v2"]
    assert all(p == {"markdown_version": "v2"} for _, p in seen_params)


# ---------------------------------------------------------------------------
# 7. GitHub hardening
# ---------------------------------------------------------------------------


def test_github_gh_path_retry_after_504_and_deploy_use_token(tmp_path, monkeypatch):
    monkeypatch.setattr(gh_api.shutil, "which", lambda _: None)
    monkeypatch.setattr(
        gh_api.os.path, "isfile", lambda p: p == "/usr/local/bin/gh"
    )
    assert gh_api.gh_path() == "/usr/local/bin/gh"

    # Retry-After cap + secondary rate limit + 504 retry in UserTokenHTTP & API.fetch
    sleeps = []
    monkeypatch.setattr(gh_api.time, "sleep", sleeps.append)
    http = GitHubHTTP(lambda: "tok")
    state = [0]

    def opener(req, timeout):
        state[0] += 1
        if state[0] == 1:
            raise HTTPError(
                req.full_url,
                429,
                "Rate Limit",
                {"Retry-After": "120"},
                io.BytesIO(b""),
            )
        if state[0] == 2:
            raise HTTPError(req.full_url, 504, "Gateway Timeout", {}, io.BytesIO(b""))
        return io.BytesIO(
            json.dumps({"data": {"viewer": {"id": "u", "login": "me"}}}).encode()
        )

    http._open = opener
    assert gh_api.API(http).identity() == {"id": "u", "login": "me"}
    assert sleeps[0] == 5.0  # Retry-After capped at 5s
    assert len(sleeps) == 2

    # Secondary 403 rate limit retries; real 403 forbidden fails immediately
    sleeps.clear()
    calls = [0]

    def secondary_403(req, timeout):
        calls[0] += 1
        if calls[0] == 1:
            raise HTTPError(
                req.full_url, 403, "Secondary", {"Retry-After": "1"}, io.BytesIO(b"")
            )
        return io.BytesIO(
            json.dumps({"data": {"viewer": {"id": "u", "login": "me"}}}).encode()
        )

    http._open = secondary_403
    assert http.request(b"{}")["viewer"]["login"] == "me"
    assert sleeps == [1.0]

    calls[0] = 0

    def hard_403(req, timeout):
        calls[0] += 1
        raise HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b""))

    http._open = hard_403
    with pytest.raises(GitHubProblem, match="^http_403$"):
        http.request(b"{}")
    assert calls[0] == 1

    # service.deploy() succeeds with use-token even when gh binary is absent
    home = tmp_path / "github"
    home.mkdir()
    (home / "settings.json").write_text("{}")
    monkeypatch.setattr(gh_service, "HOME", home)
    monkeypatch.setattr(gh_service, "PLIST", tmp_path / "agent.plist")
    monkeypatch.setattr(gh_service, "gh_path", lambda: str(tmp_path / "missing-gh"))
    monkeypatch.setattr(gh_service, "Engine", lambda: SimpleNamespace(locked=contextlib.nullcontext))
    monkeypatch.setattr(gh_service, "stop", lambda: None)
    monkeypatch.setattr(gh_service, "loaded", lambda: True)
    monkeypatch.setattr(gh_service.detached, "stage_runner", lambda *a, **kw: None)
    monkeypatch.setattr(gh_service.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0))
    with pytest.raises(GitHubProblem, match="^install_gh$"):
        gh_service.deploy()
    (home / "use-token").touch()
    assert gh_service.deploy()["loaded"] is True


def test_github_discussions_forbidden_fallback(tmp_path):
    seen_docs = []

    class DiscussionsDenied:
        def request(self, payload):
            doc = json.loads(payload)["query"]
            seen_docs.append(doc)
            if "repositories(" in doc:
                return {
                    "viewer": {
                        "id": "u1",
                        "login": "me",
                        "repositories": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [
                                {
                                    "id": "r1",
                                    "owner": {"id": "u1", "login": "me"},
                                    "nameWithOwner": "me/demo",
                                    "isPrivate": False,
                                    "isArchived": False,
                                    "hasDiscussionsEnabled": True,
                                    "defaultBranchRef": None,
                                }
                            ],
                        },
                    }
                }
            if "discussions(" in doc:
                raise GitHubProblem("forbidden")
            return {
                "viewer": {"id": "u1", "login": "me"},
                "node": {
                    "issues": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
                    "pullRequests": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
                    "releases": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
                },
            }

    c = GitHubConnector(tmp_path, DiscussionsDenied())
    c.bind(all_repos=True)
    res = c.sync()
    assert res["succeeded"] == 1 and not res["errors"]
    assert any("discussions(" in d for d in seen_docs)
    assert any("pullRequests(" in d and "discussions(" not in d for d in seen_docs)


# ---------------------------------------------------------------------------
# 8. Tencent Meeting hardening
# ---------------------------------------------------------------------------


def _mp4_bytes(created=3882844800):
    def box(kind, data):
        return struct.pack(">I4s", len(data) + 8, kind) + data

    header = struct.pack(">B3xIIII", 0, created, 0, 1000, 4200)
    return box(b"moov", box(b"mvhd", header))


def test_tencent_meeting_skip_corrupt_accept_m4a_and_fallback_dir(tmp_path, monkeypatch):
    folder = tmp_path / "WeMeet"
    folder.mkdir()
    (folder / "good.mp4").write_bytes(_mp4_bytes())
    (folder / "audio.m4a").write_bytes(_mp4_bytes())
    (folder / "corrupt.mp4").write_bytes(b"not-an-mp4")
    (folder / "active.mp4").write_bytes(_mp4_bytes())

    from oddot_connectors import tencent_meeting as tm_mod

    orig_rec = tm_mod.recording

    def flaky_rec(path, root):
        if path.name == "active.mp4":
            raise TMProblem("file_changing")
        return orig_rec(path, root)

    monkeypatch.setattr(tm_mod, "recording", flaky_rec)
    monkeypatch.setattr(tm_mod, "ROOT", tmp_path / "Documents/TencentMeeting")
    monkeypatch.setattr(
        tm_mod,
        "FALLBACK_ROOTS",
        (tmp_path / "Documents/TencentMeeting", folder, tmp_path / "Movies/TencentMeeting"),
    )
    local = TMLocal()
    assert local.root == folder.resolve()
    items = list(local.items(20, {}))
    assert len(items) == 2
    assert local.counts["skipped"] == 2
    assert local.counts["recording"] == 2


def test_tencent_meeting_voov_english_headers_and_multi_join(tmp_path):
    path = tmp_path / "voov.xlsx"
    wb = Workbook()
    sheet = wb.active
    sheet.append(["Meeting Topic", "Architecture Sync"])
    sheet.append(["Meeting ID", "987654321"])
    sheet.append(["Name", "Join Time", "Leave Time", "Duration (Minutes)"])
    sheet.append(["Alice", datetime(2026, 7, 4, 9, 0), datetime(2026, 7, 4, 9, 20), 20])
    sheet.append(["Alice", datetime(2026, 7, 4, 9, 30), datetime(2026, 7, 4, 10, 0), 30])
    sheet.append(["Bob", datetime(2026, 7, 4, 9, 0), datetime(2026, 7, 4, 10, 0), 60])
    wb.save(path)

    (item,) = TMReports([path], "Alice").items(10, {})
    assert item.title == "Architecture Sync"
    assert item.meta["join_count"] == 2
    assert item.meta["seconds"] == 3000
    assert item.updated == "2026-07-04T01:00:00+00:00"
    assert item.meta["last_leave"] == "2026-07-04T02:00:00+00:00"


# ---------------------------------------------------------------------------
# 9. X Archive hardening
# ---------------------------------------------------------------------------


def test_x_archive_ignores_macosx_supports_likes_and_note_tweet(tmp_path):
    c = XConnector(tmp_path / "store")
    c.bind("alice", ["post", "like"])
    zpath = tmp_path / "x-export.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("__MACOSX/data/._account.js", b"\x00\x05\x16\x07corrupt")
        z.writestr("__MACOSX/data/account.js", "duplicate in macosx")
        z.writestr(
            "data/account.js",
            'window.YTD.account.part0 = [{"account":{"username":"alice","accountId":"42"}}]',
        )
        z.writestr(
            "data/likes.js",
            'window.YTD.likes.part0 = [{"like":{"tweetId":"101","fullText":"liked post"}}]',
        )
        z.writestr(
            "data/note-tweet.js",
            'window.YTD.note_tweet.part0 = [{"noteTweet":{"noteTweetId":"202","createdAt":"2026-12-19T12:00:00.000Z","core":{"text":"long form note"}}}]',
        )
    report = c.import_archive(zpath)
    assert report["files"] == 2 and report["new"] == 2
    assert c.search(kind="post")[0]["body"] == "long form note"
    assert c.search(kind="like")[0]["body"] == "liked post"


# ---------------------------------------------------------------------------
# 10. Codex & Local Agents hardening
# ---------------------------------------------------------------------------


def test_codex_local_rollout_jsonl_and_zst_fallback(tmp_path, monkeypatch):
    uid_jsonl = "12345678-1234-1234-1234-123456789001"
    uid_zst = "12345678-1234-1234-1234-123456789002"
    sessions = tmp_path / ".codex/sessions/2026/12"
    sessions.mkdir(parents=True)
    lines = [
        json.dumps(
            {
                "type": "session_meta",
                "payload": {
                    "id": uid_jsonl,
                    "cwd": "/work/phase2",
                    "timestamp": "2026-12-19T10:00:00Z",
                    "source": "cli",
                },
            }
        ),
        json.dumps(
            {
                "type": "response_item",
                "timestamp": "2026-12-19T10:00:01Z",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "<environment_context>skip"}],
                },
            }
        ),
        json.dumps(
            {
                "type": "response_item",
                "timestamp": "2026-12-19T10:00:02Z",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "hello token=secret123"}],
                },
            }
        ),
        json.dumps(
            {
                "type": "event_msg",
                "timestamp": "2026-12-19T10:00:02Z",
                "payload": {"type": "user_message", "message": "duplicate mirror"},
            }
        ),
        json.dumps(
            {
                "type": "response_item",
                "timestamp": "2026-12-19T10:00:05Z",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "phase2 reply"}],
                },
            }
        ),
    ]
    rollout = sessions / f"rollout-2026-{uid_jsonl}.jsonl"
    rollout.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Optionally test .jsonl.zst when zstd CLI is installed
    has_zstd = bool(shutil.which("zstd"))
    if has_zstd:
        zst_path = sessions / f"rollout-2026-{uid_zst}.jsonl.zst"
        zst_payload = "\n".join(lines).replace(uid_jsonl, uid_zst).encode("utf-8") + b"\n"
        compressed = subprocess.check_output(["zstd", "-q", "-c"], input=zst_payload)
        zst_path.write_bytes(compressed)

    monkeypatch.setattr(
        codex,
        "fetch",
        lambda host, request=None: (
            codex_reader.scan(tmp_path, include_orca=False)
            if request is None
            else codex_reader.page(tmp_path, request)
        ),
    )
    conn = codex.CodexConnector(tmp_path / "oddot")
    conn.sync()
    found = conn.search(project="phase2")
    assert len(found) == (2 if has_zstd else 1)
    page1 = conn.read(uid_jsonl, via="codex", limit=1)
    assert len(page1["messages"]) == 1
    assert page1["messages"][0]["text"] == "hello [redacted]"
    page2 = conn.read(uid_jsonl, via="codex", after=page1["next"], limit=5)
    assert [m["text"] for m in page2["messages"]] == ["phase2 reply"]
    assert page2["next"] is None
    if has_zstd:
        zres = conn.read(uid_zst, via="codex", limit=5)
        assert [m["text"] for m in zres["messages"]] == ["hello [redacted]", "phase2 reply"]


def test_local_agents_ms_z_claude_cwd_ag_replace_and_brain_transcript(tmp_path):
    # 1) ms() handles trailing Z
    assert la_sources.ms("2026-12-19T10:00:00Z") == int(
        datetime(2026, 12, 19, 10, 0, 0, tzinfo=UTC).timestamp() * 1000
    )

    # 2) Claude JSONL cwd -> project
    cid = "33333333-3333-3333-3333-333333333333"
    cdir = tmp_path / ".claude/projects/-oddot"
    cdir.mkdir(parents=True)
    (cdir / f"{cid}.jsonl").write_text(
        json.dumps(
            {
                "sessionId": cid,
                "cwd": "/Users/dev/oddot-phase2",
                "type": "user",
                "message": {"role": "user", "content": "hi"},
                "timestamp": "2026-12-19T10:00:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    # 3) Antigravity FTS mid-codepoint UTF-8 offset does not crash (errors="replace")
    ag_fts_id = "44444444-4444-4444-4444-444444444444"
    ag_dir = tmp_path / ".gemini/antigravity"
    ag_dir.mkdir(parents=True)
    with sqlite3.connect(ag_dir / "conversation_summaries.db") as db:
        db.executescript("""
        CREATE TABLE conversation_summaries(conversation_id,last_modified_time,workspace_uris,parent_conversation_id,title);
        CREATE TABLE conversations_fts(conversation_id,chunk_index,chunk_last_step,user_body,agent_body,user_step_byte_offsets,agent_step_byte_offsets);
        """)
        db.execute(
            "INSERT INTO conversation_summaries VALUES(?,?,?,?,?)",
            (ag_fts_id, "2026-12-19T10:00:00Z", "[]", "", "t"),
        )
        # "中文" is 6 bytes; offset [0, 1] slices mid-UTF8 character
        db.execute(
            "INSERT INTO conversations_fts VALUES(?,0,1,?,?,?,?)",
            (ag_fts_id, "中文", "ok", "[[0,1]]", "[[1,0]]"),
        )

    # 4) Antigravity brain/<uuid>/.system_generated/logs/transcript*.jsonl fallback
    ag_brain_id = "55555555-5555-5555-5555-555555555555"
    logs_dir = ag_dir / "brain" / ag_brain_id / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)
    (logs_dir / "transcript-001.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "role": "user",
                        "content": "brain prompt",
                        "timestamp": "2026-12-19T11:00:00Z",
                    }
                ),
                json.dumps(
                    {
                        "role": "model",
                        "parts": [{"text": "brain answer"}],
                        "timestamp": "2026-12-19T11:00:05Z",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    la = LocalAgents(tmp_path / "refs", tmp_path)
    la.sync("claude")
    assert la.search("claude")[0]["project"] == "/Users/dev/oddot-phase2"

    la.sync("antigravity")
    fts_msgs = la.read("antigravity", ag_fts_id)["messages"]
    assert len(fts_msgs) == 2 and fts_msgs[1]["text"] == "ok"

    brain_msgs = la.read("antigravity", ag_brain_id)["messages"]
    assert [(m["role"], m["text"]) for m in brain_msgs] == [
        ("user", "brain prompt"),
        ("assistant", "brain answer"),
    ]


# ---------------------------------------------------------------------------
# 11. WeCom & WeChat hardening
# ---------------------------------------------------------------------------


def test_wecom_error_850003_auth_mapping():
    assert wecom._failure({"errcode": 850003}) == "wecom_auth"
    assert wecom._failure({"error": {"code": 850003}}) == "wecom_auth"


@pytest.mark.parametrize("ext", ["json", "jsonl"])
def test_wechat_chatlab_v002_members_lookup_without_account_name(tmp_path, ext):
    p = tmp_path / f"chatlab.{ext}"
    header = {
        "chatlab": {"version": "0.0.2"},
        "meta": {"platform": "wechat", "ownerId": "wxid_1", "name": "Dev"},
    }
    members = [
        {"platformId": "wxid_1", "accountName": "Alice"},
        {"platformId": "wxid_2", "nickname": "Bob"},
    ]
    msgs = [
        {"sender": "wxid_1", "timestamp": 1797670100, "type": 0, "content": "hi"},
        {"sender": "wxid_2", "timestamp": 1797670110, "type": 0, "content": "yo"},
    ]
    if ext == "json":
        p.write_text(json.dumps({**header, "members": members, "messages": msgs}))
    else:
        rows = [
            {"_type": "header", **header},
            *[{"_type": "member", **m} for m in members],
            *[{"_type": "message", **m} for m in msgs],
        ]
        p.write_text("\n".join(json.dumps(r) for r in rows))
    out = wechat_inspect(p, show=True)["rows"]
    assert [(r["sender"], r["mine"]) for r in out] == [("Alice", True), ("Bob", False)]

    # Unknown sender without accountName still rejected
    bad = tmp_path / f"bad.{ext}"
    bad_msg = {"sender": "wxid_unknown", "timestamp": 1797670120, "type": 0, "content": "x"}
    if ext == "json":
        bad.write_text(json.dumps({**header, "members": members, "messages": [bad_msg]}))
    else:
        bad.write_text(
            "\n".join(
                json.dumps(r)
                for r in [{"_type": "header", **header}, {"_type": "message", **bad_msg}]
            )
        )
    with pytest.raises(ValueError, match="bad_message"):
        wechat_inspect(bad)

"""Isolated Feishu IM and Workspace regressions. No live accounts or network."""

import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from test_batch_a1_personal_office import cs
from test_feishu import Fake
from test_feishu_content import message

from oddot_connectors import media, media_queue
from oddot_connectors.feishu import FeishuConnector, Problem


class OfflineIM(Fake):
    fail_members = False
    denied = False

    def __init__(self):
        super().__init__()
        self.resources = []
        self.requests = []
        self.items = {
            chat: [
                message(
                    "om_" + chat,
                    "file",
                    {"file_name": "note.txt", "file_key": "file_" + chat},
                    chat_id=chat,
                    create_time="1700000000000",
                )
            ]
            for chat in ("oc_a", "oc_b")
        }

    def get(self, path, **params):
        if path == "chats/oc_b/members" and self.fail_members:
            raise Problem("http_403")
        if path == "messages":
            chat = params["container_id"]
            self.requests.append((chat, "start_time" in params))
            start = int(params.get("start_time", 0)) * 1000
            return {
                "items": [m for m in self.items[chat] if int(m["create_time"]) >= start]
            }
        return super().get(path, **params)

    def resource(self, mid, key, kind):
        self.resources.append(key)
        if self.denied:
            raise Problem("http_403")
        return b"synthetic first version"


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = (tmp_path / "profile").resolve()
    monkeypatch.setenv("ODDOT_DATA_HOME", str(root))
    shutil.copytree(
        Path(__file__).resolve().parents[1] / "open-platform/media",
        root / "oddot/media-v1",
    )
    return root


@pytest.fixture
def im(home, monkeypatch):
    api = OfflineIM()
    monkeypatch.setattr("oddot_connectors.feishu.sync.OfficialCLI", lambda _: api)
    connector = FeishuConnector(home / "feishu", api)
    connector.bind(include=["oc_a"])
    return connector, api


def usage(home, enabled, source="feishu"):
    (home / "oddot/timing-v1.json").write_text(
        json.dumps({source: {"enabled": enabled}})
    )


def jobs():
    with closing(media_queue.connect()) as db:
        return {r["source_ref"]: dict(r) for r in db.execute("SELECT * FROM jobs")}


def test_enabling_after_text_sync_replays_only_uncovered_history(im):
    connector, api = im
    assert connector.sync(full=True)["seen"] == 1
    assert not media_queue.queue_path().exists()
    media.set_multimodal_enabled("feishu", True)
    assert connector.sync()["seen"] == 1
    assert list(jobs()) == ["om_oc_a"] and not api.resources
    assert connector.sync()["seen"] == 0 and api.requests[-1] == ("oc_a", True)
    assert media_queue.drain()["jobs"][0]["status"] == "done"
    media_queue.commit_batch()
    connector.sync(full=True)
    assert media_queue.drain()["processed"] == 0
    assert api.resources == ["file_oc_a"]


def test_failed_chat_does_not_lose_other_media_or_advance_media_scan(im):
    connector, api = im
    connector.bind(all_chats=True)
    media.set_multimodal_enabled("feishu", True)
    api.fail_members = True
    first = connector.sync(full=True)
    assert first["errors"] == ["members:http_403"] and first["seen"] == 2
    assert set(jobs()) == {"om_oc_a"}
    api.fail_members = False
    api.requests.clear()
    assert connector.sync()["seen"] == 1
    assert set(api.requests) == {("oc_a", True), ("oc_b", False)}
    assert set(jobs()) == {"om_oc_a", "om_oc_b"}
    assert connector.sync()["seen"] == 0


def test_interrupted_queue_publication_replayed_next_incremental(im, monkeypatch):
    connector, api = im
    media.set_multimodal_enabled("feishu", True)
    with monkeypatch.context() as patch:

        def abort(*args, **kwargs):
            raise sqlite3.OperationalError("interrupted")

        patch.setattr(media_queue, "reconcile", abort)
        with pytest.raises(sqlite3.OperationalError):
            connector.sync(full=True)
    assert not media_queue.queue_path().exists()
    assert connector.sync()["seen"] == 1
    assert list(jobs()) == ["om_oc_a"] and not api.resources


@pytest.mark.parametrize("phase", ["before", "identity", "download", "staged"])
def test_oddot_switch_stops_fetch_or_discards_inflight_work(
    home, im, monkeypatch, phase
):
    connector, api = im
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    if phase == "before":
        usage(home, False)
    elif phase in ("identity", "download"):
        name = "identity" if phase == "identity" else "resource"
        original = getattr(api, name)

        def revoke(*args):
            usage(home, False)
            return original(*args)

        monkeypatch.setattr(api, name, revoke)
    first = media_queue.drain()
    assert first["processed"] == 1
    if phase == "staged":
        assert first["status"]["staged_results"] == 1
        usage(home, False)
    else:
        assert first["status"]["staged_results"] == 0
    assert len(api.resources) == int(phase in ("download", "staged"))
    assert media_queue.commit_batch()["committed"] == 0
    assert media_queue.status()["staged_results"] == 0
    assert media_queue.drain()["processed"] == 0
    assert jobs()["om_oc_a"]["status"] == "skipped"
    assert not media_queue.get_committed_text("feishu", "om_oc_a")
    if phase in ("identity", "download"):
        monkeypatch.setattr(api, name, original)
    usage(home, True)
    assert media_queue.drain()["jobs"][0]["status"] == "done"
    assert media_queue.commit_batch()["committed"] == 1
    usage(home, False)
    assert media_queue.get_committed_text("feishu", "om_oc_a") is None


@pytest.mark.parametrize("action", ["full", "rebind", "renew"])
def test_denial_reported_until_explicit_full_sync_or_rebind(im, action):
    connector, api = im
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    api.denied = True
    assert media_queue.drain()["status"]["packs"]["document"]["denied"] == 1
    api.denied = False
    connector.sync()
    assert not media_queue.drain()["processed"]
    if action == "rebind":
        connector.bind(include=["oc_a"])
    elif action == "renew":
        (connector.home / "oauth-success.json").write_text('{"time": 100}')
    connector.sync(full=action == "full")
    assert media_queue.drain()["jobs"][0]["status"] == "done"
    assert media_queue.commit_batch()["committed"] == 1
    assert len(api.resources) == 2


@pytest.mark.parametrize("phase", ["identity", "resource"])
def test_changed_binding_fences_inflight_download(im, monkeypatch, phase):
    connector, api = im
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    original = getattr(api, phase)

    def disconnect(*args):
        (connector.home / "cli-disconnected").touch()
        return original(*args)

    monkeypatch.setattr(api, phase, disconnect)
    assert media_queue.drain()["jobs"][0]["status"] == "denied"
    assert len(api.resources) == int(phase == "resource")
    assert not media_queue.commit_batch()["committed"]


def test_replaced_attachment_revokes_old_even_when_new_download_denied(im):
    connector, api = im
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    media_queue.drain()
    media_queue.commit_batch()
    assert (
        media_queue.get_committed_text("feishu", "om_oc_a") == "synthetic first version"
    )
    parent = api.items["oc_a"][0]
    parent["update_time"] = "1700000001000"
    parent["body"]["content"] = json.dumps(
        {"file_name": "note.txt", "file_key": "replaced"}
    )
    api.denied = True
    connector.sync(full=True)
    assert media_queue.get_committed_text("feishu", "om_oc_a") is None
    assert media_queue.drain()["jobs"][0]["status"] == "denied"
    assert media_queue.get_committed_text("feishu", "om_oc_a") is None
    assert media_queue.commit_batch()["committed"] == 0


def test_same_millisecond_replacement_cannot_accept_old_worker(im, monkeypatch):
    connector, _ = im
    monkeypatch.setattr(media_queue, "_now", lambda: 1800000000000)
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    with closing(media_queue.connect()) as db:
        old = media_queue._claim(db, "feishu", None)
        media_queue.clear_source("feishu")
        connector.sync(full=True)
        new = media_queue._claim(db, "feishu", None)
        assert old["job_id"] == new["job_id"] and old["started_at"] != new["started_at"]
        assert media_queue._finish(db, old, "done", "discard me") == "skipped"
        assert media_queue._finish(db, new, "done", "current") == "done"
    assert media_queue.commit_batch()["committed"] == 1
    assert media_queue.get_committed_text("feishu", "om_oc_a") == "current"


def test_preserve_partial_consent_and_replay_newly_authorized_pack(home, im):
    connector, api = im
    api.items["oc_a"].append(
        message("post", "post", {"content": [[{"tag": "img", "image_key": "image"}]]})
    )
    config = media.set_multimodal_enabled("feishu", True)
    config["limitedPacks"] = {"feishu": ["ocr"]}
    media.multimodal_config_path().write_text(json.dumps(config))
    media.set_multimodal_enabled("feishu@2", True)
    assert media.available_packs("feishu") == {"ocr"}
    assert media.available_packs("feishu@2") == set(media.PINS)
    usage(home, False, "account-feishu-2")
    assert not media.available_packs("feishu@2")
    assert media.available_packs("feishu") == {"ocr"}
    connector.sync()
    assert set(jobs()) == {"post:img:1"}
    media.set_multimodal_enabled("feishu", False)
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    assert set(jobs()) == {"post:img:1", "om_oc_a"}


@pytest.mark.parametrize(
    "scope,expected",
    [
        ("docs", ["files"]),
        ("docs,images", ["files", "blocks"]),
        ("docs,bodies,images", ["files", "raw_content", "blocks"]),
    ],
)
def test_workspace_image_scope_does_not_imply_body_access(home, scope, expected):
    calls = []
    media.set_multimodal_enabled("feishu-workspace", True)

    def get(uri, headers, body=None, method=None):
        assert method == "GET"
        key = urlsplit(uri).path.rsplit("/", 1)[1]
        calls.append(key)
        data = {
            "files": {"files": [{"token": "d", "name": "title", "type": "docx"}]},
            "raw_content": {"content": "explicitly authorized"},
            "blocks": {"items": [{"image": {"token": "picture"}}]},
        }
        return 200, {}, json.dumps({"code": 0, "data": data[key]}).encode()

    rows = cs.feishu_workspace_sync("dummy-test-token", scope, transport_raw=get)
    assert calls == expected
    assert ("explicitly authorized" in rows[0][4]) == ("bodies" in scope)
    assert len(jobs()) == int("images" in scope)
    usage(home, False, "feishu-workspace")
    assert media_queue.drain()["status"]["staged_results"] == 0


def test_workspace_failed_replacement_cannot_show_old_text(home, tmp_path, monkeypatch):
    source = "feishu-workspace"
    media.set_multimodal_enabled(source, True)
    slide = tmp_path / "slide.png"
    slide.write_bytes(b"image one")
    record = tmp_path / "record.jsonl"
    record.write_text(
        json.dumps(
            {
                "kind": "doc",
                "title": "Slides",
                "document_id": "d",
                "create_time": "1700000000",
                "attachments": ["slide.png"],
            }
        )
    )
    cs.feishu_workspace_sync("", str(record))
    key = next(iter(jobs()))
    monkeypatch.setattr(media_queue, "_extract", lambda *args: "initial")
    media_queue.drain()
    media_queue.commit_batch()
    assert media_queue.get_committed_text(source, key) == "initial"
    slide.write_bytes(b"replacement image")
    cs.feishu_workspace_sync("", str(record))
    assert media_queue.get_committed_text(source, key) is None

    def forbidden(*args):
        raise PermissionError

    monkeypatch.setattr(media_queue, "_extract", forbidden)
    assert media_queue.drain()["jobs"][0]["status"] == "denied"
    with closing(media_queue.connect()) as db:
        assert not db.execute("SELECT 1 FROM results").fetchall()


@pytest.mark.parametrize(
    "change", ["none", "edited", "file_key", "scope", "prior_result", "pending"]
)
def test_migrate_only_identical_published_legacy_attachment(im, change):
    connector, api = im
    media.set_multimodal_enabled("feishu", True)
    connector.sync()
    assert media_queue.drain()["jobs"][0]["status"] == "done"
    assert media_queue.commit_batch()["committed"] == 1
    job = jobs()["om_oc_a"]
    loc = json.loads(job["locator_json"])
    assert loc.pop("revision") == job["message_time_ms"]
    old = json.dumps(loc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(old.encode()).hexdigest()
    old_id = hashlib.sha256(
        f"feishu\0om_oc_a\0document\0{digest}".encode()
    ).hexdigest()[:32]
    with closing(media_queue.connect()) as db:
        db.execute("UPDATE jobs SET job_id=?,locator_json=?", (old_id, old))
        if change == "scope":
            db.execute("UPDATE jobs SET scope_key='other'")
        if change == "prior_result":
            db.execute("UPDATE results SET created_at=created_at-1")
        if change == "pending":
            db.execute("UPDATE jobs SET status='pending'")
        before = tuple(db.execute("SELECT * FROM results").fetchone())
    msg = api.items["oc_a"][0]
    if change == "edited":
        msg["update_time"] = "1700000000100"
    if change == "file_key":
        msg["body"]["content"] = json.dumps(
            {"file_key": "new", "file_name": "note.txt"}
        )
    connector.bind(include=["oc_a"])
    connector.sync()
    upgraded = jobs()["om_oc_a"]
    assert upgraded["job_id"] != old_id
    assert "revision" in json.loads(upgraded["locator_json"])
    if change == "none":
        assert upgraded == job
        assert media_queue.drain()["processed"] == 0
        assert api.resources == ["file_oc_a"]
        assert (
            media_queue.get_committed_text("feishu", "om_oc_a")
            == "synthetic first version"
        )
        with closing(media_queue.connect()) as db:
            assert tuple(db.execute("SELECT * FROM results").fetchone()) == before
            assert (
                db.execute(
                    "SELECT value FROM meta WHERE key='source_gen:feishu'"
                ).fetchone()[0]
                == "1"
            )
    else:
        assert upgraded["status"] == "pending"
        assert media_queue.get_committed_text("feishu", "om_oc_a") is None

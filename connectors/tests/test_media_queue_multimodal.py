"""Offline integration coverage for the shared Oddot media database and producers."""

import hashlib
import json
import os
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from oddot_connectors import media, wechat, wechat_content, wechat_local, wechat_media
from oddot_connectors import media_queue as queue
from oddot_connectors.feishu import FeishuConnector, Problem, content
from test_batch_a1_personal_office import cs
from test_feishu_content import MediaAPI, message

STAMP = 1797800000
RAW = b"\x89PNG\r\n\x1a\nSYNTHETIC_RAW_MEDIA_NEVER_PERSIST"


@pytest.fixture
def home(tmp_path, monkeypatch):
    import shutil

    root = tmp_path / "profile"
    monkeypatch.setenv("ODDOT_DATA_HOME", str(root))
    shutil.copytree(
        Path(__file__).resolve().parents[1] / "open-platform/media",
        root / "oddot/media-v1",
    )
    return root


def jobs():
    with closing(queue.connect()) as db:
        return [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY rowid")]


def results(*, staged=False):
    table = "staged_results" if staged else "results"
    with closing(queue.connect()) as db:
        return [
            dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")
        ]


def generation(source):
    with closing(queue.connect()) as db:
        row = db.execute(
            "SELECT value FROM meta WHERE key=?", ("source_gen:" + source,)
        ).fetchone()
        return int(row[0]) if row else 0


def cli(home, *args):
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "oddot_connectors.media_queue",
            *args,
            "--data-home",
            str(home),
        ],
        check=True,
        capture_output=True,
        cwd=Path(__file__).resolve().parents[1],
        env={k: v for k, v in os.environ.items() if k != "ODDOT_DATA_HOME"},
    )
    return json.loads(proc.stdout)


def test_config_is_private_isolated_and_exact_account_wins(home):
    assert media.available_packs() == set(media.PINS)
    assert not any(media.available_packs(k) for k in media.MULTIMODAL_SOURCES)
    config = cli(home, "set-enabled", "--source", "feishu", "--enabled", "true")
    path = media.multimodal_config_path()
    assert (
        config
        == json.loads(path.read_bytes())
        == {
            "version": 1,
            "sources": {k: k == "feishu" for k in media.MULTIMODAL_SOURCES},
        }
    )
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    accounts = ("feishu@2", "account-feishu-2")
    assert not any(media.multimodal_enabled(account) for account in accounts)
    config = media.set_multimodal_enabled("feishu@2", True)
    assert config["sources"]["account-feishu-2"] and "feishu@2" not in config["sources"]
    assert all(media.multimodal_enabled(account) for account in accounts)
    config["sources"]["feishu@2"] = config["sources"].pop("account-feishu-2")
    path.write_text(json.dumps(config))
    assert all(media.multimodal_enabled(account) for account in accounts)
    media.set_multimodal_enabled("account-feishu-2", False)
    assert not any(media.multimodal_enabled(account) for account in accounts)
    assert not media.multimodal_enabled("feishu@1")
    assert media.available_packs("feishu") == set(media.PINS)
    assert not media.available_packs("wechat") and not media.available_packs(
        "feishu-workspace"
    )
    path.write_text('{"version":1,"sources":{"wechat":"true"}}')
    assert not media.multimodal_enabled("wechat")
    assert not media.multimodal_enabled("feishu")
    path.write_text("not json")
    assert not media.multimodal_enabled("wechat")


@pytest.mark.parametrize(
    "target",
    [
        "oddot",
        "multimodal.json",
        "media-queue-v1.sqlite3",
        "media-queue-v1.sqlite3-wal",
        "media-queue-v1.sqlite3-shm",
    ],
)
def test_storage_rejects_symlinks(tmp_path, target):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    if target == "oddot":
        (root / target).symlink_to(outside)
    else:
        (root / "oddot").mkdir()
        (root / "oddot" / target).symlink_to(outside / "secret")
    if target in ("oddot", "multimodal.json"):
        assert not media.multimodal_enabled("wechat", root)
        with pytest.raises((OSError, ValueError)):
            media.set_multimodal_enabled("wechat", True, root)
    if target != "multimodal.json":
        with pytest.raises((OSError, ValueError)):
            queue.status(root)
    assert not list(outside.iterdir())


def test_default_sync_and_search_never_decode(home, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected download or decoder on a text-only read")

    monkeypatch.setattr(content, "extract", forbidden)
    monkeypatch.setattr(wechat_media, "_decode", forbidden)
    monkeypatch.setattr(wechat_media, "_run", forbidden)
    monkeypatch.setattr(wechat_media, "snapshot_file", forbidden)
    api = MediaAPI()
    api.resource = forbidden
    c = FeishuConnector(home / "feishu", api)
    c.bind(include=["oc_a"])
    assert c.sync()["new"] == 6 and c.search(keyword="图片")
    path = tmp_path / "report.png"
    path.write_bytes(RAW)
    assert "[图片]" in str(cs.feishu_workspace_sync("", str(path)))
    export = tmp_path / "records.jsonl"
    export.write_text(
        json.dumps(
            {"chat": "A", "timestamp": STAMP, "type": "image", "mediaPath": path.name}
        )
    )
    assert cs.archive(export)[0][4] == "[图片]"
    assert wechat.inspect_file(export, show=True)["rows"][0]["body"] == "[图片]"
    with closing(wechat_media.QueuedMedia("wechat")) as reader:
        assert (
            wechat_content._snapshot({"message": {"local_type": 34}, "ref": {}}, reader)
            == "[语音]"
        )
    assert not queue.queue_path().exists()


def test_directory_siblings_scope_bounds_and_cache(home, tmp_path, monkeypatch):
    folder = tmp_path / "export"
    siblings = folder / "media"
    siblings.mkdir(parents=True)
    valid = (
        ("image", "a.jpg", "ocr"),
        ("audio", "b.m4a", "transcribe"),
        ("video", "c.mp4", "frames"),
        ("file", "d.pdf", "document"),
    )
    for _, name, _ in valid:
        (siblings / name).write_bytes(RAW)
    external = tmp_path / "outside.jpg"
    external.write_bytes(RAW)
    (siblings / "link.jpg").symlink_to(external)
    (folder / "alias").symlink_to(siblings, target_is_directory=True)
    (siblings / "large.jpg").touch()
    with (siblings / "large.jpg").open("wb") as f:
        f.truncate(media.LIMIT + 1)
    invalid = [
        "../outside.jpg",
        "media/../media/a.jpg",
        str(external),
        "media/link.jpg",
        "alias/a.jpg",
        "large.jpg",
        "..\\outside.jpg",
        "https://example.org/a.jpg",
    ]
    rows = [
        {
            "id": str(i),
            "timestamp": STAMP + i,
            "chat_id": "wxid_A",
            "chat": "Team",
            "type": kind,
            "mediaPath": name,
            "isSend": i % 2,
            "senderDisplayName": "User",
        }
        for i, (kind, name, _) in enumerate(
            [*valid, *(("image", name, "") for name in invalid)]
        )
    ]
    rows.append({**rows[0], "chat_id": "wxid_B"})
    export = folder / "records.jsonl"
    export.write_text("\n".join(map(json.dumps, rows)))
    media.set_multimodal_enabled("wechat-export", True)
    scope = {"mode": "allow", "direct": True, "group": True, "peers": ["id:wxid_A"]}
    assert (
        len(cs.archive(folder, list_chats=True)) == 2
        and not queue.queue_path().exists()
    )
    assert len(cs.archive(folder, scope=scope)) == len(rows) - 1
    assert len(cs.archive(export, scope=scope)) == len(rows) - 1
    stored = jobs()
    assert [j["pack"] for j in stored] == [r[2] for r in valid]
    assert [j["message_time_ms"] for j in stored] == [
        (STAMP + i) * 1000 for i in range(4)
    ]
    assert all(
        j["scope_key"] == "direct:id:wxid_A" and j["source"] == "wechat-export"
        for j in stored
    )
    assert [j["mine"] for j in stored] == [0, 1, 0, 1]
    assert all(json.loads(j["locator_json"])["kind"] == "local_file" for j in stored)
    assert not any(
        wechat_media.DirectoryMediaLoader(folder).locator(name) for name in invalid
    )
    calls = []
    monkeypatch.setattr(content, "NATIVE", Path(__file__))
    monkeypatch.setattr(
        content,
        "extract",
        lambda raw, *a, **kw: calls.append(raw) or "cached wxid_hidden",
    )
    assert queue.drain(pack="ocr")["processed"] == 1
    assert "cached" not in cs.archive(folder, scope=scope)[0][4]
    assert queue.get_committed_text("wechat-export", stored[0]["source_ref"]) is None
    queue.commit_batch()
    assert (
        queue.get_committed_text("wechat-export", stored[0]["source_ref"])
        == "cached ..."
    )
    assert "cached" not in cs.archive(folder, scope=scope)[0][4]
    assert queue.drain(pack="ocr")["processed"] == 0 and calls == [RAW]
    media.set_multimodal_enabled("wechat-export", False)
    assert queue.get_committed_text("wechat-export", stored[0]["source_ref"]) is None
    assert "cached" not in cs.archive(folder, scope=scope)[0][4]
    assert queue.drain()["jobs"][0]["status"] == "skipped"
    assert calls == [RAW]


@pytest.mark.parametrize("ext", [".txt", ".json", ".jsonl", ".ndjson", ".csv"])
def test_standalone_exports_have_safe_sibling_loaders(home, tmp_path, ext):
    folder = tmp_path / "archive"
    (folder / "images").mkdir(parents=True)
    (folder / "images/i.png").write_bytes(RAW)
    path = folder / ("chat" + ext)
    row = {"timestamp": STAMP, "chat": "Team", "type": "image", "mediaPath": "i.png"}
    if ext == ".txt":
        raw = "·A\n2026年12月20日 21:00\ni.png"
    elif ext == ".csv":
        raw = f"timestamp,chat,type,mediaPath\n{STAMP},Team,image,i.png\n"
    else:
        raw = json.dumps([row] if ext == ".json" else row)
    path.write_text(raw)
    media.set_multimodal_enabled("wechat", True)
    assert "[图片]" in wechat.inspect_file(folder, show=True)["rows"][0]["body"]
    assert not queue.queue_path().exists()
    assert "[图片]" in cs.archive(folder)[0][4]
    assert not queue.queue_path().exists()
    media.set_multimodal_enabled("wechat-export", True)
    assert "[图片]" in cs.archive(folder)[0][4]
    assert {row["source"] for row in jobs()} == {"wechat-export"}


def test_feishu_post_images_and_workspace_references(home, tmp_path):
    media.set_multimodal_enabled("feishu", True)
    api = MediaAPI()
    api.items = [
        message(
            "post1",
            "post",
            {
                "content": [
                    [
                        {"tag": "text", "text": "summary"},
                        {"tag": "img", "image_key": "img_1"},
                    ],
                    [
                        {"tag": "img", "image_key": "img_2"},
                        {"tag": "img", "image_key": "../bad"},
                    ],
                ]
            },
        )
    ]
    c = FeishuConnector(home / "feishu", api)
    c.bind(include=["oc_a"])
    assert c.sync()["new"] == 1 and not api.downloads
    assert c.sync(full=True)["new"] == 0 and not api.downloads
    assert [j["media_kind"] for j in jobs()] == ["post_image", "post_image"]
    assert all(j["pack"] == "ocr" and j["direct_key"] for j in jobs())
    assert {json.loads(j["locator_json"])["file_key"] for j in jobs()} == {
        "img_1",
        "img_2",
    }
    api.items[0]["deleted"] = True
    c.sync()
    assert not jobs()
    folder = tmp_path / "workspace"
    (folder / "assets").mkdir(parents=True)
    for name in (
        "slide.heic",
        "book.pdf",
        "assets/demo.mp4",
        "assets/record.wav",
        "private.jpg",
        "unrelated.pdf",
        "private.docx",
        "assets/private.pdf",
    ):
        (folder / name).write_bytes(RAW)
    (folder / "link.png").symlink_to(folder / "slide.heic")
    (tmp_path / "escape.png").write_bytes(RAW)
    row = {
        "kind": "doc",
        "title": "Notes",
        "document_id": "document",
        "create_time": str(STAMP),
        "attachments": [
            {"path": "assets/demo.mp4"},
            {"file_path": "assets/record.wav"},
            {"path": "slide.heic"},
            {"path": "book.pdf"},
            {"path": "../escape.png"},
            {"path": "link.png"},
            {"path": "assets/../slide.heic"},
        ],
    }
    (folder / "meeting.jsonl").write_text(json.dumps(row))
    media.set_multimodal_enabled("feishu-workspace", True)
    assert len(cs.feishu_workspace_sync("", str(folder))) == 1
    assert {Path(json.loads(j["locator_json"])["path"]).name for j in jobs()} == {
        "slide.heic",
        "book.pdf",
        "demo.mp4",
        "record.wav",
    }
    assert sorted(j["pack"] for j in jobs()) == sorted(media.PINS)
    assert all(j["source"] == "feishu-workspace" for j in jobs())
    assert all(
        j["message_time_ms"] == STAMP * 1000
        for j in jobs()
        if j["pack"] in ("frames", "transcribe")
    )


def test_secondary_feishu_worker_selects_only_its_profile(home):
    from oddot_connectors import runtime_env

    media.set_multimodal_enabled("feishu", True)
    source = "account-feishu-2"
    media.set_multimodal_enabled("feishu@2", True)
    api = MediaAPI()
    api.items = [api.items[3]]  # Text attachment served by a synthetic official CLI.
    connector = FeishuConnector(home / "Accounts" / source / "feishu", api)
    connector.bind(include=["oc_a"])
    connector.sync()
    assert not api.downloads and jobs()[0]["source"] == source
    primary = home / "feishu"
    primary.mkdir()
    executable = primary / "lark-cli"
    executable.write_text(
        "#!/bin/sh\n"
        f'test "$2" = "{runtime_env.FEISHU_PROFILE}-{source}" || exit 1\n'
        'case "$*" in\n'
        '*whoami*) echo \'{"brand":"feishu","identity":"user","appId":"cli_demo",'
        '"onBehalfOf":{"openId":"ou_self"}}\' ;;\n'
        '*messages/d/resources/file_d*) printf "secondary account" > resource.bin ;;\n'
        "*) exit 1 ;;\n"
        "esac\n"
    )
    executable.chmod(0o700)
    assert cli(home, "drain")["jobs"][0]["status"] == "done"
    assert not results()
    assert results(staged=True)[0]["extracted_text"] == "secondary account"
    queue.commit_batch()
    assert queue.get_committed_text("feishu@2", "d") == "secondary account"
    assert not queue.get_committed_text("feishu", "d")
    assert not list(home.rglob("resource.bin"))


def test_worker_stale_recovery_redaction_staging_and_cli(home, tmp_path, monkeypatch):
    media.set_multimodal_enabled("feishu-workspace", True)
    folder = tmp_path / "records"
    folder.mkdir()
    for name in ("feishu-a.jpg", "doc-b.jpg"):
        (folder / name).write_bytes(RAW)
    cs.feishu_workspace_sync("", str(folder))
    path = queue.queue_path()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with closing(queue.connect()) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert db.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        assert set(
            dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='table'"))
        ) == {"meta", "jobs", "results", "staged_results"}
        db.execute("UPDATE jobs SET status='processing',started_at=1 WHERE rowid=1")
    running = []

    def run(argv, cwd, **kwargs):
        assert stat.S_IMODE(Path(cwd).stat().st_mode) == 0o700
        assert not Path(cwd).is_relative_to(home)
        assert Path(argv[2]).read_bytes() == RAW
        assert queue.status()["total_processing"] == 1
        assert queue.drain()["processed"] == 0
        running.append(Path(cwd))
        return subprocess.CompletedProcess(argv, 0, stdout=b"Found password=HIDDEN")

    monkeypatch.setattr(content, "NATIVE", Path(__file__))
    with monkeypatch.context() as patch:
        patch.setattr(content.subprocess, "run", run)
        first = queue.drain()
        assert first["processed"] == 1 and first["status"]["total_pending"] == 1
        assert first["status"]["staged_results"] == 1
        assert first["status"]["last_result_at"] > 0
        assert not results() and len(results(staged=True)) == 1
        assert queue.drain()["status"]["staged_results"] == 2
    assert len(running) == 2 and not any(p.exists() for p in running)
    assert all(
        "HIDDEN" not in r["extracted_text"] and "Found" in r["extracted_text"]
        for r in results(staged=True)
    )
    assert all(
        RAW not in f.read_bytes() and b"HIDDEN" not in f.read_bytes()
        for f in home.rglob("*")
        if f.is_file()
    )
    assert cli(home, "commit-batch") == {"batch_id": 1, "committed": 2}
    assert {r["committed_batch_id"] for r in results()} == {1}
    assert len({r["committed_at"] for r in results()}) == 1
    assert cli(home, "status")["last_batch_at"] == results()[0]["committed_at"]
    assert queue.commit_batch() == {"batch_id": 1, "committed": 0}
    cs.feishu_workspace_sync("", str(folder))
    assert queue.status()["total_pending"] == 0
    (folder / "feishu-a.jpg").write_bytes(RAW + b"new")
    cs.feishu_workspace_sync("", str(folder))
    assert queue.status()["total_pending"] == 1 and len(results()) == 2
    assert generation("feishu-workspace") == 1
    assert cli(home, "clear-source", "--source", "feishu-workspace") == {
        "jobs": 2,
        "results": 2,
        "staged_results": 0,
    }
    assert generation("feishu-workspace") == 2
    assert not jobs() and not results()


def test_cli_one_item_real_document_scope_and_revocation(home, tmp_path):
    cli(home, "set-enabled", "--source", "wechat-export", "--enabled", "true")
    data = tmp_path / "media"
    data.mkdir()
    (data / "note.md").write_text("Sunday appointment")
    manifest = tmp_path / "chat.jsonl"
    manifest.write_text(
        json.dumps(
            {
                "timestamp": STAMP,
                "chat": "Team",
                "type": "file",
                "path": "media/note.md",
            }
        )
    )
    cs.archive(manifest)
    job = jobs()[0]
    fingerprint = hashlib.sha256(job["locator_json"].encode()).hexdigest()
    raw = "\0".join((job["source"], job["source_ref"], job["pack"], fingerprint))
    assert job["job_id"] == hashlib.sha256(raw.encode()).hexdigest()[:32]
    assert cli(home, "drain", "--source", "wechat")["processed"] == 0
    assert cli(home, "drain", "--pack", "document")["status"]["staged_results"] == 1
    assert "Sunday appointment" not in cs.archive(manifest)[0][4]
    (data / "note.md").write_text("ignored replacement")
    cs.archive(manifest)
    (home / "oddot/media-v1/document.json").unlink()
    assert cli(home, "drain")["jobs"][0]["status"] == "skipped"
    assert not results()


def test_worker_retries_denials_and_racing_clear(home, tmp_path, monkeypatch):
    media.set_multimodal_enabled("feishu-workspace", True)
    source = tmp_path / "image.png"
    source.write_bytes(RAW)
    cs.feishu_workspace_sync("", str(source))

    def failure(*args):
        raise OSError("private provider diagnostics")

    monkeypatch.setattr(queue, "_extract", failure)
    for attempt in (1, 2, 3):
        assert queue.drain()["processed"] == 1
        job = jobs()[0]
        assert job["attempts"] == attempt and job["error"] == "unavailable"
        if attempt < 3:
            assert job["status"] == "pending" and job["retry_at"] > 0
            assert not queue.drain()["processed"]
            with closing(queue.connect()) as db:
                db.execute("UPDATE jobs SET retry_at=0")
    assert jobs()[0]["status"] == "failed"

    def denied(*args):
        raise Problem("http_403")

    monkeypatch.setattr(queue, "_extract", denied)
    queue.clear_source("feishu-workspace")
    cs.feishu_workspace_sync("", str(source))
    assert queue.drain()["jobs"][0]["status"] == "denied"

    def clear(*args):
        queue.clear_source("feishu-workspace")
        return "must never reappear"

    monkeypatch.setattr(queue, "_extract", clear)
    queue.clear_source("feishu-workspace")
    cs.feishu_workspace_sync("", str(source))
    assert queue.drain()["jobs"][0]["status"] == "skipped"
    assert not jobs() and not results()


def test_snapshot_and_reader_share_cache_without_packed_payload(
    home, tmp_path, monkeypatch
):
    media.set_multimodal_enabled("wechat", True)
    peer = "wxid_test"
    table = "Msg_" + hashlib.md5(peer.encode(), usedforsecurity=False).hexdigest()
    base = tmp_path / "snapshot"
    (base / "message").mkdir(parents=True)
    shard = base / "message/message_0.db"
    with closing(sqlite3.connect(shard)) as db, db:
        db.execute(
            f"CREATE TABLE {table}(local_id,server_id,create_time,local_type,message_content,compress_content,packed_info_data)"
        )
        db.execute(f"INSERT INTO {table} VALUES(1,99,?,3,'<msg/>',NULL,NULL)", (STAMP,))
    (base / "media" / table).mkdir(parents=True)
    (base / "media" / table / "99.png").write_bytes(RAW)
    monkeypatch.setenv("ODDOT_WECHAT_DECRYPTED_DIR", str(base))
    ref = {
        "base": str(base),
        "shard": "message_0.db",
        "table": table,
        "peer": peer,
        "server": 99,
        "local": 1,
        "time": STAMP,
    }
    msg = {
        "local_type": 3,
        "content": "<msg><img aeskey='PRIVATE'/></msg>",
        "packed": "PRIVATE",
    }
    with closing(wechat_media.QueuedMedia("wechat")) as reader:
        assert (
            wechat_content._snapshot({"message": msg, "ref": ref}, reader) == "[图片]"
        )
    assert (
        len(jobs()) == 1
        and jobs()[0]["scope_key"] == "direct:id:" + peer
        and "PRIVATE" not in str(jobs())
    )
    monkeypatch.setattr(content, "NATIVE", Path(__file__))
    monkeypatch.setattr(content, "extract", lambda *a, **kw: "receipt")
    assert queue.drain()["status"]["staged_results"] == 1
    assert not queue.get_committed_text("wechat", jobs()[0]["source_ref"])
    queue.commit_batch()
    response = wechat_local._rows(
        [
            {
                **msg,
                "session": peer,
                "create_time": STAMP,
                "server_id": 99,
                "local_id": 1,
                "shard": "message_0.db",
                "mediaPath": "/never/follow",
            }
        ],
        10,
    )
    assert "receipt" in response["rows"][0]["body"]
    assert len(jobs()) == 1 and jobs()[0]["attempts"] == 1


def _document(path, source="wechat-export", ref="wx:123"):
    loc = wechat_media.DirectoryMediaLoader(path.parent).locator(path.name)
    return queue.enqueue(
        source,
        ref,
        "document",
        "file",
        loc,
        STAMP * 1000,
        scope_key="direct:id:wxid_A" if source == "wechat-export" else "",
    )


def test_status_only_immutable_replacement_and_legacy_batch(home, tmp_path):
    source = "wechat-export"
    media.set_multimodal_enabled(source, True)
    media.set_multimodal_enabled("feishu-workspace", True)
    assert queue.get_committed_text(source, "wx:123") is None
    assert not queue.queue_path().exists()
    path = tmp_path / "内部备忘.md"
    path.write_text("first")
    first = _document(path)
    assert first == {
        "job_id": jobs()[0]["job_id"],
        "status": "pending",
        "pack": "document",
    }
    raw = jobs()[0]["locator_json"]
    assert "内部备忘" in raw
    canonical = json.dumps(
        json.loads(raw), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    identity = "\0".join(
        (source, "wx:123", "document", hashlib.sha256(canonical.encode()).hexdigest())
    )
    assert hashlib.sha256(identity.encode()).hexdigest()[:32] == first["job_id"]
    queue.drain()
    assert _document(path) == {**first, "status": "done"}
    assert not results() and results(staged=True)[0]["extracted_text"] == "first"
    assert not queue.get_committed_text(source, "wx:123")
    assert queue.commit_batch() == {"batch_id": 1, "committed": 1}
    published = results()
    assert queue.get_committed_text(source, "wx:123", "document") == "first"
    assert _document(path) == {**first, "status": "done"}
    path.write_text("second version")
    changed = _document(path)
    assert changed["job_id"] != first["job_id"]
    assert results() == published and generation(source) == 1
    queue.drain()
    assert results() == published and generation(source) == 1
    assert queue.get_committed_text(source, "wx:123") == "first"
    assert results(staged=True)[0]["extracted_text"] == "second version"
    with closing(queue.connect()) as db:
        db.execute("""INSERT INTO results(source,source_ref,pack,media_kind,message_time_ms,
            content_hash,extracted_text,created_at) VALUES('feishu-workspace','legacy','ocr',
            'image',123,'hash','legacy text',1000)""")
    assert not queue.get_committed_text("feishu-workspace", "legacy")
    assert queue.status()["staged_results"] == 2
    assert queue.commit_batch() == {"batch_id": 2, "committed": 2}
    assert queue.get_committed_text(source, "wx:123") == "second version"
    assert queue.get_committed_text("feishu-workspace", "legacy") == "legacy text"
    assert generation(source) == 2 and generation("feishu-workspace") == 1
    assert len({r["committed_at"] for r in results()}) == 1
    assert not results(staged=True) and queue.status()["staged_results"] == 0
    assert queue.commit_batch() == {"batch_id": 2, "committed": 0}
    assert generation(source) == 2
    path.write_text("third")
    _document(path)
    queue.drain()
    assert queue.clear_source(source) == {"jobs": 1, "results": 1, "staged_results": 1}
    assert generation(source) == 3 and generation("feishu-workspace") == 1
    assert not results(staged=True) and not queue.get_committed_text(source, "wx:123")


def test_failed_commit_rolls_back_updates_and_generation(home, tmp_path):
    media.set_multimodal_enabled("wechat-export", True)
    path = tmp_path / "note.md"
    for text in ("old", "replacement"):
        path.write_text(text)
        _document(path)
        queue.drain()
        if text == "old":
            queue.commit_batch()
    with closing(queue.connect()) as db:
        db.execute("""CREATE TRIGGER reject_generation BEFORE UPDATE ON meta
            WHEN NEW.key LIKE 'source_gen:%' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        queue.commit_batch()
    assert results()[0]["extracted_text"] == "old"
    assert results(staged=True)[0]["extracted_text"] == "replacement"
    assert queue.status()["last_batch_id"] == generation("wechat-export") == 1


def test_feishu_stages_only_after_success_and_rebind_revokes(home, monkeypatch):
    media.set_multimodal_enabled("feishu", True)
    api = MediaAPI()
    api.items = [api.items[3]]
    connector = FeishuConnector(home / "feishu", api)
    connector.bind(include=["oc_a"])
    monkeypatch.setattr("oddot_connectors.feishu.sync.OfficialCLI", lambda _: api)
    with monkeypatch.context() as patch:

        def fail(*args):
            raise Problem("invalid_history")

        patch.setattr("oddot_connectors.feishu.sync.supplement", fail)
        with pytest.raises(Problem, match="invalid_history"):
            connector.sync()
    assert not queue.queue_path().exists()
    connector.sync(full=True)
    assert queue.drain()["status"]["staged_results"] == 1
    for published in (False, True):
        if published:
            queue.commit_batch()
        connector.sync(full=True)
        with closing(sqlite3.connect(connector.db)) as db:
            assert (
                db.execute("SELECT text FROM messages WHERE id='d'").fetchone()[0]
                == "[附件] notes.txt"
            )
            assert not db.execute(
                "SELECT 1 FROM quotes WHERE text LIKE '%说明书%'"
            ).fetchone()
        assert bool(queue.get_committed_text("feishu", "d")) is published
    assert len(api.downloads) == 1
    connector.bind(include=["oc_b"])
    assert not jobs() and not results() and generation("feishu") == 2


def test_adhoc_cli_and_search_do_not_touch_the_queue(
    home, tmp_path, monkeypatch, capsys
):
    import io
    from types import SimpleNamespace

    media.set_multimodal_enabled("wechat", True)
    media.set_multimodal_enabled("wechat-export", True)
    (tmp_path / "file.md").write_text("Never persist this")
    file = tmp_path / "record.jsonl"
    file.write_text(
        json.dumps(
            {
                "timestamp": STAMP,
                "type": "file",
                "path": "file.md",
                "chat_id": "wxid_blocked",
                "chat": "Blocked",
            }
        )
    )
    for action in ("probe", "read"):
        assert wechat.main([action, str(file)]) == 0
        assert "Never persist" not in capsys.readouterr().out
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"archive": str(file), "term": "Never"}))
    )
    assert not wechat_content.main()["rows"]
    # Some standalone distributions omit the optional ChatLab DB reader.
    monkeypatch.setitem(
        sys.modules,
        "oddot_connectors.wechat_db",
        SimpleNamespace(daily=lambda *args, **kw: {}),
    )
    assert wechat.main(["db", str(file), "--peer", "wxid_blocked"]) == 0
    assert not queue.queue_path().exists()


@pytest.mark.parametrize("source", ["wechat-export", "feishu-workspace"])
def test_snapshot_acceptance_prunes_only_after_validation_and_storage(
    home, tmp_path, monkeypatch, source
):
    import io

    media.set_multimodal_enabled(source, True)
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "secret.pdf").write_bytes(RAW)
    (folder / "secret.jpg").write_bytes(RAW)
    (folder / "feishu-slide.jpg").write_bytes(RAW)
    (folder / "doc-notes.pdf").write_bytes(RAW)
    (folder / "attached.png").write_bytes(RAW)
    file = folder / "messages.jsonl"
    if source == "wechat-export":
        row = {
            "chat": "Room",
            "groupId": "12345",
            "type": "image",
            "timestamp": STAMP,
            "path": "attached.png",
        }
        other = {
            "chat": "Personal",
            "chat_type": "direct",
            "type": "image",
            "timestamp": STAMP + 1,
            "path": "attached.png",
        }
        read = lambda: cs.archive(folder)
    else:
        row = {
            "title": "A",
            "kind": "doc",
            "id": "a",
            "attachments": [{"path": "attached.png"}],
        }
        other = {"title": "B", "kind": "doc", "id": "b"}
        read = lambda: cs.feishu_workspace_sync("", str(folder))
    file.write_text(json.dumps(row) + "\n" + json.dumps(other))
    broken = folder / "z.jsonl"
    broken.write_text("{")
    with pytest.raises((ValueError, cs.Failure)):
        read()
    assert not queue.queue_path().exists()
    broken.unlink()
    with monkeypatch.context() as patch:
        request = {"kind": source, "scope": str(folder), "root": str(home)}
        patch.setattr(sys, "stdin", io.StringIO(json.dumps(request)))
        patch.setattr(sys, "path", list(sys.path))

        def failed_save(*args, **kwargs):
            raise cs.Failure("save")

        patch.setattr(cs, "commit", failed_save)
        with pytest.raises(cs.Failure, match="save"):
            cs.main()
    assert not queue.queue_path().exists()
    read()
    if source == "wechat-export":
        assert {j["scope_key"] for j in jobs()} == {
            "group:id:12345",
            "direct:name:Personal",
        }
    else:
        assert {Path(json.loads(j["locator_json"])["path"]).name for j in jobs()} == {
            "feishu-slide.jpg",
            "doc-notes.pdf",
            "attached.png",
        }
    monkeypatch.setattr(queue, "_extract", lambda *args: "approved")
    queue.drain(limit=5)
    queue.commit_batch()
    before = results()
    assert generation(source) == 1 and len(before) == len(jobs()) > 1
    broken.write_text("{")
    with pytest.raises((ValueError, cs.Failure)):
        read()
    assert results() == before and generation(source) == 1
    broken.unlink()
    file.write_text(json.dumps(other))
    read()
    assert generation(source) == 2 and len(results()) == len(jobs()) == len(before) - 1
    assert all("approved" not in r[4] for r in read())
    assert generation(source) == 2


def test_export_committed_text_never_persists_in_events_or_replies(
    home, tmp_path, monkeypatch, capsys
):
    import io

    media.set_multimodal_enabled("wechat-export", True)
    (tmp_path / "note.md").write_text("Only in media results")
    path = tmp_path / "chat.json"
    path.write_text(
        json.dumps(
            {
                "chatlab": {"version": "1"},
                "meta": {"platform": "wechat", "name": "Team", "groupId": "r@chatroom"},
                "messages": [
                    {
                        "type": 4,
                        "timestamp": STAMP,
                        "platformMessageId": "one",
                        "path": "note.md",
                        "fileName": "note.md",
                    },
                    {
                        "type": 25,
                        "timestamp": STAMP + 1,
                        "platformMessageId": "two",
                        "replyToMessageId": "one",
                        "content": "reply",
                    },
                ],
            }
        )
    )
    request = {"kind": "wechat-export", "scope": str(path), "root": str(home)}
    monkeypatch.setattr(sys, "path", list(sys.path))

    def run():
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(request)))
        cs.main()
        assert json.loads(capsys.readouterr().out)["count"] == 2
        with closing(sqlite3.connect(home / "wechat-export/snapshot.sqlite3")) as db:
            return db.execute("SELECT id,body FROM events ORDER BY ts").fetchall()

    original = run()
    assert "引用" in original[1][1] and "Only in media results" not in str(original)
    assert jobs()[0]["scope_key"] == "group:id:r@chatroom"
    queue.drain()
    assert run() == original
    queue.commit_batch()
    assert (
        queue.get_committed_text("wechat-export", original[0][0])
        == "Only in media results"
    )
    assert run() == original
    media.set_multimodal_enabled("wechat-export", False)
    assert run() == original


def test_skipped_recovers_on_pack_install_and_reenable(home, tmp_path):
    source = "wechat-export"
    path = tmp_path / "test.md"
    path.write_text("back again")
    _document(path)
    assert queue.drain()["jobs"][0]["status"] == "skipped"
    manifest = home / "oddot/media-v1/document.json"
    saved = manifest.read_bytes()
    manifest.unlink()
    media.set_multimodal_enabled(source, True)
    assert queue.drain()["processed"] == 0
    manifest.write_bytes(saved)
    assert queue.drain()["jobs"][0]["status"] == "done"
    assert jobs()[0]["attempts"] == 1
    media.set_multimodal_enabled(source, False)
    path.write_text("second run")
    _document(path)
    assert queue.drain()["jobs"][0]["status"] == "skipped"
    cli(home, "set-enabled", "--source", source, "--enabled", "true")
    assert jobs()[0]["status"] == "pending"
    assert queue.drain()["jobs"][0]["status"] == "done"


def test_snapshot_reads_packed_transcript_only_at_drain_and_rejects_removed_parent(
    home, tmp_path
):
    media.set_multimodal_enabled("wechat", True)
    peer = "room@chatroom"
    table = "Msg_" + hashlib.md5(peer.encode(), usedforsecurity=False).hexdigest()
    shard = tmp_path / "snapshot/message/message_2.db"
    shard.parent.mkdir(parents=True)
    with closing(sqlite3.connect(shard)) as db, db:
        db.execute(
            f"CREATE TABLE {table}(local_id,server_id,create_time,local_type,message_content,compress_content,packed_info_data)"
        )
        db.executemany(
            f"INSERT INTO {table} VALUES(?,?,?,34,NULL,NULL,NULL)",
            [(1, 101, STAMP), (2, 102, STAMP)],
        )
    with closing(wechat_media.QueuedMedia("wechat")) as reader:
        for i in (1, 2):
            ref = {
                "base": str(shard.parent.parent),
                "shard": shard.name,
                "peer": peer,
                "table": table,
                "local": i,
                "server": 100 + i,
                "time": STAMP,
                "content": "PRIVATE",
                "packed": "RFVNTVk=",
            }
            msg = {"local_type": 34, "content": "<msg/>", "packed": "RFVNTVk="}
            assert (
                wechat_content._snapshot({"ref": ref, "message": msg}, reader)
                == "[语音]"
            )
    assert len(jobs()) == 2
    assert all(j["scope_key"] == "group:id:room@chatroom" for j in jobs())
    assert all(
        set(json.loads(j["locator_json"]))
        == {
            "kind",
            "base",
            "shard",
            "peer",
            "table",
            "local",
            "server",
            "time",
            "local_type",
        }
        for j in jobs()
    )
    assert "RFVNTVk=" not in str(jobs()) and "PRIVATE" not in str(jobs())
    for field in (
        "packed",
        "content",
        "message_content",
        "compress_content",
        "packed_info_data",
    ):
        with pytest.raises(ValueError, match="invalid_locator"):
            queue.enqueue(
                "wechat",
                "rejected",
                "transcribe",
                "audio",
                {**json.loads(jobs()[0]["locator_json"]), field: "RFVNTVk="},
                STAMP * 1000,
            )
    assert len(jobs()) == 2
    with closing(sqlite3.connect(shard)) as db, db:
        db.execute(
            f"UPDATE {table} SET packed_info_data=? WHERE local_id=1",
            (b"\x2a\x09\x12\x07orchard",),
        )
        db.execute(f"DELETE FROM {table} WHERE local_id=2")
    before = shard.read_bytes()
    assert [job["status"] for job in queue.drain(limit=2)["jobs"]] == ["done", "denied"]
    assert results(staged=True)[0]["extracted_text"] == "orchard"
    assert shard.read_bytes() == before and list(shard.parent.iterdir()) == [shard]

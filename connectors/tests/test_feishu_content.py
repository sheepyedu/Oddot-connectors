"""Only synthetic chat data, exports and loopback filter fixtures."""

import io
import json
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from oddot_connectors import media, media_queue
from oddot_connectors.feishu import FeishuConnector, Problem, UserTokenHTTP, content
from oddot_connectors.feishu.transport import MAX_RESOURCE, OfficialCLI
from test_batch_a1_personal_office import KITS_DIR, a1, cs
from test_feishu import Fake
from test_hooks_filter import gateway as filter_server  # noqa: F401


def message(mid, kind, fields, **kwargs):
    return {
        "message_id": mid,
        "chat_id": "oc_a",
        "sender": {"id": "ou_other"},
        "msg_type": kind,
        "body": {"content": json.dumps(fields)},
        "create_time": "1797652800000",
        **kwargs,
    }


class MediaAPI(Fake):
    def __init__(self):
        super().__init__()
        self.downloads = []
        self.items = [
            message("a", "audio", {"file_key": "file_a", "duration": 7000}),
            message("b", "image", {"image_key": "img_b"}),
            message("c", "media", {"file_key": "file_c", "file_name": "demo.mp4"}),
            message("d", "file", {"file_key": "file_d", "file_name": "notes.txt"}),
            message(
                "e",
                "interactive",
                {
                    "header": {"title": {"tag": "plain_text", "content": "评审卡片"}},
                    "body": {
                        "elements": [
                            {"tag": "markdown", "content": "评审通过"},
                            {"tag": "button", "value": {"text": "HIDDEN"}},
                        ]
                    },
                },
            ),
            message("f", "merge_forward", {}),
        ]

    def get(self, path, **params):
        if path == "messages":
            return {"items": self.items}
        if path == "messages/f":
            return {
                "items": [
                    self.items[-1],
                    message(
                        "q",
                        "interactive",
                        {"elements": [{"text": "报价确认"}]},
                        upper_message_id="f",
                    ),
                    message("x", "text", {"text": "HIDDEN"}, upper_message_id="other"),
                    message(
                        "y",
                        "text",
                        {"text": "HIDDEN"},
                        upper_message_id="f",
                        deleted=True,
                    ),
                ]
            }
        return super().get(path, **params)

    def resource(self, mid, key, kind):
        self.downloads.append((mid, key, kind))
        return (mid + " fixture" if mid != "d" else "说明书 password=HIDDEN").encode()


def test_enrichment_is_gated_cached_and_revoked(tmp_path, monkeypatch, request):
    gateway = request.getfixturevalue("filter_server")
    api = MediaAPI()
    gateway.configure("feishu")
    c = FeishuConnector(tmp_path / "feishu", api)
    c.bind(include=["oc_a"])
    media.set_multimodal_enabled("feishu", True)
    monkeypatch.setattr("oddot_connectors.feishu.sync.OfficialCLI", lambda _: api)
    monkeypatch.setattr(content, "NATIVE", Path(__file__))

    def local(args, *, cwd, timeout, **kwargs):
        kind, path = args[1], Path(args[2])
        assert path.parent == Path(cwd) and path.is_file() and not path.is_symlink()
        assert path.name == "input" and timeout <= 20
        if kind == "audio" and path.read_bytes().startswith(b"c "):
            return subprocess.CompletedProcess(args, 0, stdout=b"")
        text = {"audio": "语音转写", "image": "截图识别", "video": "视频关键帧"}[kind]
        return subprocess.CompletedProcess(args, 0, stdout=text.encode())

    monkeypatch.setattr(content.subprocess, "run", local)
    assert c.sync()["new"] == 6
    assert not api.downloads
    assert media_queue.drain(limit=4)["status"]["staged_results"] == 4
    media_queue.commit_batch()
    assert c.sync(full=True)["new"] == 0
    assert api.downloads == [
        ("a", "file_a", "file"),
        ("b", "img_b", "image"),
        ("c", "file_c", "file"),
        ("d", "file_d", "file"),
    ]
    payload = json.dumps(gateway.calls, ensure_ascii=False)
    for mid, term in zip("abcd", ("语音转写", "截图识别", "视频关键帧", "说明书")):
        assert term in payload and not c.search(keyword=term)
        assert term in media_queue.get_committed_text("feishu", mid)
    for term in (
        "评审卡片",
        "评审通过",
        "报价确认",
    ):
        assert term in payload and len(c.search(keyword=term)) == 1
    assert "HIDDEN" not in payload and "file_a" not in payload
    assert (
        c.search(keyword="报价确认")[0]["forwarded_quotes"][0]["text"]
        == "[卡片] 报价确认"
    )
    assert not c.search(keyword="HIDDEN")
    count = len(gateway.calls)
    assert c.sync(full=True)["new"] == 0
    assert len(gateway.calls) == count and len(api.downloads) == 4
    gateway.configure("feishu", policy_version="next")
    gateway.decide = lambda row: row["id"] not in ("c", "q")
    c.sync(full=True)
    assert not c.search(keyword="视频关键帧") and not c.search(keyword="报价确认")
    assert not media_queue.get_committed_text("feishu", "c")
    api.items[0]["deleted"] = True
    c.sync()
    assert not c.search(keyword="语音转写")


def test_bounded_resource_routes_and_cli(tmp_path, monkeypatch):
    api = UserTokenHTTP("cli", lambda: "fixture")
    api._token = "fixture"
    requests = []

    def respond(req, timeout):
        assert req.get_method() == "GET" and timeout <= 15
        requests.append(req.full_url)
        return io.BytesIO(b"x" * (MAX_RESOURCE + 1))

    api._open = respond
    with pytest.raises(Problem, match="response_size"):
        api.resource("a", "img_a", "image")
    assert requests == [
        "https://open.feishu.cn/open-apis/im/v1/messages/a/resources/img_a?type=image"
    ]
    for key in ("../example", "img/other", "http://invalid", "", "a?" + "b" * 500):
        with pytest.raises(Problem, match="unsupported_route"):
            api.resource("a", key, "image")
    assert len(requests) == 1

    def cli(args, cwd, **kwargs):
        assert "GET" in args and "--output" in args
        (Path(cwd) / "resource.bin").symlink_to(tmp_path / "private")
        return subprocess.CompletedProcess(args, 0)

    (tmp_path / "private").write_text("HIDDEN")
    monkeypatch.setattr(subprocess, "run", cli)
    with pytest.raises(OSError):
        OfficialCLI(tmp_path).resource("m", "file_m", "file")


def test_fallback_and_office_attachment(tmp_path, monkeypatch):
    api = MediaAPI()
    api.items[1]["body"]["content"] = json.dumps(
        {"image_key": "img_b", "file_size": MAX_RESOURCE + 1}
    )
    api.items[2]["body"]["content"] = json.dumps(
        {"file_key": "file_c", "file_name": "../demo.mp4", "duration": 5000}
    )
    monkeypatch.setattr(content, "NATIVE", tmp_path / "missing")
    c = FeishuConnector(tmp_path, api)
    c.bind(include=["oc_a"])
    c.sync()
    assert c.search(keyword="语音")[0]["text"] == "[语音] 7000 ms"
    assert c.search(keyword="图片") and all(mid != "b" for mid, _, _ in api.downloads)
    assert c.search(keyword="demo.mp4") and not (tmp_path / "demo.mp4").exists()
    assert not api.downloads and c.search(keyword="notes.txt")
    reader = content.Enrichment(api)
    assert "说明书" in reader.render(api.items[3])

    def timed_out(*args):
        raise subprocess.TimeoutExpired("read", 1)

    reader.resource = timed_out
    assert reader.render(api.items[0]) == "[语音] 7000 ms"
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("word/document.xml", "<body><t>验收清单</t></body>")
        z.writestr("../outside", "HIDDEN")
    assert content.extract(raw.getvalue(), "file", ".docx") == "验收清单"


def test_api_docx_wiki_minutes_and_vc():
    requests = []
    stamp = "1797652800000"

    def respond(uri, headers, body, method):
        u = urlsplit(uri)
        assert method == "GET" and not body and u.netloc == "open.larksuite.com"
        assert headers["Authorization"] == "Bearer dummy-read"
        path = u.path.removeprefix("/open-apis")
        requests.append(path)
        if path == "/wiki/v2/spaces/get_node":
            assert parse_qs(u.query) == {"token": ["NodeA"]}
            data = {
                "node": {
                    "obj_type": "docx",
                    "obj_token": "WikiDoc",
                    "title": "知识库",
                    "obj_edit_time": stamp,
                }
            }
        elif path == "/docx/v1/documents/DocA":
            data = {"document": {"document_id": "DocA", "title": "文档"}}
        elif path.endswith("/raw_content"):
            data = {"content": "正文-" + path.split("/")[-2]}
        elif path == "/minutes/v1/minutes/MinuteB":
            data = {"minute": {"title": "妙记", "create_time": stamp}}
        elif path.endswith("/artifacts"):
            data = {"summary": "上市纪要", "minute_todos": [{"content": "寄出样本"}]}
        elif path.endswith("/transcript"):
            assert parse_qs(u.query)["file_format"] == ["txt"]
            return (
                200,
                {"Content-Type": "text/plain"},
                ("发言" * 6000 + "逐字稿末尾").encode(),
            )
        elif path == "/vc/v1/meetings/123" and u.query:
            assert parse_qs(u.query) == {"query_mode": ["1"]}
            data = {
                "related_artifacts": {
                    "note_doc_token": "Notes",
                    "verbatim_doc_token": "Verbatim",
                }
            }
        elif path == "/vc/v1/meetings/123":
            data = {
                "meeting": {
                    "id": "123",
                    "topic": "视频会议",
                    "start_time": "1797652800",
                    "status": 3,
                }
            }
        else:
            raise AssertionError(path)
        return 200, {}, json.dumps({"code": 0, "data": data}).encode()

    scope = "tenant=org|lark,docx=DocA,wiki=NodeA,minutes=MinuteB,vc=123"
    rows = cs.feishu_workspace_sync("dummy-read", scope, transport_raw=respond)
    assert "/drive/v1/files" not in requests
    assert len(rows) == len({r[0] for r in rows})
    assert all(r[2] is None and len(r[4]) <= 1500 for r in rows)
    for term in (
        "正文-DocA",
        "正文-WikiDoc",
        "上市纪要",
        "寄出样本",
        "逐字稿末尾",
        "正文-Notes",
        "正文-Verbatim",
    ):
        assert sum(term in r[4] for r in rows) == 1
    assert [r[0] for r in rows] == [
        r[0]
        for r in a1.feishu_workspace_sync(
            cs, "dummy-read", scope, transport_raw=respond
        )
    ]


def test_partial_scope_auth_and_untrusted_paths(tmp_path):
    def respond(uri, headers, body, method):
        if uri.endswith("/artifacts") or "/transcript?" in uri:
            return 403, {}, b"HIDDEN"
        if "/minutes/" in uri:
            return 200, {}, b'{"data":{"minute":{"title":"Allowed"}}}'
        raise AssertionError(uri)

    rows = cs.feishu_workspace_sync("dummy-read", "minutes=ABC", transport_raw=respond)
    assert "Allowed" in rows[0][3] and "HIDDEN" not in str(rows)
    assert any("warning" in r[0] for r in rows)
    with pytest.raises(cs.Failure, match="auth"):
        cs.feishu_workspace_sync(
            "dummy-read", "vc=123", transport_raw=lambda *_: (401, {}, b"HIDDEN")
        )
    with pytest.raises(cs.Failure, match="scope"):
        cs.feishu_workspace_sync("dummy-read", "wiki=abc?secret", transport_raw=respond)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "input.json").write_text('{"raw_content":"HIDDEN"}')
    (tmp_path / "alias").symlink_to(outside, target_is_directory=True)
    with pytest.raises(cs.Failure):
        cs.feishu_workspace_sync("", str(tmp_path / "alias/input.json"))


def test_workspace_export_and_gateway(tmp_path, monkeypatch, request, capsys):
    gateway = request.getfixturevalue("filter_server")
    source = tmp_path / "fixture.json"
    source.write_text(
        json.dumps(
            {
                "tenant_key": "org",
                "wiki": [
                    {"node_token": "one", "raw_content": "长文" * 2000},
                    {"node_token": "one", "raw_content": "更新 password=HIDDEN"},
                ],
                "minutes": [
                    {
                        "minute_token": "two",
                        "artifacts": {
                            "summary": "讨论结论",
                            "transcript_file": "/not-read",
                        },
                    },
                ],
                "meetings": [
                    {
                        "meeting_id": "three",
                        "start_time": "1797652800",
                        "transcript": [{"speaker": "甲", "text": "禁止入库"}],
                    },
                ],
            }
        )
    )
    rows = cs.feishu_workspace_sync("", str(source))
    assert len(rows) == 3 and "HIDDEN" not in str(rows) and "not-read" not in str(rows)
    assert not any(":part:" in r[0] for r in rows)
    assert "更新" in str(rows) and "讨论结论" in str(rows)
    gateway.configure("feishu-workspace")
    gateway.decide = lambda row: "禁止入库" not in row["payload"]["body"]
    target = tmp_path / "stage"
    data = {
        "scope": str(source),
        "kind": "feishu-workspace",
        "filterRoot": str(tmp_path),
        "root": str(target),
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    monkeypatch.setattr(sys, "path", list(sys.path))
    cs.main()
    assert json.loads(capsys.readouterr().out)["count"] == 2
    with closing(sqlite3.connect(target / "feishu-workspace/snapshot.sqlite3")) as db:
        assert len(db.execute("SELECT * FROM events").fetchall()) == 2
    gateway.configure("feishu-workspace", policy_version="deny")
    gateway.status = 503
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    with pytest.raises(cs.Failure, match="filter_unavailable"):
        cs.main()
    assert "禁止入库" not in (
        target / "feishu-workspace/snapshot.sqlite3"
    ).read_bytes().decode(errors="ignore")


def test_opt_in_embedded_images_and_local_recordings(tmp_path, monkeypatch):
    def analyze(raw, kind, suffix, **kwargs):
        assert raw in (b"synthetic", b"synthetic2")
        return {"image": "图中单价", "audio": "录音转写", "video": "录制画面"}[kind]

    monkeypatch.setattr(content, "extract", analyze)
    media.set_multimodal_enabled("feishu-workspace", True)
    monkeypatch.setattr(media_queue, "_drive_media", lambda loc, home: b"synthetic")
    calls = []

    def respond(uri, headers, body, method):
        assert method == "GET" and not body
        calls.append(uri)
        if uri.endswith("/raw_content"):
            return 200, {}, b'{"data":{"content":"Body"}}'
        if "/blocks?" in uri:
            return (
                200,
                {},
                b'{"data":{"items":[{"image":{"token":"A"}},{"image":{"token":"../bad"}}]}}',
            )
        if uri.endswith("/drive/v1/medias/A/download"):
            return 200, {}, b"synthetic"
        assert uri.endswith("/docx/v1/documents/D")
        return 200, {}, b'{"data":{"document":{"document_id":"D"}}}'

    rows = cs.feishu_workspace_sync(
        "dummy-read", "docx=D,images", transport_raw=respond
    )
    assert "Body" in rows[0][4] and len(calls) == 3
    assert all("/download" not in uri for uri in calls)
    assert media_queue.drain()["status"]["staged_results"] == 1
    media_queue.commit_batch()
    assert media_queue.get_committed_text("feishu-workspace", rows[0][0] + ":attachment:0") == "图中单价"
    (tmp_path / "minutes-demo.m4a").write_bytes(b"synthetic")
    (tmp_path / "vc-demo.mp4").write_bytes(b"synthetic2")
    (tmp_path / "unrelated.mp4").write_bytes(b"must not be opened")
    (tmp_path / "vc-symlink.mp4").symlink_to(tmp_path / "unrelated.mp4")
    rows = cs.feishu_workspace_sync("", str(tmp_path))
    assert len(rows) == 2 and "录音转写" not in str(rows) and "录制画面" not in str(rows)
    assert media_queue.drain(limit=10)["status"]["staged_results"] == 2
    media_queue.commit_batch()
    with closing(media_queue.connect()) as db:
        assert {row[0] for row in db.execute("SELECT extracted_text FROM results")} == {
            "录音转写", "录制画面"
        }


def test_kit_preserves_grouped_meetings_and_wiki(tmp_path):
    source = tmp_path / "fixture.json"
    source.write_text(
        json.dumps(
            {
                "wiki": [{"node_token": "one", "raw_content": "节点"}],
                "minutes": [{"minute_token": "two", "summary": "纪要"}],
                "meetings": [{"meeting_id": "three", "topic": "讨论"}],
            }
        )
    )
    kit = next((KITS_DIR / "feishu-workspace").glob("*.command"))
    subprocess.run(
        ["bash", str(kit), str(source)],
        check=True,
        timeout=10,
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "LC_ALL": "en_US.UTF-8"},
    )
    exported = tmp_path / "Documents/Oddot-Imports/feishu-workspace/latest.jsonl"
    rows = cs.feishu_workspace_sync("", str(exported))
    assert (
        len(rows) == 3
        and "讨论" in str(rows)
        and "纪要" in str(rows)
        and "节点" in str(rows)
    )


def test_replay_without_doc_edit_time_and_recording_fallback(tmp_path, monkeypatch):
    def get(uri, headers, body, method):
        assert urlsplit(uri).netloc == "open.feishu.cn" and method == "GET"
        if uri.endswith("/documents/D"):
            data = {"document": {"title": "可见文档"}}
        elif uri.endswith("/D/raw_content"):
            data = {"content": "unchanged"}
        elif uri.endswith("/meetings/123"):
            data = {
                "meeting": {"id": "123", "topic": "会议", "start_time": "1797652800"}
            }
        elif uri.endswith("/meetings/123?query_mode=1"):
            data = {}
        elif uri.endswith("/meetings/123/recording"):
            data = {
                "recording": {
                    "meeting_id": 123,
                    "duration": 60,
                    "url": "https://example.feishu.cn/minutes/RecordA?signature=HIDDEN",
                }
            }
        elif uri.endswith("/minutes/RecordA/artifacts"):
            data = {"transcript": "录制逐字稿"}
        else:
            raise AssertionError(uri)
        return 200, {}, json.dumps({"data": data}).encode()

    args = cs, "dummy-read", "docx=D,vc=123"
    monkeypatch.setattr(a1, "_now_iso", lambda: "2026-12-19T00:00:00Z")
    first = a1.feishu_workspace_sync(*args, transport_raw=get)
    assert "录制逐字稿" in str(first) and "HIDDEN" not in str(first)
    cs.commit(tmp_path, first)
    monkeypatch.setattr(a1, "_now_iso", lambda: "2026-12-21T00:00:00Z")
    second = a1.feishu_workspace_sync(
        *args, transport_raw=get, prior_snapshot=tmp_path / "snapshot.sqlite3"
    )
    assert first == second


def test_reject_profile_links_and_unauthorized_resources(tmp_path):
    profile = tmp_path / "account"
    profile.mkdir()
    alias = tmp_path / "other"
    alias.symlink_to(profile, target_is_directory=True)
    with pytest.raises(Problem, match="unsafe_path"):
        FeishuConnector(alias, Fake())
    api = MediaAPI()
    c = FeishuConnector(profile, api)
    c.bind(include=["oc_a"])
    (profile / "messages.sqlite3").symlink_to(tmp_path / "outside")
    with pytest.raises(Problem, match="unsafe_path"):
        c.sync()
    assert not api.downloads and not (tmp_path / "outside").exists()

    def blocked(*args):
        raise Problem("http_403")

    api.resource = blocked
    assert content.Enrichment(api).render(api.items[1]) == "[图片]"


def test_cli_export_and_binary_requests_are_user_get_only(tmp_path):
    cli = tmp_path / "lark-cli"
    cli.write_text("""#!/bin/sh
case "$*" in
  *"--as user"*) ;;
  *) exit 1 ;;
esac
case "$*" in
  *"api GET /open-apis/drive/v1/files"*)
    echo '{"data":{"files":[{"type":"docx","token":"Document","name":"Roadmap"}]}}' ;;
  *"api GET /open-apis/docx/v1/documents/Document/raw_content"*)
    echo '{"data":{"content":"New milestones"}}' ;;
  *"api GET /open-apis/im/v1/messages/om_a/resources/img_a"*"--output resource.bin"*)
    printf 'fixture' >resource.bin ;;
  *) exit 1 ;;
esac
""")
    cli.chmod(0o700)
    assert OfficialCLI(tmp_path).resource("om_a", "img_a", "image") == b"fixture"
    kit = next((KITS_DIR / "feishu-workspace").glob("*.command"))
    subprocess.run(
        ["bash", str(kit)],
        input="1\n",
        text=True,
        timeout=15,
        check=True,
        env={
            "HOME": str(tmp_path),
            "PATH": f"{tmp_path}:/usr/bin:/bin",
            "LC_ALL": "en_US.UTF-8",
        },
    )
    exported = tmp_path / "Documents/Oddot-Imports/feishu-workspace/latest.jsonl"
    rows = cs.feishu_workspace_sync("", str(exported))
    assert len(rows) == 1 and "New milestones" in rows[0][4]


@pytest.fixture(autouse=True)
def installed_media_packs(tmp_path, monkeypatch):
    monkeypatch.setenv("ODDOT_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(media, "installed", lambda *a: set(media.PINS))

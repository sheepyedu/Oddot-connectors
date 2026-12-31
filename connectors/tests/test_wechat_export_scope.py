"""End-to-end plaintext import tests using invented conversations."""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ADAPTER = (
    Path(__file__).resolve().parents[2] / "macOS/Resources/OddotID/connector_sources.py"
)
SCOPE = {"mode": "all", "direct": True, "group": True, "peers": []}


def call(file, **options):
    request = dict(
        kind="wechat-export", scope=str(file), root=str(file.parent), **options
    )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-S", ADAPTER],
        input=json.dumps(request).encode(),
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


def contents(file):
    with sqlite3.connect(file.parent / "wechat-export/snapshot.sqlite3") as db:
        return [row[0] for row in db.execute("SELECT body FROM events ORDER BY ts")]


def test_list_and_filter_export_then_replace_cache(tmp_path):
    file = tmp_path / "bridge.jsonl"
    rows = [
        {"chat_id": "wxid_a", "text": "one"},
        {"chat_id": "wxid_b", "text": "two"},
        {"chat_id": "r@chatroom", "sender": "wxid_a", "text": "room"},
        {"text": "no id"},
    ]
    file.write_text(
        "\n".join(
            json.dumps(dict(id="1", chat="same", timestamp=1797800000 + i, **r))
            for i, r in enumerate(rows)
        )
    )
    metadata = call(file, action="list_chats")
    assert metadata["chats"] == [
        {"id": "id:wxid_a", "name": "same", "kind": "direct"},
        {"id": "id:wxid_b", "name": "same", "kind": "direct"},
        {"id": "id:r@chatroom", "name": "same", "kind": "group"},
        {"id": "name:same", "name": "same", "kind": "unknown"},
    ]
    assert not (tmp_path / "wechat-export").exists()
    assert call(file)["count"] == 4
    allow = {**SCOPE, "mode": "allow", "peers": ["id:wxid_a", "id:r@chatroom"]}
    assert call(file, wechatScope=allow)["count"] == 2
    assert contents(file) == ["one", "room"]
    assert call(file, wechatScope={**allow, "mode": "deny"})["count"] == 2
    assert contents(file) == ["two", "no id"]
    assert call(file, wechatScope={**SCOPE, "group": False})["count"] == 2
    assert contents(file) == ["one", "two"]
    assert call(file, wechatScope={**allow, "direct": False})["count"] == 1
    assert contents(file) == ["room"]
    for invalid in (None, {}, {**allow, "direct": "false"}, {**allow, "mode": "oops"}):
        assert call(file, wechatScope=invalid) == {"error": "wechat_scope"}
        assert contents(file) == ["room"]
    assert call(file, wechatScope={**allow, "peers": []})["count"] == 0
    assert not contents(file)
    assert call(file, wechatScope=allow)["count"] == 2
    file.write_text("")
    assert call(file, wechatScope=allow) == {"error": "empty"}
    assert contents(file) == ["one", "room"]


def test_legacy_csv_titles_and_typed_rows(tmp_path):
    file = tmp_path / "legacy.csv"
    file.write_text(
        "chat,timestamp,text,chat_type\n"
        "Sample,1750000000,a,\nSample,1750000001,b,\n"
        "Design,1750000002,c,group\nDan,1750000003,d,direct\n"
    )
    assert (
        call(file, wechatScope={**SCOPE, "mode": "allow", "peers": ["name:Sample"]})[
            "count"
        ]
        == 2
    )
    assert contents(file) == ["a", "b"]
    assert call(file, wechatScope={**SCOPE, "direct": False})["count"] == 1
    assert contents(file) == ["c"]


@pytest.mark.parametrize("suffix", [".json", ".jsonl"])
def test_chatlab_group_id_not_sender(tmp_path, suffix):
    file = tmp_path / ("log" + suffix)
    header = {
        "chatlab": {"version": "0.0.2"},
        "meta": {"name": "Lab", "ownerId": "myself", "groupId": "g1"},
    }
    msg = {"timestamp": 1797800000, "content": "sample", "sender": "wxid_a"}
    if suffix == ".json":
        file.write_text(json.dumps({**header, "messages": [msg]}))
    else:
        file.write_text(
            json.dumps(dict(_type="header", **header)) + "\n" + json.dumps(msg)
        )
    assert call(file, action="list_chats")["chats"] == [
        {"id": "id:g1", "name": "Lab", "kind": "group"}
    ]
    assert call(file, wechatScope={**SCOPE, "direct": False})["count"] == 1
    assert call(file, wechatScope={**SCOPE, "group": False})["count"] == 0


def test_weflow_media_scope_before_extraction_and_stable_keys(tmp_path, monkeypatch):
    import shutil

    from oddot_connectors import media, media_queue
    target = tmp_path / "oddot/media-v1"
    shutil.copytree(Path(__file__).resolve().parents[1] / "open-platform/media", target)
    monkeypatch.setenv("ODDOT_DATA_HOME", str(tmp_path))
    media.set_multimodal_enabled("wechat-export", True)
    from zipfile import ZipFile

    file = tmp_path / "records.zip"
    messages = [
        {"localType": 34, "voiceText": "voice appointment"},
        {"localType": 3, "ocrText": "concert ticket wxid_hidden"},
        {"localType": 43, "transcript": "video appointment", "caption": "camp"},
        {
            "localType": 49,
            "rawContent": "<msg><appmsg><type>6</type><title>letter.md</title></appmsg></msg>",
            "filePath": "media/letter.md",
        },
        {
            "localType": 49,
            "chat_id": "deny@chatroom",
            "rawContent": "<msg><appmsg><type>6</type><title>excluded</title></appmsg></msg>",
            "filePath": "media/private.md",
        },
        {"localType": 34, "isRecalled": True, "voiceText": "NEVER"},
        {"localType": 47, "content": "NEVER"},
    ]

    def write():
        with ZipFile(file, "w") as z:
            z.writestr(
                "history/chat.json",
                json.dumps(
                    {
                        "talker": {"username": "wxid_a", "nickname": "Studio"},
                        "messages": [
                            {
                                "createTime": 1797800000 + i,
                                "localId": i + 1,
                                "isSend": i % 2,
                                **m,
                            }
                            for i, m in enumerate(messages)
                        ],
                    }
                ),
            )
            z.writestr("history/media/letter.md", "letter contents")
            z.writestr("history/media/private.md", "NEVER")

    write()
    allow = {**SCOPE, "mode": "allow", "peers": ["id:wxid_a"], "group": False}
    assert len(call(file, action="list_chats")["chats"]) == 2
    assert not media_queue.queue_path().exists()
    assert call(file, wechatScope=allow)["count"] == 4
    assert "letter contents" not in str(contents(file))
    assert media_queue.status()["total_pending"] == 1
    assert media_queue.drain()["status"]["staged_results"] == 1
    media_queue.commit_batch()
    assert call(file, wechatScope=allow)["count"] == 4

    def cached():
        with sqlite3.connect(tmp_path / "wechat-export/snapshot.sqlite3") as db:
            return list(
                db.execute("SELECT id, mine, title, body FROM events ORDER BY ts")
            )

    rows = cached()
    assert [r[1] for r in rows] == [0, 1, 0, 1]
    assert all(
        word in str(rows)
        for word in (
            "concert ticket",
            "video appointment",
            "voice appointment",
        )
    )
    assert media_queue.get_committed_text("wechat-export", rows[-1][0]) == "letter contents"
    assert "letter contents" not in str(rows)
    assert all(
        word not in str(rows)
        for word in (
            "NEVER",
            "wxid_",
            "@chatroom",
            "excluded",
            "rawContent",
            "<appmsg>",
        )
    )
    messages[1]["ocrText"] = "better recognition"
    write()
    assert call(file, wechatScope=allow)["count"] == 4
    assert [r[0] for r in rows] == [r[0] for r in cached()]
    assert "better recognition" in cached()[1][3]
    assert call(file, wechatScope={**allow, "peers": []})["count"] == 0
    assert not contents(file)


def test_chatlab_scoped_reply_cannot_cross_chats(tmp_path):
    file = tmp_path / "lab.json"
    file.write_text(
        json.dumps(
            {
                "chatlab": {"version": "0.0.2"},
                "meta": {"name": "Lab", "platform": "wechat"},
                "messages": [
                    {
                        "chat_id": "wxid_a",
                        "type": 0,
                        "content": "NEVER",
                        "timestamp": 1797800000,
                        "platformMessageId": "first",
                    },
                    {
                        "chat_id": "wxid_b",
                        "type": 25,
                        "content": "answer",
                        "timestamp": 1797800001,
                        "replyToMessageId": "first",
                    },
                    {
                        "chat_id": "wxid_b",
                        "type": 2,
                        "content": None,
                        "timestamp": 1797800002,
                        "transcript": "tomorrow",
                        "platformMessageId": "second",
                    },
                    {
                        "chat_id": "wxid_b",
                        "type": 25,
                        "content": "yes",
                        "timestamp": 1797800003,
                        "replyToMessageId": "second",
                    },
                ],
            }
        )
    )
    assert (
        call(file, wechatScope={**SCOPE, "mode": "deny", "peers": ["id:wxid_a"]})[
            "count"
        ]
        == 3
    )
    rows = contents(file)
    assert "NEVER" not in str(rows)
    assert "tomorrow" in rows[-1] and "引用" in rows[-1]


def test_export_does_not_render_when_listing_or_excluded(tmp_path, monkeypatch):
    import runpy

    from oddot_connectors import wechat_content

    file = tmp_path / "weflow.json"
    file.write_text(
        json.dumps(
            {
                "talker": {"username": "group@chatroom", "nickname": "Studio"},
                "messages": [
                    {
                        "createTime": 1750000000,
                        "localType": 3,
                        "mediaPath": "media/i.png",
                    }
                ],
            }
        )
    )

    def unexpected(*args, **kwargs):
        pytest.fail("media must be gated before any rendering")

    monkeypatch.setattr(wechat_content, "render", unexpected)
    archive = runpy.run_path(str(ADAPTER))["archive"]
    assert archive(file, list_chats=True) == [
        {"id": "id:group@chatroom", "name": "Studio", "kind": "group"}
    ]
    assert archive(file, scope={**SCOPE, "group": False}) == []
    assert archive(file, scope={**SCOPE, "mode": "allow", "peers": ["id:other"]}) == []

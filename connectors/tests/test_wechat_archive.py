import json
from zipfile import ZipFile

import pytest

from oddot_connectors.wechat import inspect_file, main

TRANSCRIPT = (
    "·青\n2026年12月18日 23:59\n收到\n第二行\n\n"
    "·白\n2026年12月18日 23:59\n收到\n第二行\n\n"
    "·青\n2026年12月19日 00:02\nmedia/photo.png\n"
)


def test_zip_multiline_media_and_identity(tmp_path):
    p = tmp_path / "chat.zip"
    with ZipFile(p, "w") as z:
        z.writestr("资料/聊天记录.txt", TRANSCRIPT)
        z.writestr("资料/其他.txt", "not the chat")
        z.writestr("资料/media/photo.png", b"placeholder")
    result = inspect_file(p, show=True)
    a, b, c = result["rows"]
    assert a["body"] == b["body"] == "收到\n第二行"
    assert a["sender"] != b["sender"]
    assert a["time"] == "2026-12-18T23:59+08:00"
    assert c["attachment"] == "media/photo.png"
    assert result["known_direction"] == 0
    assert len(list(tmp_path.iterdir())) == 1


def test_probe_and_keyword(tmp_path, capsys):
    p = tmp_path / "chat.txt"
    p.write_text("\ufeff" + TRANSCRIPT.replace("\n", "\r\n"))
    assert main(["probe", str(p)]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["messages"] == 3
    assert "收到" not in output.out and "rows" not in output.out
    rows = inspect_file(p, keyword="收到", offset=1, limit=1, show=True)["rows"]
    assert [r["sequence"] for r in rows] == [2]


@pytest.mark.parametrize("ext", ["json", "jsonl"])
def test_chatlab(tmp_path, ext):
    p = tmp_path / ("archive." + ext)
    header = {
        "chatlab": {"version": "0.0.2"},
        "meta": {"platform": "wechat", "ownerId": "user1", "groupId": "g1"},
    }
    rows = [
        {
            "sender": "user1",
            "accountName": "A",
            "timestamp": 1797670100,
            "type": 0,
            "content": "收到",
            "platformMessageId": "m1",
        },
        {
            "sender": "user2",
            "accountName": "A",
            "timestamp": 1797670120,
            "type": 1,
            "content": None,
            "replyToMessageId": "m1",
        },
    ]
    if ext == "json":
        p.write_text(json.dumps({**header, "messages": rows}))
    else:
        p.write_text(
            "\n".join(
                json.dumps(row)
                for row in [
                    {"_type": "header", **header},
                    {"_type": "member", "platformId": "user1"},
                    *[{"_type": "message", **r} for r in rows],
                ]
            )
        )
    a, b = inspect_file(p, show=True)["rows"]
    assert a["mine"] is True and b["mine"] is False
    assert a["id"] == b["reply_to"] and b["body"] == "[图片] 引用 收到"
    assert a["group_id"] == "g1" and a["precision"] == "second"


@pytest.mark.parametrize(
    "names", [["../bad.txt"], ["a.txt", "b.txt"], ["a/聊天记录.txt", "b/聊天记录.txt"]]
)
def test_invalid_zip(tmp_path, names):
    p = tmp_path / "x.zip"
    with ZipFile(p, "w") as z:
        for name in names:
            z.writestr(name, TRANSCRIPT)
    with pytest.raises(ValueError):
        inspect_file(p)


@pytest.mark.parametrize(
    "name,data",
    [
        ("a.db", "unknown"),
        ("a.txt", "not chat"),
        (
            "a.json",
            '{"chatlab":{"version":"0.0.2"},"meta":{"platform":"qq"},"messages":[]}',
        ),
    ],
)
def test_rejected(tmp_path, capsys, name, data):
    p = tmp_path / name
    p.write_text(data)
    assert main(["read", str(p)]) == 1
    result = capsys.readouterr()
    assert not result.out and "unreadable_archive" in result.err
    assert str(p) not in result.err and data not in result.err


def test_weflow_archive_does_not_follow_host_paths(tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("FORBIDDEN")
    file = tmp_path / "weflow.json"
    file.write_text(
        json.dumps(
            {
                "talker": {"username": "wxid_abc@chatroom", "nickname": "Studio"},
                "messages": [
                    {
                        "createTime": 1750000000,
                        "isSend": 0,
                        "localType": 34,
                        "voiceText": "evening trip",
                    },
                    {
                        "createTime": 1750000001,
                        "isSend": 1,
                        "localType": 49,
                        "filePath": str(outside),
                        "rawContent": "wxid_owner:\n<msg><appmsg><type>6</type><title>plan.md</title></appmsg></msg>",
                    },
                    {
                        "createTime": 1750000002,
                        "localType": 43,
                        "caption": "private wxid_abc@chatroom",
                    },
                ],
            }
        )
    )
    result = inspect_file(file, show=True)
    voice, document, video = result["rows"]
    assert voice["body"] == "[语音] evening trip" and voice["mine"] is False
    assert document["body"] == "[文件] plan.md" and document["mine"] is True
    assert video["mine"] is None
    assert all(
        k not in str(result) for k in ("wxid_", "@chatroom", str(outside), "FORBIDDEN")
    )

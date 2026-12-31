"""Only constructed records, silence and tightly controlled decoder doubles."""

import io
import json
import sqlite3
import stat
import sys
import time
import wave
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from oddot_connectors import wechat_content as content
from oddot_connectors import wechat_media as media
from oddot_connectors.wechat import inspect_file


def silence():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setparams((1, 2, 8000, 0, "NONE", ""))
        writer.writeframes(bytes(16000))
    return buffer.getvalue()


def test_zip_media_and_deduplication(tmp_path, monkeypatch):
    from oddot_connectors import media as shared
    from oddot_connectors import media_queue

    monkeypatch.setenv("ODDOT_DATA_HOME", str(tmp_path / "home"))
    shared.set_multimodal_enabled("wechat", True)
    source = tmp_path / "history.zip"
    rows = [
        (1, "media/i.png", {"ocrText": "poster"}),
        (1, "media/i.png", {}),
        (2, "media/a.wav", {"voiceText": "reservation"}),
        (2, "media/a.wav", {}),
        (3, "media/v.mp4", {"subtitles": "garden"}),
        (4, None, {"fileName": "plan.md", "attachments": [{"path": "media/plan.md"}]}),
        (26, None, {"forwardedMessages": [{"content": "meeting"}]}),
        (5, "sticker", {}),
        (81, "withdrawn", {}),
    ]
    transcript = {
        "chatlab": {"version": "0.0.2"},
        "meta": {"platform": "wechat", "name": "wxid_hidden", "groupId": "g@chatroom"},
        "messages": [
            {
                "sender": "wxid_hidden",
                "accountName": "Ada",
                "timestamp": 1770000000 + i,
                "type": kind,
                "content": body,
                **detail,
            }
            for i, (kind, body, detail) in enumerate(rows)
        ],
    }
    with ZipFile(source, "w") as z:
        z.writestr("demo/chat.json", json.dumps(transcript))
        z.writestr("demo/media/a.wav", silence())
        z.writestr("demo/media/i.png", b"\x89PNG\r\n\x1a\nsample")
        z.writestr("demo/media/v.mp4", b"\x00\x00\x00\x20ftypisom")
        z.writestr("demo/media/plan.md", "visit on Sunday")
    calls = []
    monkeypatch.setattr(media, "_tool", lambda name: None)
    monkeypatch.setattr(
        media, "_ocr", lambda data, deadline: calls.append(data) or b"opening time"
    )
    result = inspect_file(source, show=True)
    assert not calls
    inspect_file(source)
    result = inspect_file(source, show=True)
    assert not calls and not media_queue.queue_path().exists()
    text = "\n".join(x["body"] for x in result["rows"])
    assert result["messages"] == 7
    for word in (
        "poster",
        "reservation",
        "garden",
        "meeting",
    ):
        assert word in text
    for word in ("wxid_", "@chatroom", "media/", "withdrawn", "sticker", "opening time", "visit on Sunday"):
        assert word not in json.dumps(result)
    assert set(tmp_path.iterdir()) == {source, tmp_path / "home"}


@pytest.mark.parametrize(
    "raw",
    [
        '<!DOCTYPE msg [<!ENTITY x SYSTEM "file:///outside">]><msg><appmsg><title>&x;</title></appmsg></msg>',
        "<msg><appmsg><title>broken",
        "<msg><appmsg><title>" + "a" * (content.LIMIT + 1) + "</title></appmsg></msg>",
    ],
    ids=["entity", "malformed", "oversize"],
)
def test_unsafe_appmsg_has_no_raw_fallback(raw):
    assert content.render({"local_type": 49, "content": raw}) == "[分享]"


def test_appmsg_allowlist_and_redaction():
    def app(subtype, detail):
        return content.render(
            {
                "localType": (subtype << 32) | 49,
                "rawContent": f"<msg><appmsg><type>{subtype}</type>{detail}</appmsg></msg>",
            }
        )

    assert (
        app(
            57,
            "<title>agreed</title><refermsg><content>Monday wxid_abc</content></refermsg>",
        )
        == "[引用回复] agreed · 引用 Monday ..."
    )
    assert (
        app(
            6,
            "<title>paper.pdf</title><appattach><totallen>75</totallen><aeskey>NEVER</aeskey></appattach>",
        )
        == "[文件] paper.pdf · 75 B"
    )
    assert (
        app(
            5,
            "<title>visit</title><des>expo</des><url>https://invalid/?token=NEVER</url>",
        )
        == "[分享] visit · expo"
    )
    assert (
        app(
            19,
            "<recorditem><![CDATA[<recordinfo><datalist><dataitem><sourcename>A</sourcename><datadesc>Sunday</datadesc></dataitem></datalist></recordinfo>]]></recorditem>",
        )
        == "[合并转发] A · Sunday"
    )
    assert (
        app(33, "<title>coupon</title><des>token=NEVER</des>")
        == "[小程序] coupon · [redacted]"
    )
    assert (
        content.render({"type": 3, "ocr": "code: wxid_a team@chatroom"})
        == "[图片] code: ... ..."
    )
    assert (
        content.render({"type": 34, "transcript": "密钥 NEVER"}) == "[语音] [redacted]"
    )


def test_fixed_snapshot_paths_and_scoped_voice_blob(tmp_path, monkeypatch):
    ref = {
        "table": "Msg_" + "a" * 32,
        "shard": "message_0.db",
        "server": 100,
        "local": 1,
        "time": 1800000000,
        "base": str(tmp_path.resolve()),
        "peer": "p1",
    }
    db = tmp_path / "message/media_0.db"
    db.parent.mkdir()
    with sqlite3.connect(db) as conn:
        conn.executescript("""
          CREATE TABLE Name2Id(user_name);
          INSERT INTO Name2Id VALUES ('p1'), ('p2');
          CREATE TABLE VoiceInfo(chat_name_id,svr_id,local_id,create_time,voice_data);
          INSERT INTO VoiceInfo VALUES(2,100,1,1800000000,X'01');
        """)
        conn.execute("INSERT INTO VoiceInfo VALUES(1,100,1,1800000000,?)", (silence(),))
    before = db.read_bytes()
    monkeypatch.setattr(media, "_tool", lambda name: None)
    assert media.Media().extract("语音", "", ref) == ["1 秒"]
    assert media.snapshot_data("语音", {**ref, "peer": "p3"}) is None
    assert media.snapshot_data("语音", {**ref, "time": 0}) is None
    assert db.read_bytes() == before
    assert list(db.parent.iterdir()) == [db]
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/100.txt").write_text("NEVER")
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / ref["table"]).symlink_to(tmp_path / "outside")
    assert not media.Media().extract("文件", "", ref)
    moved = db.with_suffix(".other")
    db.rename(moved)
    db.symlink_to(moved)
    assert not media.Media().extract("语音", "", ref)


def test_decoder_limits_and_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "_tool", lambda name: None)
    assert not media.Media(lambda _: silence(), seconds=0).extract("语音", "sample.wav")
    assert not media.Media(lambda _: bytes(media.MAX_MEDIA + 1)).extract(
        "语音", "sample.wav"
    )
    assert not media.Media(lambda _: b"RIFF0000WAVE").extract("语音", "sample.wav")
    assert media.Media(lambda _: b"\x02#!SILK_V3").extract("语音", "a.silk") == ["SILK"]
    start = time.monotonic()
    assert not media._run(
        [sys.executable, "-I", "-c", "import time;time.sleep(10)"], b"abc", start + 0.1
    )
    assert time.monotonic() - start < 5
    assert not media._run(
        [sys.executable, "-I", "-c", "print('x'*100)"], b"", time.monotonic() + 2, 32
    )
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "chat.json").write_text("{}")
    (tmp_path / "redirect").symlink_to(outside)
    with pytest.raises(OSError):
        inspect_file(tmp_path / "redirect/chat.json")
    with ZipFile(tmp_path / "links.zip", "w") as z:
        link = ZipInfo("linked.wav")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(link, "../external")
        z.writestr("Chat History.txt", "·Ada\n2026年12月20日 21:00\nlinked.wav")
    with pytest.raises(ValueError, match="unsafe_member"):
        inspect_file(tmp_path / "links.zip")
    with ZipFile(tmp_path / "bomb.zip", "w", ZIP_DEFLATED) as z:
        z.writestr("Chat History.txt", "·Ada\n2026年12月20日 21:00\noversize.txt")
        z.writestr("oversize.txt", "NEVER" * 100000)
    assert "NEVER" not in str(inspect_file(tmp_path / "bomb.zip", show=True))


def test_video_frames_and_silk_transcription_use_pipes(tmp_path, monkeypatch):
    model = tmp_path.resolve() / ".local/share/oddot-wechat-bridge/ggml-base.bin"
    model.parent.mkdir(parents=True)
    model.touch()
    monkeypatch.setattr(Path, "home", lambda: tmp_path.resolve())
    monkeypatch.setattr(media, "_tool", lambda name: name)
    calls = []

    def decode(command, data, deadline, cap=0):
        calls.append(command)
        assert deadline <= time.monotonic() + 10
        if command[0] == "silk_v3_decoder":
            return b"PCM"
        if command[0] == "ffmpeg":
            assert command[command.index("-protocol_whitelist") + 1] == "pipe"
            assert (
                command[command.index("-i") + 1] == "pipe:0" and command[-1] == "pipe:1"
            )
            return b"frame" if "-an" in command else b"audio"
        assert command[0] == "whisper-cli" and data == b"audio"
        return b"spoken"

    monkeypatch.setattr(media, "_run", decode)
    monkeypatch.setattr(media, "_ocr", lambda frame, deadline: b"poster")
    output = media.Media(lambda _: b"0000ftypisom").extract("视频", "test.mp4")
    assert "转写 spoken" in output and "画面文字 poster" in output
    assert len([cmd for cmd in calls if "-frames:v" in cmd]) == 2
    assert "转写 spoken" in media.Media(lambda _: b"#!SILK_V3").extract(
        "语音", "test.silk"
    )
    assert any("s16le" in cmd for cmd in calls)


@pytest.fixture(autouse=True)
def installed_media_packs(monkeypatch):
    from oddot_connectors import media
    monkeypatch.setattr(media, "installed", lambda *a: set(media.PINS))

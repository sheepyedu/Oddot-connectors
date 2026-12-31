"""Project untrusted WeChat records onto bounded, searchable text, without following links."""

import base64
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path

if not __package__:
    # Only the signed app's module directory. The app invokes this with -I -S -B.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oddot_connectors.wechat_media import EXTENSIONS, QueuedMedia

NATIVE = {
    1: "文字",
    3: "图片",
    34: "语音",
    42: "名片",
    43: "视频",
    48: "位置",
    49: "分享",
    62: "视频",
}
CHATLAB = {
    0: "文字",
    1: "图片",
    2: "语音",
    3: "视频",
    4: "文件",
    7: "分享",
    8: "位置",
    24: "分享",
    25: "引用回复",
    26: "合并转发",
    27: "名片",
}
KINDS = {
    "text": "文字",
    "image": "图片",
    "photo": "图片",
    "voice": "语音",
    "audio": "语音",
    "video": "视频",
    "file": "文件",
    "link": "分享",
    "card": "分享",
    "appmsg": "分享",
    "reply": "引用回复",
    "quote": "引用回复",
    "forward": "合并转发",
    "chathistory": "合并转发",
}
SECRET = re.compile(
    r"验证码|校验码|授权码|密码|口令|密钥|verification code|\botp\b|pass(word|code|phrase)|bearer\s+\S|private key|"
    r"(?:token|secret|authorization|api.?key|aeskey|cdn\w*url|cookie|signature)\s*[:=]|"
    r"(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA)[\w-]{8,}",
    re.IGNORECASE,
)
IDENTIFIER = re.compile(
    r"(?:https?://|www\.|file:|data:|mailto:)\S+|[\w-]+@chatroom|(?:wxid_|gh_)[\w-]+|"
    r"[A-Za-z0-9+/=_-]{32,}",
    re.IGNORECASE | re.ASCII,
)
LIMIT = 256 * 1024


def clean(value, length=12000):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value[:LIMIT])
    value = re.sub(
        r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]",
        "",
        value,
    )
    if SECRET.search(value):
        return "[redacted]"
    return IDENTIFIER.sub("...", value).strip()[:length]


def field(obj, *keys):
    for key in keys:
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _xml(value):
    if (
        not value
        or len(value) > LIMIT
        or re.search(r"<!\s*(DOCTYPE|ENTITY)", value, re.IGNORECASE)
    ):
        return None
    try:
        root = ET.fromstring(value)
        if sum(1 for _ in root.iter()) <= 4096:
            return root
    except (ValueError, ET.ParseError):
        pass
    return None


def _plain(value):
    if not isinstance(value, str) or re.search(
        r"<[!?/]?[a-zA-Z]|(?:^|\s)(?:/|\.\./|[A-Za-z]:\\)", value
    ):
        return ""
    return clean(value, 4096)


def _app(app):
    subtype = app.findtext("type")
    kind = {
        "57": "引用回复",
        "19": "合并转发",
        "6": "文件",
        "33": "小程序",
        "36": "小程序",
        "51": "视频号",
    }.get(subtype, "分享")
    parts = [
        app.findtext("title"),
        app.findtext("des"),
        app.findtext("sourcedisplayname"),
        app.findtext("finderFeed/desc"),
    ]
    if kind == "引用回复":
        quoted = app.findtext("refermsg/content") or ""
        if quoted.lstrip().startswith("<"):
            nested = _xml(quoted)
            quoted = nested.findtext(".//appmsg/title") if nested is not None else ""
        if _plain(quoted):
            parts.append("引用 " + _plain(quoted))
    if kind == "合并转发":
        record = app.find("recorditem")
        if record is not None and not len(record):
            record = _xml((record.text or "").strip())
        if record is not None:
            for item in record.findall(".//dataitem")[:32]:
                parts.extend(
                    [
                        item.findtext("sourcename"),
                        item.findtext("datatitle"),
                        item.findtext("datadesc"),
                    ]
                )
    if kind == "文件":
        size = app.findtext("appattach/totallen") or ""
        if re.fullmatch(r"\d{1,12}", size):
            parts.append(size + " B")
    return kind, parts


def _payload(kind, root):
    if root is None:
        return kind, []
    app = root if root.tag == "appmsg" else root.find("appmsg")
    if kind in ("分享", "文件", "引用回复", "合并转发") and app is not None:
        return _app(app)
    tag = {
        "图片": "img",
        "语音": "voicemsg",
        "视频": "videomsg",
        "位置": "location",
        "名片": "msg",
    }.get(kind)
    node = root if root.tag == tag else root.find(tag) if tag else None
    if node is None:
        return kind, []
    parts = [
        node.get(k) or node.findtext(k)
        for k in (
            "transcript",
            "transtext",
            "voicetrans",
            "voicetext",
            "text",
            "ocr",
            "caption",
            "desc",
            "label",
            "poiname",
            "nickname",
        )
    ]
    parts += [
        root.findtext("voicetrans/transtext"),
        root.findtext("voicetrans"),
        root.findtext("transcript"),
        root.findtext("ocr"),
    ]
    ms = node.get("voicelength", "")
    if re.fullmatch(r"\d{1,8}", ms):
        parts.append(f"{int(ms) / 1000:g} 秒")
    seconds = node.get("playlength", "")
    if re.fullmatch(r"\d{1,6}", seconds):
        parts.append(seconds + " 秒")
    width, height = node.get("width", ""), node.get("height", "")
    if re.fullmatch(r"\d{1,5}", width) and re.fullmatch(r"\d{1,5}", height):
        parts.append(width + "×" + height)
    return kind, parts


def kind_of(row, chatlab=False):
    if any(
        str(row.get(k, "")).lower() in ("1", "true", "yes")
        for k in ("recalled", "is_recalled", "isRecalled")
    ):
        return None
    native = row.get("local_type", row.get("localType", row.get("Type")))
    code = native if native is not None else row.get("type", row.get("msgType"))
    if code is None or code == "":
        return "文字"
    if isinstance(code, str) and not code.isdecimal():
        return KINDS.get(code.lower(), code if code in KINDS.values() else None)
    if isinstance(code, str) and len(code) <= 20:
        code = int(code)
    if type(code) is not int:
        return None
    if chatlab and native is None:
        return CHATLAB.get(code)
    if code & 0xFFFFFFFF == 49 and (
            code >> 32 == 6 or str(row.get("SubType", row.get("sub_type", ""))) == "6"):
        return "文件"
    return NATIVE.get(code & 0xFFFFFFFF)


def render(row, *, chatlab=False, media=None, ref=None, quoted="", context=None):
    kind = kind_of(row, chatlab)
    if not kind:
        return ""
    content = field(
        row,
        "text",
        "body",
        "content",
        "message_content",
        "StrContent",
        "内容",
        "parsedContent",
        "snippet",
    )
    if kind == "文字":
        if content.startswith(("<msg", "<appmsg", "<?xml", "<!DOCTYPE")):
            # Legacy bridges may have dropped the type while retaining the envelope.
            doc = _xml(content)
            if doc is None:
                return ""
            for tag, code in (
                ("appmsg", 49),
                ("img", 3),
                ("voicemsg", 34),
                ("videomsg", 43),
            ):
                if doc.tag == tag or doc.find(tag) is not None:
                    return render(
                        {**row, "local_type": code}, media=media, quoted=quoted,
                        ref=ref, context=context,
                    )
            return ""
        text = clean(content)
        if quoted and text:
            return f"[引用回复] {text} · 引用 {quoted[:512]}"
        return text
    raw = field(row, "rawContent", "raw_content", "xml") or content
    # Some group exports keep the sender prefix in the XML column.
    raw = re.sub(r"^[^:\s]{1,128}:\r?\n(?=<)", "", raw, count=1)
    xml = raw.startswith("<")
    kind, parts = _payload(kind, _xml(raw) if xml else None)
    if (
        not xml
        and (kind not in ("语音", "图片", "视频") or chatlab)
        and not re.fullmatch(r"\[.{1,12}\]", content)
        and not (kind in EXTENSIONS and Path(content).suffix.lower()[1:] in EXTENSIONS[kind])
        and not content.startswith(("media/", "./"))
    ):
        parts.append(content)
    details = row.get("content")
    sources = [row]
    if isinstance(row.get("attachment"), dict):
        sources.append(row["attachment"])
    if isinstance(details, dict):
        sources.append(details)
    attachments = row.get("attachments")
    if isinstance(attachments, list):
        sources.extend(a for a in attachments[:4] if isinstance(a, dict))
    speech_keys = (
        "voiceText",
        "voiceToText",
        "voiceTranscript",
        "voice_text",
        "transcript",
        "transcription",
        "transcribedText",
    )
    recognized = kind == "语音" and any(
        field(source, *speech_keys) for source in sources
    )
    paths = set()
    for source in sources:
        for key in (
            "fileName",
            "file_name",
            "filename",
            "title",
            "description",
            "desc",
            "summary",
            *speech_keys,
            "ocr",
            "ocrText",
            "ocr_text",
            "imageText",
            "imageOcr",
            "caption",
            "subtitle",
            "subtitles",
            "videoText",
            "imageDescription",
            "videoSummary",
            "fileText",
            "quoteContent",
            "replyContent",
            "parsedContent",
        ):
            value = source.get(key)
            if isinstance(value, str) and not re.fullmatch(r"\[.{1,12}\]", value):
                parts.append(value)
        for key in ("duration", "durationSeconds"):
            value = source.get(key)
            if type(value) in (int, float) and 0 < value <= 86400:
                parts.append(f"{value:g} 秒")
        if kind in EXTENSIONS:
            path = field(
                source,
                "mediaPath",
                "media_path",
                "relativePath",
                "relative_path",
                "path",
                "filePath",
                "file_path",
                "imagePath",
                "image_path",
                "voicePath",
                "voice_path",
                "audioPath",
                "videoPath",
                "localPath",
                "local_path",
                "src",
                "srcPath",
                "StrFilePath",
                "FilePath",
                "attachment",
            )
            if source is row and not path and not xml:
                path = content
            if ((not path or Path(path).suffix.lower()[1:] not in EXTENSIONS[kind])
                    and (source is not row or len(sources) == 1)):
                path = field(source, "fileName", "file_name", "filename")
            # An existing voice transcript needs no audio access.
            if media and not recognized and (path or ref) and path not in paths:
                args = dict(context or {})
                if paths and not ref:
                    args["index"] = len(paths)
                parts.extend(media.extract(kind, path, ref if source is row else None, **args))
                paths.add(path)
    forwarded = row.get("forwardedMessages") or row.get("records")
    if kind == "合并转发" and isinstance(forwarded, list):
        parts += [
            field(item, "text", "content", "title")
            for item in forwarded[:32]
            if isinstance(item, dict)
        ]
    if quoted:
        parts.append("引用 " + quoted[:512])
    values = list(dict.fromkeys(filter(None, map(_plain, parts))))
    return ("[" + kind + "] " + " · ".join(values)).strip()[:12000]


def _protobuf_bytes(data, wanted):
    """Select one length-delimited field, rejecting malformed or truncated wire data."""
    i = 0

    def varint():
        nonlocal i
        value = 0
        for shift in range(0, 64, 7):
            byte = data[i]
            i += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("varint")

    result = b""
    while i < len(data):
        tag = varint()
        wire = tag & 7
        if not tag >> 3:
            raise ValueError("tag")
        if wire == 0:
            varint()
        elif wire == 2:
            length = varint()
            if tag >> 3 == wanted:
                result = data[i : i + length]
            i += length
        elif wire in (1, 5):
            i += 8 if wire == 1 else 4
        else:
            raise ValueError("wire")
        if i > len(data):
            raise ValueError("size")
    return result


def _snapshot(item, media):
    message = item["message"]
    if message.get("packed") and message["local_type"] == 34:
        try:
            payload = base64.b64decode(message["packed"], validate=True)
            nested = _protobuf_bytes(payload, 5)
            message["transcript"] = _protobuf_bytes(nested, 2).decode("utf-8")
        except (ValueError, IndexError):
            pass
    ref = item["ref"]
    if ref and type(message.get("local_type")) is int:
        ref = dict(ref, local_type=message["local_type"])
    return render(message, media=media, ref=ref, context={
        "chat_title": item.get("chat", ""), "sender": item.get("sender", ""),
        "mine": item.get("mine") if type(item.get("mine")) is bool else None,
    })


def main():
    # The only entry point accepting snapshot references is the signed Swift reader.
    request = json.load(sys.stdin)
    if "archive" in request:
        from datetime import datetime

        from oddot_connectors.wechat import read

        hits = []
        count = 0
        term = request["term"].casefold()
        for row in read(Path(request["archive"]), persist_queue=False):
            count += 1
            text = row["body"] or ""
            index = text.casefold().find(term)
            if len(hits) < 10 and index >= 0:
                start = max(0, index - 60)
                hits.append(
                    {
                        "time": int(datetime.fromisoformat(row["time"]).timestamp()),
                        "chat": clean(row.get("group_name"), 64),
                        "sender": clean(row["sender"], 64),
                        "body": text[start : start + 240],
                        "mine": row["mine"],
                    }
                )
        if not count:
            raise ValueError("empty_transcript")
        return {"ok": True, "rows": hits}
    batch = request["batch"]
    if not any(item.get("ref") for item in batch):
        return [_snapshot(item, None) for item in batch]
    with closing(QueuedMedia("wechat")) as media:
        return [_snapshot(item, media) for item in batch]


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except Exception:  # noqa: BLE001 - suppress paths and private diagnostics
        sys.exit(1)

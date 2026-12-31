"""Read explicit WeChat exports or query an authorized, read-only local reader."""

import argparse
import csv
import io
import json
import re
import stat
import sys
import zlib
from datetime import datetime
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

MAX_TEXT = 32 * 1024 * 1024
HEADER = re.compile(
    r"^·([^\n]+)\n(\d{4}年\d{1,2}月\d{1,2}日 \d{2}:\d{2})\n", re.MULTILINE
)
DESCRIPTOR = {
    "auth": "local_archive",
    "command": ["oddot-connect", "wechat"],
    "fields": [{"name": "path", "control": "file"}],
    "formats": ["zip", "txt", "json", "jsonl", "ndjson", "csv"],
    "live": False,
    "local_reader": {
        "transport": "mcp_stdio",
        "actions": ["status", "sync", "resolve", "recent", "search"],
        "send_scope": "disabled",
        "manual_sync": True,
        "stores_messages": False,
    },
    "database": {
        "action": "db",
        "format": "ChatLab SQLite",
        "private_only": True,
        "requires": ["path", "peer"],
    },
}


def member_name(name):
    if (
        not name
        or name.startswith(("/", "\\"))
        or ":" in name
        or "\\" in name
        or ".." in name.split("/")
    ):
        raise ValueError("unsafe_member")
    return str(PurePosixPath(name))


class Archive:
    """A transcript and its sibling members in the selected ZIP. No extraction."""

    def __init__(self, data, path=None):
        self.path = Path(path).absolute() if path else None
        if self.path:
            info = self.path.lstat()
            self.meta = {"mtime": info.st_mtime_ns, "size": info.st_size}
        self.zip = ZipFile(io.BytesIO(data))
        if len(self.zip.infolist()) > 5000:
            raise ValueError("too_many_files")
        members = {}
        for item in self.zip.infolist():
            name = member_name(item.filename)
            if stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError("unsafe_member")
            if item.is_dir() or name.startswith("__MACOSX/"):
                continue
            if name in members:
                raise ValueError("duplicate_member")
            members[name] = item
        options = [
            k
            for k in members
            if k.lower().endswith((".txt", ".json", ".jsonl", ".ndjson", ".csv"))
        ]
        exact = [
            k
            for k in options
            if PurePosixPath(k).name
            in ("聊天记录.txt", "聊天記錄.txt", "Chat History.txt")
        ]
        options = (
            exact
            or [
                k for k in options if k.lower().endswith((".json", ".jsonl", ".ndjson"))
            ]
            or options
        )
        if len(options) != 1:
            raise ValueError("ambiguous_transcript")
        name = options[0]
        self.suffix = PurePosixPath(name).suffix.lower()
        self.data = self._read(members.pop(name), MAX_TEXT)
        parent = PurePosixPath(name).parent
        self.members = {
            str(PurePosixPath(k).relative_to(parent)): item
            for k, item in members.items()
            if PurePosixPath(k).is_relative_to(parent)
        }

    def _read(self, item, limit):
        if (
            item.flag_bits & 1
            or item.file_size > limit
            or item.compress_type not in (0, 8)
        ):
            raise ValueError("unsupported_member")
        if item.file_size > max(4096, item.compress_size * 200):
            raise ValueError("compression_limit")
        with self.zip.open(item) as src:
            data = src.read(limit + 1)
        if len(data) > limit:
            raise ValueError("size")
        return data

    def load(self, name):
        from .wechat_media import MAX_MEDIA

        try:
            item = self.members.get(member_name(name))
            if item:
                return self._read(item, MAX_MEDIA)
        except (BadZipFile, ValueError, OSError, RuntimeError, zlib.error):
            pass
        return None

    def locator(self, name):
        from .wechat_media import MAX_MEDIA, candidates

        for relative in candidates(name):
            item = self.members.get(relative)
            if item and self.path and 0 < item.file_size <= MAX_MEDIA:
                if (item.flag_bits & 1 or item.compress_type not in (0, 8)
                        or item.file_size > max(4096, item.compress_size * 200)):
                    break
                return dict(kind="wechat_archive_entry", archive_path=str(self.path),
                            member=relative, **self.meta)
        return None

    def __contains__(self, name):
        return self.locator(name) is not None


def native(text, media, zone):
    text = text.replace("\r\n", "\n")
    matches = list(HEADER.finditer(text))
    if not matches or matches[0].start():
        raise ValueError("unknown_transcript")
    for index, m in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[m.end() : end].rstrip("\n")
        date = datetime.strptime(m[2], "%Y年%m月%d日 %H:%M").replace(tzinfo=zone)
        if not m[1].strip():
            raise ValueError("missing_sender")
        yield {
            "sender": m[1],
            "time": date.isoformat(timespec="minutes"),
            "precision": "minute",
            "body": body,
            "mine": None,
            "attachment": body if body in media else None,
        }


def _register_member(members, entry):
    if not isinstance(entry, dict):
        return
    mid = entry.get("platformId") or entry.get("id") or entry.get("sender")
    name = (
        entry.get("accountName")
        or entry.get("remark")
        or entry.get("nickname")
        or entry.get("displayName")
        or entry.get("name")
    )
    if isinstance(mid, str) and mid and isinstance(name, str) and name:
        members[mid] = name


def weflow(header, zone, media):
    """One exported conversation, with its own direction flags and native type codes."""
    from .wechat_content import field, kind_of, render

    talker = header.get("talker")
    if isinstance(talker, dict):
        title = field(talker, "displayName", "remark", "nickname", "name", "username")
    else:
        title = field(header, "talkerDisplayName", "talker")
    if not title or not isinstance(header.get("messages"), list):
        raise ValueError("bad_messages")
    for obj in header["messages"]:
        ts = obj.get("createTime", obj.get("timestamp"))
        if type(ts) is not int or not 0 < ts < 10**10:
            raise ValueError("expected_epoch_seconds")
        if not kind_of(obj):
            continue
        sent = obj.get("isSend")
        sender = field(obj, "senderDisplayName", "accountName")
        mine = bool(sent) if sent in (0, 1) else None
        yield {
            "sender": sender,
            "group_name": title,
            "time": datetime.fromtimestamp(ts, zone).isoformat(timespec="seconds"),
            "precision": "second",
            "body": render(obj, media=media),
            "mine": mine,
        }


def chatlab(text, lines, zone, media=None, *, title=""):
    replies = {}
    members = {}
    if lines:
        objects = (json.loads(line) for line in io.StringIO(text) if line.strip())
        header = next(objects, None)
        if __package__ and isinstance(header, dict) and header.get("_type") != "header":
            from itertools import chain
            yield from _generic(chain((header,), objects), zone, media, title)
            return
        if not isinstance(header, dict) or header.get("_type") != "header":
            raise ValueError("missing_header")
        if isinstance(header.get("members"), list):
            for entry in header["members"]:
                _register_member(members, entry)

        def records():
            for obj in objects:
                if obj["_type"] == "message":
                    yield obj
                elif obj["_type"] == "member":
                    _register_member(members, obj)
                else:
                    raise ValueError("bad_record")

        messages = records()
    else:
        header = json.loads(text)
        if __package__ and isinstance(header, list):
            yield from _generic(header, zone, media, title)
            return
        if __package__ and "chatlab" not in header and "talker" in header:
            yield from weflow(header, zone, media)
            return
        if __package__ and "chatlab" not in header:
            rows = header.get("messages", header.get("records"))
            if not isinstance(rows, list):
                raise ValueError("bad_messages")
            yield from _generic(rows, zone, media, title)
            return
        messages = header["messages"]
        if not isinstance(messages, list):
            raise ValueError("bad_messages")
        if isinstance(header.get("members"), list):
            for entry in header["members"]:
                _register_member(members, entry)
    meta = header["meta"]
    if not header["chatlab"]["version"] or meta["platform"].lower() not in (
        "weixin",
        "wechat",
        "微信",
    ):
        raise ValueError("wrong_platform")
    owner = meta.get("ownerId")
    for obj in messages:
        ts = obj["timestamp"]
        if type(ts) is not int or not 0 < ts < 10**10:
            raise ValueError("expected_epoch_seconds")
        sender_id = obj.get("sender")
        account_name = obj.get("accountName")
        if account_name is None and isinstance(sender_id, str):
            account_name = members.get(sender_id)
        if (
            not isinstance(sender_id, str)
            or not sender_id
            or not isinstance(account_name, str)
            or type(obj.get("type")) is not int
            or "content" not in obj
            or not isinstance(obj["content"], (str, type(None)))
        ):
            raise ValueError("bad_message")
        body = obj["content"]
        mine = sender_id == owner if isinstance(owner, str) and owner else None
        if __package__:
            from .wechat_content import clean, kind_of, render

            if not kind_of(obj, True):
                continue
            reply = replies.get(str(obj.get("replyToMessageId") or ""), "")
            body = render(obj, chatlab=True, media=media, quoted=reply)
            if obj.get("platformMessageId"):
                replies[str(obj["platformMessageId"])] = body[:512]
            account_name = clean(account_name, 100)
        yield {
            "sender": account_name,
            "sender_id": sender_id,
            "group_name": meta.get("name"),
            "group_id": meta.get("groupId"),
            "time": datetime.fromtimestamp(ts, zone).isoformat(timespec="seconds"),
            "precision": "second",
            "body": body,
            "type": obj["type"],
            "mine": mine,
            "id": obj.get("platformMessageId"),
            "reply_to": obj.get("replyToMessageId"),
        }


def _generic(rows, zone, media, title):
    from .wechat_content import field, render

    for row in rows:
        stamp = next((row[k] for k in ("timestamp", "createTime", "create_time", "CreateTime",
                                       "time", "StrTime", "时间") if row.get(k)), None)
        if not stamp:
            raise ValueError("missing_time")
        if str(stamp).isdecimal():
            ts = int(stamp)
            dt = datetime.fromtimestamp(ts / 1000 if ts >= 10**12 else ts, zone)
        else:
            dt = datetime.fromisoformat(str(stamp))
            if not dt.tzinfo:
                dt = dt.replace(tzinfo=zone)
        chat = field(row, "chat", "title", "Remark", "NickName", "会话") or title
        sender = field(row, "senderDisplayName", "accountName", "sender", "Sender")
        sent = str(row.get("mine", row.get("isSend", row.get("IsSender", "")))).lower()
        mine = sent in ("1", "true") if sent in ("0", "1", "true", "false") else None
        body = render(row, media=media)
        if body:
            yield {"sender": sender, "group_name": chat, "time": dt.isoformat(timespec="seconds"),
                       "precision": "second", "body": body, "mine": mine}


def read(path, timezone="Asia/Shanghai", *, persist_queue=False):
    """One-off inspection has no import grant. Only the scoped export adapter may publish."""
    if persist_queue:
        raise ValueError("archive_read_only")
    if __package__:
        from .wechat_media import export_files
        files = export_files(path)
    else:
        files = [path]
    for file in files:
        yield from _read_file(file, timezone)


def _read_file(path, timezone):
    ext = path.suffix.lower()
    if ext not in {".txt", ".zip", ".json", ".jsonl", ".ndjson", ".csv"}:
        raise ValueError("unsupported_file")
    limit = 64 * 1024 * 1024 if ext == ".zip" else MAX_TEXT
    if __package__:
        from .wechat_media import DirectoryMediaLoader, regular

        data = regular(path, limit)
    else:
        # The data-only standalone probe may be distributed without package modules.
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
            raise ValueError("file_required")
        data = path.read_bytes()
    archive = Archive(data, path) if ext == ".zip" else None
    if archive:
        data, ext = archive.data, archive.suffix
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        if ext != ".csv":
            raise
        text = data.decode("gb18030")
    zone = ZoneInfo(timezone)
    loader = (archive or DirectoryMediaLoader(path.parent)) if __package__ else None
    yield from _messages(path, text, zone, ext, archive, loader, None)


def _messages(path, text, zone, ext, archive, loader, media):
    if __package__:
        from .wechat_content import clean, render
        from .wechat_media import EXTENSIONS
    if ext == ".txt":
        stream = native(text, loader or (archive.members if archive else set()), zone)
    elif __package__ and ext == ".csv":
        stream = _generic(csv.DictReader(io.StringIO(text)), zone, media, path.stem)
    else:
        stream = chatlab(text, ext in (".jsonl", ".ndjson"), zone, media, title=path.stem)
    for seq, msg in enumerate(stream, 1):
        if __package__:
            for key in (
                "sender",
                "sender_id",
                "group_name",
                "group_id",
                "id",
                "reply_to",
            ):
                if isinstance(msg.get(key), str):
                    msg[key] = clean(msg[key], 128)
                elif type(msg.get(key)) not in (int, type(None)):
                    msg[key] = None
            if ext == ".txt":
                attachment = msg["attachment"]
                if attachment:
                    suffix = PurePosixPath(attachment).suffix.lower()[1:]
                    kind = next(
                        (k for k, exts in EXTENSIONS.items() if suffix in exts), "文件"
                    )
                    msg["body"] = render(
                        {
                            "type": kind,
                            "fileName": PurePosixPath(attachment).name,
                            "attachment": attachment,
                        },
                        media=media,
                    )
                    msg["attachment"] = clean(attachment, 240)
                else:
                    msg["body"] = clean(msg["body"])
        yield {"sequence": seq, **msg}


def inspect_file(
    path, *, timezone="Asia/Shanghai", keyword="", limit=20, offset=0, show=False
):
    if show and not __package__:
        raise ValueError("package_required")
    total = matched = attachments = known = 0
    output = []
    for row in read(path, timezone):
        total += 1
        attachments += int(bool(row.get("attachment")))
        known += int(row["mine"] is not None)
        if keyword.casefold() not in (row["body"] or "").casefold():
            continue
        matched += 1
        if show and matched > offset and len(output) < limit:
            output.append(row)
    if not total:
        raise ValueError("empty_transcript")
    result = {
        "messages": total,
        "matched": matched,
        "matched_attachments": attachments,
        "known_direction": known,
        "timezone": timezone,
    }
    if show:
        result["rows"] = output
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="oddot-connect wechat")

    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser(
        "status", help="Check the read-only reader and last successful sync"
    )
    actions.add_parser(
        "sync", help="Refresh authorized core snapshots, report aggregate counts"
    )
    for op in ("resolve", "recent", "search"):
        search = actions.add_parser(
            op,
            help={
                "resolve": "List candidate chats by name without reading messages",
                "recent": "Read recent messages after resolving one chat",
                "search": "Find messages by keyword across local chats",
            }[op],
        )
        scope = search.add_mutually_exclusive_group(required=True)
        scope.add_argument(
            "--stdin", action="store_true", help="Read one query from stdin"
        )
        scope.add_argument("--keyword" if op == "search" else "--peer", dest="query")
        if op == "search":
            search.add_argument(
                "--cached",
                action="store_true",
                help="Read the last local snapshot without refreshing",
            )
        if op != "resolve":
            search.add_argument(
                "--limit", type=int, default=10, help="1 to 20, default 10"
            )
        if op == "recent":
            search.add_argument(
                "--choice", help="Use a user-confirmed candidate from resolve"
            )
    archive = argparse.ArgumentParser(add_help=False)
    archive.add_argument("path", type=Path)
    archive.add_argument("--timezone", default="Asia/Shanghai")
    archive.add_argument("--keyword", default="")
    archive.add_argument("--limit", type=int, default=20)
    archive.add_argument("--offset", type=int, default=0)
    archive.add_argument(
        "--peer",
        action="append",
        help="db: peer platform ID, name or alias (repeat for alternatives)",
    )
    archive.add_argument(
        "--owner-id", help="db: owner platform ID if missing from the snapshot"
    )
    archive.add_argument("--date", help="db: local YYYY-MM-DD, default all days")
    archive.add_argument(
        "--show", action="store_true", help="db: include private message bodies"
    )
    actions.add_parser("probe", parents=[archive], help="Validate a local archive")
    actions.add_parser("read", parents=[archive], help="Read a local archive")
    actions.add_parser("db", parents=[archive], help="Inspect a ChatLab SQLite file")
    a = parser.parse_args(argv)
    # The desktop archive probe ships without the optional reader module.
    if a.action not in ("probe", "read", "db"):
        from . import wechat_local

        return wechat_local.run(a)
    if a.action == "db" and a.keyword:
        parser.error("--keyword is only supported by probe/read")
    if a.action == "db" and not a.peer:
        parser.error("db requires --peer")
    if a.action != "db" and (a.peer or a.date or a.owner_id or a.show):
        parser.error("--peer/--date/--owner-id/--show require db")
    if not 1 <= a.limit <= 1000 or a.offset < 0:
        parser.error("limit 1..1000, offset >= 0")
    if a.action == "db":
        try:
            from .wechat_db import daily

            result = daily(
                a.path,
                peers=a.peer,
                owner_id=a.owner_id,
                day=a.date,
                timezone=a.timezone,
                show=a.show,
                limit=a.limit,
                offset=a.offset,
            )
        except Exception as exc:  # noqa: BLE001 - never expose database content
            reason = (
                str(exc)
                if type(exc) is ValueError
                and str(exc).isidentifier()
                and str(exc).isascii()
                else "unreadable_snapshot"
            )
            print(
                json.dumps({"error": "chatlab_db", "reason": reason}), file=sys.stderr
            )
            return 1
        print(json.dumps(result, ensure_ascii=False))
        return 0
    try:
        result = inspect_file(
            a.path,
            timezone=a.timezone,
            keyword=a.keyword,
            limit=a.limit,
            offset=a.offset,
            show=a.action == "read",
        )
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001 - do not disclose file contents or paths
        print(
            json.dumps({"error": "unreadable_archive", "reason": type(exc).__name__}),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    # A single copied probe remains metadata-only without the redaction module.
    if not __package__ and Path(__file__).resolve().parent.name == "oddot_connectors":
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        __package__ = "oddot_connectors"
    sys.exit(main())

import re
import time

from .core import Http, Item


def rich(parts):
    if not isinstance(parts, list):
        return ""
    return "".join(p.get("plain_text", "") for p in parts if isinstance(p, dict))


def properties(page):
    result = {}
    for k, p in (page.get("properties") or {}).items():
        if not isinstance(p, dict):
            continue
        t = p.get("type")
        v = p.get(t)
        if v is None:
            continue
        if t in ("rich_text", "title"):
            result[k] = rich(v)
        elif t in ("number", "checkbox", "email", "phone_number", "url"):
            result[k] = v
        elif t in ("status", "select"):
            result[k] = v.get("name") if isinstance(v, dict) else None
        elif t == "multi_select":
            if isinstance(v, list):
                result[k] = [
                    x["name"]
                    for x in v
                    if isinstance(x, dict) and x.get("name") is not None
                ]
        elif t == "date":
            result[k] = v
    return result


class Notion(Http):
    def __init__(self, token):
        super().__init__(
            "https://api.notion.com/v1", token, **{"Notion-Version": "2026-03-11"}
        )

    def identity(self):
        return self.request("/users/me")["id"]

    def items(self, limit, previous):
        args = {
            "sort": {"direction": "descending", "timestamp": "last_edited_time"},
            "filter": {"property": "object", "value": "page"},
        }
        seen = set()
        while limit:
            args["page_size"] = min(limit, 100)
            result = self.request("/search", json=args)
            for p in result["results"]:
                if p.get("in_trash") or p.get("archived"):
                    continue
                id = p["id"]
                last = p["last_edited_time"]
                old = previous.get(id)
                if old and old.updated == last and not old.meta.get("partial"):
                    yield old
                else:
                    time.sleep(0.36)
                    try:
                        data = self.request(
                            f"/pages/{id}/markdown", params={"markdown_version": "v2"}
                        )
                    except RuntimeError as exc:
                        if str(exc) in ("http_403", "http_404"):
                            continue
                        raise
                    data = data if isinstance(data, dict) else {}
                    # Never persist signed attachment query strings in the Markdown.
                    body = re.sub(
                        r'(https?://[^\s?<>"]+)\?[^\s<>"\)]*(?:X-Amz-|X-Goog-)[^\s<>"\)]*',
                        r"\1",
                        data.get("markdown") or "",
                        flags=re.IGNORECASE,
                    )
                    props = p.get("properties") or {}
                    title = next(
                        (
                            rich(v.get("title") or [])
                            for v in props.values()
                            if isinstance(v, dict) and v.get("type") == "title"
                        ),
                        "",
                    )
                    yield Item(
                        id,
                        last,
                        title,
                        body,
                        (p.get("last_edited_by") or {}).get("id", ""),
                        p.get("url") or "",
                        {
                            "created": p.get("created_time") or "",
                            "parent": p.get("parent") or {},
                            "properties": properties(p),
                            **(
                                {"unknown_blocks": True}
                                if data.get("unknown_block_ids")
                                else {}
                            ),
                            "partial": bool(
                                data.get("truncated") or data.get("unknown_block_ids")
                            ),
                        },
                    )
                limit -= 1
                if not limit:
                    return
            if not result.get("has_more"):
                return
            cursor = result.get("next_cursor")
            if not cursor or cursor in seen:
                raise RuntimeError("invalid_cursor")
            seen.add(cursor)
            args["start_cursor"] = cursor
            time.sleep(0.36)

"""Synthetic disposable projects. No external clients or real profile access."""

import json
import sqlite3
import uuid

import pytest
from test_local_agents import ID, write_ag, write_claude, write_orca

from oddot_connectors import codex, local_agents
from oddot_connectors import session_lookup as sessions


@pytest.fixture
def profile(tmp_path, monkeypatch):
    home = tmp_path / "profile"
    root = home / "Oddot"
    (root / "oddot").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(codex, "HOME", root / "codex")
    monkeypatch.setattr(local_agents, "HOME", root / "local_agents")
    grants = {s: str(uuid.uuid4()) for s in sessions.PROVIDERS}
    rules = {
        s: {"sessionAccess": epoch, "orcaLink": True} for s, epoch in grants.items()
    }
    (root / "oddot/timing-v1.json").write_text(json.dumps(rules))
    return home, root, grants


def ask(profile, source="codex", resume=None, **args):
    home, root, grants = profile
    if "ref" not in args:
        args["source"] = source
    return sessions.lookup(root, home, {source: grants[source]}, args, resume)


def emit(path, who, text, **extra):
    payload = {
        "type": "message",
        "role": who,
        "content": [{"type": "text", "text": text}],
        **extra,
    }
    with path.open("a") as f:
        f.write(
            json.dumps(
                {
                    "type": "response_item",
                    "timestamp": "2026-12-30T12:00:00Z",
                    "payload": payload,
                }
            )
            + "\n"
        )


def log(home, uid=ID):
    folder = home / ".codex/sessions/2026/12/30"
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"rollout-2026-{uid}.jsonl"
    p.write_text(
        json.dumps(
            {"type": "session_meta", "payload": {"id": uid, "cwd": "/example/Quartz"}}
        )
        + "\n"
    )
    emit(p, "user", "第一轮公证")
    emit(p, "assistant", "internal command", phase="commentary")
    emit(p, "assistant", "hidden result", hidden=True)
    emit(p, "assistant", "已提交 E_233-foo/bar token=private", phase="final_answer")
    return p


def test_logs_only_and_rolling_preview(profile):
    home, root, _ = profile
    path = log(home)
    c = codex.CodexConnector(root / "codex")
    c.sync()
    result = ask(profile, query="Quartz")["items"][0]
    assert result["preview"] == {
        "first": "第一轮公证",
        "assistant": "已提交 E_233-foo/bar [redacted]",
    }
    assert "第一轮".encode() not in c.dbpath.read_bytes()
    parts = ask(profile, ref=result["ref"])["items"]
    assert [m["role"] for m in parts] == ["user", "assistant"]
    assert "private" not in str(parts) and "hidden" not in str(parts)
    emit(path, "user", "第二轮没有回答")
    assert ask(profile, ref=result["ref"])["status"] == "stale"
    c.sync()
    assert c.sync()["changes"]["threads"]["upserted"] == 0
    preview = ask(profile)["items"][0]["preview"]
    assert "assistant" not in preview and "第二轮" in preview["user"]
    with sqlite3.connect(root / "codex/codex.briefs.sqlite3") as db:
        assert db.execute("select count(*) from briefs").fetchone() == (1,)
    assert (
        ask(profile, query="E_233-foo/bar", exact=True)["items"][0]["role"]
        == "assistant"
    )
    assert not ask(profile, query="internal command")["items"]
    assert not ask(profile, day="2020-03-01")["items"]


def test_registered_but_unprojected(profile):
    home, root, _ = profile
    path = log(home)
    with sqlite3.connect(home / ".codex/state_5.sqlite") as db:
        db.execute(
            "create table threads(id,cwd,created_at,updated_at,archived,source,rollout_path)"
        )
        db.execute(
            "insert into threads values(?,?,1,2,0,'cli',?)", (ID, None, str(path))
        )
    hist = home / ".codex/thread_history_1.sqlite"
    with sqlite3.connect(hist) as db:
        db.executescript(
            "create table thread_history_projection_state(thread_id);create table thread_items(thread_id,rollout_ordinal,item_type,created_at_ms,item_json)"
        )
    c = codex.CodexConnector(root / "codex")
    c.sync()
    assert ask(profile, query="公证", exact=True)["items"][0]["role"] == "user"
    assert c.read(ID)["messages"][1]["role"] == "assistant"
    with sqlite3.connect(hist) as db:
        db.execute("insert into thread_history_projection_state values(?)", (ID,))
        for i, attrs in enumerate(
            [{"hidden": True}, {"phase": "commentary"}, {"phase": "final_answer"}]
        ):
            db.execute(
                "insert into thread_items values(?,?,'agentMessage',1234,?)",
                (ID, i, json.dumps({"text": "reply" + str(i), **attrs})),
            )
    c.sync()
    assert [m["text"] for m in c.read(ID)["messages"]] == ["reply2"]
    assert [m["excerpt"] for m in ask(profile, query="reply")["items"]] == ["reply2"]


@pytest.mark.parametrize(
    "kind", ["paused", "changed", "filter", "disabled", "link", "removed"]
)
def test_recheck_permissions_and_source(profile, kind):
    home, root, _ = profile
    path = log(home)
    codex.CodexConnector(root / "codex").sync()
    ref = ask(profile)["items"][0]["ref"]
    if kind == "paused":
        (root / "codex/paused").touch()
    elif kind == "filter":
        (root / "filter").mkdir()
        (root / "filter/config-v1.json").write_text(
            json.dumps(
                {"enabled": True, "enabled_sources": ["codex"], "policy_version": "1"}
            )
        )
    elif kind in ("changed", "disabled"):
        (root / "oddot/timing-v1.json").write_text(
            json.dumps(
                {
                    "codex": {
                        "enabled": kind == "changed",
                        "sessionAccess": str(uuid.uuid4()),
                    }
                }
            )
        )
    else:
        target = path.rename(path.with_suffix(".moved"))
        if kind == "link":
            path.symlink_to(target)
    out = ask(profile, ref=ref)
    assert out["status"] in ("denied", "unavailable", "stale")
    assert "第一轮" not in str(out) and not out.get("items")


def test_continue_and_resync(profile):
    home, root, _ = profile
    path = log(home)
    for i in range(17):
        emit(path, "user", "needle-" + str(i))
    emit(path, "assistant", "a" * 4950 + "TAIL")
    c = codex.CodexConnector(root / "codex")
    c.sync()
    first = ask(profile, query="needle", exact=True)
    seen = []
    page = first
    while True:
        seen.extend(m["excerpt"] for m in page["items"])
        if "_next" not in page:
            break
        page = ask(profile, query="needle", exact=True, resume=page["_next"])
        assert len(seen) <= 17
    assert seen == ["needle-" + str(i) for i in range(17)]
    hit = ask(profile, query="TAIL", exact=True)["items"][0]
    p = ask(profile, ref=hit["ref"], around=hit["position"])
    assert p["items"][0]["truncated"]
    assert ask(profile, ref=hit["ref"], around=hit["position"], resume=p["_next"])[
        "items"
    ][0]["excerpt"].endswith("TAIL")
    emit(path, "user", "new")
    c.sync()
    assert (
        ask(profile, query="needle", exact=True, resume=first["_next"])["status"]
        == "stale"
    )


@pytest.mark.parametrize("name", ["antigravity", "claude", "orca"])
def test_other_sources(profile, name):
    home, root, _ = profile
    if name == "antigravity":
        write_ag(home, name)
    if name == "claude":
        path = write_claude(home)
        path.write_text(path.read_text().replace("{bad}\n", ""))
    if name == "orca":
        write_orca(home)
    c = local_agents.LocalAgents(root / "local_agents", home)
    c.sync(name)
    item = ask(profile, name)["items"][0]
    data = ask(profile, name, ref=item["ref"])
    assert data["items"] and "thinking" not in str(data)
    assert not any("path" in r for r in data["items"])
    if name == "antigravity":
        assert data["items"][0]["time_precision"] == "unknown"


def test_partial_long_preview_and_withdrawal(profile):
    home, root, _ = profile
    path = log(home)
    for _ in range(165):
        emit(path, "user", "repeat")
    emit(path, "assistant", "tail marker")
    c = codex.CodexConnector(root / "codex")
    c.sync()
    assert ask(profile)["items"][0]["preview"]["coverage"] == "partial"
    assert (
        ask(profile, query="tail marker", exact=True)["items"][0]["role"] == "assistant"
    )
    with sqlite3.connect(c.dbpath) as db:
        db.execute("delete from threads")
    sessions.refresh(root, home, "codex")
    with sqlite3.connect(root / "codex/codex.briefs.sqlite3") as db:
        assert not db.execute("select * from briefs").fetchall()


def test_page_budget_across_sessions(profile):
    home, root, _ = profile
    for i in range(3):
        p = log(home, str(uuid.uuid4()))
        for j in range(4):
            emit(p, "user", f"cross-session {i}-{j}")
    codex.CodexConnector(root / "codex").sync()
    seen = set()
    resume = None
    for _ in range(5):
        page = ask(profile, query="cross-session", exact=True, resume=resume)
        assert len(page["items"]) <= 5
        seen.update(item["excerpt"] for item in page["items"])
        resume = page.get("_next")
        if not resume:
            break
    assert len(seen) == 12 and resume is None


def test_appshot_skips_context_retains_question(profile):
    home, root, _ = profile
    p = log(home)
    emit(
        p,
        "user",
        "# Applications mentioned by the user:\n<appshot name='anything'>private data</appshot>\n\n## My request:\nMy real question",
    )
    codex.CodexConnector(root / "codex").sync()
    assert (
        ask(profile, query="real question", exact=True)["items"][0]["excerpt"]
        == "My real question"
    )
    assert not ask(profile, query="private data", exact=True)["items"]


def test_no_self_ingestion(profile):
    home, root, _ = profile
    path = log(home)
    path.write_text(
        path.read_text().replace(
            "/example/Quartz", "/Library/Application Support/Oddot-DeepSeek/internal"
        )
    )
    c = codex.CodexConnector(root / "codex")
    c.sync()
    assert not ask(profile)["items"]
    assert not ask(profile, query="公证", exact=True)["items"]
    with sqlite3.connect(root / "codex/codex.briefs.sqlite3") as db:
        assert not db.execute("select * from briefs").fetchall()


def test_distinct_event_in_same_role_kept(profile):
    home, root, _ = profile
    p = log(home)
    with p.open("a") as f:
        for stamp, text in [("12:00:00", "rendered mirror"), ("12:00:10", "unrelated")]:
            f.write(
                json.dumps(
                    {
                        "type": "event_msg",
                        "timestamp": "2026-12-30T" + stamp + "Z",
                        "payload": {"type": "agent_message", "message": text},
                    }
                )
                + "\n"
            )
    c = codex.CodexConnector(root / "codex")
    c.sync()
    ref = ask(profile)["items"][0]["ref"]
    hits = ask(profile, ref=ref)["items"]
    assert len(hits) == 3 and hits[-1]["excerpt"] == "unrelated"
    assert "rendered mirror" not in str(hits)

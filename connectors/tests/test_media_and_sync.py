"""Exercise the runtime at the adapter boundary, without touching real grants."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import shutil
import pytest

from oddot_connectors import media
from oddot_connectors.feishu import content, Problem
from oddot_connectors.feishu.sync import init
from test_open_connector_platform import RUNNER, EXAMPLES_DIR
from test_batch_a1_personal_office import cs


def install(tmp_path, monkeypatch):
    monkeypatch.setenv("ODDOT_DATA_HOME", str(tmp_path))
    dest = tmp_path / "oddot/media-v1"
    shutil.copytree(EXAMPLES_DIR.parent / "media", dest)
    assert media.installed() == set(media.PINS)
    return dest


def test_packs(tmp_path, monkeypatch):
    folder = install(tmp_path, monkeypatch)
    envelope = dict(protocol=media.PROTOCOL, request_id="test", operation="document",
                    input=dict(content={"title":"public","value":"HIDDEN"}))
    assert media.process(envelope)["segments"][0]["text"] == "public"
    for inp in [{"url":"https://invalid"}, {"path":"/tmp"}, {"data_base64":"!"}, {"handle":"other"}]:
        assert not media.process(dict(envelope, input=inp))["segments"]
    (folder / "document.json").write_text("{}")
    assert media.process(envelope)["status"] == "not_installed"
    assert media.installed() == {"ocr","transcribe","frames"}


def test_batch_merge(tmp_path):
    item=lambda n: (str(n),n,None,"name","text")
    initial=RUNNER.write_snapshot(tmp_path/"first",[item(i) for i in range(4)])
    for mode in ("delta","partial"):
        saved = RUNNER.write_snapshot(tmp_path/mode,[],previous=initial,batch={"mode":mode},cursor="ok")
        with closing(sqlite3.connect(saved)) as db:
            assert db.execute("SELECT count(*) FROM events").fetchone()==(4,)
            assert db.execute("SELECT count(*) FROM changes").fetchone()==(0,)
            assert db.execute("SELECT cursor FROM checkpoint").fetchone()==("ok",)
    with pytest.raises(RUNNER.RunnerError):
        RUNNER.write_snapshot(tmp_path/"invalid",[],previous=initial)
    saved=RUNNER.write_snapshot(tmp_path/"delta2",[item(4),item(2)],previous=initial,
                                deleted={"1"},batch={"mode":"delta"})
    with closing(sqlite3.connect(saved)) as db:
        assert set(db.execute("SELECT id,kind FROM changes"))=={("1","delete"),("4","insert")}
        assert list(db.execute("SELECT id FROM tombstones"))==[("1",)]
    with pytest.raises(RUNNER.RunnerError):
        RUNNER.write_snapshot(tmp_path/"collision",[item(1),item(1)],previous=initial)
    with closing(sqlite3.connect(initial)) as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()==(4,)


def test_adapter_dispatch(tmp_path,monkeypatch):
    install(tmp_path,monkeypatch)
    kit=tmp_path/"kit"
    shutil.copytree(EXAMPLES_DIR/"csv-ledger-sync",kit)
    adapter=kit/"adapter/sync.py"
    def run(tag,mode,lines,prev=None):
        stream=[dict(type="batch",mode=mode),*lines,dict(type="cursor",value=tag)]
        adapter.write_text('print('+repr('\n'.join(json.dumps(x) for x in stream))+')\n')
        req=dict(action="sync",package_dir=str(kit),staging_dir=str(tmp_path/tag),
                 config={"csv_path":str(kit/"samples/sample-ledger.csv")})
        if prev: req["previous"]=prev["snapshot_path"]
        return RUNNER.handle_request(req)
    rec=dict(type="record",id="m",time="2026-01-01",title="example",body="base")
    rich=dict(type="media",protocol=media.PROTOCOL,request_id="demo",operation="document",
              record_id="m",input=dict(content={"text":"周五交稿","token":"NEVER"}))
    start=run("a","delta",[rec,rich])
    partial=run("b","partial",[],start)
    assert partial["cursor"]=="a" and partial["count"]==1
    with closing(sqlite3.connect(partial["snapshot_path"])) as db:
        text=db.execute("SELECT body FROM events").fetchone()[0]
        assert "周五交稿" in text and "NEVER" not in text
    assert run("c","delta",[dict(type="delete",id="m")],partial)["count"]==0


def test_feishu_denied_retry_and_budget(tmp_path,monkeypatch):
    install(tmp_path,monkeypatch)
    class Adapter:
        calls=0
        def resource(self,*a):
            self.calls+=1
            raise Problem("http_403")
    api=Adapter()
    reader=content.Enrichment(api)
    item=dict(message_id="id1",chat_id="oc1",msg_type="image",create_time="101",
              body={"content":json.dumps({"image_key":"img_demo"})})
    with closing(sqlite3.connect(":memory:")) as db:
        init(db,"u")
        assert reader.render(item,db)==reader.render(item,db)=="[图片]"
        assert api.calls==1
        assert db.execute("SELECT status FROM media_pending").fetchone()==("denied",)
        reader.remaining=0
        assert reader.render(dict(item,message_id="id2"),db)=="[图片]"
        assert db.execute("SELECT status FROM media_pending WHERE id='id2'").fetchone()==("deferred",)
        monkeypatch.setattr(media,"installed",lambda:set())
        assert content.Enrichment(api).render(dict(item,message_id="id3"),db)=="[图片]"
        assert api.calls==1


def test_forecast_week():
    def service(url, headers):
        assert "forecast_days=7" in url
        return {"current":{"weather_code":0}, "daily":{"time":[f"2026-12-{i}" for i in range(20,27)]}}
    text=cs.weather_city("31.22,121.44",service)[0][-1]
    assert "今天 2026-12-20" in text and "明天 2026-12-21" in text and "2026-12-26" in text


def test_multiline_ocr_preserves_every_frame(monkeypatch):
    text = "\n".join(f"[{t}s] " + ("\n  覆盖文字" * 80) for t in (0.1, 1.5, 2.7))
    monkeypatch.setattr(content, "extract", lambda *args, **kwargs: text)
    result = media.process(dict(protocol=media.PROTOCOL,request_id="movie",operation="frames",
                                input={"handle":"film"}),assets={"film":b"fixture"},enabled={"frames"})
    assert [s["time_s"] for s in result["segments"]] == [0.1,1.5,2.7]
    assert all(s["text"].count("覆盖文字")==80 for s in result["segments"])


def test_observation_time_is_not_a_revision(tmp_path):
    first=RUNNER.write_snapshot(tmp_path/"a",[("1",-123,None,"title","body")])
    again=RUNNER.write_snapshot(tmp_path/"b",[("1",-456,None,"title","body")],previous=first)
    with closing(sqlite3.connect(again)) as db:
        assert list(db.execute("SELECT ts FROM events"))==[(123,)]
        assert not list(db.execute("SELECT id FROM changes"))
    changed=RUNNER.write_snapshot(tmp_path/"c",[("1",456,None,"title","body")],previous=again)
    with closing(sqlite3.connect(changed)) as db:
        assert list(db.execute("SELECT ts FROM events"))==[(456,)]
        assert list(db.execute("SELECT id FROM changes"))==[("1",)]

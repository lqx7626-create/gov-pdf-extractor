import json
import time
from io import BytesIO
from threading import Event
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from sqlalchemy import create_engine
from app.main import create_app,ROOT
from app.models import Run
from app import batch

API="/api/v1"
RUN=API+"/runs"


def make(c,sequence):
    pkg=json.loads((ROOT/"examples/rules/extended.json").read_text(encoding="utf8"))
    rid=c.post(API+"/rulesets/import",json=pkg).json()["id"]
    ids=[]
    for n in sequence:
        p=next((ROOT/"examples/pdf").glob(f"{n:02}_*"))
        ids.append(c.post(API+"/documents",files={"file":(p.name,p.read_bytes())}).json()["id"])
    return dict(document_ids=ids,ruleset_id=rid,rule_version=1)


def finish(c,url):
    for _ in range(400):
        r=c.get(url).json()
        if r["status"] not in batch.ACTIVE:
            return r
        time.sleep(.03)
    pytest.fail("timeout")


def submit(c,body):
    res=c.post(RUN,json=body)
    assert res.status_code==202,res.text
    return RUN+"/"+res.json()["id"]


def test_sample_promote_and_review(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        body=make(c,[11,6,12,7])
        rid=body.pop("ruleset_id")
        endpoint=API+"/rulesets/"+rid+"/sample-run"
        assert c.post(endpoint,json=dict(**body,n=5)).status_code==422
        sample=RUN+"/"+c.post(endpoint,json=dict(**body,n=2)).json()["id"]
        r=finish(c,sample)
        assert r["total"]==r["completed"]==2 and r["count"]==4
        url=RUN+"/"+c.post(sample+"/full").json()["id"]
        r=finish(c,url)
        assert r["status"]=="completed" and r["total"]==4
        assert r["stats"]["issue_date"]["conflict"]==1
        assert r["stats"]["doc_number"]["missing"]==1
        assert [x["document_id"] for x in c.get(url+"/results").json()]==body["document_ids"]
        assert len(c.get(url+"/results?limit=1&offset=3").json())==1
        review=c.get(url+"/review?field=issue_date&status=conflict").json()
        assert review["total"]==1 and len(review["items"][0]["extraction"]["candidates"])==2
        with ZipFile(BytesIO(c.get(url+"/download").content)) as z:
            assert len(json.loads(z.read("提取结果.json")))==4
            assert "复核清单.xlsx" in z.namelist()
            stats=json.loads(z.read("统计.json"))
            assert stats["fields"]["doc_number"]["hit_rate"]==.75
            assert stats["missing_files"]["doc_number"][0]["filename"].startswith("07")
            assert len(json.loads(z.read("来源追溯.json"))["records"])==48
    with TestClient(create_app(tmp_path)) as c:
        assert len(c.get(RUN).json())==2
        assert c.get(url+"/download?kind=trace").is_success


def test_one_file_failed(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        body=make(c,[11,12,10])
        (tmp_path/"documents"/body["document_ids"][0]).write_bytes(b"bad")
        r=finish(c,submit(c,body))
        assert r["status"]=="completed_with_errors"
        assert (r["failed"],r["completed"])==(1,3)
        assert r["stats"]["issue_date"]["matched"]==1
        assert r["stats"]["issue_date"]["error"]==1
        assert r["stats"]["issue_date"]["missing"]==1


def test_cancel_resume_and_interruption(tmp_path,monkeypatch):
    gate=Event()
    waiting=Event()
    called=[]
    real=batch.execute
    def slow(*args):
        called.append(1)
        waiting.set()
        gate.wait(5)
        return real(*args)
    monkeypatch.setattr(batch,"execute",slow)
    with TestClient(create_app(tmp_path)) as c:
        body=make(c,[11,12,11])
        url=submit(c,body)
        assert waiting.wait(3)
        second=submit(c,body)
        assert c.post(second+"/cancel").json()["status"]=="cancelled"
        assert c.post(url+"/cancel").json()["status"]=="stopping"
        gate.set()
        r=finish(c,url)
        assert r["status"]=="cancelled" and r["completed"]==1
        assert c.get(url+"/download").status_code==422
    # Simulate an abrupt exit with the checkpoint still marked running.
    engine=create_engine("sqlite:///"+str(tmp_path/"app.db"))
    with Session(engine) as db:
        db.get(Run,r["id"]).status="running"
        db.commit()
    engine.dispose()
    with TestClient(create_app(tmp_path)) as c:
        assert c.get(url).json()["status"]=="interrupted"
        assert c.post(url+"/resume").is_success
        assert finish(c,url)["status"]=="completed"
        assert len(called)==3
        assert c.post(url+"/resume").status_code==422


def test_word_template_snapshot(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        body=make(c,[11,12])
        p=next((ROOT/"examples/templates").glob("*.docx"))
        t=c.post(API+"/templates",files={"file":(p.name,p.read_bytes())}).json()
        config=json.loads((ROOT/"examples/templates/word-mapping.json").read_text(encoding="utf8"))["config"]
        path=API+"/templates/"+t["id"]
        assert c.put(path,json=dict(name="测试",version=1,config=config)).is_success
        body.update(template_id=t["id"],template_version=2)
        url=submit(c,body)
        c.delete(path)
        r=finish(c,url)
        assert r["summary"]["written"]==24 and r["summary"]["outputs"]==2
        assert c.post(RUN,json=body).status_code==422

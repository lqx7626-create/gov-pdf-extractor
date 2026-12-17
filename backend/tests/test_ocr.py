import json
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app import ocr
from app.main import create_app, ROOT


def upload(c,n):
    path=next((ROOT/"examples/pdf").glob(n+"_*"))
    uid=c.post("/api/v1/documents",files={"file":("scan.pdf",path.read_bytes())}).json()["id"]
    base="/api/v1/documents/"+uid
    return base,c.post(base+"/spans").json()["status"]


@pytest.mark.parametrize("score,status",[(.89,"review"),(.99,"matched")])
def test_scan(tmp_path,monkeypatch,score,status):
    def fake(path,job):
        (job/"1.json").write_text(json.dumps([["关于工作安排的通知",score,[.2,.2,.8,.24]]]))
    monkeypatch.setattr(ocr,"recognize",fake)
    with TestClient(create_app(tmp_path)) as c:
        base,state=upload(c,"01")
        assert state=="ready" and c.post(base+"/ocr").status_code==409
        base,state=upload(c,"10")
        assert state=="no_text"
        assert c.post(base+"/ocr").json()["status"]=="ready"
        assert c.post(base+"/ocr").status_code==409
        row=c.get(base+"/spans").json()["spans"][0]
        assert row["ocr_score"]==score
        assert c.put(base+"/annotations/main_title",json=dict(page=1,bbox=row["bbox"],span_ids=[row["id"]])).is_success
        body=c.post("/api/v1/rulesets/generate",json=dict(document_id=base.split("/")[-1])).json()
        result=body["results"][0]
        assert result["status"]==status,result
        assert result["candidates"][0]["sources"][0]["ocr_score"]==score


def test_missing(tmp_path,monkeypatch):
    monkeypatch.setattr(ocr,"home",tmp_path)
    with TestClient(create_app(tmp_path)) as c:
        base,_=upload(c,"10")
        assert c.post(base+"/ocr").status_code==409
        assert c.get(base+"/spans").json()["status"]=="no_text"


@pytest.mark.skipif(not os.getenv("TEST_OCR_HOME"),reason="requires portable OCR-Reader")
def test_real(tmp_path,monkeypatch):
    monkeypatch.setattr(ocr,"home",Path(os.environ["TEST_OCR_HOME"]))
    with TestClient(create_app(tmp_path)) as c:
        base,state=upload(c,"13")
        assert state=="no_text"
        resp=c.post(base+"/ocr")
        assert resp.is_success,resp.text
        spans=c.get(base+"/spans").json()["spans"]
        assert any("办公室" in s["text"] for s in spans)
        assert all(0<=v<=1 for s in spans for v in s["bbox"])

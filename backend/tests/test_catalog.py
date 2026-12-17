from types import SimpleNamespace as NS
import json
from fastapi.testclient import TestClient
import pymupdf as fitz
from app import catalog,ocr
from app.main import create_app


def evaluate(texts,score=1):
    rows=[NS(text=t,page=1,id=i,block_no=i,line_no=0,flags=0,bbox=[.2,.1+i*.07,.8,.15+i*.07],
             ocr_score=score,size=15 if i==0 else 10) for i,t in enumerate(texts)]
    results=catalog.extract(NS(original_name="0001.pdf",page_count=3),rows,catalog.preset())
    return {r["field"]:r for r in results}


def test_order():
    d=evaluate(["测试档案管理办法","（2022年3月2日测试市政府办公室、示范市档案局令第12号发布）","本规定自2022年6月1日起施行。"])
    assert d[catalog.ARCHIVE]["value"]=="0001"
    assert d[catalog.PAGES]["value"]==3
    assert d["signing_agency"]["value"]=="测试市政府办公室、示范市档案局"
    assert d["doc_number"]["value"].endswith("令第12号")
    assert d["issue_date"]["value"] is None
    assert len(d["issue_date"]["excluded_dates"])==2


def test_signature():
    lines=["公文管理规定","示办发〔2025〕6号","自2026年1月1日起施行","示范市财政局局长张三","示范市档案局局长李四","2025年10月1日"]
    d=evaluate(lines)
    assert d["issue_date"]["value"]=="20251001"
    assert d["signing_agency"]["value"]=="示范市财政局、示范市档案局"
    assert d["doc_number"]["value"]=="示办发〔2025〕6号"
    assert evaluate(lines,.7)["signing_agency"]["status"]=="review"


def test_mixed_ocr(tmp_path,monkeypatch):
    def fake(path,job,selected):
        assert selected=={2}
        (job/"2.json").write_text(json.dumps([["识别结果",.98,[.2,.3,.7,.4]]]))
    monkeypatch.setattr(ocr,"recognize",fake)
    with fitz.open() as pdf:
        pdf.new_page().insert_text((50,60),"Original")
        pdf.new_page()
        raw=pdf.tobytes()
    with TestClient(create_app(tmp_path)) as client:
        doc=client.post("/api/v1/documents",files={"file":("mixed.pdf",raw)}).json()
        url="/api/v1/documents/"+doc["id"]
        client.post(url+"/spans")
        original=client.get(url+"/spans").json()["spans"]
        assert client.post(url+"/ocr?page=1").status_code==409
        assert client.post(url+"/ocr?missing_pages=true").is_success
        assert client.get(url+"/spans").json()["spans"]==original
        assert client.get(url+"/spans?page=2").json()["spans"][0]["text"]=="识别结果"
        assert client.post(url+"/ocr?page=2").status_code==409

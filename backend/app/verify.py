"""Offline packaged-build check using a throwaway database and the shipped examples."""
import json
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import httpx
from docx import Document
from openpyxl import load_workbook

from .backup import backup,restore


def verify(home,server_type):
    report=[]
    with TemporaryDirectory(dir=home) as tmp:
        folder=Path(tmp)
        data=folder/"data"
        service=server_type(data,0)
        sample=home/"examples"
        try:
            url=service.start()
            with httpx.Client(base_url=url+"api/v1/",timeout=90,trust_env=False) as c:
                def post(path,**kw):
                    return c.post(path,**kw).raise_for_status().json()
                def get(path):
                    return c.get(path).raise_for_status()
                assert "公文解析台" in get(url).text
                assert get("health").json()["database"]=="ok"
                report.append("UI + HTTP + SQLite")
                docs=[]
                for n in (11,12):
                    p=next((sample/"pdf").glob(f"{n}_*"))
                    docs.append(post("documents",files={"file":(p.name,p.read_bytes())})["id"])
                pkg=json.loads((sample/"rules/extended.json").read_text(encoding="utf8"))
                rule=post("rulesets/import",json=pkg)
                for word in (False,True):
                    file=next((sample/"templates").glob("03*.docx" if word else "02*.xlsx"))
                    t=post("templates",files={"file":(file.name,file.read_bytes())})
                    cfg=t["config"]
                    if word:
                        cfg=json.loads((sample/"templates/word-mapping.json").read_text(encoding="utf8"))["config"]
                    else:
                        cfg.update(mode="aggregate",start_row=4,mappings=[dict(field="main_title",target="A4")])
                    c.put("templates/"+t["id"],json=dict(name="test",config=cfg,version=1)).raise_for_status()
                    r=post("runs",json=dict(document_ids=docs,ruleset_id=rule["id"],rule_version=1,
                                           template_id=t["id"],template_version=2))
                    endpoint="runs/"+r["id"]
                    for _ in range(300):
                        r=get(endpoint).json()
                        if r["status"] not in ("running","queued","exporting"):
                            break
                        time.sleep(.1)
                    assert r["status"]=="completed" and r["summary"]["review"]==0,r
                    assert r["summary"]["written"]==(24 if word else 2)
                    with ZipFile(BytesIO(get(endpoint+"/download").content)) as z:
                        if word:
                            filename=next(f for f in z.namelist() if f.startswith("002_"))
                            assert "信息公开" in Document(BytesIO(z.read(filename))).tables[0].cell(0,1).text
                        else:
                            assert "信息公开" in load_workbook(BytesIO(z.read("公文汇总.xlsx"))).active["A5"].value
                    report.append("Word 24/24" if word else "PDF + rules + Excel 2/2")
                plan=post("catalog/profiles",json=dict(name="分类测试",options=dict(pool=[dict(package=pkg)])))
                opts=get("catalog/profiles/"+plan["id"]).json()["options"]
                cat=post("catalog/runs",json=dict(document_ids=docs,options=opts))
                query="runs/"+cat["id"]
                for _ in range(300):
                    state=get(query).json()
                    if state["status"]=="completed":
                        break
                    time.sleep(.1)
                with ZipFile(BytesIO(get(query+"/download").content)) as z:
                    sheet=load_workbook(BytesIO(z.read("公文汇总.xlsx"))).active
                    assert sheet.parent["分类与档号"]["J2"].value
                    assert sheet["A2"].value.startswith("11_") and sheet["F3"].value==1
                revised=post(query+"/revise",json={"edits":[dict(position=0,field="main_title",value="复核测试")]})
                result="runs/"+revised["id"]
                for _ in range(300):
                    if get(result).json()["status"]=="completed":
                        break
                    time.sleep(.1)
                with ZipFile(BytesIO(get(result+"/download").content)) as z:
                    assert load_workbook(BytesIO(z.read("公文汇总.xlsx"))).active["D2"].value=="复核测试"
                report.append("Archive catalog + file metadata + revision")
                if (home/"OCR-Reader").is_dir():
                    p=next((sample/"pdf").glob("13_*"))
                    uid=post("documents",files={"file":(p.name,p.read_bytes())})["id"]
                    path="documents/"+uid
                    assert post(path+"/spans")["status"]=="no_text"
                    response=c.post(path+"/ocr",timeout=240)
                    assert response.is_success,response.text
                    rows=get(path+"/spans").json()["spans"]
                    assert any("办公室" in s["text"] and s["ocr_score"] for s in rows)
                    report.append("PP-OCRv5 local scan + bbox: "+str(len(rows)))
            service.stop()
            backup(data,folder/"snapshot.zip")
            old=restore(data,folder/"snapshot.zip")
            assert (old/"app.db").is_file()
            with httpx.Client(base_url=service.start()+"api/v1/",timeout=30,trust_env=False) as c:
                assert len(get("catalog/profiles").json())==1
                assert len(get("runs").json())==4
                assert get(endpoint+"/download").content.startswith(b"PK")
            report.append("backup + restore + restart")
        finally:
            service.stop()
    (home/"verify.txt").write_text("\n".join(report+["PASS"]),encoding="utf8")

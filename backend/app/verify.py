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
            service.stop()
            backup(data,folder/"snapshot.zip")
            old=restore(data,folder/"snapshot.zip")
            assert (old/"app.db").is_file()
            with httpx.Client(base_url=service.start()+"api/v1/",timeout=30,trust_env=False) as c:
                assert len(get("runs").json())==2
                assert get(endpoint+"/download").content.startswith(b"PK")
            report.append("backup + restore + restart")
        finally:
            service.stop()
    (home/"verify.txt").write_text("\n".join(report+["PASS"]),encoding="utf8")


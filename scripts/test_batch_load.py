"""Local load check with synthetic documents only; never touches user data."""
from pathlib import Path
import json,sys,time
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"backend"))
from app.main import create_app


def check(n):
    with TemporaryDirectory() as folder,TestClient(create_app(Path(folder))) as c:
        start=time.monotonic()
        pkg=json.loads((root/"examples/rules/extended.json").read_text(encoding="utf8"))
        rule=c.post("/api/v1/rulesets/import",json=pkg).json()
        ids=[]
        samples=[next((root/"examples/pdf").glob(str(i)+"_*")).read_bytes() for i in (11,12)]
        for i in range(n):
            ids.append(c.post("/api/v1/documents",files={"file":(f"{i:03}.pdf",samples[i%2])}).json()["id"])
        print("Uploaded",n,round(time.monotonic()-start,2),flush=True)
        t=c.post("/api/v1/templates",files={"file":("list.xlsx",next((root/"examples/templates").glob("02*.xlsx")).read_bytes())}).json()
        cfg=t["config"]
        cfg.update(mode="aggregate",start_row=4,mappings=[dict(field=k,target=col+"4") for k,col in zip(
            ["main_title","doc_number","issuing_agency","issue_date","recipient"],"ABCDE")])
        c.put("/api/v1/templates/"+t["id"],json=dict(version=1,name="load",config=cfg)).raise_for_status()
        r=c.post("/api/v1/runs",json=dict(document_ids=ids,ruleset_id=rule["id"],rule_version=1,
                      template_id=t["id"],template_version=2)).json()
        url="/api/v1/runs/"+r["id"]
        while r["status"] in ("queued","running","exporting"):
            time.sleep(.3)
            r=c.get(url).json()
            assert time.monotonic()-start<900
        print(r["status"],r["summary"],r["current"],round(time.monotonic()-start,2),flush=True)
        assert r["status"]=="completed" and r["summary"]["written"]==5*n and r["summary"]["review"]==0
        assert all(x["matched"]==n for x in r["stats"].values())
        from io import BytesIO
        from zipfile import ZipFile
        from openpyxl import load_workbook
        with ZipFile(BytesIO(c.get(url+"/download").content)) as z:
            sheet=load_workbook(BytesIO(z.read("公文汇总.xlsx"))).active
            assert sheet.max_row==3+n
            for i in range(n):
                assert sheet.cell(4+i,2).value==f"示办〔2025〕{11+i%2}号"
        print("All rows verified")


if __name__=="__main__":
    check(int(sys.argv[1]) if len(sys.argv)>1 else 50)


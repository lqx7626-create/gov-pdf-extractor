from io import BytesIO
import json
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import load_workbook,Workbook
import pytest

from app.main import create_app,ROOT
from app.excel import literal,transform,Transform

API="/api/v1"
T=API+"/templates"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        yield c


def upload(c,n):
    f=next((ROOT/"examples/pdf").glob(f"{n:02}_*"))
    uid=c.post(API+"/documents",files={"file":(f.name,f.read_bytes())}).json()["id"]
    c.post(API+"/documents/"+uid+"/spans")
    return uid


def template(c,n):
    f=next((ROOT/"examples/templates").glob(f"{n:02}_*"))
    raw=f.read_bytes()
    result=c.post(T,files={"file":(f.name,raw)})
    assert result.status_code==201,result.text
    t=result.json()
    path=T+"/"+t["id"]
    assert c.get(path+"/file").content==raw
    return path,t


def job(c,docs):
    rules=json.loads((ROOT/"examples/rules/extended.json").read_text(encoding="utf8"))
    saved=c.post(API+"/rulesets/import",json=rules).json()
    return dict(version=2,ruleset_id=saved["id"],rule_version=1,document_ids=[upload(c,n) for n in docs])


def save(c,path,t,maps,agg=False):
    cfg=t["config"]
    cfg["mappings"]=maps
    if agg:
        cfg.update(mode="aggregate",start_row=4)
    return c.put(path,json=dict(name="测试模板",config=cfg,version=t["version"]))


def test_aggregate(client):
    c=client
    path,t=template(c,2)
    request=job(c,[11,12,6])
    custom=json.loads((ROOT/"examples/rules/extended.json").read_text(encoding="utf8"))["fields"]
    key=next(x["key"] for x in custom if x["name"]=="份数")
    maps=[dict(target="A4",field="main_title"),dict(target="B4",field="doc_number"),
          dict(target="C4",field="issuing_agency"),
          dict(target="D4",field="issue_date",transform=[dict(name="date_format",param="YYYY-MM-DD")]),
          dict(target="E4",field="recipient",transform=[dict(name="join",param="、")]),
          dict(target="F4",field=key)]
    assert save(c,path,t,maps,True).is_success
    assert save(c,path,t,maps,True).status_code==409
    result=c.post(path+"/fill",json=request)
    assert result.is_success,result.text
    result=result.json()
    files=API+"/excel-runs/"+result["id"]+"/files/"
    assert result["review"]>0
    sheet=load_workbook(BytesIO(c.get(files+"3").content)).active
    assert sheet["A5"].value=="关于开展信息公开工作的通知"
    assert sheet["F5"].value==24
    assert sheet["D5"].value.strftime("%Y-%m-%d")=="2025-06-12"
    assert sheet["E5"].value=="各示例区办公室、市服务中心、清溪示例市各有关单位"
    assert sheet["D6"].value is None
    assert sheet["A4"].style_id==sheet["A5"].style_id
    trace=c.get(files+"2").json()
    assert len(trace["records"])==18
    entry=next(r for r in trace["records"] if r["target"]=="D6")
    assert entry["status"]=="conflict"
    assert len(entry["extraction"]["candidates"])==2
    assert trace["records"][0]["extraction"]["sources"][0]["page"]==1
    review=load_workbook(BytesIO(c.get(files+"1").content)).active
    assert review.max_row==result["review"]+2
    with ZipFile(BytesIO(c.get(files+"0").content)) as z:
        assert set(z.namelist())=={"复核清单.xlsx","来源追溯.json","公文汇总.xlsx"}
    assert c.delete(path).is_success
    assert c.get(path).status_code==404
    assert c.get(files+"3").is_success


def test_single(client):
    path,t=template(client,1)
    original=client.get(path+"/file").content
    maps=[dict(target="B3",field="main_title"),dict(target="B9",field="attachments"),
          dict(target="D5",field="issue_date",transform=[dict(name="join")])]
    assert save(client,path,t,maps).is_success
    request=job(client,[11,12])
    result=client.post(path+"/fill",json=request).json()
    assert result["written"]==4 and result["review"]==2
    assert len(result["outputs"])==2
    for i,topic in enumerate(["便民服务","信息公开"]):
        response=client.get(API+"/excel-runs/"+result["id"]+"/files/"+str(i+3))
        ws=load_workbook(BytesIO(response.content)).active
        assert topic in ws["B3"].value and "B3:D3" in ws.merged_cells
        assert ws["B9"].value==topic+"实施方案\n进度登记表"
        assert ws["D5"].value is None
    assert client.get(path+"/file").content==original


@pytest.mark.parametrize("address",["A2","D3","A0","XFE1","A1048577"])
def test_bad_target(client,address):
    path,t=template(client,1)
    assert save(client,path,t,[dict(target=address,field="main_title")]).status_code==422


def test_formula_protection(client):
    wb=Workbook()
    ws=wb.active
    ws["A1"]="=1+1"
    literal(ws["B1"],"=1+2")
    f=BytesIO()
    wb.save(f)
    assert load_workbook(BytesIO(f.getvalue())).active["B1"].data_type=="s"
    t=client.post(T,files={"file":("demo.xlsx",f.getvalue())}).json()
    path=T+"/"+t["id"]
    assert save(client,path,t,[dict(target="A1",field="main_title")]).status_code==422
    dup=dict(target="C1",field="main_title")
    assert save(client,path,t,[dup,dup]).status_code==422
    assert client.post(T,files={"file":("bad.xlsx",b"junk")}).status_code==422
    assert transform(" A B C ",[Transform(name="remove_spaces"),Transform(name="truncate",param="2")])[0]=="AB"


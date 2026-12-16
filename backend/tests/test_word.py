from io import BytesIO
import json
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import create_app,ROOT
from app.word import WordTemplate

API="/api/v1"
T=API+"/templates"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        yield c


def setup(c):
    raw=next((ROOT/"examples/templates").glob("03*.docx")).read_bytes()
    template=c.post(T,files={"file":("form.docx",raw)}).json()
    path=T+"/"+template["id"]
    assert template["target_type"]=="word"
    assert c.get(path+"/file").content==raw
    assert c.get(T).json()==[]
    assert c.get(T+"?target_type=word").json()==[template]
    targets=c.get(path+"/word-targets").json()
    assert len(targets)==12
    data=json.loads((ROOT/"examples/rules/extended.json").read_text(encoding="utf8"))
    rules=c.post(API+"/rulesets/import",json=data).json()
    names={x["name"]:x["key"] for x in rules["fields"]}
    cfg=template["config"]
    for item in targets:
        ops=[dict(name="date_format",param="YYYY年M月D日")] if item["hint"]=="成文日期" else []
        cfg["mappings"].append(dict(field=names[item["hint"]],target=item["target"],transform=ops))
    return path,dict(name="处理签",version=1,config=cfg),rules["id"]


def upload(c,n):
    pdf=next((ROOT/"examples/pdf").glob(f"{n:02}_*"))
    uid=c.post(API+"/documents",files={"file":(pdf.name,pdf.read_bytes())}).json()["id"]
    assert c.post(API+"/documents/"+uid+"/spans").is_success
    return uid


def test_end_to_end(client):
    c=client
    path,body,rid=setup(c)
    raw=c.get(path+"/file").content
    preview=Document(BytesIO(c.get(path+"/word-preview").content))
    assert "[[GOVFIELD_" in preview.tables[0].cell(0,1).text
    assert c.put(path,json=body).is_success
    exported=c.get(path+"/export").json()
    assert exported["target_type"]=="word"
    assert c.post(path+"/validate",json=exported["config"]).is_success
    payload=dict(version=2,ruleset_id=rid,rule_version=1,document_ids=[upload(c,n) for n in (11,12,6)])
    resp=c.post(path+"/fill",json=payload)
    assert resp.is_success,resp.text
    result=resp.json()
    assert result["documents"]==3 and result["review"]>0
    files=API+"/fill-runs/"+result["id"]+"/files/"
    with ZipFile(BytesIO(c.get(files+"0").content)) as z:
        assert len(z.namelist())==5
        records=json.loads(z.read("来源追溯.json"))["records"]
        assert len(records)==36
        assert all(r["locations"] for r in records)
        review=load_workbook(BytesIO(z.read("复核清单.xlsx"))).active
        assert review.max_row==result["review"]+2
    for i,topic in enumerate(["便民服务","信息公开"]):
        d=Document(BytesIO(c.get(files+str(3+i)).content))
        table=d.tables[0]
        assert table.cell(0,1).text=="关于开展"+topic+"工作的通知"
        assert table.cell(0,1).paragraphs[0].runs[0].bold
        assert table.cell(2,1).text==f"示办〔2025〕{11+i}号"
        assert table.cell(2,3).text==f"2025年6月{11+i}日"
        assert table.cell(6,1).text==topic+"实施方案\n进度登记表"
        assert len(d.element.xpath(".//w:bookmarkStart"))==1
        assert "[[GOVFIELD_" not in d.element.xml
        assert "{{" not in d.element.xml
    assert Document(BytesIO(c.get(files+"5").content)).tables[0].cell(2,3).text==""
    assert c.get(path+"/file").content==raw


@pytest.mark.parametrize("target",["cell:1:1:1","cell:1:2:3","bookmark:missing","placeholder:未知","B3"])
def test_invalid_target(client,target):
    path,body,_=setup(client)
    body["config"]["mappings"][0]["target"]=target
    assert client.put(path,json=body).status_code==422


def test_cross_runs_and_repetition():
    d=Document()
    p=d.add_paragraph()
    p.add_run("前{{主").bold=True
    p.add_run("标题}}中{{日期}}后{{主标题}}").italic=True
    p=d.add_paragraph("原文")
    start=OxmlElement("w:bookmarkStart")
    start.set(qn("w:name"),"Name")
    start.set(qn("w:id"),"7")
    p._p.append(start)
    p.add_run("旧值").bold=True
    end=OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"),"7")
    p._p.append(end)
    p.add_run("结尾")
    b=BytesIO()
    d.save(b)
    t=WordTemplate(b.getvalue())
    t.apply({"placeholder:主标题":"甲{{日期}}","placeholder:日期":"乙","bookmark:Name":"新值"})
    assert t.doc.paragraphs[0].text=="前甲{{日期}}中乙后甲{{日期}}"
    assert t.doc.paragraphs[0].runs[1].italic
    assert t.doc.paragraphs[1].text=="原文新值结尾"
    assert t.doc.paragraphs[1].runs[1].bold


def test_bad_docx(client):
    assert client.post(T,files={"file":("bad.docx",b"broken")}).status_code==422


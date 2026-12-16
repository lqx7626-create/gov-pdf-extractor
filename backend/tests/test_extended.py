import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app,ROOT
from app.extensions import typed

API="/api/v1"
D=API+"/documents"
R=API+"/rulesets"


def upload(c,n):
    path=next((ROOT/"examples/pdf").glob(f"{n}_*"))
    doc=c.post(D,files={"file":(path.name,path.read_bytes())}).json()["id"]
    assert c.post(f"{D}/{doc}/spans").is_success
    return doc


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        yield c


def annotate(c):
    doc=upload(c,11)
    custom=c.post(API+"/fields",json={"name":"份数","type":"number"}).json()["key"]
    rows=c.get(f"{D}/{doc}/spans").json()["spans"]
    groups={"header_agency":[1],"issuing_agency":[2],"doc_number":[3],"main_title":[4],
            "subtitle":[5],"recipient":[6,7],custom:[9],"attachments":[10,11],
            "signing_agency":[12],"issue_date":[13],"cc":[14],"print_date":[15]}
    for field,indices in groups.items():
        selected=[rows[i] for i in indices]
        a,b,x,y=zip(*(s["bbox"] for s in selected))
        res=c.put(f"{D}/{doc}/annotations/{field}",json=dict(page=1,bbox=[min(a),min(b),max(x),max(y)],
                  span_ids=[s["id"] for s in selected]))
        assert res.is_success,res.text
    return c.post(R+"/generate",json={"document_id":doc}).json(),custom


def test_full(client,tmp_path):
    data,custom=annotate(client)
    for r in data["results"]:
        assert r["status"]=="matched",(r["field"],r["message"],r["candidates"])
    saved=client.post(R,json=dict(name="示例市完整公文",rules=data["rules"]))
    assert saved.status_code==201,saved.text
    package=client.get(R+"/"+saved.json()["id"]+"/export").json()
    assert package["schema_version"]=="1.1"
    with TestClient(create_app(tmp_path/"another")) as c:
        copy=c.post(R+"/import",json=package)
        assert copy.status_code==201,copy.text
        assert len(c.get(API+"/fields").json())==12
        uid=upload(c,12)
        answer=c.post(R+"/"+copy.json()["id"]+"/dry-run",json={"document_id":uid}).json()
        actual={s["field"]:s["value"] for s in answer["results"]}
        assert actual=={"main_title":"关于开展信息公开工作的通知","doc_number":"示办〔2025〕12号",
            "header_agency":"清溪示例市办公室文件","issuing_agency":"清溪示例市办公室",
            "subtitle":"——信息公开专项工作安排","recipient":["各示例区办公室","市服务中心","清溪示例市各有关单位"],
            "signing_agency":"清溪示例市办公室","issue_date":"2025-06-12","print_date":"2025-06-13",
            "cc":["示例市档案馆","示例市政务中心"],"attachments":["信息公开实施方案","进度登记表"],custom:24}
        assert all(r["sources"] and r["sources"][0]["span_ids"] for r in answer["results"])


def test_no_cycle(client):
    data,_=annotate(client)
    rules=data["rules"]
    next(r for r in rules if r["field"]=="main_title")["locate"]["anchor"]="subtitle"
    assert client.post(R,json=dict(name="cycle",rules=rules)).status_code==422


def test_old(client):
    pkg=json.loads((ROOT/"examples/rules/demo.json").read_text(encoding="utf8"))
    assert client.post(R+"/import",json=pkg).status_code==201


@pytest.mark.parametrize("kind,text,value",[("number","0",0),("number","1.5",1.5),
    ("text","测试","测试"),("date","2024年2月29日","2024-02-29"),("list","甲、乙",["甲","乙"])])
def test_types(kind,text,value):
    assert typed("值："+text,SimpleNamespace(prefix="值",data_type=kind,field="x"))==value


def test_invalid(client):
    assert client.post(API+"/fields",json={"name":"主标题","type":"text"}).status_code==409
    assert client.post(API+"/fields",json={"name":"数据","type":"python"}).status_code==422
    with pytest.raises(ValueError):
        typed("2025年2月29日",SimpleNamespace(prefix="",data_type="date"))



def test_conditions_and_list_validation(client):
    data,_=annotate(client)
    doc=upload(client,12)
    rule=next(r for r in data["rules"] if r["field"]=="cc")
    rule["locate"]["anchor"]=None
    def result():
        response=client.post(R+"/draft/dry-run",json=dict(document_id=doc,rules=[rule]))
        assert response.is_success,response.text
        return response.json()["results"][0]
    rule["match"]=[dict(type="keyword",value="档案馆"),dict(type="prefix",value="抄送"),dict(type="suffix",value="中心。")]
    assert result()["status"]=="matched"
    rule["match"][0]["value"]="不存在"
    assert result()["status"]=="missing"
    rule["logic"]="any"
    assert result()["status"]=="matched"
    rule["match"].append(dict(type="not_regex",value="档案馆"))
    assert result()["status"]=="missing"
    rule["match"][-1]["enabled"]=False
    rule["max_len"]=2
    assert result()["status"]=="review"
    rule["max_len"]=100
    rule["allowed"]=["示例市档案馆"]
    assert result()["value"] is None
    rule["allowed"].append("示例市政务中心")
    assert result()["value"]==rule["allowed"]


def test_bundle_and_shutdown():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as d, TestClient(create_app(Path(d))) as c:
        pkg=json.loads((ROOT/"examples/rules/extended.json").read_text(encoding="utf8"))
        saved=c.post(R+"/import",json=pkg)
        assert saved.status_code==201
        uid=upload(c,12)
        results=c.post(R+"/"+saved.json()["id"]+"/dry-run",json={"document_id":uid}).json()["results"]
        assert len(results)==12 and all(x["status"]=="matched" for x in results)


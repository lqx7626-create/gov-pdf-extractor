from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from app.main import create_app, ROOT
from app.rules import Rule, execute

DOCS="/api/v1/documents/"
API="/api/v1/rulesets/"


def upload(client,n):
    raw=next((ROOT/"examples/pdf").glob(f"{n:02}_*")).read_bytes()
    uid=client.post(DOCS.rstrip("/"),files={"file":("demo.pdf",raw)}).json()["id"]
    assert client.post(DOCS+uid+"/spans").is_success
    return uid


@pytest.fixture(scope="module")
def draft(tmp_path_factory):
    with TestClient(create_app(tmp_path_factory.mktemp("engine"))) as client:
        uid=upload(client,1)
        rows=client.get(DOCS+uid+"/spans").json()["spans"]
        for field,start in [("main_title","关于"),("doc_number","云示办"),("issue_date","2025年")]:
            s=next(s for s in rows if s["text"].startswith(start))
            assert client.put(DOCS+uid+"/annotations/"+field,json=dict(
                page=1,bbox=s["bbox"],span_ids=[s["id"]])).is_success
        data=client.post(API+"generate",json=dict(document_id=uid)).json()
        assert all(r["status"]=="matched" for r in data["results"]),data
        yield client,data["rules"]


@pytest.mark.parametrize("n",[2,3,4,5,6,7,8,10])
def test_new_samples(draft,n):
    client,rules=draft
    uid=upload(client,n)
    response=client.post(API+"draft/dry-run",json=dict(document_id=uid,rules=rules))
    result={r["field"]:r for r in response.json()["results"]}
    title=result["main_title"]
    day=result["issue_date"]
    if n==10:
        assert all(r["value"] is None for r in result.values())
        return
    if n==7:
        assert title["status"]=="review" and result["doc_number"]["status"]=="missing"
    else:
        assert result["doc_number"]["value"]==f"云示办〔2025〕{n+10}号"
        assert title["value"].endswith("通知")
        assert len(title["sources"])==(n if n in (2,3) else 1)
        if n==8:
            assert len(title["sources"][0]["span_ids"])==2
    if n==6:
        assert day["status"]=="conflict" and day["value"] is None
        assert len(day["candidates"])==2
    else:
        assert day["value"]=="2025-06-18"
        assert day["sources"][0]["page"]==(2 if n==5 else 1)


@pytest.mark.parametrize("invalid",["regex","long","transform","anchor","region"])
def test_bad_drafts(draft,invalid):
    client,original=draft
    rules=deepcopy(original)
    r=next(r for r in rules if r["field"]=="doc_number")
    if invalid in ("regex","long"):
        r["match"][0]["value"]="(" if invalid=="regex" else "a"*513
    elif invalid=="transform":
        r["post"]=["unknown"]
    elif invalid=="anchor":
        r["locate"]["anchor"]="doc_number"
    else:
        r["locate"]["region"]=[0,1,0,0]
    assert client.post(API+"draft/dry-run",json=dict(document_id="test",rules=rules)).status_code==422


def test_validation_and_timeout(draft):
    rule=Rule.model_validate(next(r for r in draft[1] if r["field"]=="issue_date"))
    row=SimpleNamespace(id=1,page=1,block_no=1,line_no=1,bbox=[.55,.7,.75,.75],
                        size=16,flags=0,text="2025年2月30日")
    assert execute([rule],[row],1)[0]["status"]=="review"
    rule.match[0].value="^(a+)+$"
    row.text="a"*9900+"!"
    assert execute([rule],[row],1)[0]["status"]=="error"



def test_library(draft, tmp_path):
    _, rules=draft
    body={"name":"示例公文","rules":rules}
    with TestClient(create_app(tmp_path)) as c:
        created=c.post(API.rstrip("/"),json=body)
        assert created.status_code==201,created.text
        path=API+created.json()["id"]
        first=c.get(path+"/export").json()
        assert first["rules"]==rules and first["version"]==1
        assert "document_id" not in first
        body=dict(body,name="第二版",base_version=1)
        assert c.put(path,json=body).json()["version"]==2
        assert c.put(path,json=body).status_code==409
    with TestClient(create_app(tmp_path)) as c:
        assert c.get(path).json()["version"]==2
        assert c.get(path+"/export?version=1").json()==first
        assert c.get(path+"?version=999").status_code==404
        added=c.post(API+"import",json=first)
        assert added.status_code==201
        assert added.json()["id"]!=created.json()["id"]
        assert len(c.get(API.rstrip("/")).json())==3
        uid=upload(c,3)
        trial=c.post(API+added.json()["id"]+"/dry-run",json={"document_id":uid})
        assert len(trial.json()["results"])==3
        assert all(r["status"]=="matched" for r in trial.json()["results"])


@pytest.mark.parametrize("change",["schema","fields","anchor","transform","name"])
def test_import_rejects_invalid(draft,change):
    c,rules=draft
    saved=c.post(API.rstrip("/"),json=dict(name="用于校验",rules=rules)).json()
    data=c.get(API+saved["id"]+"/export").json()
    if change=="schema":
        data["schema_version"]="99"
    elif change=="anchor":
        data["rules"]=[r for r in data["rules"] if r["field"]!="doc_number"]
    elif change=="transform":
        data["rules"][0]["post"]=["unknown"]
    elif change=="name":
        data["name"]="../test"
    else:
        data["fields"]=[]
    assert c.post(API+"import",json=data).status_code==422

import pytest
from fastapi.testclient import TestClient
from app.main import create_app, ROOT

API = "/api/v1/documents"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        yield c


@pytest.mark.parametrize("n", range(1,11))
def test_samples(client, n):
    path = next((ROOT / "examples/pdf").glob(f"{n:02}_*.pdf"))
    payload = path.read_bytes()
    resp = client.post(API, files={"file": (path.name, payload)})
    assert resp.status_code == 201, resp.text
    info = resp.json()
    url = API + "/" + info["id"]
    assert info["page_count"] == (2 if n == 5 else 1)
    assert client.get(url + "/file").content == payload
    assert client.get(url + "/spans").status_code == 409
    assert client.post(url+"/spans").json()["status"] == ("no_text" if n==10 else "ready")
    part = client.get(url+"/spans").json()
    rows = part["spans"]
    assert part["page"]["span_count"] == len(rows)
    assert bool(rows) == (n != 10)
    for row in rows:
        a,b,c,d = row["bbox"]
        assert 0 <= a < c <= 1 and 0 <= b < d <= 1
        assert row["font"] and row["size"] > 0
    if n != 10:
        assert "云岚示例市办公室文件" in [s["text"] for s in rows]
    if n == 8:
        assert "关于开展便" in [s["text"] for s in rows]
    if n == 5:
        assert "2025年6月18日" in [s["text"] for s in client.get(url+"/spans?page=2").json()["spans"]]
    if n == 9:
        assert part["page"]["rotation"] == 90
        assert rows[0]["bbox"][0] > 0.9
    assert client.post(url+"/spans").is_success
    assert client.get(url+"/spans").json() == part
    assert client.get(url+"/spans?page=0").status_code == 404
    assert client.get(url+"/pages/1/image").content.startswith(b"\x89PNG")
    assert client.get(API).json()[0] == client.get(url).json()


@pytest.mark.parametrize("filename,raw", [("x.pdf",b"abc"), ("x.pdf",b"%PDF-123"), ("a.txt",b"%PDF-")])
def test_invalid(client, filename, raw):
    assert client.post(API, files={"file":(filename,raw)}).status_code in (415,422)
    assert client.get(API).json() == []


def test_service(client):
    assert client.get("/api/v1/health").json()["database"] == "ok"
    assert client.get(API+"/unknown").status_code == 404
    assert client.post(API,headers={"Origin":"https://example.com"}).status_code == 403
    assert "公文解析台" in client.get("/").text



def test_annotations(client):
    raw = next((ROOT / "examples/pdf").glob("05*")).read_bytes()
    doc = client.post(API, files={"file":("two.pdf",raw)}).json()
    url = API+"/"+doc["id"]
    client.post(url+"/spans")
    rows = client.get(url+"/spans?page=2").json()["spans"]
    endpoint = url+"/annotations"
    field = endpoint+"/issue_date"
    for row in rows[:2]:
        data = dict(page=2, bbox=row["bbox"], span_ids=[row["id"]])
        assert client.put(field, json=data).json()["text"] == row["text"]
    assert len(client.get(endpoint).json()) == 1
    for change in [dict(page=1), dict(bbox=[0,0,0,1]), dict(bbox=[0,0,0.01,0.01]), dict(span_ids=[])]:
        assert client.put(field, json=data | change).status_code == 422
    assert client.put(endpoint+"/unknown",json=data).status_code == 422
    assert client.delete(field).is_success
    assert client.get(endpoint).json() == []

import json
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from app.main import create_app, ROOT
from app.backup import backup, restore, recover, valid_path


@pytest.fixture
def data(tmp_path):
    directory=tmp_path/"data"
    pdf=next((ROOT/"examples/pdf").glob("11_*.pdf"))
    with TestClient(create_app(directory)) as c:
        assert c.post("/api/v1/documents",files={"file":(pdf.name,pdf.read_bytes())}).status_code==201
    return directory


def test_roundtrip(data,tmp_path):
    dest=tmp_path/"备份.zip"
    backup(data,dest)
    (data/"later").touch()
    old=restore(data,dest)
    assert (old/"later").exists() and not (data/"later").exists()
    assert next((data/"documents").iterdir()).read_bytes()==next((old/"documents").iterdir()).read_bytes()
    with pytest.raises(ValueError):
        backup(data,dest)
    with pytest.raises(ValueError):
        backup(data,data/"bad.zip")


@pytest.mark.parametrize("bad",["../other","app.db"])
def test_corruption(data,tmp_path,bad):
    dest=tmp_path/"bad.zip"
    with ZipFile(dest,"w") as z:
        files={bad:"bogus","app.db":"bogus"}
        for f in files:
            z.writestr(f,b"bad")
        z.writestr("manifest.json",json.dumps(dict(format="gov-pdf-backup/1",files=files)))
    with pytest.raises(ValueError):
        restore(data,dest)
    assert (data/"app.db").exists() and not (tmp_path/"other").exists()
    assert not list(tmp_path.glob("data-before-*"))


def test_missing_source(data,tmp_path):
    next((data/"documents").iterdir()).unlink()
    with pytest.raises(ValueError):
        backup(data,tmp_path/"missing.zip")
    assert not (tmp_path/"missing.zip").exists()


def test_interrupted_restore(data,tmp_path):
    old=tmp_path/"data-before-20260101"
    data.rename(old)
    (tmp_path/".restore-pending").write_text(old.name)
    recover(data)
    assert (data/"app.db").is_file()
    assert not valid_path("outputs/"+32*"a"+"/../bad.xlsx")
    assert not valid_path("documents/"+32*"a"+".exe")


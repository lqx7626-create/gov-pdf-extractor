"""Offline snapshots. Only call after stopping the local HTTP server and workers."""
import json
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

FORMAT="gov-pdf-backup/1"
ID=re.compile(r"[a-f0-9]{32}")
ROOTS=("documents","templates","outputs","batches")


def valid_path(name):
    parts=name.split("/")
    if name=="app.db":
        return True
    if len(parts) not in (2,3) or not ID.fullmatch(parts[1]):
        return False
    if len(parts)==2:
        return parts[0] in ("documents","templates")
    return (parts[0] in ("outputs","batches") and not getattr(os.path,"isreserved",lambda s: Path(s).is_reserved())(parts[2])
            and not re.search(r'[\\:*?"<>|\x00-\x1f]',parts[2])
            and parts[2].lower().endswith((".zip",".docx",".xlsx",".json",".jsonl")))


def transfer(source,dest=None):
    h=sha256()
    while chunk:=source.read(1024*1024):
        h.update(chunk)
        if dest is not None:
            dest.write(chunk)
    return h.hexdigest()


def inspect_db(folder):
    with closing(sqlite3.connect((folder/"app.db").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("pragma trusted_schema=OFF")
        if db.execute("pragma quick_check").fetchone()!=("ok",):
            raise ValueError("数据库完整性检查失败")
        tables={row[0] for row in db.execute("select name from sqlite_master where type='table'")}
        if not {"documents","fill_templates","rule_versions","runs","excel_runs"}<=tables:
            raise ValueError("不是本程序的数据库")
        for table,sub in [("documents","documents"),("fill_templates","templates")]:
            for uid,digest in db.execute(f"select id,sha256 from {table}"):
                if not ID.fullmatch(uid):
                    raise ValueError("文档编号无效")
                path=folder/sub/uid
                if not path.is_file():
                    raise ValueError("备份缺少原始文档或模板")
                with path.open("rb") as f:
                    if transfer(f)!=digest:
                        raise ValueError("文档或模板与数据库不符")
        for uid,summary in db.execute("select id,summary from excel_runs"):
            if not ID.fullmatch(uid) or any(not valid_path("outputs/"+uid+"/"+s)
                for s in json.loads(summary)["outputs"]):
                raise ValueError("输出路径无效")
        for uid, in db.execute("select id from runs"):
            if not ID.fullmatch(uid):
                raise ValueError("任务编号无效")


def backup(data,dest):
    data=data.resolve()
    dest=dest.resolve()
    if dest.is_relative_to(data) or dest.exists():
        raise ValueError("请选择 data 文件夹外的新文件名")
    temp=dest.with_name("."+uuid4().hex+".tmp")
    try:
        with tempfile.TemporaryDirectory(dir=data.parent) as folder:
            snapshot=Path(folder)/"app.db"
            if not (data/"app.db").is_file():
                raise ValueError("尚未建立数据库")
            with closing(sqlite3.connect(data/"app.db")) as src, closing(sqlite3.connect(snapshot)) as dst:
                src.backup(dst)
            paths=[(snapshot,"app.db")]
            for sub in ROOTS:
                root=data/sub
                if root.is_symlink() or getattr(root,"is_junction",lambda:False)():
                    raise ValueError("数据目录包含链接，无法安全备份")
                for file in root.rglob("*"):
                    if file.is_symlink() or getattr(file,"is_junction",lambda:False)():
                        raise ValueError("数据目录包含链接，无法安全备份")
                    name=file.relative_to(data).as_posix()
                    if file.is_file() and valid_path(name):
                        paths.append((file,name))
            inspect_db(data)
            if len(paths)>=200000:
                raise ValueError("数据文件数量超过备份容量，请关闭程序后完整复制 data 文件夹")
            hashes={}
            with ZipFile(temp,"x",ZIP_DEFLATED,compresslevel=2) as archive:
                for file,name in paths:
                    with file.open("rb") as f,archive.open(name,"w",force_zip64=True) as target:
                        hashes[name]=transfer(f,target)
                manifest=json.dumps(dict(format=FORMAT,files=hashes),ensure_ascii=False).encode()
                if len(manifest)>32*1024**2:
                    raise ValueError("备份索引过大，请关闭程序后完整复制 data 文件夹")
                archive.writestr("manifest.json",manifest)
        with ZipFile(temp) as archive:
            if archive.testzip():
                raise ValueError("备份校验失败")
        temp.rename(dest)
    finally:
        temp.unlink(missing_ok=True)


def recover(data):
    # A crash between the two renames must never open a blank database.
    marker=data.parent/".restore-pending"
    if marker.is_file():
        old=marker.read_text(encoding="ascii")
        if not re.fullmatch(r"data-before-[0-9-]+",old):
            raise ValueError("恢复记录异常，请检查原数据目录")
        if not data.exists():
            (data.parent/old).rename(data)
        marker.unlink()


def restore(data,archive_path):
    recover(data)
    with tempfile.TemporaryDirectory(dir=data.parent) as tmp:
        staged=Path(tmp)/"data"
        staged.mkdir()
        with ZipFile(archive_path) as z:
            entries=z.infolist()
            names={i.filename.casefold() for i in entries}
            if len(entries)>200000 or len(names)!=len(entries) or "manifest.json" not in names:
                raise ValueError("不是有效的公文解析台备份")
            if z.getinfo("manifest.json").file_size>32*1024**2:
                raise ValueError("备份索引异常")
            meta=json.loads(z.read("manifest.json"))
            hashes=meta["files"]
            if meta["format"]!=FORMAT or "app.db" not in hashes or set(z.namelist())!=set(hashes)|{"manifest.json"}:
                raise ValueError("备份版本或文件清单无效")
            if sum(i.file_size for i in entries)+32*1024**2>shutil.disk_usage(tmp).free:
                raise ValueError("剩余空间不足，恢复需要额外空间保留现有数据")
            for name,digest in hashes.items():
                if not valid_path(name):
                    raise ValueError("备份文件路径不合法")
                path=staged/name
                path.parent.mkdir(parents=True,exist_ok=True)
                with z.open(name) as f,path.open("xb") as target:
                    if transfer(f,target)!=digest:
                        raise ValueError("备份内容的 SHA-256 校验失败")
        inspect_db(staged)
        old=data.parent/("data-before-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        marker=data.parent/".restore-pending"
        marker.write_text(old.name,encoding="ascii")
        try:
            data.rename(old)
            staged.rename(data)
        except Exception:
            recover(data)
            raise
        marker.unlink()
        return old

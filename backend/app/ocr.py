"""Optional, local-only OCR for documents with pages missing a text layer."""
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import pymupdf as fitz
from fastapi import HTTPException, Depends
from sqlalchemy import select,insert

from .models import DocumentPage,PageSpan
from .parser import pdf_lock

gate=Lock()
frozen=getattr(sys,"frozen",False)
home=Path(sys.executable).parent if frozen else Path(__file__).resolve().parents[2]
worker=(Path(sys._MEIPASS) if frozen else home/"backend")/"ocr_worker.py"


def convert(lines,height):
    rows=[]
    for text,score,box in lines:
        a,b,c,d=box
        if not (0<=a<c<=1 and 0<=b<d<=1 and 0<=score<=1 and text.strip()):
            continue
        rows.append(dict(text=text.strip(),bbox=box,block_no=len(rows),line_no=0,span_no=0,
                         font="OCR · PP-OCRv5 mobile",size=round((d-b)*height,2),flags=0,
                         ocr_score=round(score,6)))
    return rows


def recognize(path,job,selected=None):
    runtime=home/"OCR-Reader"
    python=runtime/"python/python.exe"
    models=runtime/"paddleocr-service/models/official_models"
    if not python.is_file() or not all((models/("PP-OCRv5_mobile_"+part)/("inference."+ext)).is_file()
                                      for part in ("det","rec") for ext in ("json","pdiparams","yml")):
        raise HTTPException(409,"请把可信便携包中的 OCR-Reader 完整解压到程序旁，再重试")
    with pdf_lock,fitz.open(path,filetype="pdf") as pdf:
        for n,page in enumerate(pdf,1):
            if selected is not None and n not in selected:
                continue
            scale=min(3,2200/max(page.rect.width,page.rect.height))
            page.get_pixmap(matrix=fitz.Matrix(scale,scale)).save(str(job/f"{n}.png"))
    env=os.environ.copy()
    for k in ("PYTHONHOME","PYTHONPATH","PADDLE_PDX_CACHE_HOME"):
        env.pop(k,None)
    proc=subprocess.run([str(python),"-I","-B","-X","utf8",str(worker),str(models),str(job)],
        cwd=job,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=180+30*len(list(job.glob("*.png"))))
    if proc.returncode:
        logging.warning("OCR exit %s",proc.returncode)
        raise HTTPException(422,"本机 OCR 启动或识别失败，请检查模型完整性，并试用纯英文安装路径")


def register(api,session,lookup,files,DocumentInfo):
    @api.post("/documents/{id}/ocr",response_model=DocumentInfo)
    def run(id:str,page:int|None=None,missing_pages:bool=False,db=Depends(session)):
        with gate:
            doc=lookup(db,id)
            if doc.status not in ("no_text","ready"):
                raise HTTPException(409,"请先解析文字层")
            absent=set(db.scalars(select(DocumentPage.page).filter_by(document_id=id,span_count=0)))
            if page is not None:
                absent.intersection_update([page])
            elif doc.status=="ready" and not missing_pages:
                raise HTTPException(409,"已有文字，请指定无文字页面")
            if not absent:
                if missing_pages and page is None:
                    return doc
                raise HTTPException(409,"该页已有文字或页码不存在")
            if len(absent)>50:
                raise HTTPException(422,"单次 OCR 最多 50 页，请在样例界面逐页补识")
            db.rollback()
            try:
                with TemporaryDirectory(dir=files.parent,ignore_cleanup_errors=True) as tmp:
                    job=Path(tmp)
                    if page is None and not missing_pages:
                        recognize(files/id,job)
                    else:
                        recognize(files/id,job,absent)
                    pages=db.scalars(select(DocumentPage).filter_by(document_id=id)).all()
                    total=0
                    for p in pages:
                        if p.page not in absent:
                            continue
                        rows=convert(json.loads((job/f"{p.page}.json").read_text(encoding="utf8")),p.height)
                        if rows:
                            db.execute(insert(PageSpan),[dict(document_id=id,page=p.page,**r) for r in rows])
                        p.span_count=len(rows)
                        total+=len(rows)
                    if not total and not (missing_pages and doc.status=="ready"):
                        raise HTTPException(422,"OCR 未识别到文字，请检查图像清晰度和方向")
                    doc.status="ready"
                    db.commit()
                    return doc
            except subprocess.TimeoutExpired:
                raise HTTPException(504,"本机 OCR 超时，请拆分文件后重试")
            except HTTPException:
                raise
            except Exception:
                logging.exception("OCR failed")
                raise HTTPException(422,"OCR 处理失败，未写入识别结果")

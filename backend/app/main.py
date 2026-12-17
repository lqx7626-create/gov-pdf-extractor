import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pymupdf as fitz
from fastapi import FastAPI, APIRouter, UploadFile, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException as WebError
from sqlalchemy import create_engine, select, insert, URL, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from pydantic import BaseModel, ConfigDict

from .models import Base, Document, DocumentPage, PageSpan
from .parser import read_page, pdf_lock

ROOT = Path(__file__).resolve().parents[2]
LIMIT = 50 * 1024**2


class DocumentInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    original_name: str
    sha256: str
    file_size: int
    page_count: int
    status: str
    created_at: str


def create_app(data: Path = ROOT / "data"):
    files = data / "documents"
    files.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(data / "app.db")),poolclass=NullPool)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        if "ocr_score" not in {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(spans)")}:
            conn.exec_driver_sql("ALTER TABLE spans ADD COLUMN ocr_score FLOAT")
    from .batch import Batch
    batch=Batch(engine,data)
    @asynccontextmanager
    async def lifespan(_app):
        batch.start()
        try:
            yield
        finally:
            batch.close()
            engine.dispose()

    app = FastAPI(lifespan=lifespan, title="公文解析台 · 本地版", docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    api = APIRouter(prefix="/api/v1")

    @app.middleware("http")
    async def local_only(request, call_next):
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and origin != f"http://{request.headers['host']}":
            return JSONResponse({"detail":"请从本机页面提交"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(WebError)
    async def http_error(request, exc):
        return JSONResponse({"detail":exc.detail}, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):
        if "/catalog/" in request.url.path:
            return JSONResponse({"detail":"请检查方案、字段顺序、分隔符、权重、候选规则和抽样数量"},422)
        if "/runs" in request.url.path or "sample-run" in request.url.path:
            return JSONResponse({"detail":"请检查文件选择、抽样数量、规则版本及模板"},422)
        if "/templates" in request.url.path:
            return JSONResponse({"detail":"请检查模板、映射地址、转换参数和所选文件"},422)
        if "/rulesets" in request.url.path:
            return JSONResponse({"detail":"规则格式不正确，请检查版本、字段、条件和坐标"}, 422)
        return JSONResponse({"detail":"请检查文件、页码或标记参数"}, 422)

    def session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    def lookup(db, id, page=None):
        doc = db.get(Document, id)
        if not doc or not (files / doc.id).is_file():
            raise HTTPException(404, "文档不存在")
        if page is not None and not 1 <= page <= doc.page_count:
            raise HTTPException(404, "页码超出范围")
        return doc

    @api.get("/health")
    def health(db: Session = Depends(session)):
        db.execute(text("SELECT 1"))
        return {"status":"ok", "database":"ok"}

    @api.post("/documents", response_model=DocumentInfo, status_code=201)
    def upload(file: UploadFile, db: Session = Depends(session)):
        name = Path(file.filename or "").name
        if not name.lower().endswith(".pdf"):
            raise HTTPException(415, "请上传 PDF 文件")
        raw = file.file.read(LIMIT+1)
        if len(raw) > LIMIT:
            raise HTTPException(413, "单份文件上限为 50 MB")
        if not raw.startswith(b"%PDF-"):
            raise HTTPException(422, "缺少 PDF 文件头")
        try:
            with pdf_lock, fitz.open(stream=raw, filetype="pdf") as pdf:
                if not pdf.is_pdf or pdf.needs_pass or not len(pdf):
                    raise ValueError()
                count = len(pdf)
        except Exception:
            raise HTTPException(422, "文件损坏、为空或需要密码")
        doc = Document(id=uuid4().hex, original_name=name, sha256=sha256(raw).hexdigest(),
                       file_size=len(raw), page_count=count,
                       created_at=datetime.now(timezone.utc).isoformat())
        path = files / doc.id
        try:
            path.write_bytes(raw)
            db.add(doc)
            db.commit()
        except Exception:
            path.unlink(missing_ok=True)
            raise HTTPException(500, "保存失败，请检查本地存储")
        return doc

    @api.get("/documents", response_model=list[DocumentInfo])
    def documents(db: Session = Depends(session)):
        return db.scalars(select(Document).order_by(Document.created_at.desc())).all()

    @api.get("/documents/{id}", response_model=DocumentInfo)
    def detail(id: str, db: Session = Depends(session)):
        return lookup(db, id)

    @api.get("/documents/{id}/file")
    def original(id: str, db: Session = Depends(session)):
        return FileResponse(files / lookup(db, id).id, media_type="application/pdf")

    @api.post("/documents/{id}/spans", response_model=DocumentInfo)
    def parse(id: str, db: Session = Depends(session)):
        with pdf_lock:
            doc = lookup(db, id)
            if doc.status in ("ready", "no_text"):
                return doc
            total = 0
            try:
                with fitz.open(files / id, filetype="pdf") as pdf:
                    for page in pdf:
                        number = page.number + 1
                        rows = read_page(page)
                        db.add(DocumentPage(document_id=id, page=number, width=page.rect.width,
                               height=page.rect.height, rotation=page.rotation, span_count=len(rows)))
                        if rows:
                            db.execute(insert(PageSpan), [
                                dict(document_id=id, page=number, **r) for r in rows])
                        total += len(rows)
                doc.status = "ready" if total else "no_text"
                db.commit()
            except Exception:
                db.rollback()
                doc.status = "failed"
                db.commit()
                raise HTTPException(422, "解析失败，请检查 PDF 文件")
            return doc

    @api.get("/documents/{id}/spans")
    def spans(id: str, page: int = 1, db: Session = Depends(session)):
        doc = lookup(db, id, page)
        meta = db.scalar(select(DocumentPage).filter_by(document_id=id, page=page))
        if meta is None:
            raise HTTPException(409, "请先解析文字层")
        rows = db.scalars(select(PageSpan).filter_by(document_id=id, page=page).order_by(PageSpan.id))
        return {"status":doc.status, "page":meta, "spans":rows.all()}

    @api.get("/documents/{id}/pages/{page}/image")
    def image(id: str, page: int, db: Session = Depends(session)):
        lookup(db, id, page)
        with pdf_lock, fitz.open(files / id, filetype="pdf") as pdf:
            p = pdf[page-1]
            scale = min(2, 1800/max(p.rect.width,p.rect.height))
            return Response(p.get_pixmap(matrix=fitz.Matrix(scale,scale)).tobytes("png"), media_type="image/png")

    from .annotations import register_annotations
    register_annotations(api, session, lookup)
    from .rules import register_rules
    register_rules(api, session, lookup)
    from .library import register_library
    register_library(api, session, lookup)
    from .fields import register_fields
    register_fields(api, session)
    from .excel import register_excel
    register_excel(api, session, lookup, data)
    batch.register(api,session,lookup,parse)
    from . import ocr
    ocr.register(api,session,lookup,files,DocumentInfo)
    app.include_router(api)
    @app.get("/guide")
    def guide():
        home = Path(sys.executable).parent if getattr(sys,"frozen",False) else ROOT
        return FileResponse(home/"使用手册.html",media_type="text/html")
    static = Path(getattr(sys,"_MEIPASS",ROOT)) / "frontend/dist"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app

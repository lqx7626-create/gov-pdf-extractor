from sqlalchemy import Column, Integer, Float, String, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    id = Column(String, primary_key=True)
    original_name = Column(String)
    file_size = Column(Integer)
    sha256 = Column(String)
    page_count = Column(Integer)
    status = Column(String, default="uploaded")
    created_at = Column(String)


class DocumentPage(Base):
    __tablename__ = "pages"
    id = Column(Integer, primary_key=True)
    document_id = Column(ForeignKey("documents.id"))
    page = Column(Integer)
    width = Column(Float)
    height = Column(Float)
    rotation = Column(Integer)
    span_count = Column(Integer)
    __table_args__ = (UniqueConstraint("document_id", "page"),)


class PageSpan(Base):
    __tablename__ = "spans"
    id = Column(Integer, primary_key=True)
    document_id = Column(ForeignKey("documents.id"), index=True)
    page = Column(Integer)
    block_no = Column(Integer)
    line_no = Column(Integer)
    span_no = Column(Integer)
    text = Column(String)
    size = Column(Float)
    ocr_score = Column(Float, nullable=True)
    font = Column(String)
    flags = Column(Integer)
    bbox = Column(JSON)
    __table_args__ = ({"sqlite_autoincrement": True},)



class Annotation(Base):
    __tablename__ = "annotations"
    document_id = Column(ForeignKey("documents.id"), primary_key=True)
    field = Column(String, primary_key=True)
    page = Column(Integer, nullable=False)
    bbox = Column(JSON, nullable=False)
    span_ids = Column(JSON, nullable=False)
    text = Column(String, nullable=False)


class RuleVersion(Base):
    __tablename__ = "rule_versions"
    ruleset_id = Column(String, primary_key=True)
    version = Column(Integer, primary_key=True)
    created_at = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)


class FieldDef(Base):
    __tablename__ = "field_defs"
    key = Column(String, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    type = Column(String, nullable=False)
    description = Column(String, nullable=False, default="")


class FillTemplate(Base):
    __tablename__ = "fill_templates"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    sha256 = Column(String, nullable=False)
    target_type = Column(String, default="excel")
    config = Column(JSON, nullable=False)
    version = Column(Integer, default=1)
    archived = Column(Integer, default=0)


class ExcelRun(Base):
    __tablename__ = "excel_runs"
    id = Column(String, primary_key=True)
    template_id = Column(ForeignKey("fill_templates.id"), nullable=False)
    created_at = Column(String, nullable=False)
    snapshot = Column(JSON, nullable=False)
    summary = Column(JSON, nullable=False)


class Run(Base):
    __tablename__ = "runs"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    status = Column(String, nullable=False)
    created = Column(String, nullable=False)
    finished = Column(String)
    total = Column(Integer, nullable=False)
    completed = Column(Integer, default=0)
    failed = Column(Integer, default=0)
    current = Column(String, default="")
    snapshot = Column(JSON, nullable=False)
    stats = Column(JSON, nullable=False)
    summary = Column(JSON, default=dict)


class RunItem(Base):
    __tablename__ = "run_items"
    run_id = Column(ForeignKey("runs.id"), primary_key=True)
    position = Column(Integer, primary_key=True)
    document_id = Column(ForeignKey("documents.id"), nullable=False)
    filename = Column(String, nullable=False)
    status = Column(String, nullable=False)
    error = Column(String, default="")
    results = Column(JSON, default=list)


class Profile(Base):
    __tablename__ = "catalog_profiles"
    id = Column(String,primary_key=True)
    name = Column(String,nullable=False)
    version = Column(Integer,nullable=False)
    created = Column(String,nullable=False)
    content = Column(JSON,nullable=False)
    __table_args__ = (UniqueConstraint("name","version"),)

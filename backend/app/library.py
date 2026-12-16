"""Immutable rule versions; exported JSON never includes sample texts or file paths."""
import json
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import Depends, HTTPException, Response
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .models import Annotation, RuleVersion
from .rules import Generate, Rule, Strict, execute, spans

from .extensions import ordered
from .models import FieldDef

VALIDATORS={"main_title":"text","doc_number":"number_format","issue_date":"calendar"}


class Content(Strict):
    name: str = Field(min_length=1, max_length=80)
    rules: list[Rule] = Field(min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def title(cls, v):
        v = v.strip()
        if not v or not v.isprintable() or any(c in v for c in '/\\:*?"<>|'):
            raise ValueError("name")
        return v

    @model_validator(mode="after")
    def consistent(self):
        ordered(self.rules)
        keys = {r.field for r in self.rules}
        if len(keys) != len(self.rules):
            raise ValueError("duplicate")
        for r in self.rules:
            if r.locate.anchor and r.locate.anchor not in keys:
                raise ValueError("missing anchor")
            if r.validation != VALIDATORS.get(r.field,"typed"):
                raise ValueError("validator")
        return self

    def dictionary(self):
        return [dict(key=r.field, name=r.field_name, type=r.data_type)
                for r in self.rules]


class Update(Content):
    base_version: int = Field(ge=1)


class Package(Content):
    schema_version: Literal["1.0","1.1"]
    version: int = Field(ge=1)
    fields: list[dict[str,str]] = Field(max_length=64)

    @model_validator(mode="after")
    def check_dictionary(self):
        if self.fields != self.dictionary():
            raise ValueError("fields")
        return self


def latest(db, id, version=None):
    stmt = select(RuleVersion).filter_by(ruleset_id=id)
    if version is not None:
        stmt = stmt.filter_by(version=version)
    row = db.scalar(stmt.order_by(RuleVersion.version.desc()).limit(1))
    if not row:
        raise HTTPException(404, "规则版本不存在")
    return row


def summary(row):
    return dict(id=row.ruleset_id, version=row.version, name=row.payload["name"],
                created_at=row.created_at)


def store(db, body, id=None, version=1):
    for r in body.rules:
        if not r.field.startswith("custom_"):
            continue
        existing=db.get(FieldDef,r.field)
        if existing and (existing.name!=r.field_name or existing.type!=r.data_type):
            raise HTTPException(409,"同一字段编号的定义不同")
        if not existing:
            if db.scalar(select(FieldDef).filter_by(name=r.field_name)):
                raise HTTPException(409,"自定义字段与本地同名但编号不同，请先核对")
            db.add(FieldDef(key=r.field,name=r.field_name,type=r.data_type,description=r.description))
    schema="1.1" if any(r.validation=="typed" for r in body.rules) else "1.0"
    payload = dict(schema_version=schema, version=version, name=body.name,
                   fields=body.dictionary(),
                   rules=[r.model_dump(mode="json", by_alias=True) for r in body.rules])
    row = RuleVersion(ruleset_id=id or uuid4().hex, version=version, payload=payload,
                      created_at=datetime.now(timezone.utc).isoformat())
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "版本已更新，请重新打开或另存")
    return {**summary(row), **payload}


def register_library(api, session, lookup):
    @api.post("/rulesets", status_code=201)
    def create(body: Content, db=Depends(session)):
        return store(db, body)

    @api.post("/rulesets/import", status_code=201)
    def import_rules(body: Package, db=Depends(session)):
        return store(db, body)

    @api.get("/rulesets")
    def versions(db=Depends(session)):
        return [summary(r) for r in db.scalars(select(RuleVersion).order_by(RuleVersion.created_at.desc()))]

    @api.get("/rulesets/{id}")
    def read(id: str, version: int | None=None, db=Depends(session)):
        row = latest(db, id, version)
        return {**summary(row), **row.payload}

    @api.put("/rulesets/{id}")
    def revise(id: str, body: Update, db=Depends(session)):
        if latest(db,id).version != body.base_version:
            raise HTTPException(409, "当前是历史版本，请另存或打开最新版")
        return store(db, body, id, body.base_version+1)

    @api.get("/rulesets/{id}/export")
    def export(id: str, version: int | None=None, db=Depends(session)):
        payload = latest(db,id,version).payload
        name = quote(f"{payload['name']}-V{payload['version']}.json", safe="")
        return Response(json.dumps(payload, ensure_ascii=False, indent=2),
                        media_type="application/json",
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''"+name})

    @api.post("/rulesets/{id}/dry-run")
    def run(id: str, body: Generate, version: int | None=None, db=Depends(session)):
        doc = lookup(db,body.document_id)
        package = Package.model_validate(latest(db,id,version).payload)
        marks = {m.field:m for m in db.scalars(select(Annotation).filter_by(document_id=doc.id))}
        return dict(version=package.version,results=execute(package.rules,spans(db,doc),doc.page_count,marks))

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .models import FieldDef

BUILTIN = {
    "main_title": ("主标题", "text"),
    "doc_number": ("发文字号", "text"),
    "issue_date": ("成文日期", "date"),
    "header_agency": ("版头机关", "text"),
    "subtitle": ("副标题", "text"),
    "issuing_agency": ("发文机关", "text"),
    "recipient": ("主送机关", "list"),
    "signing_agency": ("落款单位", "text"),
    "cc": ("抄送", "list"),
    "attachments": ("附件", "list"),
    "print_date": ("印发日期", "date"),
}
FieldKey = Annotated[str, StringConstraints(pattern="^("+"|".join(BUILTIN)+"|custom_[0-9a-f]{32})$")]
FieldType = Literal["text", "date", "number", "list"]


class NewField(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    type: FieldType
    description: str = Field(default="",max_length=200)


def definitions(db):
    data = {k:dict(key=k,name=name,type=t,description="") for k,(name,t) in BUILTIN.items()}
    for f in db.scalars(select(FieldDef).order_by(FieldDef.name)):
        data[f.key]=dict(key=f.key,name=f.name,type=f.type,description=f.description)
    return data


def register_fields(api,session):
    @api.get("/fields")
    def fields(db=Depends(session)):
        return list(definitions(db).values())

    @api.post("/fields",status_code=201)
    def add(body:NewField,db=Depends(session)):
        if not body.name.isprintable() or body.name in {f["name"] for f in definitions(db).values()}:
            raise HTTPException(409,"字段名已存在或含特殊字符")
        row=FieldDef(key="custom_"+uuid4().hex,**body.model_dump())
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409,"字段名已存在")
        return row


"""Fork a completed run. Original results and exports are never overwritten."""
from datetime import date,datetime,timezone
from types import SimpleNamespace
from decimal import Decimal,InvalidOperation
from sqlalchemy import select
from fastapi import Depends,HTTPException
from pydantic import Field
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from .models import Run,RunItem,PageSpan
from .fields import definitions
from .rules import Strict,generate,source,spans
from .library import store,Content
from .catalog import PAGES,ARCHIVE,lines


class Edit(Strict):
    position:int=Field(ge=0)
    field:str
    value:str=Field(max_length=10000)
    ids:list[int]=Field(default_factory=list,max_length=500)
    note:str=Field(default="",max_length=300)


class Revision(Strict):
    edits:list[Edit]=Field(min_length=1,max_length=32000)


class SaveRule(Strict):
    name:str=Field(min_length=1,max_length=80)
    field:str
    ids:list[int]=Field(min_length=1,max_length=500)


def invalid(msg):
    raise HTTPException(422,msg)


def selected(db,uid,ids):
    rows=db.scalars(select(PageSpan).where(PageSpan.document_id==uid,PageSpan.id.in_(ids))
                    .order_by(PageSpan.id)).all()
    if len(rows)!=len(ids) or len({s.page for s in rows})!=1:
        invalid("选区必须来自本文件同一页的有效文字块")
    return rows


def value_of(edit,meta,catalog):
    text=edit.value.strip()
    if ILLEGAL_CHARACTERS_RE.search(text+edit.note):
        invalid("不能包含控制字符")
    if not text:return None
    kind=meta.get("type","text")
    if catalog and edit.field==PAGES:
        if not text.isascii() or not text.isdigit() or len(text)>8 or int(text)<1:invalid("页数须为正整数")
        return int(text)
    if kind=="date" or catalog and edit.field=="issue_date":
        try:
            day=date.fromisoformat(text.replace("年","-").replace("月","-").rstrip("日"))
        except ValueError:
            import re
            parts=re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日",text)
            try:
                if not parts:raise ValueError
                day=date(*map(int,parts.groups()))
            except ValueError:invalid("日期须为有效的 YYYYMMDD 或 YYYY-MM-DD")
        return day.strftime("%Y%m%d") if catalog else day.isoformat()
    if kind=="list":return [s.strip() for s in text.splitlines() if s.strip()]
    if kind=="number":
        try:
            n=Decimal(text)
            if not n.is_finite() or abs(n.adjusted())>100 or len(n.as_tuple().digits)>15:invalid("无效数字")
            return float(n)
        except InvalidOperation:invalid("请输入数字")
    return text


def revised(db,snapshot,source_doc):
    parent=db.get(RunItem,(snapshot["parent"],source_doc["parent_position"]))
    if not parent or parent.document_id!=source_doc["id"] or parent.status!="ready":
        invalid("原任务文件处理失败，请重新上传")
    changes=source_doc["edits"]
    results=[]
    for raw in parent.results:
        item=dict(raw)
        change=changes.get(item["field"])
        if change:
            history=item.get("history",[])+[dict(value=item["value"],sources=item["sources"],
                status=item["status"],rule_id=item.get("rule_id"),confidence=item["confidence"],
                previous_review=item.get("review"))]
            item.update(value=change["value"],sources=change["sources"],rule_id="manual",
                review=change,history=history,confidence=1 if change["value"] is not None else 0,
                status="matched" if change["value"] is not None else "review",
                message="人工确认" if change["value"] is not None else "人工留空，待核实")
        results.append(item)
    return results


def register(batch,api,session):
    @api.post("/runs/{id}/revise",status_code=202)
    def revise(id:str,body:Revision,db=Depends(session)):
        run=db.get(Run,id)
        if not run or run.status not in ("completed","completed_with_errors"):invalid("请先完成任务")
        snap=run.snapshot
        meta={m["key"]:m for m in snap["rules"]["fields"]}
        items=db.scalars(select(RunItem).filter_by(run_id=id).order_by(RunItem.position)).all()
        docs={it.position:dict(snap["documents"][it.position],parent_position=it.position,edits={}) for it in items}
        stamp=datetime.now(timezone.utc).isoformat()
        for edit in body.edits:
            doc=docs.get(edit.position)
            if not doc or edit.field not in meta or edit.field in doc["edits"]:invalid("复核位置或字段不合法")
            if db.get(RunItem,(id,edit.position)).status!="ready":invalid("无法修改处理失败的文件")
            src=lines(selected(db,doc["id"],edit.ids)) if edit.ids else []
            doc["edits"][edit.field]=dict(value=value_of(edit,meta[edit.field],snap.get("catalog")),
                note=edit.note,time=stamp,sources=src,method="选区核对" if src else "手工录入")
        return batch.enqueue(db,dict(snap,parent=id,documents=list(docs.values())),run.name[:90]+" · 复核版")

    @api.post("/documents/{id}/selection-rule")
    def save_rule(id:str,body:SaveRule,db=Depends(session)):
        dictionary=definitions(db)
        if body.field not in dictionary or body.field in (ARCHIVE,PAGES):invalid("请选择可定位的文字字段")
        doc=batch.lookup(db,id)
        rows=selected(db,id,body.ids)
        src=source(rows)
        mark=SimpleNamespace(page=src["page"],span_ids=body.ids,bbox=src["bbox"],
                             text="\n".join(l["text"] for l in lines(rows)))
        rules=generate(spans(db,doc),{body.field:mark},dictionary)
        rule=rules[0]
        rule.mode="fixed_region"
        rule.locate=rule.sample
        return store(db,Content(name=body.name,rules=rules))

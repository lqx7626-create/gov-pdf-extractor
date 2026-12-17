"""Single-worker, checkpointed local runs. Output is published after ZIP completion."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from random import SystemRandom
from threading import Event
from typing import Literal
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import catalog,review,routing
from .excel import Config, workbook, check, write_row, review_book, transform, reject
from .word import WordTemplate
from .library import latest, Package
from .rules import Strict, spans, execute
from .models import Annotation, Run, RunItem, Document, FillTemplate

ACTIVE=("queued","running","exporting","stopping")
DONE=("completed","completed_with_errors")
STATES=("matched","missing","review","conflict","error")
FILES={"download":"全部结果.zip","trace":"来源追溯.json","checklist":"复核清单.xlsx",
       "statistics":"统计.json","results":"提取结果.json"}


def now():
    return datetime.now(timezone.utc).isoformat()


class Selection(Strict):
    name: str = Field(default="",max_length=100)
    document_ids: list[str] = Field(min_length=1,max_length=500)
    rule_version: int = Field(ge=1)
    template_id: str | None = None
    template_version: int | None = Field(default=None,ge=1)

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.document_ids))!=len(self.document_ids):
            raise ValueError("duplicate document")
        if bool(self.template_id)!=(self.template_version is not None):
            raise ValueError("template version")
        return self


class Catalog(Selection):
    options:routing.Options|None=None
    threshold: int=Field(default=85,ge=65,le=100)
    weights: dict[str,int] | None=None
    rule_version: Literal[1]=1
    n: int | None = Field(default=None,ge=1,le=500)


class Full(Selection):
    ruleset_id: str


class Sample(Selection):
    n: int = Field(ge=1,le=500)


def fetch(db,id):
    r=db.get(Run,id)
    if not r:
        raise HTTPException(404,"运行记录不存在")
    return r


def statistics(r):
    return {key:dict(values,hit_rate=round(values["matched"]/r.completed,6) if r.completed else None)
            for key,values in r.stats.items()}


def brief(r):
    snap=r.snapshot
    return dict(parent=snap.get("parent"),id=r.id,name=r.name,kind=r.kind,status=r.status,total=r.total,
                completed=r.completed,failed=r.failed,current=r.current,created=r.created,
                finished=r.finished,stats=statistics(r),summary=r.summary,rule_name=snap["rules"]["name"],
                rule_version=snap["rules"]["version"],template=snap["template"].get("name"),
                count=len(snap["documents"]))


def info(item):
    return dict(filename=item.filename,document_id=item.document_id,position=item.position,
                status=item.status,error=item.error,results=item.results)


def problem(exc):
    if isinstance(exc,HTTPException):
        return str(exc.detail)
    return "处理异常（"+type(exc).__name__+"），请检查文件及磁盘空间"


class Stopped(Exception):
    pass


class Batch:
    def __init__(self,engine,data):
        self.engine=engine
        self.data=data
        self.stop=Event()

    def start(self):
        self.stop.clear()
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="local-batch")
        with Session(self.engine) as db:
            db.execute(update(Run).where(Run.status.in_(ACTIVE)).values(
                status="interrupted",current="服务中断，可继续处理",finished=now()))
            db.commit()

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=True,cancel_futures=True)
        with Session(self.engine) as db:
            db.execute(update(Run).where(Run.status.in_(ACTIVE)).values(status="interrupted",finished=now()))
            db.commit()

    def create(self,db,body,rule_id,n=None):
        if n and n>len(body.document_ids):
            reject("抽样数量不能超过所选文件数")
        is_catalog=isinstance(body,Catalog)
        package=catalog.preset() if is_catalog else latest(db,rule_id,body.rule_version).payload
        if is_catalog:
            package["threshold"]=body.threshold
            if body.weights is not None:
                if set(body.weights)!=set(catalog.WEIGHTS) or not all(0<=v<=100 for v in body.weights.values()) or not sum(body.weights.values()):
                    reject("标题权重不合法")
                package["weights"]=body.weights
            settings=body.options or routing.Options(threshold=body.threshold,weights=body.weights)
            package["routing"]=settings.model_dump(by_alias=True)
            package["threshold"]=settings.threshold
            if settings.weights:package["weights"]=settings.weights
        tpl={}
        if body.template_id:
            t=db.get(FillTemplate,body.template_id)
            if not t or t.archived or t.version!=body.template_version:
                reject("模板已更新或归档，请重新选择")
            if is_catalog:
                if t.target_type!="excel":
                    reject("目录模式仅支持 Excel")
                _,cfg=catalog.template((self.data/"templates"/t.id).read_bytes())
            else:
                cfg=Config.model_validate(t.config)
            keys={f["key"] for f in package["fields"]}
            if not cfg.mappings or any(m.field not in keys for m in cfg.mappings):
                reject("模板未配置映射或当前规则缺少目标字段")
            tpl=dict(id=t.id,version=t.version,name=t.name,sha256=t.sha256,
                     target_type=t.target_type,config=cfg.model_dump())
        elif is_catalog:
            _,cfg=catalog.template()
            tpl=dict(name="内置六列目录",target_type="excel",config=cfg.model_dump())
        docs={d.id:dict(id=d.id,name=d.original_name,sha256=d.sha256,marks={}) for d in
              db.scalars(select(Document).where(Document.id.in_(body.document_ids)))}
        if len(docs)!=len(body.document_ids):
            reject("部分文档不存在")
        for m in db.scalars(select(Annotation).where(Annotation.document_id.in_(body.document_ids))):
            docs[m.document_id]["marks"][m.field]=m.span_ids
        snap=dict(ruleset_id=rule_id,rules=package,template=tpl,
                  documents=[docs[k] for k in body.document_ids])
        if is_catalog:
            snap["catalog"]=True
        return self.enqueue(db,snap,body.name,n)

    def enqueue(self,db,snap,name,n=None):
        docs=snap["documents"]
        indexes=sorted(SystemRandom().sample(range(len(docs)),n)) if n else range(len(docs))
        rid=uuid4().hex
        stats={f["key"]:dict(name=f["name"],**dict.fromkeys(STATES,0)) for f in snap["rules"]["fields"]}
        r=Run(id=rid,name=name.strip() or snap["rules"]["name"],kind="sample" if n else "full",
              total=len(indexes),snapshot=snap,stats=stats,status="queued",created=now())
        db.add(r)
        db.flush()
        db.add_all([RunItem(run_id=rid,position=i,document_id=docs[i]["id"],
                            filename=docs[i]["name"],status="pending") for i in indexes])
        db.commit()
        answer=brief(r)
        self.pool.submit(self.work,rid)
        return answer

    def checkpoint(self,db,r):
        db.refresh(r,attribute_names=["status"])
        if self.stop.is_set() or r.status in ("stopping","cancelled"):
            raise Stopped()

    def work(self,rid):
        with Session(self.engine,expire_on_commit=False) as db:
            try:
                moved=db.execute(update(Run).where(Run.id==rid,Run.status=="queued").values(status="running"))
                db.commit()
                if not moved.rowcount:
                    return
                r=fetch(db,rid)
                archive=r.snapshot.get("catalog",False)
                rules=[] if archive else Package.model_validate(r.snapshot["rules"]).rules
                positions=db.scalars(select(RunItem.position).filter_by(run_id=rid,status="pending")
                                     .order_by(RunItem.position)).all()
                for pos in positions:
                    self.checkpoint(db,r)
                    item=db.get(RunItem,(rid,pos))
                    r.current=item.filename
                    db.commit()
                    source=r.snapshot["documents"][pos]
                    try:
                        doc=self.lookup(db,item.document_id)
                        if sha256((self.data/"documents"/doc.id).read_bytes()).hexdigest()!=source["sha256"]:
                            reject("文件内容已变更，请重新上传")
                        if doc.status not in ("ready","no_text"):
                            doc=self.parse(doc.id,db)
                        marks={key:SimpleNamespace(span_ids=ids) for key,ids in source["marks"].items()}
                        if r.snapshot.get("parent"):
                            results=review.revised(db,r.snapshot,source)
                        elif archive:
                            rows=spans(db,doc)
                            preset=r.snapshot["rules"]
                            results=catalog.extract(doc,rows,preset,self.data/"documents"/doc.id)
                            if "routing" in preset:
                                settings=preset["routing"]
                                # Classify once before applying non-teaching type-specific weights.
                                if settings.get("scoring") and settings.get("mode","auto")=="auto":
                                    kind,_=routing.classify([s for s in rows if s.page==1],{v["field"]:v for v in results},"auto")
                                    if kind in settings["scoring"] and kind not in routing.TEACHING:
                                        results=catalog.extract(doc,rows,dict(preset,score_kind=kind),self.data/"documents"/doc.id)
                                        next(v for v in results if v["field"]=="main_title")["scored_kind"]=kind
                                routing.route(doc,rows,results,settings)
                        else:
                            results=execute(rules,spans(db,doc),doc.page_count,marks)
                        item.results=results
                        item.status="ready"
                    except Exception as exc:
                        db.rollback()
                        item.status="failed"
                        item.error=problem(exc)
                        r.failed+=1
                        item.results=[dict(field=field,status="error",value=None,message=item.error,
                                           sources=[],candidates=[],confidence=0) for field in r.stats]
                    counts={k:dict(v) for k,v in r.stats.items()}
                    for result in item.results:
                        counts[result["field"]][result["status"]]+=1
                    r.stats=counts
                    r.completed+=1
                    db.commit()
                    db.expunge(item)
                self.checkpoint(db,r)
                moved=db.execute(update(Run).where(Run.id==rid,Run.status=="running").values(
                    status="exporting",current="准备输出"))
                db.commit()
                if not moved.rowcount:
                    raise Stopped()
                summary=self.export(db,r)
                self.checkpoint(db,r)
                state="completed_with_errors" if r.failed or summary["output_errors"] else "completed"
                moved=db.execute(update(Run).where(Run.id==rid,Run.status=="exporting").values(
                    status=state,current="",finished=now(),summary=summary))
                db.commit()
                if not moved.rowcount:
                    raise Stopped()
            except Exception as exc:
                db.rollback()
                r=fetch(db,rid)
                if isinstance(exc,Stopped):
                    r.status="interrupted" if self.stop.is_set() else "cancelled"
                    r.current="已保存已处理文件的提取结果"
                else:
                    logging.exception("Batch failed: %s",rid)
                    r.status="failed"
                    r.current=problem(exc)
                r.finished=now()
                db.commit()

    def export(self,db,r):
        folder=self.data/"batches"/r.id
        folder.mkdir(parents=True,exist_ok=True)
        snap=r.snapshot
        t=snap["template"]
        labels={k:v["name"] for k,v in r.stats.items()}
        labels["_file"]="文件"
        missing={key:[] for key in r.stats}
        outputs=[]
        review=[]
        written=errors=0
        if snap.get("catalog") and not t.get("id"):
            raw=None
            cfg=Config.model_validate(t["config"])
            aggregate=True
            word=False
        elif t:
            raw=(self.data/"templates"/t["id"]).read_bytes()
            if sha256(raw).hexdigest()!=t["sha256"]:
                reject("模板文件已改变")
            cfg=Config.model_validate(t["config"])
            word=t["target_type"]=="word"
            aggregate=cfg.mode=="aggregate"
        else:
            aggregate=False
        if aggregate:
            book=catalog.template()[0] if raw is None else workbook(raw)
            sheet=check(book,cfg)
            report=routing.report_sheet(book) if snap.get("catalog") and "routing" in snap["rules"] else None
        positions=db.scalars(select(RunItem.position).filter_by(run_id=r.id).order_by(RunItem.position)).all()
        with (folder/FILES["results"]).open("w",encoding="utf8") as results, \
             (folder/FILES["trace"]).open("w",encoding="utf8") as trace:
            trace.write('{"snapshot":'+json.dumps(snap,ensure_ascii=False)+',"records":[')
            results.write("[")
            sep=""
            for i,pos in enumerate(positions):
                self.checkpoint(db,r)
                item=db.get(RunItem,(r.id,pos))
                r.current=f"输出 {i+1}/{r.total} · {item.filename}"
                db.commit()
                results.write(("," if i else "")+json.dumps(info(item),ensure_ascii=False))
                base=dict(filename=item.filename,document_id=item.document_id,position=pos,
                          sha256=snap["documents"][pos]["sha256"])
                indexed={v["field"]:v for v in item.results}
                if aggregate and report is not None:
                    routing.write_report(report,item,indexed,i+2)
                records=[]
                if t and (aggregate or item.status!="failed"):
                    name="公文汇总.xlsx" if aggregate else f"{i+1:03}_{item.document_id[:10]}"+(".docx" if word else ".xlsx")
                    meta=dict(**base,output=name,sheet=cfg.sheet)
                    try:
                        if word:
                            book=WordTemplate(raw)
                            book.fill(cfg,indexed,meta,records,transform)
                        else:
                            if not aggregate:
                                book=workbook(raw)
                                sheet=check(book,cfg)
                            write_row(sheet,cfg,i if aggregate else 0,indexed,meta,records)
                            if snap.get("catalog"):
                                catalog.decorate(sheet,cfg.start_row+i,records)
                        if not aggregate:
                            book.save(folder/name)
                            outputs.append(name)
                    except Exception as exc:
                        if aggregate:
                            raise
                        errors+=1
                        records=[dict(**base,field="_file",sheet="输出",target="文件",output="",
                                      reason=problem(exc),status="error",extraction=dict(candidates=[]))]
                if not t:
                    records=[dict(**base,field=key,sheet="提取",target=labels[key],output="",
                                  reason=v["message"],status=v["status"],extraction=v)
                             for key,v in indexed.items()]
                covered={rec["field"] for rec in records}
                for field,v in indexed.items():
                    if v["status"]=="missing":
                        missing[field].append(dict(filename=item.filename,document_id=item.document_id))
                    if v["status"]!="matched" and field not in covered:
                        records.append(dict(**base,field=field,sheet="提取",target=labels[field],output="",
                                            reason=v["message"],status=v["status"],extraction=v))
                for rec in records:
                    trace.write(sep+json.dumps(rec,ensure_ascii=False,default=str))
                    sep=","
                    if rec["status"]=="written":
                        written+=1
                    else:
                        if rec["status"]!="matched":
                            review.append(rec)
                db.expunge(item)
            results.write("]")
            trace.write("]}")
        if aggregate:
            book.save(folder/"公文汇总.xlsx")
            outputs.append("公文汇总.xlsx")
        self.checkpoint(db,r)
        summary=dict(written=written,review=len(review),outputs=len(outputs),output_errors=errors)
        (folder/FILES["statistics"]).write_text(json.dumps(dict(summary=summary,fields=statistics(r),missing_files=missing,total=r.total),
                                                       ensure_ascii=False,indent=2),encoding="utf8")
        with (folder/"reviews.jsonl").open("w",encoding="utf8") as f:
            for entry in review:
                f.write(json.dumps(entry,ensure_ascii=False,default=str)+"\n")
        review_book(folder/FILES["checklist"],review,labels)
        with ZipFile(folder/FILES["download"],"w",ZIP_DEFLATED) as z:
            for name in outputs+[v for k,v in FILES.items() if k!="download"]:
                self.checkpoint(db,r)
                z.write(folder/name,name)
        return summary

    def register(self,api,session,lookup,parse):
        self.lookup=lookup
        routing.register(api,session)
        self.parse=parse
        review.register(self,api,session)

        @api.post("/rulesets/{id}/sample-run",status_code=202)
        def sample(id:str,body:Sample,db=Depends(session)):
            return self.create(db,body,id,body.n)

        @api.post("/catalog/runs",status_code=202)
        def archive(body:Catalog,db=Depends(session)):
            return self.create(db,body,"catalog-v1",body.n)

        @api.post("/runs",status_code=202)
        def full(body:Full,db=Depends(session)):
            return self.create(db,body,body.ruleset_id)

        @api.get("/runs")
        def history(db=Depends(session)):
            return [brief(r) for r in db.scalars(select(Run).order_by(Run.created.desc()).limit(100))]

        @api.get("/runs/{id}")
        @api.get("/runs/{id}/progress")
        def progress(id:str,db=Depends(session)):
            return brief(fetch(db,id))

        @api.post("/runs/{id}/full",status_code=202)
        def promote(id:str,db=Depends(session)):
            r=fetch(db,id)
            if r.kind!="sample" or r.status not in DONE:
                reject("请先完成抽样")
            return self.enqueue(db,r.snapshot,r.name)

        @api.post("/runs/{id}/cancel")
        def cancel(id:str,db=Depends(session)):
            fetch(db,id)
            db.execute(update(Run).where(Run.id==id,Run.status=="queued").values(status="cancelled",finished=now()))
            db.execute(update(Run).where(Run.id==id,Run.status.in_(["running","exporting"])).values(status="stopping"))
            db.commit()
            return brief(fetch(db,id))

        @api.post("/runs/{id}/resume",status_code=202)
        def resume(id:str,db=Depends(session)):
            moved=db.execute(update(Run).where(Run.id==id,Run.status.in_(["interrupted","cancelled","failed"]))
                             .values(status="queued",current="",finished=None))
            if not moved.rowcount:
                reject("当前状态无需继续")
            db.commit()
            answer=brief(fetch(db,id))
            self.pool.submit(self.work,id)
            return answer

        @api.get("/runs/{id}/statistics")
        def stats(id:str,db=Depends(session)):
            return statistics(fetch(db,id))

        @api.get("/runs/{id}/review")
        def reviews(id:str,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100),
                    field:str="",status:str="",db=Depends(session)):
            r=fetch(db,id)
            if r.status not in DONE:
                reject("复核清单尚未生成")
            page=[]
            count=0
            with (self.data/"batches"/r.id/"reviews.jsonl").open(encoding="utf8") as f:
                for line in f:
                    row=json.loads(line)
                    if field and field!=row["field"] or status and status!=row["status"]:
                        continue
                    if offset<=count<offset+limit:
                        page.append(row)
                    count+=1
            return dict(total=count,items=page)

        @api.get("/runs/{id}/results")
        def rows(id:str,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100),
                 db=Depends(session)):
            fetch(db,id)
            items=db.scalars(select(RunItem).filter_by(run_id=id).order_by(RunItem.position).offset(offset).limit(limit))
            return [info(item) for item in items]

        @api.get("/runs/{id}/download")
        def download(id:str,kind:Literal["download","trace","checklist","statistics","results"]="download",db=Depends(session)):
            r=fetch(db,id)
            if r.status not in DONE:
                reject("任务尚未生成可下载结果")
            name=FILES[kind]
            return FileResponse(self.data/"batches"/r.id/name,filename=name)

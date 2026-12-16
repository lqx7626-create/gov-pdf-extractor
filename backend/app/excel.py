"""Excel templates are immutable input files. Result paths are server-generated."""
import json
from copy import copy
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from shutil import rmtree
from typing import Literal
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from openpyxl import load_workbook, Workbook
from openpyxl.cell.cell import MergedCell, ILLEGAL_CHARACTERS_RE
import re
from .word import WordTemplate, DOCX
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import coordinate_to_tuple, get_column_letter
from pydantic import Field, model_validator
from sqlalchemy import select, update

from .models import Annotation, FillTemplate, ExcelRun
from .fields import FieldKey
from .library import latest, Package
from .rules import Strict, execute, spans

MIME="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def reject(message):
    raise HTTPException(422,message)


class Transform(Strict):
    name: Literal["trim","remove_spaces","normalize_docno","date_format","join","truncate"]
    param: str = Field(default="", max_length=32)

    @model_validator(mode="after")
    def valid(self):
        if self.name=="truncate" and (not self.param.isdecimal() or not 1<=int(self.param)<=32767):
            raise ValueError("length")
        if self.name=="date_format" and self.param not in ("YYYY-MM-DD","YYYY年M月D日","YYYY/MM/DD"):
            raise ValueError("format")
        return self


class Mapping(Strict):
    field: FieldKey
    target: str = Field(min_length=1,max_length=160)
    transform: list[Transform] = Field(default_factory=list,max_length=8)


class Config(Strict):
    sheet: str = Field(min_length=1,max_length=100)
    mode: Literal["per_document","aggregate","word"]
    start_row: int = Field(default=1,ge=1,le=1048576)
    mappings: list[Mapping] = Field(max_length=128)
    conflict_policy: Literal["manual"]="manual"
    on_miss: Literal["review_queue"]="review_queue"

    @model_validator(mode="after")
    def valid(self):
        seen=set()
        for m in self.mappings:
            if self.mode=="word":
                if m.target in seen:
                    raise ValueError("duplicate")
                seen.add(m.target)
                continue
            if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}",m.target):
                raise ValueError("cell")
            row,col=coordinate_to_tuple(m.target)
            if row>1048576 or col>16384 or (self.mode=="aggregate" and row!=self.start_row):
                raise ValueError("address")
            if m.target in seen:
                raise ValueError("duplicate")
            seen.add(m.target)
        return self


class Save(Strict):
    name: str = Field(min_length=1,max_length=120)
    version: int = Field(ge=1)
    config: Config


class Job(Strict):
    version: int = Field(ge=1)
    ruleset_id: str
    rule_version: int = Field(ge=1)
    document_ids: list[str] = Field(min_length=1,max_length=500)


def workbook(raw):
    try:
        with ZipFile(BytesIO(raw)) as z:
            if len(z.infolist())>5000 or sum(i.file_size for i in z.infolist())>80*1024**2:
                reject("模板解压后过大")
            if any(p.lower().endswith("vbaproject.bin") for p in z.namelist()):
                reject("不接受带宏的模板")
        book=load_workbook(BytesIO(raw),rich_text=True)
        if not book.worksheets:
            reject("模板没有可用工作表")
        return book
    except HTTPException:
        raise
    except Exception:
        reject("无法打开模板，请选择未加密的 .xlsx 文件")


def safe_cell(sheet,row,col):
    if row>1048576:
        reject("超出工作表行数")
    cell=sheet.cell(row,col)
    addr=sheet.title+"!"+cell.coordinate
    if isinstance(cell,MergedCell):
        reject(addr+" 是合并区域，请映射到左上角")
    if cell.value is not None or cell.hyperlink:
        reject(addr+" 已有内容或公式，请选择空白单元格")
    return cell


def check(book,cfg):
    if cfg.sheet not in [ws.title for ws in book.worksheets]:
        reject("找不到目标工作表")
    sheet=book[cfg.sheet]
    if sheet.protection.sheet:
        reject("目标工作表受保护")
    for m in cfg.mappings:
        safe_cell(sheet,*coordinate_to_tuple(m.target))
    return sheet


def transform(value, chain):
    fmt=None
    for op in chain:
        if op.name=="join":
            if not isinstance(value,list):
                raise ValueError("拼接仅适用于列表")
            value=op.param.join(map(str,value))
        elif op.name=="date_format":
            value=date.fromisoformat(str(value))
            fmt={"YYYY-MM-DD":"yyyy-mm-dd","YYYY/MM/DD":"yyyy/mm/dd",
                 "YYYY年M月D日":'yyyy"年"m"月"d"日"'}[op.param]
        else:
            if isinstance(value,list):
                raise ValueError("请先拼接列表")
            fmt=None
            value=str(value)
            if op.name=="trim":
                value=value.strip()
            elif op.name=="remove_spaces":
                value="".join(value.split())
            elif op.name=="truncate":
                value=value[:int(op.param)]
            elif op.name=="normalize_docno":
                value=value.translate(str.maketrans("【[（(】]）)","〔〔〔〔〕〕〕〕"))
    if isinstance(value,list):
        value="\n".join(map(str,value))
    if isinstance(value,str) and (len(value)>32767 or not value.strip() or ILLEGAL_CHARACTERS_RE.search(value)):
        raise ValueError("结果为空、过长或含非法字符")
    return value,fmt


def literal(cell,value):
    cell.value=value
    if isinstance(value,str):
        cell.data_type="s"


def write_row(sheet,cfg,index,results,info,trace):
    for m in cfg.mappings:
        row,col=coordinate_to_tuple(m.target)
        cell=safe_cell(sheet,row+index,col)
        if index:
            prototype=sheet.cell(row,col)
            if not cell.has_style:
                cell._style=copy(prototype._style)
            if sheet.row_dimensions[row].height and not sheet.row_dimensions[row+index].height:
                sheet.row_dimensions[row+index].height=sheet.row_dimensions[row].height
        result=results[m.field]
        record=dict(**info,target=cell.coordinate,field=m.field,transform=[x.model_dump() for x in m.transform],
                    extraction=result,status=result["status"],reason=result["message"],written_value=None)
        trace.append(record)
        if result["status"]!="matched":
            continue
        try:
            value,fmt=transform(result["value"],m.transform)
        except (ValueError,TypeError,OverflowError) as exc:
            record.update(status="review",reason="转换失败："+str(exc))
            continue
        literal(cell,value)
        if fmt:
            cell.number_format=fmt
        if isinstance(value,str) and "\n" in value:
            alignment=copy(cell.alignment)
            alignment.wrap_text=True
            cell.alignment=alignment
        record.update(status="written",written_value=value,number_format=cell.number_format)


def review_book(path,rows,labels):
    book=Workbook()
    sheet=book.active
    sheet.title="复核清单"
    sheet.sheet_view.showGridLines=False
    sheet.freeze_panes="B3"
    sheet.merge_cells("A1:G1")
    sheet["A1"]=f"公文填表复核清单    /    共 {len(rows)} 项"
    sheet["A1"].font=Font(name="微软雅黑",size=14,bold=True,color="173859")
    sheet.row_dimensions[1].height=32
    sheet.append(["来源文件","字段","目标位置","原因","候选原文","来源页","输出文件"])
    for cell in sheet[2]:
        cell.fill=PatternFill("solid",fgColor="173859")
        cell.font=Font(name="微软雅黑",size=10,color="FFFFFF",bold=True)
    sheet.row_dimensions[2].height=24
    for i,width in enumerate((34,18,24,44,45,14,30),1):
        sheet.column_dimensions[get_column_letter(i)].width=width
    for n,r in enumerate(rows,3):
        cs=r["extraction"]["candidates"]
        pages=sorted({s["page"] for c in cs for s in c["sources"]})
        texts="\n".join(c["raw"] for c in cs)
        values=[r["filename"],labels[r["field"]],r["sheet"]+"!"+r["target"],r["reason"],
                texts[:32000],", ".join(map(str,pages)),r["output"]]
        for j,v in enumerate(values,1):
            cell=sheet.cell(n,j)
            literal(cell,v)
            cell.alignment=Alignment(wrap_text=True,vertical="center")
            cell.font=Font(name="微软雅黑",size=10,color="193752")
            if n%2:
                cell.fill=PatternFill("solid",fgColor="ECF4F7")
        sheet.row_dimensions[n].height=min(400,42+16*texts.count("\n"))
    sheet.auto_filter.ref=f"A2:G{sheet.max_row}"
    book.save(path)


def produce(db,lookup,raw,template,cfg,job,folder):
    pkg=Package.model_validate(latest(db,job.ruleset_id,job.rule_version).payload)
    labels={f["key"]:f["name"] for f in pkg.fields}
    if len(set(job.document_ids))!=len(job.document_ids):
        reject("所选 PDF 重复")
    if not cfg.mappings or any(m.field not in labels for m in cfg.mappings):
        reject("请确认已映射字段均存在于当前规则中")
    word=template.target_type=="word"
    aggregate=cfg.mode=="aggregate"
    outputs=[]
    trace=[]
    for i,uid in enumerate(job.document_ids):
        doc=lookup(db,uid)
        if doc.status not in ("ready","no_text"):
            reject("请先解析所选 PDF")
        if i==0 or not aggregate:
            book=WordTemplate(raw) if word else workbook(raw)
            sheet=book if word else check(book,cfg)
            filename="公文汇总.xlsx" if aggregate else f"{i+1:03}_{Path(doc.original_name).stem[:55]}.xlsx"
            filename="".join("_" if ch in '/\\:*?"<>|' or not ch.isprintable() else ch for ch in filename)
            if word:
                filename=filename[:-5]+".docx"
            outputs.append(filename)
        marks={m.field:m for m in db.scalars(select(Annotation).filter_by(document_id=uid))}
        results=execute(pkg.rules,spans(db,doc),doc.page_count,marks)
        info=dict(document_id=uid,filename=doc.original_name,sha256=doc.sha256,sheet=cfg.sheet,output=filename)
        indexed={r["field"]:r for r in results}
        if word:
            book.fill(cfg,indexed,info,trace,transform)
        else:
            write_row(sheet,cfg,i if aggregate else 0,indexed,info,trace)
        if not aggregate or i==len(job.document_ids)-1:
            book.save(folder/filename)
            if not word:
                book.close()
    review=[r for r in trace if r["status"]!="written"]
    snapshot=dict(target_type=template.target_type,template_id=template.id,template_version=template.version,template_sha256=template.sha256,
                  config=cfg.model_dump(),job=job.model_dump(),ruleset=pkg.model_dump(by_alias=True))
    (folder/"来源追溯.json").write_text(json.dumps(dict(**snapshot,records=trace),ensure_ascii=False,
                                           default=str,indent=2),encoding="utf8")
    review_book(folder/"复核清单.xlsx",review,labels)
    with ZipFile(folder/"全部结果.zip","w",ZIP_DEFLATED) as z:
        for name in outputs+["复核清单.xlsx","来源追溯.json"]:
            z.write(folder/name,name)
    return snapshot,dict(outputs=outputs,written=len(trace)-len(review),review=len(review),documents=len(job.document_ids))


def register_excel(api,session,lookup,data):
    directory=data/"templates"
    directory.mkdir(exist_ok=True)
    def find(db,id):
        t=db.get(FillTemplate,id)
        if not t or t.archived:
            raise HTTPException(404,"模板不存在")
        return t

    def read(t):
        raw=(directory/t.id).read_bytes()
        if sha256(raw).hexdigest()!=t.sha256:
            reject("模板文件已变化，请重新上传")
        return raw

    def validate(t,cfg):
        if (cfg.mode=="word")!=(t.target_type=="word"):
            reject("模板与映射类型不一致")
        if cfg.mode=="word":
            WordTemplate(read(t)).check(cfg)
        else:
            check(workbook(read(t)),cfg)

    @api.get("/templates/{id}/word-targets")
    def targets(id:str,db=Depends(session)):
        t=find(db,id)
        if t.target_type!="word":
            reject("请选择 Word 模板")
        return WordTemplate(read(t)).catalog()

    @api.get("/templates/{id}/word-preview")
    def preview(id:str,db=Depends(session)):
        t=find(db,id)
        if t.target_type!="word":
            reject("请选择 Word 模板")
        return Response(WordTemplate(read(t)).preview(),media_type=DOCX)

    @api.post("/templates",status_code=201)
    def upload(file:UploadFile,db=Depends(session)):
        ext=Path(file.filename or "").suffix.lower()
        if ext not in (".xlsx",".docx"):
            reject("仅支持 .xlsx 或 .docx")
        raw=file.file.read(10*1024**2+1)
        if len(raw)>10*1024**2:
            reject("模板上限为 10 MB")
        if ext==".docx":
            WordTemplate(raw)
            cfg=Config(sheet="正文",mode="word",mappings=[])
        else:
            book=workbook(raw)
            cfg=Config(sheet=book.worksheets[0].title,mode="per_document",mappings=[])
        t=FillTemplate(id=uuid4().hex,name=Path(file.filename).stem[:120],sha256=sha256(raw).hexdigest(),
                       target_type="word" if ext==".docx" else "excel",config=cfg.model_dump())
        (directory/t.id).write_bytes(raw)
        db.add(t)
        db.commit()
        return t

    @api.get("/templates")
    def templates(target_type:Literal["excel","word"]="excel",db=Depends(session)):
        return db.scalars(select(FillTemplate).filter_by(archived=0,target_type=target_type)).all()

    @api.get("/templates/{id}")
    def get(id:str,db=Depends(session)):
        return find(db,id)

    @api.get("/templates/{id}/file")
    def original(id:str,db=Depends(session)):
        t=find(db,id)
        return Response(read(t),media_type=DOCX if t.target_type=="word" else MIME)

    @api.get("/templates/{id}/export")
    def export_config(id:str,db=Depends(session)):
        t=find(db,id)
        payload=dict(schema_version="1.0",target_type=t.target_type,config=t.config)
        return Response(json.dumps(payload,ensure_ascii=False,indent=2),media_type="application/json",
                        headers={"Content-Disposition":f"attachment; filename={t.target_type}-mapping.json"})

    @api.post("/templates/{id}/validate")
    def validate_config(id:str,body:Config,db=Depends(session)):
        validate(find(db,id),body)
        return body

    @api.put("/templates/{id}")
    def save(id:str,body:Save,db=Depends(session)):
        t=find(db,id)
        validate(t,body.config)
        if not body.name.strip():
            reject("请填写名称")
        result=db.execute(update(FillTemplate).where(FillTemplate.id==id,FillTemplate.version==body.version)
                          .values(version=body.version+1,name=body.name.strip(),config=body.config.model_dump()))
        if not result.rowcount:
            raise HTTPException(409,"模板已更新，请重新打开")
        db.commit()
        db.refresh(t)
        return t

    @api.delete("/templates/{id}")
    def archive(id:str,db=Depends(session)):
        find(db,id).archived=1
        db.commit()
        return {"archived":True}

    @api.post("/templates/{id}/fill")
    def fill(id:str,body:Job,db=Depends(session)):
        t=find(db,id)
        if t.version!=body.version:
            raise HTTPException(409,"模板已更新，请重新打开")
        rid=uuid4().hex
        folder=data/"outputs"/rid
        folder.mkdir(parents=True)
        try:
            snap,stats=produce(db,lookup,read(t),t,Config.model_validate(t.config),body,folder)
            db.add(ExcelRun(id=rid,template_id=id,created_at=datetime.now(timezone.utc).isoformat(),
                            snapshot=snap,summary=stats))
            db.commit()
        except Exception:
            rmtree(folder)
            raise
        return dict(id=rid,**stats)

    @api.get("/fill-runs/{id}/files/{index}")
    @api.get("/excel-runs/{id}/files/{index}")
    def download(id:str,index:int,db=Depends(session)):
        run=db.get(ExcelRun,id)
        if not run:
            raise HTTPException(404,"结果不存在")
        names=["全部结果.zip","复核清单.xlsx","来源追溯.json"]+run.summary["outputs"]
        if not 0<=index<len(names):
            raise HTTPException(404,"文件不存在")
        return FileResponse(data/"outputs"/run.id/names[index],filename=names[index])

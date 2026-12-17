"""Archive classification, conservative saved-rule matching and filename metadata."""
import re
from hashlib import sha256
from datetime import date,datetime,timezone
from pathlib import Path
from typing import Literal
from .layout import TEACHING
from .bibliography import compare
from uuid import uuid4
from fastapi import Depends,HTTPException
from pydantic import Field,model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.utils import get_column_letter
from .models import Profile
from .rules import Strict,execute
from .library import Package
from .excel import literal
from .catalog import ARCHIVE,lines,compact

PARTS=["全宗号","门类","保管期限","年度","机构","件号"]
KINDS={"auto":"自动判断","official":"标准公文","policy":"规章制度","table":"表格文档","general":"通用文档",**TEACHING}
Kind=Literal["auto","official","policy","table","general","slides","lecture","textbook","lab"]
TARGETS={"main_title":"main_title","doc_number":"doc_number","issue_date":"issue_date",
         "signing_agency":"signing_agency","issuing_agency":"signing_agency"}


class Candidate(Strict):
    package:Package
    scope:Kind="auto"
    keyword:str=Field(default="",max_length=60)

    @model_validator(mode="after")
    def suitable(self):
        if not any(r.field in TARGETS for r in self.package.rules):
            raise ValueError("规则须包含题名、机关、文号或日期")
        return self


class Scoring(Strict):
    weights:dict[str,int]
    threshold:int=Field(ge=65,le=100)

    @model_validator(mode="after")
    def valid(self):
        from .headings import WEIGHTS
        if set(self.weights)!=set(WEIGHTS) or not all(0<=v<=100 for v in self.weights.values()) or not sum(self.weights.values()):
            raise ValueError("分类权重不合法")
        return self


class Options(Strict):
    specialized:bool=True
    scoring:dict[Kind,Scoring]=Field(default_factory=dict)
    mode:Kind="auto"
    split:Literal["auto","strict","off"]="auto"
    order:list[str]=Field(default_factory=lambda:PARTS.copy(),max_length=6)
    separators:str=Field(default="-•▪·—_",min_length=1,max_length=12)
    pool:list[Candidate]=Field(default_factory=list,max_length=12)
    threshold:int=Field(default=85,ge=65,le=100)
    weights:dict[str,int]|None=None

    @model_validator(mode="after")
    def check(self):
        from .headings import WEIGHTS
        if "auto" in self.scoring:raise ValueError("请选择具体文档类型")
        if sorted(self.order)!=sorted(PARTS) or any(s.isalnum() or s.isspace() for s in self.separators):
            raise ValueError("请使用六个不同档号字段及标点分隔符")
        if self.weights is not None and (set(self.weights)!=set(WEIGHTS) or
            not all(0<=v<=100 for v in self.weights.values()) or not sum(self.weights.values())):
            raise ValueError("标题权重不合法")
        return self


class Plan(Strict):
    name:str=Field(min_length=1,max_length=60)
    schema_version:Literal["catalog-1"]="catalog-1"
    options:Options


def filename(stem,opts):
    tokens=re.split("["+re.escape(opts.separators)+"]",stem)
    parts=dict(zip(opts.order,(x.strip() for x in tokens)))
    valid=(len(tokens)==6 and all(parts.values()) and
           bool(re.fullmatch("[0-9]{4}",parts["年度"])) and
           bool(re.fullmatch("[0-9]{1,12}",parts["件号"])) and
           bool(re.fullmatch("[A-Za-z0-9.]{1,30}",parts["全宗号"])) and
           bool(re.fullmatch("[A-Za-z一-龥]{1,12}",parts["门类"])) and
           bool(re.fullmatch("永久|长期|短期|定期|[0-9]{1,3}年?|[A-Za-z]{1,4}[0-9]{0,3}",parts["保管期限"])))
    dates=set()
    for y,m,d in re.findall(r"(?<!\d)((?:19|20)\d\d)[年./-]?(\d{1,2})[月./-]?(\d{1,2})日?(?!\d)",stem):
        try:dates.add(date(int(y),int(m),int(d)).isoformat())
        except ValueError:pass
    if valid:
        dates.clear()
    elif re.search(r"\d{4}[-_]\d{4}[-_]\d{1,2}(?!\d)",stem):
        # Academic terms and archive numbers are not calendar dates.
        dates={x for x in dates if x in stem or x.replace("-","年",1).replace("-","月") in stem}
    status="已关闭" if opts.split=="off" else "已拆分" if valid else "格式不符" if opts.split=="strict" else "未匹配"
    return dict(parts=parts if status=="已拆分" else {},dates=sorted(dates),status=status)


def classify(cover,index,mode):
    if mode!="auto":return mode,"手动指定"
    title=index["main_title"]
    if title.get("teaching"):return title["teaching"],title["evidence"]
    text=title.get("value") or next((c["value"] for c in title["candidates"] if c.get("value")),"")
    intro=[compact(s) for s in lines(cover)[:35]]
    if re.search("通知$|批复$|意见$|通告$|函$|请示$|决定$",text) or index["doc_number"].get("rule_id")=="独立发文字号":
        return "official","公文题名或独立文号"
    if title.get("table") or re.search(r"(?:表|册|清单)(?:[（(].*?[）)])?$",text):
        return "table","标题位于表格横线之间或含表册标记"
    if re.search("条例|规定|办法|细则|章程",text) or sum(bool(re.match("第[一二三四五六七八九十0-9]+条",s)) for s in intro)>=2:
        return "policy","规章题名或连续条款"
    return "general","未检测到明确公文或表格特征"


def route(doc,rows,results,settings):
    opts=Options.model_validate(settings)
    index={r["field"]:r for r in results}
    cover=[s for s in rows if s.page==1]
    kind,why=classify(cover,index,opts.mode)
    initial=index["main_title"].get("scored_kind")
    if initial and initial!=kind:
        kind,why=initial,"按初次分类应用自定义评分，重排后类别不一致"
        index["main_title"].update(status="review",value=None,message=why)
    stem=Path(doc.original_name).stem
    audit=dict(layout=index["main_title"].get("layout",""),kind=KINDS[kind],reason=why,selected="内置 · "+KINDS[kind],
               filename=filename(stem,opts),attempts=[])
    title=index["main_title"]
    audit.update(facts=title.get("bibliography",[]),comparison=title.get("comparison"),
                 scoring=title.get("scoring"),score=title.get("confidence",0))
    index[ARCHIVE]["routing"]=audit
    if audit["filename"]["status"]=="格式不符":
        index[ARCHIVE].update(status="review",value=None,message="档号格式不符，原文件名见追溯",
                              candidates=[dict(raw=stem,sources=[])])
    # Non-government material must not inherit an incidental body date or signature.
    if kind in ("table","general",*TEACHING):
        for key in ("doc_number","issue_date","signing_agency"):
            r=index[key]
            if r["status"]=="matched":
                r.update(status="review",value=None,message="非公文的机关、文号和日期须复核")
    prefix="".join("".join(s.text.split()) for s in cover[:100])
    matches=[]
    for candidate in opts.pool:
        pkg=candidate.package
        name=f"{pkg.name} V{pkg.version}"
        entry=dict(name=name,score=0,fingerprint=sha256(pkg.model_dump_json(by_alias=True).encode()).hexdigest())
        audit["attempts"].append(entry)
        keyword="".join(candidate.keyword.split())
        if candidate.scope not in ("auto",kind) or keyword and keyword not in prefix:
            entry["reason"]="类型或首页关键词未匹配"
            continue
        found=execute(pkg.rules,rows,doc.page_count)
        relevant=[r for r in found if r["field"] in TARGETS]
        hits=[r for r in relevant if r["status"]=="matched" and r["sources"]]
        if not hits:
            entry["reason"]="目录字段未命中"
            continue
        bykey={r.field:r for r in pkg.rules}
        near=0
        for hit in hits:
            a,b,c,d=bykey[hit["field"]].sample.region
            x,y,z,w=hit["sources"][0]["bbox"]
            near+=abs((a+c-x-z)/2)<.15 and abs((b+d-y-w)/2)<.08
        coverage=len(hits)/len(relevant)
        score=round(50*coverage+25*sum(r["confidence"] for r in hits)/len(hits)+15*near/len(hits)+10*bool(keyword))
        entry.update(score=score,reason=f"命中 {len(hits)}/{len(relevant)} 项，位置相符 {near} 项")
        if score>=80 and near and (keyword or len(hits)>=2 or candidate.scope!="auto"):
            matches.append((score,name,hits))
        else:entry["reason"]+="，证据不足"
    if not matches:return results
    matches.sort(key=lambda e:-e[0])
    winners=[m for m in matches if matches[0][0]-m[0]<5]
    audit["selected"]=" / ".join(m[1] for m in winners)
    for key in set(TARGETS.values()):
        values=[]
        for _,name,hits in winners:
            for hit in hits:
                if TARGETS[hit["field"]]!=key:continue
                val=hit["value"]
                if key=="issue_date":val=str(val).replace("-","")
                values.append(dict(raw=hit["raw"],value=val,sources=hit["sources"],confidence=hit["confidence"],rule=name))
        if not values:continue
        r=index[key]
        existing=r["value"]
        choices=values+r["candidates"]
        if r["status"]=="conflict" or len({v["value"] for v in values})>1 or existing and existing!=values[0]["value"]:
            r.update(status="conflict",message="规则候选不一致，请选择",value=None,candidates=choices)
        elif (not existing and r["status"]=="missing" and len(winners)==1 and
              winners[0][0]>=90 and values[0]["confidence"]>=(opts.scoring[kind].threshold if kind in opts.scoring else opts.threshold)/100 and
              key in ("main_title","doc_number") and (key=="main_title" or kind=="official") and
              all(s.get("ocr_score",1)>=.90 for s in values[0]["sources"])):
            r.update(**values[0],status="matched",message="已采用复用规则",rule_id="matched-profile",candidates=choices)
        elif not existing:
            r.update(candidates=choices,status="review",message="规则提供补充候选，请核实")
        else:
            r.update(message="内置与复用规则一致",candidates=choices)
    if title.get("rule_id")=="matched-profile" and title.get("value"):
        checked=compare(stem,title["value"])
        title["comparison"]=audit["comparison"]=checked
        if checked["status"] in ("章节编号冲突","题名差异较大"):
            title.update(status="review",value=None,message="复用题名与文件名不符，请核对")
    return results


def audit_text(route):
    check=route.get("comparison") or {}
    similarity=check.get("similarity")
    label=check.get("status","无候选")
    if similarity is not None:label+=f" · {similarity:.0%}"
    scoring=route.get("scoring") or {}
    score=f'{scoring["mode"]} · {route["score"]*100:.1f} / 门槛 {scoring["threshold"]}' if scoring else ""
    return [label,score,*["、".join(("待核 " if f["review"] else "")+f["value"] for f in route.get("facts",[]) if f["key"]==key)
                        for key in ("作者","主编","版本","出版日期")]]


def report_sheet(book):
    sheet=book.create_sheet("分类与档号")
    for i,(label,width) in enumerate(zip(["原文件名",*PARTS,"拆分状态","文件名日期（参考）","文档类型","采用规则","判定依据","首页版式","文件名核对","内置题名评分","作者","主编","版本","出版日期"],
                                          (50,13,12,14,11,24,12,14,25,16,32,55,24,25,32,24,24,24,22)),1):
        cell=sheet.cell(1,i,label)
        cell.fill=PatternFill("solid",fgColor="174360")
        cell.font=Font(name="微软雅黑",bold=True,color="FFFFFF")
        sheet.column_dimensions[get_column_letter(i)].width=width
    sheet.freeze_panes="B2"
    sheet.row_dimensions[1].height=28
    return sheet


def write_report(sheet,item,index,row):
    route=index[ARCHIVE].get("routing")
    data=[item.filename]
    if route:
        f=route["filename"]
        reason=route["reason"]+"".join(f"；{t['name']} {t['score']}分 {t['reason']}" for t in route["attempts"])
        data.extend([*(f["parts"].get(k) for k in PARTS),f["status"],"、".join(f["dates"]),route["kind"],route["selected"],reason,route.get("layout",""),*audit_text(route)])
    else:data.extend([None]*6+["处理失败"])
    for i,value in enumerate(data,1):
        c=sheet.cell(row,i)
        literal(c,value)
        c.alignment=Alignment(vertical="center",wrap_text=True)
        if (i==8 and value in ("格式不符","处理失败")) or (i>=16 and "待核 " in str(value)):c.fill=PatternFill("solid",fgColor="FFF0B3")
    sheet.row_dimensions[row].height=max(55,20*(len(str(data[11] if route else data[-1]))//28+1))
    sheet.auto_filter.ref=f"A1:S{row}"


class Preview(Options):
    stem:str=Field(max_length=512)


def register(api,session):
    @api.get("/catalog/scoring")
    def scoring():
        from .headings import PRESETS
        return PRESETS

    @api.post("/catalog/preview")
    def preview(body:Preview):
        return filename(re.sub(r"(?i)\.pdf$","",body.stem),body)

    @api.post("/catalog/validate")
    def validate(body:Plan):
        return body.model_dump(by_alias=True)


    @api.get("/catalog/profiles")
    def profiles(db=Depends(session)):
        return [dict(id=p.id,name=p.name,version=p.version) for p in db.scalars(select(Profile).order_by(Profile.created.desc()))]

    @api.get("/catalog/profiles/{id}")
    def get(id:str,db=Depends(session)):
        p=db.get(Profile,id)
        if not p:raise HTTPException(404,"方案不存在")
        return p.content

    @api.post("/catalog/profiles")
    def save(body:Plan,db=Depends(session)):
        name=body.name.strip()
        if not name:raise HTTPException(422,"请填写方案名")
        version=db.scalar(select(Profile.version).filter_by(name=name).order_by(Profile.version.desc())) or 0
        p=Profile(id=uuid4().hex,name=name,version=version+1,created=datetime.now(timezone.utc).isoformat(),content=body.model_dump(by_alias=True))
        db.add(p)
        try:db.commit()
        except IntegrityError:raise HTTPException(409,"方案版本已更新，请重试")
        return dict(id=p.id,name=name,version=p.version)

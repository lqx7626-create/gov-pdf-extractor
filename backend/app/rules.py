"""Stateless rule drafts. Only span data (never pixels or annotations) drives matching."""
from collections import Counter
from datetime import date
from time import monotonic
from typing import Literal

import regex
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from .fields import FieldKey, FieldType, BUILTIN, definitions
from .extensions import extra, typed, ordered
from .models import Annotation, PageSpan

DOC = r"^[\p{Han}A-Za-z]{1,24}[〔【\[（(]\d{4}[〕】\]）)]\d{1,9}号$"
DATE = r"^\d{4}年\d{1,2}月\d{1,2}日$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Locate(Strict):
    page: Literal["first","last","all"] | int
    region: tuple[float,float,float,float]
    anchor: FieldKey | None = None
    relation: Literal["above","below"] = "below"

    @model_validator(mode="after")
    def valid(self):
        a,b,c,d=self.region
        if not (0 <= a < c <= 1 and 0 <= b < d <= 1):
            raise ValueError("bbox")
        if isinstance(self.page,int) and self.page < 1:
            raise ValueError("page")
        return self


class Condition(Strict):
    type: Literal["font_size_ratio","centered","bold","regex","keyword","prefix","suffix","not_regex"]
    enabled: bool = True
    value: float | str | bool

    @model_validator(mode="after")
    def valid(self):
        if self.type in ("regex","not_regex"):
            if not isinstance(self.value,str) or not 1<=len(self.value)<=512:
                raise ValueError("pattern")
            try:
                regex.compile(self.value)
            except (regex.error, OverflowError, RecursionError) as e:
                raise ValueError("pattern") from e
        elif self.type in ("keyword","prefix","suffix"):
            if not isinstance(self.value,str) or not self.value.strip() or len(self.value)>128:
                raise ValueError("text condition")
        elif self.type=="bold":
            if type(self.value) is not bool:
                raise ValueError("bold")
        elif type(self.value) is not float or not 0<=self.value<=(0.5 if self.type=="centered" else 10):
            raise ValueError("ratio")
        return self


class Rule(Strict):
    field: FieldKey
    field_name: str = Field(default="",max_length=40)
    description: str = Field(default="",max_length=200)
    data_type: FieldType = "text"
    prefix: str = Field(default="",max_length=40)
    mode: Literal["feature","fixed_region"]="feature"
    locate: Locate
    match: list[Condition] = Field(max_length=8)
    logic: Literal["all","any"]="all"
    max_len: int = Field(default=10000,ge=1,le=10000)
    allowed: list[str] = Field(default_factory=list,max_length=100)
    select: Literal["first","topmost","largest_font"]
    merge: Literal["same_line","bbox_neighbor","none"]
    post: list[Literal["trim","remove_spaces","normalize_docno","date_format","typed_value"]] = Field(max_length=4)
    validation: Literal["text","number_format","calendar","typed"] = Field(alias="validate")
    fallback: Literal["mark_review"]="mark_review"
    sample: Locate
    size_ratio: float = Field(gt=0)
    gap: float = Field(default=.025,ge=0,le=.1)
    max_lines: int = Field(default=4,ge=1,le=10)

    @model_validator(mode="after")
    def valid(self):
        if self.locate.anchor==self.field:
            raise ValueError("anchor")
        if self.field in BUILTIN:
            self.field_name,self.data_type=BUILTIN[self.field]
            if self.field in ("main_title","doc_number","issue_date") and "max_len" not in self.model_fields_set:
                self.max_len=200
        elif not self.field_name.strip() or not self.field_name.isprintable():
            raise ValueError("field name")
        if self.field.startswith("custom_") and self.field_name.strip() in {d[0] for d in BUILTIN.values()}:
            raise ValueError("reserved field name")
        if any(not item or len(item)>256 for item in self.allowed):
            raise ValueError("enum")
        if self.validation=="typed" and self.post!=["trim","typed_value"]:
            raise ValueError("typed conversion")
        if self.validation!="typed" and "typed_value" in self.post:
            raise ValueError("conversion")
        if len({c.type for c in self.match})!=len(self.match):
            raise ValueError("duplicate condition")
        return self


class Generate(Strict):
    document_id: str


class Trial(Generate):
    rules: list[Rule] = Field(min_length=1,max_length=64)

    @model_validator(mode="after")
    def valid(self):
        ordered(self.rules)
        if len({r.field for r in self.rules})!=len(self.rules):
            raise ValueError("duplicate field")
        return self


def spans(db, doc):
    return db.scalars(select(PageSpan).filter_by(document_id=doc.id)
                      .order_by(PageSpan.page,PageSpan.id)).all()


def baseline(rows):
    counts=Counter()
    for s in rows:
        if s.size>0 and .05<s.bbox[1]<.94:
            counts[round(s.size,1)]+=len(s.text.strip())
    return counts.most_common(1)[0][0] if counts else 16


def source(group):
    scores=[s.ocr_score for s in group if getattr(s,"ocr_score",None) is not None]
    boxes=[s.bbox for s in group]
    x,y,z,w=zip(*boxes)
    return dict(**({"engine":"PP-OCRv5_mobile","ocr_score":min(scores)} if scores else {}),page=group[0].page,bbox=[min(x),min(y),max(z),max(w)],
                text="".join(s.text for s in group),span_ids=[s.id for s in group],
                size=max(s.size for s in group),bold=any(s.flags & 16 for s in group))


def generate(rows, marks, dictionary):
    base=baseline(rows)
    result=[]
    for key,m in marks.items():
        selected=[s for s in rows if s.id in m.span_ids]
        src=source(selected)
        ratio=max(.01,round(src["size"]/base,3))
        if key not in ("main_title","doc_number","issue_date"):
            result.append(Rule(**extra(key,m,marks,dictionary[key],src,ratio)))
            continue
        a,b,c,d=m.bbox
        title=key=="main_title"
        number=key=="doc_number"
        margin=.12 if title else .09 if number else .21
        region=[max(0,a-.18), max(0,b-margin), min(1,c+.18), min(1,d+margin)]
        anchor=marks.get("doc_number")
        anchor="doc_number" if title and anchor and anchor.page==m.page and anchor.bbox[1]<b else None
        if title:
            offset=abs(sum(src["bbox"][::2])/2-.5)
            conditions=[Condition(type="font_size_ratio",enabled=ratio>1.05,value=round(min(1.2,ratio*.93),2)),
                        Condition(type="centered",enabled=offset<=.08,value=.08),
                        Condition(type="bold",enabled=False,value=True)]
        else:
            conditions=[Condition(type="regex",value=DOC if number else DATE)]
        result.append(Rule(field=key,sample=Locate(page=m.page,region=m.bbox),size_ratio=ratio,
            locate=Locate(page=("first" if m.page==1 else m.page) if title or number else "all",
                          region=region,anchor=anchor),
            match=conditions,select="largest_font" if title else "first",
            merge="bbox_neighbor" if title else "same_line",
            post=["trim","remove_spaces"]+([] if title else ["normalize_docno" if number else "date_format"]),
            validate="text" if title else "number_format" if number else "calendar"))
    return result


def clean(raw,rule):
    value=raw
    for op in rule.post:
        if op=="trim":
            value=value.strip()
        elif op=="typed_value":
            return typed(value,rule)
        elif op=="remove_spaces":
            value="".join(value.split())
        elif op=="normalize_docno":
            value=value.translate(str.maketrans("【[（(】]）)","〔〔〔〔〕〕〕〕"))
        elif op=="date_format":
            parts=value.replace("年","-").replace("月","-").removesuffix("日").split("-")
            value=date(*map(int,parts)).isoformat() if len(parts)==3 else ""
    if not value or len(value)>rule.max_len:
        raise ValueError()
    if rule.validation=="calendar":
        date.fromisoformat(value)
    if rule.validation=="number_format" and not regex.fullmatch(DOC,value,timeout=.05):
        raise ValueError()
    return value


def inside(box,region):
    x,y,z,w=box
    a,b,c,d=region
    return (a<=(x+z)/2<=c and b<=(y+w)/2<=d) or (
        max(0,min(c,z)-max(a,x))*max(0,min(d,w)-max(b,y)) >= .5*(z-x)*(w-y))


def evaluate(rule, rows, count, base, previous):
    loc=rule.locate
    fixed=rule.mode=="fixed_region"
    page={"first":1,"last":count}.get(loc.page,loc.page)
    result=dict(field=rule.field,rule_id="rule_"+rule.field,body_size=base,
                value=None,sources=[],candidates=[],confidence=0,status="missing",
                message="搜索范围内没有符合条件的文字",region=loc.region,page=page)
    anchor=None
    if loc.anchor and not fixed:
        dependency=previous.get(loc.anchor)
        if not dependency or dependency["status"]!="matched":
            name=BUILTIN.get(loc.anchor,("关联字段",))[0]
            return dict(result,status="review",message=name+"未可靠命中，无法使用关联锚点")
        anchor=dependency["sources"][0 if loc.relation=="above" else -1]
    groups={}
    for s in rows:
        if page not in ("all",s.page) or not inside(s.bbox,loc.region):
            continue
        if anchor and (s.page!=anchor["page"] or (s.bbox[3]>anchor["bbox"][1]+.003 if loc.relation=="above" else s.bbox[1]<anchor["bbox"][3]-.003)):
            continue
        k=(s.page,s.block_no,s.line_no) if rule.merge!="none" else (s.id,)
        groups.setdefault(k,[]).append(s)
    enabled={c.type:c.value for c in rule.match if c.enabled and not fixed}
    budget=0
    lines=[]
    for g in groups.values():
        l=source(g)
        x,y,z,w=l["bbox"]
        l["ratio"]=round(l["size"]/base,3)
        l["offset"]=round(abs((x+z-1)/2),4)
        compact="".join(l["text"].split())
        checks=[]
        for kind,target in enabled.items():
            if kind in ("regex","not_regex"):
                if len(compact)>10000 or budget>=.5:
                    raise TimeoutError()
                start=monotonic()
                ok=regex.search(target,compact,timeout=.05)
                budget+=monotonic()-start
                if kind=="not_regex":
                    if ok:
                        break
                else:
                    checks.append(bool(ok))
            elif kind=="bold":
                checks.append(l["bold"]==target)
            elif kind=="centered":
                checks.append(l["offset"]<=target)
            elif kind=="font_size_ratio":
                checks.append(l["ratio"]>=target)
            elif kind=="prefix":
                checks.append(compact.startswith("".join(target.split())))
            elif kind=="suffix":
                checks.append(compact.endswith("".join(target.split())))
            elif kind=="keyword":
                checks.append("".join(target.split()) in compact)
        else:
            if not checks or (all(checks) if rule.logic=="all" else any(checks)):
                lines.append(l)
    bundles=[]
    for line in sorted(lines,key=lambda l:(l["page"],l["bbox"][1],l["bbox"][0])):
        prev=bundles[-1][-1] if bundles else None
        if prev and prev["page"]==line["page"] and rule.merge=="bbox_neighbor" and (
            -.004<=line["bbox"][1]-prev["bbox"][3]<=rule.gap and
            (abs(line["size"]-prev["size"])<=.6 or (fixed and rule.field=="main_title" and abs(line["offset"]-prev["offset"])<=.075)) and len(bundles[-1])<rule.max_lines):
            bundles[-1].append(line)
        else:
            bundles.append([line])
    for bundle in bundles:
        first=bundle[0]
        raw="\n".join(l["text"] for l in bundle)
        if rule.prefix and not "".join(raw.split()).startswith((rule.prefix+"：",rule.prefix+":")):
            continue
        try:
            value=clean(raw,rule)
            items=value if isinstance(value,list) else [value]
            if any(len(str(v))>rule.max_len or (rule.allowed and str(v) not in rule.allowed) for v in items):
                raise ValueError()
        except (ValueError,OverflowError):
            value=None
        score=1-min(.45,abs(first["ratio"]-rule.size_ratio)*.6)
        if rule.field=="main_title" and not fixed:
            score-=min(.25,first["offset"])
            if not enabled and not anchor:
                score-=.25
        score=min(score,min(s.get("ocr_score",1) for s in bundle))
        result["candidates"].append(dict(raw=raw,value=value,sources=bundle,
                                          confidence=round(max(0,score),3)))
    candidates=result["candidates"]
    if not candidates:
        return result
    if rule.select=="largest_font":
        candidates.sort(key=lambda c:-c["sources"][0]["size"])
    elif rule.select=="first":
        candidates.sort(key=lambda c:c["sources"][0]["span_ids"][0])
    winner=candidates[0]
    result["confidence"]=winner["confidence"]
    if any(c["raw"]!=winner["raw"] and c["confidence"]>=winner["confidence"]-.1 for c in candidates[1:]):
        return dict(result,status="conflict",message="存在多个不同且分数相近的候选，请复核")
    if any(s.get("ocr_score",1)<.90 for s in winner["sources"]):
        return dict(result,status="review",message="OCR 行识别分低于 90%，请核对原件")
    if winner["value"] is None or winner["confidence"]<.8:
        return dict(result,status="review",message="字段类型、长度、选项或日期校验失败" if winner["value"] is None else "匹配分数低于 80%")
    return dict(result,**winner,status="matched",message="命中")


def execute(rules, rows, count, marks=None):
    results={}
    base=baseline(rows)
    for rule in ordered(rules):
        try:
            results[rule.field]=evaluate(rule,rows,count,base,results)
            if marks:
                verify([results[rule.field]],marks)
        except (TimeoutError,regex.error):
            results[rule.field]=dict(field=rule.field,status="error",message="正则超时或输入过长",
                value=None,candidates=[],sources=[],confidence=0,page=rule.locate.page,region=rule.locate.region)
    return list(results.values())


def verify(results, marks):
    for res in results:
        mark=marks.get(res["field"])
        if mark and res["status"]=="matched":
            ids={i for s in res["sources"] for i in s["span_ids"]}
            if ids!=set(mark.span_ids):
                res.update(status="review",value=None,sources=[],message="试运行与人工标记不一致")
    return results


def register_rules(api,session,lookup):
    @api.post("/rulesets/generate")
    def infer(body:Generate,db=Depends(session)):
        doc=lookup(db,body.document_id)
        marks={m.field:m for m in db.scalars(select(Annotation).filter_by(document_id=doc.id))}
        if not marks:
            raise HTTPException(422,"请先标记至少一个字段")
        rows=spans(db,doc)
        rules=generate(rows,marks,definitions(db))
        results=execute(rules,rows,doc.page_count,marks)
        return {"rules":rules,"results":results}

    @api.post("/rulesets/draft/dry-run")
    def trial(body:Trial,db=Depends(session)):
        doc=lookup(db,body.document_id)
        marks={m.field:m for m in db.scalars(select(Annotation).filter_by(document_id=doc.id))}
        return {"results":execute(body.rules,spans(db,doc),doc.page_count,marks)}

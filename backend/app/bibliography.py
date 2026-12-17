"""Deterministic cover credits and filename evidence, never used as signing data."""
import re
import unicodedata
from datetime import date

from .rules import source

CREDIT = re.compile(r"作者|副主编|主编|编著|编者|著者|编写|著")
PERSON = r"[一-龥]{2,4}(?:[、,，][一-龥]{2,4}){0,4}"
VERSION = re.compile(r"第[一二三四五六七八九十\d]{1,4}版|(?:进阶|修订|初级|基础|高级|学生|教师|增订|试用)版|(?:19|20)\d{2}年(?:1[0-2]|0?[1-9])月版")
PUB = re.compile(r"(?:出版日期|出版时间|出版年月|出版)[:：]?((?:19|20)\d{2}[年./-]\d{1,2}(?:月\d{1,2}日?|[./-]\d{1,2}|月)?)|((?:19|20)\d{2}年\d{1,2}月(?:\d{1,2}日)?)出版")
PREFIX = re.compile(r"^(?:实验)?\d{1,3}(?:[-_.]\d{1,3}){1,3}")
ARCHIVE = re.compile(r"[\dA-Za-z_-]+[•·▪-].*?[-_]\d{3,}")


def credit(raw):
    m = re.fullmatch(rf"({CREDIT.pattern})[:：]?({PERSON})", raw)
    if m:
        return m[1], m[2]
    m = re.fullmatch(rf"({PERSON})({CREDIT.pattern})", raw)
    if m and not raw.endswith(("显著","名著","原著")):
        return m[2], m[1]


def inspect(lines, cover):
    spans = {s.id:s for s in cover}
    facts, cleaned = [], []
    def record(key, value, line, label):
        if not any(x["key"] == key and x["value"] == value for x in facts):
            facts.append(dict(key=key, value=value, rule=label, source=line,
                              review=line.get("ocr_score",1)<.9 or any(x["key"]==key for x in facts)))
    for i, line in enumerate(lines):
        raw = "".join(line["text"].split())
        if i >= 12 or len(raw)>90 or raw.endswith("。"):
            cleaned.append(line)
            continue
        for m in VERSION.finditer(raw):
            record("版本",m[0],line,"首页版次标记")
        pub = PUB.fullmatch(raw)
        if pub:
            value = pub[1] or pub[2]
            parts = list(map(int,re.findall(r"\d+",value)))
            try:
                date(parts[0],parts[1],parts[2] if len(parts)==3 else 1)
            except ValueError:
                pass
            else:
                record("出版日期",value,line,"明确出版标记")
                continue
        if VERSION.fullmatch(raw):
            continue
        members = [spans[k] for k in line["span_ids"]]
        # A suffix is separable only at an actual span boundary or explicit label.
        match = credit(raw) if len(raw)<=32 else None
        if match:
            role,name = match
            record("主编" if role in ("主编","副主编") else "作者",name,line,role)
            continue
        if len(members)>1:
            for j in range(max(1,len(members)-8),len(members)):
                if members[j].bbox[0]-members[j-1].bbox[2] < .007 and not re.match("作者|主编|编著",members[j].text):
                    continue
                suffix = source(members[j:])
                pair = credit("".join(suffix["text"].split()))
                if pair:
                    role,name = pair
                    record("主编" if role in ("主编","副主编") else "作者",name,suffix,role)
                    # Alignment is a property of the original typeset line.
                    x,_,z,_=line["bbox"]
                    line = dict(source(members[:j]), typeset_center=(x+z)/2)
                    break
        cleaned.append(line)
    for fact in facts:
        if sum(x["key"]==fact["key"] for x in facts)>1:
            fact["review"]=True
    return cleaned, facts


def normalize(value):
    return re.sub(r"[\W_]","",unicodedata.normalize("NFKC",value).lower())


def topic(value):
    value=PREFIX.sub("",value.strip())
    value=re.sub(r"[（(](?:修订|文|理|学生版本|教师版本)[）)]$","",value)
    value=re.sub(r"[-_]课件$","",value)
    value=re.sub(r"[（(](?:文|理)[）)]$","",value)
    value=re.sub(r"考勤册","考勤表",value)
    return re.sub(r"(实验介绍|实验指南|课件|讲义)$","",normalize(value))


def compare(stem, title):
    if ARCHIVE.fullmatch(stem) or len(re.findall("[一-龥A-Za-z]",stem))<4:
        return dict(status="无有效题名", similarity=None)
    a,b=topic(stem),topic(title)
    numbers=[PREFIX.match(s.strip()) for s in (stem,title)]
    mismatch=all(numbers) and len({tuple(map(int,re.findall(r"\d+",m[0]))) for m in numbers})>1
    if min(len(a),len(b))<4:
        return dict(status="章节编号冲突" if mismatch else "信息不足", similarity=None)
    def pairs(s):
        return {s[i:i+2] for i in range(len(s)-1)}
    x,y=pairs(a),pairs(b)
    score=round(2*len(x&y)/(len(x)+len(y)),3)
    if mismatch:
        status="章节编号冲突"
    elif a==b:
        status="一致"
    elif min(len(a),len(b))>=6 and (a in b or b in a):
        status="包含"
        score=max(score,.9)
    elif score<.2 and len(x&y)/min(len(x),len(y))<.45 and min(len(a),len(b))>=6:
        status="题名差异较大"
    else:
        status="部分相符" if score>=.45 else "相似度低"
    return dict(status=status,similarity=score,filename_topic=a,title_topic=b)

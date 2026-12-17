"""Deterministic first-page heading candidates for archive runs."""
from pathlib import Path
import re
import pymupdf as fitz
from .parser import pdf_lock
from .layout import teaching, combine
from .bibliography import inspect, compare, ARCHIVE
from .rules import baseline

WEIGHTS={"位置":15,"字号":20,"居中":15,"行间距":15,"文件名":10,"标题特征":10,"下方留白":10,"加粗":5}
SPECIAL = {
    "lab": [24,8,4,6,27,25,4,2],
    "textbook": [20,20,12,8,12,21,5,2],
    "lecture": [15,18,12,15,15,15,8,2],
    "slides": [12,24,18,12,14,12,6,2],
}
PRESETS={key:dict(zip(WEIGHTS,values)) for key,values in SPECIAL.items()}

BAD=re.compile(r"https?://|www\.|来源[:：]|日期[:：]|学号|姓名|序号|开课学期|^\d{4}年\d+月\d+日|第[一二三四五六七八九十\d]+条|[〔【]\d{4}[〕】]\d+号|[。；，]$|文件$|令第\d+号")
END=re.compile(r"(?:表|册|名录|通知|办法|方案|细则|规定|指南|纪要|报告|批复|评分|意见|计划|总结|决定|通告|公告|清单|制度|说明|条例|标准|规范|安排|公示|要点)(?:[（(][^（）()]{1,22}[)）])?$")


def boundaries(path, geometry):
    if path is None:
        return []
    with pdf_lock,fitz.open(path,filetype="pdf") as pdf:
        page=pdf[0]
        w,h=page.rect.width,page.rect.height
        geometry["orientation"]="横版" if w>h else "竖版" if w<h else "方版"
        bars=set()
        for drawing in page.get_drawings():
            for item in drawing["items"]:
                if item[0]=="l":
                    a,b=item[1]*page.rotation_matrix,item[2]*page.rotation_matrix
                    if abs(a.y-b.y)<2 and abs(a.x-b.x)>.45*w:
                        bars.add(round(a.y/h,4))
                elif item[0]=="re":
                    rect=item[1]*page.rotation_matrix
                    if rect.width>.45*w:
                        bars.update(round(y/h,4) for y in (rect.y0,rect.y1))
        return sorted(y for y in bars if 0<=y<.5)


def norm(text):
    return re.sub(r"[\W_]","",text).lower()


def heading_groups(top,groups,base,bars):
    if groups:
        for i,group in enumerate(groups):
            first=group[0]["text"].strip()
            if first.startswith(("——","—","--")) or not re.search("[一-龥A-Za-z]",first):
                continue
            if any(BAD.search("".join(l["text"].split())) for l in group):
                continue
            yield i,i,group
        return
    for i,s in enumerate(top):
        x,y,z,b=s["bbox"]
        center=(x+z)/2
        if abs(center-.5)>.15:continue
        group=[]
        for j in range(i,min(i+4,len(top))):
            line=top[j]
            a,t,c,d=line["bbox"]
            raw="".join(line["text"].split())
            if raw.startswith(("——","—","--")):break
            if not raw or len(raw)>130 or BAD.search(raw) or not re.search("[一-龥A-Za-z]",raw):break
            if (abs((a+c)/2-center)>.07 or line["size"]<base*.84):break
            if group:
                last=group[-1]
                bottom=last["bbox"][3]
                if not -.006<=t-bottom<=.025 or abs(line["size"]/max(.01,last["size"])-1)>.55:break
                if any(bottom+.001<k<t-.001 for k in bars):break
                if END.search("".join(last["text"].split())) and not raw.startswith(("（","(")):break
            group.append(line)
            yield i,j,list(group)


def heading(doc,cover,lines,package,path):
    result=dict(field="main_title",rule_id="heading-v2",page=1,region=[0,0,1,.4],
                sources=[],candidates=[],confidence=0,value=None,status="missing",message="首页没有可靠标题")
    geometry={}
    bars=boundaries(path,geometry)
    settings=package.get("routing") or {}
    mode=settings.get("mode","auto")
    clean,facts=inspect(lines,cover)
    info,groups=teaching(clean,geometry.get("orientation","方向未知"),mode)
    kind=package.get("score_kind",info.get("teaching",mode))
    result["bibliography"]=facts
    lines=clean
    custom=settings.get("scoring",{}).get(kind,{})
    threshold=custom.get("threshold") or package["threshold"]
    w=package["weights"].copy()
    builtin=settings.get("specialized",True) and w==WEIGHTS and kind in PRESETS
    if builtin:w=PRESETS[kind].copy()
    if custom.get("weights"):w=custom["weights"].copy()
    filename=Path(doc.original_name).stem
    if ARCHIVE.fullmatch(filename):w["文件名"]=0
    result["scoring"]=dict(weights=w,threshold=threshold,mode="分类自定义" if custom else "分类推荐" if builtin else "全局")
    result.update(info)
    if groups:
        result.update(rule_id="layout-heading-v1",region=[0,0,1,1])
    if not lines:
        return result
    base=baseline(cover) or 1
    stem=norm(Path(doc.original_name).stem)

    if not sum(w.values()):return result
    best={}
    top=[s for s in lines if s["bbox"][1]<.4][:150]
    if groups:
        top=[g[0] for g in groups]
    for i,j,group in heading_groups(top,groups,base,bars):
        x,y,z,_=group[0]["bbox"]
        center=group[0].get("typeset_center",(x+z)/2)
        line=group[-1]
        _,t,_,d=line["bbox"]
        value=combine(group) if groups else "".join("".join(l["text"].split()) for l in group)
        if len(value)<4 or len(value)>160:continue
        ratio=max(l["size"] for l in group)/base
        table=any(0<=y-k<.07 for k in bars) and any(0<=k-d<.055 for k in bars)
        if not groups and not table and ratio<1.12 and not END.search(value):continue
        if any(q is not line and q not in group and t+.002<(q["bbox"][1]+q["bbox"][3])/2<d-.002 for q in top):
            continue
        tokens=norm(value)
        pairs={tokens[k:k+2] for k in range(len(tokens)-1)}
        similarity=sum(p in stem for p in pairs)/max(1,len(pairs))
        check=compare(filename,value)
        if check["similarity"] is not None and kind in PRESETS:
            similarity=check["similarity"]
        after=top[j+1]["bbox"][1]-d if j+1<len(top) else .04
        if j+1<len(top) and re.search(r"[〔【]\d{4}|令第\d+号",top[j+1]["text"]):
            after=.04
        anchored=i>0 and bool(re.fullmatch(r"[一-龥A-Za-z]{1,24}[〔【（(]\d{4}[〕】）)]\d+号","".join(top[i-1]["text"].split())))
        factors=[1 if y<=.22 else .78,min(1,ratio/1.25),1 if abs(center-.5)<.055 else .5,
                 1 if anchored or len(group)>1 or table or after>.022 else .75,similarity,
                 float(bool(END.search(value)) or table),1 if anchored or table or after>.016 else .35,
                 float(any(l["bold"] for l in group))]
        if groups:
            # Same weights and review gates. Page centre is a valid position on a cover.
            factors[0]=1 if y<=.6 else .5
            factors[5]=1
            if "独立封面" in info["layout"]:
                factors[1]=max(l["size"] for l in group)/max(.01,max(l["size"] for g in groups for l in g))
                factors[2]=1 if abs(center-.5)<.16 else .5
            else:
                after=lines[1]["bbox"][1]-d if len(lines)>1 else .04
                factors[3]=1 if after>.022 else .75
                factors[6]=1 if after>.016 else .35
        parts={key:round(w[key]*v,2) for key,v in zip(WEIGHTS,factors)}
        score=round(sum(parts.values())/sum(w.values()),3)
        score=min(score,min(l.get("ocr_score",1) for l in group))
        item=dict(raw="\n".join(l["text"] for l in group),value=value,sources=list(group),
                  confidence=score,comparison=check,breakdown=parts,table=table,ratio=round(ratio,2))
        if value not in best or best[value]["confidence"]<score:best[value]=item
    ordered=sorted(best.values(),key=lambda k:(-k["confidence"],-len(k["value"])))
    # Substrings of a selected multi-line title are not independent rivals.
    options=[]
    for item in ordered:
        if any(item["value"] in other["value"] and all(l in other["sources"] for l in item["sources"]) for other in options):continue
        options.append(item)
    result["candidates"]=options[:8]
    if not options:return result
    win=options[0]
    score=win["confidence"]
    result["confidence"]=score
    result["comparison"]=win["comparison"]
    if any("typeset_center" in s for s in win["sources"]) and any(f["source"].get("ocr_score",1)<package["ocr_min"] for f in facts):
        result.update(status="review",message="署名分离涉及低置信度 OCR，请核对")
    elif win["comparison"]["status"] in ("题名差异较大","章节编号冲突"):
        result.update(status="review",message="文件名与首页"+win["comparison"]["status"]+"，请核对")
    elif re.search(r"(?:主编|编著|作者|编者|著者)(?:[:：]?[一-龥]{2,4})?$",win["value"]):
        result.update(status="review",message="题名可能含署名，需核对")
    elif any(s.get("ocr_score",1)<package["ocr_min"] for s in win["sources"]):
        result.update(status="review",message="OCR 行识别分低于 90%，请核对原件")
    elif score<.65:result["message"]="标题得分低于 65 分"
    elif len(options)>1 and score-options[1]["confidence"]<.05:
        result.update(status="conflict",message="标题候选相差不足 5 分")
    elif score<threshold/100:
        result.update(status="review",message="标题未达到自动写入分数")
    else:
        result.update(**win,status="matched",message="版式题名" if groups else "表格标题" if win["table"] else "首页标题")
    return result

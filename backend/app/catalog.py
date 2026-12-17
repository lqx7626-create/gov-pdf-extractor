"""Versioned six-column archive preset. Only deterministic rules and PDF metadata."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import re

from openpyxl import Workbook
from openpyxl.styles import PatternFill,Alignment,Font
from openpyxl.utils import get_column_letter

from .headings import WEIGHTS,heading
from .excel import Config, workbook, reject
from .rules import source, Rule, execute, DATE

ARCHIVE="custom_"+"a"*32
PAGES="custom_"+"b"*32
LABELS={ARCHIVE:"档号","doc_number":"发文编号","signing_agency":"发文机关（责任者）",
        "main_title":"文件题名（主标题）","issue_date":"成文日期",PAGES:"页数"}
ALIASES=[{"档号"},{"发文编号","发文字号","文号"},{"发文机关（责任者）","发文机关","责任者"},
         {"文件题名（主标题）","文件题名","主标题","题名"},{"成文日期"},{"页数"}]


def preset():
    location=dict(page="first",region=[.06,.035,.94,.31])
    title=Rule(field="main_title",locate=location,sample=location,
        match=[dict(type="centered",value=.10),dict(type="font_size_ratio",value=1.17),
               dict(type="not_regex",value=r"文件$|^.*令第\d+号$|^第[一二三四五六七八九十\d]+条")],
        select="largest_font",merge="bbox_neighbor",size_ratio=1.45,
        post=["remove_spaces"],validate="text")
    return dict(name="档案目录",version=2,weights=WEIGHTS.copy(),threshold=85,fields=[dict(key=k,name=v) for k,v in LABELS.items()],
                rules=[title.model_dump(by_alias=True)],ocr_min=.9,
                date_policy="独立署名日期，排除发布日、施行日及正文引用",
                doc_policy="首页独立发文字号或标题下联合令号",metadata="文件名去扩展名及物理页数")


def template(raw=None):
    if raw is None:
        book=Workbook()
        sheet=book.active
        sheet.title="档案目录"
        sheet.append(list(LABELS.values()))
        sheet.freeze_panes="B2"
        sheet.sheet_view.showGridLines=False
        sheet.row_dimensions[1].height=30
        for i,width in enumerate((38,34,32,50,17,10),1):
            sheet.column_dimensions[get_column_letter(i)].width=width
            cell=sheet.cell(1,i)
            cell.fill=PatternFill("solid",fgColor="174360")
            cell.font=Font(name="微软雅黑",bold=True,color="FFFFFF")
    else:
        book=workbook(raw)
        sheet=book.worksheets[0]
        if any(str(sheet.cell(1,i).value).strip() not in opts for i,opts in enumerate(ALIASES,1)):
            reject("目录模板首张表 A1:F1 需依次为档号、发文编号、责任者、题名、成文日期、页数")
    # Append after all existing rows, including a user-supplied example.
    start=max((cell.row for cell in sheet._cells.values() if cell.value is not None),default=1)+1
    cfg=Config(sheet=sheet.title,mode="aggregate",start_row=start,
               mappings=[dict(field=k,target=get_column_letter(i)+str(start)) for i,k in enumerate(LABELS,1)])
    return book,cfg


def decorate(sheet,row,records):
    sheet.row_dimensions[row].height=max(58,sheet.row_dimensions[row].height or 0)
    for rec in records:
        cell=sheet[rec["target"]]
        cell.alignment=Alignment(vertical="center",wrap_text=True)
        if rec["status"]!="written":
            cell.fill=PatternFill("solid",fgColor="FFF0B3")


def lines(rows):
    grouped=defaultdict(list)
    for s in rows:
        if not re.fullmatch(r"[\s\ue000-\uf8ff]+",s.text):
            grouped[s.page,s.block_no,s.line_no].append(s)
    entries=[source(sorted(group,key=lambda s:s.bbox[0])) for group in grouped.values()]
    return sorted(entries,key=lambda s:(s["page"],s["bbox"][1],s["bbox"][0]))


def compact(line):
    return "".join(line["text"].split())


def extract(doc,rows,package,path=None):
    cover=[s for s in rows if s.page==1]
    title=heading(doc,cover,lines(cover),package,path) if package.get("version")==2 else execute([Rule.model_validate(package["rules"][0])],cover,doc.page_count)[0]
    results={"main_title":title}
    for field,value,kind in [(ARCHIVE,Path(doc.original_name).stem,"filename"),(PAGES,doc.page_count,"page_count")]:
        results[field]=dict(field=field,value=value,confidence=1,status="matched",rule_id=kind,
            sources=[],candidates=[],message=package["metadata"],metadata={kind:doc.original_name if field==ARCHIVE else value})
    found=defaultdict(list)
    hints=[]
    def add(field,value,src,rule):
        found[field].append(dict(raw="\n".join(s["text"] for s in src),value=value,sources=src,
            confidence=min(s.get("ocr_score",1) for s in src),rule_id=rule))
    first=lines(cover)
    agency=r"[\u4e00-\u9fff]{2,30}?(?:办公室|委员会|人民政府|办公厅|档案馆|法院|检察院|中心|协会|部|局|厅|委|署|院)"
    name=rf"{agency}(?:、{agency})*"
    for i,line in enumerate(first):
        text=compact(line)
        y=line["bbox"][1]
        if len(text)>220:continue
        if y<.53 and re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{1,24}[〔【\[（(]\d{4}[〕】\]）)]\d{1,9}号",text):
            add("doc_number",text.translate(str.maketrans("【[（(】]）)","〔〔〔〔〕〕〕〕")),[line],"独立发文字号")
        order=re.fullmatch(rf"[（(]?(?:\d{{4}}年\d{{1,2}}月\d{{1,2}}日)?({name})(令第\d{{1,8}}号)(?:发布|公布)?[）)]?",text)
        if order and y<.42:
            add("doc_number",order[1]+order[2],[line],"部门令")
            add("signing_agency",order[1],[line],"令号前联合机关")
        if re.search(r"\d{4}年\d{1,2}月\d{1,2}日",text) and not re.fullmatch(DATE,text):
            hints.append(dict(raw=text,sources=[line],kind="施行" if "施行" in text else "发布" if "发布" in text or "公布" in text else "正文日期"))
        if not re.fullmatch(DATE,text):continue
        try:
            dt=date(*map(int,re.findall(r"\d+",text)))
        except ValueError:
            hints.append(dict(raw=text,sources=[line],kind="日期无效"))
            continue
        sign=[]
        bottom=y
        for prev in reversed(first[max(0,i-6):i]):
            if bottom-prev["bbox"][3]>.11:break
            if len(compact(prev))>220:break
            m=re.fullmatch(rf"({name})(?:(?:副?部长|副?局长|厅长|主任|署长|院长)[\u4e00-\u9fff·]{{2,6}})?",compact(prev))
            if not m:break
            sign.insert(0,(m[1],prev))
            bottom=prev["bbox"][1]
        if sign:
            add("signing_agency","、".join(dict.fromkeys(a for a,_ in sign)),[s for _,s in sign],"日期上方署名去职务姓名")
            add("issue_date",dt.strftime("%Y%m%d"),[line],"独立落款日期")
        else:
            hints.append(dict(raw=text,sources=[line],kind="未确认署名"))
    if not found["signing_agency"] and title["status"]=="matched":
        m=re.match(rf"^({name})关于",title["value"])
        if m:add("signing_agency",m[1],title["sources"],"题名中关于前机关")
    if not found["issue_date"]:
        for s in lines([x for x in rows if x.page>1]):
            if re.search(r"\d{4}年\d{1,2}月\d{1,2}日.{0,4}施行",compact(s)):
                hints.append(dict(raw=compact(s),sources=[s],kind="施行"))
                if len(hints)>=12:break
    for key in ("doc_number","signing_agency","issue_date"):
        choices=found[key]
        result=dict(field=key,status="missing",value=None,message="首页未找到可靠依据",sources=[],
                    candidates=choices,confidence=0,rule_id="catalog-v1-"+key)
        if key=="issue_date":
            result["excluded_dates"]=hints
            if not choices and hints:
                result.update(status="review",message="未确认落款日期，发布或施行日期不替代成文日期",
                              candidates=[dict(h,raw=h["kind"]+" · "+h["raw"]) for h in hints])
        if len({c["value"] for c in choices})>1:
            result.update(status="conflict",message="存在不同候选")
        elif choices:
            best=max(choices,key=lambda c:c["confidence"])
            if best["confidence"]<package["ocr_min"]:
                result.update(status="review",message="OCR 识别分低于 90%")
            else:
                result.update(**best,status="matched",message=best["rule_id"])
        results[key]=result
    return [results[k] for k in LABELS]

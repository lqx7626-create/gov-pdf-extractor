"""Map main-story Word locations before writing. Never rescan inserted PDF text."""
from datetime import date
from io import BytesIO
import re
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from fastapi import HTTPException

DOCX="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TOKEN=re.compile(r"\{\{([^{}\t\r\n]{1,100})\}\}")


def invalid(message):
    raise HTTPException(422,message)


def simple(run):
    return all(child.tag in {qn("w:t"),qn("w:rPr")} for child in run._r)


def replace_span(runs,start,end,value):
    # Operate right to left on the original substring offsets.
    offset=0
    first=True
    for run in runs:
        text=run.text
        stop=offset+len(text)
        if stop>start and offset<end and text:
            if not simple(run):
                invalid("占位符跨越复杂对象，请将它放在普通文字中")
            run.text=text[:max(0,start-offset)]+(value if first else "")+text[max(0,end-offset):]
            first=False
        offset=stop


class WordTemplate:
    def __init__(self,raw):
        try:
            with ZipFile(BytesIO(raw)) as z:
                if len(z.infolist())>3000 or sum(x.file_size for x in z.infolist())>64*1024**2:
                    invalid("Word 模板解压后过大")
                if any(x.lower().endswith("vbaproject.bin") or x.startswith("word/embeddings/") for x in z.namelist()):
                    invalid("模板含宏或嵌入对象，请使用普通 DOCX")
            self.doc=Document(BytesIO(raw))
            if self.doc.settings.element.xpath('./w:documentProtection[@w:enforcement="1" or @w:enforcement="true"]'):
                invalid("目标文档受保护")
            self.targets={}
            self.cells={}
            self.books={}
            self.tokens=[]
            self._scan()
        except HTTPException:
            raise
        except Exception:
            invalid("无法读取模板，请选择未加密、结构完整的 .docx 文件")

    def add(self,key,label,hint,location):
        item=self.targets.setdefault(key,dict(target=key,label=label,hint=hint,locations=[]))
        item["locations"].append(location)

    def _scan(self):
        body=self.doc.element.body
        for i,table in enumerate(self.doc.tables,1):
            seen=set()
            for j,row in enumerate(table.rows,1):
                prev=""
                for k,cell in enumerate(row.cells,1+row.grid_cols_before):
                    if cell._tc in seen:
                        continue
                    seen.add(cell._tc)
                    if not cell.text.strip() and not cell._tc.xpath(
                        ".//w:bookmarkStart|.//w:bookmarkEnd|.//w:drawing|.//w:object|.//w:fldChar|.//w:tbl|.//w:pict|.//w:sdt|.//w:fldSimple|.//w:hyperlink|.//w:ins|.//w:del|.//w:br|.//w:tab"
                    ) and cell.paragraphs:
                        key=f"cell:{i}:{j}:{k}"
                        label=f"表 {i} · 行 {j} 列 {k}"
                        self.cells[key]=cell
                        self.add(key,label,prev,label)
                    prev=cell.text.strip().rstrip("：:")[:80]
        for index,el in enumerate(body.xpath(".//w:p"),1):
            if el.xpath("ancestor::w:txbxContent|ancestor::w:del|ancestor::w:sdt"):
                continue
            p=Paragraph(el,self.doc)
            children=list(el)
            location=f"正文段落 {index}"
            intervals=[]
            for begin in el.xpath("./w:bookmarkStart"):
                name=begin.get(qn("w:name"),"")
                if not name or name.startswith("_"):
                    continue
                start=children.index(begin)
                end=next((n for n,c in enumerate(children) if n>start and c.tag==qn("w:bookmarkEnd")
                          and c.get(qn("w:id"))==begin.get(qn("w:id"))),None)
                if end is None:
                    continue
                contents=children[start+1:end]
                runs=[r for r in p.runs if r._r in contents]
                if any(c.tag!=qn("w:r") for c in contents) or not all(map(simple,runs)):
                    continue
                key="bookmark:"+name
                if key in self.books:
                    invalid("书签名称重复："+name)
                self.books[key]=(p,begin,runs)
                intervals.append((start,end))
                self.add(key,"书签 · "+name,name,location)
            # Only contiguous plain runs are eligible. Objects, fields and bookmark
            # boundaries must not be traversed by a placeholder.
            group=[]
            by_element={r._r:r for r in p.runs}
            for n,c in enumerate(children+[None]):
                run=by_element.get(c)
                if run is not None and simple(run) and not any(a<n<b for a,b in intervals):
                    group.append(run)
                    continue
                if group:
                    text="".join(r.text for r in group)
                    for m in TOKEN.finditer(text):
                        key="placeholder:"+m.group(1)
                        self.add(key,m.group(),m.group(1).strip(),location)
                        self.tokens.append((key,group,m.start(),m.end()))
                    group=[]

    def catalog(self):
        return list(self.targets.values())

    def check(self,cfg):
        for m in cfg.mappings:
            if m.target not in self.targets:
                invalid("目标不存在、已有内容或格式不支持："+m.target)

    def apply(self,values):
        for key,group,a,b in reversed(self.tokens):
            if key in values:
                replace_span(group,a,b,values[key])
        for key,(p,start,runs) in self.books.items():
            if key not in values:
                continue
            if not runs:
                r=p.add_run()
                start.addnext(r._r)
                runs=[r]
            runs[0].text=values[key]
            for run in runs[1:]:
                run.text=""
        for key,cell in self.cells.items():
            if key in values:
                p=cell.paragraphs[0]
                run=next((r for r in p.runs if simple(r)),None)
                if run is None:
                    run=p.add_run()
                run.text=values[key]

    def preview(self):
        self.apply({k:f"[[GOVFIELD_{i}]]" for i,k in enumerate(self.targets)})
        buf=BytesIO()
        self.save(buf)
        return buf.getvalue()

    def save(self,path):
        self.doc.save(path)

    def fill(self,cfg,results,info,trace,transform):
        self.check(cfg)
        values={}
        for m in cfg.mappings:
            result=results[m.field]
            meta=self.targets[m.target]
            record=dict(**info,target=meta["label"],target_id=m.target,locations=meta["locations"],
                        field=m.field,transform=[t.model_dump() for t in m.transform],
                        extraction=result,status=result["status"],reason=result["message"],written_value=None)
            trace.append(record)
            values[m.target]=""
            if result["status"]!="matched":
                continue
            try:
                value,fmt=transform(result["value"],m.transform)
                if isinstance(value,date):
                    if fmt=='yyyy"年"m"月"d"日"':
                        value=f"{value.year}年{value.month}月{value.day}日"
                    elif fmt=="yyyy/mm/dd":
                        value=value.strftime("%Y/%m/%d")
                value=str(value)
                if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]",value):
                    raise ValueError("包含非法 XML 字符")
            except (TypeError,ValueError,OverflowError) as exc:
                record.update(status="review",reason="转换失败："+str(exc))
                continue
            values[m.target]=value
            record.update(status="written",written_value=value)
        self.apply(values)


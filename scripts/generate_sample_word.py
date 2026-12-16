"""A blank processing slip with an empty bookmark, ordinary cells and split tokens."""
from pathlib import Path
from docx import Document
from docx.shared import Pt,Cm,RGBColor
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def build(path):
    doc=Document()
    section=doc.sections[0]
    section.page_width=Cm(21)
    section.page_height=Cm(29.7)
    section.left_margin=section.right_margin=Cm(2.0)
    section.top_margin=section.bottom_margin=Cm(2.0)
    normal=doc.styles["Normal"]
    normal.font.name="Times New Roman"
    normal.font.size=Pt(12)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"),"宋体")
    normal.paragraph_format.space_after=Pt(3)
    normal.paragraph_format.space_before=Pt(3)
    normal.paragraph_format.line_spacing=1.1
    title=doc.add_paragraph()
    title.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=title.add_run("公文收文处理签")
    r.bold=True
    r.font.size=Pt(19)
    r.font.color.rgb=RGBColor.from_string("173957")
    title.paragraph_format.space_after=Pt(14)
    table=doc.add_table(rows=9,cols=4)
    table.style="Table Grid"
    table.autofit=False
    for col,width in enumerate([2.8,5.7,2.8,5.7]):
        table.columns[col].width=Cm(width)
        for row in table.rows:
            row.cells[col].width=Cm(width)
    for i,row in enumerate(table.rows):
        row.height=Cm([1.5,1.2,1.4,1.6,2.5,1.7,2.1,1.4,1.4][i])
        for c in row.cells:
            c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
    def label(i,j,text):
        c=table.cell(i,j)
        p=c.paragraphs[0]
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        r=p.add_run(text)
        r.bold=True
        sh=OxmlElement("w:shd")
        sh.set(qn("w:fill"),"E4EFF4")
        c._tc.get_or_add_tcPr().append(sh)
    for i,name in [(0,"主标题"),(1,"副标题"),(4,"主送机关"),(5,"抄送"),(6,"附件"),(8,"版头机关")]:
        label(i,0,name)
        table.cell(i,1).merge(table.cell(i,3))
    for i,left,right in [(2,"发文字号","成文日期"),(3,"发文机关","落款单位"),(7,"份数","印发日期")]:
        label(i,0,left)
        label(i,2,right)
    p=table.cell(0,1).paragraphs[0]
    p.add_run("{{主").bold=True
    p.add_run("标题}}")
    p=table.cell(2,1).paragraphs[0]
    start=OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"),"20")
    start.set(qn("w:name"),"发文字号")
    p._p.append(start)
    end=OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"),"20")
    p._p.append(end)
    table.cell(2,3).paragraphs[0].add_run("{{成文日期}}")
    doc.add_paragraph("经办人：________________　　　签收日期：________________")
    path.parent.mkdir(exist_ok=True,parents=True)
    doc.save(path)


if __name__=="__main__":
    build(Path(__file__).resolve().parents[1]/"examples/templates/03_公文处理签.docx")


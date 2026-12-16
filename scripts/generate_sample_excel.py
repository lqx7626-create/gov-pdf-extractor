"""Example blank .xlsx inputs for the local template editor."""
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment,Border,Side,Font,PatternFill
from openpyxl.utils import get_column_letter


def build(folder):
    folder.mkdir(parents=True,exist_ok=True)
    for aggregate in (False,True):
        book=Workbook()
        ws=book.active
        ws.title="公文汇总" if aggregate else "收文登记"
        ws.sheet_view.showGridLines=False
        widths=[42,26,26,18,45,14] if aggregate else [17,32,17,32]
        for i,w in enumerate(widths,1):
            ws.column_dimensions[get_column_letter(i)].width=w
        ws.row_dimensions[1].height=8
        def cell(address,label=None,kind="value"):
            c=ws[address]
            c.value=label
            c.font=Font(name="微软雅黑",size=14 if kind=="title" else 10,
                        bold=kind!="value",color="FFFFFF" if kind=="title" else "163550")
            c.alignment=Alignment(vertical="center",horizontal="left" if kind=="value" else "center",wrap_text=True)
            c.fill=PatternFill("solid",fgColor={"title":"183954","label":"E4EFF4","value":"FFFFFF"}[kind])
            side=Side(style="thin",color="C6D5DC")
            c.border=Border(bottom=side,left=side,right=side,top=side)
        cell("A2","收文登记汇总表" if aggregate else "公文收文登记单","title")
        ws.merge_cells(start_row=2,end_row=2,start_column=1,end_column=len(widths))
        ws.row_dimensions[2].height=36
        if aggregate:
            ws.freeze_panes="B4"
            for i,k in enumerate(["主标题","发文字号","发文机关","成文日期","主送机关","份数"],1):
                col=get_column_letter(i)
                cell(col+"3",k,"label")
                cell(col+"4")
            ws.row_dimensions[3].height=26
            ws.row_dimensions[4].height=62
        else:
            for row,label in [(3,"主标题"),(4,"副标题"),(7,"主送机关"),(8,"抄送"),(9,"附件")]:
                cell(f"A{row}",label,"label")
                cell(f"B{row}")
                ws.merge_cells(f"B{row}:D{row}")
                ws.row_dimensions[row].height=64 if row>=7 else 42
            for row,left,right in [(5,"发文字号","成文日期"),(6,"发文机关","落款单位"),(10,"份数","印发日期")]:
                cell(f"A{row}",left,"label")
                cell(f"C{row}",right,"label")
                cell(f"B{row}")
                cell(f"D{row}")
                ws.row_dimensions[row].height=38
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.page_setup.orientation="landscape" if aggregate else "portrait"
        ws.page_setup.fitToWidth=1
        ws.page_setup.fitToHeight=0
        book.save(folder/("02_公文汇总.xlsx" if aggregate else "01_收文登记.xlsx"))


if __name__=="__main__":
    build(Path(__file__).resolve().parents[1]/"examples/templates")


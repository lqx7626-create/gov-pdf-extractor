"""Generate synthetic Chinese documents using PDF built-in CJK fonts."""
from pathlib import Path
import pymupdf as fitz

NAMES = ["标准单行标题", "双行标题", "三行标题", "标题位置偏移", "多页公文",
         "多个日期", "缺失文号", "文字碎片化", "旋转页面", "无文字层"]


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for n, name in enumerate(NAMES, 1):
        with fitz.open() as doc:
            page = doc.new_page(width=595, height=842)

            def line(text, y, size=16, x=None, red=False):
                if x is None:
                    x = (595 - size*len(text))/2
                page.insert_text((x, y), text, fontsize=size, fontname="china-s",
                                 color=(0.76, 0.09, 0.08) if red else (0, 0, 0))

            line("模拟样本　仅供测试", 40, 10, 60)
            line("云岚示例市办公室文件", 115, 32, red=True)
            if n != 7:
                line(f"云示办〔2025〕{10+n}号", 165)
            page.draw_line((65, 184), (530, 184), color=(0.8, 0, 0), width=2)
            titles = {2:["关于进一步做好公共服务", "信息公开工作的通知"],
                      3:["关于开展公共服务", "信息公开工作专项检查的", "通知"]}.get(n, ["关于开展便民服务工作的通知"])
            y = 275 if n == 4 else 232
            for title in titles:
                if n == 8:
                    x = (595-len(title)*22)/2
                    line(title[:5], y, 22, x)
                    line(title[5:], y, 22.1, x+110)
                else:
                    line(title, y, 22)
                y += 35
            line("各示例区办公室，各有关单位：", y+25, x=76)
            line("为进一步提升公共服务水平，请各单位结合实际，", y+58, x=108)
            line("完善服务流程，及时公开办事指南，做好群众咨询答复。", y+90, x=76)
            if n == 5:
                page = doc.new_page(width=595, height=842)
                line("请各单位及时汇总工作情况。", 110, x=108)
            if n == 6:
                line("2025年6月12日", 540, x=350)
            line("云岚示例市办公室", 615, x=322)
            line("2025年6月18日", 650, x=350)
            line("抄送：示例市服务中心。", 765, 14, 76)
            if n == 9:
                page.set_cropbox(fitz.Rect(20, 15, 575, 810))
                page.set_rotation(90)
            if n == 10:
                pix = page.get_pixmap()
                page = doc.new_page(width=595, height=842)
                page.insert_image(page.rect, pixmap=pix)
                doc.delete_page(0)
            doc.save(folder / f"{n:02}_{name}.pdf", garbage=4, deflate=True)


if __name__ == "__main__":
    generate(Path(__file__).resolve().parents[1] / "examples/pdf")


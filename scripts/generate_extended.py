"""Two fictional fixed-layout samples containing all phase two fields."""
from pathlib import Path
import pymupdf as fitz


def generate(folder):
    folder.mkdir(parents=True,exist_ok=True)
    for n,city,topic in [(11,"云岚","便民服务"),(12,"清溪","信息公开")]:
        with fitz.open() as doc:
            p=doc.new_page(width=595,height=842)
            def line(text,y,size=16,x=None,red=False):
                if x is None:
                    x=(595-size*len(text))/2
                p.insert_text((x,y),text,fontname="china-s",fontsize=size,
                              color=(.74,.08,.08) if red else (0,0,0))
            line("教学样本　机关与内容均为虚构",30,10,55)
            line(f"{city}示例市办公室文件",80,30,red=True)
            line(f"发文机关：{city}示例市办公室",116,14,70)
            line(f"示办〔2025〕{n}号",151)
            p.draw_line((63,167),(532,167),color=(.74,.08,.08),width=2)
            line(f"关于开展{topic}工作的通知",207,22)
            line(f"——{topic}专项工作安排",244,17)
            line("各示例区办公室、市服务中心，",290,x=70)
            line(f"{city}示例市各有关单位：",316,x=70)
            line(f"请各单位落实{topic}工作要求，按时报送工作材料。",365,x=90)
            line(f"份数：{n*2}",409,x=70)
            line(f"附件：1. {topic}实施方案",457,x=70)
            line("2. 进度登记表",484,x=118)
            line(f"{city}示例市办公室",565,x=320)
            line(f"2025年6月{n}日",607,x=344)
            p.draw_line((63,680),(532,680))
            line("抄送：示例市档案馆、示例市政务中心。",713,14,70)
            line(f"{city}示例市办公室　2025年6月{n+1}日印发",767,14)
            doc.save(folder/f"{n}_完整要素_{city}.pdf",deflate=True)


if __name__=="__main__":
    generate(Path(__file__).resolve().parents[1]/"examples/pdf")


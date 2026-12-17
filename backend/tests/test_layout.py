from types import SimpleNamespace
import pymupdf as fitz
import pytest

from app.catalog import extract, preset
from app.layout import teaching, combine
from app.routing import Options, route


def line(value, y, size=20):
    return dict(text=value, size=size, bbox=[.2,y,.8,y+.04])


@pytest.mark.parametrize("rotation,expected", [(0,"竖版"),(90,"横版")])
def test_rotated_cover(tmp_path, rotation, expected):
    path = tmp_path / "sample.pdf"
    with fitz.open() as pdf:
        pdf.new_page(width=600,height=900).set_rotation(rotation)
        pdf.save(path)
    doc = SimpleNamespace(original_name="测试课件：结构分析.pdf", page_count=1)
    rows = [SimpleNamespace(page=1, id=i, block_no=i, line_no=0, flags=0, **item)
            for i,item in enumerate([line("测试课件：",.37), line("结构分析",.4), line("专业课程",.84,9)])]
    pkg = dict(preset(), routing=Options(mode="slides").model_dump())
    results = extract(doc,rows,pkg,path)
    route(doc,rows,results,pkg["routing"])
    assert results[0]["routing"]["layout"] == expected+" · 独立封面"
    assert results[3]["value"] == "测试课件：结构分析"
    assert [s["span_ids"] for s in results[3]["sources"]] == [[0],[1]]
    rows[1].ocr_score=.71
    assert extract(doc,rows,pkg,path)[3]["status"] == "review"


def test_cover():
    lines=[line("计算基础",.22,40),line("算法专题",.36,24),line("讲 义",.54,22)]
    info,groups=teaching(lines,"竖版","auto")
    assert info["teaching"]=="lecture"
    assert combine(groups[0])=="计算基础｜算法专题（讲义）"
    lines=[line("图计算：",.3),line("搜索与路径",.34),line("课程组",.8,10)]
    assert teaching(lines,"横版","auto")[0]["teaching"]=="slides"
    assert "teaching" not in teaching(lines,"横版","official")[0]


def test_body_and_policy():
    body=[line("1. 实现数据共享，打通知",.12),line("识库。",.17)]
    for title,kind in [("实验二搜索实验介绍","lab"),("算法课后习题参考答案","textbook")]:
        info,groups=teaching([line(title,.08),*body],"竖版","auto")
        assert info["teaching"]==kind and combine(groups[0])==title
    assert not teaching([line("关于征订教材的通知",.1),*body],"竖版","auto")[1]
    assert not teaching([line("课程名称",.35),line("评分表",.4)],"横版","auto")[1]

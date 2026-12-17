from types import SimpleNamespace as Row
import pytest
from pydantic import ValidationError

from app.bibliography import compare, inspect
from app.catalog import extract, lines, preset
from app.headings import PRESETS, WEIGHTS
from app.routing import Options


def spans(texts):
    return [Row(id=i, text=t, size=16 if not i else 11, page=1, block_no=i,
                line_no=0, flags=0, bbox=[.2,.08+i*.08,.8,.11+i*.08])
            for i,t in enumerate(texts)]


def test_credits_and_date():
    rows=spans(["数据结构教材（第三版）","作者：张三","李明主编","出版时间：2024年2月29日",
                "出版日期：2023年2月29日","2026年9月版","2026年10月12日"])
    clean,facts=inspect(lines(rows),rows)
    assert [(f["key"],f["value"]) for f in facts]==[
        ("版本","第三版"),("作者","张三"),("主编","李明"),("出版日期","2024年2月29日"),("版本","2026年9月版")]
    assert facts[0]["review"] and facts[-1]["review"]
    assert facts[2]["source"]["span_ids"]==[2]
    assert clean[0]["text"]==rows[0].text and clean[-1]["text"]==rows[-1].text


def test_split_span():
    rows=spans(["计算机基础课后习题","李明主编"])
    rows[0].bbox=[.15,.1,.62,.13]
    rows[1].bbox=[.66,.1,.85,.13]
    rows[1].block_no=0
    clean,facts=inspect(lines(rows),rows)
    assert clean[0]["span_ids"]==[0] and facts[0]["source"]["span_ids"]==[1]
    assert clean[0]["typeset_center"]==.5


def test_checks():
    assert compare("999-WS•永久-2025-示例科-0001","某某机关通知")["similarity"] is None
    assert compare("实验3-2最短路径实验指南","3.2 最短路径实验介绍")["status"]=="一致"
    assert compare("实验3-2最短路径实验指南","3.3 最短路径实验介绍")["status"]=="章节编号冲突"
    assert compare("统计数据分析讲义","围棋基础实践指南")["status"]=="题名差异较大"
    assert compare("课程与班级学生考勤册","学生课堂考勤表")["status"]!="题名差异较大"


def test_scores_and_review():
    title="3.2 树结构遍历实验介绍"
    rows=spans([title,"1. 数据结构。"*8])
    def run(name,**settings):
        pkg=dict(preset(),routing=Options(**settings).model_dump())
        return extract(Row(original_name=name+".pdf",page_count=1),rows,pkg)[3]
    name="实验3-2树结构遍历实验指南"
    assert run(name)["scoring"]["weights"]==PRESETS["lab"]
    assert run(name,specialized=False)["scoring"]["weights"]==WEIGHTS
    strict=run(name,scoring={"lab":dict(weights=WEIGHTS,threshold=100)})
    assert strict["value"] is None and strict["scoring"]["threshold"]==100
    mismatch=run(name.replace("3-2","3-1"))
    assert mismatch["status"]=="review" and mismatch["value"] is None
    assert "章节编号冲突" in mismatch["message"]


@pytest.mark.parametrize("kind,weights", [("auto",WEIGHTS),("lab",{}),("lab",dict.fromkeys(WEIGHTS,0))])
def test_invalid_profile(kind,weights):
    with pytest.raises(ValidationError):
        Options(scoring={kind:dict(weights=weights,threshold=85)})

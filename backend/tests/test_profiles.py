from types import SimpleNamespace
from io import BytesIO
import json
import time
from zipfile import ZipFile
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.main import create_app,ROOT
from app import routing
from app.catalog import ARCHIVE
from app.routing import filename,Options


def test_name_parts():
    x=filename("003-WS•永久-2025-示例科-0004",Options())
    assert list(x["parts"].values())==["003","WS","永久","2025","示例科","0004"]
    opts=Options(separators="~",order=["门类","全宗号","年度","保管期限","件号","机构"])
    assert filename("WS~005~2025~30年~0011~秘书科",opts)["parts"]["全宗号"]=="005"
    assert filename("2023-2024-2教学日历（2024-02-29）",opts)["dates"]==["2024-02-29"]
    assert not filename("日历（2023-02-29）",opts)["dates"]
    assert filename("日历",Options(split="strict"))["status"]=="格式不符"


def test_profiles(tmp_path):
    p=json.loads((ROOT/'examples/rules/extended.json').read_text(encoding='utf8'))
    with TestClient(create_app(tmp_path)) as c:
        path='/api/v1/catalog/'
        plan=dict(name='归档',options=dict(pool=[dict(package=p),dict(package=p,keyword="不存在的匹配词")]))
        x=c.post(path+'profiles',json=plan).json()
        assert x['version']==1
        plan['options']['mode']='table'
        assert c.post(path+'profiles',json=plan).json()['version']==2
        opts=c.get(path+'profiles/'+x['id']).json()['options']
        assert opts['mode']=='auto'
        assert c.post(path+'validate',json=dict(name='bad',options=dict(order=['件号']*6))).status_code==422
        raw=next((ROOT/'examples/pdf').glob('11_*')).read_bytes()
        uid=c.post('/api/v1/documents',files={'file':('005-WS·永久-2025-秘书科-0001.pdf',raw)}).json()['id']
        res=c.post(path+'runs',json=dict(document_ids=[uid],options=opts))
        assert res.is_success,res.text
        url='/api/v1/runs/'+res.json()['id']
        for _ in range(100):
            state=c.get(url).json()
            if state['status']=='completed':break
            time.sleep(.05)
        assert state['status']=='completed',state
        r=c.get(url+'/results').json()[0]['results'][0]['routing']
        assert r['attempts'][0]['score']>=80 and r['attempts'][1]['score']==0,r
        assert r['selected'].endswith('V1')
        with ZipFile(BytesIO(c.get(url+'/download').content)) as z:
            s=load_workbook(BytesIO(z.read('公文汇总.xlsx')))['分类与档号']
            assert s['G2'].value=='0001' and s['B2'].value=='005'
            assert 'V1' in s['K2'].value


def test_equal_rules_conflict(monkeypatch):
    p=json.loads((ROOT/'examples/rules/extended.json').read_text(encoding='utf8'))
    texts=iter(['第一题名','第二题名'])
    def fake(rules,*args):
        r=next(x for x in rules if x.field=='main_title')
        v=next(texts)
        return [dict(field=r.field,raw=v,value=v,confidence=.99,status='matched',sources=[dict(bbox=r.sample.region)])]
    monkeypatch.setattr(routing,'execute',fake)
    pool=[dict(package=dict(p,name=n),scope='official') for n in ['方案甲','方案乙']]
    rows=[dict(field=k,status='missing',value=None,candidates=[]) for k in [ARCHIVE,'main_title','doc_number','signing_agency','issue_date']]
    routing.route(SimpleNamespace(original_name='文件.pdf',page_count=1),[],rows,dict(pool=pool,mode='official'))
    assert rows[1]['status']=='conflict' and rows[1]['value'] is None

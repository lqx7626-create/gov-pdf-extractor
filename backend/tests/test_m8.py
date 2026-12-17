from types import SimpleNamespace as Row
from io import BytesIO
import time
from zipfile import ZipFile
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.main import create_app,ROOT
from app.catalog import extract,preset


def heading(lines):
    rows=[Row(id=i,page=1,block_no=i,line_no=0,bbox=[.2,.08+i*.035,.8,.107+i*.035],
              size=size,flags=0,text=text) for i,(text,size) in enumerate(lines)]
    rows.append(Row(id=100,page=1,block_no=100,line_no=0,bbox=[.1,.5,.9,.52],
                    size=12,flags=0,text='普通正文。'*30))
    name=''.join(s for s,_ in lines)+'.pdf'
    return extract(Row(original_name=name,page_count=1),rows,preset())[3]


def test_different_sizes():
    a=heading([("春季《综合课程》",13),("课堂训练分组评分",17)])
    assert a["value"]=="春季《综合课程》课堂训练分组评分" and len(a["sources"])==2
    assert "居中" in a["breakdown"]


def test_wrap_and_noise():
    a=heading([("示范城市对外新闻发",20),("言人名录",20),("来源：www.example.com",12)])
    assert a["value"]=="示范城市对外新闻发言人名录"
    assert heading([("学号及姓名",20)])["value"] is None


def test_ocr_independent_of_threshold():
    rows=[Row(id=i,page=1,block_no=i,line_no=0,bbox=[.2,.08+i*.12,.8,.107+i*.12],
              size=size,flags=0,text=text,ocr_score=.78) for i,(text,size) in
              enumerate([("年度考勤表",18),("正文。"*30,10)])]
    settings=dict(preset(),threshold=65)
    title=extract(Row(original_name="年度考勤表.pdf",page_count=1),rows,settings)[3]
    assert title["value"] is None and title["status"]=="review" and "OCR" in title["message"]


def test_revision(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        def post(path,**data):
            r=c.post('/api/v1/'+path,json=data)
            assert r.is_success,r.text
            return r.json()
        def wait(run):
            path='/api/v1/runs/'+run['id']
            for _ in range(150):
                r=c.get(path).json()
                if r["status"]=="completed":return path
                time.sleep(.05)
            raise AssertionError(r)
        ids=[]
        for n in ("11","12"):
            f=next((ROOT/"examples/pdf").glob(n+"_*"))
            ids.append(c.post('/api/v1/documents',files={'file':(f.name,f.read_bytes())}).json()['id'])
        old=wait(post('catalog/runs',document_ids=ids,n=1))
        original=c.get(old+'/download').content
        item=c.get(old+'/results').json()[0]
        url=old+'/revise'
        change=dict(position=item["position"],field="main_title",value="=2+2",note="核对")
        assert c.post(url,json={"edits":[dict(change,ids=[999999])]}).status_code==422
        assert c.post(url,json={"edits":[dict(change,field='issue_date',value='20260231')]}).status_code==422
        new=wait(c.post(url,json={"edits":[change]}).json())
        result=c.get(new+'/results').json()[0]['results'][3]
        assert result['history'] and result['review']['note']=="核对"
        assert c.get(old+'/download').content==original
        with ZipFile(BytesIO(c.get(new+'/download').content)) as z:
            sheet=load_workbook(BytesIO(z.read('公文汇总.xlsx'))).active
            assert sheet.max_row==2 and sheet['D2'].data_type=='s' and sheet['D2'].value=='=2+2'

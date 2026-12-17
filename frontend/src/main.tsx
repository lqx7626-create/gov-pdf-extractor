import {Component,lazy,Suspense} from 'react'
const Batch=lazy(()=>import("./Batch").then(m=>({default:m.Batch})))
const Excel=lazy(()=>import('./Excel').then(m=>({default:m.Excel})))
import {Library} from './Library'
import type {Draft} from './Rules'
import {useState,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'

type Doc={id:string;original_name:string;page_count:number;status:string}
import {Editor} from './Editor'
import type {Span} from './geometry'
const base='/api/v1/documents'
async function request(path='',options?:RequestInit){
  const r=await fetch(base+path,options)
  const body=await r.json()
  if(!r.ok) throw Error(body.detail)
  return body
}
function App(){
  const [batch,batchMode]=useState(false)
  const [hadBatch,visitBatch]=useState(false)
  const [word,wordMode]=useState(false)
  const [wordVisited,seeWord]=useState(false)
  const [excel,mode]=useState(false)
  const [visited,visit]=useState(false)
  const [draft,update]=useState<Draft>()
  const [docs,list]=useState<Doc[]>([])
  const [doc,select]=useState<Doc>()
  const [page,go]=useState(1)
  const [loaded,loadedPage]=useState("")
  const [rows,show]=useState<Span[]>([])
  const [busy,wait]=useState('')
  const [error,report]=useState('')
  function open(d:Doc){select(d);go(1)}
  useEffect(()=>{request().then(ds=>{list(ds);if(ds.length)open(ds[0])}).catch(e=>report(e.message))},[])
  useEffect(()=>{
    let active=true
    show([]);loadedPage("")
    if(doc && ['ready','no_text'].includes(doc.status))
      request('/'+doc.id+'/spans?page='+page).then(r=>{if(active){show(r.spans);loadedPage(doc.id+"/"+page)}}).catch(e=>{if(active)report(e.message)})
    return ()=>{active=false}
  },[doc,page])
  async function scan(d:Doc,single=false){
    wait('本机 OCR 识别中，请勿关闭页面…');report('')
    try{
      const next=await request('/'+d.id+'/ocr'+(single?'?page='+page:''),{method:'POST'})
      list(old=>old.map(x=>x.id===d.id?next:x))
      if(single)select(next);else open(next)
    }catch(e){report(String(e))}
    finally{wait('')}
  }
  async function parse(items:(File|Doc)[]){
    if(items.length>3){report('每次最多选择 3 份样例');return}
    const errors:string[]=[]
    report('')
    try{
      for(const item of items){
        const name=item instanceof File?item.name:item.original_name
        wait('正在解析 '+name)
        try{
          let d:Doc
          if(item instanceof File){
            const data=new FormData()
            data.append('file',item)
            d=await request('',{method:'POST',body:data})
          }else d=item
          open(await request('/'+d.id+'/spans',{method:'POST'}))
        }catch(e){errors.push(name+' · '+String(e))}
      }
      list(await request())
    }catch(e){errors.push(String(e))}
    finally{wait('');report(errors.join(' / '))}
  }
  return <>
    <header><b>公文解析台</b><div className="tabs"><button aria-pressed={!excel&&!word&&!batch} onClick={()=>{batchMode(false);mode(false);wordMode(false)}}>规则提取</button><button aria-pressed={excel} onClick={()=>{batchMode(false);wordMode(false);mode(true);visit(true)}}>Excel 填表</button><button aria-pressed={word} onClick={()=>{batchMode(false);mode(false);wordMode(true);seeWord(true)}}>Word 填表</button><button aria-pressed={batch} onClick={()=>{batchMode(true);visitBatch(true);mode(false);wordMode(false)}}>批量运行</button></div><a href="/guide" target="_blank" rel="noopener" style={{color:"#fff",fontSize:14}}>使用手册 ↗</a></header>
    <main><section><div><h2>{batch?'批量运行与复核':word?'Word 填表':excel?'Excel 填表':'样例文档'}</h2>{batch?'抽样检查、全量处理和历史结果':busy||'每次可选择 1–3 份 PDF，单份不超过 50 MB'}</div>
    <label hidden={batch}>＋ 上传 PDF<input hidden type="file" accept=".pdf" multiple disabled={!!busy}
      onChange={e=>{parse(Array.from(e.target.files||[]));e.target.value=''}}/></label></section>
    <Library draft={draft} load={update}/>
    {error&&<p role="alert">{error}</p>}
    {visited&&<div hidden={!excel}><Suspense fallback="加载表格预览…"><Excel docs={docs} draft={draft}/></Suspense></div>}
    {wordVisited&&<div hidden={!word}><Suspense fallback="加载 Word…"><Excel word docs={docs} draft={draft}/></Suspense></div>}
    {hadBatch&&<div hidden={!batch}><Suspense fallback="加载任务…"><Batch active={batch} docs={docs} draft={draft} reload={()=>request().then(ds=>{list(ds);select(old=>ds.find((x:Doc)=>x.id===old?.id)||ds[0])}).catch(e=>report(String(e)))}/></Suspense></div>}
    <div hidden={excel||word||batch}>{!docs.length?<article><div><h2>先上传一份有文字层的 PDF</h2><p>框选文字 → 点击对应字段 → 生成规则并试运行</p><a href="/guide#demo" target="_blank" rel="noopener">用随附样例练习提取和填表 ↗</a></div></article>:
    <><section><select aria-label="选择文档" value={doc?.id} onChange={e=>open(docs.find(d=>d.id===e.target.value)!)}>
    {docs.map(d=><option key={d.id} value={d.id}>{d.original_name} · {d.page_count} 页 · {d.id.slice(0,6)}</option>)}</select>
    <div><button disabled={page<=1} onClick={()=>go(page-1)}>上一页</button>　{page} / {doc?.page_count}　
    <button disabled={page===(doc?.page_count)} onClick={()=>go(page+1)}>下一页</button></div></section>
    {doc?.status==='ready'&&loaded===doc.id+'/'+page&&!rows.length&&<section>本页未检测到文字<button disabled={!!busy} onClick={()=>scan(doc,true)}>仅识别本页</button></section>}
    {doc?.status==='no_text'&&<section><button disabled={!!busy} onClick={()=>scan(doc,true)}>仅识别本页</button><b>整份 PDF 未检测到文字层</b><button disabled={!!busy} onClick={()=>scan(doc)}>本机 OCR 识别扫描件</button></section>}
    {rows.some(s=>s.ocr_score!=null)&&<section>本页使用 PP-OCRv5 · 字号为估算值，粗体不可用。识别分低于 90% 的字段待核，请对照原件。</section>}
    {doc&&(doc.status==="failed"||doc.status==="uploaded"?<button onClick={()=>parse([doc])}>重新解析</button>:<Editor key={doc.id+'-'+(draft?.saved?.id||'')+'-'+(draft?.saved?.version||0)} id={doc.id} name={doc.original_name} count={doc.page_count} draft={draft} update={update} page={page} rows={rows} go={go}/>)}</>}    </div></main></>
}
class WorkspaceBoundary extends Component<{children:React.ReactNode}>{
  state={failed:false}
  static getDerivedStateFromError(){return {failed:true}}
  render(){
    if(!this.state.failed)return this.props.children
    return <main role="alert"><h2>工作台显示异常</h2><p>请保持本机服务运行，在新版 Edge 或 Chrome 中打开 {location.origin}。无需删除 data 文件夹。</p><button onClick={()=>location.reload()}>重新加载</button></main>
  }
}
createRoot(document.getElementById('root')!).render(<WorkspaceBoundary><App/></WorkspaceBoundary>)

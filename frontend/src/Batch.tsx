import {useEffect,useRef,useState} from 'react'
import type {Draft} from './Rules'
import './batch.css'

type Doc={id:string,original_name:string,status:string}
type Task={id:string,name:string,kind:string,total:number,count:number,status:string,completed:number,
  failed:number,current:string,created:string,finished?:string,rule_name:string,rule_version:number,
  template?:string,stats:Record<string,Record<string,number>&{name:string}>,
  summary:{written:number,review:number,outputs:number,output_errors:number}}
type Template={id:string,name:string,target_type:string,version:number,config:{mappings:unknown[]}}
type Source={page:number,text:string,bbox:number[]}
type Extraction={field:string,status:string,value:unknown,confidence:number,message:string,sources:Source[],candidates:{raw:string,sources:Source[]}[]}
type Item={document_id:string,filename:string,position:number,error:string,status:string,results:Extraction[]}
type Issue={document_id:string,filename:string,position:number,field:string,status:string,reason:string,target:string,extraction:Extraction}
const api='/api/v1'
const running=(r:Task)=>['queued','running','exporting','stopping'].includes(r.status)
const done=(r:Task)=>['completed','completed_with_errors'].includes(r.status)
const state:Record<string,string>={queued:'排队中',running:'正在提取',exporting:'正在生成文件',stopping:'正在停止',
  cancelled:'已取消',interrupted:'服务中断',failed:'失败',completed:'已完成',completed_with_errors:'完成，有异常',
  missing:'未命中',conflict:'冲突',matched:'命中',review:'待核',error:'错误',ready:'已解析',pending:'等待处理'}
async function request(path:string,options?:RequestInit){
  const res=await fetch(api+path,options)
  if(!res.ok)throw Error((await res.json().catch(()=>({}))).detail||'服务请求失败')
  return res.json()
}
function Evidence({id,r}:{id:string,r:Extraction}){
 const blocks=r.candidates?.length?r.candidates:[{raw:'原文',sources:r.sources}]
 return <>{blocks.map((c,i)=><div key={i}>
  <b>{c.raw}</b>
  {c.sources.map((s,j)=><div key={j}><a href={api+'/documents/'+id+'/file#page='+s.page} target="_blank" rel="noreferrer">原件第 {s.page} 页</a>　{s.text}
   <small>bbox　{s.bbox.map(n=>n.toFixed(4)).join(' / ')}</small></div>)}
 </div>)}</>
}
function Details({task}:{task:Task}){
 const [tab,view]=useState(done(task)&&task.summary.review?'review':'results')
 const [field,filter]=useState('')
 const [status,restrict]=useState('')
 const [page,turn]=useState(0)
 const [issues,load]=useState<Issue[]>([])
 const [rows,list]=useState<Item[]>([])
 const [total,count]=useState(0)
 const [error,warn]=useState('')
 const url='/runs/'+task.id
 const review=tab==='review'
 useEffect(()=>{
   let live=true
   warn('');load([]);list([])
   request(url+'/'+tab+'?offset='+page*20+'&limit=20&field='+field+'&status='+status).then(data=>{
     if(!live)return
     if(review){load(data.items);count(data.total)}else{list(data);count(task.total)}
   }).catch(e=>{if(live)warn(String(e))})
   return ()=>{live=false}
 },[url,page,tab,field,status,task.status])
 const title=(k:string)=>task.stats[k]?.name||'文件'
 return <>
  <div className="runbar">
   <button aria-pressed={!review} onClick={()=>{view('results');turn(0)}}>逐份结果</button>
   {done(task)&&<button aria-pressed={review} onClick={()=>{view('review');turn(0)}}>复核清单（{task.summary.review}）</button>}
   {review&&<>
    <select aria-label="筛选字段" value={field} onChange={e=>{turn(0);filter(e.target.value)}}><option value="">所有字段</option>
      {Object.keys(task.stats).map(k=><option key={k} value={k}>{title(k)}</option>)}</select>
    <select aria-label="筛选异常" value={status} onChange={e=>{turn(0);restrict(e.target.value)}}><option value="">所有异常</option>
      {['missing','conflict','review','error'].map(k=><option key={k} value={k}>{state[k]}</option>)}</select>
   </>}
   <button disabled={!page} onClick={()=>turn(page-1)}>上一组</button>
   {page+1} / {Math.max(1,Math.ceil(total/20))}
   <button disabled={(page+1)*20>=total} onClick={()=>turn(page+1)}>下一组</button>
  </div>
  {error&&<p>{error}</p>}
  {review&&!issues.length&&<small>没有符合条件的复核项。</small>}
  {issues.map((x,i)=><details key={page+'-'+i+'-'+x.document_id+x.target}><summary>
    <b>{title(x.field)} · {state[x.status]}</b>　{x.filename}　{x.reason}</summary>
    <small>序号 {x.position+1}　目标 {x.target}　文件 ID {x.document_id.slice(0,8)}</small>
    <Evidence id={x.document_id} r={x.extraction}/>
    <a href={api+'/documents/'+x.document_id+'/file'} target="_blank" rel="noreferrer">打开原件</a>
  </details>)}
  {rows.map(x=><details key={x.document_id}><summary>{x.position+1}　{x.filename} · {x.error||state[x.status]}　{ x.results.filter(r=>r.status==='matched').length} 项命中</summary>
   {x.results.map(r=><details key={r.field}><summary>{title(r.field)} · {state[r.status]}　{Array.isArray(r.value)?r.value.join('、'):String(r.value??r.message)}</summary>
   <Evidence id={x.document_id} r={r}/></details>)}
  </details>)}
 </>
}

export function Batch({docs,draft,active,reload}:{docs:Doc[],draft?:Draft,active:boolean,reload:()=>void}){
 const [templates,options]=useState<Template[]>([])
 const [template,useTemplate]=useState('')
 const [ids,choose]=useState<string[]>([])
 const [name,rename]=useState('')
 const [n,sample]=useState(1)
 const [history,show]=useState<Task[]>([])
 const [focus,select]=useState('')
 const [error,warn]=useState('')
 const [busy,wait]=useState(false)
 const [uploading,uploadState]=useState(false)
 const [progress,report]=useState('')
 const [failed,fail]=useState<string[]>([])
 const stop=useRef(false)
 const current=history.find(r=>r.id===focus)||history[0]
 const tpl=templates.find(t=>t.id===template)
 const saved=draft?.saved
 const can=saved&&saved.snapshot===JSON.stringify(draft.rules)&&ids.length>0&&ids.length<=500&&(!template||tpl)
 const live=history.some(running)
 useEffect(()=>{
   if(!active)return
   Promise.all(['excel','word'].map(k=>request('/templates?target_type='+k))).then(xs=>options(xs.flat().filter(t=>t.config.mappings.length))).catch(e=>warn(String(e)))
 },[active])
 useEffect(()=>{
   if(!active)return
   let valid=true
   let timer:number
   async function poll(){
     try{
       const rs:Task[]=await request('/runs')
       if(!valid)return
       warn(old=>old.startsWith("连接中断")?"":old)
       show(rs)
       if(rs.some(running))timer=window.setTimeout(poll,850)
       else if(live)reload()
     }catch(e){if(valid){warn('连接中断，正在重试');timer=window.setTimeout(poll,2500)}}
   }
   void poll()
   return ()=>{valid=false;clearTimeout(timer)}
 },[active,focus,live,busy])
 async function upload(files:File[]){
   if(!files.length)return
   if(files.length>500){warn('每批最多 500 份');return}
   wait(true);uploadState(true);warn('');fail([]);stop.current=false
   const accepted:string[]=[],bad:string[]=[]
   try{
     for(const [i,file] of files.entries()){
       if(stop.current)break
       report('上传 '+(i+1)+' / '+files.length+' · '+file.name)
       const body=new FormData()
       body.append('file',file)
       try{accepted.push((await request('/documents',{method:'POST',body})).id)}
       catch(e){bad.push(file.name+' · '+String(e))}
     }
     choose(accepted);fail(bad);reload()
     report((stop.current?'上传已停止 · ':'')+'成功 '+accepted.length+' 份，失败 '+bad.length+' 份')
   }finally{wait(false);uploadState(false)}
 }
 async function send(path:string,body?:object){
   wait(true);warn('')
   try{
     const r=await request(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
     show(old=>[r,...old.filter(x=>x.id!==r.id)]);select(r.id)
   }catch(e){warn(String(e))}finally{wait(false)}
 }
 function start(test:boolean){
   if(!saved)return
   const body={name,document_ids:ids,rule_version:saved.version,template_id:tpl?.id,template_version:tpl?.version}
   if(test)void send('/rulesets/'+saved.id+'/sample-run',{...body,n})
   else void send('/runs',{...body,ruleset_id:saved.id})
 }
 return <div className="batch">
  <div className="runpanel">
   <h3>新建批次</h3>
   <label className="filepicker">批量上传 PDF<input hidden type="file" accept=".pdf" multiple disabled={busy} onChange={e=>{
     const files=Array.from(e.target.files||[]);e.target.value='';void upload(files)
   }}/></label>
   {uploading&&<button onClick={()=>{stop.current=true}}>停止上传</button>}
   <small>{progress||'每次 1–500 份。上传后自动选中本次成功的文件。'}</small>
   {failed.length>0&&<details><summary>上传失败 {failed.length} 份</summary>{failed.map((x,i)=><p key={i}>{x}</p>)}</details>}
   <input placeholder="批次名称（选填）" value={name} maxLength={100} onChange={e=>rename(e.target.value)}/>
   <select aria-label="批量输出模板" value={template} onChange={e=>useTemplate(e.target.value)}>
    <option value="">仅提取和复核</option>
    {templates.map(t=><option key={t.id} value={t.id}>{t.target_type==='word'?'Word':'Excel'} · {t.name} V{t.version} · {t.id.slice(0,5)}</option>)}
   </select>
   <small>仅列出已保存映射的模板。抽样和全量均使用选定模板。</small>
   <div className="runbar"><b>已选 {ids.length} 份</b>
    <button disabled={busy} onClick={()=>choose(docs.slice(0,500).map(d=>d.id))}>选择最近 {Math.min(docs.length,500)} 份</button>
    <button disabled={busy} onClick={()=>choose([])}>清空</button>
   </div>
   <div className="pickdocs">{docs.map(d=><label key={d.id}>
    <input type="checkbox" disabled={busy||ids.length>=500&&!ids.includes(d.id)} checked={ids.includes(d.id)} onChange={e=>choose(e.target.checked?[...ids,d.id]:ids.filter(x=>x!==d.id))}/>
    {ids.includes(d.id)?(ids.indexOf(d.id)+1)+'. ':''}{d.original_name} · {d.id.slice(0,5)}
   </label>)}</div>
   <small>{saved&&saved.snapshot===JSON.stringify(draft.rules)?'规则 · '+saved.name+' V'+saved.version:'请先打开或保存抽取规则'}</small>
   <div className="runbar">
    <input type="number" aria-label="抽样数量" min={1} max={ids.length} value={n} onChange={e=>sample(Number(e.target.value))}/>
    <button disabled={busy||!can||n<1||n>ids.length||!Number.isInteger(n)} onClick={()=>start(true)}>随机抽样</button>
    <button className="start" disabled={busy||!can} onClick={()=>start(false)}>全量运行</button>
   </div>
   {error&&<p role="alert">{error}</p>}
   <h3>运行记录</h3>
   <div className="history">{history.map(r=><button key={r.id} aria-pressed={r.id===current?.id} onClick={()=>select(r.id)}>
    {r.name} · {r.kind==='sample'?'抽样':'全量'} {r.total} 份
    <small>{new Date(r.created).toLocaleString()} · {state[r.status]}</small></button>)}</div>
  </div>
  {!current?<article>上传文件后可先随机抽样，核对结果再运行整批。</article>:<div className="runpanel">
   <div className="runbar"><h3>{current.name} · {current.kind==='sample'?'抽样':'全量'}</h3>
   <b>{state[current.status]}</b>
   {running(current)&&<button disabled={busy||current.status==='stopping'} onClick={()=>send('/runs/'+current.id+'/cancel')}>取消任务</button>}
   {['failed','cancelled','interrupted'].includes(current.status)&&<button disabled={busy} onClick={()=>send('/runs/'+current.id+'/resume')}>继续处理</button>}
   {done(current)&&current.kind==='sample'&&<button disabled={busy} className="start" onClick={()=>send('/runs/'+current.id+'/full')}>按原配置全量运行 {current.count} 份</button>}
   </div>
   <small>{current.rule_name} V{current.rule_version}　/　{current.template||'仅提取'}　/　{new Date(current.created).toLocaleString()}</small>
   <progress max={current.total} value={current.completed}/>
   <div>提取进度 {current.completed} / {current.total}　文件失败 {current.failed}　{current.current}</div>
   {done(current)&&<>
    <div className="runlinks"><b>写入 {current.summary.written} 项 · 复核 {current.summary.review} 项</b>
      {Object.entries({download:'全部结果 ZIP',checklist:'下载复核清单',results:'提取结果',trace:'来源追溯',statistics:'统计 JSON'}).map(([k,v])=>
       <a key={k} href={api+'/runs/'+current.id+'/download?kind='+k}>{v}</a>)}
    </div>
   </>}
   <h3>字段统计</h3><small>命中率以已处理文件为分母，包含失败文件。填表转换异常另列入复核清单。</small>
   <div className="metrics"><table><thead><tr>{['字段','命中率','命中','未命中','冲突','待核','错误'].map(x=><th key={x}>{x}</th>)}</tr></thead>
   <tbody>{Object.entries(current.stats).map(([k,s])=><tr key={k}><td>{s.name}</td><td>{current.completed?(s.matched/current.completed*100).toFixed(1)+'%':'—'}</td>
    {['matched','missing','conflict','review','error'].map(x=><td key={x} className={x!=='matched'&&s[x]?'issue':''}>{s[x]}</td>)}</tr>)}</tbody></table></div>
   {!running(current)&&<Details key={current.id+current.status} task={current}/>}
  </div>}
 </div>
}

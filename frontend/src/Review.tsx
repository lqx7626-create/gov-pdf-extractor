import {useState,useEffect,useRef} from 'react'
import './review.css'
type Src={page:number,bbox:number[],span_ids:number[],text:string}
type Pick={value?:unknown,raw:string,sources:Src[],confidence?:number,breakdown?:Record<string,number>,table?:boolean}
type Result={field:string,value:unknown,message:string,status:string,sources:Src[],candidates:Pick[],review?:{time:string,note:string}}
type Item={filename:string,position:number,document_id:string,status:string,results:Result[]}
type Edit={position:number,field:string,value:string,note:string,ids:number[]}
type Span={id:number,bbox:number[],text:string}
const base='/api/v1'
const str=(v:unknown)=>Array.isArray(v)?v.join('\n'):String(v??'')
async function api(url:string,body?:object){
 const r=await fetch(base+url,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
 const x=await r.json()
 if(!r.ok)throw Error(typeof x.detail==='string'?x.detail:'请检查输入内容')
 return x
}
const rect=([x,y,a,b]:number[])=>({left:x*100+'%',top:y*100+'%',width:(a-x)*100+'%',height:(b-y)*100+'%'})
export function Review({task,close,created,start}:{task:{id:string,total:number,stats:Record<string,{name:string}>},close:()=>void,created:(r:any)=>void,start:{position?:number,field?:string}}){
 const [items,list]=useState<Item[]>([])
 const [index,choose]=useState(0)
 const [field,select]=useState(start.field||'main_title')
 const [edits,update]=useState<Record<string,Edit>>({})
 const [error,warn]=useState('')
 const [busy,wait]=useState(false)
 const [page,turn]=useState(1)
 const [pages,count]=useState(1)
 const [rows,show]=useState<Span[]>([])
 const [box,draw]=useState<number[]>()
 const drag=useRef<number[]|undefined>(undefined)
 const [zoom,scale]=useState(100)
 const [notice,report]=useState('')
 const [only,filter]=useState(false)
 const item=items[index]
 const doc=item?'/documents/'+item.document_id:''
 const result=item?.results.find(r=>r.field===field)||item?.results[0]
 const key=index+'/'+result?.field
 const draft=edits[key]
 const sources=result?.sources.length?result.sources:result?.candidates[0]?.sources||[]
 const chosen=draft?.ids||sources.filter(s=>s.page===sources[0]?.page).flatMap(s=>s.span_ids)
 const value=draft?.value??str(result?.value)
 const dirty=Object.keys(edits).length
 const dlg=useRef<HTMLDialogElement>(null)
 const quit=()=>{if(!dirty||confirm('放弃未提交的复核修改？'))close()}
 useEffect(()=>{dlg.current?.showModal()
   let ok=true
   async function load(){
     const all:Item[]=[]
     for(let i=0;i<task.total&&ok;i+=100)all.push(...await api('/runs/'+task.id+'/results?limit=100&offset='+i))
     if(ok){list(all);choose(Math.max(0,all.findIndex(r=>r.position===start.position)))}
   }
   load().catch(e=>warn(String(e)))
   return ()=>{ok=false}
 },[])
 useEffect(()=>{
   if(!dirty)return
   const guard=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=true}
   window.addEventListener('beforeunload',guard);return ()=>window.removeEventListener('beforeunload',guard)
 },[dirty])
 useEffect(()=>{turn(sources[0]?.page||1);report('');draw(undefined)},[index,field,doc])
 useEffect(()=>{
   if(!doc)return
   let ok=true
   show([])
   api(doc).then(x=>{if(ok)count(x.page_count)}).catch(e=>warn(String(e)))
   api(doc+'/spans?page='+page).then(x=>{if(ok)show(x.spans)}).catch(e=>{if(ok)warn(String(e))})
   return ()=>{ok=false}
 },[doc,page])
 function edit(data:Partial<Edit>){
   if(!result)return
   update(old=>({...old,[key]:{position:item.position,field:result.field,value,note:draft?.note||'',ids:chosen,...data}}))
 }
 function point(e:React.PointerEvent<HTMLDivElement>){
   const b=e.currentTarget.getBoundingClientRect()
   return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height].map(v=>Math.max(0,Math.min(1,v)))
 }
 function region(e:React.PointerEvent<HTMLDivElement>){
   const [x,y]=drag.current!,[a,b]=point(e)
   return [Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)]
 }
 async function submit(){
   wait(true);warn('')
   try{created(await api('/runs/'+task.id+'/revise',{edits:Object.values(edits)}))}
   catch(e){warn(String(e));wait(false)}
 }
 async function save(){
   const name=prompt('保存为单字段固定区域规则，适用于同版式文件。请输入名称')
   if(!name?.trim())return
   try{await api(doc+'/selection-rule',{field:result.field,name,ids:chosen});window.dispatchEvent(new Event('librarychange'));report('规则已保存，可从规则库打开试运行')}
   catch(e){warn(String(e))}
 }
 return <dialog className="review8" ref={dlg} onCancel={e=>{e.preventDefault();quit()}}>
 <header><b>批量复核　{items.length?index+1:0} / {task.total}</b>
 <span>已编辑 {dirty} 项　原任务保留</span>
 <button disabled={!dirty||busy} className="submit8" onClick={submit}>保存并生成复核版</button>
 <button disabled={busy} onClick={quit}>关闭</button></header>
 {error&&<p role="alert" onClick={()=>warn('')}>{error} ×</p>}
 {result&&<div className="layout8">
 <aside><label><input type="checkbox" checked={only} onChange={e=>filter(e.target.checked)}/> 仅看原提取异常</label>
 {items.map((r,i)=>{
   const pending=r.results.filter(x=>x.status!=='matched').length
   return (!only||pending>0)&&<button key={i} aria-pressed={i===index} onClick={()=>choose(i)}>{i+1}. {r.filename}<small>{pending?'待核 '+pending+' 项':'已命中'} {r.results.some(x=>edits[i+'/'+x.field])?' · 已编辑':''}</small></button>
 })}</aside>
 <section><div><button disabled={!index} onClick={()=>choose(index-1)}>上一份</button><button disabled={index===items.length-1} onClick={()=>choose(index+1)}>下一份</button>　
 <button disabled={page<=1} onClick={()=>turn(page-1)}>‹</button> {page} / {pages} <button disabled={page>=pages} onClick={()=>turn(page+1)}>›</button>
 <select value={zoom} onChange={e=>scale(+e.target.value)}>{[100,125,150,200].map(z=><option key={z} value={z}>{z}%</option>)}</select></div>
 <div className="paper8"><div key={doc+page} style={{width:zoom+'%',position:'relative',touchAction:'none',cursor:'crosshair'}}
 onPointerDown={e=>{if(e.button!==0||item.status!=='ready')return;e.currentTarget.setPointerCapture(e.pointerId);drag.current=point(e)}}
 onPointerMove={e=>{if(drag.current)draw(region(e))}}
 onPointerCancel={()=>{drag.current=undefined;draw(undefined)}}
 onPointerUp={e=>{
   if(!drag.current)return
   const [x,y,a,b]=region(e);drag.current=undefined;draw(undefined)
   const picked=rows.filter(({bbox:[l,t,r,d]})=>a-x<.005&&b-y<.005?l<=x&&x<=r&&t<=y&&y<=d:x<=(l+r)/2&&(l+r)/2<=a&&y<=(t+d)/2&&(t+d)/2<=b)
   if(picked.length)edit({ids:picked.map(s=>s.id),value:picked.map(s=>s.text).join('').trim()})
 }}>
 <img draggable={false} src={base+doc+'/pages/'+page+'/image'} alt="原文预览"/>
 {rows.map(s=><i key={s.id} title={s.text} className={chosen.includes(s.id)?'green8':''} style={rect(s.bbox)}/>)}
 {box&&<i className="region8" style={rect(box)}/>}</div></div></section>
 <aside><b>选择字段，再点选或框选原文</b>
 {item.results.map(r=><button key={r.field} onClick={()=>select(r.field)} aria-pressed={r.field===result.field}>
 <strong>{task.stats[r.field].name}</strong>　{edits[index+'/'+r.field]?'已编辑':r.status==='matched'?'命中':'待核'}
 <small>{edits[index+'/'+r.field]?.value??(str(r.value)||r.message)}</small></button>)}
 <fieldset disabled={busy||item.status!=='ready'}><legend>{task.stats[result.field].name}</legend>
 <textarea aria-label="复核值" value={value} placeholder="输入修正值，留空继续待核" onChange={e=>edit({value:e.target.value})}/>
 <input aria-label="复核备注" maxLength={300} value={draft?.note||''} placeholder="复核备注（可选）" onChange={e=>edit({note:e.target.value})}/>
 <button onClick={()=>edit({})}>确认此值</button><button disabled={!draft} onClick={()=>update(old=>{const copy={...old};delete copy[key];return copy})}>撤销</button>
 <button disabled={!chosen.length} onClick={save}>选区另存规则</button></fieldset>
 {notice&&<p>{notice}</p>}
 {sources.length>0&&<small>原始位置　{sources.map(s=>'第 '+s.page+' 页 '+s.bbox.map(n=>n.toFixed(3)).join(' / ')).join('；')}</small>}
 {result.review&&<small>上次复核 {result.review.time} {result.review.note}</small>}
 {result.candidates.map((c,i)=><button key={i} disabled={item.status!=='ready'} onClick={()=>{turn(c.sources[0]?.page||1);edit({ids:c.sources.filter(s=>s.page===c.sources[0]?.page).flatMap(s=>s.span_ids),value:str(c.value??c.sources.map(s=>s.text).join(''))})}}>
 候选 {i+1}　{c.table?'表格标题 ':''}{c.confidence!=null?Math.round(c.confidence*100)+' 分':''}<small>{c.raw}</small>
 {c.breakdown&&<small>{Object.entries(c.breakdown).map(([k,v])=>k+v).join(' · ')}</small>}</button>)}
 </aside></div>}</dialog>
}

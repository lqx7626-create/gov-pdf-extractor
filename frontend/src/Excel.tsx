import {WordPreview,type Target} from './WordPreview'
import {useEffect,useState} from 'react'
import * as XLSX from 'xlsx'
import type {Draft} from './Rules'
import './excel.css'

type Doc={id:string,original_name:string,status:string}
type Step={name:string,param:string}
type Mapping={field:string,target:string,transform:Step[]}
type Config={sheet:string,mode:string,start_row:number,mappings:Mapping[],conflict_policy:string,on_miss:string}
type Template={id:string,name:string,version:number,config:Config}
type Result={id:string,documents:number,written:number,review:number,outputs:string[]}
const transforms:Record<string,string>={join:'拼接列表',date_format:'日期格式',trim:'去首尾空白',remove_spaces:'去空格',normalize_docno:'规范文号',truncate:'截取前 N 字'}
const base='/api/v1/templates'
async function api(path='',method='GET',data?:unknown){
 const form=data instanceof FormData
 const res=await fetch(base+path,{method,headers:form?{}:{'Content-Type':'application/json'},body:form?data:JSON.stringify(data)})
 if(!res.ok)throw Error((await res.json().catch(()=>({}))).detail||'模板处理失败，请检查文件和映射')
 return res.json()
}

function Grid({ws,cfg,names,place,chosen}:{ws:XLSX.WorkSheet,cfg:Config,names:Record<string,string>,place:(a:string,k?:string)=>void,chosen:string}){
 const [start,go]=useState({r:0,c:0})
 const [address,type]=useState('A1')
 const merges=ws['!merges']||[]
 const index=new Map(cfg.mappings.map(m=>[m.target,m.field]))
 function position(a:string){
   const p=XLSX.utils.decode_cell(a)
   const merge=merges.find(m=>m.s.r<=p.r&&p.r<=m.e.r&&m.s.c<=p.c&&p.c<=m.e.c)
   return merge?.s||p
 }
 function jump(){
   const a=address.trim().toUpperCase()
   if(!/^[A-Z]{1,3}[1-9][0-9]{0,6}$/.test(a))return
   const p=position(a)
   if(p.r<1048576&&p.c<16384)go(p)
 }
 const cols=Array.from({length:Math.min(16,16384-start.c)},(_,i)=>i+start.c)
 return <>
   <div className="jump"><input aria-label="定位地址" value={address} onChange={e=>type(e.target.value)}/>
   <button onClick={jump}>定位</button>
   <button onClick={()=>go({...start,r:Math.max(0,start.r-25)})}>↑ 25 行</button>
   <button onClick={()=>go({...start,r:Math.min(1048575,start.r+25)})}>↓ 25 行</button>
   <button onClick={()=>go({...start,c:Math.max(0,start.c-16)})}>←</button>
   <button onClick={()=>go({...start,c:Math.min(16383,start.c+16)})}>→</button></div>
   <div className="worksheet"><table><thead><tr><th></th>{cols.map(c=><th key={c}>{XLSX.utils.encode_col(c)}</th>)}</tr></thead>
   <tbody>{Array.from({length:Math.min(25,1048576-start.r)},(_,i)=>{
     const r=start.r+i
     return <tr key={r}><th>{r+1}</th>{cols.map(c=>{
       const a=XLSX.utils.encode_cell({r,c})
       const merge=merges.find(m=>m.s.r<=r&&r<=m.e.r&&m.s.c<=c&&c<=m.e.c)
       if(merge&&(r!==Math.max(start.r,merge.s.r)||c!==Math.max(start.c,merge.s.c)))return null
       const origin=merge?XLSX.utils.encode_cell(merge.s):a
       const cell=ws[origin]
       const field=index.get(origin)
       const occupied=!!cell&&(cell.v!=null||!!cell.f||!!cell.l)
       const val=cell?.f?'='+cell.f:cell?.w??cell?.v??''
       const text=field?'↳ '+(names[field]||'字段未找到'):String(val)
       return <td key={c} data-cell={origin} title={origin+' '+text}
         colSpan={merge?Math.min(merge.e.c,start.c+15)-c+1:1} rowSpan={merge?Math.min(merge.e.r,start.r+24)-r+1:1}
         className={field?'bound':occupied?'filled':cfg.mode==='aggregate'&&r+1===cfg.start_row?'seed':''}
         onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();place(origin,e.dataTransfer.getData('text/plain'))}}
         onClick={()=>{type(origin);if(chosen)place(origin,chosen)}}>{text}</td>
     })}</tr>
   })}</tbody></table></div>
 </>
}

export function Excel({docs,draft,word=false}:{docs:Doc[],draft?:Draft,word?:boolean}){
 const kind=word?'word':'excel'
 const format=word?'Word':'Excel'
 const [file,docx]=useState<ArrayBuffer>()
 const [targets,catalog]=useState<Target[]>([])
 const [list,templates]=useState<Template[]>([])
 const [t,choose]=useState<Template>()
 const [book,show]=useState<XLSX.WorkBook>()
 const [names,fields]=useState<Record<string,string>>({})
 const [chosen,select]=useState('')
 const [ids,check]=useState<string[]>([])
 const [busy,wait]=useState(false)
 const [error,warn]=useState('')
 const [notice,say]=useState('')
 const [result,done]=useState<Result>()
 const [dirty,change]=useState(false)
 const cfg=t?.config
 const ws=cfg&&book?.Sheets[cfg.sheet]
 const saved=draft?.saved
 const clean=saved&&JSON.stringify(draft.rules)===saved.snapshot
 const keys=draft?.rules.map(r=>r.field)||[]
 useEffect(()=>{api("?target_type="+kind).then(templates).catch(e=>warn(String(e)))},[])
 useEffect(()=>{select('');done(undefined);fetch('/api/v1/fields').then(r=>r.json()).then(ds=>fields(Object.fromEntries(ds.map((d:{key:string,name:string})=>[d.key,d.name])))).catch(e=>warn(String(e)))},[draft])
 useEffect(()=>{
   if(!dirty)return
   const protect=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=true}
   window.addEventListener('beforeunload',protect)
   return ()=>window.removeEventListener('beforeunload',protect)
 },[dirty])
 async function run(task:()=>Promise<void>){
   wait(true);warn('');say('')
   try{await task()}catch(e){warn(String(e))}finally{wait(false)}
 }
 async function open(template:Template){
   const r=await fetch(base+'/'+template.id+(word?'/word-preview':'/file'))
   if(!r.ok)throw Error('读取模板失败')
   if(word){const items=await api('/'+template.id+'/word-targets');docx(await r.arrayBuffer());catalog(items)}
   else show(XLSX.read(await r.arrayBuffer(),{type:'array',cellHTML:false,cellFormula:true}))
   choose(template);change(false);done(undefined);select('')
 }
 function edit(patch:Partial<Config>,name?:string){
   if(!t)return
   choose({...t,name:name??t.name,config:{...t.config,...patch}})
   change(true);done(undefined);say('');warn('')
 }
 function reset(patch:Partial<Config>){
   if(!cfg?.mappings.length||confirm('切换后将清空当前映射，保存前原配置仍可恢复。继续吗？'))edit({...patch,mappings:[]})
 }
 function place(a:string,k?:string){
   if(busy||!k||!keys.includes(k)||!cfg)return
   if(word){
     if(!targets.some(x=>x.target===a))return
     if(cfg.mappings.some(m=>m.target===a)){warn('目标已绑定，请先移除旧映射');return}
     edit({mappings:[...cfg.mappings,{field:k,target:a,transform:[]}]})
     select('');return
   }
   if(!ws)return
   const p=XLSX.utils.decode_cell(a)
   const dest=cfg.mode==='aggregate'?XLSX.utils.encode_cell({r:cfg.start_row-1,c:p.c}):a
   const cell=ws[dest]
   if(cell&&(cell.v!=null||cell.f||cell.l)){warn(dest+' 已有内容或公式，请选择空白单元格');return}
   if(cfg.mappings.some(m=>m.target===dest)){warn(dest+' 已绑定，请先移除旧映射');return}
   edit({mappings:[...cfg.mappings,{field:k,target:dest,transform:[]}]})
   select('')
 }
 function matchLabels(){
   if(!cfg)return
   if(word){
     const added:Mapping[]=[]
     for(const x of targets){
       const k=keys.find(key=>key===x.hint||names[key]===x.hint)
       if(k&&!cfg.mappings.some(m=>m.target===x.target))added.push({target:x.target,field:k,transform:[]})
     }
     if(added.length)edit({mappings:[...cfg.mappings,...added]})
     say(added.length?'请核对映射位置':'未找到同名目标')
     return
   }
   if(!ws)return
   const existing=new Set(cfg.mappings.map(m=>m.target))
   const added:Mapping[]=[]
   for(const a of Object.keys(ws)){
     if(a.startsWith('!'))continue
     const p=XLSX.utils.decode_cell(a)
     const field=keys.find(k=>names[k]===String(ws[a]?.v||'').trim())
     if(!field)continue
     if(cfg.mode==='aggregate'&&p.r!==cfg.start_row-2)continue
     const target=XLSX.utils.encode_cell(cfg.mode==='aggregate'?{r:p.r+1,c:p.c}:{r:p.r,c:p.c+1})
     if(existing.has(target)||ws[target]?.v!=null||ws[target]?.f||ws[target]?.l)continue
     added.push({field,target,transform:field==='issue_date'||field==='print_date'?[{name:'date_format',param:'YYYY-MM-DD'}]:[]})
     existing.add(target)
   }
   if(added.length)edit({mappings:[...cfg.mappings,...added]})
   say(added.length?'请检查自动匹配的目标位置':'未找到可新增的同名标签')
 }
 function replace(m:Mapping,chain:Step[]){
   if(cfg)edit({mappings:cfg.mappings.map(old=>old===m?{...m,transform:chain}:old)})
 }
 async function save(){
   if(!t)return
   const next=await api('/'+t.id,'PUT',{name:t.name,version:t.version,config:t.config})
   templates(list.map(x=>x.id===next.id?next:x));choose(next);change(false);say('映射已保存')
 }
 const path=result?'/api/v1/fill-runs/'+result.id+'/files/':''
 const ready=docs.filter(d=>['ready','no_text'].includes(d.status))
 return <div className="excel">
 <fieldset disabled={busy}>
   <section><div className="bar">
    <label>上传 {format} 模板<input type="file" hidden accept={word?'.docx':'.xlsx'} onChange={e=>{
      const file=e.target.files?.[0];e.target.value=''
      if(!file||dirty&&!confirm('放弃未保存的映射？'))return
      void run(async()=>{const data=new FormData();data.append('file',file)
        const x=await api('','POST',data);templates([...list,x]);await open(x)})
    }}/></label>
    <select aria-label="模板库" value={t?.id||''} onChange={e=>{
      const x=list.find(i=>i.id===e.target.value)
      if(x&&(!dirty||confirm('放弃未保存的映射？')))void run(()=>open(x))
    }}><option value="" disabled>打开已有模板</option>{list.map(x=><option value={x.id} key={x.id}>{x.name} · V{x.version} · {x.id.slice(0,4)}</option>)}</select>
    {t&&<><input aria-label="模板名称" value={t.name} onChange={e=>edit({},e.target.value)}/>
    <label>导入映射<input hidden type="file" accept="application/json" disabled={busy} onChange={e=>{
      const file=e.target.files?.[0];e.target.value=''
      if(!file||dirty&&!confirm('替换当前未保存映射？'))return
      void run(async()=>{
        if(file.size>262144)throw Error('映射文件过大')
        const data=JSON.parse(await file.text())
        if(data.schema_version!=='1.0'||data.target_type!==kind)throw Error('映射类型与模板不一致')
        const next=await api('/'+t.id+'/validate','POST',data.config)
        edit(next)
      })
    }}/></label>
    {!dirty&&cfg?.mappings.length?<a href={base+'/'+t.id+'/export'} download>导出映射</a>:null}
    <button disabled={!dirty} onClick={()=>run(save)}>保存映射</button>
    <button disabled={!dirty} onClick={()=>run(()=>open(list.find(x=>x.id===t.id)!))}>撤销修改</button>
    <button onClick={()=>{if(confirm('归档后将从模板列表移除，已有输出不受影响。'))void run(async()=>{await api('/'+t.id,'DELETE');templates(list.filter(x=>x.id!==t.id));choose(undefined);change(false);done(undefined)})}}>归档</button></>}
   </div><small>{busy?'正在处理…':dirty?'映射未保存　'+notice:notice}</small></section>
   {error&&<p role="alert">{error}</p>}
   {!clean&&<p>请先在上方打开或保存一套抽取规则。</p>}
   {result&&<div className="resultbar"><b>已处理 {result.documents} 份 · 写入 {result.written} 项 · 复核 {result.review} 项</b>
    <a href={path+'0'}>下载全部 ZIP</a><a href={path+'1'}>复核清单</a><a href={path+'2'}>来源追溯</a>
    {result.outputs.slice(0,5).map((name,i)=><a key={i} href={path+(i+3)}>{name}</a>)}</div>}
   {!t||!cfg||(word?!file:!ws)?<article>上传 {word?".docx":".xlsx"} 模板，或从模板库中选择已保存的映射。<br/>可用 examples/templates 中的示例开始体验。</article>:
    <div className="excel-layout">
      <div className="gridbox">
        {word?<><div className="bar"><b>每份 PDF 生成一个 Word 文档</b><button onClick={matchLabels} disabled={!keys.length}>按同名标签匹配</button></div>
          <WordPreview file={file!} targets={targets} mapped={new Map(cfg.mappings.map(m=>[m.target,names[m.field]||m.field]))} chosen={chosen} place={place}/></>:<>
        <div className="bar"><select aria-label="工作表" value={cfg.sheet} onChange={e=>reset({sheet:e.target.value})}>
          {book?.SheetNames.map(n=><option key={n}>{n}</option>)}</select>
        <select aria-label="生成方式" value={cfg.mode} onChange={e=>reset({mode:e.target.value})}>
          <option value="per_document">每份 PDF 独立生成</option><option value="aggregate">多份汇总到一张表</option></select>
        {cfg.mode==='aggregate'&&<>起始行 <input type="number" aria-label="起始行" min={1} max={1048576} value={cfg.start_row}
          onChange={e=>{const n=Math.max(1,Math.min(1048576,Math.floor(+e.target.value)))
           edit({start_row:n,mappings:cfg.mappings.map(m=>({...m,target:m.target.replace(/[0-9]+$/,String(n))}))})}}/></>}
        <button disabled={!keys.length} onClick={matchLabels}>按同名标签匹配</button></div>
        <small>{cfg.mode==='aggregate'?'拖到目标列，从指定起始行按右侧勾选顺序逐行写入。':'拖到空白单元格，或先点字段再点单元格。'} 预览显示内容和合并范围。</small>
        <Grid key={t.id+cfg.sheet} ws={ws!} cfg={cfg} names={names} place={place} chosen={chosen}/></>}
      </div>
      <div className="bindings"><b>可用字段 · {keys.length}</b>
      <div>{keys.map(k=><button draggable key={k} className={chosen===k?'selected':''}
        onDragStart={e=>e.dataTransfer.setData('text/plain',k)} onClick={()=>select(chosen===k?'':k)}>{names[k]||k}</button>)}</div>
      <h4>输出文件 · 已选 {ids.length} 份</h4>
      <button onClick={()=>{check(ids.length?[]:ready.map(d=>d.id));done(undefined)}}>{ids.length?'清空选择':'全选 PDF'}</button>
      <div className="doclist">{ready.map(d=><label key={d.id}><input type="checkbox" checked={ids.includes(d.id)}
        onChange={e=>{check(e.target.checked?[...ids,d.id]:ids.filter(id=>id!==d.id));done(undefined)}}/>
        {ids.includes(d.id)?(ids.indexOf(d.id)+1)+'. ':''}{d.original_name} · {d.id.slice(0,5)}</label>)}</div>
      <button className="generate" disabled={!clean||dirty||!ids.length||!cfg.mappings.length}
       onClick={()=>run(async()=>{done(undefined);done(await api('/'+t.id+'/fill','POST',{version:t.version,ruleset_id:saved!.id,rule_version:saved!.version,document_ids:ids}))})}>生成 {format}</button>
      <small>异常留空并列入复核。{word?'仅填已映射位置，书签内的样例文字将被替换。':'已有内容、公式和重复目标不会被覆盖。'}</small>
      <h4>字段映射 · {cfg.mappings.length}</h4>
      {cfg.mappings.map(m=><div className="mapping" key={m.target}>
        <b>{targets.find(x=>x.target===m.target)?.label||m.target} ← {names[m.field]||m.field}</b> <button onClick={()=>edit({mappings:cfg.mappings.filter(x=>x!==m)})}>移除</button>
        {m.transform.map((step,i)=>{
          const set=(param:string)=>replace(m,m.transform.map((x,j)=>i===j?{...x,param}:x))
          return <div key={i}>{i+1}. {transforms[step.name]}
            {step.name==='date_format'?<select value={step.param} onChange={e=>set(e.target.value)}>{['YYYY-MM-DD','YYYY年M月D日','YYYY/MM/DD'].map(x=><option key={x}>{x}</option>)}</select>:
             step.name==='join'||step.name==='truncate'?<input aria-label="转换参数" value={step.param} onChange={e=>set(e.target.value)}/>:null}
            <button onClick={()=>replace(m,m.transform.filter((_,j)=>j!==i))}>×</button></div>})}
        <select aria-label="添加转换" value="" disabled={m.transform.length>=8} onChange={e=>{const name=e.target.value
          if(name)replace(m,[...m.transform,{name,param:name==='date_format'?'YYYY-MM-DD':name==='join'?'、':name==='truncate'?'50':''}])}}>
          <option value="">＋ 转换</option>{Object.entries(transforms).map(([k,n])=><option key={k} value={k}>{n}</option>)}</select>
      </div>)}
      </div>
    </div>}
 </fieldset></div>
}

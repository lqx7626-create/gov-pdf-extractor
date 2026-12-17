import {useEffect,useState} from 'react'
type Ref={id:string,name:string,version:number}
type Pack={name:string,version:number,fields:{key:string}[]}
type Candidate={package:Pack,scope:string,keyword:string}
type Score={weights:Record<string,number>,threshold:number}
export type Options={specialized:boolean,scoring:Record<string,Score>,mode:string,split:string,separators:string,order:string[],pool:Candidate[],threshold:number,weights:Record<string,number>}
export const globalWeights={位置:15,字号:20,居中:15,行间距:15,文件名:10,标题特征:10,下方留白:10,加粗:5}
const kinds={auto:'自动判断',official:'标准公文',policy:'规章制度',table:'表格文档',general:'通用文档',slides:'课件',lecture:'讲义',textbook:'教材',lab:'实验指南'}
const choices=Object.entries(kinds).map(([key,label])=><option key={key} value={key}>{label}</option>)
const fields=['全宗号','门类','保管期限','年度','机构','件号']
export const defaults={specialized:true,scoring:{} as Record<string,Score>,mode:'auto',split:'auto',separators:'-•▪·—_',order:fields,pool:[] as Candidate[]}
const url='/api/v1'
async function api(path:string,body?:unknown){
 const r=await fetch(url+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})
 const x=await r.json()
 if(!r.ok)throw Error(x.detail||'无法读取方案')
 return x
}
export function Profiles({opts,change}:{opts:Options,change:(o:Options)=>void}){
 const [kind,pick]=useState('lab')
 const [presets,loadPresets]=useState<Record<string,Record<string,number>>>({})
 const [rules,setRules]=useState<Ref[]>([])
 const [plans,list]=useState<Ref[]>([])
 const [name,rename]=useState('我的目录方案')
 const [msg,notify]=useState('')
 const [error,warn]=useState('')
 const [preview,show]=useState('')
 const [test,example]=useState('999-WS•永久-2025-示例科-0001.pdf')
 const set=(o:Partial<Options>)=>{change({...opts,...o});notify('');warn('')}
 const wrap=async(fn:()=>Promise<void>)=>{try{warn('');notify('');await fn()}catch(e){warn(String(e))}}
 useEffect(()=>{
   const refresh=()=>wrap(async()=>{list(await api('/catalog/profiles'));setRules(await api('/rulesets'))})
   void wrap(async()=>loadPresets(await api('/catalog/scoring')))
   refresh();window.addEventListener('librarychange',refresh)
   return ()=>window.removeEventListener('librarychange',refresh)
 },[])
 useEffect(()=>{
   let valid=true
   show('')
   const timer=setTimeout(()=>{if(test)api('/catalog/preview',{stem:test,order:opts.order,separators:opts.separators,split:opts.split}).then(r=>{
     if(valid)show([r.status,...Object.entries(r.parts).map(([k,v])=>k+' '+v),...r.dates.map((d:string)=>'参考日期 '+d)].join(' · '))
   }).catch(()=>{if(valid)show('请检查分隔符和字段顺序')})},250)
   return ()=>{valid=false;clearTimeout(timer)}
 },[test,opts.order,opts.separators,opts.split])
 const payload={name,schema_version:'catalog-1',options:opts}
 const apply=(p:typeof payload)=>{rename(p.name);change({...defaults,...p.options,weights:p.options.weights||opts.weights})}
 function add(ref:Ref){
   void wrap(async()=>{
    const {id,created,created_at,...pack}=await api('/rulesets/'+ref.id+'?version='+ref.version)
    if(!pack.fields.some((f:{key:string})=>['main_title','issue_date','doc_number','issuing_agency','signing_agency'].includes(f.key)))throw Error('规则没有目录可用字段')
    if(opts.pool.some(t=>JSON.stringify(t.package)===JSON.stringify(pack)))throw Error('已加入该版本')
    set({pool:[...opts.pool,{package:pack,scope:'auto',keyword:''}]})
   })
 }
 const edit=(i:number,part:Partial<Candidate>)=>set({pool:opts.pool.map((c,j)=>j===i?{...c,...part}:c)})
 const custom=opts.scoring[kind]
 const recommended=opts.specialized&&Object.entries(globalWeights).every(([k,v])=>opts.weights[k]===v)&&presets[kind]
 const current=custom||{weights:recommended||opts.weights,threshold:opts.threshold}
 const adjust=(part:Partial<Score>)=>set({scoring:{...opts.scoring,[kind]:{...current,...part}}})
 return <div className="profiles">
 <label>文档类型<select aria-label="文档类型" value={opts.mode} onChange={e=>set({mode:e.target.value})}>{choices}</select></label>
 <details><summary>分类评分与文件名核对</summary>
 <small>文件名仅用于核对。章节编号冲突或题名差异较大时留空待核。作者、主编、版本和出版日期可在「分类与档号」查看。</small>
 <label><input type="checkbox" checked={opts.specialized} onChange={e=>set({specialized:e.target.checked})}/>教学资料使用推荐权重</label>
 <small>修改全局权重后，推荐权重暂停使用。单独设置的分类优先，随方案保存。</small>
 <select aria-label="评分类型" value={kind} onChange={e=>pick(e.target.value)}>{choices.slice(1)}</select>
 <small>{custom?'分类自定义':recommended?'分类推荐':'继承全局'} · 修改下方任一数值可单独配置此类型</small>
 <div className="weights8">{Object.entries(current.weights).map(([k,v])=><label key={k}>{k}<input aria-label={'分类权重'+k} type="number" min={0} max={100} value={v} onChange={e=>adjust({weights:{...current.weights,[k]:+e.target.value}})}/></label>)}</div>
 <label>分类写入门槛<input type="number" min={65} max={100} value={current.threshold} onChange={e=>adjust({threshold:+e.target.value})}/></label>
 <button disabled={!custom} onClick={()=>{const next={...opts.scoring};delete next[kind];set({scoring:next})}}>重置此类型</button>
 </details>
 <details><summary>档号拆分与文件名预览</summary>
 <select aria-label="档号拆分" value={opts.split} onChange={e=>set({split:e.target.value})}>
 <option value="auto">格式符合时拆分</option><option value="strict">严格模式 · 不符则档号待核</option><option value="off">不拆分</option></select>
 <small>按文件名顺序设置六段。切换字段会交换位置。分隔符中每个字符均可单独分隔。</small>
 <div className="slots">{opts.order.map((key,i)=><select key={i} aria-label={'第'+(i+1)+'段'} value={key} onChange={e=>{
 const val=e.target.value;set({order:opts.order.map(k=>k===key?val:k===val?key:k)})
 }}>{fields.map(k=><option key={k}>{k}</option>)}</select>)}</div>
 <label>分隔符<input aria-label="分隔符" maxLength={12} value={opts.separators} onChange={e=>set({separators:e.target.value})}/></label>
 <input aria-label="文件名预览" value={test} onChange={e=>example(e.target.value)}/><small>{preview}</small>
 </details>
 <details><summary>匹配已保存规则（{opts.pool.length}）</summary>
 <small>最多选 12 套。逐份比较字段命中、位置和关键词。单字段规则请指定类型或首页关键词。候选值不一致时留空待核。</small>
 <select aria-label="添加候选规则" disabled={opts.pool.length>=12} value="" onFocus={()=>api('/rulesets').then(setRules).catch(e=>warn(String(e)))} onChange={e=>{if(e.target.value)add(rules[+e.target.value])}}>
 <option value="">＋ 选择规则版本</option>{rules.map((r,i)=><option key={i} value={i}>{r.name} V{r.version} · {r.id.slice(0,5)}</option>)}</select>
 {opts.pool.map((c,i)=><div className="candidate8" key={i}><b>{c.package.name} V{c.package.version}</b>
 <button onClick={()=>set({pool:opts.pool.filter((_,j)=>i!==j)})}>移除</button>
 <select aria-label="规则适用范围" value={c.scope} onChange={e=>edit(i,{scope:e.target.value})}><option value="auto">全部类型</option>{choices.slice(1)}</select>
 <input maxLength={60} placeholder="首页必须包含（可选）" value={c.keyword} onChange={e=>edit(i,{keyword:e.target.value})}/></div>)}
 </details>
 <details><summary>保存、打开或迁移方案</summary>
 <small>包含评分、分类、拆分及所选规则副本。模板另选。同名保存会新增版本。</small>
 <select aria-label="打开目录方案" value="" onChange={e=>{const id=e.target.value;if(id)void wrap(async()=>{apply(await api('/catalog/profiles/'+id));notify('已打开所选方案')})}}>
 <option value="">打开已保存方案</option>{plans.map(p=><option key={p.id} value={p.id}>{p.name} V{p.version}</option>)}</select>
 <input aria-label="方案名称" value={name} onChange={e=>rename(e.target.value)} maxLength={60}/>
 <div className="runbar">
 <button onClick={()=>wrap(async()=>{const x=await api('/catalog/profiles',payload);list([x,...plans]);notify('已保存 '+x.name+' V'+x.version)})}>保存方案</button>
 <button onClick={()=>wrap(async()=>{const checked=await api('/catalog/validate',payload);const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(checked,null,2)],{type:'application/json'}));a.download='目录方案.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)})}>导出方案</button>
 <label className="filepicker">导入方案<input type="file" accept=".json" hidden onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(f)void wrap(async()=>{if(f.size>8*1024*1024)throw Error('方案超过 8 MB');apply(await api('/catalog/validate',JSON.parse(await f.text())));notify('已导入，请检查后保存')})}}/></label>
 </div></details>
 {msg&&<small>{msg}</small>}{error&&<p role="alert">{error}</p>}
 </div>
}

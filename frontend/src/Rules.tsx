import {useEffect,useState} from 'react'
import {style,type Picked} from './geometry'

type Key=string
type Names=Record<string,string>
type Location={relation?:string,region:number[],page:string|number,anchor:string|null}
type Rule={logic?:"all"|"any",max_len?:number,allowed?:string[],prefix?:string,data_type?:string,field:Key,mode:string,locate:Location,sample:Location,match:{type:string,enabled:boolean,value:number|string|boolean}[],merge:string,select:string,gap:number,max_lines:number,post:string[]}
type Source=Picked&{page:number,text:string,size:number,ratio:number,offset:number}
type Candidate={raw:string,value:string|string[]|number|null,sources:Source[],confidence:number}
type Result=Candidate&{field:Key,status:string,candidates:Candidate[],message:string,region:number[],page:string|number,body_size:number,rule_id:string}
export type Draft={rules:Rule[],origin:string,saved?:{id:string,name:string,version:number,snapshot:string}}
const labels:Record<string,string>={matched:'命中',review:'待核',missing:'未命中',conflict:'冲突',error:'错误',
  keyword:'含关键词',prefix:'开头为',suffix:'结尾为',not_regex:'排除正则',font_size_ratio:'字号 ≥ 正文倍数',centered:'居中偏差 ≤',bold:'加粗',regex:'格式正则',first:'阅读顺序优先',
  topmost:'最上方优先',largest_font:'最大字号优先',same_line:'合并同行',bbox_neighbor:'合并相邻行',none:'不合并',
  typed_value:'按字段类型转换',all:'全部页面',last:'末页',trim:'去首尾空白',remove_spaces:'去空格',normalize_docno:'统一文号括号',date_format:'转为年月日（YYYY-MM-DD）'}
const format=(xs:number[])=>xs.map(v=>v.toFixed(4)).join(' / ')
const pct=(n:number)=>Math.round(n*100)+'%'
function describe(r:Rule,fields:Names){
  const loc=r.locate
  const conditions=r.match.filter(c=>c.enabled).map(c=>typeof c.value==='string'?(c.type==='regex'?'匹配指定格式':c.type==='not_regex'?'排除指定格式':labels[c.type]+'「'+c.value+'」'):c.type==='bold'?'加粗':c.type==='centered'?'居中偏差 ≤ '+pct(Number(c.value)):'字号 ≥ 正文 '+c.value+' 倍')
  return [loc.page==="first"?"首页":labels[String(loc.page)]||'第 '+loc.page+' 页',r.mode==='fixed_region'?'固定框内':loc.anchor?fields[loc.anchor]+(loc.relation==='above'?'上方':'下方'):'搜索区域内',
    ...(r.prefix?['以「'+r.prefix+'」开头']:[]),...(r.mode==='feature'&&conditions.length?[(r.logic==='any'?'满足任一正向条件：':'')+conditions.join('，')]:[]),labels[r.merge],labels[r.select],...r.post.map(p=>labels[p])].join('，')+'。'
}
export async function generate(id:string){
  const res=await fetch('/api/v1/rulesets/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({document_id:id})})
  if(!res.ok)throw Error((await res.json()).detail)
  return (await res.json()).rules as Rule[]
}
export function useTrial(id:string,draft?:Draft){
  const [state,set]=useState<{rules:Rule[],results:Result[],error?:string}>()
  useEffect(()=>{
    if(!draft){set(undefined);return}
    const control=new AbortController()
    const timer=setTimeout(async()=>{
      try{
        const res=await fetch('/api/v1/rulesets/draft/dry-run',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({document_id:id,rules:draft.rules}),signal:control.signal})
        if(!res.ok)throw Error('规则无效，请检查正则、数值和区域范围。')
        const {results}=await res.json()
        if(!control.signal.aborted)set({rules:draft.rules,results})
      }catch(e){if(!control.signal.aborted)set({rules:draft.rules,results:[],error:String(e)})}
    },300)
    return ()=>{clearTimeout(timer);control.abort()}
  },[id,draft])
  return state?.rules===draft?.rules?state:undefined
}

export function Highlights({fields,page,count,results,inspect}:{fields:Names,page:number,count:number,results:Result[],inspect:(field:Key,i:number)=>void}){
  return <>{results.map(r=>{
    const expected=r.page==='last'?count:r.page==='first'?1:r.page
    if(!r.candidates.length)return (expected==='all'||expected===page)&&
      <div className="mark missing" key={r.field} style={style(r.region)}>
        <button onClick={()=>inspect(r.field,0)}>{fields[r.field]} · {labels[r.status]}</button></div>
    return r.candidates.map((c,i)=>c.sources.map((s,j)=>s.page===page&&
      <div key={r.field+i+'-'+j} className={'mark '+(i===0&&r.status==='matched'?'matched':'candidate')} style={style(s.bbox)}>
        {j===0&&<button onClick={()=>inspect(r.field,i)}>{fields[r.field]} · {i===0&&r.status==='matched'?'命中':'候选 '+(i+1)}</button>}
      </div>))
  })}</>
}

type PanelProps={fields:Names,draft:Draft,update:(d:Draft)=>void,trial:ReturnType<typeof useTrial>,
  jump:(s:Source)=>void,page:number,pick?:Picked,reset:()=>void,selected?:[Key,number]}
export function Rules({fields,draft,update,trial,jump,page,pick,reset,selected}:PanelProps){
  useEffect(()=>{
    if(selected){
      const el=document.getElementById(selected[0]+'-'+selected[1]) as HTMLDetailsElement|null
      if(el){el.open=true;el.scrollIntoView({block:'nearest'})}
    }
  },[selected])
  return <div className="rules">
    <small>规则来源 · {draft.origin}　切换 PDF 可验证</small>
    <div className="legend">绿 · 命中　 黄 · 候选　 红 · 未命中区域</div>
    {!trial?'正在试运行…':trial.error?<p>{trial.error}</p>:<strong>命中 {trial.results.filter(r=>r.status==='matched').length} / {trial.results.length}　待复核 {trial.results.filter(r=>r.status!=='matched').length}</strong>}
    {trial?.results.some(r=>r.status!=="matched")&&<div className="reviewList">复核清单 · {trial.results.filter(r=>r.status!=="matched").map(r=>fields[r.field]+"（"+labels[r.status]+"）").join("、")}</div>}
    {draft.rules.map(r=>{
      const result=trial?.results.find(s=>s.field===r.field)
      const edit=(patch:Partial<Rule>)=>update({...draft,rules:draft.rules.map(old=>old===r?{...r,...patch}:old)})
      const loc=(patch:Partial<Location>)=>edit({locate:{...r.locate,...patch}})
      return <div className="rule" key={r.field}>
        <b>{fields[r.field]}</b>　{result&&<span className={result.status}>{labels[result.status]}{result.status==="matched"?" · 匹配分 "+Math.round(result.confidence*100):""}</span>}
        {result&&(result.status==='matched'?<pre>{Array.isArray(result.value)?result.value.map((x,i)=>(i+1)+'．'+x).join('\n'):result.value}</pre>:<p>{result.message} · 留空待复核</p>)}
        <small>{describe(r,fields)}</small>
        {result?.candidates.map((c,i)=><details id={r.field+'-'+i} key={i}>
          <summary>{result.status==='matched'&&!i?'命中来源':'候选 '+(i+1)} · 第 {c.sources[0].page} 页 · 匹配分 {Math.round(c.confidence*100)}</summary>
          <small>{result.rule_id||'rule_'+r.field}　正文 {result.body_size} pt</small>
          {c.sources.map(s=><button className="source" key={s.span_ids[0]} onClick={()=>jump(s)}>{s.text}
            <small>第 {s.page} 页 · {s.size.toFixed(1)} pt · 正文 {s.ratio} 倍 · 居中偏差 {pct(s.offset)}</small>
            <small>bbox　{format(s.bbox)}　ID {s.span_ids.join(', ')}</small></button>)}
        </details>)}
        <details><summary>调整规则</summary>
          <select aria-label="匹配方式" value={r.mode} onChange={e=>edit({mode:e.target.value,locate:e.target.value==='fixed_region'?{...r.sample}:r.locate})}>
            <option value="feature">特征匹配</option><option value="fixed_region">固定样例区域</option></select>
          <select aria-label="查找页面" value={r.locate.page} onChange={e=>loc({page:Number(e.target.value)||e.target.value})}>
            <option value="first">首页</option><option value="last">末页</option><option value="all">全部页面</option>
            {[...new Set([page,r.sample.page,r.locate.page])].filter(n=>typeof n==='number').map(n=><option key={n} value={n}>第 {n} 页</option>)}
          </select>
          <small>搜索区域　{format(r.locate.region)}</small>
          <button disabled={!pick} onClick={()=>{if(pick){loc({region:pick.bbox,page});reset()}}}>用左侧框选更新区域</button>
          {r.post.includes('typed_value')&&<div>去除前缀　<input placeholder="冒号前文字" maxLength={40} value={r.prefix||''} onChange={e=>edit({prefix:e.target.value})}/></div>}
          {r.mode==='feature'&&<>
            <div>关联字段　<select aria-label="关联字段" value={r.locate.anchor||''} onChange={e=>loc({anchor:e.target.value||null})}>
              <option value="">不使用</option>
              {draft.rules.filter(other=>{
                let next:Rule|undefined=other
                for(let i=0;next&&i<=draft.rules.length;i++){
                  if(next.field===r.field)return false
                  const anchor:string|null=next.locate.anchor
                  next=draft.rules.find(x=>x.field===anchor)
                }
                return true
              }).map(x=><option key={x.field} value={x.field}>{fields[x.field]}</option>)}
            </select>
            {r.locate.anchor&&<select aria-label="相对位置" value={r.locate.relation||'below'} onChange={e=>loc({relation:e.target.value})}>
              <option value="above">上方</option><option value="below">下方</option></select>}</div>
            <select aria-label="条件关系" value={r.logic||'all'} onChange={e=>edit({logic:e.target.value as 'all'|'any'})}>
              <option value="all">满足全部正向条件</option><option value="any">满足任一正向条件</option>
            </select>
            <select aria-label="添加条件" value="" onChange={e=>{
              const type=e.target.value
              if(type)edit({match:[...r.match,{type,enabled:true,value:type==='bold'?true:type==='centered'?.08:type==='font_size_ratio'?1:''}]})
            }}>
              <option value="">＋ 添加条件</option>
              {['keyword','prefix','suffix','regex','not_regex','bold','font_size_ratio','centered'].filter(k=>!r.match.some(c=>c.type===k)).map(k=><option key={k} value={k}>{labels[k]}</option>)}
            </select>
            <small>逐行匹配后再合并。排除正则始终生效，取消勾选可停用。</small>
            {r.match.map(c=>{
              const change=(patch:Partial<typeof c>)=>edit({match:r.match.map(old=>old===c?{...c,...patch}:old)})
              return <div key={c.type}><label><input type="checkbox" checked={c.enabled} onChange={e=>change({enabled:e.target.checked})}/>{labels[c.type]}</label>
              {typeof c.value==='number'?<input aria-label={labels[c.type]} type="number" step=".01" min="0" value={c.value} onChange={e=>change({value:+e.target.value})}/>:
                typeof c.value==='string'?<textarea aria-label={labels[c.type]} placeholder={'填写'+labels[c.type]} maxLength={c.type.includes('regex')?512:128} value={c.value} onChange={e=>change({value:e.target.value})}/>:null}
              <button onClick={()=>edit({match:r.match.filter(x=>x!==c)})}>移除条件</button></div>
            })}
          </>}
          {(['merge','select'] as const).map(k=><select key={k} aria-label={k} value={r[k]} onChange={e=>edit({[k]:e.target.value})}>
            {(k==='merge'?['none','same_line','bbox_neighbor']:['first','topmost','largest_font']).map(v=><option key={v} value={v}>{labels[v]}</option>)}
          </select>)}
          <div>每项最大字数 <input aria-label="每项最大字数" type="number" min={1} max={10000} value={r.max_len??10000} onChange={e=>edit({max_len:+e.target.value})}/></div>
          <textarea aria-label="允许值" placeholder="允许值，每行一项，留空不限" defaultValue={r.allowed?.join('\n')} onChange={e=>edit({allowed:e.target.value.split('\n').map(x=>x.trim()).filter(Boolean)})}/>
          {r.merge==='bbox_neighbor'&&<div>最多合并 <input type="number" min="1" max="10" value={r.max_lines} onChange={e=>edit({max_lines:+e.target.value})}/> 行<br/>最大行距（页高比）<input type="number" min="0" max=".1" step=".005" value={r.gap} onChange={e=>edit({gap:+e.target.value})}/></div>}
        </details>
      </div>
    })}
  </div>
}

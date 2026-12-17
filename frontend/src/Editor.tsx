import {Rules,Highlights,generate,useTrial,type Draft} from './Rules'
import {useEffect,useState,useRef,type PointerEvent} from 'react'
import {Canvas,usePdf} from './Pdf'
import {clamp,hit,style,union,preview,type Picked,type Span} from './geometry'

type Key=string
type Def={key:string,name:string,type:string,description:string}
type Mark=Picked & {field:Key,page:number,text:string}
type Props={name:string,count:number,draft?:Draft,update:(draft?:Draft)=>void,id:string,page:number,rows:Span[],go:(n:number)=>void}
type Drag={x:number,y:number,kind:string,base:number[],target?:Span}


async function api(url:string,method='GET',body?:object){
  const res=await fetch(url,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  if(!res.ok)throw Error((await res.json()).detail)
  return res.json()
}
export function Editor({id,page,rows,go,name,count,draft,update}:Props){
  const [defs,setDefs]=useState<Def[]>([])
  const fields:Record<string,string>=Object.fromEntries(defs.map(d=>[d.key,d.name]))
  const keys=defs.map(d=>d.key)
  const [custom,create]=useState({name:"",type:"text",description:""})
  const trial=useTrial(id,draft)
  const [selectedResult,inspect]=useState<[Key,number]>()
  const [marking,toggle]=useState(!draft)
  useEffect(()=>{if(draft?.saved)toggle(false)},[draft?.saved])
  const [generating,working]=useState(false)
  async function infer(){
    if(draft&&!confirm("将用当前标记重新生成规则，未保存的草稿会被替换。继续吗？"))return
    working(true);report("")
    try{
      const rules=await generate(id)
      update({origin:name,rules});toggle(false);reset()
    }catch(e){report(String(e))}finally{working(false)}
  }
  const root='/api/v1/documents/'+id
  const [error,report]=useState('')
  const pdf=usePdf(root+'/file',report)
  const [marks,setMarks]=useState<Mark[]>([])
  const [saving,lock]=useState(false)
  const [zoom,scale]=useState(100)
  const [pick,set]=useState<Picked>()
  const [empty,warn]=useState(false)
  const [pending,box]=useState<number[]>()
  const [loaded,ready]=useState(false)
  const drag=useRef<Drag|undefined>(undefined)
  const paper=useRef<HTMLDivElement>(null)
  const [focus,locate]=useState<{page:number,bbox:number[]}>() 
  useEffect(()=>{
    if(focus && focus.page===page && pdf && paper.current){
      const el=paper.current
      const jump=()=>{
        const sheet=el.querySelector<HTMLCanvasElement>("canvas")
        if(!sheet?.dataset.ready)return
        el.scrollTop=focus.bbox[1]*sheet.clientHeight-el.clientHeight/3
        el.scrollLeft=(focus.bbox[0]+focus.bbox[2])*sheet.clientWidth/2-el.clientWidth/2
        locate(undefined)
      }
      const observer=new MutationObserver(jump)
      observer.observe(el,{subtree:true,attributes:true,attributeFilter:["data-ready"]})
      jump()
      return ()=>observer.disconnect()
    }
  },[focus,page,pdf])
  const selected=rows.filter(s=>pick?.span_ids.includes(s.id))
  function reset(){set(undefined);box(undefined);warn(false);drag.current=undefined}
  useEffect(()=>{
    let live=true
    Promise.all([api(root+'/annotations'),api('/api/v1/fields')]).then(([ms,ds])=>{if(live){setDefs(ds);setMarks(ms);ready(true)}}).catch(e=>report(e.message))
    return ()=>{live=false}
  },[id])
  useEffect(()=>{reset();paper.current?.scrollTo(0,0)},[page])
  async function save(field:Key,remove=false){
    lock(true);report('')
    try{
      const result=await api(root+'/annotations/'+field,remove?'DELETE':'PUT',remove?undefined:{...pick,page})
      setMarks(old=>[...old.filter(m=>m.field!==field),...(remove?[]:[result])])
      reset()
    }catch(e){report(String(e))}finally{lock(false)}
  }
  async function addField(){
    lock(true);report('')
    try{
      const d=await api('/api/v1/fields','POST',custom)
      setDefs(ds=>[...ds,d])
      create({name:'',type:'text',description:''})
    }catch(e){report(String(e))}finally{lock(false)}
  }
  function point(e:PointerEvent){
    const r=e.currentTarget.getBoundingClientRect()
    return [clamp((e.clientX-r.left)/r.width),clamp((e.clientY-r.top)/r.height)]
  }
  function down(e:PointerEvent){
    if((e.target as HTMLElement).closest("button"))return
    if(e.button!==0||!e.isPrimary||saving)return
    e.currentTarget.setPointerCapture(e.pointerId)
    const [x,y]=point(e)
    const el=e.target as HTMLElement
    drag.current={x,y,kind:el.dataset.handle||'draw',base:pick?.bbox||[],target:rows.find(s=>s.id===Number(el.dataset.span))}
    warn(false)
  }
  function rect(e:PointerEvent){
    const [x,y]=point(e)
    const {x:u,y:v,base:[a,b,c,d],kind}=drag.current!
    if(kind==='move'){
      const left=clamp(a+x-u,1-c+a),top=clamp(b+y-v,1-d+b)
      return [left,top,clamp(left+c-a),clamp(top+d-b)]
    }
    const l=kind==='draw'?u:kind.includes('w')?c:a
    const t=kind==='draw'?v:kind.includes('n')?d:b
    return [Math.min(l,x),Math.min(t,y),Math.max(l,x),Math.max(t,y)]
  }
  function up(e:PointerEvent){
    if(!drag.current||!e.isPrimary)return
    const {x,y,kind,target}=drag.current
    const [u,v]=point(e), r=e.currentTarget.getBoundingClientRect()
    const bbox=rect(e)
    drag.current=undefined;box(undefined)
    const click=kind==='draw'&&Math.hypot((u-x)*r.width,(v-y)*r.height)<4
    const hits=click?(target?[target]:[]):rows.filter(s=>hit(bbox,s.bbox))
    const toggle=e.ctrlKey||e.metaKey
    const chosen=toggle?rows.filter(s=>hits.includes(s)!==selected.includes(s)):hits
    if(!chosen.length){set(undefined);warn(!toggle);return}
    if(!click&&!toggle&&(bbox[0]>=bbox[2]||bbox[1]>=bbox[3])){reset();return}
    set({bbox:click||toggle?union(chosen):bbox,span_ids:chosen.map(s=>s.id)})
  }
  const visible=pending||pick?.bbox
  return <aside>
    <div className="viewer">
      <nav><button disabled={zoom<=50} onClick={()=>scale(zoom-25)}>−</button>
      <b>{zoom}%</b><button disabled={zoom>=250} onClick={()=>scale(zoom+25)}>＋</button>
      <button onClick={()=>scale(100)}>适宽</button><small>单击或拖动框选 · Ctrl 增减文字块</small></nav>
      <div className="paper" ref={paper}>
      {!pdf?(error||'载入页面中…'):<div className="sheet" key={page} style={{width:zoom+'%'}}
        onPointerDown={down} onPointerMove={e=>{if(drag.current&&e.isPrimary)box(rect(e))}}
        onPointerUp={up} onPointerCancel={reset}>
        <Canvas pdf={pdf} page={page}/>
        {rows.map(s=><i key={s.id} data-span={s.id} className={selected.includes(s)?'hot chosen':'hot'}
          title={s.text+' · '+s.size+' pt · '+s.font+(s.ocr_score==null?'':' · 识别分 '+(s.ocr_score*100).toFixed(1)+'%')} style={style(s.bbox)}/>)}
        {!marking&&trial&&<Highlights fields={fields} results={trial.results} page={page} count={count} inspect={(f,i)=>inspect([f,i])}/>}
        {marking&&marks.filter(m=>m.page===page).map(m=><div key={m.field} className="marked" style={style(m.bbox)}>
          <em>{fields[m.field]}</em></div>)}
        {visible&&<div className="outline" style={style(visible)}>
          {['nw','ne','sw','se','move'].map(k=><i key={k} className={k} data-handle={k}>{k==='move'?'移动':''}</i>)}
        </div>}
      </div>}
      </div>
    </div>
    <div className="spans">
      {error&&<p>{error}</p>}
      <div className="actions">
        {marking?<><button disabled={saving||generating||!marks.length} onClick={infer}>{draft?"重新生成并替换草稿":"生成规则并试运行"}</button>
        {draft&&<button onClick={()=>{reset();toggle(false)}}>返回试运行</button>}</>:
        <button onClick={()=>{reset();toggle(true)}}>返回标记</button>}
      </div>
      {!marking&&draft?<Rules fields={fields} draft={draft} update={update} trial={trial} jump={s=>{go(s.page);locate(s)}} selected={selectedResult} page={page} pick={pick} reset={reset}/>:<>
      <strong>标记选区</strong>
      {selected.length?<><pre>{preview(selected)}</pre>
        <div className="actions">{keys.map(k=><button key={k} disabled={!loaded||saving}
          onClick={()=>save(k)}>{marks.some(m=>m.field===k)?'替换':''}{fields[k]}</button>)}
          <button onClick={reset}>取消</button></div>
        <small>拖动四角调整范围，用「移动」拖动整个选区。</small>
      </>:<div className="tip">{empty?'框内没有文字，请重新选择。':rows.length?'在左侧选中文字，再指定字段类型。':'本页没有可用文字层。'}</div>}
      <details className="custom"><summary>＋ 自定义字段</summary>
        <input aria-label="字段名称" placeholder="例如：联系人" maxLength={40} value={custom.name} onChange={e=>create({...custom,name:e.target.value})}/>
        <select aria-label="字段类型" value={custom.type} onChange={e=>create({...custom,type:e.target.value})}>
          <option value="text">文本</option><option value="number">数字</option><option value="date">日期</option><option value="list">列表</option>
        </select>
        <input placeholder="说明（选填）" value={custom.description} maxLength={200} onChange={e=>create({...custom,description:e.target.value})}/>
        <button disabled={saving||!custom.name.trim()} onClick={addField}>新增字段</button>
      </details>
      <strong>已标记　{marks.length} / {keys.length}</strong>
      {keys.map(k=>{
        const m=marks.find(m=>m.field===k)
        return <div className="field" title={defs.find(d=>d.key===k)?.description} key={k}>{fields[k]}
          {m?<><button disabled={saving} onClick={()=>{reset();go(m.page);locate(m)}}>第 {m.page} 页</button>
          <button disabled={saving} onClick={()=>save(k,true)}>移除</button><pre>{m.text}</pre>
          <small>bbox　{m.bbox.map(v=>v.toFixed(4)).join('　')}</small></>:<small>待标记</small>}</div>
      })}
      <details open={selected.length>0}><summary>文字块属性 · {selected.length||rows.length}</summary>
      {(selected.length?selected:rows).map(s=><div className="row" key={s.id}>{s.text}
        <small>{s.font}　{s.size.toFixed(1)} pt　flags {s.flags}</small>
        <small>bbox　{s.bbox.map(x=>x.toFixed(4)).join('　')}</small></div>)}</details></>}
    </div>
  </aside>
}

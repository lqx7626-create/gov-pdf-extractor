import {useEffect,useState} from 'react'
import type {Draft} from './Rules'

type Entry={id:string,name:string,version:number,created_at:string}
type Saved=Entry&Pick<Draft,'rules'>
type Props={draft?:Draft,load:(d:Draft)=>void}
const base='/api/v1/rulesets'
const key=(e:Entry)=>e.id+'?version='+e.version
async function request(path='',method='GET',payload?:unknown){
  const res=await fetch(base+path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
  const data=await res.json()
  if(!res.ok)throw Error(data.detail)
  return data
}
export function Library({draft,load}:Props){
  const [items,list]=useState<Entry[]>([])
  const [busy,wait]=useState(false)
  const [message,report]=useState('')
  const [name,rename]=useState('')
  const current=draft?.saved
  const dirty=draft&&(!current||current.snapshot!==JSON.stringify(draft.rules)||name.trim()!==current.name)
  const historic=current&&items.some(e=>e.id===current.id&&e.version>current.version)
  useEffect(()=>{const refresh=()=>{request().then(list).catch(e=>report(String(e)))};refresh();window.addEventListener('librarychange',refresh);return ()=>window.removeEventListener('librarychange',refresh)},[])
  useEffect(()=>{rename(current?.name||'');report('')},[draft?.origin,current])
  useEffect(()=>{
    if(!dirty)return
    const protect=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=true}
    window.addEventListener('beforeunload',protect)
    return ()=>window.removeEventListener('beforeunload',protect)
  },[dirty])
  async function perform(fn:()=>Promise<Saved>,insert=false){
    if(busy)return
    if(!insert&&dirty&&!confirm('打开其他版本将放弃当前未保存的修改。继续吗？'))return
    report('');wait(true)
    try{
      const {id,name,rules,version,created_at}=await fn()
      const meta={id,name,version,created_at}
      if(insert)list(prev=>[meta,...prev])
      load({origin:name+' · V'+version,rules,saved:{...meta,snapshot:JSON.stringify(rules)}})
    }catch(e){report(String(e))}finally{wait(false)}
  }
  function save(copy:boolean){
    if(!draft)return
    if(!name.trim()){report('请填写规则名称');return}
    const data={name:name.trim(),rules:draft.rules}
    void perform(()=>current&&!copy?
      request('/'+current.id,'PUT',{...data,base_version:current.version}):
      request('','POST',data),true)
  }
  return <div className="library">
    <b>规则库</b>
    <select aria-label="打开规则版本" disabled={busy} value="" onChange={e=>{
      const path=e.target.value
      if(path)void perform(()=>request('/'+path))
    }}>
      <option value="">打开已保存版本（{items.length}）</option>
      {items.map(e=><option value={key(e)} key={key(e)}>{e.name} · V{e.version} · {e.id.slice(0,5)}</option>)}
    </select>
    <label>导入 JSON<input type="file" accept=".json" hidden disabled={busy} onChange={e=>{
      const file=e.target.files?.[0];e.target.value=''
      if(!file||dirty&&!confirm('导入后将切换到新规则，放弃当前未保存的修改。继续吗？'))return
      void perform(async()=>{
        if(file.size>262144)throw Error('JSON 文件不能超过 256 KB')
        const data=JSON.parse((await file.text()).replace(/^\uFEFF/,''))
        return request('/import','POST',data)
      },true)
    }}/></label>
    {draft&&<>
      <input aria-label="规则名称" maxLength={80} placeholder="输入规则名称" value={name} onChange={e=>rename(e.target.value)}/>
      <button disabled={busy||!!historic||!dirty} onClick={()=>save(false)}>{current?'保存新版本':'保存规则'}</button>
      {current&&<button disabled={busy} onClick={()=>save(true)}>另存为</button>}
      {current&&!dirty&&<a href={base+'/'+current.id+'/export?version='+current.version} download>导出 JSON</a>}
      <small>{historic?'历史版本 · 修改后请另存':dirty?'未保存 · 保存后可导出':'已保存 V'+current?.version}</small>
    </>}
    {message&&<span role="alert">{message}</span>}
  </div>
}

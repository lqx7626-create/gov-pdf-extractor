import {useEffect,useRef,useState} from 'react'
import {renderAsync} from 'docx-preview'

export type Target={target:string,label:string,hint:string,locations:string[]}
type Props={file:ArrayBuffer,targets:Target[],mapped:Map<string,string>,place:(id:string,k?:string)=>void,chosen:string}

export function WordPreview({file,targets,mapped,place,chosen}:Props){
  const host=useRef<HTMLDivElement>(null)
  const [status,report]=useState('')
  const [stamp,refresh]=useState(0)
  useEffect(()=>{
    let active=true
    const el=host.current!
    const root=el.shadowRoot||el.attachShadow({mode:'open'})
    const paper=document.createElement('div')
    root.replaceChildren()
    report('正在渲染 Word…')
    renderAsync(file.slice(0),paper,undefined,{renderAltChunks:false,renderHeaders:false,renderFooters:false,
        renderFootnotes:false,renderEndnotes:false,useBase64URL:true,ignoreHeight:true,ignoreWidth:true})
      .then(()=>{
        if(!active)return
        paper.querySelectorAll('a').forEach(a=>a.removeAttribute('href'))
        const walker=document.createTreeWalker(paper,NodeFilter.SHOW_TEXT)
        const nodes:Text[]=[]
        while(walker.nextNode())if(walker.currentNode.textContent?.includes('[[GOVFIELD_'))nodes.push(walker.currentNode as Text)
        for(const node of nodes){
          const parts=node.data.split(/(\[\[GOVFIELD_\d+\]\])/)
          const content=parts.map(text=>{
            const i=text.match(/^\[\[GOVFIELD_(\d+)\]\]$/)
            if(!i||!targets[+i[1]])return document.createTextNode(text)
            const x=targets[+i[1]]
            const b=document.createElement('button')
            b.type='button';b.dataset.target=x.target;b.title=x.label
            return b
          })
          node.replaceWith(...content)
        }
        const css=document.createElement('style')
        css.textContent='.docx-wrapper{padding:12px!important;background:#e7eef3!important}.docx-wrapper>section.docx{padding:28px!important;box-sizing:border-box;width:100%;overflow:auto;margin:0!important} button{font:12px Microsoft YaHei;border:1px dashed #4b8dc5;background:#eef7ff;color:#125991;padding:3px 7px;cursor:pointer;border-radius:4px} button.bound{color:#006351;background:#def6ec;border:1px solid #58b798} button:hover{outline:2px solid #1673c5}'
        root.replaceChildren(paper,css)
        report('');refresh(x=>x+1)
      }).catch(()=>{if(active)report('预览失败，可从下方目标列表映射。')})
    return ()=>{active=false}
  },[file,targets])
  useEffect(()=>{
    host.current?.shadowRoot?.querySelectorAll<HTMLButtonElement>('button[data-target]').forEach(b=>{
      const id=b.dataset.target!
      b.textContent=mapped.get(id)||b.title
      b.className=mapped.has(id)?'bound':''
      b.onclick=()=>place(id,chosen)
      b.ondragover=e=>e.preventDefault()
      b.ondrop=e=>{e.preventDefault();place(id,e.dataTransfer?.getData('text/plain'))}
    })
  },[stamp,mapped,place,chosen])
  return <>
    <small>把字段拖到蓝色位置，或先选字段再点击目标。绿色表示已映射。预览只显示正文。</small>
    {status&&<small>{status}</small>}
    <div ref={host} className="wordPaper"/>
    <details open={!targets.length}><summary>目标列表 · {targets.length} 个</summary>
      {!targets.length&&<p>未发现空白单元格、同段书签或双花括号占位符。</p>}
      {targets.map(t=><button key={t.target} onClick={()=>place(t.target,chosen)}
        onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();place(t.target,e.dataTransfer.getData('text/plain'))}}>
        {t.label} · {mapped.get(t.target)||t.hint||'未映射'}{t.locations.length>1?' × '+t.locations.length:''}</button>)}
    </details>
  </>
}

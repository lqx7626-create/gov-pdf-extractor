/// <reference types="vite/client" />
import {useRef,useEffect,useState} from 'react'
import type {PDFDocumentProxy} from 'pdfjs-dist'
import worker from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'

type Preview={url:string,doc?:PDFDocumentProxy}

export function usePdf(url:string, _report:(s:string)=>void){
  const [pdf,set]=useState<Preview>()
  useEffect(()=>{
    let alive=true
    let task:ReturnType<typeof import('pdfjs-dist').getDocument>|undefined
    async function load(){
      try{
        const lib=await import('pdfjs-dist/legacy/build/pdf.mjs')
        if(!alive)return
        lib.GlobalWorkerOptions.workerSrc=worker
        task=lib.getDocument({url,cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,
          standardFontDataUrl:'/pdfjs/standard_fonts/',wasmUrl:'/pdfjs/wasm/',
          iccUrl:'/pdfjs/iccs/',isEvalSupported:false})
        const doc=await task.promise
        if(alive)set({url,doc})
      }catch{
        if(alive)set({url})
      }
    }
    void load()
    return ()=>{alive=false;void task?.destroy().catch(()=>undefined)}
  },[url])
  return pdf?.url===url?pdf:undefined
}

export function Canvas({pdf,page}:{pdf:Preview,page:number}){
  const canvas=useRef<HTMLCanvasElement>(null)
  const [failed,fail]=useState(false)
  useEffect(()=>{
    let alive=true, cancel=()=>{}
    async function draw(){
      const el=canvas.current!
      try{
        if(!pdf.doc)throw Error()
        const p=await pdf.doc.getPage(page)
        if(!alive)return
        const original=p.getViewport({scale:1})
        const viewport=p.getViewport({scale:2800/Math.max(original.width,original.height)})
        el.width=viewport.width
        el.height=viewport.height
        const task=p.render({canvas:el,viewport})
        cancel=()=>task.cancel()
        await task.promise
        if(alive)el.dataset.ready='true'
      }catch{
        if(!alive)return
        const image=new Image()
        image.onload=()=>{
          if(!alive)return
          el.width=image.naturalWidth
          el.height=image.naturalHeight
          const ctx=el.getContext('2d')
          if(!ctx){fail(true);return}
          ctx.drawImage(image,0,0)
          el.dataset.preview='local'
          el.dataset.ready='true'
        }
        image.onerror=()=>{if(alive)fail(true)}
        image.src=pdf.url.replace(/\/file$/, '/pages/'+page+'/image')
        cancel=()=>{image.onload=null;image.onerror=null}
      }
    }
    void draw()
    return ()=>{alive=false;cancel()}
  },[pdf,page])
  return failed?<p role="alert">页面预览失败，请确认本机服务仍在运行，并用新版 Edge 或 Chrome 重新打开。</p>:<canvas ref={canvas}/>
}

/// <reference types="vite/client" />
import {useRef,useEffect,useState} from 'react'
import {getDocument,GlobalWorkerOptions,type PDFDocumentProxy} from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
GlobalWorkerOptions.workerSrc=worker

export function usePdf(url:string, report:(s:string)=>void){
  const [pdf,set]=useState<PDFDocumentProxy>()
  useEffect(()=>{
    let alive=true
    const task=getDocument({url,cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,
      standardFontDataUrl:'/pdfjs/standard_fonts/',wasmUrl:'/pdfjs/wasm/',
      iccUrl:'/pdfjs/iccs/',isEvalSupported:false})
    task.promise.then(d=>{if(alive)set(d)}).catch(()=>{if(alive)report('无法载入 PDF')})
    return ()=>{alive=false;void task.promise.catch(()=>undefined).then(()=>task.destroy()).catch(()=>undefined)}
  },[url])
  return pdf
}

export function Canvas({pdf,page}:{pdf:PDFDocumentProxy,page:number}){
  const canvas=useRef<HTMLCanvasElement>(null)
  const [failed,fail]=useState(false)
  useEffect(()=>{
    let alive=true, cancel=()=>{}
    pdf.getPage(page).then(async p=>{
      if(!alive)return
      const original=p.getViewport({scale:1})
      const viewport=p.getViewport({scale:2800/Math.max(original.width,original.height)})
      const el=canvas.current!
      el.width=viewport.width
      el.height=viewport.height
      const task=p.render({canvas:el,viewport})
      cancel=()=>task.cancel()
      await task.promise
      if(alive)el.dataset.ready='true'
    }).catch(()=>{if(alive)fail(true)})
    return ()=>{alive=false;cancel()}
  },[pdf,page])
  return failed?<p>页面渲染失败</p>:<canvas ref={canvas}/>
}

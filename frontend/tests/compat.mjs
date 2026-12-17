// Run from frontend with a local Python environment and Chrome installed.
import { chromium } from 'playwright-core'
import { spawn } from 'node:child_process'
import { readdirSync,readFileSync,writeFileSync } from 'node:fs'
import assert from 'node:assert/strict'
const server=spawn(process.env.PYTHON||'../.venv/Scripts/python.exe',['-c',
  "from tempfile import TemporaryDirectory;from pathlib import Path;import uvicorn;from app.main import create_app;t=TemporaryDirectory();uvicorn.run(create_app(Path(t.name)),port=19766,log_level='warning')"],
  {cwd:'../backend',stdio:'inherit'})
let browser
try {
 const url='http://127.0.0.1:19766'
 for(let i=0;i<50;i++){
   if(server.exitCode!==null) throw Error('server unavailable')
   if(await fetch(url+'/api/v1/health').catch(()=>null))break
   await new Promise(r=>setTimeout(r,200))
 }
 browser=await chromium.launch({channel:'chrome'})
 const p=await browser.newPage({viewport:{width:1400,height:1000}})
 p.setDefaultTimeout(5000)
 p.on('pageerror',e=>console.error(e))
 p.on('console',m=>{if(m.type()==='error')console.error(m.text())})

 const errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 await p.addInitScript(()=>{delete Promise.withResolvers})
 const dir='../examples/pdf/'
 const name=readdirSync(dir).find(s=>s.startsWith('01_'))
 const resp=await p.request.post(url+'/api/v1/documents',{multipart:{file:{name,mimeType:'application/pdf',buffer:readFileSync(dir+name)}}})
 const doc=await resp.json()
 assert.ok(doc.id)
 await p.request.post(url+'/api/v1/documents/'+doc.id+'/spans')
 await p.goto(url)
 await p.waitForSelector('canvas[data-ready]',{timeout:3500}).catch(()=>{})
 console.log({header:await p.locator('header').count(),errors,canvas:await p.locator('canvas[data-ready]').count()})
 assert.equal(await p.locator('canvas[data-ready]').count(),1)
 assert.ok(await p.locator('i.hot').count())
 assert.equal(await p.locator('canvas').getAttribute('data-preview'),null)
 await p.route('**/assets/pdf-*.js',r=>r.abort())
 await p.reload()
 await p.waitForSelector('canvas[data-ready][data-preview="local"]')
 await p.locator('i.hot').first().click()
 assert.equal(await p.locator('i.chosen').count(),1)
 assert.deepEqual(errors,[])
 console.log('Compatibility + local fallback PASS')
}finally{await browser?.close();server.kill()}

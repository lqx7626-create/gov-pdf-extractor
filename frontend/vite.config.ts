import { cpSync, mkdirSync } from 'node:fs'
mkdirSync('public/pdfjs',{recursive:true})
for (const file of ['cmaps','standard_fonts','wasm','iccs','LICENSE']) {
  cpSync('node_modules/pdfjs-dist/'+file,'public/pdfjs/'+file,{recursive:true})
}
export default {build:{target:'esnext'},server:{proxy:{'/guide':'http://127.0.0.1:18765','/api':'http://127.0.0.1:18765'}}}

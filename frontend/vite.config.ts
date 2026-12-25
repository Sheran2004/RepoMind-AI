import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { copyFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

export default defineConfig({
  devtools: {apply:'serve'},
  worker: {format:'es'},
  plugins: [react(),{
    name:'repomind-browser-onnx-runtime',apply:'build',
    writeBundle(){
      if(process.env.VITE_REPOMIND_CLOUD!=='1')return
      const out=resolve('dist/assets/repomind-ort');mkdirSync(out,{recursive:true})
      for(const name of ['ort-wasm-simd-threaded.asyncify.mjs','ort-wasm-simd-threaded.asyncify.wasm'])copyFileSync(resolve('node_modules/onnxruntime-web/dist',name),resolve(out,name))
    }
  }],
})

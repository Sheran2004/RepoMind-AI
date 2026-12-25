import {env,pipeline} from '@huggingface/transformers'

// Only public model artifacts are downloaded; source text stays inside this worker.
// Pin the model revision so a new Hub revision cannot silently invalidate cosine similarity.
const model='Xenova/all-MiniLM-L6-v2'
const revision='751bff37182d3f1213fa05d7196b954e230abad9'
env.allowLocalModels=false
env.allowRemoteModels=true
env.useBrowserCache=true
env.useWasmCache=false
if(env.backends.onnx.wasm){
 const wasm=env.backends.onnx.wasm
 wasm.numThreads=1
 wasm.proxy=false
 const base=self.location.origin+'/assets/repomind-ort/ort-wasm-simd-threaded.asyncify'
 wasm.wasmPaths={mjs:base+'.mjs',wasm:base+'.wasm'}
}
const load=()=>pipeline('feature-extraction',model,{revision,device:'wasm',dtype:'q8'})
let extractor:Awaited<ReturnType<typeof load>>|null=null
self.onmessage=async (e:MessageEvent<{id:number;texts:string[]}>)=>{
 const {id,texts}=e.data
 try{
  if(texts.length<1||texts.length>8||texts.some(t=>typeof t!=='string'||t.length>2000))throw new Error('Invalid batch')
  extractor??=await load()
  const output=await extractor(texts,{pooling:'mean',normalize:true})
  if(output.dims.length!==2||output.dims[0]!==texts.length||output.dims[1]!==384)throw new Error('Unexpected embedding dimensions')
  const vector=Float32Array.from(output.data as ArrayLike<number>)
  if(vector.some(n=>!Number.isFinite(n)))throw new Error('Invalid embeddings')
  self.postMessage({id,vector})
 }catch{self.postMessage({id,error:'Browser model unavailable. Check connection, browser memory and WebAssembly support; lexical search still works.'})}
}

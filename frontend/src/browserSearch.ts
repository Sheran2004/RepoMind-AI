import axios from 'axios'
export type Hit={rank:number;chunk_no:number;file_id:number;path:string;language:string;start_line:number;end_line:number;symbols:string[];excerpt:string;truncated:boolean;score:number;bm25:number|null;cosine:number|null;matched_terms:string[];citation:string}
export type SearchResponse={repository_id:number;scanned_at:string;built_at:string;method:string;mode:'lexical'|'semantic'|'hybrid';query:string;score_type:string;filtered_chunks:number;ranked_chunks:number;elapsed_ms:number;results:Hit[]}
type Chunk=Omit<Hit,'rank'|'score'|'bm25'|'cosine'|'matched_terms'|'citation'>&{terms:Record<string,number>;term_count:number}
export type BrowserIndex={repository_id:number;scanned_at:string;built_at:string;chunks:Chunk[];vectors:Float32Array[]}
export function createEmbedder(){
 const worker=new Worker(new URL('./browserEmbedding.worker.ts',import.meta.url),{type:'module'})
 let sequence=0, pending:{reject:(e:Error)=>void;timer:number}|null=null,closed=false
 return {embed(texts:string[]):Promise<Float32Array[]>{return new Promise((resolve,reject)=>{
  if(closed||pending){reject(new Error('Browser model closed or busy. Rebuild the browser index.'));return}
  const id=++sequence
  function fail(e:Error){if(pending)window.clearTimeout(pending.timer);pending=null;closed=true;worker.terminate();reject(e)}
  pending={reject,timer:window.setTimeout(()=>fail(new Error('Browser model timed out. Try lexical search.')),180000)}
  worker.onmessage=({data})=>{
   if(data.id!==id||closed)return
   if(data.error){fail(new Error(data.error));return}
   const flat=data.vector as Float32Array
   if(!(flat instanceof Float32Array)||flat.length!==texts.length*384){fail(new Error('Invalid model result.'));return}
   if(pending)window.clearTimeout(pending.timer);pending=null
   resolve(texts.map((_,i)=>flat.slice(i*384,(i+1)*384)))
  }
  worker.onerror=()=>fail(new Error('Browser model failed to start. Use lexical search.'))
  worker.postMessage({id,texts})
 })},close(){closed=true;if(pending){window.clearTimeout(pending.timer);pending.reject(new Error('Browser model closed.'));pending=null}worker.terminate()}}
}
export type Embedder=ReturnType<typeof createEmbedder>
export async function buildBrowserIndex(api:string,repoId:number,embedder:Embedder,progress:(s:string)=>void):Promise<BrowserIndex>{
 const {data}=await axios.get<Omit<BrowserIndex,'vectors'>>(api+'/api/repositories/'+repoId+'/browser-chunks',{timeout:30000})
 if(!data.chunks.length||data.chunks.length>256)throw new Error('Browser index requires 1 to 256 chunks.')
 const vectors:Float32Array[]=[]
 for(let i=0;i<data.chunks.length;i+=8){
  progress(i===0?'Downloading/loading MiniLM and building browser vectors…':`Embedding ${i} of ${data.chunks.length} chunks…`)
  vectors.push(...await embedder.embed(data.chunks.slice(i,i+8).map(c=>('File: '+c.path.slice(0,300)+'\nSymbols: '+c.symbols.join(', ').slice(0,180)+'\n'+c.excerpt).slice(0,2000))))
 }
 await assertCurrent(api,data)
 return {...data,vectors}
}
async function assertCurrent(api:string,index:Pick<BrowserIndex,'repository_id'|'scanned_at'|'built_at'>){
 const {data}=await axios.get(api+'/api/repositories/'+index.repository_id+'/search-index',{timeout:15000})
 if(!data.ready||data.scanned_at!==index.scanned_at||data.built_at!==index.built_at)throw new Error('Repository or index changed. Rebuild the browser index.')
}
function cosine(a:Float32Array,b:Float32Array){let dot=0,n1=0,n2=0;for(let i=0;i<a.length;i++){dot+=a[i]*b[i];n1+=a[i]*a[i];n2+=b[i]*b[i]}return n1&&n2?Math.max(-1,Math.min(1,dot/Math.sqrt(n1*n2))):0}
export async function browserSearch(api:string,index:BrowserIndex,embedder:Embedder,query:string,mode:'semantic'|'hybrid',limit:number,language:string,path:string):Promise<SearchResponse>{
 const start=performance.now();await assertCurrent(api,index)
 const [q]=await embedder.embed([query])
 const dense=index.chunks.map((c,i)=>({c,cosine:cosine(q,index.vectors[i])})).filter(({c})=>(!language||c.language===language)&&(!path||c.path.toLowerCase().includes(path.toLowerCase()))).sort((a,b)=>b.cosine-a.cosine||a.c.chunk_no-b.c.chunk_no)
 const lexical=new Map<number,{rank:number;hit:Hit}>()
 if(mode==='hybrid'){
  const {data}=await axios.post<SearchResponse>(api+'/api/repositories/'+index.repository_id+'/search',{query,mode:'lexical',limit:30,language:language||null,path_prefix:path||null},{timeout:30000})
  if(data.scanned_at!==index.scanned_at||data.built_at!==index.built_at)throw new Error('Lexical index changed. Rebuild browser index.')
  data.results.forEach((hit,i)=>lexical.set(hit.chunk_no,{rank:i+1,hit}))
 }
 const results=dense.map(({c,cosine:sim},i)=>{
  const lex=lexical.get(c.chunk_no)
  const score=mode==='semantic'?sim:1/(60+i+1)+(lex?1/(60+lex.rank):0)
  const {chunk_no,file_id,path,language,start_line,end_line,symbols,excerpt,truncated}=c
  return {rank:0,chunk_no,file_id,path,language,start_line,end_line,symbols,excerpt,truncated,score,bm25:lex?.hit.bm25??null,cosine:sim,matched_terms:lex?.hit.matched_terms??[],citation:`${path}:${start_line}-${end_line}`}
 }).sort((a,b)=>b.score-a.score||a.chunk_no-b.chunk_no)
 await assertCurrent(api,index)
 return {repository_id:index.repository_id,scanned_at:index.scanned_at,built_at:index.built_at,method:'browser-minilm-q8-v1'+(mode==='hybrid'?'-rrf-bm25-top30':''),mode,query,score_type:mode==='semantic'?'cosine':'rrf',filtered_chunks:dense.length,ranked_chunks:results.length,elapsed_ms:Math.round(performance.now()-start),results:results.slice(0,limit).map((r,i)=>({...r,rank:i+1}))}
}

import { useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { AlertTriangle, ArrowRight, BrainCircuit, Code2, Database, Download, FileCode2, RefreshCw, Search, ShieldCheck } from 'lucide-react'
import './debt.css'
import './code-search.css'
import {CLOUD} from './cloudMode'
import {buildBrowserIndex,browserSearch,createEmbedder,type BrowserIndex,type Embedder} from './browserSearch'

type RepoOption={id:number;name:string;indexed:boolean;scanned_at?:string}
type Mode='lexical'|'semantic'|'hybrid'
type IndexStatus={ready:false;repository_id:number;repository_name:string;scanned_at:string;method:string}|{ready:true;repository_id:number;repository_name:string;scanned_at:string;method:string;built_at:string;chunk_count:number;files_covered:number;indexed_files:number;truncated_chunks:number;cap_reached:boolean;languages:Record<string,number>;semantic_ready:boolean;embedding_model:string|null;embedding_dimension:number|null;max_chunk_lines:number;overlap_lines:number;max_chunk_chars:number;index_warnings:string[];skipped:Record<string,number>}
type EmbeddingStatus={available:boolean;model:string;message:string}
type Hit={rank:number;chunk_no:number;file_id:number;path:string;language:string;start_line:number;end_line:number;symbols:string[];excerpt:string;truncated:boolean;score:number;bm25:number|null;cosine:number|null;matched_terms:string[];citation:string}
type SearchResponse={repository_id:number;scanned_at:string;built_at:string;method:string;mode:Mode;query:string;score_type:string;filtered_chunks:number;ranked_chunks:number;elapsed_ms:number;results:Hit[]}
function errorText(error:unknown,fallback:string){
  const detail=axios.isAxiosError(error)?error.response?.data?.detail:undefined
  return typeof detail==='string'?detail:fallback
}
const modeLabels:Record<Mode,string>={lexical:'Lexical · BM25',semantic:'Semantic · cosine',hybrid:'Hybrid · rank fusion'}
function exportResults(report:SearchResponse,repositoryName:string){
  const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}))
  const link=document.createElement('a');link.href=url;link.download=(repositoryName.replace(/[^\w.-]+/g,'_')||'repository')+'-search.json'
  document.body.appendChild(link);link.click();link.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function ResultCard({hit,scoreType}:{hit:Hit;scoreType:string}){
  return <article className="cs-result"><div className="cs-result-head"><div className="cs-result-id"><span className="cs-rank">{hit.rank}</span><div><strong>{hit.path}</strong><p>{hit.language} · Lines {hit.start_line}–{hit.end_line}</p></div></div><div className="cs-score"><span>{scoreType.toUpperCase()}</span><strong>{hit.score.toFixed(4)}</strong></div></div>
    {hit.symbols.length>0&&<div className="cs-tags">{hit.symbols.map(s=><span key={s}><Code2 size={13}/>{s}</span>)}</div>}
    <div className="cs-code">{hit.excerpt.split('\n').map((line,i)=><div key={i}><span>{hit.start_line+i}</span><code>{line||' '}</code></div>)}</div>
    <div className="cs-result-footer"><span>{hit.citation}{hit.truncated?' · Long line excerpt shortened':''}</span><div>{hit.bm25!==null&&scoreType!=='bm25'&&<small>BM25 {hit.bm25.toFixed(3)}</small>}{hit.cosine!==null&&scoreType!=='cosine'&&<small>Cosine {hit.cosine.toFixed(3)}</small>}</div></div>
    {hit.matched_terms.length>0&&<div className="cs-matches">Lexical matches: {hit.matched_terms.join(', ')}</div>}
  </article>
}
function SearchWorkspace({api,repo}:{api:string;repo:RepoOption}){
  const [index,setIndex]=useState<IndexStatus|null>(null)
  const [indexError,setIndexError]=useState('')
  const [busy,setBusy]=useState<'lexical'|'embeddings'|'search'|''>('')
  const [model,setModel]=useState<EmbeddingStatus|null>(null)
  const [checking,setChecking]=useState(false)
  const [query,setQuery]=useState('')
  const [mode,setMode]=useState<Mode>('lexical')
  const [language,setLanguage]=useState('')
  const [path,setPath]=useState('')
  const [limit,setLimit]=useState(10)
  const [results,setResults]=useState<SearchResponse|null>(null)
  const [notice,setNotice]=useState('')
  const mounted=useRef(true)
  const [browserIndex,setBrowserIndex]=useState<BrowserIndex|null>(null)
  const browserEmbedder=useRef<Embedder|null>(null)
  const [browserProgress,setBrowserProgress]=useState('')
  useEffect(()=>{
    mounted.current=true
    const controller=new AbortController()
    axios.get<IndexStatus>(api+'/api/repositories/'+repo.id+'/search-index',{signal:controller.signal,timeout:10000})
      .then(({data})=>{if(!controller.signal.aborted)setIndex(data)})
      .catch(err=>{if(!controller.signal.aborted)setIndexError(errorText(err,'Could not load search index. Check the backend.'))})
    return ()=>{mounted.current=false;controller.abort();browserEmbedder.current?.close();browserEmbedder.current=null}
  },[api,repo.id])
  async function checkModel(){
    setChecking(true);setIndexError('')
    try{const {data}=await axios.get<EmbeddingStatus>(api+'/api/search/embedding-status',{timeout:15000});if(mounted.current)setModel(data)}
    catch(err){if(mounted.current)setIndexError(errorText(err,'Could not check local embedding model.'))}
    finally{if(mounted.current)setChecking(false)}
  }
  async function build(withEmbeddings:boolean){
    if(busy)return
    setBusy(withEmbeddings?'embeddings':'lexical');setIndexError('');setNotice('');setResults(null)
    if(CLOUD){browserEmbedder.current?.close();browserEmbedder.current=null;setBrowserIndex(null);setMode('lexical')}
    try{
      const {data}=await axios.post<IndexStatus>(api+'/api/repositories/'+repo.id+'/search-index',{with_embeddings:withEmbeddings},{timeout:360000})
      if(!mounted.current)return
      setIndex(data);setMode(withEmbeddings?'hybrid':'lexical');setLanguage('');setNotice(withEmbeddings?'Local embedding and lexical indexes built successfully.':'Lexical search index built successfully.')
    }catch(err){if(mounted.current)setIndexError(errorText(err,'Index build failed. The last completed index is preserved.'))}
    finally{if(mounted.current)setBusy('')}
  }
  async function buildBrowser(){
    if(busy||!index?.ready||!window.confirm('Download the quantized MiniLM model and WebAssembly runtime (tens of MB). Embeddings run on your device. Only public source may be processed. Continue?'))return
    setBusy('embeddings');setIndexError('');setNotice('');setResults(null);setBrowserIndex(null);setMode('lexical')
    browserEmbedder.current?.close()
    const embedder=createEmbedder();browserEmbedder.current=embedder
    try{const built=await buildBrowserIndex(api,repo.id,embedder,progress=>{if(mounted.current)setBrowserProgress(progress)});if(mounted.current){setBrowserIndex(built);setMode('hybrid');setNotice('Browser semantic index ready. Vectors remain in this page only.')}}
    catch(e){embedder.close();if(mounted.current){setIndexError(errorText(e,e instanceof Error?e.message:'Model build failed.'));setMode('lexical')}}
    finally{if(mounted.current){setBusy('');setBrowserProgress('')}}
  }
  async function execute(){
    if(!query.trim()||busy||!index?.ready)return
    setBusy('search');setIndexError('');setResults(null);setNotice('')
    try{
      const data=CLOUD&&mode!=='lexical'&&browserIndex&&browserEmbedder.current?await browserSearch(api,browserIndex,browserEmbedder.current,query.trim(),mode,limit,language,path.trim()):(await axios.post<SearchResponse>(api+'/api/repositories/'+repo.id+'/search',{query:query.trim(),mode,limit,language:language||null,path_prefix:path.trim()||null},{timeout:120000})).data
      if(mounted.current)setResults(data)
    }catch(err){if(mounted.current)setIndexError(errorText(err,err instanceof Error?err.message:'Search failed. Check current index and backend.'))}
    finally{if(mounted.current)setBusy('')}
  }
  const ready=index?.ready===true
  const semanticReady=ready&&(CLOUD?browserIndex!==null:index.semantic_ready)
  const languages=ready?Object.keys(index.languages).sort():[]
  return <>
    {indexError&&<div className="panel debt-error" role="alert"><AlertTriangle size={19}/>{indexError}</div>}
    <section className="panel"><div className="debt-head"><div><h2>Search index</h2><p>{CLOUD?'Build a temporary lexical index for this repository snapshot.':'Build a persistent, repository-isolated retrieval index for the current source snapshot.'}</p></div><Database size={21}/></div>
      <div className="cs-index-grid"><div><span>Index status</span><strong className={ready?'cs-ready':''}>{ready?'Ready':index===null?'Loading…':'Not built'}</strong></div><div><span>Code chunks</span><strong>{ready?index.chunk_count:'–'}</strong></div><div><span>Files covered</span><strong>{ready?index.files_covered+' / '+index.indexed_files:'–'}</strong></div><div><span>Dense vectors</span><strong>{CLOUD?(browserIndex?'384 dimensions · browser':'Not built'):semanticReady?index.embedding_dimension+' dimensions':'Not built'}</strong></div></div>
      <div className="cs-build-options"><div><div className="cs-option-title"><Search size={17}/><strong>Lexical index</strong></div><p>BM25 keyword ranking with split identifiers, file paths and symbol names. No model or network needed.</p><button className="primary-btn" disabled={!!busy||checking||index===null&&!indexError} onClick={()=>void build(false)}><RefreshCw size={15}/>{busy==='lexical'?'Building…':ready?'Rebuild lexical index':'Build lexical index'}</button>{semanticReady&&<small>Rebuilding lexical only replaces the dense index.</small>}</div>
      {CLOUD&&<div><div className="cs-option-title"><BrainCircuit size={18}/><strong>Browser semantic index</strong></div><p>Optional MiniLM, on this device. Requires lexical index (up to 256 chunks); model download may take time.</p><button className="primary-btn" disabled={!!busy||!ready||(ready&&index.chunk_count>256)} onClick={()=>void buildBrowser()}>{busy==='embeddings'?'Building…':'Build browser embeddings'}</button><small>Vectors remain in this page. Rebuild after navigating away, refreshing or replacing the source.</small></div>}{!CLOUD&&<div><div className="cs-option-title"><BrainCircuit size={18}/><strong>Local semantic index</strong></div><p>Optional all-minilm embeddings using Ollama at 127.0.0.1:11434. Also creates the lexical index.</p><div className="cs-actions"><button className="secondary-btn" disabled={checking||!!busy} onClick={()=>void checkModel()}>{checking?'Checking…':'Check Ollama'}</button><button className="primary-btn" disabled={!!busy||checking||!model?.available} onClick={()=>void build(true)}>{busy==='embeddings'?'Embedding…':'Build embeddings'}</button></div>{model&&<small className={model.available?'cs-ready':'cs-muted'}>{model.message}</small>}<small>Install locally: <code>ollama pull all-minilm</code>. Only build with source safe to process in your local Ollama service.</small></div>}</div>
      {busy&&<div className="cs-progress" role="status">{busy==='embeddings'?(CLOUD?browserProgress||'Starting browser model…':'Generating local batches. This may take several minutes; keep the backend running.'):busy==='lexical'?'Building chunk and term index…':'Ranking retrieval results…'}</div>}
      {notice&&<p className="cs-ready" role="status">{notice}</p>}
      {ready&&<><p className="debt-muted">Built {new Date(index.built_at).toLocaleString()} · {index.max_chunk_lines} line maximum per chunk · {index.max_chunk_chars} character budget · up to {index.overlap_lines} overlapping lines.{semanticReady?' Model: '+(CLOUD?'MiniLM browser q8':index.embedding_model)+'.':''}</p>{(index.cap_reached||index.truncated_chunks>0||index.index_warnings.length>0)&&<div className="cs-coverage"><AlertTriangle size={17}/><div>{index.cap_reached&&<p>Chunk limit reached; search covers only the indexed subset.</p>}{index.truncated_chunks>0&&<p>{index.truncated_chunks} chunks contain shortened long source lines.</p>}{index.index_warnings.map((w,i)=><p key={i}>{w}</p>)}</div></div>}</>}
    </section>
    <section className="panel"><div className="debt-head"><div><h2>Search your codebase</h2><p>Find functions, implementations and related code excerpts by query.</p></div><FileCode2 size={21}/></div><form onSubmit={e=>{e.preventDefault();void execute()}} className="cs-query"><label className="debt-search"><Search size={19}/><input aria-label="Search query" placeholder="e.g. password reset token expiry" maxLength={500} value={query} onChange={e=>setQuery(e.target.value)}/></label><button className="primary-btn" disabled={!ready||!query.trim()||!!busy}><Search size={16}/>{busy==='search'?'Searching…':'Search code'}</button></form>
      <div className="cs-filters"><label>Retrieval mode<select value={mode} onChange={e=>setMode(e.target.value as Mode)} disabled={!!busy}><option value="lexical">{modeLabels.lexical}</option><option value="semantic" disabled={!semanticReady}>{modeLabels.semantic}</option><option value="hybrid" disabled={!semanticReady}>{modeLabels.hybrid}</option></select></label><label>Language<select value={language} onChange={e=>setLanguage(e.target.value)}><option value="">All languages</option>{languages.map(l=><option key={l}>{l}</option>)}</select></label><label>Path contains<input value={path} maxLength={200} placeholder="backend / auth / ..." onChange={e=>setPath(e.target.value)}/></label><label>Results<select value={limit} onChange={e=>setLimit(Number(e.target.value))}>{[5,10,20,30].map(n=><option key={n} value={n}>{n}</option>)}</select></label></div>
      <p className="debt-muted">{mode==='lexical'?'BM25 scores depend on term overlap and corpus statistics; no semantic model is used.':mode==='semantic'?'Cosine ranks local embedding similarity, not factual correctness.':'Reciprocal rank fusion combines lexical and semantic result order; scores are not probabilities.'}</p>
    </section>
    {results&&<section className="panel"><div className="debt-head"><div><h2>Search results</h2><p>“{results.query}” · {modeLabels[results.mode]} · {results.results.length} of {results.ranked_chunks} ranked chunks · {results.filtered_chunks} eligible chunks · {results.elapsed_ms} ms</p></div><button className="secondary-btn" onClick={()=>exportResults(results,repo.name)}><Download size={16}/>Export results</button></div>
      <div className="cs-results">{results.results.length?results.results.map(hit=><ResultCard key={hit.chunk_no} hit={hit} scoreType={results.score_type}/>):<div className="debt-empty">No matching chunks. Try a different identifier or remove a filter.</div>}</div>
    </section>}
    <section className="panel"><div className="debt-head"><div><h2>Retrieval method and privacy</h2><p>Code search is retrieval, not code execution or generated answers.</p></div><ShieldCheck size={21}/></div><ul className="cs-method"><li>Line-based chunks use indexed symbol boundaries where possible. Multiple overlapping chunks may come from one file; citations identify exact source line ranges, with long lines shortened.</li><li>BM25 uses identifier splitting, path/symbol terms and lexical frequency. {CLOUD?' Optional browser semantic mode uses MiniLM embeddings; hybrid combines dense ranking with the top 30 BM25 results.':' Semantic mode uses the explicitly checked local model; hybrid applies reciprocal rank fusion.'}</li><li>Embeddings use the model context limit (long model input may be truncated). Dense builds are capped at 1,000 chunks; lexical builds at 3,000. A repository replacement invalidates its index.</li><li>Search returns original excerpts and stores chunks/terms/vectors in {CLOUD?'the temporary server workspace (browser vectors in page memory only)':'the local SQLite database'}. No secret redaction or encryption is added by this phase. Avoid importing or searching live secrets. Exported JSON also contains excerpts.</li><li>{CLOUD?'Browser code retrieval downloads public model/runtime files and embeds source on-device. No code is sent to an embedding API.':'Only the local Ollama endpoint receives text in embedding mode; lexical mode needs no model.'} No generated code changes, no remote model calls or external API keys.</li></ul></section>
  </>
}
export default function CodeSearchPage({api,repos,initialRepoId,onBrowse}:{api:string;repos:RepoOption[];initialRepoId:number|null;onBrowse:(id:number)=>void}){
  const [chosen,setChosen]=useState<number|null>(initialRepoId)
  const options=repos.filter(r=>r.indexed)
  const repo=options.find(r=>r.id===chosen)||options[0]
  return <div className="debt-page code-search-page"><section className="panel debt-controls"><div><h2>Repository code search</h2><p>Retrieve source evidence from an indexed repository before asking the AI assistant.</p></div><div className="debt-actions"><label>Repository<select aria-label="Repository" value={repo?.id??''} disabled={!options.length} onChange={e=>setChosen(Number(e.target.value))}><option value="" disabled>Select repository</option>{options.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label>{repo&&<button className="secondary-btn" onClick={()=>onBrowse(repo.id)}>Browse repository <ArrowRight size={15}/></button>}</div></section>{repo?<SearchWorkspace key={repo.id+':'+(repo.scanned_at||'')} api={api} repo={repo}/>:<div className="panel debt-empty">Import a repository first.</div>}</div>
}

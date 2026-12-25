import {useEffect,useRef,useState} from 'react'
import axios from 'axios'
import {AlertTriangle,ArrowRight,BrainCircuit,Database,Download,FileCode2,RefreshCw,Search,ShieldCheck} from 'lucide-react'
import './debt.css'
import './code-search.css'
import './assistant.css'
import {CLOUD} from './cloudMode'
import CloudAI from './CloudAI'

type Repo={id:number;name:string;indexed:boolean;scanned_at?:string}
type Mode='lexical'|'semantic'|'hybrid'
type Model='qwen2.5:1.5b'|'qwen2.5:3b'
type Index={ready:false}|{ready:true;semantic_ready:boolean;chunk_count:number;files_covered:number;indexed_files:number;languages:Record<string,number>;built_at:string}
type Provider={available:boolean;models:{name:Model;installed:boolean}[];message:string}
type Source={id:string;rank:number;path:string;language:string;start_line:number;end_line:number;excerpt:string;symbols:string[];truncated:boolean;score:number;citation:string}
type Status='answered'|'insufficient_evidence'|'evidence_only'|'no_evidence'|'generation_unavailable'
type Answer={repository_id:number;question:string;retrieval_mode:Mode;model:string|null;method:string;scanned_at:string;built_at:string;status:Status;claims:{text:string;sources:string[]}[];sources:Source[];message:string;citation_check:string;factual_support_verified:boolean;metrics:{eligible_chunks:number;ranked_chunks:number;sources_used:number;cited_sources:number;retrieval_ms:number;generation_ms:number|null;total_ms:number}}
const statusLabels:Record<Status,string>={answered:'Cited answer',insufficient_evidence:'Insufficient evidence',evidence_only:'Evidence only',no_evidence:'No matching evidence',generation_unavailable:'Generation unavailable'}
const modelChoices:Model[]=['qwen2.5:1.5b','qwen2.5:3b']
function errorText(e:unknown,fallback:string){
  const detail=axios.isAxiosError(e)?e.response?.data?.detail:undefined
  return typeof detail==='string'?detail:fallback
}
function exportAnswer(answer:Answer,name:string){
  const url=URL.createObjectURL(new Blob([JSON.stringify(answer,null,2)],{type:'application/json'}))
  const a=document.createElement('a');a.href=url;a.download=(name.replace(/[^\w.-]+/g,'_')||'repository')+'-assistant.json'
  document.body.appendChild(a);a.click();a.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function AnswerCard({answer,name}:{answer:Answer;name:string}){
  const [sourceId,setSourceId]=useState(answer.claims[0]?.sources[0]??answer.sources[0]?.id??'')
  const source=answer.sources.find(s=>s.id===sourceId)
  const evidenceRef=useRef<HTMLDivElement>(null)
  function inspect(id:string){setSourceId(id);evidenceRef.current?.scrollIntoView({behavior:'smooth',block:'nearest'})}
  const metrics=answer.metrics
  return <section className="panel rag-answer">
    <div className="debt-head"><div><h2>Repository answer</h2><p>{answer.model??'No generation'} · {answer.retrieval_mode} · {new Date(answer.built_at).toLocaleString()}</p></div><button className="secondary-btn" onClick={()=>exportAnswer(answer,name)}><Download size={16}/>Export JSON</button></div>
    <div className="rag-question"><span>Your question</span><strong>{answer.question}</strong></div>
    <div className={'rag-result-status '+(answer.status==='answered'?'rag-good':'')} role="status"><BrainCircuit size={18}/><div><strong>{statusLabels[answer.status]}</strong><p>{answer.message}</p></div></div>
    {answer.claims.length>0&&<div className="rag-claims">{answer.claims.map((c,i)=><div className="rag-claim" key={i}><p>{c.text}</p><div className="rag-citations">{c.sources.map(id=><button key={id} type="button" aria-label={'Inspect source '+id} onClick={()=>inspect(id)}>{id}</button>)}</div></div>)}</div>}
    <div className="rag-metrics">{[['Retrieved sources',metrics.sources_used],['Cited sources',metrics.cited_sources],['Retrieval',metrics.retrieval_ms+' ms'],['Generation',metrics.generation_ms===null?'Not run':(metrics.generation_ms/1000).toFixed(1)+' s'],['Total',(metrics.total_ms/1000).toFixed(2)+' s']].map(([label,value])=><div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
    {answer.sources.length>0&&<div ref={evidenceRef} className="rag-evidence"><h3>Source evidence ({answer.sources.length})</h3><p>Select a source to inspect its indexed lines. Retrieved does not mean relevant or cited.</p>
      <div className="rag-evidence-layout"><div className="rag-source-list">{answer.sources.map(s=><button className={sourceId===s.id?'active':''} key={s.id} onClick={()=>setSourceId(s.id)} aria-pressed={sourceId===s.id}><span>{s.id}</span><div><strong>{s.path}</strong><small>Lines {s.start_line}–{s.end_line} · rank {s.rank}</small></div></button>)}</div>
      {source&&<article className="cs-result"><div className="cs-result-head"><div className="cs-result-id"><span className="cs-rank">{source.id}</span><div><strong>{source.path}</strong><p>{source.language} · Lines {source.start_line}–{source.end_line}</p></div></div><div className="cs-score"><span>RANK</span><strong>{source.rank}</strong></div></div>
        {source.symbols.length>0&&<div className="cs-tags">{source.symbols.map(s=><span key={s}>{s}</span>)}</div>}
        <div className="cs-code">{source.excerpt.split('\n').map((line,i)=><div key={i}><span>{source.start_line+i}</span><code>{line||' '}</code></div>)}</div>
        <div className="cs-result-footer">{source.citation}{source.truncated?' · Long line shortened':''}</div></article>}
      </div>
    </div>}
    <div className="rag-note"><ShieldCheck size={17}/><span>{answer.citation_check==='source_ids_validated'?'All generated claims have structurally valid source IDs. The actual factual support of each claim has not been verified.':'No generated claims to validate.'} Source snippets and scores reflect the indexed snapshot, not runtime behavior.</span></div>
  </section>
}
function Workspace({api,repo,onSearch}:{api:string;repo:Repo;onSearch:(id:number)=>void}){
  const [index,setIndex]=useState<Index|null>(null)
  const [revision,setRevision]=useState(0)
  const [provider,setProvider]=useState<Provider|null>(null)
  const [checking,setChecking]=useState(false)
  const [busy,setBusy]=useState<'answer'|'evidence'|''>('')
  const [error,setError]=useState('')
  const [question,setQuestion]=useState('')
  const [mode,setMode]=useState<Mode|''>('')
  const [model,setModel]=useState<Model>('qwen2.5:1.5b')
  const [count,setCount]=useState(4)
  const [language,setLanguage]=useState('')
  const [path,setPath]=useState('')
  const [answer,setAnswer]=useState<Answer|null>(null)
  const [answerNum,setAnswerNum]=useState(0)
  const mounted=useRef(true)
  useEffect(()=>{
    mounted.current=true
    const controller=new AbortController()
    axios.get<Index>(api+'/api/repositories/'+repo.id+'/search-index',{signal:controller.signal,timeout:10000})
      .then(({data})=>{if(!controller.signal.aborted)setIndex(data)})
      .catch(e=>{if(!controller.signal.aborted)setError(errorText(e,'Could not load the search index.'))})
    return()=>{mounted.current=false;controller.abort()}
  },[api,repo.id,revision])
  const ready=index?.ready===true
  const dense=ready&&index.semantic_ready
  const selectedMode:Mode=!dense?'lexical':mode||'hybrid'
  const modelReady=provider?.available===true&&provider.models.some(m=>m.name===model&&m.installed)
  async function check(){
    if(checking||busy)return
    setChecking(true);setError('');setProvider(null)
    try{const {data}=await axios.get<Provider>(api+'/api/assistant/status',{timeout:20000});if(mounted.current)setProvider(data)}
    catch(e){if(mounted.current)setError(errorText(e,'Could not check local Ollama.'))}
    finally{if(mounted.current)setChecking(false)}
  }
  async function ask(evidence:boolean){
    if(!ready||!question.trim()||busy||(!evidence&&!modelReady))return
    setBusy(evidence?'evidence':'answer');setError('');setAnswer(null)
    try{
      const {data}=await axios.post<Answer>(api+'/api/repositories/'+repo.id+'/assistant/ask',{question:question.trim(),retrieval_mode:selectedMode,model,source_count:count,evidence_only:evidence,language:language||null,path_prefix:path.trim()||null},{timeout:360000})
      if(mounted.current){setAnswer(data);setAnswerNum(n=>n+1)}
    }catch(e){if(mounted.current)setError(errorText(e,'Request failed or timed out. Check the local backend and model.'))}
    finally{if(mounted.current)setBusy('')}
  }
  const exampleQuestions=repo.name.includes('Phase7-Search-Demo')||repo.name.includes('Phase8-RAG-Demo')
    ?['How long does the password reset token remain valid?','How is the shopping cart discount calculated?','How is the order confirmation email sent?']:['Where is the application entry point?','How is user authentication implemented?','What functions handle data persistence?']
  return <>
    {error&&<div className="panel debt-error" role="alert"><AlertTriangle size={18}/>{error}</div>}
    <section className="panel"><div className="debt-head"><div><h2>{CLOUD?'Evidence assistant setup':'Local assistant setup'}</h2><p>{CLOUD?'Use lexical retrieval to find source citations.':'Use indexed code as evidence and a locally installed model for generation.'}</p></div><button disabled={!!busy} className="secondary-btn" onClick={()=>{setIndex(null);setError('');setAnswer(null);setRevision(n=>n+1)}}><RefreshCw size={16}/>Refresh index</button></div>
      <div className="rag-setup"><div><Database size={20}/><h3>Source index</h3><strong className={ready?'cs-ready':''}>{ready?'Ready':index===null?'Checking…':'Not built'}</strong><p>{ready?index.chunk_count+' chunks · '+index.files_covered+'/'+index.indexed_files+' files · '+(dense?'Embeddings ready':'Lexical only'):'Build a search index for this repository first.'}</p><button className="secondary-btn" disabled={!!busy} onClick={()=>onSearch(repo.id)}>Open Code Search <ArrowRight size={15}/></button></div>
      {!CLOUD&&<div><BrainCircuit size={20}/><h3>Local Ollama</h3><strong className={provider?.available?'cs-ready':''}>{provider?.available?'Connected':provider===null?'Not checked':'Unavailable'}</strong><p>{provider?.message??'Check installed generation models at 127.0.0.1:11434.'}</p><button className="secondary-btn" disabled={checking||!!busy} onClick={()=>void check()}><RefreshCw size={15}/>{checking?'Checking…':'Check local models'}</button></div>}</div>
    </section>
    <section className="panel"><div className="debt-head"><div><h2>Ask your repository</h2><p>Each question is independent. Source is retrieved only from the selected repository.</p></div><BrainCircuit size={21}/></div>
      <div className="rag-controls">{!CLOUD&&<label>Generation model<select value={model} disabled={!!busy} onChange={e=>setModel(e.target.value as Model)}>{modelChoices.map(m=><option key={m} value={m}>{m}{provider?provider.models.some(x=>x.name===m&&x.installed)?' · installed':' · not installed':''}</option>)}</select></label>}
      <label>Retrieval mode<select value={selectedMode} disabled={!!busy||!ready} onChange={e=>setMode(e.target.value as Mode)}><option value="lexical">Lexical · BM25</option><option value="semantic" disabled={!dense}>Semantic · cosine</option><option value="hybrid" disabled={!dense}>Hybrid · rank fusion</option></select></label>
      <label>Maximum sources<select value={count} disabled={!!busy} onChange={e=>setCount(Number(e.target.value))}>{[1,2,3,4,5].map(n=><option key={n} value={n}>{n}</option>)}</select></label></div>
      <div className="rag-filters"><label>Language<select value={language} disabled={!!busy||!ready} onChange={e=>setLanguage(e.target.value)}><option value="">All languages</option>{ready&&Object.keys(index.languages).sort().map(l=><option key={l}>{l}</option>)}</select></label><label>Path contains<input value={path} maxLength={200} disabled={!!busy} onChange={e=>setPath(e.target.value)} placeholder="backend / auth / ..."/></label></div>
      <div className="rag-prompt"><label htmlFor="rag-question">Question</label><textarea id="rag-question" value={question} maxLength={500} rows={4} disabled={!!busy} onChange={e=>setQuestion(e.target.value)} placeholder="Ask how a function works, where a feature lives, or how data flows..."/><small>{question.length}/500 characters</small></div>
      <div className="rag-examples">{exampleQuestions.map(q=><button key={q} disabled={!!busy} onClick={()=>setQuestion(q)}>{q}</button>)}</div>
      <div className="rag-action-row">{!CLOUD&&<button className="primary-btn" disabled={!ready||!modelReady||!question.trim()||!!busy||checking} onClick={()=>void ask(false)}><BrainCircuit size={18}/>{busy==='answer'?'Generating locally…':'Ask AI assistant'}</button>}<button className={CLOUD?'primary-btn':'secondary-btn'} disabled={!ready||!question.trim()||!!busy} onClick={()=>void ask(true)}><Search size={17}/>{busy==='evidence'?'Retrieving…':'Evidence only'}</button>{answer&&<button className="secondary-btn" onClick={()=>{setAnswer(null);setQuestion('')}}>Clear answer</button>}</div>
      {busy&&<div className="cs-progress" role="status">{busy==='answer'?'Retrieving source and generating a structured answer. Local models can take a few minutes; leave this page open.':'Retrieving code excerpts from the current index.'}</div>}
      <div className="rag-note"><ShieldCheck size={18}/><span>{CLOUD?'Evidence-only lexical search. No model is called and no generated answer is claimed. Avoid repositories containing secrets.':<>Generation sends your question and up to {count} retrieved snippets to local Ollama, not a cloud API. Evidence only skips generation. Semantic and hybrid retrieval still use the local embedding service. Avoid repositories containing live secrets.</>}</span></div>
    </section>
    {CLOUD&&<CloudAI<Answer> api={api} repoId={repo.id} sample={repo.name==='RepoMind-Integration-Demo'} ready={ready} onAnswer={data=>{if(mounted.current){setAnswer(data);setAnswerNum(n=>n+1)}}}/>}
    {answer&&<AnswerCard key={answerNum} answer={answer} name={repo.name}/>}
    <section className="panel"><div className="debt-head"><div><h2>Method and limitations</h2><p>{CLOUD?'Evidence-only retrieval using the current indexed snapshot.':'Retrieval-augmented generation using the current indexed snapshot.'}</p></div><FileCode2 size={20}/></div><ul className="cs-method"><li>Retrieval uses a limited source context (up to five excerpts and a 5,000-character serialized context budget). Missing evidence is possible.</li>{!CLOUD&&<li>Source IDs are checked against the supplied excerpts; factual correctness is not guaranteed. Small local models may hallucinate or fail to follow the response format.</li>}<li>{CLOUD?'No repository code is executed or edited. The optional invited Gemini beta is limited to the bundled synthetic sample.':'No repository code is executed or edited. The model has no tools. Invalid model output is withheld and the retrieved evidence remains available.'}</li><li>Responses are held only on this page, not saved as conversation history. Export includes snippets and the question; share only when appropriate.</li></ul></section>
  </>
}
export default function AssistantPage({api,repos,initialRepoId,onSearch}:{api:string;repos:Repo[];initialRepoId:number|null;onSearch:(id:number)=>void}){
  const [chosen,setChosen]=useState<number|null>(initialRepoId)
  const repo=repos.find(r=>r.id===chosen&&r.indexed)??repos.find(r=>r.indexed)
  return <div className="rag-page"><section className="panel"><div className="debt-head"><div><h2>{CLOUD?'Repository evidence assistant':'Repository AI assistant'}</h2><p>{CLOUD?'Find relevant source excerpts, or try the invited synthetic-sample AI beta when enabled.':'Ask questions with local generation and source citations.'}</p></div><BrainCircuit size={22}/></div><label className="rag-repo">Repository<select value={repo?.id??''} onChange={e=>setChosen(Number(e.target.value))} disabled={!repo}><option value="" disabled>Select an indexed repository</option>{repos.filter(r=>r.indexed).map(r=><option value={r.id} key={r.id}>{r.name}</option>)}</select></label></section>
  {repo?<Workspace key={repo.id+':'+(repo.scanned_at??'')} api={api} repo={repo} onSearch={onSearch}/>:<section className="panel"><h2>No indexed repository</h2><p>{CLOUD?'Load a sample or import a public GitHub repository.':'Import a ZIP or public GitHub repository to get started.'}</p></section>}</div>
}

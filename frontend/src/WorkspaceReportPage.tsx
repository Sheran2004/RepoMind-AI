import {useEffect,useState} from 'react'
import axios from 'axios'
import {Activity,AlertTriangle,ArrowRight,BarChart3,ClipboardList,Download,GitBranch,RefreshCw,Search,ShieldCheck} from 'lucide-react'
import './debt.css'
import './ml-risk.css'
import './workspace-report.css'
import {CLOUD} from './cloudMode'

type Repo={id:number;name:string;indexed:boolean;scanned_at?:string}
type Status={version:string;mode:string;database:string;repositories:number;indexed_repositories:number;frontend_built:boolean;ml_model_ready:boolean;synthetic_report_current:boolean}
type Summary={
  method:string;generated_at:string;
  repository:{id:number;name:string;scanned_at:string;source_type:string;source_files:number;indexed_files:number;source_lines:number;language_counts:Record<string,number>;frameworks:{name:string;evidence:string}[];index_findings:number;skipped:Record<string,number>;warnings:string[];finding_limit_reached:boolean}
  architecture:{metrics:{nodes:number;edges:number;cycle_groups:number;cyclic_nodes:number;isolated_nodes:number;weak_components:number};top_coupled_files:{path:string;fan_in:number;fan_out:number;coupling:number}[]}
  technical_debt:{method:string;profile:string;metrics:{finding_count:number;high_priority:number;weighted_points:number;estimated_review_minutes:number};severity_counts:Record<string,number>;warnings:string[];warning_count:number}
  security:{method:string;advisory_status:string;metrics:{finding_count:number;high_count:number;secret_candidates:number;dependency_count:number};severity_counts:Record<string,number>;warnings:string[];warning_count:number}
  retrieval:{ready:boolean;semantic_ready?:boolean;built_at?:string;chunk_count?:number;files_covered?:number;indexed_files?:number;embedding_model?:string}
  limitations:string[]
}
const num=(n:number)=>new Intl.NumberFormat().format(n)
function errorText(e:unknown,fallback:string){const detail=axios.isAxiosError(e)?e.response?.data?.detail:undefined;return typeof detail==='string'?detail:fallback}
function saveReport(data:Summary){
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  const link=document.createElement('a');link.href=url;link.download=(data.repository.name.replace(/[^a-zA-Z0-9._-]/g,'_')||'repository')+'-workspace-report.json'
  document.body.appendChild(link);link.click();link.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function Stat({name,value,sub}:{name:string;value:string|number;sub?:string}){return <div className="ml-metric"><span>{name}</span><strong>{value}</strong>{sub&&<small>{sub}</small>}</div>}
function Severity({values}:{values:Record<string,number>}){
  return <div className="wr-severity">{['high','medium','low','info'].map(k=><div key={k}><span className={'wr-dot '+k}/><span>{k}</span><strong>{values[k]??0}</strong></div>)}</div>
}
function ReportContent({data,navigate}:{data:Summary;navigate:(page:string,id:number)=>void}){
  const r=data.repository,a=data.architecture,d=data.technical_debt,s=data.security,q=data.retrieval
  function open(page:string){navigate(page,r.id)}
  const warnings=[...r.warnings,...d.warnings,...s.warnings]
  return <>
    <section className="panel"><div className="debt-head"><div><h2>{r.name}</h2><p>Indexed snapshot {new Date(r.scanned_at).toLocaleString()} · {r.source_type.toUpperCase()}</p></div><button className="secondary-btn" onClick={()=>saveReport(data)}><Download size={16}/>Export JSON</button></div>
      <div className="ml-grid four"><Stat name="Source files" value={num(r.source_files)} sub={num(r.indexed_files)+' indexed entries including manifests'}/><Stat name="Source lines" value={num(r.source_lines)}/><Stat name="Resolved imports" value={num(a.metrics.edges)} sub="Distinct directed edges"/><Stat name="Circular groups" value={num(a.metrics.cycle_groups)} sub={a.metrics.cyclic_nodes+' cyclic nodes'}/></div>
      <div className="wr-languages">{Object.entries(r.language_counts).sort((a,b)=>b[1]-a[1]).map(([name,count])=><span key={name}>{name} <strong>{count}</strong></span>)}</div>
      <button className="plain-link" onClick={()=>open('Repositories')}>Browse source snapshot <ArrowRight size={15}/></button>
    </section>
    <div className="wr-grid">
      <section className="panel"><div className="debt-head"><div><h2>Architecture</h2><p>Resolved local import graph</p></div><GitBranch size={21}/></div><div className="wr-kv"><div><span>Nodes</span><strong>{a.metrics.nodes}</strong></div><div><span>Weak components</span><strong>{a.metrics.weak_components}</strong></div><div><span>Isolated nodes</span><strong>{a.metrics.isolated_nodes}</strong></div></div>
        <h3>Coupled files</h3>{a.top_coupled_files.length?<div className="wr-coupled">{a.top_coupled_files.map(f=><div key={f.path}><span title={f.path}>{f.path}</span><strong>{f.coupling}</strong></div>)}</div>:<p>No resolved coupling.</p>}<button className="secondary-btn wr-open" onClick={()=>open('Architecture')}>Explore architecture <ArrowRight size={15}/></button>
      </section>
      <section className="panel"><div className="debt-head"><div><h2>Technical debt</h2><p>Balanced static review profile</p></div><AlertTriangle size={21}/></div><div className="wr-kv"><div><span>Review signals</span><strong>{d.metrics.finding_count}</strong></div><div><span>High priority</span><strong>{d.metrics.high_priority}</strong></div><div><span>Weighted points</span><strong>{d.metrics.weighted_points}</strong></div></div><Severity values={d.severity_counts}/><p>Fixed review estimate: {d.metrics.estimated_review_minutes} min, not measured effort.</p><button className="secondary-btn wr-open" onClick={()=>open('Technical Debt')}>Review debt candidates <ArrowRight size={15}/></button></section>
      <section className="panel"><div className="debt-head"><div><h2>Security</h2><p>Offline static review only</p></div><ShieldCheck size={21}/></div><div className="wr-kv"><div><span>Review candidates</span><strong>{s.metrics.finding_count}</strong></div><div><span>High priority</span><strong>{s.metrics.high_count}</strong></div><div><span>Secret candidates</span><strong>{s.metrics.secret_candidates}</strong></div></div><Severity values={s.severity_counts}/><p>{s.metrics.dependency_count} declared dependencies · advisories not checked</p><button className="secondary-btn wr-open" onClick={()=>open('Security')}>Review security candidates <ArrowRight size={15}/></button></section>
      <section className="panel"><div className="debt-head"><div><h2>Code retrieval</h2><p>Snapshot-scoped index readiness</p></div><Search size={21}/></div><div className="wr-kv"><div><span>Lexical index</span><strong>{q.ready?'Ready':'Not built'}</strong></div><div><span>Semantic vectors</span><strong>{q.semantic_ready?'Built':'Not built'}</strong></div><div><span>Code chunks</span><strong>{q.chunk_count??'–'}</strong></div></div><p>{q.ready?'Files covered: '+(q.files_covered??0)+' / '+(q.indexed_files??r.indexed_files):'Build the lexical index before retrieval.'} {CLOUD?'Semantic and hybrid modes are unavailable in the hosted demo.':'Semantic and hybrid retrieval require local Ollama.'}</p><div className="wr-actions"><button className="secondary-btn" onClick={()=>open('Code Search')}>Open Code Search <ArrowRight size={15}/></button><button className="secondary-btn" onClick={()=>open('AI Assistant')}>Ask repository <ArrowRight size={15}/></button></div></section>
    </div>
    <section className="panel"><div className="debt-head"><div><h2>Plan a change</h2><p>Choose a changed-file scenario rather than interpreting a repository-wide failure score.</p></div><Activity size={21}/></div><div className="wr-actions"><button className="primary-btn" onClick={()=>open('Impact Analysis')}>Impact Analysis <ArrowRight size={16}/></button><button className="secondary-btn" onClick={()=>open('ML Risk')}>ML Risk <ArrowRight size={16}/></button><button className="secondary-btn" onClick={()=>open('Research Lab')}>Research Lab <ArrowRight size={16}/></button></div></section>
    <section className="panel"><div className="debt-head"><div><h2>Coverage and limitations</h2><p>Generated {new Date(data.generated_at).toLocaleString()} from one indexed source snapshot.</p></div><ClipboardList size={21}/></div>
      {Object.keys(r.skipped).length>0&&<div className="wr-languages">{Object.entries(r.skipped).map(([key,value])=><span key={key}>{key} <strong>{value}</strong></span>)}</div>}
      {(warnings.length>0||r.finding_limit_reached||d.warning_count>0||s.warning_count>0)&&<div className="ml-warning"><AlertTriangle size={17}/><div><strong>Index or scan coverage warnings</strong><p>Debt: {d.warning_count} · security: {s.warning_count}{r.finding_limit_reached?' · indexing finding cap reached':''}</p>{warnings.length>0&&<details><summary>Show returned warnings</summary><ul>{warnings.map((w,i)=><li key={i}>{w}</li>)}</ul></details>}</div></div>}
      <ul className="ml-limitations">{data.limitations.map(l=><li key={l}>{l}</li>)}</ul>
    </section>
  </>
}
export default function WorkspaceReportPage({api,repos,initialRepoId,onNavigate}:{api:string;repos:Repo[];initialRepoId:number|null;onNavigate:(page:string,id:number)=>void}){
  const [chosen,setChosen]=useState<number|null>(initialRepoId),[result,setResult]=useState<Summary|null>(null),[status,setStatus]=useState<Status|null>(null)
  const [revision,setRevision]=useState(0),[error,setError]=useState(''),[statusError,setStatusError]=useState(''),[busy,setBusy]=useState(false)
  const repo=repos.find(r=>r.indexed&&r.id===chosen)??repos.find(r=>r.indexed)
  useEffect(()=>{const c=new AbortController();axios.get<Status>(api+'/api/system/status',{signal:c.signal,timeout:10000}).then(r=>{if(!c.signal.aborted){setStatus(r.data);setStatusError('')}}).catch(e=>{if(!c.signal.aborted)setStatusError(errorText(e,'System status unavailable.'))});return()=>c.abort()},[api,revision])
  async function generate(){
    if(!repo||busy)return
    setBusy(true);setError('');setResult(null)
    try{const response=await axios.get<Summary>(api+'/api/repositories/'+repo.id+'/workspace-report',{timeout:90000});setResult(response.data)}
    catch(e){setError(errorText(e,'Could not generate the workspace report.'))}
    finally{setBusy(false)}
  }
  const visible=result?.repository.id===repo?.id&&result?.repository.scanned_at===repo?.scanned_at?result:null
  return <div className="ml-page debt-page wr-page">
    <section className="panel"><div className="debt-head"><div><h2>{CLOUD?'Temporary workspace status':'Local workspace status'}</h2><p>{CLOUD?'Public repositories · temporary storage · no source execution':'Single-user application · Ollama optional · no source execution'}</p></div><button className="secondary-btn" onClick={()=>setRevision(n=>n+1)}><RefreshCw size={15}/>Refresh</button></div>
      {statusError&&<div className="debt-error" role="alert">{statusError}</div>}
      {status?<div className="ml-grid four"><Stat name="Release" value={'v'+status.version}/><Stat name="SQLite" value={status.database==='ready'?'Ready':'Unavailable'} sub={status.indexed_repositories+' indexed repositories'}/><Stat name="ML experiment" value={status.ml_model_ready?'Ready':'Unavailable'} sub={status.synthetic_report_current?'Research report current':'Report missing or stale'}/><Stat name="Frontend" value={status.frontend_built?'Build available':'Dev mode'} sub={CLOUD?'Hosted demo':'Loopback-only deployment'}/></div>:!statusError&&<p>Checking workspace…</p>}
    </section>
    <section className="panel"><div className="debt-head"><div><h2>Generate a repository report</h2><p>Architecture, debt, security and retrieval status for one consistent snapshot.</p></div><BarChart3 size={22}/></div><div className="wr-select"><label className="ml-label">Indexed repository<select disabled={busy||!repo} value={repo?.id??''} onChange={e=>{setChosen(Number(e.target.value));setResult(null);setError('')}}><option value="" disabled>Import a repository first</option>{repos.filter(r=>r.indexed).map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><button className="primary-btn" disabled={!repo||busy} onClick={()=>void generate()}><ClipboardList size={16}/>{busy?'Analyzing snapshot…':'Generate report'}</button></div>
      {error&&<div className="debt-error" role="alert">{error}</div>}
      {!repo&&<p>{CLOUD?'No indexed source. Load a sample or import a public GitHub repository.':'No indexed source. Import a ZIP or public GitHub repository.'}</p>}
      {result&&!visible&&<div className="ml-warning"><AlertTriangle size={17}/><p>Repository selection or snapshot changed. Generate the report again.</p></div>}
    </section>
    {visible&&<ReportContent data={visible} navigate={onNavigate}/>}
  </div>
}

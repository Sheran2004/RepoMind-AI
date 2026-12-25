import { useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import { Activity, AlertTriangle, ArrowRight, BarChart3, BrainCircuit, CheckCircle2, ChevronRight, ClipboardList, Code2, FileCode2, FlaskConical, FolderGit2, GitBranch, LayoutDashboard, Menu, Search, ShieldCheck, Sparkles, UploadCloud, X } from 'lucide-react'
import './index.css'
import {CLOUD} from './cloudMode'
import CloudAccount from './CloudAccount'
import {listSaved, saveSnapshot, deleteSaved, type SavedSnapshot} from './cloudSaved'
import './cloud.css'
import RepositoryInspector from './RepositoryInspector'
import ArchitecturePage from './ArchitecturePage'
import ImpactPage from './ImpactPage'
import DebtPage from './DebtPage'
import SecurityPage from './SecurityPage'
import CodeSearchPage from './CodeSearchPage'
import AssistantPage from './AssistantPage'
import MLRiskPage from './MLRiskPage'
import ResearchPage from './ResearchPage'
import WorkspaceReportPage from './WorkspaceReportPage'

const API = import.meta.env.PROD ? '' : (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8002')

type Finding = { id: number; path: string; line: number; severity: string; message: string }
type Repository = { id: number; name: string; file_count: number; line_count: number; finding_count: number; language_counts: Record<string, number>; created_at: string; findings?: Finding[]; indexed: boolean; source_type: 'zip' | 'github' | 'legacy'; source_url?: string; scanned_at?: string; frameworks?: {name:string;evidence:string}[]; symbol_count?:number; import_count?:number; dependency_count?:number; indexed_file_count?:number; skipped?:Record<string,number>; warnings?:string[]; finding_limit_reached?:boolean }
const navigation = [
  { label: 'Overview', icon: LayoutDashboard },
  { label: 'Repositories', icon: FolderGit2 },
  { label: 'Workspace Report', icon: ClipboardList },
  { label: 'Architecture', icon: GitBranch },
  { label: 'Impact Analysis', icon: Activity },
  { label: 'ML Risk', icon: BarChart3 },
  { label: 'Research Lab', icon: FlaskConical },
  { label: 'Technical Debt', icon: AlertTriangle },
  { label: 'Security', icon: ShieldCheck },
  { label: 'Code Search', icon: Search },
  { label: CLOUD ? 'Evidence Assistant' : 'AI Assistant', icon: BrainCircuit },
]
const fmt = (n: number) => new Intl.NumberFormat().format(n)

function App({onEndSession,endingSession=false}:{onEndSession?:()=>void;endingSession?:boolean}={}) {
  const [page, setPage] = useState('Overview')
  const [repos, setRepos] = useState<Repository[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [selected, setSelected] = useState<Repository | null>(null)
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [job, setJob] = useState('')
  const [githubOpen, setGithubOpen] = useState(false)
  const [githubUrl, setGithubUrl] = useState('')
  const [savedOpen,setSavedOpen] = useState(false)
  const [accountOpen,setAccountOpen] = useState(false)
  const [saved,setSaved] = useState<SavedSnapshot[]>([])
  const replaceRef = useRef<number|null>(null)
  const [error, setError] = useState('')
  const [connected, setConnected] = useState(false)
  const [filter, setFilter] = useState('')
  const [mobileOpen, setMobileOpen] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  async function load() {
    try {
      const response = await axios.get<Repository[]>(`${API}/api/repositories`, { timeout: 5000 })
      setRepos(response.data)
      setConnected(true)
      setError('')
    } catch {
      setConnected(false)
      setError(CLOUD?'Could not load this temporary workspace. Please retry.':'Cannot connect to the local API. Start RepoMind on port 8002 and reload.')
    } finally { setLoading(false) }
  }
  useEffect(() => {
    let active = true
    axios.get<Repository[]>(`${API}/api/repositories`, { timeout: 5000 })
      .then(({ data }) => {
        if (!active) return
        setRepos(data)
        setConnected(true)
        setError('')
      })
      .catch(() => {
        if (!active) return
        setConnected(false)
        setError(CLOUD?'Could not load this temporary workspace. Please retry.':'Cannot connect to the local API. Start RepoMind on port 8002 and reload.')
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])
  useEffect(() => {
    if (selectedId === null) return
    let active = true
    axios.get<Repository>(`${API}/api/repositories/${selectedId}`).then(({ data }) => {if(active)setSelected(data)}).catch(() => {if(active)setError('Unable to load repository details.')})
    return () => {active=false}
  }, [selectedId])

  async function upload(file?: File) {
    const replaceId = replaceRef.current
    replaceRef.current = null
    if (!file) return
    const maxMiB = CLOUD ? 3 : 15
    if (!file.name.toLowerCase().endsWith('.zip') || file.size > maxMiB*1024*1024) { setError(`Choose a .zip archive of at most ${maxMiB} MiB.`); if(fileRef.current)fileRef.current.value=''; return }
    if(CLOUD && !window.confirm('Only upload public source you have permission to analyze. Never upload secrets, credentials or confidential code. Source is temporarily stored on the server. Continue?')) { if(fileRef.current)fileRef.current.value=''; return }
    setUploading(true); setJob('Scanning ZIP'); setError('')
    try {
      const path = replaceId===null ? `${API}/api/repositories/upload` : `${API}/api/repositories/${replaceId}/replace`
      const form = new FormData(); form.append('file', file)
      const { data } = await axios.post<Repository>(path, CLOUD ? file : form, {
        timeout: 60000, ...(CLOUD ? {headers: {'Content-Type':'application/zip','X-RepoMind-Archive-Name':encodeURIComponent(file.name),'X-RepoMind-Public-Source':'1'}} : {})
      })
      await load()
      setSelected(data); setSelectedId(data.id)
      setPage('Repositories')
    } catch (err) {
      const message = axios.isAxiosError(err) ? err.response?.data?.detail : undefined
      setError(typeof message === 'string' ? message : 'Upload failed. Check the backend connection and ZIP size.')
    } finally { setUploading(false); setJob(''); if (fileRef.current) fileRef.current.value = '' }
  }


  function chooseZip(replaceId:number|null=null) { replaceRef.current=replaceId; fileRef.current?.click() }
  function errorText(err:unknown, fallback:string) {
    const detail=axios.isAxiosError(err)?err.response?.data?.detail:undefined
    return typeof detail==='string'?detail:fallback
  }
  async function loadDemo() {
    setUploading(true);setJob('Loading sample repository');setError('')
    try {const {data}=await axios.post<Repository>(API+'/api/cloud/demo',{}, {timeout:60000});await load();setSelected(data);setSelectedId(data.id);setPage('Repositories')}
    catch(err){setError(errorText(err,'Could not load sample repository.'))}
    finally{setUploading(false);setJob('')}
  }
  async function importGitHub() {
    if(!githubUrl.trim())return
    if(CLOUD&&!window.confirm('Import public source into a temporary server workspace? Only import repositories you have permission to analyze and never import secrets.'))return
    setUploading(true);setJob('Downloading and indexing public GitHub repository');setError('')
    try {
      const {data}=await axios.post<Repository>(API+'/api/repositories/github',{url:githubUrl.trim()},{timeout:120000})
      await load();setSelected(data);setSelectedId(data.id);setPage('Repositories');setGithubOpen(false);setGithubUrl('')
    } catch(err){setError(errorText(err,'GitHub import failed. Check the URL and internet connection.'))}
    finally{setUploading(false);setJob('')}
  }
  async function refresh(repo:Repository){
    if(!window.confirm('Download and replace the current source snapshot for '+repo.name+'?'))return
    setUploading(true);setJob('Refreshing GitHub snapshot');setError('')
    try{
      const {data}=await axios.post<Repository>(API+'/api/repositories/'+repo.id+'/refresh',undefined,{timeout:120000})
      await load();setSelected(data);setSelectedId(data.id)
    }catch(err){setError(errorText(err,'Could not refresh repository. The previous snapshot is unchanged.'))}
    finally{setUploading(false);setJob('')}
  }
  async function showSaved(){
    setError('')
    try{setSaved(await listSaved());setSavedOpen(true)}
    catch(err){setError(err instanceof Error?err.message:'Browser storage unavailable.')}
  }
  async function rememberSnapshot(repo:Repository){
    if(!window.confirm('Save an indexed public-source copy on this browser/device beyond the temporary workspace? It is not encrypted, not an account backup, and may be cleared by your browser. Never save secrets or confidential code. Continue?'))return
    setUploading(true);setJob('Saving public snapshot in this browser');setError('')
    try {
      const {data}=await axios.get<Blob>(API+'/api/repositories/'+repo.id+'/snapshot.zip',{responseType:'blob',timeout:30000})
      await saveSnapshot(repo.name,data)
      await showSaved()
    }catch(err){setError(err instanceof Error?err.message:'Could not save browser copy.')}
    finally{setUploading(false);setJob('')}
  }
  async function removeSaved(id:string){
    if(!window.confirm('Delete this saved browser copy?'))return
    try{await deleteSaved(id);await showSaved()}
    catch(err){setError(err instanceof Error?err.message:'Could not delete browser copy.')}
  }
  async function restoreSaved(copy:SavedSnapshot){
    replaceRef.current=null
    const filename=copy.name.replace(/[^a-zA-Z0-9_.-]+/g,'_').slice(0,100)+'-indexed.zip'
    await upload(new File([copy.archive],filename,{type:'application/zip'}))
  }
  async function exportSnapshot(repo:Repository){
    if(!window.confirm('Download the currently indexed public source files as a ZIP? It excludes skipped files and does not include reports, account data or the original archive. Keep the exported copy safe.'))return
    setUploading(true);setJob('Preparing indexed snapshot');setError('')
    try {
      const {data}=await axios.get<Blob>(API+'/api/repositories/'+repo.id+'/snapshot.zip',{responseType:'blob',timeout:30000})
      const url=URL.createObjectURL(data)
      const a=document.createElement('a')
      a.href=url
      a.download=repo.name.replace(/[^a-zA-Z0-9_.-]+/g,'_').slice(0,100)+'-indexed.zip'
      a.click()
      window.setTimeout(()=>URL.revokeObjectURL(url),1000)
    }catch(err){setError(errorText(err,'Could not download this indexed snapshot.'))}
    finally{setUploading(false);setJob('')}
  }
  async function remove(repo:Repository){
    if(!window.confirm('Delete '+repo.name+' and its indexed data? This cannot be undone.'))return
    setUploading(true);setJob('Deleting repository');setError('')
    try{
      await axios.delete(API+'/api/repositories/'+repo.id)
      setSelected(null);setSelectedId(null);await load()
    }catch(err){setError(errorText(err,'Could not delete repository.'))}
    finally{setUploading(false);setJob('')}
  }

  const fileCount = repos.reduce((n, r) => n + r.file_count, 0)
  const lineCount = repos.reduce((n, r) => n + r.line_count, 0)
  const findingCount = repos.reduce((n, r) => n + r.finding_count, 0)
  const languageCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    repos.forEach(r => Object.entries(r.language_counts).forEach(([language, count]) => { counts[language] = (counts[language] || 0) + count }))
    return Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 6)
  }, [repos])
  const filtered = repos.filter(r => r.name.toLowerCase().includes(filter.toLowerCase()))
  const placeholder = !['Overview', 'Repositories'].includes(page)
  function navigate(next: string) { setPage(next); setMobileOpen(false) }
  return (
    <div className="shell">
      <aside className={`sidebar ${mobileOpen ? 'open' : ''}`}>
        <div className="brand"><span className="brand-mark"><BrainCircuit size={23} /></span><span>RepoMind <strong>AI</strong><small>REPOSITORY INTELLIGENCE</small></span><button className="mobile-close icon-btn" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={18}/></button></div>
        <div className="nav-label">WORKSPACE</div>
        <nav aria-label="Main navigation">{navigation.map(({ label, icon: Icon }) => <button key={label} className={`nav-link ${page === label ? 'active' : ''}`} onClick={() => navigate(label)}><Icon size={18}/>{label}{page === label && <ChevronRight size={15} className="nav-chevron" />}</button>)}</nav>
        <div className="sidebar-bottom"><div className="sidebar-illustration"><Sparkles size={18}/><strong>Engineering intelligence</strong><span>{CLOUD?'Public GitHub repositories, public ZIP archives or built-in sample.':'Import a public GitHub repository or ZIP.'}</span></div><div className="server-state"><span className={`status-dot ${connected ? 'online' : ''}`}/>{connected ? 'Backend connected' : 'Backend disconnected'}</div></div>
      </aside>
      <div className="workspace">
        <header className="topbar"><button className="mobile-menu icon-btn" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={20}/></button><div className="crumb">Workspace <ChevronRight size={14}/> <strong>{page}</strong></div><div className="top-actions"><span className="version-tag">{CLOUD?'v1.4.0 · CLOUD DEMO':'v1.0 · LOCAL'}</span>{CLOUD?<button className="secondary-btn cloud-end" disabled={uploading||endingSession} onClick={onEndSession}>End workspace</button>:<span className="avatar">R</span>}</div></header>
        <main className="main">
          {CLOUD&&<div className="cloud-banner"><ShieldCheck size={19}/><span>Temporary, public-source workspace · two repositories · 30 minutes. Public ZIPs up to 3 MiB. Optional invited sample-only AI beta. Save indexed ZIPs to your browser or (if enabled) your cloud account; export reports before ending your session.</span></div>}{error && <div className="alert" role="alert"><AlertTriangle size={17}/><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss error"><X size={16}/></button></div>}
          <div className="page-heading"><div><div className="eyebrow">REPOSITORY INTELLIGENCE PLATFORM</div><h1>{page === 'Overview' ? 'Your engineering overview' : page}</h1><p>{page === 'Overview' ? 'See what your codebase looks like, in one place.' : page === 'Repositories' ? 'Import, index and inspect source code without executing it.' : page === 'Workspace Report' ? 'Generate a unified static review for one indexed snapshot.' : page === 'Architecture' ? 'Understand file and folder dependency relationships.' : page === 'Impact Analysis' ? 'Simulate the potential effects of a source code change.' : page === 'Technical Debt' ? 'Prioritize maintainability and architectural review using static evidence.' : page === 'Security' ? 'Review potentially unsafe code and declared dependencies.' : page === 'Code Search' ? (CLOUD?'Retrieve relevant code using lexical or optional browser semantic search.':'Retrieve relevant code using lexical or local semantic search.') : page === 'ML Risk' ? 'Explore learned review scores using a synthetic graph experiment.' : page === 'Research Lab' ? (CLOUD?'Compare research methods on synthetic experiments.':'Compare research methods and collect evidence-backed outcomes.') : CLOUD?'Retrieve source evidence without generated answers.':'Ask repository questions with local generation and source evidence.'}</p></div><div className="import-actions"><button className="secondary-btn" onClick={()=>setGithubOpen(!githubOpen)} disabled={uploading||(CLOUD&&repos.length>=2)}><GitBranch size={17}/>Import GitHub</button>{CLOUD&&<button className="secondary-btn" onClick={()=>setAccountOpen(!accountOpen)} disabled={uploading}>Cloud account</button>}{CLOUD&&<button className="secondary-btn" onClick={()=>savedOpen?setSavedOpen(false):void showSaved()} disabled={uploading}>Saved copies</button>}{CLOUD&&<button className="secondary-btn" onClick={()=>void loadDemo()} disabled={uploading||repos.length>=2}><Sparkles size={17}/>Load sample</button>}<button className="primary-btn" onClick={()=>chooseZip()} disabled={uploading||(CLOUD&&repos.length>=2)}><UploadCloud size={17}/>Import ZIP</button></div><input ref={fileRef} type="file" accept=".zip,application/zip" hidden onChange={event => void upload(event.target.files?.[0])}/></div>
          {CLOUD&&accountOpen&&<CloudAccount repos={repos} onRestore={load} close={()=>setAccountOpen(false)} onEnd={onEndSession} locked={uploading||endingSession}/>}
          {CLOUD&&savedOpen&&<section className="panel"><div className="panel-head"><div><h2>Saved on this browser</h2><p>Up to 2 indexed public-source copies. Restore rescans the ZIP in a new temporary workspace. Copies are device-local, not encrypted, and may disappear if browser storage is cleared.</p></div><button className="icon-btn" onClick={()=>setSavedOpen(false)} aria-label="Close saved copies"><X size={18}/></button></div>{saved.length===0?<p>No saved source copies yet. Use Save to browser from repository details.</p>:saved.map(copy=><div key={copy.id} className="repo-management"><span><strong>{copy.name}</strong><small> · {(copy.archive.size/1024).toFixed(1)} KiB · {new Date(copy.savedAt).toLocaleString()}</small></span><div className="management-buttons"><button className="secondary-btn" onClick={()=>void restoreSaved(copy)} disabled={uploading||repos.length>=2}>Restore ZIP</button><button className="danger-btn" onClick={()=>void removeSaved(copy.id)} disabled={uploading}>Delete saved copy</button></div></div>)}</section>}
          {githubOpen&&<form className="panel github-form" onSubmit={e=>{e.preventDefault();void importGitHub()}}><div><h2>Import from GitHub</h2><p>{CLOUD?'Public default branch · archive 3 MiB max · 400 entries · 25,000 source lines.':'Public repository, default branch. ZIP limit: 15 MiB.'}</p></div><div className="github-input"><input type="url" placeholder="https://github.com/owner/repository" aria-label="Public GitHub repository URL" value={githubUrl} onChange={e=>setGithubUrl(e.target.value)} disabled={uploading} required/><button className="primary-btn" disabled={uploading}>Index repository</button><button className="icon-btn" type="button" disabled={uploading} onClick={()=>setGithubOpen(false)} aria-label="Close GitHub import"><X size={18}/></button></div></form>}
          {uploading&&<div className="job-status" role="status"><span className="spinner"/>{job}… Please wait.</div>}
          {page==='Workspace Report' ? <WorkspaceReportPage api={API} repos={repos} initialRepoId={selectedId} onNavigate={(next,id)=>{if(selectedId!==id)setSelected(null);setSelectedId(id);navigate(CLOUD&&next==='AI Assistant'?'Evidence Assistant':next)}}/> : page==='Architecture' ? <ArchitecturePage api={API} repos={repos} initialRepoId={selectedId} onBrowse={id=>{if(selectedId!==id)setSelected(null);setSelectedId(id);setPage('Repositories')}}/> : page==='Impact Analysis' ? <ImpactPage api={API} repos={repos} initialRepoId={selectedId} onBrowse={id=>{if(selectedId!==id)setSelected(null);setSelectedId(id);setPage('Repositories')}}/> : page==='ML Risk' ? <MLRiskPage api={API} repos={repos} initialRepoId={selectedId} onImpact={id=>{if(selectedId!==id)setSelected(null);setSelectedId(id);setPage('Impact Analysis')}}/> : page==='Research Lab' ? <ResearchPage api={API} repos={repos} initialRepoId={selectedId}/> : page==='Technical Debt' ? <DebtPage api={API} repos={repos} initialRepoId={selectedId} onBrowse={id=>{if(selectedId!==id)setSelected(null);setSelectedId(id);setPage('Repositories')}}/> : page==='Security' ? <SecurityPage api={API} repos={repos} initialRepoId={selectedId}/> : page==='Code Search' ? <CodeSearchPage api={API} repos={repos} initialRepoId={selectedId} onBrowse={id=>{if(selectedId!==id)setSelected(null);setSelectedId(id);setPage('Repositories')}}/> : (page==='AI Assistant'||page==='Evidence Assistant') ? <AssistantPage api={API} repos={repos} initialRepoId={selectedId} onSearch={id=>{if(selectedId!==id)setSelected(null);setSelectedId(id);setPage('Code Search')}}/> : placeholder ? <div className="planned"><div className="planned-icon"><Code2 size={30}/></div><h2>{page} is on the roadmap</h2><p>This release supports repository indexing, architecture graphs, change impact simulation, technical debt review, offline security scanning and code retrieval. We will implement {page.toLowerCase()} with real analysis in a later milestone.</p><button className="secondary-btn" onClick={() => navigate('Repositories')}>View repositories <ArrowRight size={16}/></button></div> : <>
            <div className="stat-grid"><Stat title="Repositories" value={fmt(repos.length)} icon={FolderGit2} tone="blue" helper="Imported source archives"/><Stat title="Source files" value={fmt(fileCount)} icon={FileCode2} tone="purple" helper="Recognized code files"/><Stat title="Lines of code" value={fmt(lineCount)} icon={Code2} tone="green" helper="Scanned source lines"/><Stat title="Heuristic findings" value={fmt(findingCount)} icon={AlertTriangle} tone="orange" helper="Review, not confirmed defects"/></div>
            <div className="content-grid"><section className="panel repositories-panel"><div className="panel-head"><div><h2>{page === 'Overview' ? 'Recent repositories' : 'Your repositories'}</h2><p>Import an archive to start your first code scan.</p></div><button className="plain-link" onClick={() => navigate('Repositories')}>View all <ArrowRight size={15}/></button></div>{page === 'Repositories' && <div className="search"><Search size={17}/><input value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Search repositories..." aria-label="Search repositories"/></div>}
              {loading ? <div className="empty">Loading repositories...</div> : filtered.length ? <div className="repo-list">{filtered.map(repo => <button className={`repo-row ${selectedId===repo.id ? 'selected' : ''}`} key={repo.id} disabled={uploading} onClick={()=>{if(selectedId!==repo.id)setSelected(null);setSelectedId(repo.id);setPage('Repositories')}}><span className="repo-icon"><FolderGit2 size={19}/></span><span className="repo-copy"><strong>{repo.name}</strong><small>{fmt(repo.file_count)} files · {fmt(repo.line_count)} lines · {new Date(repo.created_at).toLocaleDateString()}</small></span><span className="finding-pill">{repo.finding_count} findings</span><ChevronRight size={17}/></button>)}</div> : <div className="empty"><FolderGit2 size={31}/><strong>No repositories yet</strong><span>{CLOUD?'Load the sample or import a small public GitHub repository or ZIP.':'Upload a ZIP of any codebase to see its first analysis.'}</span><button className="secondary-btn" onClick={()=>CLOUD?void loadDemo():chooseZip()} disabled={uploading}>{CLOUD?'Load sample repository':'Import first repository'} <ArrowRight size={16}/></button></div>}</section>
              <section className="panel"><div className="panel-head"><div><h2>Language breakdown</h2><p>By recognized source file count</p></div><BarChart3 size={19} className="muted-icon"/></div>{languageCounts.length ? <div className="languages">{languageCounts.map(([name,count],index)=><div className="lang" key={name}><div className="lang-row"><span>{name}</span><strong>{count} files</strong></div><div className="bar-track"><span style={{width:`${100*count/languageCounts[0][1]}%`,background:['#7b7ff6','#28bca5','#e6a157','#51a1e8','#cd79ba','#8ba5c3'][index]}}/></div></div>)}</div> : <div className="empty small"><BarChart3 size={30}/><span>Language distribution will appear after your first scan.</span></div>}</section></div>
            {selected && selected.id===selectedId && page==='Repositories' && <section className="panel detail-panel"><div className="panel-head"><div><div className="eyebrow">REPOSITORY DETAILS</div><h2>{selected.name}</h2><p>{selected.file_count} source files · {selected.line_count} lines · {selected.finding_count} heuristic findings</p></div><button className="icon-btn" onClick={()=>{setSelectedId(null);setSelected(null)}} aria-label="Close repository details"><X size={18}/></button></div><div className="detail-languages">{Object.entries(selected.language_counts).map(([language, count])=><span key={language} className="language-chip">{language}: {count}</span>)}</div><div className="repo-management"><span className="language-chip">{selected.source_type==='legacy'?'Phase 1 metadata':selected.source_type==='github'?'GitHub snapshot':'ZIP snapshot'}</span>{selected.source_url&&<a href={selected.source_url} target="_blank" rel="noreferrer">View on GitHub</a>}<div className="management-buttons">{selected.source_type==='github'&&<button className="secondary-btn" onClick={()=>void refresh(selected)} disabled={uploading}>Refresh GitHub</button>}<button className="secondary-btn" onClick={()=>{if(!selected.indexed||window.confirm('Replace this repository with the selected ZIP?'))chooseZip(selected.id)}} disabled={uploading}>{selected.indexed?'Replace ZIP':'Index original ZIP'}</button>{CLOUD&&selected.indexed&&<><button className="secondary-btn" onClick={()=>void exportSnapshot(selected)} disabled={uploading}>Download indexed ZIP</button><button className="secondary-btn" onClick={()=>void rememberSnapshot(selected)} disabled={uploading}>Save to browser</button></>}<button className="danger-btn" onClick={()=>void remove(selected)} disabled={uploading}>Delete</button></div></div>
              {selected.indexed?<><div className="mini-metrics"><div><span>Indexed files</span><strong>{selected.indexed_file_count??0}</strong></div><div><span>Symbols</span><strong>{selected.symbol_count??0}</strong></div><div><span>Imports</span><strong>{selected.import_count??0}</strong></div><div><span>Local links</span><strong>{selected.dependency_count??0}</strong></div></div><h3>Detected technologies</h3><div className="detail-languages">{selected.frameworks?.length?selected.frameworks.map(f=><span className="language-chip" key={f.name} title={'Evidence: '+f.evidence}>{f.name} · {f.evidence}</span>):<span className="muted">No supported framework detected.</span>}</div>{selected.skipped&&Object.keys(selected.skipped).length>0&&<p className="muted">Skipped entries: {Object.entries(selected.skipped).map(([reason,count])=>count+' '+reason).join(', ')}</p>}{!!selected.warnings?.length&&<details className="scan-warnings"><summary>Analysis warnings ({selected.warnings.length})</summary>{selected.warnings.map((warning,i)=><p key={i}>{warning}</p>)}</details>}</>:<div className="legacy-note">This record was imported before source indexing. Choose Index original ZIP to enable source browsing while keeping this repository ID.</div>}<h3>Source-level findings</h3>{selected.findings?.length ? <div className="findings">{selected.findings.map(f=><div className="finding" key={f.id}><span className={`severity ${f.severity}`}>{f.severity}</span><span><strong>{f.message}</strong><small>{f.path}:{f.line}</small></span></div>)}</div> : <div className="no-findings"><CheckCircle2 size={18}/>No findings from the current basic rules. This does not establish that the code is defect-free.</div>}</section>}
            {selected && selected.id===selectedId && page==='Repositories' && selected.indexed && <RepositoryInspector key={selected.id+'-'+selected.scanned_at} api={API} repoId={selected.id} revision={selected.scanned_at||''}/>}
            <div className="footer-note"><ShieldCheck size={15}/> {CLOUD?'Static scans only. Source text and metadata are held in this temporary server workspace. Do not import secrets.':'Static scans only. Source text and metadata are saved in local SQLite. Do not import archives containing secrets.'}</div>
          </>}
        </main>
      </div>
    </div>
  )
}

function Stat({title,value,icon:Icon,tone,helper}:{title:string,value:string,icon:typeof FolderGit2,tone:string,helper:string}) { return <div className="stat-card"><div className="stat-top"><span>{title}</span><span className={`stat-icon ${tone}`}><Icon size={19}/></span></div><div className="stat-value">{value}</div><div className="stat-helper">{helper}</div></div> }
export default App

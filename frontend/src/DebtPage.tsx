import { useEffect, useState } from 'react'
import axios from 'axios'
import { AlertTriangle, ArrowRight, Code2, Download, FileCode2, RefreshCw, Search, ShieldCheck, X } from 'lucide-react'
import './debt.css'

type RepoOption={id:number;name:string;indexed:boolean;scanned_at?:string}
type Profile='balanced'|'strict'
type Severity='high'|'medium'|'low'|'info'
type Finding={id:string;rule:string;title:string;category:string;severity:Severity;points:number;review_minutes:number;file_id:number;path:string;language:string;line:number;end_line:number;detail:string;evidence_lines:number[];related:{path:string;line?:number;symbol?:string}[];symbol?:string|null;group?:string|null;recommendation:string}
type Metric={source_files:number;source_lines:number;python_parsed_files:number;python_skipped_files:number;python_functions_analyzed:number;python_functions_capped:boolean;finding_count:number;returned_findings:number;high_priority:number;files_with_signals:number;weighted_points:number;points_per_kloc:number|null;estimated_review_minutes:number;duplicate_groups:number;cycle_groups:number}
type FunctionMetric={file_id:number;path:string;symbol:string;line:number;end_line:number;complexity:number;nesting:number;parameter_count:number;lines:number;statements:number}
type Report={repository_id:number;repository_name:string;scanned_at:string;profile:Profile;method_version:string;thresholds:Record<string,number>;metrics:Metric;severity_counts:Record<Severity,number>;category_counts:{name:string;count:number}[];rules:{id:string;title:string;category:string;severity:Severity;review_minutes:number;count:number}[];findings:Finding[];hotspots:{path:string;findings:number;weighted_points:number;high_priority:number;review_minutes:number}[];functions:FunctionMetric[];duplicate_groups:{id:string;size:number;members:{path:string;line:number;symbol:string}[]}[];warnings:string[];warning_count:number;limitations:string[];index_warnings:string[];skipped:Record<string,number>}
const priorities:Severity[]=['high','medium','low','info']
const pageSize=25
const fmt=(n:number)=>n.toLocaleString()
const effort=(n:number)=>n>=60?Math.floor(n/60)+'h '+n%60+'m':n+' min'
const safeName=(n:string)=>n.replace(/[^\w.-]+/g,'_')||'repository'
function download(content:string,type:string,name:string){
  const url=URL.createObjectURL(new Blob([content],{type}));const a=document.createElement('a')
  a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function csvCell(value:string|number){let s=String(value);if(/^\s*[=+\-@]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'}
function exportCsv(report:Report){
  const header=['Priority','Rule','Category','File','Line','End line','Symbol','Points','Review minutes','Evidence','Recommendation']
  const rows=report.findings.map(f=>[f.severity,f.rule,f.category,f.path,f.line,f.end_line,f.symbol||'',f.points,f.review_minutes,f.detail,f.recommendation])
  download([header,...rows].map(row=>row.map(csvCell).join(',')).join('\r\n'),'text/csv;charset=utf-8',safeName(report.repository_name)+'-debt-'+report.profile+'.csv')
}
function SeverityBadge({severity}:{severity:Severity}){return <span className={'debt-badge debt-'+severity}>{severity}</span>}
function SourceEvidence({api,repoId,finding}:{api:string;repoId:number;finding:Finding}){
  const [source,setSource]=useState<string|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    const controller=new AbortController()
    axios.get<{path:string;content:string}>(api+'/api/repositories/'+repoId+'/files/'+finding.file_id,{signal:controller.signal,timeout:10000})
      .then(({data})=>{if(!controller.signal.aborted){if(data.path!==finding.path)setError('Snapshot changed. Run the scan again.');else setSource(data.content)}})
      .catch(()=>{if(!controller.signal.aborted)setError('Source preview unavailable. Reload the report.')})
    return ()=>controller.abort()
  },[api,repoId,finding.file_id,finding.path])
  if(error)return <p className="debt-error">{error}</p>
  if(source===null)return <p className="debt-muted">Loading source evidence…</p>
  const lines=source.split(/\r?\n/),start=Math.max(1,finding.line-3),end=Math.min(lines.length,Math.max(finding.line+5,Math.min(finding.end_line,finding.line+16)))
  return <><p className="debt-muted">Current indexed source · lines {start}–{end}. Reload scan after snapshot changes.</p><div className="debt-source">{lines.slice(start-1,end).map((line,i)=><div key={start+i} className={finding.evidence_lines.includes(start+i)?'debt-highlight':''}><span>{start+i}</span><code>{line||' '}</code></div>)}</div></>
}
function FindingDetail({api,report,finding,onClose}:{api:string;report:Report;finding:Finding;onClose:()=>void}){
  return <section className="panel debt-detail"><div className="debt-head"><div><SeverityBadge severity={finding.severity}/><h2>{finding.title}</h2><p>{finding.path}:{finding.line}{finding.end_line!==finding.line?'–'+finding.end_line:''}</p></div><button className="icon-btn" onClick={onClose} aria-label="Close finding"><X size={18}/></button></div>
    <div className="debt-detail-meta"><span>{finding.category}</span><span>{finding.points} review points</span><span>{finding.review_minutes} min review estimate</span>{finding.symbol&&<span>{finding.symbol}()</span>}</div>
    <h3>Why this was flagged</h3><p>{finding.detail}</p><h3>Source evidence</h3><SourceEvidence key={finding.id} api={api} repoId={report.repository_id} finding={finding}/>
    {!!finding.related.length&&<><h3>Related files</h3><ul className="debt-related">{finding.related.map((r,i)=><li key={i}>{r.path}{r.line?':'+r.line:''}{r.symbol?' · '+r.symbol:''}</li>)}</ul></>}
    <div className="debt-recommend"><ShieldCheck size={19}/><div><strong>Recommended review</strong><p>{finding.recommendation}</p></div></div>
  </section>
}
function DebtReport({api,report}:{api:string;report:Report}){
  const m=report.metrics
  const [search,setSearch]=useState('')
  const [severity,setSeverity]=useState('')
  const [category,setCategory]=useState('')
  const [rule,setRule]=useState('')
  const [page,setPage]=useState(0)
  const [selected,setSelected]=useState<string|null>(null)
  const [tab,setTab]=useState<'findings'|'functions'|'duplicates'>('findings')
  const filtered=report.findings.filter(f=>(!severity||f.severity===severity)&&(!category||f.category===category)&&(!rule||f.rule===rule)&&[f.path,f.title,f.detail,f.symbol||''].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  const finding=report.findings.find(f=>f.id===selected)
  const setPath=(path:string)=>{setSearch(path);setSeverity('');setCategory('');setRule('');setPage(0);setSelected(null);setTab('findings')}
  const reset=()=>{setSearch('');setSeverity('');setCategory('');setRule('');setPage(0);setSelected(null)}
  const stats=[['Review signals',fmt(m.finding_count),'Static candidates'],['High priority',fmt(m.high_priority),'Review first'],['Files flagged',fmt(m.files_with_signals),m.source_files+' indexed source files'],['Weighted points',fmt(m.weighted_points),'1 / 2 / 4 / 8 weights'],['Review estimate',effort(m.estimated_review_minutes),'Fixed estimate, not actual time'],['Duplicate groups',fmt(m.duplicate_groups),'Exact Python AST bodies']]
  return <>
    <div className="debt-heading"><div><h2>Technical debt report</h2><p>{report.repository_name} · {report.profile} profile · indexed snapshot {new Date(report.scanned_at).toLocaleString()}</p></div><div className="debt-actions"><button className="secondary-btn" onClick={()=>download(JSON.stringify(report,null,2),'application/json',safeName(report.repository_name)+'-debt-'+report.profile+'.json')}><Download size={16}/>Export JSON</button><button className="secondary-btn" onClick={()=>exportCsv(report)}><Download size={16}/>Export CSV</button></div></div>
    <div className="debt-stats">{stats.map(([label,value,help],i)=><div className="debt-stat" key={label}><span>{label}</span><strong className={i===1&&m.high_priority?'debt-text-high':''}>{value}</strong><small>{help}</small></div>)}</div>
    {(report.warning_count>0||report.index_warnings.length>0||m.returned_findings<m.finding_count)&&<section className="panel debt-warnings"><AlertTriangle size={20}/><div><strong>Analysis coverage warnings</strong><ul>{[...report.warnings,...report.index_warnings].map((w,i)=><li key={i}>{w}</li>)}</ul>{report.warning_count>report.warnings.length&&<p>Additional warnings omitted.</p>}</div></section>}
    <div className="debt-two">
      <section className="panel"><div className="debt-head"><div><h2>Priority distribution</h2><p>Click a priority to filter the findings.</p></div><AlertTriangle size={21}/></div>{priorities.map(s=><button className="debt-bar-row" key={s} onClick={()=>{reset();setSeverity(s);setTab('findings')}}><SeverityBadge severity={s}/><span className="debt-track"><span className={'debt-fill debt-fill-'+s} style={{width:(m.finding_count?report.severity_counts[s]/m.finding_count*100:0)+'%'}}/></span><strong>{report.severity_counts[s]}</strong></button>)}</section>
      <section className="panel"><div className="debt-head"><div><h2>Debt categories</h2><p>Signals by analysis rule family.</p></div><Code2 size={21}/></div>{report.category_counts.length?report.category_counts.map(c=><button className="debt-bar-row" key={c.name} onClick={()=>{reset();setCategory(c.name);setTab('findings')}}><span>{c.name}</span><span className="debt-track"><span className="debt-fill" style={{width:(m.finding_count?c.count/m.finding_count*100:0)+'%'}}/></span><strong>{c.count}</strong></button>):<div className="debt-empty">No signals detected by these rules.</div>}</section>
    </div>
    <section className="panel"><div className="debt-head"><div><h2>Refactoring hotspots</h2><p>Top files ranked by weighted review points. High coupling can be normal.</p></div><FileCode2 size={21}/></div>{report.hotspots.length?<div className="debt-hotspots">{report.hotspots.map(h=><button key={h.path} onClick={()=>setPath(h.path)}><div><strong>{h.path}</strong><small>{h.findings} signals · {h.high_priority} high · {effort(h.review_minutes)} review estimate</small></div><span>{h.weighted_points} pts <ArrowRight size={15}/></span></button>)}</div>:<div className="debt-empty">No hotspots in this scan.</div>}</section>
    <section className="panel"><div className="debt-head"><div><h2>Code review explorer</h2><p>Inspect source-level evidence and recommendations.</p></div></div>
      <div className="debt-tabs" role="tablist" aria-label="Debt explorer">{([['findings','Findings ('+m.finding_count+')'],['functions','Python functions'],['duplicates','Duplicate groups']] as const).map(([id,label])=><button type="button" role="tab" aria-selected={tab===id} key={id} className={tab===id?'active':''} onClick={()=>setTab(id)}>{label}</button>)}</div>
      {tab==='findings'?<>
        <div className="debt-filters"><label className="debt-search"><Search size={17}/><input aria-label="Search findings" placeholder="Search file, rule or symbol..." value={search} onChange={e=>{setSearch(e.target.value);setPage(0)}}/></label><select aria-label="Priority" value={severity} onChange={e=>{setSeverity(e.target.value);setPage(0)}}><option value="">All priorities</option>{priorities.map(s=><option key={s} value={s}>{s}</option>)}</select><select aria-label="Category" value={category} onChange={e=>{setCategory(e.target.value);setPage(0)}}><option value="">All categories</option>{report.category_counts.map(c=><option key={c.name}>{c.name}</option>)}</select><select aria-label="Rule" value={rule} onChange={e=>{setRule(e.target.value);setPage(0)}}><option value="">All rules</option>{report.rules.filter(r=>r.count>0).map(r=><option value={r.id} key={r.id}>{r.title}</option>)}</select><button className="plain-link" onClick={reset}>Reset</button></div>
        <div className="debt-table-wrap"><table className="debt-table"><thead><tr><th>Priority</th><th>Finding</th><th>Source</th><th>Points</th><th>Review</th></tr></thead><tbody>{filtered.slice(page*pageSize,(page+1)*pageSize).map(f=><tr key={f.id} className={selected===f.id?'picked':''}><td><SeverityBadge severity={f.severity}/></td><td><strong>{f.title}</strong><small>{f.category}{f.symbol?' · '+f.symbol:''}</small></td><td>{f.path}<small>Line {f.line}{f.end_line!==f.line?'–'+f.end_line:''}</small></td><td>{f.points}</td><td><button className="plain-link" onClick={()=>setSelected(f.id)}>Inspect <ArrowRight size={14}/></button></td></tr>)}</tbody></table>{!filtered.length&&<div className="debt-empty">No matching findings.</div>}</div>
        <div className="debt-pagination"><button className="secondary-btn" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>{filtered.length?page*pageSize+1:0}–{Math.min((page+1)*pageSize,filtered.length)} of {filtered.length} returned findings</span><button className="secondary-btn" disabled={(page+1)*pageSize>=filtered.length} onClick={()=>setPage(p=>p+1)}>Next</button></div>
        {finding&&<FindingDetail key={finding.id} api={api} report={report} finding={finding} onClose={()=>setSelected(null)}/>}
      </>:tab==='functions'?<><p className="debt-muted">Top {report.functions.length} of {m.python_functions_analyzed} analyzed functions, sorted by approximate cyclomatic complexity.</p><div className="debt-table-wrap"><table className="debt-table"><thead><tr><th>Function / source</th><th>Complexity</th><th>Nesting</th><th>Parameters</th><th>Lines</th></tr></thead><tbody>{report.functions.map(f=><tr key={f.path+':'+f.line+':'+f.symbol}><td><strong>{f.symbol}()</strong><small>{f.path}:{f.line}</small></td><td>{f.complexity}</td><td>{f.nesting}</td><td>{f.parameter_count}</td><td>{f.lines}</td></tr>)}</tbody></table>{!report.functions.length&&<div className="debt-empty">No successfully analyzed Python functions.</div>}</div></>:<><p className="debt-muted">Identical body and parameter syntax, not semantic equivalence. Review before extracting a helper.</p>{report.duplicate_groups.length?report.duplicate_groups.map(g=><div className="debt-duplicate" key={g.id}><strong>{g.size} matching functions</strong>{g.members.map((f,i)=><button className="plain-link" key={i} onClick={()=>{setPath(f.path);setRule('duplicate-function')}}>{f.path}:{f.line} · {f.symbol} <ArrowRight size={14}/></button>)}{g.size>g.members.length&&<small>More members are omitted from this group preview.</small>}</div>):<div className="debt-empty">No identical function groups found.</div>}</>}
    </section>
    <section className="panel"><div className="debt-head"><div><h2>Analysis coverage and rules</h2><p>{report.method_version} · {m.source_files} source files · {fmt(m.source_lines)} lines · {m.python_parsed_files} parsed Python files · {m.python_skipped_files} Python parse skips</p></div><ShieldCheck size={22}/></div><div className="debt-coverage"><div><strong>{m.points_per_kloc??'N/A'}</strong><span>Weighted points / 1,000 lines</span></div><div><strong>{m.cycle_groups}</strong><span>Resolved circular groups</span></div><div><strong>{m.python_functions_analyzed}</strong><span>Analyzed Python functions</span></div></div><details className="debt-details"><summary>Profile thresholds and rule counts</summary><div className="debt-thresholds">{Object.entries(report.thresholds).map(([k,v])=><span key={k}>{k.replace(/_/g,' ')} <strong>{v}</strong></span>)}</div><div className="debt-table-wrap"><table className="debt-table"><thead><tr><th>Rule</th><th>Priority</th><th>Count</th><th>Review minutes / signal</th></tr></thead><tbody>{report.rules.map(r=><tr key={r.id}><td>{r.title}</td><td><SeverityBadge severity={r.severity}/></td><td>{r.count}</td><td>{r.review_minutes}</td></tr>)}</tbody></table></div></details><details className="debt-details" open><summary>Interpretation and limitations</summary><ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>{Object.keys(report.skipped).length>0&&<p className="debt-muted">Index omissions: {Object.entries(report.skipped).map(([k,v])=>k+' '+v).join(' · ')}</p>}</details></section>
  </>
}
function DebtLoader({api,repoId,profile}:{api:string;repoId:number;profile:Profile}){
  const [report,setReport]=useState<Report|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    const controller=new AbortController()
    axios.get<Report>(api+'/api/repositories/'+repoId+'/technical-debt',{params:{profile},signal:controller.signal,timeout:120000})
      .then(({data})=>{if(!controller.signal.aborted)setReport(data)})
      .catch(err=>{if(!controller.signal.aborted){const detail=axios.isAxiosError(err)?err.response?.data?.detail:undefined;setError(typeof detail==='string'?detail:'Technical debt analysis failed. Check the backend and click Run scan again.')}})
    return ()=>controller.abort()
  },[api,repoId,profile])
  return error?<div className="panel debt-error" role="alert"><AlertTriangle size={18}/>{error}</div>:report?<DebtReport api={api} report={report}/>:<div className="panel debt-empty" role="status">Analyzing indexed source and import relationships…</div>
}
export default function DebtPage({api,repos,initialRepoId,onBrowse}:{api:string;repos:RepoOption[];initialRepoId:number|null;onBrowse:(id:number)=>void}){
  const [chosenId,setChosenId]=useState<number|null>(initialRepoId)
  const [profile,setProfile]=useState<Profile>('balanced')
  const [revision,setRevision]=useState(0)
  const options=repos.filter(r=>r.indexed)
  const repo=options.find(r=>r.id===chosenId)||options[0]
  return <div className="debt-page">
    <section className="panel debt-controls"><div><h2>Repository technical debt</h2><p>Identify maintainability, complexity, duplication and architectural review signals.</p></div><div className="debt-actions"><label>Repository<select value={repo?.id??''} aria-label="Repository" onChange={e=>setChosenId(Number(e.target.value))} disabled={!options.length}><option value="" disabled>Select repository</option>{options.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><label>Rule profile<select value={profile} onChange={e=>setProfile(e.target.value as Profile)}><option value="balanced">Balanced</option><option value="strict">Strict</option></select></label><button className="primary-btn" disabled={!repo} onClick={()=>setRevision(r=>r+1)}><RefreshCw size={16}/>Run scan</button>{repo&&<button className="secondary-btn" onClick={()=>onBrowse(repo.id)}>Browse repository</button>}</div><p className="debt-muted">Read-only analysis · {profile==='balanced'?'Balanced thresholds for general review.':'Lower size, complexity and coupling thresholds for closer review.'} · No AI API required.</p></section>
    {repo?<DebtLoader key={repo.id+':'+profile+':'+revision+':'+(repo.scanned_at||'')} api={api} repoId={repo.id} profile={profile}/>:<div className="panel debt-empty">Import a ZIP or public GitHub repository to create an indexed source snapshot.</div>}
  </div>
}

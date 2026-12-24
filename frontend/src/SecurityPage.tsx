import { useEffect, useState } from 'react'
import axios from 'axios'
import { AlertTriangle, ArrowRight, Download, FileCode2, RefreshCw, Search, ShieldCheck, X } from 'lucide-react'
import './debt.css'
import './security.css'

type RepoOption={id:number;name:string;indexed:boolean;scanned_at?:string}
type Severity='high'|'medium'|'low'|'info'
type Finding={id:string;rule:string;title:string;category:string;severity:Severity;path:string;line:number;language:string;method:string;detail:string;recommendation:string;redacted:boolean}
type Dependency={name:string;ecosystem:string;declaration:string;kind:'exact'|'range'|'unspecified'|'other';scope:string;path:string;line:number|null}
type Metrics={indexed_files:number;python_parsed:number;python_skipped:number;js_scanned:number;other_source_files:number;manifest_scanned:number;manifest_omissions:number;finding_count:number;returned_findings:number;high_count:number;secret_candidates:number;files_flagged:number;dependency_count:number;returned_dependencies:number;exact_declarations:number;range_declarations:number;other_declarations:number}
type Report={repository_id:number;repository_name:string;scanned_at:string;method_version:string;advisory_status:'not_checked';metrics:Metrics;severity_counts:Record<Severity,number>;category_counts:{name:string;count:number}[];rules:{id:string;title:string;category:string;severity:Severity;count:number}[];findings:Finding[];hotspots:{path:string;findings:number;high:number}[];dependencies:Dependency[];warnings:string[];warning_count:number;limitations:string[];index_warnings:string[];skipped:Record<string,number>}
const severities:Severity[]=['high','medium','low','info']
const pageSize=25
const kindLabels:Record<Dependency['kind'],string>={exact:'Exact declaration',range:'Range / flexible',unspecified:'Unspecified',other:'Other / withheld'}
function badge(severity:Severity){return <span className={'debt-badge debt-'+severity}>{severity}</span>}
function safeName(value:string){return value.replace(/[^\w.-]+/g,'_')||'repository'}
function download(content:string,mime:string,name:string){
  const url=URL.createObjectURL(new Blob([content],{type:mime}));const a=document.createElement('a')
  a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function csvCell(value:string|number|null){
  let s=String(value??'')
  if(/^\s*[=+\-@]/.test(s))s="'"+s
  return '"'+s.replace(/"/g,'""')+'"'
}
function exportCsv(r:Report,dependencies=false){
  const rows=dependencies?[
    ['Ecosystem','Name','Declaration','Kind','Scope','Manifest','Line','Advisory status'],
    ...r.dependencies.map(d=>[d.ecosystem,d.name,d.declaration,d.kind,d.scope,d.path,d.line,'not checked'])
  ]:[
    ['Priority','Finding','Rule','Category','File','Line','Method','Evidence summary','Recommendation','Value withheld'],
    ...r.findings.map(f=>[f.severity,f.title,f.rule,f.category,f.path,f.line,f.method,f.detail,f.recommendation,f.redacted?'Yes':'No'])
  ]
  download(rows.map(row=>row.map(csvCell).join(',')).join('\r\n'),'text/csv;charset=utf-8',safeName(r.repository_name)+(dependencies?'-dependencies.csv':'-security.csv'))
}
function FindingDetail({finding,onClose}:{finding:Finding;onClose:()=>void}){
  return <section className="panel debt-detail"><div className="debt-head"><div>{badge(finding.severity)}<h2>{finding.title}</h2><p>{finding.path}:{finding.line}</p></div><button className="icon-btn" aria-label="Close finding" onClick={onClose}><X size={18}/></button></div><div className="debt-detail-meta"><span>{finding.category}</span><span>{finding.method}</span><span>{finding.language}</span></div><h3>Evidence summary</h3><p>{finding.detail}</p>{finding.redacted&&<div className="security-redaction"><ShieldCheck size={17}/><div><strong>Credential value withheld</strong><p>Only file and line location are shown. The original literal is not included in this security report or export.</p></div></div>}<div className="debt-recommend"><ShieldCheck size={18}/><div><strong>Recommended review</strong><p>{finding.recommendation}</p></div></div><p className="debt-muted">Review locally. This candidate does not establish exploitability or actual credential validity.</p></section>
}
function ReportPanel({report}:{report:Report}){
  const m=report.metrics
  const [tab,setTab]=useState<'findings'|'dependencies'>('findings')
  const [search,setSearch]=useState('')
  const [severity,setSeverity]=useState('')
  const [category,setCategory]=useState('')
  const [rule,setRule]=useState('')
  const [page,setPage]=useState(0)
  const [selected,setSelected]=useState<string|null>(null)
  const [depSearch,setDepSearch]=useState('')
  const [ecosystem,setEcosystem]=useState('')
  const [kind,setKind]=useState('')
  const [depPage,setDepPage]=useState(0)
  const filtered=report.findings.filter(f=>(!severity||severity===f.severity)&&(!category||category===f.category)&&(!rule||rule===f.rule)&&[f.path,f.title,f.category].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  const depFiltered=report.dependencies.filter(d=>(!ecosystem||ecosystem===d.ecosystem)&&(!kind||kind===d.kind)&&[d.name,d.path,d.scope].join(' ').toLowerCase().includes(depSearch.trim().toLowerCase()))
  const finding=report.findings.find(f=>f.id===selected)
  const reset=()=>{setSearch('');setSeverity('');setCategory('');setRule('');setPage(0);setSelected(null)}
  const stats=[['Review candidates',m.finding_count,'Static detection'],['High priority',m.high_count,'Review first'],['Secret candidates',m.secret_candidates,'Values withheld'],['Files flagged',m.files_flagged,'Indexed files'],['Dependency declarations',m.dependency_count,'Direct declarations'],['CVE status','Not checked','Offline inventory only']]
  return <>
    <div className="debt-heading"><div><h2>Security review report</h2><p>{report.repository_name} · indexed snapshot {new Date(report.scanned_at).toLocaleString()}</p></div><div className="debt-actions"><button className="secondary-btn" onClick={()=>download(JSON.stringify(report,null,2),'application/json',safeName(report.repository_name)+'-security.json')}><Download size={16}/>Export JSON</button><button className="secondary-btn" onClick={()=>exportCsv(report)}><Download size={16}/>Findings CSV</button></div></div>
    <div className="debt-stats security-stats">{stats.map(([label,value,info],i)=><div className="debt-stat" key={label}><span>{label}</span><strong className={(i===1||i===2)&&value?'debt-text-high':''}>{value}</strong><small>{info}</small></div>)}</div>
    <div className="security-notice"><ShieldCheck size={20}/><div><strong>Read-only security review</strong><p>No source execution, live secret validation or advisory lookup. Findings require review and a zero-result scan is not a security certification. Do not import repositories containing live secrets.</p></div></div>
    {(report.warnings.length>0||report.index_warnings.length>0)&&<section className="panel debt-warnings"><AlertTriangle size={18}/><div><strong>Coverage warnings</strong><ul>{[...report.warnings,...report.index_warnings].map((w,i)=><li key={i}>{w}</li>)}</ul>{report.warning_count>report.warnings.length&&<p>Additional warnings omitted.</p>}</div></section>}
    <div className="debt-two"><section className="panel"><div className="debt-head"><div><h2>Review priority</h2><p>Click a priority to filter candidates.</p></div><AlertTriangle size={20}/></div>{severities.map(s=><button className="debt-bar-row" key={s} onClick={()=>{reset();setSeverity(s);setTab('findings')}}>{badge(s)}<span className="debt-track"><span className={'debt-fill debt-fill-'+s} style={{width:(m.finding_count?report.severity_counts[s]/m.finding_count*100:0)+'%'}}/></span><strong>{report.severity_counts[s]}</strong></button>)}</section><section className="panel"><div className="debt-head"><div><h2>Security categories</h2><p>Static review signals by rule family.</p></div><ShieldCheck size={20}/></div>{report.category_counts.length?report.category_counts.map(c=><button key={c.name} className="debt-bar-row" onClick={()=>{reset();setCategory(c.name);setTab('findings')}}><span>{c.name}</span><span className="debt-track"><span className="debt-fill" style={{width:(m.finding_count?c.count/m.finding_count*100:0)+'%'}}/></span><strong>{c.count}</strong></button>):<div className="debt-empty">No candidates generated.</div>}</section></div>
    <section className="panel"><div className="debt-head"><div><h2>Files to review</h2><p>Ranked by number of high-priority candidates, then total findings.</p></div><FileCode2 size={20}/></div>{report.hotspots.length?<div className="debt-hotspots">{report.hotspots.map(h=><button key={h.path} onClick={()=>{reset();setSearch(h.path);setTab('findings')}}><div><strong>{h.path}</strong><small>{h.high} high · {h.findings} candidates</small></div><span>Review <ArrowRight size={15}/></span></button>)}</div>:<div className="debt-empty">No file hotspots found by the enabled rules.</div>}</section>
    <section className="panel"><div className="debt-head"><div><h2>Security explorer</h2><p>Review source locations and declared packages without exposing source excerpts.</p></div></div>
      <div className="debt-tabs" role="tablist" aria-label="Security explorer"><button role="tab" aria-selected={tab==='findings'} className={tab==='findings'?'active':''} onClick={()=>setTab('findings')}>Findings ({m.finding_count})</button><button role="tab" aria-selected={tab==='dependencies'} className={tab==='dependencies'?'active':''} onClick={()=>setTab('dependencies')}>Dependency inventory ({m.dependency_count})</button></div>
      {tab==='findings'?<>
        <div className="debt-filters"><label className="debt-search"><Search size={17}/><input value={search} aria-label="Search findings" placeholder="Search path, title or category..." onChange={e=>{setSearch(e.target.value);setPage(0)}}/></label><select value={severity} aria-label="Priority" onChange={e=>{setSeverity(e.target.value);setPage(0)}}><option value="">All priorities</option>{severities.map(s=><option key={s}>{s}</option>)}</select><select value={category} aria-label="Category" onChange={e=>{setCategory(e.target.value);setPage(0)}}><option value="">All categories</option>{report.category_counts.map(c=><option key={c.name}>{c.name}</option>)}</select><select value={rule} aria-label="Rule" onChange={e=>{setRule(e.target.value);setPage(0)}}><option value="">All rules</option>{report.rules.filter(r=>r.count>0).map(r=><option key={r.id} value={r.id}>{r.title}</option>)}</select><button className="plain-link" onClick={reset}>Reset</button></div>
        <div className="debt-table-wrap"><table className="debt-table"><thead><tr><th>Priority</th><th>Candidate</th><th>Source location</th><th>Evidence</th><th>Review</th></tr></thead><tbody>{filtered.slice(page*pageSize,(page+1)*pageSize).map(f=><tr key={f.id} className={selected===f.id?'picked':''}><td>{badge(f.severity)}</td><td><strong>{f.title}</strong><small>{f.category}</small></td><td>{f.path}<small>Line {f.line}</small></td><td>{f.redacted?<span className="security-withheld">Value withheld</span>:f.method}</td><td><button className="plain-link" onClick={()=>setSelected(f.id)}>Inspect <ArrowRight size={14}/></button></td></tr>)}</tbody></table>{!filtered.length&&<div className="debt-empty">No matching candidates.</div>}</div>
        <div className="debt-pagination"><button className="secondary-btn" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>{filtered.length?page*pageSize+1:0}–{Math.min((page+1)*pageSize,filtered.length)} of {filtered.length} returned candidates</span><button className="secondary-btn" disabled={(page+1)*pageSize>=filtered.length} onClick={()=>setPage(p=>p+1)}>Next</button></div>
        {finding&&<FindingDetail key={finding.id} finding={finding} onClose={()=>setSelected(null)}/>}
      </>:<>
        <div className="security-inventory-summary"><div><strong>{m.exact_declarations}</strong><span>Exact declarations</span></div><div><strong>{m.range_declarations}</strong><span>Range / flexible</span></div><div><strong>{m.other_declarations}</strong><span>Other / unspecified</span></div><div><strong>Not checked</strong><span>Advisory status</span></div></div>
        <p className="debt-muted">Direct declarations only; exact does not mean installed, safe, or up to date. No vulnerability matching.</p>
        <div className="debt-filters"><label className="debt-search"><Search size={17}/><input aria-label="Search dependencies" placeholder="Search package or manifest..." value={depSearch} onChange={e=>{setDepSearch(e.target.value);setDepPage(0)}}/></label><select aria-label="Ecosystem" value={ecosystem} onChange={e=>{setEcosystem(e.target.value);setDepPage(0)}}><option value="">All ecosystems</option><option>npm</option><option>PyPI</option></select><select aria-label="Declaration kind" value={kind} onChange={e=>{setKind(e.target.value);setDepPage(0)}}><option value="">All declarations</option>{Object.entries(kindLabels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><button className="secondary-btn" onClick={()=>exportCsv(report,true)}><Download size={15}/>Inventory CSV</button></div>
        <div className="debt-table-wrap"><table className="debt-table"><thead><tr><th>Package</th><th>Declared version</th><th>Kind</th><th>Manifest</th><th>Advisory status</th></tr></thead><tbody>{depFiltered.slice(depPage*pageSize,(depPage+1)*pageSize).map((d,i)=><tr key={d.path+':'+d.name+':'+d.scope+':'+i}><td><strong>{d.name}</strong><small>{d.ecosystem} · {d.scope}</small></td><td>{d.declaration}</td><td>{kindLabels[d.kind]}</td><td>{d.path}{d.line!==null&&<small>Line {d.line}</small>}</td><td>Not checked</td></tr>)}</tbody></table>{!depFiltered.length&&<div className="debt-empty">No matching dependency declarations.</div>}</div><div className="debt-pagination"><button className="secondary-btn" disabled={depPage===0} onClick={()=>setDepPage(p=>p-1)}>Previous</button><span>{depFiltered.length?depPage*pageSize+1:0}–{Math.min((depPage+1)*pageSize,depFiltered.length)} of {depFiltered.length} returned declarations</span><button className="secondary-btn" disabled={(depPage+1)*pageSize>=depFiltered.length} onClick={()=>setDepPage(p=>p+1)}>Next</button></div>
      </>}
    </section>
    <section className="panel"><div className="debt-head"><div><h2>Scan coverage and rules</h2><p>{report.method_version} · {m.indexed_files} indexed files</p></div><ShieldCheck size={20}/></div><div className="security-inventory-summary"><div><strong>{m.python_parsed}</strong><span>Parsed Python files</span></div><div><strong>{m.js_scanned}</strong><span>JS/TS heuristic scans</span></div><div><strong>{m.manifest_scanned}</strong><span>Supported manifests</span></div><div><strong>{m.python_skipped+m.manifest_omissions}</strong><span>Python skips + manifest omissions</span></div></div><details className="debt-details"><summary>Enabled rules and counts</summary><div className="debt-table-wrap"><table className="debt-table"><thead><tr><th>Rule</th><th>Priority</th><th>Count</th></tr></thead><tbody>{report.rules.map(r=><tr key={r.id}><td>{r.title}</td><td>{badge(r.severity)}</td><td>{r.count}</td></tr>)}</tbody></table></div></details><details className="debt-details" open><summary>Interpretation and limitations</summary><ul>{report.limitations.map(l=><li key={l}>{l}</li>)}</ul>{Object.keys(report.skipped).length>0&&<p>Index omissions: {Object.entries(report.skipped).map(([k,v])=>k+' '+v).join(' · ')}</p>}</details></section>
  </>
}
function ReviewLoader({api,repoId}:{api:string;repoId:number}){
  const [report,setReport]=useState<Report|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    const controller=new AbortController()
    axios.get<Report>(api+'/api/repositories/'+repoId+'/security',{signal:controller.signal,timeout:120000}).then(({data})=>{if(!controller.signal.aborted)setReport(data)}).catch(err=>{if(!controller.signal.aborted){const detail=axios.isAxiosError(err)?err.response?.data?.detail:undefined;setError(typeof detail==='string'?detail:'Security review failed. Check the local backend and retry.')}})
    return ()=>controller.abort()
  },[api,repoId])
  return error?<div className="panel debt-error" role="alert"><AlertTriangle size={18}/>{error}</div>:report?<ReportPanel report={report}/>:<div className="panel debt-empty" role="status">Reviewing indexed source and manifest declarations…</div>
}
export default function SecurityPage({api,repos,initialRepoId}:{api:string;repos:RepoOption[];initialRepoId:number|null}){
  const [chosenId,setChosenId]=useState<number|null>(initialRepoId)
  const [revision,setRevision]=useState(0)
  const options=repos.filter(r=>r.indexed)
  const repo=options.find(r=>r.id===chosenId)||options[0]
  return <div className="debt-page security-page"><section className="panel debt-controls"><div><h2>Repository security review</h2><p>Identify potentially unsafe code patterns and inspect direct package declarations.</p></div><div className="debt-actions"><label>Repository<select aria-label="Repository" value={repo?.id??''} disabled={!options.length} onChange={e=>setChosenId(Number(e.target.value))}><option value="" disabled>Select repository</option>{options.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><button className="primary-btn" disabled={!repo} onClick={()=>setRevision(r=>r+1)}><RefreshCw size={16}/>Run security scan</button></div><p className="debt-muted">Offline static review · no code execution · detected literal values withheld</p></section>{repo?<ReviewLoader key={repo.id+':'+revision+':'+(repo.scanned_at||'')} api={api} repoId={repo.id}/>:<div className="panel debt-empty">Import a ZIP or public GitHub repository first.</div>}</div>
}

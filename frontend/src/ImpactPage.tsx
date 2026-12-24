import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import cytoscape, {type Core,type ElementDefinition} from 'cytoscape'
import { Activity, AlertTriangle, ArrowRight, CheckCircle2, ChevronDown, ChevronRight, Code2, Download, FileCode2, GitBranch, ListChecks, Maximize2, Minus, Plus, RefreshCw, Search, ShieldCheck, X } from 'lucide-react'
import './impact.css'

type RepoOption={id:number;name:string;indexed:boolean;scanned_at?:string}
type IndexedFile={id:number;path:string;language:string;line_count:number;size_bytes:number}
type ChangeType='implementation'|'interface'|'deletion'|'documentation'
type Evidence={source_path:string;target_path:string;line:number;specifier:string}
type ImpactNode={id:string;file_id:number;path:string;label:string;language:string;depth:number;seed_id:string;via_id?:string;reference_count?:number;evidence?:Evidence[];potential_test:boolean;cycle_group:number|null;fan_in:number;fan_out:number;coupling:number;line_count:number;findings:number}
type TestCandidate={path:string;node_id:string;kind:'changed_test'|'graph_reachable'|'name_match';depth:number|null;reason:string;matched_paths:string[];matched_count:number}
type Metrics={indexed_nodes:number;changed_count:number;affected_count:number;direct_count:number;transitive_count:number;full_reachable_count:number;full_direct_count:number;beyond_depth_count:number;max_reached_depth:number;out_of_reach_count:number;reach_share:number;test_recommendation_count:number}
type ImpactResult={repository_id:number;repository_name:string;scanned_at:string;method_version:string;change_type:ChangeType;max_depth:number|null;changed:ImpactNode[];affected:ImpactNode[];metrics:Metrics;depth_distribution:{depth:number;count:number}[];risk:{score:number;level:string;factors:{name:string;points:number;maximum:number;detail:string}[];cyclic_groups:number[];method:string};test_recommendations:TestCandidate[];limitations:string[];index_warnings:string[];skipped:Record<string,number>}
const MAX_CHANGED=20
const MAX_DRAWN=180
const CHANGE_LABELS:Record<ChangeType,string>={implementation:'Implementation / behavior',interface:'Interface / signature',deletion:'Removal / rename',documentation:'Documentation only'}
const CHANGE_DESCRIPTIONS:Record<ChangeType,string>={implementation:'Internal logic or behavior change. +7 heuristic points.',interface:'Potential change to a public contract. +12 heuristic points.',deletion:'Potential removal or rename of an indexed file. +15 heuristic points.',documentation:'Documentation-only scenario. +0 category points; structural reach still displays.'}
const TEST_LABELS:Record<TestCandidate['kind'],string>={changed_test:'Changed test',graph_reachable:'Graph-reachable test',name_match:'Filename match'}
const colors={changed:'#f07980',direct:'#fac477',transitive:'#71a7f6'}
function safeName(name:string){return name.replace(/[^\w.-]+/g,'_')||'repository'}
function downloadText(text:string,type:string,filename:string){
  const url=URL.createObjectURL(new Blob([text],{type}))
  const link=document.createElement('a')
  link.href=url;link.download=filename;document.body.appendChild(link);link.click();link.remove()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function csvField(value:string|number){
  let str=String(value)
  if(/^[\s]*[=+\-@]/.test(str))str="'"+str
  return '"'+str.replace(/"/g,'""')+'"'
}
function errorText(err:unknown,fallback:string){
  const detail=axios.isAxiosError(err)?err.response?.data?.detail:undefined
  return typeof detail==='string'?detail:fallback
}

function ImpactGraph({changed,affected,selected,onSelect}:{changed:ImpactNode[];affected:ImpactNode[];selected:string|null;onSelect:(id:string)=>void}){
  const target=useRef<HTMLDivElement>(null)
  const ref=useRef<Core|null>(null)
  const visible=useMemo(()=>[...changed,...affected].slice(0,MAX_DRAWN),[changed,affected])
  useEffect(()=>{
    if(!target.current||!visible.length)return
    const ids=new Set(visible.map(node=>node.id))
    const elements:ElementDefinition[]=[
      ...visible.map(node=>({data:{id:node.id,label:node.label,color:node.depth===0?colors.changed:node.depth===1?colors.direct:colors.transitive},classes:node.potential_test?'test-node':''})),
      ...visible.filter(node=>node.via_id&&ids.has(node.via_id)).map((node,index)=>({data:{id:'impact-edge:'+index,source:node.via_id!,target:node.id}}))
    ]
    const cy=cytoscape({
      container:target.current,elements,minZoom:0.08,maxZoom:3,wheelSensitivity:0.17,
      layout:{name:'breadthfirst',directed:true,spacingFactor:1.75,padding:45,animate:false},
      style:[
        {selector:'node',style:{'background-color':'data(color)',width:34,height:34,label:'data(label)',color:'#dce9f8','font-size':11,'font-weight':'bold','text-valign':'bottom','text-margin-y':7,'text-max-width':'120px','text-wrap':'ellipsis','border-width':1,'border-color':'#526b87'}},
        {selector:'edge',style:{width:1.8,'line-color':'#6d8ab0','target-arrow-color':'#8daed3','target-arrow-shape':'triangle','curve-style':'bezier','arrow-scale':0.9}},
        {selector:'.test-node',style:{'border-width':3,'border-color':'#56d3b0'}},
        {selector:'.picked',style:{'border-width':4,'border-color':'#f4faff'}},
      ]
    })
    ref.current=cy
    cy.on('tap','node',event=>onSelect(event.target.id()))
    const observer=new ResizeObserver(()=>cy.resize())
    observer.observe(target.current)
    return ()=>{observer.disconnect();cy.destroy();if(ref.current===cy)ref.current=null}
  },[visible,onSelect])
  useEffect(()=>{
    const cy=ref.current
    if(!cy)return
    cy.nodes().removeClass('picked')
    if(selected)cy.getElementById(selected).addClass('picked')
  },[selected,visible])
  function zoom(factor:number){
    const cy=ref.current
    if(cy)cy.zoom({level:Math.max(cy.minZoom(),Math.min(cy.maxZoom(),cy.zoom()*factor)),renderedPosition:{x:cy.width()/2,y:cy.height()/2}})
  }
  function fit(){const cy=ref.current;if(cy)cy.fit(cy.elements(),40)}
  return <div className="impact-graph-section">
    <div className="impact-graph" ref={target} aria-label="Change impact propagation graph"/>
    <div className="impact-graph-tools"><button aria-label="Zoom in" title="Zoom in" onClick={()=>zoom(1.2)}><Plus size={17}/></button><button aria-label="Zoom out" title="Zoom out" onClick={()=>zoom(1/1.2)}><Minus size={17}/></button><button aria-label="Fit graph" title="Fit graph" onClick={fit}><Maximize2 size={16}/></button></div>
    <div className="impact-graph-count">{visible.length} / {changed.length+affected.length} nodes drawn · one shortest witness per affected file</div>
  </div>
}

function ImpactNodeDetails({node,nodesById,onSelect}:{node:ImpactNode;nodesById:Map<string,ImpactNode>;onSelect:(id:string)=>void}){
  const chain:ImpactNode[]=[]
  const seen=new Set<string>()
  let current:ImpactNode|undefined=node
  while(current&&!seen.has(current.id)){
    seen.add(current.id)
    chain.push(current)
    current=current.via_id?nodesById.get(current.via_id):undefined
  }
  // Display from changed seed towards affected node; underlying import is reversed.
  chain.reverse()
  const [showAll,setShowAll]=useState(false)
  const shown=showAll?chain:chain.slice(0,8)
  return <aside className="impact-node-details">
    <div className="impact-node-title"><span><FileCode2 size={20}/></span><div><h3>{node.label}</h3><small>{node.path}</small></div></div>
    <div className="impact-tags"><span className={node.depth===0?'changed':node.depth===1?'direct':'transitive'}>{node.depth===0?'Changed':node.depth===1?'Direct dependent':'Transitive dependent'}</span>{node.cycle_group!==null&&<span className="changed">Circular group {node.cycle_group}</span>}{node.potential_test&&<span className="test">Likely test</span>}</div>
    <div className="impact-node-stats"><div><small>Import hops</small><strong>{node.depth}</strong></div><div><small>Fan-in</small><strong>{node.fan_in}</strong></div><div><small>Fan-out</small><strong>{node.fan_out}</strong></div><div><small>Coupling</small><strong>{node.coupling}</strong></div></div>
    <h4>Shortest impact witness</h4>
    <p className="impact-muted">Each step reverses one resolved local import. It is a possible propagation path, not a confirmed failure.</p>
    <div className="impact-witness">{shown.map((part,i)=><div key={part.id} className="impact-witness-step"><span className="impact-step-index">{i}</span><div><button className="impact-link" onClick={()=>onSelect(part.id)}>{part.path}</button>{i>0&&part.evidence?.length?<small>Imports {part.evidence[0].target_path} · line {part.evidence[0].line}</small>:i===0?<small>Changed seed</small>:null}</div></div>)}</div>
    {chain.length>8&&<button className="impact-link" onClick={()=>setShowAll(!showAll)}>{showAll?'Show fewer steps':'Show all '+chain.length+' steps'}</button>}
    {node.depth>0&&<><h4>Import evidence</h4><div className="impact-evidence">{node.evidence?.length?node.evidence.map((e,i)=><div key={i}><strong>{e.source_path}:{e.line}</strong><small>imports {e.target_path}</small><code>{e.specifier}</code></div>):<p className="impact-muted">No stored line evidence for this relation.</p>}</div>{(node.reference_count??0)>(node.evidence?.length??0)&&<p className="impact-muted">Showing first {node.evidence?.length} of {node.reference_count} references for the final hop.</p>}</>}
  </aside>
}

function Metric({label,value,detail,tone=''}:{label:string;value:number|string;detail:string;tone?:string}){
  return <div className={'impact-metric '+tone}><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>
}

function ImpactReport({result}:{result:ImpactResult}){
  const [selected,setSelected]=useState<string|null>(result.changed[0]?.id??null)
  const [filter,setFilter]=useState('')
  const [level,setLevel]=useState<'all'|'direct'|'transitive'>('all')
  const [page,setPage]=useState(0)
  const [testsExpanded,setTestsExpanded]=useState(false)
  const nodes=useMemo(()=>new Map([...result.changed,...result.affected].map(n=>[n.id,n])),[result.changed,result.affected])
  const selectedNode=selected?nodes.get(selected):undefined
  const select=useCallback((id:string)=>setSelected(id),[])
  const metrics=result.metrics
  const risk=result.risk
  const filtered=useMemo(()=>result.affected.filter(node=>(!filter||node.path.toLowerCase().includes(filter.toLowerCase()))&&(level==='all'||(level==='direct'?node.depth===1:node.depth>1))),[result.affected,filter,level])
  const pageCount=Math.max(1,Math.ceil(filtered.length/25))
  const shownPage=Math.min(page,pageCount-1)
  const pageNodes=filtered.slice(shownPage*25,shownPage*25+25)
  const maxDepthCount=Math.max(1,...result.depth_distribution.map(d=>d.count))
  function exportJSON(){downloadText(JSON.stringify(result,null,2),'application/json',safeName(result.repository_name)+'-impact.json')}
  function exportCSV(){
    const headings=['Path','Status','Import hops','Changed seed','Imports next file','First import line','Likely test','Cycle group']
    const rows=[...result.changed,...result.affected].map(n=>[n.path,n.depth===0?'Changed':n.depth===1?'Direct':'Transitive',n.depth,nodes.get(n.seed_id)?.path??'',n.via_id?nodes.get(n.via_id)?.path??'':'',n.evidence?.[0]?.line??'',n.potential_test?'Yes':'No',n.cycle_group??''])
    const csv=[headings,...rows].map(row=>row.map(csvField).join(',')).join('\r\n')
    downloadText('\ufeff'+csv,'text/csv;charset=utf-8',safeName(result.repository_name)+'-impact.csv')
  }
  return <div className="impact-results">
    <div className="impact-result-header"><div><h2>Simulation results</h2><p>{result.repository_name} · {CHANGE_LABELS[result.change_type]} · {result.max_depth===null?'All reachable depths':'Depth ≤ '+result.max_depth}</p></div><div className="impact-export"><button className="secondary-btn" onClick={exportJSON}><Download size={16}/>Export JSON</button><button className="secondary-btn" onClick={exportCSV}><Download size={16}/>Export CSV</button></div></div>
    <div className="impact-metrics">
      <Metric label="Changed files" value={metrics.changed_count} detail="Selected simulation seeds" tone="changed"/>
      <Metric label="Direct dependents" value={metrics.direct_count} detail="One reverse import hop" tone="direct"/>
      <Metric label="Transitive dependents" value={metrics.transitive_count} detail="Two or more hops" tone="transitive"/>
      <Metric label="Potentially affected" value={metrics.affected_count} detail={metrics.beyond_depth_count?metrics.full_reachable_count+' full reach; '+metrics.beyond_depth_count+' beyond limit':'Excludes changed files'}/>
      <Metric label="Review priority" value={risk.score+'/100'} detail={risk.level+' · heuristic'} tone={risk.level==='High'||risk.level==='Very high'?'changed':risk.level==='Moderate'?'direct':'good'}/>
      <Metric label="Likely tests" value={metrics.test_recommendation_count} detail="Graph or filename evidence"/>
    </div>
    {metrics.beyond_depth_count>0&&<p className="impact-notice">Depth filter hides {metrics.beyond_depth_count} additional reachable files. Review priority and test suggestions still use the full graph reach.</p>}
    <div className="impact-evidence-grid">
      <section className="panel impact-risk-panel">
        <div className="impact-section-heading"><div><h2>Explainable review priority</h2><p>Fixed heuristic, not a failure probability or trained ML model.</p></div><Activity size={21}/></div>
        <div className="impact-score"><strong>{risk.score}<small>/100</small></strong><span className={'impact-score-level '+(risk.level==='Low'?'good':risk.level==='Moderate'?'direct':'changed')}>{risk.level}</span></div>
        <div className="impact-score-track"><span style={{width:risk.score+'%'}} className={risk.level==='Low'?'good':risk.level==='Moderate'?'direct':'changed'}/></div>
        <div className="impact-factors">{risk.factors.map(f=><div key={f.name}><div><strong>{f.name}</strong><b>{f.points}/{f.maximum}</b></div><div className="impact-factor-track"><span style={{width:(100*f.points/f.maximum)+'%'}}/></div><small>{f.detail}</small></div>)}</div>
      </section>
      <section className="panel impact-depth-panel">
        <div className="impact-section-heading"><div><h2>Propagation by depth</h2><p>Unique files at each shortest reverse-import distance.</p></div><GitBranch size={21}/></div>
        <div className="impact-depth-summary"><div><span>Reach share</span><strong>{(metrics.reach_share*100).toFixed(1)}%</strong></div><div><span>Farthest hop</span><strong>{metrics.max_reached_depth}</strong></div><div><span>No graph path</span><strong>{metrics.out_of_reach_count}</strong></div></div>
        {result.depth_distribution.length?<div className="impact-depth-bars">{result.depth_distribution.slice(0,50).map(d=><div key={d.depth}><span>Hop {d.depth}</span><div className="impact-depth-track"><i className={d.depth===1?'direct':'transitive'} style={{width:(100*d.count/maxDepthCount)+'%'}}/></div><strong>{d.count}</strong></div>)}{result.depth_distribution.length>50&&<small>Showing first 50 depth groups. Export JSON for all groups.</small>}</div>:<div className="impact-empty"><CheckCircle2 size={26}/><strong>No dependents reached</strong><p>No selected file has a path to other indexed files in the resolved reverse-import graph. This does not prove that nothing can break.</p></div>}
      </section>
    </div>
    <section className="panel impact-graph-panel" id="impact-graph-panel">
      <div className="impact-section-heading"><div><h2>Change impact graph</h2><p>Arrows point from the changed file towards its dependents, reversing import direction. The graph shows a shortest-witness forest.</p></div><GitBranch size={22}/></div>
      <div className="impact-graph-grid"><ImpactGraph changed={result.changed} affected={result.affected} selected={selected} onSelect={select}/>{selectedNode?<ImpactNodeDetails key={selectedNode.id} node={selectedNode} nodesById={nodes} onSelect={select}/>:<aside className="impact-node-details impact-empty">Select a node to see import evidence.</aside>}</div>
      <div className="impact-legend"><span><i style={{background:colors.changed}}/>Changed seed</span><span><i style={{background:colors.direct}}/>Direct dependent</span><span><i style={{background:colors.transitive}}/>Transitive dependent</span><span><i className="test-ring"/>Likely test</span></div>
    </section>
    <section className="panel impact-table-panel">
      <div className="impact-section-heading"><div><h2>Potentially affected files ({result.affected.length})</h2><p>Sorted by shortest dependency distance, then file path.</p></div><button className="secondary-btn" onClick={exportCSV}><Download size={16}/>CSV</button></div>
      <div className="impact-table-filters"><label className="impact-search"><Search size={17}/><input value={filter} onChange={e=>{setFilter(e.target.value);setPage(0)}} placeholder="Filter affected paths…" aria-label="Filter affected files"/></label><select value={level} onChange={e=>{setLevel(e.target.value as typeof level);setPage(0)}} aria-label="Filter by impact depth"><option value="all">All depths</option><option value="direct">Direct only</option><option value="transitive">Transitive only</option></select></div>
      {pageNodes.length?<><div className="impact-table-scroll"><table><thead><tr><th>File path</th><th>Type</th><th>Hops</th><th>Imports</th><th>Changed seed</th><th>View</th></tr></thead><tbody>{pageNodes.map(node=><tr key={node.id}><td><strong>{node.path}</strong>{node.potential_test&&<small>Likely test</small>}</td><td><span className={'impact-table-badge '+(node.depth===1?'direct':'transitive')}>{node.depth===1?'Direct':'Transitive'}</span></td><td>{node.depth}</td><td>{node.via_id?nodes.get(node.via_id)?.path??'':''}</td><td>{nodes.get(node.seed_id)?.path??''}</td><td><button onClick={()=>{select(node.id);document.getElementById('impact-graph-panel')?.scrollIntoView({behavior:'smooth',block:'start'})}} className="impact-link" title="Select this path in the inspector">Inspect <ArrowRight size={13}/></button></td></tr>)}</tbody></table></div><div className="impact-pagination"><button className="secondary-btn" disabled={!shownPage} onClick={()=>setPage(Math.max(0,shownPage-1))}>Previous</button><span>{shownPage*25+1}–{Math.min((shownPage+1)*25,filtered.length)} of {filtered.length}</span><button className="secondary-btn" disabled={shownPage+1>=pageCount} onClick={()=>setPage(shownPage+1)}>Next</button></div></>:<p className="impact-muted">No affected files match the current filter.</p>}
    </section>
    <section className="panel impact-tests-panel">
      <div className="impact-section-heading"><div><h2>Suggested tests ({metrics.test_recommendation_count})</h2><p>Likely test files ranked by graph reach first, then naming convention. Recommendations do not establish coverage.</p></div><ListChecks size={22}/></div>
      {result.test_recommendations.length?<div className="impact-test-list">{(testsExpanded?result.test_recommendations:result.test_recommendations.slice(0,8)).map(test=><div key={test.node_id}><span className={'impact-test-icon '+(test.kind==='name_match'?'heuristic':'strong')}><ListChecks size={18}/></span><div><strong>{test.path}</strong><small>{test.reason}</small>{test.matched_paths.length>0&&<small>Filename matches: {test.matched_paths.slice(0,5).join(', ')}{test.matched_count>5?' and more':''}</small>}</div><span className="impact-table-badge">{TEST_LABELS[test.kind]}</span></div>)}{result.test_recommendations.length>8&&<button className="secondary-btn" onClick={()=>setTestsExpanded(!testsExpanded)}>{testsExpanded?'Show fewer':('Show '+result.test_recommendations.length+' stored suggestions')}</button>}{metrics.test_recommendation_count>result.test_recommendations.length&&<p className="impact-muted">Recommendations capped at 100 entries. Total count reflects all matches.</p>}</div>:<p className="impact-muted">No supported test files were identified by these rules. Add or manually select relevant tests before merging changes.</p>}
    </section>
    <section className="panel impact-limitations"><div className="impact-section-heading"><div><h2>Interpretation and coverage</h2><p>Method: {result.method_version} · {risk.method}</p></div><ShieldCheck size={21}/></div><ul>{result.limitations.map(item=><li key={item}>{item}</li>)}</ul>{result.index_warnings.length>0&&<details><summary>Index warnings ({result.index_warnings.length})</summary>{result.index_warnings.map((w,i)=><p key={i}>{w}</p>)}</details>}</section>
  </div>
}

function ImpactWorkspace({api,repo}:{api:string;repo:RepoOption}){
  const [files,setFiles]=useState<IndexedFile[]>([])
  const [snapshot,setSnapshot]=useState<string|null>(null)
  const [search,setSearch]=useState('')
  const [chosen,setChosen]=useState<string[]>([])
  const [change,setChange]=useState<ChangeType>('implementation')
  const [depth,setDepth]=useState('all')
  const [loading,setLoading]=useState(true)
  const [running,setRunning]=useState(false)
  const [error,setError]=useState('')
  const [result,setResult]=useState<ImpactResult|null>(null)
  const [reportKey,setReportKey]=useState(0)
  const live=useRef(true)
  useEffect(()=>{
    live.current=true
    let active=true
    axios.get<RepoOption>(api+'/api/repositories/'+repo.id,{timeout:15000})
      .then(({data:latest})=>axios.get<IndexedFile[]>(api+'/api/repositories/'+repo.id+'/files',{timeout:15000}).then(({data})=>({files:data,scannedAt:latest.scanned_at??null})))
      .then(({files:latestFiles,scannedAt})=>{if(active){setFiles(latestFiles);setSnapshot(scannedAt);setLoading(false)}})
      .catch(err=>{if(active){setError(errorText(err,'Could not load indexed source files.'));setLoading(false)}})
    return ()=>{active=false;live.current=false}
  },[api,repo.id,repo.scanned_at])
  const filtered=useMemo(()=>files.filter(f=>f.path.toLowerCase().includes(search.toLowerCase())),[files,search])
  const stale=result!==null&&(result.change_type!==change||result.max_depth!==(depth==='all'?null:Number(depth))||JSON.stringify(result.changed.map(n=>n.path).sort())!==JSON.stringify([...chosen].sort()))
  function toggle(path:string){setChosen(old=>old.includes(path)?old.filter(p=>p!==path):old.length<MAX_CHANGED?[...old,path]:old)}
  async function run(){
    if(!chosen.length||running)return
    setRunning(true);setError('')
    try{
      const {data}=await axios.post<ImpactResult>(api+'/api/repositories/'+repo.id+'/impact',{changed_paths:chosen,change_type:change,max_depth:depth==='all'?null:Number(depth),expected_scanned_at:snapshot},{timeout:30000})
      if(live.current){setResult(data);setReportKey(k=>k+1)}
    }catch(err){if(live.current)setError(errorText(err,'Simulation failed. Reload the file list and try again.'))}
    finally{if(live.current)setRunning(false)}
  }
  return <div className="impact-workspace">
    <section className="panel impact-config">
      <div className="impact-section-heading"><div><h2>Configure a change scenario</h2><p>Select existing indexed files to model a possible change. Repository source is not modified.</p></div><Activity size={22}/></div>
      <div className="impact-config-grid">
        <div className="impact-file-picker"><div className="impact-picker-heading"><label>Changed files ({chosen.length}/{MAX_CHANGED})</label><button disabled={running||!chosen.length} className="impact-link" onClick={()=>setChosen([])}>Clear all</button></div>
          <label className="impact-search"><Search size={17}/><input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search indexed file paths…" aria-label="Search changed files"/></label>
          <div className="impact-file-list">{loading?<p className="impact-muted">Loading indexed files…</p>:filtered.length?filtered.map(file=><label key={file.id} className={'impact-file-row '+(chosen.includes(file.path)?'selected':'')}><input type="checkbox" checked={chosen.includes(file.path)} disabled={running||(!chosen.includes(file.path)&&chosen.length>=MAX_CHANGED)} onChange={()=>toggle(file.path)}/><FileCode2 size={16}/><span>{file.path}<small>{file.language} · {file.line_count} lines</small></span></label>):<p className="impact-muted">No indexed files match your search.</p>}</div>
          <div className="impact-selected-tags">{chosen.map(path=><button key={path} disabled={running} onClick={()=>toggle(path)} title={'Remove '+path}>{path}<X size={13}/></button>)}</div>
        </div>
        <div className="impact-options"><label htmlFor="impact-type">Change category</label><select id="impact-type" value={change} disabled={running} onChange={e=>setChange(e.target.value as ChangeType)}>{Object.entries(CHANGE_LABELS).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select><p className="impact-muted">{CHANGE_DESCRIPTIONS[change]}</p><label htmlFor="impact-depth">Maximum displayed propagation depth</label><select id="impact-depth" value={depth} disabled={running} onChange={e=>setDepth(e.target.value)}><option value="all">All reachable depths</option>{[1,2,3,5,10,20,50].map(d=><option key={d} value={d}>{d} import hop{d>1?'s':''}</option>)}</select><p className="impact-muted">The full reachable graph is always analyzed. This controls the displayed affected-file scope.</p><button className="primary-btn impact-simulate" disabled={running||!chosen.length||loading} onClick={()=>void run()}>{running?<span className="spinner"/>:<Activity size={17}/>} {running?'Simulating…':'Simulate change'}</button><p className="impact-muted">Read-only analysis · no code execution · no AI API required</p></div>
      </div>
      {error&&<p className="impact-error" role="alert"><AlertTriangle size={18}/>{error}</p>}
    </section>
    {stale&&<div className="impact-notice">Scenario settings changed. Run the simulation again to update the displayed results.</div>}
    {result?<ImpactReport key={reportKey} result={result}/>:<section className="panel impact-empty impact-start"><Activity size={34}/><strong>No simulation yet</strong><p>Choose changed files and run a scenario to trace direct and transitive dependents.</p></section>}
  </div>
}

export default function ImpactPage({api,repos,initialRepoId,onBrowse}:{api:string;repos:RepoOption[];initialRepoId:number|null;onBrowse:(id:number)=>void}){
  const [choice,setChoice]=useState<number|null>(initialRepoId)
  const [revision,setRevision]=useState(0)
  const repo=repos.find(r=>r.id===choice)??repos.find(r=>r.indexed)??repos[0]
  const [help,setHelp]=useState(false)
  return <div className="impact-page">
    <section className="panel impact-repo-select"><div><h2>Repository change impact</h2><p>Trace potential change propagation from the current indexed snapshot.</p></div><div><label htmlFor="impact-repo">Repository</label><select id="impact-repo" value={repo?.id??''} onChange={e=>setChoice(Number(e.target.value))} disabled={!repos.length}>{!repos.length&&<option value="">No repositories</option>}{repos.map(r=><option key={r.id} value={r.id}>{r.name}{r.indexed?'':' (Reindex required)'}</option>)}</select><button className="secondary-btn" onClick={()=>setRevision(v=>v+1)} disabled={!repo?.indexed}><RefreshCw size={16}/>Reload files</button></div></section>
    <button className="impact-help" onClick={()=>setHelp(!help)} aria-expanded={help}>{help?<ChevronDown size={16}/>:<ChevronRight size={16}/>}How change simulation works</button>
    {help&&<section className="panel impact-help-panel"><Code2 size={20}/><div><p><strong>Reverse traversal:</strong> if App.tsx imports api.ts, a change in api.ts may affect App.tsx. The engine follows this relation transitively, with multi-source breadth-first search and cycle-safe deduplication.</p><p><strong>Review priority:</strong> deterministic points derived from graph reach, direct dependents, depth, cycle membership and the selected change category. Results are not verified failures or actual AI predictions.</p></div></section>}
    {!repo?<section className="panel impact-empty">Import a repository first.</section>:!repo.indexed?<section className="panel impact-empty"><p>This Phase 1 record needs source indexing.</p><button className="secondary-btn" onClick={()=>onBrowse(repo.id)}>Open repository</button></section>:<ImpactWorkspace key={repo.id+'-'+repo.scanned_at+'-'+revision} repo={repo} api={api}/>}
  </div>
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import axios from 'axios'
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape'
import { AlertTriangle, ArrowRight, Code2, Download, Expand, Folder, GitBranch, Layers, Maximize2, Minus, Plus, RefreshCw, Search, X } from 'lucide-react'
import './architecture.css'

type RepoOption = { id:number; name:string; indexed:boolean; scanned_at?:string }
type Node = {
  id:string; file_id:number|null; path:string; label:string; folder:string; language:string;
  line_count:number; size_bytes:number; symbol_count:number; findings:number; file_count:number;
  fan_in:number; fan_out:number; coupling:number; instability:number|null; cycle_group:number|null;
  isolated:boolean; internal_links?:number;
}
type Evidence = {source_path:string; target_path:string; line:number; specifier:string}
type Edge = {id:string; source:string; target:string; reference_count:number; evidence:Evidence[]; cyclic:boolean; file_links?:number}
type Metrics = {nodes:number; edges:number; references:number; cycle_groups:number; cyclic_nodes:number; isolated_nodes:number; weak_components:number; average_out_degree:number; density:number}
type GraphData = {nodes:Node[]; edges:Edge[]; cycles:{id:number; members:string[]; size:number}[]; hotspots:string[]; metrics:Metrics}
type Architecture = {repository_id:number; repository_name:string; indexed:boolean; scanned_at:string; file_graph:GraphData; folder_graph:GraphData; warnings:string[]; skipped:Record<string,number>; interpretation:string}
type Source = {path:string; content:string; language:string; line_count:number}
type Mode = 'files'|'folders'
type Layout = 'breadthfirst'|'cose'|'circle'
type Focus = 'all'|'neighbors'|'dependencies'|'dependents'
const MAX_VISIBLE_NODES=250
const MAX_VISIBLE_EDGES=1000
const COLORS:Record<string,string>={Python:'#6ba6ff',TypeScript:'#39ceb5',JavaScript:'#e0b856',Manifest:'#a38bd8',Folder:'#80aaf2',Java:'#e5a36a',CSS:'#ad91f5',HTML:'#f18e82',SQL:'#91cec6'}

function downloadFile(url:string,name:string){
  const a=document.createElement('a')
  a.href=url
  a.download=name
  document.body.appendChild(a)
  a.click()
  a.remove()
}
function safeName(name:string){return name.replace(/[^\w.-]+/g,'_')||'repository'}

function GraphCanvas({nodes,edges,layout,selected,onSelect,exportName}:{nodes:Node[];edges:Edge[];layout:Layout;selected:string|null;onSelect:(id:string)=>void;exportName:string}){
  const container=useRef<HTMLDivElement>(null)
  const instance=useRef<Core|null>(null)
  useEffect(()=>{
    if(!container.current || !nodes.length)return
    const elements:ElementDefinition[]=[
      ...nodes.map(n=>({data:{id:n.id,label:n.label,color:COLORS[n.language]||'#94a7c4',degree:n.coupling,size:Math.min(55,28+Math.sqrt(n.coupling)*6)},classes:n.cycle_group?'cycle-node':''})),
      ...edges.map(e=>({data:{id:e.id,source:e.source,target:e.target},classes:e.cyclic?'cycle-edge':''}))
    ]
    const cy=cytoscape({
      container:container.current,
      elements,
      minZoom:0.1,maxZoom:3,wheelSensitivity:0.17,
      style:[
        {selector:'node',style:{'background-color':'data(color)',width:'data(size)',height:'data(size)',label:'data(label)',color:'#d7e5f5','font-size':10,'font-weight':600,'text-valign':'bottom','text-halign':'center','text-margin-y':6,'text-max-width':'120px','text-wrap':'ellipsis','border-width':1,'border-color':'#435973'}},
        {selector:'edge',style:{width:1.5,'line-color':'#58728f','target-arrow-color':'#7e9ab8','target-arrow-shape':'triangle','curve-style':'bezier','arrow-scale':0.9}},
        {selector:'.cycle-node',style:{'border-color':'#fb8189','border-width':3}},
        {selector:'.cycle-edge',style:{'line-color':'#f27986','target-arrow-color':'#f27986',width:2.4}},
        {selector:'.picked',style:{'border-width':4,'border-color':'#eaf4ff'}},
      ],
      layout:layout==='breadthfirst'?{name:'breadthfirst',directed:true,spacingFactor:1.65,padding:45,animate:false}:layout==='cose'?{name:'cose',animate:false,padding:45,randomize:true}:{name:'circle',animate:false,padding:45},
    })
    instance.current=cy
    cy.on('tap','node',event=>onSelect(event.target.id()))
    const observer=new ResizeObserver(()=>cy.resize())
    observer.observe(container.current)
    return ()=>{observer.disconnect();cy.destroy();if(instance.current===cy)instance.current=null}
  },[nodes,edges,layout,onSelect])
  useEffect(()=>{
    const cy=instance.current
    if(!cy)return
    cy.nodes().removeClass('picked')
    if(selected)cy.getElementById(selected).addClass('picked')
  },[selected,nodes,edges,layout])
  function zoom(factor:number){
    const cy=instance.current
    if(!cy)return
    cy.zoom({level:Math.max(cy.minZoom(),Math.min(cy.maxZoom(),cy.zoom()*factor)),renderedPosition:{x:cy.width()/2,y:cy.height()/2}})
  }
  function fit(){const cy=instance.current;if(cy)cy.fit(cy.elements(),40)}
  function png(){
    const cy=instance.current
    if(!cy)return
    const image=cy.png({output:'base64uri',full:false,scale:2,bg:'#101824'})
    if(typeof image==='string')downloadFile(image,exportName+'.png')
  }
  return <div className="arch-canvas-wrap">
    <div className="arch-canvas" ref={container} aria-label="Interactive dependency graph"/>
    {!nodes.length&&<div className="arch-canvas-empty">No nodes match the current filters.</div>}
    <div className="arch-graph-controls">
      <button type="button" aria-label="Zoom in" title="Zoom in" onClick={()=>zoom(1.2)} disabled={!nodes.length}><Plus size={17}/></button>
      <button type="button" aria-label="Zoom out" title="Zoom out" onClick={()=>zoom(1/1.2)} disabled={!nodes.length}><Minus size={17}/></button>
      <button type="button" aria-label="Fit graph" title="Fit graph" onClick={fit} disabled={!nodes.length}><Maximize2 size={16}/></button>
      <button type="button" aria-label="Download graph PNG" title="Download visible graph PNG" onClick={png} disabled={!nodes.length}><Download size={16}/></button>
    </div>
    <div className="arch-graph-hint">Scroll to zoom · Drag to move · Select a node for details</div>
  </div>
}

function Metric({label,value,detail,tone=''}:{label:string;value:number|string;detail:string;tone?:string}){
  return <div className={'arch-metric '+tone}><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>
}

function NodeDetails({node,graph,api,repoId,onSelect}:{node:Node;graph:GraphData;api:string;repoId:number;onSelect:(id:string)=>void}){
  const [source,setSource]=useState<Source|null>(null)
  const [sourceError,setSourceError]=useState('')
  const [loading,setLoading]=useState(false)
  const byId=useMemo(()=>new Map(graph.nodes.map(n=>[n.id,n])),[graph.nodes])
  const outgoing=graph.edges.filter(e=>e.source===node.id)
  const incoming=graph.edges.filter(e=>e.target===node.id)
  async function inspect(){
    if(node.file_id===null)return
    setLoading(true);setSourceError('')
    try{
      const {data}=await axios.get<Source>(api+'/api/repositories/'+repoId+'/files/'+node.file_id,{timeout:10000})
      if(data.path!==node.path){setSourceError('The repository snapshot changed. Refresh the architecture graph.');return}
      setSource(data)
    }catch{setSourceError('Could not open source file. Refresh the graph if the repository changed.')}
    finally{setLoading(false)}
  }
  const sourceLines=source?.content.split(/\r\n|\n|\r/).slice(0,150)??[]
  function edgeList(edges:Edge[],direction:'outgoing'|'incoming'){
    return edges.length?<div className="arch-edge-list">{edges.slice(0,40).map(edge=>{
      const other=byId.get(direction==='outgoing'?edge.target:edge.source)
      return <div className="arch-edge-item" key={edge.id}><button className="arch-path-button" onClick={()=>onSelect(other?.id??'')}>{other?.path??'Unknown node'}</button><small>{edge.reference_count} import reference{edge.reference_count!==1?'s':''}{edge.cyclic?' · Circular group':''}</small><details><summary>Import evidence</summary>{edge.evidence.map((e,i)=><p key={i}>{e.source_path}:{e.line} → {e.target_path}<br/>Import: {e.specifier}</p>)}{edge.reference_count>edge.evidence.length&&<p>Showing first {edge.evidence.length} references.</p>}</details></div>
    })}{edges.length>40&&<p className="arch-muted">Showing 40 of {edges.length} relations. Full data is available via JSON export.</p>}</div>:<p className="arch-muted">No resolved local relations.</p>
  }
  return <section className="arch-inspector">
    <div className="arch-inspect-heading"><span className="arch-node-icon">{node.file_id!==null?<Code2 size={19}/>:<Folder size={19}/>}</span><div><h3>{node.label}</h3><p>{node.path}</p></div></div>
    <div className="arch-tags"><span>{node.language}</span>{node.cycle_group!==null&&<span className="arch-cycle-tag">Cycle group {node.cycle_group}</span>}{node.isolated&&<span>Isolated in this graph</span>}</div>
    <div className="arch-inspect-metrics"><div><small>Fan-in</small><strong>{node.fan_in}</strong></div><div><small>Fan-out</small><strong>{node.fan_out}</strong></div><div><small>Coupling</small><strong>{node.coupling}</strong></div><div><small>Instability</small><strong>{node.instability?.toFixed(2)??'N/A'}</strong></div></div>
    <div className="arch-muted">{node.line_count} lines · {node.symbol_count} symbols · {node.findings} findings{node.file_id===null?' · '+node.file_count+' indexed files · '+(node.internal_links??0)+' internal links':''}</div>
    <h4>Dependencies ({outgoing.length})</h4>{edgeList(outgoing,'outgoing')}
    <h4>Dependents ({incoming.length})</h4>{edgeList(incoming,'incoming')}
    {node.file_id!==null&&<button className="secondary-btn arch-source-btn" onClick={()=>void inspect()} disabled={loading}><Code2 size={16}/>{loading?'Loading…':'Inspect source'}</button>}
    {sourceError&&<p role="alert" className="arch-error">{sourceError}</p>}
    {source&&<div className="arch-source-preview"><div><strong>{source.path}</strong><button aria-label="Close source preview" onClick={()=>setSource(null)}><X size={16}/></button></div><pre>{sourceLines.map((line,i)=>String(i+1).padStart(3,' ')+'  '+line).join('\n')}</pre><small>{source.line_count>150?'First 150 lines. Open File Explorer for the complete source.':'Read-only source preview'}</small></div>}
  </section>
}

function GraphWorkspace({data,api,onBrowse}:{data:Architecture;api:string;onBrowse:()=>void}){
  const [mode,setMode]=useState<Mode>('files')
  const [query,setQuery]=useState('')
  const [language,setLanguage]=useState('all')
  const [includeIsolated,setIncludeIsolated]=useState(true)
  const [onlyCycles,setOnlyCycles]=useState(false)
  const [focus,setFocus]=useState<Focus>('all')
  const [layout,setLayout]=useState<Layout>('breadthfirst')
  const [selected,setSelected]=useState<string|null>(null)
  const graph=mode==='files'?data.file_graph:data.folder_graph
  const byId=useMemo(()=>new Map(graph.nodes.map(n=>[n.id,n])),[graph.nodes])
  const selectedNode=selected?byId.get(selected):undefined
  const availableLanguages=useMemo(()=>Array.from(new Set(graph.nodes.map(n=>n.language))).sort(),[graph.nodes])
  const onSelect=useCallback((id:string)=>{setSelected(id)},[])
  function changeMode(next:Mode){
    setMode(next);setSelected(null);setLanguage('all');setQuery('');setFocus('all');setOnlyCycles(false);setIncludeIsolated(true)
  }
  const focusNode=focus==='all'?null:selected
  const view=useMemo(()=>{
    let focusIds:Set<string>|null=null
    if(focusNode){
      focusIds=new Set([focusNode])
      for(const edge of graph.edges){
        if((focus==='neighbors'||focus==='dependencies')&&edge.source===focusNode)focusIds.add(edge.target)
        if((focus==='neighbors'||focus==='dependents')&&edge.target===focusNode)focusIds.add(edge.source)
      }
    }
    const q=query.trim().toLowerCase()
    const matching=graph.nodes.filter(n=>(!q||n.path.toLowerCase().includes(q))&&(language==='all'||n.language===language)&&(includeIsolated||!n.isolated)&&(!onlyCycles||n.cycle_group!==null)&&(!focusIds||focusIds.has(n.id)))
    const ordered=[...matching].sort((a,b)=>Number(b.id===focusNode)-Number(a.id===focusNode)||Number(b.cycle_group!==null)-Number(a.cycle_group!==null)||b.coupling-a.coupling||a.path.localeCompare(b.path))
    const nodes=ordered.slice(0,MAX_VISIBLE_NODES)
    const visible=new Set(nodes.map(n=>n.id))
    const matchingIds=new Set(matching.map(n=>n.id))
    const totalEdges=graph.edges.filter(e=>matchingIds.has(e.source)&&matchingIds.has(e.target)).length
    const edges=graph.edges.filter(e=>visible.has(e.source)&&visible.has(e.target)).sort((a,b)=>Number(b.cyclic)-Number(a.cyclic)||b.reference_count-a.reference_count).slice(0,MAX_VISIBLE_EDGES)
    return {nodes,edges,totalNodes:matching.length,totalEdges}
  },[graph,query,language,includeIsolated,onlyCycles,focus,focusNode])
  const m=graph.metrics
  const isFolder=mode==='folders'
  function exportJson(){
    const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'})
    const url=URL.createObjectURL(blob)
    downloadFile(url,safeName(data.repository_name)+'-architecture.json')
    window.setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  function clearFilters(){setQuery('');setLanguage('all');setIncludeIsolated(true);setOnlyCycles(false);setFocus('all')}
  return <div className="arch-workspace">
    <div className="arch-mode-row">
      <div className="arch-mode-switch"><button className={mode==='files'?'active':''} onClick={()=>changeMode('files')}><Code2 size={17}/>Files</button><button className={mode==='folders'?'active':''} onClick={()=>changeMode('folders')}><Layers size={17}/>Folder modules</button></div>
      <div className="arch-exports"><button className="secondary-btn" onClick={onBrowse}><Folder size={15}/>Browse repository</button><button className="secondary-btn" onClick={exportJson}><Download size={15}/>Export JSON</button></div>
    </div>
    <div className="arch-metric-grid">
      <Metric label={isFolder?'Folders':'Indexed nodes'} value={m.nodes} detail={isFolder?'Immediate parent folders':'Includes indexed manifests'}/>
      <Metric label="Unique links" value={m.edges} detail={m.references+' import references'}/>
      <Metric label="Circular groups" value={m.cycle_groups} detail={m.cyclic_nodes+' nodes in groups'} tone={m.cycle_groups?'warn':'good'}/>
      <Metric label="Isolated nodes" value={m.isolated_nodes} detail="No links in this graph"/>
      <Metric label="Components" value={m.weak_components} detail="Weakly connected clusters"/>
      <Metric label="Mean fan-out" value={m.average_out_degree.toFixed(2)} detail="Unique outgoing links per node"/>
    </div>
    <section className="panel arch-graph-panel">
      <div className="arch-section-title"><div><h2>{isFolder?'Folder-level imports':'File dependency graph'}</h2><p>{isFolder?'Each node groups indexed files by their immediate parent folder. Internal folder links are not drawn.':'Arrows follow the direction of imports: importing file → referenced local file.'}</p></div><GitBranch size={22}/></div>
      {isFolder&&<p className="arch-notice">A folder-level cycle may be an artifact of grouping. Use the Files view to confirm actual circular imports.</p>}
      <div className="arch-filterbar">
        <label className="arch-search"><Search size={15}/><input aria-label="Search graph nodes" placeholder="Filter node paths…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
        <label>Language<select value={language} onChange={e=>setLanguage(e.target.value)}><option value="all">All languages</option>{availableLanguages.map(l=><option key={l}>{l}</option>)}</select></label>
        <label>Layout<select value={layout} onChange={e=>setLayout(e.target.value as Layout)}><option value="breadthfirst">Hierarchy</option><option value="cose">Force directed</option><option value="circle">Circle</option></select></label>
        <label>Focus<select value={focus} onChange={e=>setFocus(e.target.value as Focus)} disabled={!selectedNode}><option value="all">All matching</option><option value="neighbors">Direct neighbors</option><option value="dependencies">Direct dependencies</option><option value="dependents">Direct dependents</option></select></label>
        <button className="arch-reset" onClick={clearFilters}>Reset filters</button>
      </div>
      <div className="arch-toggles"><label><input type="checkbox" checked={includeIsolated} onChange={e=>setIncludeIsolated(e.target.checked)}/>Include isolated</label><label><input type="checkbox" checked={onlyCycles} onChange={e=>setOnlyCycles(e.target.checked)}/>Cycles only</label><button className="arch-reset" onClick={()=>{setSelected(null);setFocus('all')}} disabled={!selectedNode}>Clear selection</button><span>{view.nodes.length}/{view.totalNodes} matching nodes · {view.edges.length}/{view.totalEdges} matching links</span></div>
      {(view.nodes.length<view.totalNodes||view.edges.length<view.totalEdges)&&<p className="arch-notice">Display capped at 250 nodes and 1,000 links for responsiveness. Filter paths or select a hotspot to inspect more specific relations. Metrics and JSON export cover the full indexed graph.</p>}
      <div className="arch-graph-grid">
        <GraphCanvas nodes={view.nodes} edges={view.edges} layout={layout} selected={selected} onSelect={onSelect} exportName={safeName(data.repository_name)+'-'+mode}/>
        {selectedNode?<NodeDetails key={selectedNode.id} node={selectedNode} graph={graph} api={api} repoId={data.repository_id} onSelect={onSelect}/>:<section className="arch-inspector arch-no-selection"><Expand size={30}/><h3>Inspect a graph node</h3><p>Select a file, folder or hotspot to view its local dependencies, dependents and import evidence.</p></section>}
      </div>
      <div className="arch-legend">{availableLanguages.map(l=><span key={l}><i style={{background:COLORS[l]||'#94a7c4'}}/>{l}</span>)}<span><i className="arch-cycle-dot"/>Circular group</span></div>
    </section>
    <div className="arch-lower-grid">
      <section className="panel"><div className="arch-section-title"><div><h2>Coupling hotspots</h2><p>Top nodes ranked by fan-in + fan-out.</p></div></div>
        {graph.hotspots.length?<div className="arch-hotspot-list">{graph.hotspots.map(id=>{const node=byId.get(id);return node?<button key={id} className="arch-hotspot" onClick={()=>onSelect(id)}><div><strong>{node.path}</strong><small>{node.fan_in} incoming · {node.fan_out} outgoing</small></div><b>{node.coupling}</b><ArrowRight size={15}/></button>:null})}</div>:<p className="arch-muted">No resolved links to rank.</p>}
      </section>
      <section className="panel"><div className="arch-section-title"><div><h2>Circular groups</h2><p>Strongly connected components, not a count of all simple cycles.</p></div></div>
        {graph.cycles.length?<div className="arch-cycle-list">{graph.cycles.map(group=><details key={group.id}><summary>Group {group.id} · {group.size} nodes</summary>{group.members.map(id=><button key={id} className="arch-path-button" onClick={()=>onSelect(id)}>{byId.get(id)?.path??id}</button>)}</details>)}</div>:<div className="arch-cycle-clear"><GitBranch size={25}/><strong>No circular groups detected</strong><p>Based on resolved local imports in the current snapshot, not a guarantee of a cycle-free runtime system.</p></div>}
      </section>
    </div>
    <section className="panel arch-notes"><h2>How the metrics work</h2><p>Fan-in counts distinct importing nodes; fan-out counts distinct nodes imported. Coupling is their sum. Instability = fan-out / (fan-in + fan-out), undefined for isolated nodes. Directed density = links / (nodes × (nodes − 1)) = {m.density.toFixed(4)} for this view.</p><p>Results reflect the indexed snapshot. Python imports use AST evidence and JavaScript/TypeScript imports use approximate patterns. Dynamic imports, runtime API calls, unindexed files and unresolved external dependencies are not represented. High coupling is a review signal, not a confirmed design defect.</p>{data.warnings.length>0&&<details><summary>Index warnings ({data.warnings.length})</summary>{data.warnings.map((warning,i)=><p key={i}>{warning}</p>)}</details>}</section>
  </div>
}

function ArchitectureLoader({api,repo,onBrowse}:{api:string;repo:RepoOption;onBrowse:()=>void}){
  const [data,setData]=useState<Architecture|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    axios.get<Architecture>(api+'/api/repositories/'+repo.id+'/architecture',{timeout:20000})
      .then(({data})=>{if(active)setData(data)})
      .catch(err=>{if(active){const detail=axios.isAxiosError(err)?err.response?.data?.detail:undefined;setError(typeof detail==='string'?detail:'Could not load the architecture graph. Check backend port 8002 and retry.')}})
    return ()=>{active=false}
  },[api,repo.id,repo.scanned_at])
  if(error)return <section className="panel"><p className="arch-error" role="alert"><AlertTriangle size={18}/>{error}</p></section>
  if(!data)return <section className="panel arch-loading"><span className="spinner"/>Building architecture graph from indexed imports…</section>
  return <GraphWorkspace data={data} api={api} onBrowse={onBrowse}/>
}

export default function ArchitecturePage({api,repos,initialRepoId,onBrowse}:{api:string;repos:RepoOption[];initialRepoId:number|null;onBrowse:(id:number)=>void}){
  const [choice,setChoice]=useState<number|null>(initialRepoId)
  const [revision,setRevision]=useState(0)
  const repo=repos.find(r=>r.id===choice)??repos.find(r=>r.indexed)??repos[0]
  return <div className="arch-page">
    <section className="panel arch-select-panel"><div><h2>Repository architecture</h2><p>Explore directed dependencies in an indexed snapshot.</p></div><div><label htmlFor="arch-repo">Repository</label><select id="arch-repo" value={repo?.id??''} onChange={e=>setChoice(Number(e.target.value))} disabled={!repos.length}>{!repos.length&&<option value="">No repositories</option>}{repos.map(r=><option key={r.id} value={r.id}>{r.name}{r.indexed?'':' (Reindex required)'}</option>)}</select><button className="secondary-btn" onClick={()=>setRevision(r=>r+1)} disabled={!repo?.indexed}><RefreshCw size={15}/>Reload graph</button></div></section>
    {!repo?<section className="panel arch-loading">Import a ZIP or public GitHub repository to build a graph.</section>:!repo.indexed?<section className="panel arch-loading"><div><p>This Phase 1 repository has no source index. Reindex its original ZIP first.</p><button className="secondary-btn" onClick={()=>onBrowse(repo.id)}>Open repository</button></div></section>:<ArchitectureLoader key={repo.id+'-'+repo.scanned_at+'-'+revision} api={api} repo={repo} onBrowse={()=>onBrowse(repo.id)}/>}
  </div>
}

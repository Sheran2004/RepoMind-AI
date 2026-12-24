import { useEffect, useMemo, useState } from 'react'
import axios from 'axios'
import { ChevronDown, ChevronRight, FileCode2, Folder, GitBranch, Code2, Search, ArrowRight, AlertTriangle } from 'lucide-react'

type FileInfo = { id: number; path: string; language: string; line_count: number; size_bytes: number }
type SymbolInfo = { name: string; kind: string; line: number }
type ImportInfo = { specifier: string; line: number; targets: string[]; status: string }
type SourceFile = FileInfo & {content: string; symbols: SymbolInfo[]; imports: ImportInfo[]}
type Edge = {source: string; target: string; line: number; specifier: string}
type EdgePage = {items: Edge[]; total: number; offset: number; limit: number}
type TreeNode = {name: string; path: string; children: TreeNode[]; file?: FileInfo}

function makeTree(files: FileInfo[]) {
  const root: TreeNode = {name: '', path: '', children: []}
  for (const file of files) {
    let parent = root
    const parts = file.path.split('/')
    parts.forEach((name, index) => {
      const path = parts.slice(0,index+1).join('/')
      if (index === parts.length-1) {
        parent.children.push({name,path,children:[],file})
      } else {
        let child = parent.children.find(node => node.path===path && !node.file)
        if (!child) { child={name,path,children:[]}; parent.children.push(child) }
        parent=child
      }
    })
  }
  function sort(node: TreeNode) {
    node.children.sort((a,b)=>Number(!!a.file)-Number(!!b.file)||a.name.localeCompare(b.name))
    node.children.forEach(sort)
  }
  sort(root)
  return root.children
}

function TreeRow({node,selected,onSelect,depth,searching}:{node: TreeNode;selected:number|null;onSelect:(id:number)=>void;depth:number;searching:boolean}) {
  const [open,setOpen]=useState(depth<1)
  const shown=open||searching
  return <>
    <button className={'tree-row '+(node.file?.id===selected?'tree-selected':'')} style={{paddingLeft: 10+Math.min(depth,12)*14}} onClick={()=>node.file?onSelect(node.file.id):setOpen(!open)} title={node.path} aria-expanded={node.file?undefined:shown}>
      {node.file?<FileCode2 size={15}/>:<>{shown?<ChevronDown size={13}/>:<ChevronRight size={13}/>}<Folder size={15}/></>}
      <span>{node.name}</span>
      {node.file&&<small>{node.file.line_count}</small>}
    </button>
    {!node.file&&shown&&node.children.map(child=><TreeRow key={child.path} node={child} selected={selected} onSelect={onSelect} depth={depth+1} searching={searching}/>)}
  </>
}

export default function RepositoryInspector({api,repoId,revision}:{api:string;repoId:number;revision:string}) {
  const [files,setFiles]=useState<FileInfo[]>([])
  const [selected,setSelected]=useState<number|null>(null)
  const [file,setFile]=useState<SourceFile|null>(null)
  const [search,setSearch]=useState('')
  const [tab,setTab]=useState<'files'|'dependencies'>('files')
  const [edges,setEdges]=useState<EdgePage|null>(null)
  const [offset,setOffset]=useState(0)
  const [loading,setLoading]=useState(true)
  const [fileLoading,setFileLoading]=useState(false)
  const [edgeLoading,setEdgeLoading]=useState(false)
  const [error,setError]=useState('')
  const [lineStart,setLineStart]=useState(1)
  useEffect(()=>{
    let active=true
    axios.get<FileInfo[]>(api+'/api/repositories/'+repoId+'/files').then(({data})=>{
      if(!active)return
      setFiles(data)
      setFileLoading(data.length>0)
      setSelected(data[0]?.id??null)
      setLoading(false)
    }).catch(()=>{if(active){setError('Could not load indexed files.');setLoading(false)}})
    return ()=>{active=false}
  },[api,repoId,revision])
  useEffect(()=>{
    if(selected===null)return
    let active=true
    axios.get<SourceFile>(api+'/api/repositories/'+repoId+'/files/'+selected).then(({data})=>{
      if(active){setFile(data);setFileLoading(false);setLineStart(1)}
    }).catch(()=>{if(active){setError('Could not load source file.');setFileLoading(false)}})
    return ()=>{active=false}
  },[api,repoId,selected,revision])
  useEffect(()=>{
    if(tab!=='dependencies')return
    let active=true
    axios.get<EdgePage>(api+'/api/repositories/'+repoId+'/dependencies',{params:{offset,limit:100}}).then(({data})=>{
      if(active){setEdges(data);setEdgeLoading(false)}
    }).catch(()=>{if(active){setError('Could not load dependency relationships.');setEdgeLoading(false)}})
    return ()=>{active=false}
  },[api,repoId,offset,tab,revision])
  const tree=useMemo(()=>makeTree(files.filter(f=>f.path.toLowerCase().includes(search.toLowerCase()))),[files,search])
  const lines=useMemo(()=>{
    if(!file?.content)return []
    const result=file.content.split(/\r\n|\n|\r/)
    if(result[result.length-1]==='')result.pop()
    return result
  },[file])
  const visibleLines=lines.slice(lineStart-1,lineStart+299)
  function select(id:number){if(selected!==id){setSelected(id);setFileLoading(true);setFile(null);setError('')}}
  function jumpTo(line:number){
    setLineStart(Math.floor((Math.max(1,line)-1)/300)*300+1)
  }
  function openDependency(path:string){
    const target=files.find(f=>f.path===path)
    if(target){select(target.id);setTab('files')}
  }
  return <section className="panel inspector">
    <div className="panel-head"><div><h2>Repository intelligence</h2><p>Indexed files, source symbols and resolved import relationships</p></div><GitBranch size={19} className="muted-icon"/></div>
    <div className="inspect-tabs">
      <button className={tab==='files'?'active':''} onClick={()=>setTab('files')}><FileCode2 size={16}/>File explorer</button>
      <button className={tab==='dependencies'?'active':''} onClick={()=>{if(tab!=='dependencies'){setEdgeLoading(true);setTab('dependencies')}}}><GitBranch size={16}/>Dependencies</button>
    </div>
    {error&&<div className="alert" role="alert"><AlertTriangle size={16}/>{error}</div>}
    {tab==='files'? <div className="explorer-grid">
      <div className="file-tree">
        <div className="search"><Search size={15}/><input placeholder="Filter by file path" value={search} onChange={e=>setSearch(e.target.value)} aria-label="Filter files"/></div>
        <div className="tree-scroll">
          {loading?<p className="muted">Loading files...</p>:tree.length?tree.map(node=><TreeRow key={node.path} node={node} selected={selected} onSelect={select} depth={0} searching={!!search}/>):<p className="muted">No matching indexed files.</p>}
        </div>
      </div>
      <div className="source-pane">
        {fileLoading||loading?<div className="empty small">Loading source...</div>:file?<><div className="source-heading"><div><strong>{file.path}</strong><small>{file.language} · {file.line_count} lines · {Math.ceil(file.size_bytes/1024)} KiB</small></div><span className="language-chip">Read-only</span></div>
          <div className="code-scroll"><table className="code-table"><tbody>{visibleLines.map((line,i)=><tr key={lineStart+i}><td>{lineStart+i}</td><td><code>{line||' '}</code></td></tr>)}</tbody></table></div>
          <div className="pagination"><button className="secondary-btn" disabled={lineStart===1} onClick={()=>setLineStart(Math.max(1,lineStart-300))}>Previous</button><span>Lines {lines.length ? lineStart : 0}–{Math.min(lineStart+299,lines.length)} of {lines.length}</span><button className="secondary-btn" disabled={lineStart+300>lines.length} onClick={()=>setLineStart(lineStart+300)}>Next</button></div>
          <div className="analysis-split"><div><h3><Code2 size={16}/>Symbols ({file.symbols.length})</h3><div className="symbol-list">{file.symbols.length?file.symbols.map((symbol,i)=><button key={i} className="symbol-row" title={'Jump to source page containing line '+symbol.line} onClick={()=>jumpTo(symbol.line)}><span><strong>{symbol.name}</strong><small>{symbol.kind}</small></span><small>L{symbol.line}</small></button>):<p className="muted">No supported symbols identified.</p>}</div></div><div><h3><GitBranch size={16}/>Imports ({file.imports.length})</h3><div className="symbol-list">{file.imports.length?file.imports.map((imp,i)=><div className="import-row" key={i}><button onClick={()=>jumpTo(imp.line)} className="symbol-row"><span><strong>{imp.specifier}</strong><small>{imp.status}</small></span><small>L{imp.line}</small></button>{imp.targets.map(target=><button className="target-link" key={target} onClick={()=>openDependency(target)}><ArrowRight size={12}/>{target}</button>)}</div>):<p className="muted">No supported imports identified.</p>}</div></div></div>
        </>:<div className="empty small"><FileCode2 size={28}/>Select an indexed source file.</div>}
      </div>
    </div>:<div className="dependency-pane">
      <p className="muted">Importing file → referenced local file. Python AST and approximate JS/TS import patterns; unresolved or dynamic imports are not graph edges.</p>
      {edgeLoading?<div className="empty small">Loading relationships...</div>:edges?.items.length?<><div className="dependency-list">{edges.items.map((edge,i)=><div className="dependency-row" key={i}><button className="target-link" onClick={()=>openDependency(edge.source)}>{edge.source}</button><ArrowRight size={16}/><button className="target-link" onClick={()=>openDependency(edge.target)}>{edge.target}</button><small>{edge.specifier} · line {edge.line}</small></div>)}</div><div className="pagination"><button className="secondary-btn" disabled={!offset} onClick={()=>{setEdgeLoading(true);setOffset(Math.max(0,offset-100))}}>Previous</button><span>{offset+1}–{Math.min(offset+100,edges.total)} of {edges.total} relationships</span><button className="secondary-btn" disabled={offset+100>=edges.total} onClick={()=>{setEdgeLoading(true);setOffset(offset+100)}}>Next</button></div></>:<div className="empty small"><GitBranch size={28}/>No resolved local imports in this snapshot.</div>}
    </div>}
  </section>
}

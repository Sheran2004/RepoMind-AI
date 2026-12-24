import {useEffect,useMemo,useRef,useState} from 'react'
import axios from 'axios'
import {Activity,AlertTriangle,ArrowRight,BarChart3,BrainCircuit,Download,FileCode2,RefreshCw,Search,ShieldCheck} from 'lucide-react'
import './debt.css'
import './ml-risk.css'

type Repo={id:number;name:string;indexed:boolean;scanned_at?:string}
type Node={id:string;path:string;language:string;line_count:number;fan_in:number;fan_out:number;cycle_group:number|null}
type Graph={scanned_at:string;file_graph:{nodes:Node[]}}
type Change='implementation'|'interface'|'deletion'|'documentation'
type Eval={accuracy:number;precision:number;recall:number;f1:number;roc_auc?:number|null;brier?:number;confusion:{tp:number;tn:number;fp:number;fn:number}}
type Model={algorithm:string;method:string;target:string;data_origin:string;training:{seed:number;graphs:number;scenarios:number;train_rows:number;test_rows:number;train_groups:number;test_groups:number;train_positive:number;test_positive:number;epochs:number;l2:number;split:string};evaluation:{model:Eval;majority:Eval;heuristic_50:Eval;scope:string};limitations:string[]}
type Feature={key:string;label:string;value:number;standardized:number;weight:number;contribution:number;train_min:number;train_max:number;out_of_range:boolean}
type Prediction={repository_id:number;repository_name:string;scanned_at:string;method:string;data_origin:string;change_type:Change;changed_paths:string[];features:Record<string,number>;prediction:{score:number;model_output:number;class:number;label:string;threshold_score:number;logit:number;intercept:number;contributions:Feature[];out_of_range_features:string[]};impact_summary:{indexed_nodes:number;changed_count:number;full_reachable_count:number;full_direct_count:number;max_reached_depth:number;reach_share:number;test_recommendation_count:number};baseline:{score:number;level:string;method:string};index_warnings:string[];skipped:Record<string,number>;limitations:string[]}
const changes:Record<Change,string>={implementation:'Implementation / behavior',interface:'Interface / signature',deletion:'Removal / rename',documentation:'Documentation only'}
const pct=(v:number)=> (100*v).toFixed(1)+'%'
function errorText(e:unknown,fallback:string){const detail=axios.isAxiosError(e)?e.response?.data?.detail:undefined;return typeof detail==='string'?detail:fallback}
function exportJSON(data:Prediction){
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
  const link=document.createElement('a');link.href=url;link.download=(data.repository_name.replace(/[^\w.-]+/g,'_')||'repository')+'-ml-risk.json'
  document.body.appendChild(link);link.click();link.remove();window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function Metric({name,value,description}:{name:string;value:string|number;description?:string}){
  return <div className="ml-metric"><span>{name}</span><strong>{value}</strong>{description&&<small>{description}</small>}</div>
}
function ModelPanel({model}:{model:Model}){
  const t=model.training,e=model.evaluation,cm=e.model.confusion
  return <section className="panel"><div className="debt-head"><div><h2>Model evaluation</h2><p>{model.algorithm} · {model.method} · synthetic graph holdout</p></div><BarChart3 size={21}/></div>
    <div className="ml-grid four"><Metric name="Training scenarios" value={t.train_rows} description={t.train_groups+' graphs'}/><Metric name="Holdout scenarios" value={t.test_rows} description={t.test_groups+' unseen graphs'}/><Metric name="ROC-AUC" value={e.model.roc_auc==null?'–':e.model.roc_auc.toFixed(3)} description="Synthetic holdout"/><Metric name="Recall" value={pct(e.model.recall)} description="At fixed threshold 0.5"/></div>
    <div className="ml-table-wrap"><table className="ml-table"><thead><tr><th>Method</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>{([['Learned model',e.model],['Majority baseline',e.majority],['Impact heuristic ≥ 50',e.heuristic_50]] as [string,Eval][]).map(([name,v])=><tr key={name}><th>{name}</th><td>{pct(v.accuracy)}</td><td>{pct(v.precision)}</td><td>{pct(v.recall)}</td><td>{v.f1.toFixed(3)}</td></tr>)}</tbody></table></div>
    <div className="ml-eval-layout"><div><h3>Confusion matrix · learned model</h3><div className="ml-conf"><span/><small>Predicted positive</small><small>Predicted negative</small><small>Actual positive</small><div className="ml-correct"><strong>{cm.tp}</strong><small>True positive</small></div><div className="ml-wrong"><strong>{cm.fn}</strong><small>False negative</small></div><small>Actual negative</small><div className="ml-wrong"><strong>{cm.fp}</strong><small>False positive</small></div><div className="ml-correct"><strong>{cm.tn}</strong><small>True negative</small></div></div></div>
      <div><h3>Training protocol</h3><dl className="ml-def"><dt>Dataset</dt><dd>{t.scenarios} simulated changes across {t.graphs} generated graphs</dd><dt>Target</dt><dd>At least one simulated dependent break</dd><dt>Split</dt><dd>{t.split}</dd><dt>Positive labels</dt><dd>{t.train_positive}/{t.train_rows} train · {t.test_positive}/{t.test_rows} holdout</dd><dt>Optimizer</dt><dd>{t.epochs} full-batch gradient steps; L2 {t.l2}</dd><dt>Random seed</dt><dd>{t.seed}</dd></dl></div></div>
    <div className="ml-warning"><AlertTriangle size={18}/><p>The holdout is synthetic, not observed production defects. Low recall and false negatives matter even if accuracy is high; compare the heuristic baseline before interpreting this model.</p></div>
  </section>
}
function Result({result}:{result:Prediction}){
  const pred=result.prediction,summary=result.impact_summary
  const scale=Math.max(.01,...pred.contributions.map(f=>Math.abs(f.contribution)))
  return <>
    <div className="debt-head ml-report-head"><div><h2>Change risk experiment</h2><p>{result.repository_name} · {changes[result.change_type]} · snapshot {new Date(result.scanned_at).toLocaleString()}</p></div><button className="secondary-btn" onClick={()=>exportJSON(result)}><Download size={16}/>Export JSON</button></div>
    <div className="ml-grid four"><Metric name="Selected changes" value={summary.changed_count}/><Metric name="Direct dependents" value={summary.full_direct_count}/><Metric name="Potentially affected" value={summary.full_reachable_count}/><Metric name="Farthest import hop" value={summary.max_reached_depth}/></div>
    <section className="panel"><div className="debt-head"><div><h2>Model output vs. static baseline</h2><p>Different methods and targets. Neither score establishes real failure probability.</p></div><Activity size={21}/></div>
      <div className="ml-score-grid"><article className="ml-score"><span>Learned score · synthetic target</span><strong>{pred.score.toFixed(2)}<small>/100</small></strong><div className="ml-track"><div style={{width:pred.score+'%'}}/></div><p>{pred.label} · threshold 50</p></article><article className="ml-score baseline"><span>Phase 4 heuristic review points</span><strong>{result.baseline.score.toFixed(1)}<small>/100</small></strong><div className="ml-track"><div style={{width:result.baseline.score+'%'}}/></div><p>{result.baseline.level} · fixed heuristic</p></article></div>
      <div className="ml-note"><ShieldCheck size={17}/><p>The learned score represents similarity to simulated dependent-break outcomes only. It is not the probability that a real change will fail.</p></div>
      {pred.out_of_range_features.length>0&&<div className="ml-warning"><AlertTriangle size={18}/><p>Outside observed training range: {pred.out_of_range_features.join(', ')}. This scenario requires extrapolation.</p></div>}
      {!!result.index_warnings.length&&<div className="ml-warning"><AlertTriangle size={18}/><p>{result.index_warnings.join(' · ')}</p></div>}
      <details><summary>Selected files ({result.changed_paths.length})</summary><ul>{result.changed_paths.map(p=><li key={p}>{p}</li>)}</ul></details>
    </section>
    <section className="panel"><div className="debt-head"><div><h2>Explainable feature contributions</h2><p>Positive contributions raise the model logit; negative contributions lower it relative to the training mean.</p></div><BrainCircuit size={20}/></div>
      <div className="ml-grid three"><Metric name="Intercept" value={pred.intercept.toFixed(3)}/><Metric name="Total logit" value={pred.logit.toFixed(3)}/><Metric name="Reachable share" value={pct(summary.reach_share)}/></div>
      <div className="ml-table-wrap"><table className="ml-table ml-feature-table"><thead><tr><th>Feature</th><th>Value</th><th>Training range</th><th>Contribution (log-odds)</th></tr></thead><tbody>{pred.contributions.map(f=><tr key={f.key}><th>{f.label}{f.out_of_range&&<small className="ml-out">Out of range</small>}</th><td>{f.key==='reach_share'?pct(f.value):f.value}</td><td>{f.key==='reach_share'?pct(f.train_min)+' – '+pct(f.train_max):f.train_min+' – '+f.train_max}</td><td><div className="ml-contribution"><div className="ml-diverging"><div className={f.contribution>=0?'positive':'negative'} style={{width:Math.abs(f.contribution)/scale*50+'%'}}/></div><span>{f.contribution>=0?'+':''}{f.contribution.toFixed(3)}</span></div></td></tr>)}</tbody></table></div>
      <p>Contribution = standardized feature × learned coefficient. Intercept + unrounded contributions = total logit. These are not causal explanations or SHAP values.</p>
    </section>
  </>
}
function Workspace({api,repo,model,onImpact}:{api:string;repo:Repo;model:Model|null;onImpact:(id:number)=>void}){
  const [graph,setGraph]=useState<Graph|null>(null)
  const [revision,setRevision]=useState(0)
  const [error,setError]=useState('')
  const [selected,setSelected]=useState<string[]>([])
  const [filter,setFilter]=useState('')
  const [change,setChange]=useState<Change>('implementation')
  const [busy,setBusy]=useState(false)
  const [result,setResult]=useState<Prediction|null>(null)
  const mounted=useRef(true)
  useEffect(()=>{
    mounted.current=true
    const controller=new AbortController()
    axios.get<Graph>(api+'/api/repositories/'+repo.id+'/architecture',{signal:controller.signal,timeout:20000})
      .then(({data})=>{if(!controller.signal.aborted)setGraph(data)})
      .catch(e=>{if(!controller.signal.aborted)setError(errorText(e,'Could not load the indexed snapshot.'))})
    return()=>{mounted.current=false;controller.abort()}
  },[api,repo.id,revision])
  const nodes=useMemo(()=>graph?.file_graph.nodes.filter(n=>n.path.toLowerCase().includes(filter.trim().toLowerCase()))??[],[graph,filter])
  async function predict(){
    if(!graph||!model||!selected.length||busy)return
    setBusy(true);setError('');setResult(null)
    try{const {data}=await axios.post<Prediction>(api+'/api/repositories/'+repo.id+'/ml-risk/predict',{changed_paths:selected,change_type:change,expected_scanned_at:graph.scanned_at},{timeout:60000});if(mounted.current)setResult(data)}
    catch(e){if(mounted.current)setError(errorText(e,'Could not compute model output.'))}
    finally{if(mounted.current)setBusy(false)}
  }
  function toggle(path:string){
    setSelected(prev=>prev.includes(path)?prev.filter(p=>p!==path):prev.length<20?[...prev,path]:prev)
    setResult(null)
  }
  return <>
    {error&&<div className="panel debt-error" role="alert"><AlertTriangle size={19}/>{error}</div>}
    <section className="panel"><div className="debt-head"><div><h2>Configure a change scenario</h2><p>Select one or more existing indexed files. This does not edit or execute the repository.</p></div><button className="secondary-btn" disabled={busy} onClick={()=>{setGraph(null);setError('');setSelected([]);setResult(null);setRevision(n=>n+1)}}><RefreshCw size={15}/>Reload files</button></div>
      <div className="ml-config"><div><div className="ml-list-heading"><strong>Changed files ({selected.length}/20)</strong><button className="plain-link" disabled={busy} onClick={()=>{setSelected([]);setResult(null)}}>Clear all</button></div><div className="ml-search"><Search size={17}/><input value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Filter indexed file paths…" aria-label="Filter indexed file paths"/></div>
        <div className="ml-files">{graph===null?<p>Loading indexed files…</p>:nodes.length===0?<p>No matching files.</p>:nodes.map(n=><label key={n.id} className={'ml-file '+(selected.includes(n.path)?'selected':'')}><input type="checkbox" checked={selected.includes(n.path)} disabled={busy||selected.length===20&&!selected.includes(n.path)} onChange={()=>toggle(n.path)}/><FileCode2 size={17}/><span><strong>{n.path}</strong><small>{n.language} · fan-in {n.fan_in} · {n.line_count} lines</small></span></label>)}</div>
        <div className="ml-chips">{selected.map(p=><button key={p} disabled={busy} onClick={()=>toggle(p)} aria-label={'Remove '+p}>{p} ×</button>)}</div>
      </div><div><label className="ml-label">Change category<select disabled={busy} value={change} onChange={e=>{setChange(e.target.value as Change);setResult(null)}}>{Object.entries(changes).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label><p>The full reverse import graph supplies the model features, not a source diff or runtime test result.</p><button className="primary-btn ml-predict" disabled={!graph||!model||!selected.length||busy} onClick={()=>void predict()}><BrainCircuit size={18}/>{busy?'Computing…':'Calculate ML score'}</button><button className="secondary-btn ml-predict" disabled={busy} onClick={()=>onImpact(repo.id)}>Open Impact Analysis <ArrowRight size={16}/></button></div></div>
    </section>
    {result&&<Result result={result}/>}
  </>
}
export default function MLRiskPage({api,repos,initialRepoId,onImpact}:{api:string;repos:Repo[];initialRepoId:number|null;onImpact:(id:number)=>void}){
  const [chosen,setChosen]=useState<number|null>(initialRepoId)
  const [model,setModel]=useState<Model|null>(null)
  const [error,setError]=useState('')
  const [revision,setRevision]=useState(0)
  useEffect(()=>{
    const controller=new AbortController()
    axios.get<Model>(api+'/api/ml-risk/model',{signal:controller.signal,timeout:10000})
      .then(({data})=>{if(!controller.signal.aborted)setModel(data)})
      .catch(e=>{if(!controller.signal.aborted)setError(errorText(e,'Could not load the trained model.'))})
    return()=>controller.abort()
  },[api,revision])
  const repo=repos.find(r=>r.indexed&&r.id===chosen)??repos.find(r=>r.indexed)
  return <div className="ml-page debt-page"><section className="panel"><div className="debt-head"><div><h2>ML change-risk research</h2><p>Trainable logistic regression on graph-derived features.</p></div><BrainCircuit size={22}/></div><div className="ml-warning"><AlertTriangle size={19}/><p><strong>Synthetic research model.</strong> Model scores and benchmark metrics describe a controlled graph simulation, not observed change failures. Use them for research and comparison, not deployment decisions.</p></div>
    {error&&<div className="debt-error" role="alert"><AlertTriangle size={17}/>{error}<button className="secondary-btn" onClick={()=>{setError('');setModel(null);setRevision(r=>r+1)}}>Retry</button></div>}
    <div className="ml-top"><label className="ml-label">Repository<select value={repo?.id??''} disabled={!repo} onChange={e=>setChosen(Number(e.target.value))}><option value="" disabled>Import an indexed repository</option>{repos.filter(r=>r.indexed).map(r=><option value={r.id} key={r.id}>{r.name}</option>)}</select></label><div><small>Model status</small><strong className={model?'ml-ready':''}>{model?'Loaded · logistic regression':error?'Unavailable':'Loading…'}</strong></div></div></section>
    {repo?<Workspace key={repo.id+':'+(repo.scanned_at??'')} api={api} repo={repo} model={model} onImpact={onImpact}/>:<section className="panel"><h2>No indexed repository</h2><p>Import a ZIP or public GitHub repository first.</p></section>}
    {model&&<><ModelPanel model={model}/><section className="panel"><h2>Interpretation and limitations</h2><ul className="ml-limitations">{model.limitations.map(l=><li key={l}>{l}</li>)}</ul></section></>}
  </div>
}

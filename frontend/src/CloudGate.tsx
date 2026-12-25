import {useEffect, useState} from 'react'
import axios from 'axios'
import {ArrowRight, BrainCircuit, GitBranch, ShieldCheck, Timer} from 'lucide-react'
import App from './App'
import './cloud.css'

type Session={expires_in_seconds:number;max_repositories:number;max_archive_bytes:number}
function errorText(e:unknown) {
  const detail=axios.isAxiosError(e)?e.response?.data?.detail:undefined
  return typeof detail==='string'?detail:'Unable to reach the hosted demo. Please retry.'
}
export default function CloudGate(){
  const [session,setSession]=useState<Session|null>(null)
  const [checking,setChecking]=useState(true)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    if(location.hash.includes('access_token=')||location.hash.includes('refresh_token=')||location.hash.includes('error_description='))history.replaceState(null,'',location.pathname+location.search)
    const handler=axios.interceptors.response.use(r=>r,e=>{
      if(active&&e.response?.status===401)setSession(null)
      return Promise.reject(e)
    })
    axios.get<Session>('/api/cloud/session',{timeout:15000}).then(r=>{if(active)setSession(r.data)})
      .catch(e=>{if(active&&e.response?.status!==401)setError(errorText(e))})
      .finally(()=>{if(active)setChecking(false)})
    return ()=>{active=false;axios.interceptors.response.eject(handler)}
  },[])
  useEffect(()=>{
    if(!session)return
    const timer=window.setTimeout(()=>{setSession(null);setError('Your temporary workspace expired. Start a new session.')},session.expires_in_seconds*1000)
    return ()=>window.clearTimeout(timer)
  },[session])
  async function start(){
    setBusy(true);setError('')
    try{const {data}=await axios.post<Session>('/api/cloud/session',{}, {timeout:15000});setSession(data)}
    catch(e){setError(errorText(e))}
    finally{setBusy(false)}
  }
  async function end(){
    if(busy||!window.confirm('End this workspace and delete its server-side repository data?'))return
    setBusy(true);setError('')
    try{await axios.delete('/api/cloud/session',{timeout:15000});setSession(null)}
    catch(e){setError(errorText(e))}
    finally{setBusy(false)}
  }
  if(session)return <>{error&&<div className="cloud-global-error" role="alert">{error}</div>}<App onEndSession={()=>void end()} endingSession={busy}/></>
  return <div className="cloud-landing">
    <section className="cloud-card">
      <div className="cloud-brand"><span className="brand-mark"><BrainCircuit size={26}/></span><span>RepoMind <strong>AI</strong></span><span className="version-tag">v1.4.0 · CLOUD DEMO</span></div>
      <h1>Understand your codebase in the browser.</h1>
      <p>Explore dependency graphs, change impact, technical debt, static security signals and source evidence. No software installation required.</p>
      <div className="cloud-rules">
        <div><GitBranch size={21}/><span><strong>Public source only</strong><small>Use a small public GitHub repository or public ZIP you have permission to analyze, or our built-in sample. ZIP limit: 3 MiB. Never import secrets or confidential code.</small></span></div>
        <div><Timer size={21}/><span><strong>Temporary workspace</strong><small>Two repositories, 30-minute session. Data is removed on expiry or server restart. Export indexed ZIPs or optionally keep two device-local public-source copies. Optional account copies can be restored on other devices when storage is enabled. Ending a workspace leaves saved copies intact.</small></span></div>
        <div><ShieldCheck size={21}/><span><strong>Read-only analysis</strong><small>Source is not executed. Lexical search and evidence-only questions are supported. An optional invited Gemini beta uses only the synthetic sample. Optional browser embeddings download model files and run on your device, not the cloud server.</small></span></div>
      </div>
      {error&&<div className="alert" role="alert">{error}</div>}
      <button className="primary-btn" disabled={checking||busy} onClick={()=>void start()}>{checking?'Checking workspace…':busy?'Creating workspace…':'Start temporary workspace'}<ArrowRight size={19}/></button>
      <a className="cloud-source" href="https://github.com/Sheran2004/RepoMind-AI" target="_blank" rel="noreferrer">View source and full local version</a>
    </section>
  </div>
}

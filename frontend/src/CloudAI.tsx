import {useEffect,useState} from 'react'
import axios from 'axios'
import {BrainCircuit,ShieldCheck} from 'lucide-react'
import './cloud-ai.css'

type AIStatus={enabled:boolean;signed_in:boolean;questions:Record<string,string>;model:string|null;global_daily_limit:number;user_daily_limit:number;minimum_seconds_between_calls:number;daily_reset_at:string}
function message(e:unknown){
  const detail=axios.isAxiosError(e)?e.response?.data?.detail:undefined
  return typeof detail==='string'?detail:'AI beta request failed. Lexical evidence is still available.'
}
export default function CloudAI<T>({api,repoId,sample,ready,onAnswer}:{api:string;repoId:number;sample:boolean;ready:boolean;onAnswer:(result:T)=>void}){
  const [status,setStatus]=useState<AIStatus|null>(null)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [eligible,setEligible]=useState(false)
  const [consent,setConsent]=useState(false)
  const [email,setEmail]=useState('')
  const [password,setPassword]=useState('')
  const [question,setQuestion]=useState('cart')
  useEffect(()=>{
    const controller=new AbortController()
    axios.get<AIStatus>(api+'/api/cloud/ai/status',{signal:controller.signal,timeout:10000})
      .then(({data})=>{if(!controller.signal.aborted)setStatus(data)})
      .catch(()=>{if(!controller.signal.aborted)setError('Could not check AI beta status.')})
    return()=>controller.abort()
  },[api])
  async function login(){
    if(!status||busy||!eligible||!email.trim()||!password)return
    setBusy(true);setError('')
    try{
      await axios.post(api+'/api/cloud/ai/login',{email:email.trim(),password,eligible},{timeout:30000})
      setStatus({...status,signed_in:true})
    }catch(e){setStatus({...status,signed_in:false});setError(message(e))}
    finally{setPassword('');setEmail('');setBusy(false)}
  }
  async function logout(){
    if(!status||busy)return
    setBusy(true);setError('')
    try{await axios.post(api+'/api/cloud/ai/logout',{});setStatus({...status,signed_in:false});setConsent(false);setEligible(false)}
    catch(e){setError(message(e))}
    finally{setBusy(false)}
  }
  async function ask(){
    if(!status?.signed_in||!ready||!sample||!eligible||!consent||busy)return
    setBusy(true);setError('')
    try{const {data}=await axios.post<T>(api+'/api/cloud/ai/ask/'+repoId,{question_id:question,eligible,consent},{timeout:90000});onAnswer(data)}
    catch(e){
      setError(message(e))
      if(axios.isAxiosError(e)&&e.response?.status===403){
        try{
          const {data}=await axios.get<AIStatus>(api+'/api/cloud/ai/status',{timeout:10000})
          setStatus(data)
          if(!data.signed_in)setConsent(false)
        }catch{/* Keep the original error. No automatic generation retry. */}
      }
    }
    finally{setBusy(false)}
  }
  if(!status?.enabled)return <section className="panel"><h2>Gemini beta</h2><p>{error||'Not enabled for this deployment. Evidence-only retrieval remains available.'}</p></section>
  return <section className="panel cloud-ai-panel">
    <div className="debt-head"><div><h2>Gemini AI · invited beta</h2><p>Approved adult developers only. Synthetic sample and preset questions only.</p></div><BrainCircuit size={22}/></div>
    <div className="rag-note"><ShieldCheck size={18}/><span>Free Gemini may use submitted material to improve its products. The server sends only preset questions and the unchanged bundled sample. No imported repository or account details are sent. <a href="https://ai.google.dev/gemini-api/terms" target="_blank" rel="noreferrer">Provider terms</a>.</span></div>
    <p>{status.model} · {status.user_daily_limit} attempts/account/day · {status.global_daily_limit} shared attempts/day · at least {status.minimum_seconds_between_calls}s between calls. Daily reset: {new Date(status.daily_reset_at).toLocaleString()} (your local time). Provider limits may be lower.</p>
    {error&&<div role="alert" className="debt-error">{error}</div>}
    <label className="cloud-ai-check"><input type="checkbox" checked={eligible} disabled={busy} onChange={e=>setEligible(e.target.checked)}/><span>I am 18+, an approved professional developer, and currently in an eligible free-API region outside the EEA, UK and Switzerland.</span></label>
    {!status.signed_in?<form onSubmit={e=>{e.preventDefault();void login()}}>
      <div className="rag-filters cloud-ai-login"><label>Invited email<input type="email" autoComplete="username" maxLength={254} value={email} onChange={e=>setEmail(e.target.value)} disabled={busy}/></label><label>Password<input type="password" autoComplete="current-password" maxLength={256} value={password} onChange={e=>setPassword(e.target.value)} disabled={busy}/></label></div>
      <button className="primary-btn" type="submit" disabled={!eligible||!email.trim()||!password||busy}>{busy?'Signing in…':'Sign in to beta'}</button>
    </form>:<>
      <button className="secondary-btn" onClick={()=>void logout()} disabled={busy}>Sign out of beta</button>
      {!sample?<p>Load and select the built-in RepoMind Integration Demo to use Gemini.</p>:!ready?<p>Build the sample's lexical index in Code Search first.</p>:<>
      <div className="rag-controls cloud-ai-question"><label>Preset question<select value={question} onChange={e=>setQuestion(e.target.value)} disabled={busy}>{Object.entries(status.questions).map(([id,q])=><option value={id} key={id}>{q}</option>)}</select></label></div>
      <label className="cloud-ai-check"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} disabled={busy}/><span>I agree to send this synthetic sample evidence and preset question to Gemini.</span></label>
      <button className="primary-btn" disabled={busy||!eligible||!consent} onClick={()=>void ask()}><BrainCircuit size={18}/>{busy?'Generating…':'Ask Gemini'}</button>
      </>}
    </>}
  </section>
}

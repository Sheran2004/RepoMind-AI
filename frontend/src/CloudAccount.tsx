import {useEffect,useState} from 'react'
import axios from 'axios'
import {Cloud,LockKeyhole,X} from 'lucide-react'

type AccountStatus={enabled:boolean;signup_enabled:boolean;signed_in:boolean}
type Copy={id:string;name:string;bytes:number;saved_at:string}
type Repo={id:number;name:string;indexed:boolean}
const root='/api/cloud/account'
function detail(e:unknown){const d=axios.isAxiosError(e)?e.response?.data?.detail:undefined;return typeof d==='string'?d:'Account operation failed. Try again.'}
export default function CloudAccount({repos,close,onRestore,onEnd,locked}:{repos:Repo[];close:()=>void;onRestore:()=>Promise<void>;onEnd?:()=>void;locked:boolean}){
 const [status,setStatus]=useState<AccountStatus|null>(null)
 const [copies,setCopies]=useState<Copy[]>([])
 const [email,setEmail]=useState(''),[password,setPassword]=useState('')
 const [error,setError]=useState(''),[notice,setNotice]=useState('')
 const [busy,setBusy]=useState(false),[chosen,setChosen]=useState<number|null>(null)
 const repo=repos.find(r=>r.id===chosen&&r.indexed)||repos.find(r=>r.indexed)
 useEffect(()=>{const controller=new AbortController();async function init(){try{const {data}=await axios.get<AccountStatus>(root+'/status',{signal:controller.signal,timeout:15000});setStatus(data);if(data.signed_in){const r=await axios.get<{copies:Copy[]}>(root+'/copies',{signal:controller.signal,timeout:30000});setCopies(r.data.copies)}}catch(e){if(!controller.signal.aborted)setError(detail(e))}}void init();return()=>controller.abort()},[])
 async function refresh(){const {data}=await axios.get<{copies:Copy[]}>(root+'/copies',{timeout:30000});setCopies(data.copies)}
 async function run(action:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await action()}catch(e){setError(detail(e))}finally{setBusy(false)}}
 async function auth(signup:boolean){await run(async()=>{try{const {data}=await axios.post(root+(signup?'/signup':'/login'),{email,password},{timeout:30000});if(signup)setNotice(data.message);else {setStatus(s=>s&&({...s,signed_in:true}));await refresh()}}finally{setPassword('')}})}
 async function save(){if(!repo||!window.confirm('Save this indexed public source in your cloud account until you delete it? Do not save confidential code or secrets.'))return;await run(async()=>{await axios.post(root+'/save/'+repo.id,{public_source:true},{timeout:45000});await refresh();setNotice('Account copy saved.')})}
 async function restore(copy:Copy){if(!window.confirm('Restore this public source into the temporary workspace? Reports and indexes will be recomputed.'))return;await run(async()=>{await axios.post(root+'/restore/'+copy.id,{public_source:true},{timeout:45000});await onRestore();setNotice('Copy restored as a new ZIP repository.')})}
 async function remove(copy:Copy){if(!window.confirm('Permanently delete this cloud account copy?'))return;await run(async()=>{await axios.delete(root+'/copies/'+copy.id,{timeout:30000});await refresh();setNotice('Account copy deleted.')})}
 return <section className="panel"><div className="panel-head"><div><h2><Cloud size={20}/> Cloud account</h2><p>Optional cross-device public-source snapshots. Guest tools and Gemini beta sign-in remain separate.</p></div><button className="icon-btn" aria-label="Close account panel" disabled={busy} onClick={close}><X size={18}/></button></div>
 {error&&<div className="alert" role="alert">{error}</div>}{notice&&<p className="cs-ready" role="status">{notice}</p>}
 {!status?<p>Checking account storage…</p>:!status.enabled?<p>Cloud account storage is not configured. Saved browser copies and ZIP download still work.</p>:!status.signed_in?<>
 <p>Sign in before importing a repository. Use your own confirmed account; do not share passwords. {status.signup_enabled?'Registration requires confirmation by email.':'Registration is invite-only until the operator enables confirmed public sign-up.'}</p>
 {repos.length>0?<p>End this workspace and start an empty one before signing in.</p>:<form className="cloud-account-form" onSubmit={e=>{e.preventDefault();void auth(false)}}><label>Email<input autoComplete="email" type="email" value={email} maxLength={254} required onChange={e=>setEmail(e.target.value)}/></label><label>Password<input autoComplete="current-password" type="password" value={password} maxLength={256} required onChange={e=>setPassword(e.target.value)}/></label><div className="management-buttons"><button className="primary-btn" disabled={busy||locked||!email||!password}><LockKeyhole size={16}/>Sign in</button>{status.signup_enabled&&<button type="button" className="secondary-btn" disabled={busy||locked||!email||password.length<12} onClick={()=>void auth(true)}>Register</button>}</div></form>}
 </>:<><p>Signed in to account storage. Two saved copies per account, 3 MiB each; shared capacity applies. Ending workspace signs out but keeps saved copies.</p><div className="management-buttons"><button className="secondary-btn" disabled={busy||locked} onClick={onEnd}>End workspace & sign out</button><button className="secondary-btn" disabled={busy||locked} onClick={()=>void run(refresh)}>Refresh saved copies</button></div>
 <div className="cloud-account-form"><label>Repository to save<select value={repo?.id??''} onChange={e=>setChosen(Number(e.target.value))} disabled={busy||locked||!repo}><option value="" disabled>Import first</option>{repos.filter(r=>r.indexed).map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><button className="primary-btn" disabled={busy||locked||!repo||copies.length>=2} onClick={()=>void save()}>Save to account</button></div>
 {copies.length===0?<p>No cloud account snapshots saved yet.</p>:copies.map(c=><div className="repo-management" key={c.id}><span><strong>{c.name}</strong> · {(c.bytes/1024).toFixed(1)} KiB · {new Date(c.saved_at).toLocaleString()}</span><div className="management-buttons"><button className="secondary-btn" onClick={()=>void restore(c)} disabled={busy||locked||repos.length>=2}>Restore</button><button className="danger-btn" onClick={()=>void remove(c)} disabled={busy||locked}>Delete cloud copy</button></div></div>)}</>}
 </section>
}

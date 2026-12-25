// Optional, device-local public source copies. Never store session cookies,
// account credentials, raw uploads, or original excluded files.
const DB_NAME = 'repomind-public-snapshots-v1'
const STORE = 'snapshots'
const MAX_COPIES = 2
const MAX_BYTES = 3 * 1024 * 1024

export type SavedSnapshot = {
  id: string
  name: string
  savedAt: string
  archive: Blob
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1)
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, {keyPath:'id'})
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(new Error('Browser storage is unavailable. Download a ZIP instead.'))
    req.onblocked = () => reject(new Error('Close other RepoMind tabs and try again.'))
  })
}

export async function listSaved(): Promise<SavedSnapshot[]> {
  const db=await openDb()
  try {
    return await new Promise((resolve,reject)=>{
      const req=db.transaction(STORE,'readonly').objectStore(STORE).getAll()
      req.onsuccess=()=>resolve((req.result as SavedSnapshot[]).sort((a,b)=>b.savedAt.localeCompare(a.savedAt)))
      req.onerror=()=>reject(new Error('Could not read browser-saved copies.'))
    })
  }finally{db.close()}
}

export async function saveSnapshot(name:string, archive:Blob):Promise<void>{
  if(archive.size>MAX_BYTES || archive.size===0)throw new Error('Snapshot exceeds the 3 MiB limit.')
  const db=await openDb()
  try{
    await new Promise<void>((resolve,reject)=>{
      const tx=db.transaction(STORE,'readwrite')
      const store=tx.objectStore(STORE)
      let failure='Could not save the snapshot in this browser.'
      const count=store.count()
      count.onsuccess=()=>{
        if(count.result>=MAX_COPIES){failure='Two saved copies maximum. Delete an older copy first.';tx.abort();return}
        store.add({id:crypto.randomUUID(),name:name.slice(0,180),savedAt:new Date().toISOString(),archive})
      }
      tx.oncomplete=()=>resolve()
      tx.onabort=()=>reject(new Error(failure))
      tx.onerror=()=>reject(new Error(failure))
    })
  }finally{db.close()}
}

export async function deleteSaved(id:string):Promise<void>{
  const db=await openDb()
  try{
    await new Promise<void>((resolve,reject)=>{
      const tx=db.transaction(STORE,'readwrite')
      tx.objectStore(STORE).delete(id)
      tx.oncomplete=()=>resolve()
      tx.onabort=()=>reject(new Error('Could not delete browser copy.'))
      tx.onerror=()=>reject(new Error('Could not delete browser copy.'))
    })
  }finally{db.close()}
}

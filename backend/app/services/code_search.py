"""Snapshot-scoped code retrieval: BM25, optional local dense vectors, rank fusion.
No imported code is executed. The only embedding provider is local Ollama.
"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import json
import math
import re
import struct
import threading
import time

import httpx
from app import store

METHOD="search-v1"
MODEL="all-minilm:latest"
OLLAMA_URL="http://127.0.0.1:11434"
MAX_CHUNKS=3000
MAX_EMBED_CHUNKS=1000
MAX_LINES=24
OVERLAP=4
MAX_CHARS=1400
MAX_LINE_CHARS=400
BATCH_SIZE=16
MAX_DIMENSION=2048
BUILD_LOCK=threading.Lock()
TOKEN=re.compile(r"[A-Za-z0-9_]+")
CAMEL=re.compile(r"([a-z0-9])([A-Z])")
STOP={"a","an","and","are","as","at","be","by","can","for","from","how","i","in","is","it","of","on","or","that","the","this","to","what","where","which","with"}

SCHEMA="""
CREATE TABLE IF NOT EXISTS code_search_indexes(
 repository_id INTEGER PRIMARY KEY REFERENCES repo_snapshots(repository_id) ON DELETE CASCADE,
 scanned_at TEXT NOT NULL,
 built_at TEXT NOT NULL,
 method TEXT NOT NULL,
 metadata TEXT NOT NULL,
 model_digest TEXT,
 dimension INTEGER
);
CREATE TABLE IF NOT EXISTS code_search_chunks(
 repository_id INTEGER NOT NULL REFERENCES code_search_indexes(repository_id) ON DELETE CASCADE,
 chunk_no INTEGER NOT NULL, file_id INTEGER NOT NULL REFERENCES source_files(id) ON DELETE CASCADE,
 path TEXT NOT NULL, language TEXT NOT NULL, start_line INTEGER NOT NULL, end_line INTEGER NOT NULL,
 symbols TEXT NOT NULL, excerpt TEXT NOT NULL, truncated INTEGER NOT NULL,
 terms TEXT NOT NULL, term_count INTEGER NOT NULL, vector BLOB,
 PRIMARY KEY(repository_id,chunk_no)
);
"""
class SearchError(Exception):
    def __init__(self,status,message):
        super().__init__(message)
        self.status=status
        self.message=message

def initialize():
    with closing(store.connect()) as db:
        db.executescript(SCHEMA)

def tokens(text,remove_stop=True):
    result=[]
    for match in TOKEN.finditer(text):
        original=match.group()
        if len(original)>100:continue
        lower=original.lower()
        parts=CAMEL.sub(r"\1 \2",original).replace("_"," ").lower().split()
        words=[lower]+[part for part in parts if part!=lower]
        result.extend(word for word in words if word and (not remove_stop or word not in STOP))
    return result

def chunk_file(row):
    lines=row["content"].splitlines()
    symbols=json.loads(row["symbols"])
    symbols=sorted((s for s in symbols if isinstance(s.get("line"),int) and isinstance(s.get("name"),str)),key=lambda s:s["line"])
    # Existing parser symbol starts are used as preferred boundaries, not inferred call graphs.
    anchors={s["line"]-1 for s in symbols}
    start=0
    nearest=None
    sy=0
    while start<len(lines):
        if not lines[start].strip() and start+1<len(lines):
            start+=1
            continue
        parts=[]
        length=0
        end=start
        truncated=False
        while end<len(lines) and end-start<MAX_LINES:
            if end-start>=8 and end in anchors:break
            actual=lines[end]
            line=actual[:MAX_LINE_CHARS]
            if len(actual)>MAX_LINE_CHARS:
                line+=" …"
            if parts and length+len(line)+1>MAX_CHARS:break
            if len(actual)>MAX_LINE_CHARS:truncated=True
            parts.append(line)
            length+=len(line)+1
            end+=1
        # Always progress even on blank or oversized input.
        if end==start:
            end=start+1
            parts=[lines[start][:MAX_LINE_CHARS]]
            truncated=True
        while sy<len(symbols) and symbols[sy]["line"]<=start+1:
            nearest=symbols[sy]["name"]
            sy+=1
        names=[]
        if nearest:names.append(nearest)
        names.extend(s["name"] for s in symbols[sy:] if s["line"]<=end)
        names=list(dict.fromkeys(names))[:12]
        excerpt="\n".join(parts)
        if excerpt.strip():
            term_list=tokens(excerpt)+tokens(row["path"])*2+tokens(" ".join(names))*2
            counts=Counter(term_list)
            yield {"file_id":row["id"],"path":row["path"],"language":row["language"],
                   "start_line":start+1,"end_line":end,"symbols":names,"excerpt":excerpt,
                   "truncated":truncated,"terms":dict(counts),"term_count":sum(counts.values())}
        if end==len(lines):break
        if end in anchors: start=end
        else:start=max(start+1,end-OVERLAP) if end-start>OVERLAP else end

def make_chunks(rows):
    chunks=[]
    files=set()
    cap=False
    for row in rows:
        for chunk in chunk_file(row):
            if len(chunks)>=MAX_CHUNKS:
                cap=True
                break
            chunk["chunk_no"]=len(chunks)+1
            chunks.append(chunk)
            files.add(row["id"])
        if cap:break
    return chunks,{"chunk_count":len(chunks),"files_covered":len(files),"indexed_files":len(rows),
                   "truncated_chunks":sum(c["truncated"] for c in chunks),"cap_reached":cap,
                   "languages":dict(Counter(c["language"] for c in chunks))}

def normalize(vector):
    if not isinstance(vector,list) or not 1<=len(vector)<=MAX_DIMENSION:
        raise SearchError(502,"Local embedding provider returned an invalid vector dimension.")
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) for v in vector):
        raise SearchError(502,"Local embedding provider returned invalid vector values.")
    try:
        values=[float(v) for v in vector]
        magnitude=math.hypot(*values)
    except (ValueError,OverflowError):
        raise SearchError(502,"Local embedding provider returned invalid vector values.") from None
    if not math.isfinite(magnitude) or magnitude<=0:
        raise SearchError(502,"Local embedding provider returned a non-finite or empty vector.")
    return [v/magnitude for v in values]

def _client():
    return httpx.Client(base_url=OLLAMA_URL,trust_env=False,follow_redirects=False,timeout=httpx.Timeout(90.0,connect=3.0))

def model_digest(client):
    try:
        response=client.get("/api/tags")
        response.raise_for_status()
        data=response.json()
        for model in data.get("models",[]):
            if model.get("name")==MODEL or model.get("model")==MODEL:
                digest=model.get("digest")
                if isinstance(digest,str):
                    value=digest.removeprefix("sha256:")
                    if re.fullmatch(r"[a-fA-F0-9]{64}",value):return value.lower()
    except (httpx.HTTPError,ValueError,AttributeError,TypeError):
        raise SearchError(503,"Cannot reach local Ollama at 127.0.0.1:11434. Start Ollama and check the model.") from None
    raise SearchError(503,"Local all-minilm:latest model is not available. Run ollama pull all-minilm.")

def embedding_status():
    try:
        with _client() as client:
            digest=model_digest(client)
        return {"available":True,"model":MODEL,"digest":digest,"message":"Local model is listed by Ollama. Build an embedding index to test inference."}
    except SearchError as exc:
        return {"available":False,"model":MODEL,"message":exc.message}

def embed(client,texts):
    try:
        response=client.post("/api/embed",json={"model":MODEL,"input":texts,"truncate":True})
        response.raise_for_status()
        data=response.json()
        vectors=data.get("embeddings")
        if not isinstance(vectors,list) or len(vectors)!=len(texts):
            raise SearchError(502,"Local embedding provider returned an invalid batch.")
        normalized=[normalize(v) for v in vectors]
        if len({len(v) for v in normalized})!=1:
            raise SearchError(502,"Local embedding provider returned inconsistent vector dimensions.")
        return normalized
    except (httpx.HTTPError,ValueError,AttributeError,TypeError):
        # Never expose remote error bodies which may contain source text.
        raise SearchError(503,"Local embedding request failed. Ensure Ollama supports /api/embed and the model is installed.") from None

def encode_vector(vector):
    return struct.pack("<"+"f"*len(vector),*vector)

def decode_vector(blob,dimension):
    if blob is None or len(blob)!=4*dimension:
        raise SearchError(409,"Search vector index is incomplete. Rebuild the index.")
    return struct.unpack("<"+"f"*dimension,blob)

def embedding_input(chunk):
    return ("File: "+chunk["path"][:300]+"\nSymbols: "+", ".join(chunk["symbols"])[:180]+"\n"+chunk["excerpt"])

def snapshot(db,repo_id):
    header=db.execute("SELECT r.name,s.scanned_at,s.summary FROM repositories r LEFT JOIN repo_snapshots s ON s.repository_id=r.id WHERE r.id=?",(repo_id,)).fetchone()
    if header is None:raise SearchError(404,"Repository not found.")
    if header["scanned_at"] is None:raise SearchError(409,"Reindex this legacy repository before searching.")
    return header

def state(db,repo_id,header):
    row=db.execute("SELECT * FROM code_search_indexes WHERE repository_id=?",(repo_id,)).fetchone()
    if row is None or row["scanned_at"]!=header["scanned_at"] or row["method"]!=METHOD:
        return {"ready":False,"repository_id":repo_id,"repository_name":header["name"],"scanned_at":header["scanned_at"],"method":METHOD}
    meta=json.loads(row["metadata"])
    return {"ready":True,"repository_id":repo_id,"repository_name":header["name"],"scanned_at":header["scanned_at"],
            "built_at":row["built_at"],"method":METHOD,**meta,"semantic_ready":row["dimension"] is not None,
            "embedding_model":MODEL if row["dimension"] is not None else None,"embedding_dimension":row["dimension"],"embedding_digest":row["model_digest"]}

def status(repo_id):
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        return state(db,repo_id,snapshot(db,repo_id))

def build(repo_id,with_embeddings):
    if not BUILD_LOCK.acquire(blocking=False):
        raise SearchError(409,"Another search index is being built. Wait for it to finish.")
    try:
        with closing(store.connect()) as db:
            db.execute("BEGIN")
            header=snapshot(db,repo_id)
            scanned_at=header["scanned_at"]
            summary=json.loads(header["summary"])
            rows=db.execute("SELECT id,path,language,content,symbols FROM source_files WHERE repository_id=? ORDER BY path",(repo_id,)).fetchall()
        chunks,meta=make_chunks(rows)
        if not chunks:raise SearchError(409,"No non-empty indexed text is available for retrieval.")
        meta["index_warnings"]=summary.get("warnings",[])
        meta["skipped"]=summary.get("skipped",{})
        meta["max_chunk_lines"]=MAX_LINES
        meta["overlap_lines"]=OVERLAP
        meta["max_chunk_chars"]=MAX_CHARS
        meta["model_input_may_truncate"]=bool(with_embeddings)
        vectors=[]
        digest=None
        dimension=None
        if with_embeddings:
            if len(chunks)>MAX_EMBED_CHUNKS or meta["cap_reached"]:
                raise SearchError(409,"Local embedding builds are limited to 1,000 chunks. Build a lexical index or use a smaller repository.")
            with _client() as client:
                digest=model_digest(client)
                start=time.monotonic()
                for i in range(0,len(chunks),BATCH_SIZE):
                    if time.monotonic()-start>240:
                        raise SearchError(503,"Embedding build exceeded its time budget. Use lexical mode or a smaller repository.")
                    batch=embed(client,[embedding_input(c) for c in chunks[i:i+BATCH_SIZE]])
                    if dimension is None:dimension=len(batch[0])
                    if any(len(v)!=dimension for v in batch):raise SearchError(502,"Embedding dimension changed during indexing.")
                    vectors.extend(encode_vector(v) for v in batch)
                if model_digest(client)!=digest:
                    raise SearchError(409,"Local model changed during indexing. Rebuild the index.")
        # All previous rows remain intact unless a complete build succeeds.
        with closing(store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current=snapshot(db,repo_id)
            if current["scanned_at"]!=scanned_at:
                raise SearchError(409,"Repository changed during indexing. Rebuild the current snapshot.")
            db.execute("DELETE FROM code_search_indexes WHERE repository_id=?",(repo_id,))
            db.execute("INSERT INTO code_search_indexes VALUES(?,?,?,?,?,?,?)",(repo_id,scanned_at,datetime.now(timezone.utc).isoformat(),METHOD,json.dumps(meta),digest,dimension))
            db.executemany("INSERT INTO code_search_chunks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",[
                (repo_id,c["chunk_no"],c["file_id"],c["path"],c["language"],c["start_line"],c["end_line"],json.dumps(c["symbols"]),c["excerpt"],int(c["truncated"]),json.dumps(c["terms"]),c["term_count"],vectors[i] if with_embeddings else None)
                for i,c in enumerate(chunks)])
            return state(db,repo_id,current)
    finally:
        BUILD_LOCK.release()

def bm25(chunks,q_tokens):
    query=list(dict.fromkeys(q_tokens))
    if not chunks or not query:return {}
    n=len(chunks)
    avg=max(1.0,sum(c["term_count"] for c in chunks)/n)
    df=Counter()
    for c in chunks:
        for term in query:
            if term in c["terms"]:df[term]+=1
    result={}
    for c in chunks:
        score=0.0
        norm=1.2*(.25+.75*c["term_count"]/avg)
        for term in query:
            freq=c["terms"].get(term,0)
            if freq:
                idf=math.log(1+(n-df[term]+.5)/(df[term]+.5))
                score+=idf*freq*2.2/(freq+norm)
        if score>0:result[c["chunk_no"]]=score
    return result

def rrf(*rankings):
    scores=Counter()
    for ranking in rankings:
        for rank,chunk in enumerate(ranking,1):scores[chunk]+=1/(60+rank)
    return dict(scores)

def rank_ids(scores):
    return sorted(scores,key=lambda i:(-scores[i],i))

def search(repo_id,query,mode,limit,language=None,path_prefix=None):
    start=time.perf_counter()
    query=query.strip()
    if not query:raise SearchError(422,"Enter a non-empty search query.")
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        info=state(db,repo_id,snapshot(db,repo_id))
        if not info["ready"]:raise SearchError(409,"Build a search index first.")
        if mode!="lexical" and not info["semantic_ready"]:
            raise SearchError(409,"Build the local embedding index to use semantic or hybrid search.")
        rows=db.execute("SELECT * FROM code_search_chunks WHERE repository_id=? ORDER BY chunk_no",(repo_id,)).fetchall()
        chunks=[]
        for row in rows:
            if language and row["language"]!=language:continue
            if path_prefix and path_prefix.lower() not in row["path"].lower():continue
            c=dict(row)
            c["terms"]=json.loads(c["terms"])
            c["symbols"]=json.loads(c["symbols"])
            chunks.append(c)
    q_tokens=tokens(query)
    lexical=bm25(chunks,q_tokens) if mode!="semantic" else {}
    dense={}
    if mode!="lexical" and chunks:
        dimension=info["embedding_dimension"]
        with _client() as client:
            if model_digest(client)!=info["embedding_digest"]:
                raise SearchError(409,"Local embedding model differs from the indexed model. Rebuild the embedding index.")
            qvector=embed(client,[query])[0]
            if len(qvector)!=dimension:raise SearchError(409,"Embedding dimension changed. Rebuild the embedding index.")
            if model_digest(client)!=info["embedding_digest"]:
                raise SearchError(409,"Local embedding model changed during search. Retry after rebuilding.")
        for c in chunks:
            vector=decode_vector(c["vector"],dimension)
            score=sum(x*y for x,y in zip(qvector,vector))
            if not math.isfinite(score):raise SearchError(409,"Search index contains invalid vectors. Rebuild it.")
            dense[c["chunk_no"]]=max(-1.0,min(1.0,score))
    if mode=="hybrid":scores=rrf(rank_ids(lexical),rank_ids(dense))
    elif mode=="semantic":scores=dense
    else:scores=lexical
    ranked=rank_ids(scores)
    lookup={c["chunk_no"]:c for c in chunks}
    results=[]
    for rank,num in enumerate(ranked[:limit],1):
        c=lookup[num]
        results.append({"rank":rank,"chunk_no":num,"file_id":c["file_id"],"path":c["path"],"language":c["language"],
                        "start_line":c["start_line"],"end_line":c["end_line"],"symbols":c["symbols"],"excerpt":c["excerpt"],
                        "truncated":bool(c["truncated"]),"score":round(scores[num],6),
                        "bm25":round(lexical[num],6) if num in lexical else None,
                        "cosine":round(dense[num],6) if num in dense else None,
                        "matched_terms":sorted(set(q_tokens)&set(c["terms"])),
                        "citation":c["path"]+":"+str(c["start_line"])+"-"+str(c["end_line"])})
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        current=state(db,repo_id,snapshot(db,repo_id))
        if not current["ready"] or current["built_at"]!=info["built_at"] or current["scanned_at"]!=info["scanned_at"]:
            raise SearchError(409,"The repository or search index changed during retrieval. Search again.")
    return {"repository_id":repo_id,"scanned_at":info["scanned_at"],"built_at":info["built_at"],"method":METHOD,"mode":mode,"query":query,
            "score_type":{"lexical":"bm25","semantic":"cosine","hybrid":"rrf"}[mode],"filtered_chunks":len(chunks),
            "ranked_chunks":len(ranked),"elapsed_ms":round((time.perf_counter()-start)*1000,1),"results":results}

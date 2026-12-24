"""Small labeled demo retrieval smoke benchmark (not a general research dataset)."""
import argparse
import json
from pathlib import Path
import statistics
import urllib.request

BASE="http://127.0.0.1:8002"
QUERIES=[
    ("password reset token expiry","search_demo/backend/auth.py"),
    ("calculate shopping cart discount","search_demo/backend/cart.py"),
    ("send order confirmation email","search_demo/backend/notifications.py"),
    ("persist inventory stock quantity","search_demo/backend/storage.py"),
    ("render user profile avatar","search_demo/frontend/Profile.tsx"),
]
def request(path,body=None):
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(BASE+path,data=data,headers={"Content-Type":"application/json"})
    # Local server only; bypass system proxy settings.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req,timeout=120) as response:return json.load(response)
def evaluate(search):
    rows=[]
    for query,expected in QUERIES:
        result=search(query)
        rank=next((i for i,h in enumerate(result["results"],1) if h["path"]==expected),None)
        rows.append({"query":query,"expected_file":expected,"rank_at_5":rank,"top_path":result["results"][0]["path"] if result["results"] else None,"elapsed_ms":result["elapsed_ms"]})
    return {"queries":rows,"hit_rate_at_5":sum(r["rank_at_5"] is not None for r in rows)/len(rows),
            "mrr_at_5":sum(1/r["rank_at_5"] if r["rank_at_5"] else 0 for r in rows)/len(rows),
            "median_reported_ms":statistics.median(r["elapsed_ms"] for r in rows),
            "scope":"Five hand-written synthetic demo queries, one labeled target file each. Not a general retrieval-quality estimate."}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo-id",type=int)
    p.add_argument("--mode",choices=("lexical","semantic","hybrid"),default="lexical")
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    rid=args.repo_id
    if rid is None:
        matches=[r for r in request("/api/repositories") if r["name"]=="RepoMind-Phase7-Search-Demo"]
        if len(matches)!=1:p.error("Import the demo exactly once or specify --repo-id.")
        rid=matches[0]["id"]
    info=request(f"/api/repositories/{rid}/search-index")
    if not info.get("ready"):p.error("Build the search index first.")
    if args.mode!="lexical" and not info.get("semantic_ready"):p.error("Build embeddings first.")
    result=evaluate(lambda q:request(f"/api/repositories/{rid}/search",{"query":q,"mode":args.mode,"limit":5}))
    result.update({"mode":args.mode,"repository_id":rid,"scanned_at":info["scanned_at"],"built_at":info["built_at"]})
    print(json.dumps(result,indent=2))
    if args.output:args.output.write_text(json.dumps(result,indent=2),encoding="utf-8")
if __name__=="__main__":main()

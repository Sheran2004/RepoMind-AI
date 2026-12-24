"""Small synthetic RAG smoke test, not a measure of general answer accuracy."""
import argparse
import json
import statistics
from pathlib import Path
from urllib.request import Request, ProxyHandler, build_opener

BASE="http://127.0.0.1:8002"
QUESTIONS=[
    ("How long does the password reset token remain valid?",["rag_demo/backend/auth.py"],"15 minutes"),
    ("How is the shopping cart discount calculated?",["rag_demo/backend/cart.py"],"Price times quantity; sum; subtract discount; floor at zero"),
    ("How is the order confirmation email sent?",["rag_demo/backend/notifications.py"],"mailer.send with order email, subject and ID"),
    ("During checkout, how is cart total calculated and order confirmation sent?",["rag_demo/backend/checkout.py","rag_demo/backend/cart.py","rag_demo/backend/notifications.py"],"Compute total, charge, send confirmation, return receipt; confirm details in imported functions"),
]
def request(path,body=None):
    req=Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json"})
    with build_opener(ProxyHandler({})).open(req,timeout=360) as r:return json.load(r)

def evaluate(ask,evidence_only):
    rows=[]
    for question,expected,notes in QUESTIONS:
        answer=ask(question)
        paths={s["id"]:s["path"] for s in answer["sources"]}
        cited={paths[ref] for c in answer["claims"] for ref in c["sources"] if ref in paths}
        expected_set=set(expected)
        rows.append({"question":question,"expected_files":expected,"status":answer["status"],
                     "retrieved_files":sorted(set(paths.values())),"cited_files":sorted(cited),
                     "all_expected_retrieved":expected_set.issubset(paths.values()),
                     "all_expected_cited":expected_set.issubset(cited) if not evidence_only else None,
                     "expected_answer_for_manual_review":notes,"claims":answer["claims"],
                     "source_map":[{k:s[k] for k in ("id","path","start_line","end_line","truncated")} for s in answer["sources"]],
                     "citation_check":answer["citation_check"],"metrics":answer["metrics"]})
    return {"questions":rows,"all_expected_retrieved_rate":sum(r["all_expected_retrieved"] for r in rows)/len(rows),
            "all_expected_cited_rate":sum(bool(r["all_expected_cited"]) for r in rows)/len(rows) if not evidence_only else None,
            "median_retrieval_ms":statistics.median(r["metrics"]["retrieval_ms"] for r in rows),
            "median_total_ms":statistics.median(r["metrics"]["total_ms"] for r in rows),
            "scope":"Four hand-written synthetic questions; evaluates expected-file retrieval and citation coverage only. Manually review answer claims for factual support."}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo-id",type=int)
    p.add_argument("--model",choices=["qwen2.5:1.5b","qwen2.5:3b"],default="qwen2.5:1.5b")
    p.add_argument("--mode",choices=["lexical","semantic","hybrid"],default="lexical")
    p.add_argument("--evidence-only",action="store_true")
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    rid=args.repo_id
    if rid is None:
        matches=[r for r in request("/api/repositories") if r["name"]=="RepoMind-Phase8-RAG-Demo"]
        if len(matches)!=1:p.error("Import the Phase 8 demo ZIP once or specify --repo-id for that demo.")
        rid=matches[0]["id"]
    index=request(f"/api/repositories/{rid}/search-index")
    if not index.get("ready"):p.error("Build the search index for Phase 8 demo first.")
    if args.mode!="lexical" and not index.get("semantic_ready"):p.error("Build embeddings first.")
    def ask(question,mode=args.mode):
        response=request(f"/api/repositories/{rid}/assistant/ask",{"question":question,"retrieval_mode":mode,"model":args.model,"source_count":5,"evidence_only":args.evidence_only})
        if response["scanned_at"]!=index["scanned_at"] or response["built_at"]!=index["built_at"]:
            raise RuntimeError("Repository or index changed during benchmark; repeat with a stable snapshot.")
        return response
    report=evaluate(ask,args.evidence_only)
    negative=ask("zephyrquartznonexistent","lexical")
    report.update({"mode":args.mode,"model":None if args.evidence_only else args.model,"repository_id":rid,
                   "scanned_at":index["scanned_at"],"built_at":index["built_at"],
                   "lexical_no_hit_control":{"status":negative["status"],"passed":negative["status"]=="no_evidence" and not negative["sources"] and not negative["claims"]}})
    print(json.dumps(report,indent=2))
    if args.output:args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
if __name__=="__main__":main()

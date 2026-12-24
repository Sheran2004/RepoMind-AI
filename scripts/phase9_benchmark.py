"""Verify expected feature extraction on the Phase 9 synthetic source demo.
Not a label accuracy benchmark; the separate training report contains synthetic holdout results.
"""
import argparse
import json
from pathlib import Path
from urllib.request import Request, ProxyHandler, build_opener

BASE="http://127.0.0.1:8002"
SCENARIOS=[
    ("Core interface change",["ml_demo/models.py"],"interface",{"changed_count":1,"direct_count":1,"reachable_count":4,"max_depth":3,"interface":1}),
    ("Core documentation change",["ml_demo/models.py"],"documentation",{"changed_count":1,"direct_count":1,"reachable_count":4,"max_depth":3,"documentation":1}),
    ("Isolated implementation",["ml_demo/isolated.py"],"implementation",{"changed_count":1,"direct_count":0,"reachable_count":0,"max_depth":0,"implementation":1}),
    ("Service removal",["ml_demo/service.py"],"deletion",{"changed_count":1,"direct_count":2,"reachable_count":3,"max_depth":2,"deletion":1}),
]

def request(path,body=None):
    req=Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json"})
    with build_opener(ProxyHandler({})).open(req,timeout=60) as r:return json.load(r)

def benchmark(call,scanned_at):
    rows=[]
    for name,paths,category,expected in SCENARIOS:
        data=call({"changed_paths":paths,"change_type":category,"expected_scanned_at":scanned_at})
        f=data["features"]
        rows.append({"scenario":name,"expected":expected,"actual":{k:f[k] for k in expected},
                     "features_match":all(f[k]==v for k,v in expected.items()),"learned_score":data["prediction"]["score"],
                     "heuristic_score":data["baseline"]["score"],"out_of_range":data["prediction"]["out_of_range_features"]})
    return {"scenarios":rows,"all_features_match":all(r["features_match"] for r in rows),
            "scope":"Four source-graph scenarios, not actual failure outcomes or accuracy."}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-id",type=int)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    rid=args.repo_id
    if rid is None:
        repos=[r for r in request("/api/repositories") if r["name"]=="RepoMind-Phase9-ML-Demo"]
        if len(repos)!=1:parser.error("Import the Phase 9 demo once or specify --repo-id for that demo.")
        rid=repos[0]["id"]
    graph=request(f"/api/repositories/{rid}/architecture")
    report=benchmark(lambda body:request(f"/api/repositories/{rid}/ml-risk/predict",body),graph["scanned_at"])
    model=request("/api/ml-risk/model")
    report.update({"repository_id":rid,"model":model["method"],"holdout_evaluation":model["evaluation"]})
    print(json.dumps(report,indent=2))
    if args.output:args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    if not report["all_features_match"]:raise SystemExit(1)

if __name__=="__main__":main()

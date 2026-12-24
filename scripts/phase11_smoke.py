"""Run the complete local integration flow on a temporary synthetic repository.

The script creates only its own demo repository and index. It removes that
temporary repository after the checks; existing user repositories are untouched.
No imported code is executed. AI uses lexical evidence-only, not generation.
"""
import argparse
import json
import re
import time
import uuid
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

ROOT=Path(__file__).resolve().parents[1]
BASE="http://127.0.0.1:8002"
opener=build_opener(ProxyHandler({}))

def call(path,body=None,method=None,ctype="application/json"):
    headers={"Accept":"application/json","Origin":BASE}
    if body is not None:
        headers["Content-Type"]=ctype
        if isinstance(body,dict):body=json.dumps(body).encode()
    req=Request(BASE+path,data=body,headers=headers,method=method)
    with opener.open(req,timeout=120) as response:
        return response.status,response.headers,response.read()

def api(path,body=None,method=None):
    status,_,raw=call(path,body,method)
    return status,json.loads(raw) if raw else None

def test(api_only=False):
    report={"scope":"Synthetic functional integration checks; not security certification, real failure prediction or generated answer quality.","base_url":BASE,
            "checks":[],"temporary_repository_id":None,"cleanup":"not_needed"}
    rid=None
    def check(name,condition,detail=None):
        report["checks"].append({"name":name,"passed":bool(condition),"detail":detail})
        if not condition:raise RuntimeError("Check failed: "+name)
    started=time.perf_counter()
    try:
        _,health=api("/api/health")
        check("release_health",health["version"]=="1.0.0",health)
        _,system=api("/api/system/status")
        check("local_system",system["database"]=="ready" and system["ml_model_ready"] and system["synthetic_report_current"],{k:system[k] for k in ("database","ml_model_ready","synthetic_report_current")})
        if not api_only:
            _,headers,content=call("/")
            check("production_frontend",headers.get_content_type()=="text/html" and b"RepoMind" in content)
            assets=re.findall(rb'src=["\'](/assets/[^"\']+\.js)["\']',content)
            check("built_asset_link",bool(assets))
            code,_,js=call(assets[0].decode())
            check("javascript_asset",code==200 and len(js)>0,len(js))
        boundary="repomind"+uuid.uuid4().hex
        name="RepoMind-Integration-Smoke-"+uuid.uuid4().hex[:10]+".zip"
        payload=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\nContent-Type: application/zip\r\n\r\n".encode()
                 +(ROOT/"samples/RepoMind-Integration-Demo.zip").read_bytes()+f"\r\n--{boundary}--\r\n".encode())
        code,_,raw=call("/api/repositories/upload",payload,ctype="multipart/form-data; boundary="+boundary)
        repo=json.loads(raw);rid=repo["id"];report["temporary_repository_id"]=rid
        check("zip_source_index",code==201 and repo["indexed"] and repo["file_count"]==6,repo["file_count"])
        base=f"/api/repositories/{rid}"
        _,graph=api(base+"/architecture")
        paths={n["path"] for n in graph["file_graph"]["nodes"]}
        core="integration_demo/core.py"
        check("architecture",core in paths and graph["file_graph"]["metrics"]["edges"]==4,graph["file_graph"]["metrics"])
        scenario={"changed_paths":[core],"change_type":"interface","expected_scanned_at":repo["scanned_at"]}
        _,impact=api(base+"/impact",scenario)
        check("impact_reverse_reach",impact["metrics"]["full_direct_count"]==1 and impact["metrics"]["full_reachable_count"]==3,impact["metrics"])
        _,risk=api(base+"/ml-risk/predict",scenario)
        check("ml_feature_consistency",risk["features"]["reachable_count"]==3 and risk["features"]["changed_count"]==1,risk["features"])
        _,debt=api(base+"/technical-debt")
        check("debt_report",debt["profile"]=="balanced" and debt["metrics"]["finding_count"]>=1,debt["metrics"]["finding_count"])
        _,sec=api(base+"/security")
        check("security_inventory",sec["advisory_status"]=="not_checked" and sec["metrics"]["dependency_count"]>=1,sec["metrics"]["dependency_count"])
        _,build=api(base+"/search-index",{"with_embeddings":False})
        check("lexical_index",build["ready"] and build["chunk_count"]>0,build["chunk_count"])
        _,search=api(base+"/search",{"query":"calculate cart total subtotal discount","mode":"lexical","limit":5})
        check("lexical_retrieval",core in [r["path"] for r in search["results"]])
        _,answer=api(base+"/assistant/ask",{"question":"How is calculate_cart_total computed?","retrieval_mode":"lexical","evidence_only":True})
        check("assistant_evidence_only",answer["status"]=="evidence_only" and bool(answer["sources"]) and not answer["claims"])
        _,research=api("/api/research/synthetic")
        check("research_benchmark",research["validation"]["rows"]==450 and research["test"]["rows"]==450,{"threshold":research["selected_threshold"],"scope":research["scope"]})
        _,observed=api("/api/research/observed")
        check("observed_registry",observed["status"] in {"insufficient_data","exploratory"})
        _,combined=api(base+"/workspace-report")
        check("combined_report",combined["repository"]["scanned_at"]==repo["scanned_at"] and combined["architecture"]["metrics"]==graph["file_graph"]["metrics"] and combined["technical_debt"]["metrics"]==debt["metrics"] and combined["security"]["metrics"]==sec["metrics"] and combined["retrieval"]["ready"])
    except (HTTPError,URLError,ValueError,KeyError,RuntimeError,OSError) as exc:
        report["error"]=str(exc)
    finally:
        if rid is not None:
            try:
                code,_=api(f"/api/repositories/{rid}",method="DELETE")
                report["cleanup"]="deleted" if code==204 else "failed"
            except (HTTPError,URLError,OSError) as exc:
                report["cleanup"]="failed";report["cleanup_error"]=str(exc)
        report["elapsed_seconds"]=round(time.perf_counter()-started,3)
    report["all_passed"]=bool(report["checks"]) and all(c["passed"] for c in report["checks"]) and "error" not in report and report["cleanup"]=="deleted"
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-only",action="store_true",help="Skip production HTML/asset checks during Vite development.")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    result=test(args.api_only)
    raw=json.dumps(result,indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(raw,encoding="utf-8")
    print(raw)
    raise SystemExit(0 if result["all_passed"] else 1)
if __name__=="__main__":main()

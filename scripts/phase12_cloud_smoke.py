"""Run against your own cloud preview or hosted demo. Does not use Ollama."""
import argparse
import json
import re
import httpx

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--base-url",default="http://127.0.0.1:8003")
    p.add_argument("--api-only",action="store_true")
    args=p.parse_args()
    base=args.base_url.rstrip("/")
    headers={"Origin":base}
    checks=[]
    def check(name,condition):
        checks.append({"name":name,"passed":bool(condition)})
        if not condition:raise RuntimeError(name)
    with httpx.Client(base_url=base,headers=headers,timeout=60,trust_env=False) as a, httpx.Client(base_url=base,headers=headers,timeout=60,trust_env=False) as b:
        completed=False
        try:
            check("health",a.get("/api/health").json()["version"] in ("1.1.0","1.2.0","1.2.1"))
            if not args.api_only:
                root=a.get("/")
                check("frontend",root.status_code==200)
                asset=re.search(r'src="(/assets/[^"]+\.js)"',root.text)
                check("frontend_asset",asset is not None and a.get(asset.group(1)).status_code==200)
            check("unauthenticated_denied",a.get("/api/repositories").status_code==401)
            check("session_a",a.post("/api/cloud/session",json={}).status_code==201)
            check("session_b",b.post("/api/cloud/session",json={}).status_code==201)
            r=a.post("/api/cloud/demo",json={})
            check("sample_import",r.status_code==201)
            rid=r.json()["id"]
            path=f"/api/repositories/{rid}"
            check("tenant_isolation",b.get("/api/repositories").json()==[] and b.get(path).status_code==404)
            for suffix in ["architecture","technical-debt","security","workspace-report"]:
                check(suffix,a.get(path+"/"+suffix).status_code==200)
            change={"changed_paths":["integration_demo/core.py"],"change_type":"interface"}
            check("impact",a.post(path+"/impact",json=change).status_code==200)
            check("ml_risk",a.post(path+"/ml-risk/predict",json=change).status_code==200)
            check("index",a.post(path+"/search-index",json={"with_embeddings":False}).status_code==200)
            check("search",a.post(path+"/search",json={"query":"service"}).status_code==200)
            r=a.post(path+"/assistant/ask",json={"question":"service","evidence_only":True})
            check("evidence_only",r.status_code==200 and r.json()["status"] in ("evidence_only","no_evidence"))
            check("generation_blocked",a.post(path+"/assistant/ask",json={"question":"service"}).status_code==403)
            check("semantic_blocked",a.post(path+"/search",json={"query":"service","mode":"hybrid"}).status_code==403)
            check("research",a.get("/api/research/synthetic").status_code==200)
            check("observed_registry_blocked",a.get("/api/research/observed").status_code==404)
            check("end_a",a.delete("/api/cloud/session").status_code==204)
            check("expired_access_denied",a.get(path).status_code==401)
            completed=True
        finally:
            for c in (a,b):
                try:c.delete("/api/cloud/session")
                except httpx.HTTPError:pass
            print(json.dumps({"checks":checks,"all_passed":completed and all(x["passed"] for x in checks)},indent=2))
if __name__=="__main__":main()

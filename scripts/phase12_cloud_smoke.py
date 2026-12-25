"""Run against your own cloud preview or hosted demo. Does not use Ollama."""
import argparse
import json
import re
from io import BytesIO
from zipfile import ZipFile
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
            version=a.get("/api/health").json()["version"]
            check("health",version in ("1.1.0","1.2.0","1.2.1","1.3.0","1.4.0"))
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
            if version in ("1.3.0","1.4.0"):
                zip_headers={**headers,"Content-Type":"application/zip","X-RepoMind-Archive-Name":"synthetic-smoke.zip","X-RepoMind-Public-Source":"1"}
                archive=BytesIO()
                with ZipFile(archive,"w") as z:
                    z.writestr("public_smoke.py","def smoke():\n    return 1\n")
                check("zip_consent",a.post("/api/repositories/upload",content=archive.getvalue(),headers={**zip_headers,"X-RepoMind-Public-Source":"0"}).status_code==403)
                uploaded=a.post("/api/repositories/upload",content=archive.getvalue(),headers=zip_headers)
                check("public_zip_upload",uploaded.status_code==201)
                zip_path=f"/api/repositories/{uploaded.json()['id']}"
                check("zip_replace",a.post(zip_path+"/replace",content=archive.getvalue(),headers=zip_headers).status_code==200)
                snapshot=a.get(zip_path+"/snapshot.zip")
                check("zip_snapshot_export",snapshot.status_code==200 and snapshot.headers.get("content-type")=="application/zip" and snapshot.content.startswith(b"PK"))
                check("zip_snapshot_isolation",b.get(zip_path+"/snapshot.zip").status_code==404)
                check("zip_snapshot_restore",b.post("/api/repositories/upload",content=snapshot.content,headers=zip_headers).status_code==201)
            if version=="1.4.0":
                chunks=a.get(path+"/browser-chunks")
                check("browser_chunks",chunks.status_code==200 and 0<len(chunks.json()["chunks"])<=256)
                check("browser_chunk_isolation",b.get(zip_path+"/browser-chunks").status_code==404)
                check("account_status",a.get("/api/cloud/account/status").status_code==200)
                check("account_unauthenticated_denied",a.get("/api/cloud/account/copies").status_code==403)
            check("end_a",a.delete("/api/cloud/session").status_code==204)
            check("expired_access_denied",a.get(path).status_code==401)
            completed=True
        finally:
            for c in (a,b):
                try:c.delete("/api/cloud/session")
                except httpx.HTTPError:pass
            print(json.dumps({"checks":checks,"all_passed":completed and all(x["passed"] for x in checks)},indent=2))
if __name__=="__main__":main()

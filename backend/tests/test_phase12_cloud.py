import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from time import monotonic
from zipfile import ZipFile

import httpx
from fastapi.testclient import TestClient
from app import store
from app.cloud_main import create_app, Settings, COOKIE, cloud_scan, fetch_public, MAX_ARCHIVE, MAX_ENTRIES, MAX_BODY

ORIGIN = "http://testserver"
HEADERS = {"Origin": ORIGIN}

class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.local = Path(self.temp.name) / "local.db"
        self.override = patch.object(store, "DB_PATH", self.local)
        self.override.start()
        self.app = create_app(Settings(ORIGIN, secure_cookie=False))
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.other = TestClient(self.app)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.override.stop)
        self.addCleanup(self.client.__exit__, None, None, None)
        self.addCleanup(self.other.close)

    def start(self, client=None):
        client = client or self.client
        response = client.post("/api/cloud/session", json={}, headers=HEADERS)
        self.assertEqual(response.status_code, 201, response.text)
        return response

    def demo(self, client=None):
        client = client or self.client
        response = client.post("/api/cloud/demo", json={}, headers=HEADERS)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_session_cookie_and_origin(self):
        self.assertEqual(self.client.get("/api/repositories").status_code, 401)
        self.assertEqual(self.client.post("/api/cloud/session",json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/cloud/session",json={},headers={"Origin":"https://evil.example"}).status_code, 403)
        r=self.start()
        self.assertIn("httponly",r.headers["set-cookie"].lower())
        self.assertIn("samesite=strict",r.headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/api/cloud/session").status_code,200)
        self.assertEqual(self.client.get("/api/repositories",headers={"Sec-Fetch-Site":"cross-site"}).status_code,403)
        self.assertEqual(self.client.get("/api/health",headers={"Host":"evil.example"}).status_code,400)
        self.other.cookies.set(COOKIE,"a"*43)
        self.assertEqual(self.other.get("/api/repositories").status_code,401)

    def test_isolation_and_delete(self):
        self.start()
        repo=self.demo()
        self.start(self.other)
        self.assertEqual(self.other.get("/api/repositories").json(),[])
        self.assertEqual(self.other.get(f"/api/repositories/{repo}").status_code,404)
        self.assertEqual(self.other.delete(f"/api/repositories/{repo}",headers=HEADERS).status_code,404)
        self.assertEqual(self.demo(self.other),repo)
        self.assertEqual(self.client.delete(f"/api/repositories/{repo}",headers=HEADERS).status_code,204)
        self.assertEqual(len(self.other.get("/api/repositories").json()),1)
        self.assertEqual(self.client.get("/api/repositories").json(),[])
        self.assertFalse(self.local.exists())

    def test_analysis_and_lexical(self):
        self.start()
        repo=self.demo()
        root=f"/api/repositories/{repo}"
        for suffix in ("architecture","technical-debt","security","workspace-report","files","dependencies","search-index"):
            r=self.client.get(f"{root}/{suffix}")
            self.assertEqual(r.status_code,200,r.text)
        change={"changed_paths":["integration_demo/core.py"],"change_type":"interface"}
        for suffix in ("impact","ml-risk/predict"):
            r=self.client.post(f"{root}/{suffix}",json=change,headers=HEADERS)
            self.assertEqual(r.status_code,200,r.text)
        r=self.client.post(f"{root}/search-index",json={"with_embeddings":False},headers=HEADERS)
        self.assertEqual(r.status_code,200,r.text)
        r=self.client.post(f"{root}/search",json={"query":"service","mode":"lexical"},headers=HEADERS)
        self.assertEqual(r.status_code,200,r.text)
        r=self.client.post(f"{root}/assistant/ask",json={"question":"service","evidence_only":True},headers=HEADERS)
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn(r.json()["status"],("evidence_only","no_evidence"))
        for path in ("/api/system/status","/api/research/synthetic"):
            r=self.client.get(path)
            self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(self.local.exists())

    def test_feature_blocks(self):
        self.start()
        repo=self.demo()
        base=f"/api/repositories/{repo}"
        for path,data in [(base+"/search-index",{"with_embeddings":True}),
                          (base+"/search",{"query":"service","mode":"semantic"}),
                          (base+"/assistant/ask",{"question":"service"}),
                          (base+"/assistant/ask",{"question":"service","evidence_only":True,"retrieval_mode":"hybrid"})]:
            self.assertEqual(self.client.post(path,json=data,headers=HEADERS).status_code,403)
        for path in ("/api/repositories/upload",base+"/refresh",base+"/replace","/api/research/observations"):
            self.assertIn(self.client.post(path,json={},headers=HEADERS).status_code,(404,405))
        self.assertEqual(self.client.get("/api/research/observed").status_code,404)
        self.assertFalse(self.client.get("/api/assistant/status").json()["available"])

    def test_bounds_and_expiry(self):
        self.start()
        self.demo()
        self.demo()
        self.assertEqual(self.client.post("/api/cloud/demo",json={},headers=HEADERS).status_code,409)
        token=self.client.cookies.get(COOKIE)
        guest=self.app.state.pool.sessions[token]
        guest.expires=monotonic()-1
        self.assertEqual(self.client.get("/api/repositories").status_code,401)
        self.app.state.pool.cleanup()
        self.assertFalse(guest.path.parent.exists())
        self.start()
        self.assertEqual(self.client.get("/api/repositories").json(),[])

    def test_end_session(self):
        self.start()
        self.demo()
        self.start(self.other)
        self.demo(self.other)
        token=self.client.cookies.get(COOKIE)
        folder=self.app.state.pool.sessions[token].path.parent
        self.assertEqual(self.client.delete("/api/cloud/session",headers=HEADERS).status_code,204)
        self.assertFalse(folder.exists())
        self.assertEqual(self.client.get("/api/repositories").status_code,401)
        self.assertEqual(len(self.other.get("/api/repositories").json()),1)

    def test_body_bounds(self):
        self.start()
        r=self.client.post("/api/cloud/demo",content=b"x"*(MAX_BODY+1),headers={**HEADERS,"Content-Type":"application/json"})
        self.assertEqual(r.status_code,413)
        r=self.client.post("/api/cloud/demo",content=iter([b"x"*MAX_BODY,b"x"]),headers={**HEADERS,"Content-Type":"application/json"})
        self.assertEqual(r.status_code,413)
        self.assertEqual(self.client.post("/api/cloud/demo",content=b"x",headers=HEADERS).status_code,415)

    def test_mock_public_import(self):
        self.start()
        out=io.BytesIO()
        with ZipFile(out,"w") as z:
            z.writestr("repo-main/main.py","def hello():\n    return 'ok'\n")
        with patch("app.cloud_main.fetch_public",return_value=(out.getvalue(),"owner/repo","https://github.com/owner/repo")):
            r=self.client.post("/api/repositories/github",json={"url":"https://github.com/owner/repo"},headers=HEADERS)
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()["source_type"],"github")

class CloudBounds(unittest.TestCase):
    def test_archive_limits(self):
        with self.assertRaises(ValueError):cloud_scan(b"a"*(MAX_ARCHIVE+1))
        out=io.BytesIO()
        with ZipFile(out,"w") as z:
            for i in range(MAX_ENTRIES+1):z.writestr(f"file{i}.py","x=1")
        with self.assertRaises(ValueError):cloud_scan(out.getvalue())

    def test_fixed_github_host_and_redirect(self):
        def handler(req):
            self.assertEqual(str(req.url),"https://codeload.github.com/owner/repo/zip/HEAD")
            return httpx.Response(200,content=b"archive")
        data,*_=fetch_public("https://github.com/owner/repo",httpx.MockTransport(handler))
        self.assertEqual(data,b"archive")
        with self.assertRaises(ValueError):fetch_public("https://example.com/owner/repo",httpx.MockTransport(handler))
        with self.assertRaises(ValueError):fetch_public("https://github.com/owner/repo",httpx.MockTransport(lambda r:httpx.Response(302,headers={"Location":"http://127.0.0.1"})))
        with self.assertRaises(ValueError):fetch_public("https://github.com/owner/repo",httpx.MockTransport(lambda r:httpx.Response(200,content=b"x"*(MAX_ARCHIVE+1))))

    def test_secure_cookie(self):
        with TestClient(create_app(Settings("https://testserver")),base_url="https://testserver") as c:
            r=c.post("/api/cloud/session",json={},headers={"Origin":"https://testserver"})
            self.assertEqual(r.status_code,201)
            self.assertIn("secure",r.headers["set-cookie"].lower())
            self.assertEqual(c.get("/api/repositories").status_code,200)

if __name__=="__main__":unittest.main()

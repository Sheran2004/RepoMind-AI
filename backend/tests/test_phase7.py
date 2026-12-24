import os
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import httpx
from fastapi.testclient import TestClient
from app import store
from app.main import app
from app.services import code_search as cs

def archive(files):
    stream=BytesIO()
    with ZipFile(stream,"w") as z:
        for path,source in files.items():z.writestr(path,source)
    return stream.getvalue()

def row(path,source,symbols="[]"):
    return {"id":1,"path":path,"content":source,"language":"Python","symbols":symbols}

class RetrievalAlgorithms(unittest.TestCase):
    def test_identifier_tokens(self):
        out=cs.tokens("where is verifyResetToken and password_reset")
        for token in ("verifyresettoken","verify","reset","token","password_reset","password"):self.assertIn(token,out)
        self.assertNotIn("where",out)
    def test_chunk_bounds_and_coverage(self):
        lines=["print("+str(i)+")" for i in range(55)]
        chunks=list(cs.chunk_file(row("src.py","\n".join(lines))))
        covered=set()
        for c in chunks:
            self.assertLessEqual(c["end_line"]-c["start_line"]+1,24)
            self.assertLessEqual(len(c["excerpt"]),1400)
            self.assertEqual(c["excerpt"],"\n".join(lines[c["start_line"]-1:c["end_line"]]))
            covered.update(range(c["start_line"],c["end_line"]+1))
        self.assertEqual(covered,set(range(1,56)))
    def test_long_lines(self):
        chunks=list(cs.chunk_file(row("long.py","a"*5000+"\nreturn x")))
        self.assertTrue(chunks[0]["truncated"])
        self.assertNotIn("a"*500, chunks[0]["excerpt"])
    def test_bm25_and_rrf(self):
        chunks=[{"chunk_no":1,"terms":{"token":5,"reset":1},"term_count":6},{"chunk_no":2,"terms":{"token":1,"apple":1},"term_count":2}]
        self.assertEqual(cs.rank_ids(cs.bm25(chunks,["reset","token"]))[0],1)
        self.assertEqual(cs.rank_ids(cs.rrf([2,1],[1])),[1,2])
    def test_bad_vector(self):
        for v in ([0,0],[float("nan"),1],["bad"],[],[True,1]):
            with self.assertRaises(cs.SearchError):cs.normalize(v)
        self.assertAlmostEqual(sum(x*x for x in cs.normalize([3,4])),1)
    def test_local_embedding_contract(self):
        def handler(req):
            if req.url.path=="/api/tags":return httpx.Response(200,json={"models":[{"name":cs.MODEL,"digest":"a"*64}]})
            self.assertEqual(req.url.path,"/api/embed")
            import json
            body=json.loads(req.content)
            self.assertEqual(body["model"],cs.MODEL)
            self.assertEqual(body["input"],["one","two"])
            return httpx.Response(200,json={"embeddings":[[1,0],[0,1]]})
        with httpx.Client(base_url=cs.OLLAMA_URL,transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(cs.model_digest(client),"a"*64)
            self.assertEqual(cs.embed(client,["one","two"]),[[1.,0.],[0.,1.]])

class SearchAPI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"search.db"
        self.db_patch=patch.object(store,"DB_PATH",self.db);self.db_patch.start()
        self.env=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(self.db)});self.env.start()
        self.client=TestClient(app,base_url="http://127.0.0.1");self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.db_patch.stop();self.tmp.cleanup()
    def upload(self,files,name="search.zip"):
        r=self.client.post("/api/repositories/upload",files={"file":(name,archive(files),"application/zip")})
        self.assertEqual(r.status_code,201,r.text);return r.json()["id"]
    def status(self,rid):return self.client.get(f"/api/repositories/{rid}/search-index").json()
    def build(self,rid,embedding=False):
        r=self.client.post(f"/api/repositories/{rid}/search-index",json={"with_embeddings":embedding})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def search(self,rid,query,mode="lexical",**kw):
        r=self.client.post(f"/api/repositories/{rid}/search",json={"query":query,"mode":mode,**kw})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_lexical_status_citations(self):
        rid=self.upload({"auth.py":"def verify_reset_token(token):\n    return token is not None\n","cart.ts":"export const cart = 1;"})
        self.assertFalse(self.status(rid)["ready"])
        self.assertEqual(self.client.post(f"/api/repositories/{rid}/search",json={"query":"token"}).status_code,409)
        info=self.build(rid);self.assertTrue(info["ready"]);self.assertEqual(info["chunk_count"],2)
        hits=self.search(rid,"reset token")["results"];self.assertEqual(hits[0]["path"],"auth.py")
        self.assertEqual(hits[0]["citation"],"auth.py:1-2")
        self.assertIn("verify_reset_token",hits[0]["excerpt"])
        self.assertEqual(self.search(rid,"reset",language="TypeScript")["results"],[])
        self.assertEqual(self.search(rid,"reset",path_prefix="auth")["results"][0]["path"],"auth.py")
        self.assertEqual(self.search(rid,"zzzznotpresent")["results"],[])
    def test_repository_isolation(self):
        one=self.upload({"a.py":"secret_alpha=1"});two=self.upload({"b.py":"secret_beta=2"})
        self.build(one);self.build(two)
        self.assertEqual(self.search(two,"alpha")["results"],[])
        self.assertEqual(self.search(one,"alpha")["results"][0]["path"],"a.py")
    def test_replacement_invalidates_and_delete_cascades(self):
        rid=self.upload({"a.py":"old_word=1"});self.build(rid)
        r=self.client.post(f"/api/repositories/{rid}/replace",files={"file":("new.zip",archive({"b.py":"new_word=1"}),"application/zip")})
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(self.status(rid)["ready"])
        self.build(rid)
        self.assertEqual(self.search(rid,"old")["results"],[])
        self.assertEqual(self.client.delete(f"/api/repositories/{rid}").status_code,204)
        with closing(store.connect()) as db:self.assertEqual(db.execute("SELECT count(*) FROM code_search_chunks").fetchone()[0],0)
    def test_missing_legacy_invalid(self):
        self.assertEqual(self.client.get("/api/repositories/999/search-index").status_code,404)
        with closing(store.connect()) as db,db:
            db.execute("INSERT INTO repositories VALUES(999,'legacy',1,1,'{}','2026-12-23 00:00:00')")
        self.assertEqual(self.client.get("/api/repositories/999/search-index").status_code,409)
        rid=self.upload({"a.py":"a=1"})
        self.assertEqual(self.client.post(f"/api/repositories/{rid}/search",json={"query":"x","limit":31}).status_code,422)
        self.assertEqual(self.client.post(f"/api/repositories/{rid}/search",json={"query":"   "}).status_code,422)
    def provider(self,texts):
        # Deterministic stand-in; verifies transport/index/fusion, not learned model accuracy.
        return [[1.,0.] if "authentication" in t.lower() else [0.,1.] for t in texts]
    def test_semantic_and_hybrid_with_mock_provider(self):
        rid=self.upload({"a.py":"authentication token validator","b.py":"shopping basket"})
        self.build(rid)
        self.assertEqual(self.client.post(f"/api/repositories/{rid}/search",json={"query":"authentication","mode":"semantic"}).status_code,409)
        with patch.object(cs,"model_digest",return_value="a"*64),patch.object(cs,"embed",side_effect=lambda client,texts:self.provider(texts)):
            info=self.build(rid,True)
            self.assertTrue(info["semantic_ready"]);self.assertEqual(info["embedding_dimension"],2)
            self.assertEqual(self.search(rid,"authentication","semantic")["results"][0]["path"],"a.py")
            self.assertEqual(self.search(rid,"authentication","hybrid")["results"][0]["path"],"a.py")
            self.assertEqual(self.search(rid,"authentication","lexical")["results"][0]["path"],"a.py")
        with patch.object(cs,"model_digest",return_value="b"*64):
            self.assertEqual(self.client.post(f"/api/repositories/{rid}/search",json={"query":"auth","mode":"semantic"}).status_code,409)
    def test_failed_embedding_preserves_lexical(self):
        rid=self.upload({"auth.py":"token=1"})
        old=self.build(rid)
        with patch.object(cs,"model_digest",side_effect=cs.SearchError(503,"missing model")):
            r=self.client.post(f"/api/repositories/{rid}/search-index",json={"with_embeddings":True})
            self.assertEqual(r.status_code,503)
        self.assertEqual(self.status(rid)["built_at"],old["built_at"])
        self.assertEqual(self.search(rid,"token")["results"][0]["path"],"auth.py")
    def test_model_status_no_network_mock(self):
        with patch.object(cs,"model_digest",return_value="a"*64):
            self.assertTrue(self.client.get("/api/search/embedding-status").json()["available"])
        with patch.object(cs,"model_digest",side_effect=cs.SearchError(503,"model missing")):
            self.assertFalse(self.client.get("/api/search/embedding-status").json()["available"])
    def test_version_and_stability(self):
        rid=self.upload({"a.py":"def find_token(): return 1"})
        self.build(rid)
        s=self.search(rid,"token")
        self.assertEqual(s["results"],self.search(rid,"token")["results"])
        self.assertEqual(self.client.get("/api/health").json()["version"],"1.0.0")
    def test_empty_text(self):
        rid=self.upload({"blank.py":"\n\n"})
        self.assertEqual(self.client.post(f"/api/repositories/{rid}/search-index",json={"with_embeddings":False}).status_code,409)

if __name__=="__main__":unittest.main()

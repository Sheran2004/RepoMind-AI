import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import httpx
from fastapi.testclient import TestClient
from app import store
from app.main import app
from app.services import code_search as cs, rag_assistant as rag


def archive(files):
    stream=BytesIO()
    with ZipFile(stream,"w") as z:
        for path,source in files.items():z.writestr(path,source)
    return stream.getvalue()


class CitationValidation(unittest.TestCase):
    def test_validate_and_deduplicate(self):
        result=rag.validate_output(json.dumps({"status":"answered","claims":[{"text":"15 minutes.","sources":["S1","S1"]}]}),[{"id":"S1"}])
        self.assertEqual(result,("answered",[{"text":"15 minutes.","sources":["S1"]}]))
    def test_invalid_outputs(self):
        for data in (
            "not JSON",
            '{"status":"answered","claims":[]}',
            '{"status":"answered","claims":[{"text":"test","sources":["S2"]}]}',
            '{"status":"answered","claims":[{"text":"test [S9]","sources":["S1"]}]}',
            '{"status":"answered","claims":[{"text":"test","sources":[]}]}',
            '{"status":"insufficient_evidence","claims":[{"text":"test","sources":["S1"]}]}',
            '{"status":"answered","claims":[{"text":"test","sources":[{}]}]}',
        ):
            with self.subTest(data=data),self.assertRaises(rag.ProviderError):
                rag.validate_output(data,[{"id":"S1"}])
    def test_abstention(self):
        self.assertEqual(rag.validate_output('{"status":"insufficient_evidence","claims":[]}',[{"id":"S1"}]),("insufficient_evidence",[]))


class AssistantAPI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"assistant.db"
        self.db_patch=patch.object(store,"DB_PATH",self.db);self.db_patch.start()
        self.env=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(self.db)});self.env.start()
        self.client=TestClient(app,base_url="http://127.0.0.1");self.client.__enter__()
        self.rid=self.upload({"auth.py":"def reset_token_expiry():\n    return 15 * 60\n","cart.py":"def subtotal(price, quantity):\n    return price * quantity\n"})
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.db_patch.stop();self.tmp.cleanup()
    def upload(self,files):
        r=self.client.post("/api/repositories/upload",files={"file":("demo.zip",archive(files),"application/zip")})
        self.assertEqual(r.status_code,201,r.text)
        return r.json()["id"]
    def build(self,rid=None):
        r=self.client.post(f"/api/repositories/{rid or self.rid}/search-index",json={"with_embeddings":False})
        self.assertEqual(r.status_code,200,r.text)
    def ask(self,**kwargs):
        return self.client.post(f"/api/repositories/{self.rid}/assistant/ask",json={"question":"reset token expiry",**kwargs})
    def mock_client(self,output,model_present=True,done=True,changed=False,retry_output=None):
        calls=[]
        def handler(req):
            self.assertEqual(req.url.host,"127.0.0.1")
            if req.url.path=="/api/tags":
                digest="b" if changed and calls else "a"
                return httpx.Response(200,json={"models":[{"name":"qwen2.5:1.5b","digest":digest*64}]} if model_present else {"models":[]})
            self.assertEqual(req.url.path,"/api/chat")
            body=json.loads(req.content)
            calls.append(body)
            self.assertFalse(body["stream"])
            self.assertNotIn("tools",body)
            self.assertEqual(body["model"],"qwen2.5:1.5b")
            if len(calls)==1:
                self.assertEqual(body["format"]["required"],["claims"])
                self.assertNotIn("status",body["format"]["properties"])
                self.assertIn("S1",body["format"]["properties"]["claims"]["items"]["properties"]["sources"]["items"]["enum"])
            else:
                self.assertEqual(body["format"],"json")
                self.assertEqual(len(calls),2)
                self.assertEqual(calls[0]["messages"][1]["content"],body["messages"][1]["content"])
            self.assertIn("untrusted",body["messages"][0]["content"])
            self.assertIn("auth.py",body["messages"][1]["content"])
            return httpx.Response(200,json={"done":done,"message":{"content":json.dumps(output if len(calls)==1 or retry_output is None else retry_output)}})
        return httpx.Client(base_url=rag.OLLAMA_URL,transport=httpx.MockTransport(handler)),calls
    def test_answer_with_real_contract_mock_transport(self):
        self.build()
        local,calls=self.mock_client({"claims":[{"text":"The expiry is 15 minutes.","sources":["S1"]}]})
        with patch.object(rag,"local_client",return_value=local):
            response=self.ask()
        self.assertEqual(response.status_code,200,response.text)
        data=response.json()
        self.assertEqual(data["status"],"answered")
        self.assertEqual(data["citation_check"],"source_ids_validated")
        self.assertFalse(data["factual_support_verified"])
        self.assertEqual(data["sources"][0]["citation"],"auth.py:1-2")
        self.assertEqual(data["claims"][0]["sources"],["S1"])
        self.assertEqual(len(calls),1)
        self.assertEqual(data["metrics"]["cited_sources"],1)
    def test_invalid_model_output_withheld(self):
        self.build()
        local,_=self.mock_client({"claims":[{"text":"fabricated claim","sources":["S99"]}]},retry_output={"answer":"fabricated retry","sources":["S99"]})
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"generation_unavailable")
        self.assertEqual(data["claims"],[])
        self.assertNotIn("fabricated claim",json.dumps(data))
        self.assertTrue(data["sources"])
    def test_abstention_response(self):
        self.build()
        local,_=self.mock_client({"claims":[]},retry_output={"answer":"","sources":[]})
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"insufficient_evidence")
        self.assertTrue(data["sources"])
    def test_abstention_recovers_with_simpler_json(self):
        self.build()
        local,calls=self.mock_client({"claims":[]},retry_output={"answer":"The expiry is 900 seconds.","sources":["S1"]})
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"answered")
        self.assertEqual(data["method"],"rag-v2")
        self.assertEqual(data["claims"],[{"text":"The expiry is 900 seconds.","sources":["S1"]}])
        self.assertEqual(len(calls),2)
        self.assertFalse(data["factual_support_verified"])
    def test_invalid_first_response_can_recover(self):
        self.build()
        local,calls=self.mock_client({"claims":[{"text":"bad","sources":["S999"]}]},retry_output={"answer":"The function returns 900.","sources":["S1"]})
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"answered")
        self.assertEqual(len(calls),2)
        self.assertNotIn("bad",json.dumps(data))
    def test_retry_does_not_turn_missing_citation_into_answer(self):
        self.build()
        local,calls=self.mock_client({"claims":[]},retry_output={"answer":"Unsupported answer","sources":[]})
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"generation_unavailable")
        self.assertEqual(data["claims"],[])
        self.assertEqual(len(calls),2)
    def test_evidence_only_and_no_matches(self):
        self.build()
        with patch.object(rag,"request_model") as generate:
            evidence=self.ask(evidence_only=True).json()
            missing=self.ask(question="zephyrquartznonexistent").json()
            generate.assert_not_called()
        self.assertEqual(evidence["status"],"evidence_only")
        self.assertIsNone(evidence["model"])
        self.assertEqual(missing["status"],"no_evidence")
        self.assertEqual(missing["sources"],[])
    def test_model_missing(self):
        self.build()
        local,calls=self.mock_client({},model_present=False)
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"generation_unavailable")
        self.assertTrue(data["sources"])
        self.assertEqual(calls,[])
    def test_model_changed(self):
        self.build()
        local,_=self.mock_client({"claims":[{"text":"15 minutes","sources":["S1"]}]},changed=True)
        with patch.object(rag,"local_client",return_value=local):data=self.ask().json()
        self.assertEqual(data["status"],"generation_unavailable")
        self.assertEqual(data["claims"],[])
    def test_provider_status(self):
        local,_=self.mock_client({})
        with patch.object(rag,"local_client",return_value=local):
            result=self.client.get("/api/assistant/status").json()
        self.assertTrue(result["available"])
        self.assertEqual(result["models"],[{"name":"qwen2.5:1.5b","installed":True},{"name":"qwen2.5:3b","installed":False}])
    def test_validation_and_missing_index(self):
        self.assertEqual(self.ask().status_code,409)
        self.assertEqual(self.ask(model="unknown").status_code,422)
        self.assertEqual(self.ask(source_count=6).status_code,422)
        self.assertEqual(self.client.post("/api/repositories/999/assistant/ask",json={"question":"token"}).status_code,404)
        self.build()
        self.assertEqual(self.ask(retrieval_mode="semantic").status_code,409)
        self.assertEqual(self.ask(question="   ").status_code,422)
    def test_repository_isolation_and_filter(self):
        self.build()
        other=self.upload({"other.py":"def reset_token_expiry():\n    return 999\n"})
        self.build(other)
        data=self.ask(evidence_only=True).json()
        self.assertTrue(data["sources"])
        self.assertNotIn("other.py",json.dumps(data))
        self.assertEqual(self.ask(evidence_only=True,path_prefix="cart").json()["status"],"no_evidence")
    def test_snapshot_change(self):
        self.build()
        def change(*args):
            self.build()
            return "answered",[{"text":"15 minutes","sources":["S1"]}]
        with patch.object(rag,"request_model",side_effect=change):
            response=self.ask()
        self.assertEqual(response.status_code,409,response.text)
    def test_context_limits(self):
        self.build()
        data=self.ask(evidence_only=True,source_count=1).json()
        self.assertEqual(len(data["sources"]),1)
        self.assertLessEqual(len(json.dumps([rag.source_payload(s) for s in data["sources"]],ensure_ascii=False,separators=(",",":"))),rag.CONTEXT_BUDGET)

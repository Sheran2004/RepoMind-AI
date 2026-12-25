import json
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.cloud_main import create_app, Settings
from app.services import cloud_ai

ORIGIN = "http://testserver"
HEAD = {"Origin": ORIGIN}
UID = "11111111-1111-4111-8111-111111111111"
CONFIG = cloud_ai.Config("https://abcdefghijklmnopqrst.supabase.co", "public-test", "server-test", "provider-test",
                         "gemini-test", frozenset({UID}))

class Beta(unittest.TestCase):
    def setUp(self):
        self.conf = patch.object(cloud_ai.Config, "from_env", return_value=CONFIG)
        self.conf.start()
        self.addCleanup(self.conf.stop)
        self.c = TestClient(create_app(Settings(ORIGIN, secure_cookie=False)))
        self.c.__enter__()
        self.addCleanup(self.c.__exit__, None, None, None)
        self.post("/api/cloud/session", {})
        self.repo = self.post("/api/cloud/demo", {}).json()["id"]
        self.post(f"/api/repositories/{self.repo}/search-index", {"with_embeddings":False})
        self.url = f"/api/cloud/ai/ask/{self.repo}"
        self.body = {"question_id":"cart","consent":True,"eligible":True}

    def post(self, path, data):
        return self.c.post(path,json=data,headers=HEAD)

    def sign_in(self):
        with patch.object(cloud_ai, "login", return_value=("fake-session", UID)):
            r = self.post("/api/cloud/ai/login", {"email":"fake@example.test","password":"fiction","eligible":True})
            self.assertEqual(r.status_code,200,r.text)

    def test_guest_and_consent(self):
        self.assertEqual(self.post(self.url, self.body).status_code,403)
        self.sign_in()
        with patch.object(cloud_ai,"identity",return_value=UID), patch.object(cloud_ai,"quota") as q, patch.object(cloud_ai,"generate") as g:
            self.assertEqual(self.post(self.url,{**self.body,"consent":False}).status_code,403)
            self.assertEqual(self.post(self.url,{**self.body,"question_id":"arbitrary"}).status_code,422)
            self.assertEqual(self.post(self.url,{**self.body,"extra":"arbitrary question"}).status_code,422)
            q.assert_not_called()
            g.assert_not_called()

    def test_answer_quota_and_cites(self):
        self.sign_in()
        with patch.object(cloud_ai,"identity",return_value=UID), patch.object(cloud_ai,"quota") as q, patch.object(cloud_ai,"generate",return_value=("answered",[{"text":"Synthetic answer","sources":["S1"]}])) as g:
            r=self.post(self.url,self.body)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["status"],"answered")
            q.assert_called_once_with(CONFIG, UID)
            self.assertEqual(g.call_args.args[1],cloud_ai.QUESTIONS["cart"])
            self.assertFalse(r.json()["factual_support_verified"])

    def test_wrong_repository_blocked(self):
        self.sign_in()
        with patch.object(cloud_ai,"identity",return_value=UID), patch.object(cloud_ai,"quota") as q, patch.object(cloud_ai,"generate") as g:
            self.assertEqual(self.post("/api/cloud/ai/ask/999999",self.body).status_code,403)
            with patch.object(cloud_ai,"snapshot_digest",return_value="modified"):
                self.assertEqual(self.post(self.url,self.body).status_code,403)
            q.assert_not_called();g.assert_not_called()

    def test_login_not_shared_or_persisted(self):
        self.sign_in()
        other=TestClient(self.c.app)
        try:
            other.post("/api/cloud/session",json={},headers=HEAD)
            self.assertFalse(other.get("/api/cloud/ai/status").json()["signed_in"])
            self.assertEqual(other.post(self.url,json=self.body,headers=HEAD).status_code,403)
        finally: other.close()
        self.post("/api/cloud/ai/logout",{})
        self.assertEqual(self.post(self.url,self.body).status_code,403)

    def test_invalid_login_does_not_echo(self):
        r=self.post("/api/cloud/ai/login",{"email":"invalid","password":"a"*257,"eligible":True})
        self.assertEqual(r.status_code,422)
        self.assertNotIn("a"*257,r.text)

    def test_quota_denial_no_generation(self):
        from fastapi import HTTPException
        self.sign_in()
        with patch.object(cloud_ai,"identity",return_value=UID), patch.object(cloud_ai,"quota",side_effect=HTTPException(429,"limit")), patch.object(cloud_ai,"generate") as g:
            self.assertEqual(self.post(self.url,self.body).status_code,429)
            g.assert_not_called()

    def test_provider_failure_preserves_evidence(self):
        from app.services.rag_assistant import ProviderError
        self.sign_in()
        with patch.object(cloud_ai,"identity",return_value=UID), patch.object(cloud_ai,"quota"), patch.object(cloud_ai,"generate",side_effect=ProviderError("unavailable")):
            r=self.post(self.url,self.body)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["status"],"generation_unavailable")
            self.assertTrue(r.json()["sources"])

    def test_old_endpoint_still_blocked(self):
        self.sign_in()
        self.assertEqual(self.post(f"/api/repositories/{self.repo}/assistant/ask",{"question":"cart"}).status_code,403)

class Provider(unittest.TestCase):
    def test_default_off(self):
        with patch.dict("os.environ",{},clear=True):
            self.assertIsNone(cloud_ai.Config.from_env())

    def test_auth_reject_unapproved(self):
        from fastapi import HTTPException
        with patch.object(cloud_ai,"remote",return_value=(200,{"id":"22222222-2222-4222-8222-222222222222","email_confirmed_at":"now"})):
            with self.assertRaises(HTTPException):cloud_ai.identity(CONFIG,"fake")

    def test_provider_only_sample_data_and_invalid_ids(self):
        from app.services.rag_assistant import ProviderError
        source={"id":"S1","path":"demo.py","start_line":1,"end_line":1,"symbols":[],"excerpt":"x=1","truncated":False}
        good={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps({"claims":[{"text":"x equals 1","sources":["S1"]}]})}]}}]}
        with patch.object(cloud_ai,"remote",return_value=(200,good)) as remote:
            self.assertEqual(cloud_ai.generate(CONFIG,"fixed",[source])[0],"answered")
            url, headers, body=remote.call_args.args
            self.assertTrue(url.startswith("https://generativelanguage.googleapis.com/"))
            self.assertNotIn(CONFIG.service,json.dumps(body))
            self.assertNotIn(UID,json.dumps(body))
            self.assertEqual(headers,{"x-goog-api-key":"provider-test"})
        good["candidates"][0]["content"]["parts"][0]["text"]='{"claims":[{"text":"invented","sources":["S99"]}]}'
        with patch.object(cloud_ai,"remote",return_value=(200,good)):
            with self.assertRaises(ProviderError):cloud_ai.generate(CONFIG,"fixed",[source])

if __name__=="__main__":unittest.main()

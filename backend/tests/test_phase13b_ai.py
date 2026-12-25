"""Modern Supabase key compatibility and fail-closed verification contracts.
All credentials and network responses here are fake; live checks remain required.
"""
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.cloud_main import create_app, Settings
from app.services import cloud_ai

UID = "11111111-1111-4111-8111-111111111111"
ORIGIN = "http://testserver"
ORIGIN_HEADER = {"Origin": ORIGIN}
MODERN = {"SUPABASE_PUBLISHABLE_KEY": "sb_publishable_testonly", "SUPABASE_SECRET_KEY": "sb_secret_testonly"}
LEGACY = {"SUPABASE_ANON_KEY": "eyJfake.anon.sig", "SUPABASE_SERVICE_ROLE_KEY": "eyJfake.service.sig"}
ENV = {
    "REPOMIND_AI_ENABLED": "1", "REPOMIND_AI_FREE_CONFIRMED": "1",
    "SUPABASE_URL": "https://abcdefghijklmnopqrst.supabase.co",
    "GEMINI_API_KEY": "fake-provider", "GEMINI_MODEL": "gemini-3.1-flash-lite",
    "REPOMIND_AI_ALLOWED_USERS": UID,
}
CONFIG = cloud_ai.Config(ENV["SUPABASE_URL"], MODERN["SUPABASE_PUBLISHABLE_KEY"],
                         MODERN["SUPABASE_SECRET_KEY"], ENV["GEMINI_API_KEY"],
                         ENV["GEMINI_MODEL"], frozenset({UID}))


class KeyContracts(unittest.TestCase):
    def configured(self, keys):
        with patch.dict(os.environ, {**ENV, **keys}, clear=True):
            return cloud_ai.Config.from_env()

    def test_modern_pair_precedes_legacy(self):
        cfg = self.configured({**LEGACY, **MODERN})
        self.assertEqual(cfg, CONFIG)
        self.assertNotIn(cfg.anon, repr(cfg))
        self.assertNotIn(cfg.service, repr(cfg))
        self.assertNotIn(cfg.gemini, repr(cfg))

    def test_legacy_pair_still_supported(self):
        cfg = self.configured(LEGACY)
        self.assertEqual(cfg.anon, LEGACY["SUPABASE_ANON_KEY"])
        self.assertEqual(cfg.service, LEGACY["SUPABASE_SERVICE_ROLE_KEY"])

    def test_incomplete_or_mixed_modern_pair_fails_closed(self):
        for keys in ({**LEGACY, "SUPABASE_PUBLISHABLE_KEY": MODERN["SUPABASE_PUBLISHABLE_KEY"]},
                     {**LEGACY, **MODERN, "SUPABASE_SECRET_KEY": ""},
                     {**MODERN, "SUPABASE_SECRET_KEY": LEGACY["SUPABASE_SERVICE_ROLE_KEY"]},
                     {**LEGACY, "SUPABASE_ANON_KEY": MODERN["SUPABASE_PUBLISHABLE_KEY"]}):
            with self.subTest(keys=list(keys)):
                self.assertIsNone(self.configured(keys))

    def test_login_and_identity_headers(self):
        with patch.object(cloud_ai, "remote", side_effect=[
            (200, {"access_token": "user_session_token_" * 2}),
            (200, {"id": UID, "email_confirmed_at": "confirmed"})
        ]) as remote:
            token, uid = cloud_ai.login(CONFIG, "demo@example.test", "fiction")
            self.assertEqual(uid, UID)
            first, second = remote.call_args_list
            self.assertEqual(first.args[1], {"apikey": CONFIG.anon})
            self.assertEqual(second.args[1], {"apikey": CONFIG.anon, "Authorization": "Bearer " + token})
            self.assertTrue(second.args[0].endswith("/auth/v1/user"))

    def test_modern_quota_header_is_not_bearer(self):
        with patch.object(cloud_ai, "remote", return_value=(200, {"allowed": True})) as remote:
            cloud_ai.quota(CONFIG, UID)
            url, headers, body = remote.call_args.args
            self.assertTrue(url.endswith("/rest/v1/rpc/repomind_reserve_ai_v1"))
            self.assertEqual(headers, {"apikey": CONFIG.service})
            self.assertEqual(body, {"p_uid": UID, "p_global_day": 10, "p_user_day": 3})

    def test_legacy_quota_bearer_header_preserved(self):
        cfg = replace(CONFIG, service=LEGACY["SUPABASE_SERVICE_ROLE_KEY"])
        with patch.object(cloud_ai, "remote", return_value=(200, {"allowed": True})) as remote:
            cloud_ai.quota(cfg, UID)
            self.assertEqual(remote.call_args.args[1], {"apikey": cfg.service, "Authorization": "Bearer " + cfg.service})

    def test_quota_denial_reasons_and_malformed_response(self):
        for reason, expected in [("minute", "cooldown"), ("daily", "daily quota")]:
            with patch.object(cloud_ai, "remote", return_value=(200, {"allowed": False, "reason": reason})):
                with self.assertRaises(HTTPException) as caught:
                    cloud_ai.quota(CONFIG, UID)
                self.assertEqual(caught.exception.status_code, 429)
                self.assertIn(expected, caught.exception.detail)
        with patch.object(cloud_ai, "remote", return_value=(200, {"allowed": 1})):
            with self.assertRaises(HTTPException) as caught:
                cloud_ai.quota(CONFIG, UID)
            self.assertEqual(caught.exception.status_code, 503)

    def test_identity_transient_errors_are_not_invalid_accounts(self):
        for status, expected in [(429, 503), (500, 503), (401, 403), (403, 403)]:
            with self.subTest(status=status), patch.object(cloud_ai, "remote", return_value=(status, None)):
                with self.assertRaises(HTTPException) as caught:
                    cloud_ai.identity(CONFIG, "fake-token")
                self.assertEqual(caught.exception.status_code, expected)
        with patch.object(cloud_ai, "remote", side_effect=httpx.ReadTimeout("fake private details")):
            with self.assertLogs(cloud_ai.LOG, "WARNING") as logs:
                with self.assertRaises(HTTPException) as caught:
                    cloud_ai.identity(CONFIG, "fake-token")
            self.assertEqual(caught.exception.status_code, 503)
            self.assertNotIn("fake private details", str(logs.output))

class SessionContracts(unittest.TestCase):
    def test_verify_failure_blocks_generation_and_only_invalidates_revoked_account(self):
        with patch.object(cloud_ai.Config, "from_env", return_value=CONFIG):
            with TestClient(create_app(Settings(ORIGIN, secure_cookie=False))) as c:
                c.post("/api/cloud/session", json={}, headers=ORIGIN_HEADER)
                repo = c.post("/api/cloud/demo", json={}, headers=ORIGIN_HEADER).json()["id"]
                with patch.object(cloud_ai, "login", return_value=("fake-session", UID)):
                    self.assertEqual(c.post("/api/cloud/ai/login", json={
                        "email": "fake@example.test", "password": "fiction", "eligible": True
                    }, headers=ORIGIN_HEADER).status_code, 200)
                for status, signed_in in [(503, True), (403, False)]:
                    with patch.object(cloud_ai, "identity", side_effect=HTTPException(status, "test")), patch.object(cloud_ai, "answer") as answer:
                        r = c.post(f"/api/cloud/ai/ask/{repo}", json={"question_id":"cart","eligible":True,"consent":True}, headers=ORIGIN_HEADER)
                        self.assertEqual(r.status_code, status)
                        self.assertEqual(c.get("/api/cloud/ai/status").json()["signed_in"], signed_in)
                        answer.assert_not_called()

if __name__ == "__main__":
    unittest.main()

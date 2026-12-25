"""Bounded public ZIP and refresh contracts, with no provider calls."""
from io import BytesIO
from zipfile import ZipFile
from unittest.mock import patch
import unittest

from fastapi.testclient import TestClient
from app.cloud_main import create_app, Settings, MAX_ARCHIVE
from app.services import cloud_ai

ORIGIN = "http://testserver"
HEADERS = {"Origin": ORIGIN}
ZIP_HEADERS = {**HEADERS, "Content-Type": "application/zip", "X-RepoMind-Archive-Name": "public.zip", "X-RepoMind-Public-Source": "1"}

def archive(path="main.py", code="def hello():\n    return 'public'\n"):
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr(path, code)
    return out.getvalue()

class CloudImportTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(Settings(ORIGIN, secure_cookie=False))
        self.ctx = TestClient(self.app)
        self.client = self.ctx.__enter__()
        self.addCleanup(self.ctx.__exit__, None, None, None)
        self.other = TestClient(self.app)
        self.addCleanup(self.other.close)

    def start(self, client=None):
        self.assertEqual((client or self.client).post("/api/cloud/session", json={}, headers=HEADERS).status_code, 201)

    def upload(self, client=None, content=None, headers=ZIP_HEADERS):
        return (client or self.client).post("/api/repositories/upload", content=archive() if content is None else content, headers=headers)

    def test_upload_isolation_capacity_and_delete(self):
        self.assertEqual(self.upload().status_code, 401)
        self.start()
        self.start(self.other)
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        repo = response.json()
        self.assertEqual(repo["name"], "public")
        self.assertEqual(repo["source_type"], "zip")
        self.assertEqual(self.other.get(f"/api/repositories/{repo['id']}").status_code, 404)
        self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(self.upload().status_code, 409)
        self.assertEqual(self.client.delete(f"/api/repositories/{repo['id']}", headers=HEADERS).status_code, 204)
        self.assertEqual(self.upload().status_code, 201)

    def test_zip_type_consent_cross_origin_and_filename(self):
        self.start()
        self.assertEqual(self.upload(headers={**ZIP_HEADERS, "Origin": "https://example.test"}).status_code, 403)
        self.assertEqual(self.upload(headers={**ZIP_HEADERS, "X-RepoMind-Public-Source": "0"}).status_code, 403)
        self.assertEqual(self.upload(headers={**ZIP_HEADERS, "Content-Type": "application/json"}).status_code, 415)
        self.assertEqual(self.upload(headers={**ZIP_HEADERS, "X-RepoMind-Archive-Name": "public.exe"}).status_code, 400)
        self.assertEqual(self.upload(content=b"not a zip").status_code, 400)
        self.assertEqual(self.upload(content=archive("../escape.py")).status_code, 400)

    def test_streamed_and_declared_body_limits(self):
        self.start()
        self.assertEqual(self.upload(content=b"x"*(MAX_ARCHIVE+1)).status_code, 413)
        self.assertEqual(self.upload(content=iter([b"x"*MAX_ARCHIVE,b"x"])).status_code, 413)

    def test_replace_atomic_index_invalidated_no_ai_sample(self):
        self.start()
        repo = self.upload().json()["id"]
        base = f"/api/repositories/{repo}"
        self.assertEqual(self.client.post(base+"/search-index", json={"with_embeddings":False}, headers=HEADERS).status_code, 200)
        before = self.client.get(base).json()
        self.assertEqual(self.client.post(base+"/replace", content=b"invalid", headers=ZIP_HEADERS).status_code, 400)
        self.assertEqual(self.client.get(base).json(), before)
        response = self.client.post(base+"/replace", content=archive("new.py"), headers=ZIP_HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["id"], repo)
        self.assertFalse(self.client.get(base+"/search-index").json()["ready"])
        self.assertEqual(self.client.get(base+"/files").json()[0]["path"], "new.py")
        self.assertEqual(self.client.post(base+"/refresh", json={}, headers=HEADERS).status_code, 400)
        with patch.object(cloud_ai, "quota") as quota:
            # A user ZIP named like the sample is still not eligible for Gemini.
            from app import store
            guest = self.app.state.pool.sessions[self.client.cookies.get("repomind_guest")]
            token = store.SCOPED_DB.set(guest.path)
            try:
                self.assertFalse(cloud_ai.approved_sample(repo))
            finally:
                store.SCOPED_DB.reset(token)
            quota.assert_not_called()

    def test_portable_snapshot_roundtrip_and_isolation(self):
        self.start()
        self.start(self.other)
        repo = self.upload().json()["id"]
        path = f"/api/repositories/{repo}/snapshot.zip"
        self.assertEqual(self.other.get(path).status_code, 404)
        r = self.client.get(path)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "application/zip")
        self.assertIn("no-store", r.headers["cache-control"])
        with ZipFile(BytesIO(r.content)) as z:
            self.assertEqual(z.namelist(), ["main.py"])
            self.assertIn(b"def hello", z.read("main.py"))
        self.assertEqual(self.upload(client=self.other, content=r.content).status_code, 201)

    def test_refresh_uses_only_existing_canonical_public_url(self):
        self.start()
        canonical = "https://github.com/owner/repo"
        with patch("app.cloud_main.fetch_public", return_value=(archive("root/main.py"), "owner/repo", canonical)):
            repo = self.client.post("/api/repositories/github", json={"url":canonical}, headers=HEADERS).json()["id"]
        base=f"/api/repositories/{repo}"
        with patch("app.cloud_main.fetch_public", return_value=(archive("root/new.py"), "owner/repo", canonical)) as fetch:
            result = self.client.post(base+"/refresh", json={}, headers=HEADERS)
            self.assertEqual(result.status_code, 200, result.text)
            fetch.assert_called_once_with(canonical)
        self.assertEqual(self.client.get(base+"/files").json()[0]["path"], "new.py")
        with patch("app.cloud_main.fetch_public", side_effect=ValueError("unavailable")):
            self.assertEqual(self.client.post(base+"/refresh", json={}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.get(base+"/files").json()[0]["path"], "new.py")

if __name__ == "__main__":
    unittest.main()

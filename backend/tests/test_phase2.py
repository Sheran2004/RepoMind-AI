import os
import sqlite3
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
from app.services.github import download_archive, parse_github_url
from app.services.scanner import scan_archive


def archive(files):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name, text in files.items(): z.writestr(name, text)
    return buf.getvalue()

SAMPLE = {
    "src/main.py": "from .utils import greet\n# TODO: improve\ndef main():\n    greet()\n",
    "src/utils.py": "class Greeter:\n    def greet(self): pass\ndef greet(): pass\n",
    "web/app.ts": 'import {helper} from "./helper";\nexport const run = () => helper();\n',
    "web/helper.ts": "export function helper() {}\n",
    "package.json": '{"dependencies":{"react":"^19.0.0"}}',
    "requirements.txt":"fastapi>=0.100\n",
    ".env":"SECRET=example",
    "node_modules/foo.js":"eval('bad')",
}


class IndexTests(unittest.TestCase):
    def test_source_symbols_dependencies_frameworks(self):
        result = scan_archive(archive(SAMPLE))
        self.assertEqual(result["file_count"],4)
        self.assertEqual(len(result["files"]),6)
        self.assertEqual(result["language_counts"],{"Python":2,"TypeScript":2})
        self.assertEqual({f["name"] for f in result["frameworks"]},{"React","FastAPI"})
        self.assertIn(("src/main.py","src/utils.py"), {(e["source"],e["target"]) for e in result["dependencies"]})
        self.assertIn(("web/app.ts","web/helper.ts"), {(e["source"],e["target"]) for e in result["dependencies"]})
        self.assertEqual(result["findings"][0]["line"],2)
        util = next(f for f in result["files"] if f["path"]=="src/utils.py")
        self.assertIn({"name":"Greeter.greet","kind":"method","line":2},util["symbols"])
        self.assertEqual(result["skipped"]["excluded"],2)

    def test_invalid_archive_and_traversal(self):
        for content in [b"not a zip",archive({"../file.py":"x=1"}), archive({"C:/file.py":"x=1"})]:
            with self.assertRaises(ValueError): scan_archive(content)

    def test_root_stripping_and_syntax_error(self):
        r=scan_archive(archive({"owner-repo-hidden/src/main.py":"def broken(:\n","owner-repo-hidden/src/other.py":"x=2"}),strip_root=True)
        self.assertEqual(r["files"][0]["path"],"src/main.py")
        self.assertTrue(r["warnings"])
        self.assertEqual(r["file_count"],2)

    def test_github_url(self):
        self.assertEqual(parse_github_url("https://github.com/owner/project.git"),("owner","project"))
        for url in ["http://github.com/a/b", "https://github.com.evil.example/a/b", "https://github.com@evil.example/a/b","https://github.com/a/b/tree/main","https://github.com/a/..","https://github.com/a/b?x=1"]:
            with self.assertRaises(ValueError): parse_github_url(url)

    def test_github_download_and_redirect(self):
        payload=archive({"owner-repo/src/main.py":"x=1"})
        def response(request):
            self.assertEqual(str(request.url),"https://codeload.github.com/owner/repo/zip/HEAD")
            return httpx.Response(200,content=payload)
        self.assertEqual(download_archive("https://github.com/owner/repo",httpx.MockTransport(response)),payload)
        def redirect(request): return httpx.Response(302,headers={"Location":"http://127.0.0.1/admin"})
        with self.assertRaisesRegex(ValueError,"unexpected redirect"):
            download_archive("https://github.com/owner/repo",httpx.MockTransport(redirect))


class APITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db_path=Path(self.tmp.name)/"repomind.db"
        self.path_patch=patch.object(store,"DB_PATH",self.db_path)
        self.path_patch.start()
        self.env_patch=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(self.db_path)})
        self.env_patch.start()
        self.client=TestClient(app,base_url="http://127.0.0.1")
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.env_patch.stop()
        self.path_patch.stop()
        self.tmp.cleanup()

    def upload(self, data=SAMPLE):
        return self.client.post("/api/repositories/upload",files={"file":("sample.zip",archive(data),"application/zip")})

    def test_full_zip_lifecycle(self):
        self.assertEqual(self.client.get("/api/health").json()["version"],"1.0.0")
        res=self.upload()
        self.assertEqual(res.status_code,201,res.text)
        repo=res.json()
        rid=repo["id"]
        self.assertTrue(repo["indexed"])
        self.assertEqual(repo["dependency_count"],2)
        self.assertEqual(self.client.get("/api/repositories").json()[0]["id"],rid)
        files=self.client.get(f"/api/repositories/{rid}/files").json()
        target=next(f for f in files if f["path"]=="src/main.py")
        self.assertNotIn("content",target)
        source=self.client.get(f"/api/repositories/{rid}/files/{target['id']}").json()
        self.assertIn("def main",source["content"])
        self.assertEqual(source["imports"][0]["targets"],["src/utils.py"])
        page=self.client.get(f"/api/repositories/{rid}/dependencies?limit=1").json()
        self.assertEqual(page["total"],2)
        self.assertEqual(len(page["items"]),1)
        self.assertEqual(self.client.get(f"/api/repositories/{rid}/files/999999").status_code,404)
        wrong=self.client.post(f"/api/repositories/{rid}/replace",files={"file":("bad.zip",b"bad")})
        self.assertEqual(wrong.status_code,400)
        self.assertEqual(self.client.get(f"/api/repositories/{rid}").json()["file_count"],4)
        replaced=self.client.post(f"/api/repositories/{rid}/replace",files={"file":("new.zip",archive({"new.py":"print(1)"}))})
        self.assertEqual(replaced.status_code,200,replaced.text)
        self.assertEqual(replaced.json()["id"],rid)
        self.assertEqual(replaced.json()["file_count"],1)
        self.assertEqual(self.client.get(f"/api/repositories/{rid}/dependencies").json()["total"],0)
        self.assertEqual(self.client.delete(f"/api/repositories/{rid}").status_code,204)
        self.assertEqual(self.client.get(f"/api/repositories/{rid}").status_code,404)
        with closing(store.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM source_files").fetchone()[0],0)

    def test_legacy_record_reindex(self):
        with closing(store.connect()) as db, db:
            db.execute("INSERT INTO repositories VALUES(7,'previous',3,9,'{\"Python\":2,\"TypeScript\":1}','2026-12-23 00:00:00')")
            db.execute("INSERT INTO findings(repository_id,path,line,severity,message) VALUES(7,'main.py',1,'info','TODO')")
        old=self.client.get("/api/repositories/7").json()
        self.assertFalse(old["indexed"])
        self.assertEqual(old["finding_count"],1)
        self.assertEqual(old["file_count"],3)
        r=self.client.post("/api/repositories/7/replace",files={"file":("sample.zip",archive(SAMPLE))})
        self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(r.json()["indexed"])
        self.assertEqual(r.json()["id"],7)

    def test_github_import_and_refresh_mocked(self):
        data=archive({"owner-project-abc/src/main.py":"print('old')"})
        with patch("app.api.repositories.download_archive",return_value=data):
            res=self.client.post("/api/repositories/github",json={"url":"https://github.com/owner/project"})
        self.assertEqual(res.status_code,201,res.text)
        rid=res.json()["id"]
        self.assertEqual(res.json()["source_type"],"github")
        with patch("app.api.repositories.download_archive",side_effect=ValueError("Network unavailable")):
            res=self.client.post(f"/api/repositories/{rid}/refresh")
            self.assertEqual(res.status_code,400)
        files=self.client.get(f"/api/repositories/{rid}/files").json()
        old=self.client.get(f"/api/repositories/{rid}/files/{files[0]['id']}").json()
        self.assertIn("old",old["content"])
        with patch("app.api.repositories.download_archive",return_value=archive({"owner-project-new/src/main.py":"print('new')\n# TODO"})):
            res=self.client.post(f"/api/repositories/{rid}/refresh")
            self.assertEqual(res.status_code,200,res.text)
            self.assertEqual(res.json()["id"],rid)
            self.assertEqual(res.json()["finding_count"],1)

    def test_disallowed_origin(self):
        self.assertEqual(self.client.post("/api/repositories/github",json={"url":"https://github.com/a/b"},headers={"Origin":"https://example.org"}).status_code,403)


class MigrationTests(unittest.TestCase):
    def test_copies_legacy_database_without_destroying_it(self):
        with tempfile.TemporaryDirectory() as folder:
            old=Path(folder)/"old.db"
            new=Path(folder)/"project"/"storage"/"repomind.db"
            with closing(sqlite3.connect(old)) as db:
                db.executescript("""CREATE TABLE repositories (id INTEGER PRIMARY KEY, name VARCHAR(180), file_count INTEGER, line_count INTEGER, language_counts JSON, created_at DATETIME);
                  CREATE TABLE findings(id INTEGER PRIMARY KEY,repository_id INTEGER,path VARCHAR(700),line INTEGER,severity VARCHAR(20),message VARCHAR(350));
                  INSERT INTO repositories VALUES(11,'existing',3,9,'{"Python":2}', '2026-12-23 00:00:00');
                  INSERT INTO findings VALUES(1,11,'main.py',1,'info','TODO');""")
            original_bytes=old.read_bytes()
            with patch.object(store,"DB_PATH",new),patch.object(store,"LEGACY_PATH",old),patch.dict(os.environ,clear=False):
                os.environ.pop("REPOMIND_DB_PATH",None)
                store.initialize()
                preserved=store.get_repository(11)
                self.assertEqual(preserved["name"],"existing")
                self.assertFalse(preserved["indexed"])
                self.assertEqual(preserved["finding_count"],1)
                self.assertTrue(new.is_file())
                store.initialize()
                self.assertEqual(len(store.list_repositories()),1)
            self.assertEqual(old.read_bytes(),original_bytes)

if __name__ == "__main__": unittest.main()

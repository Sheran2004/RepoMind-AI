import asyncio
from contextlib import closing
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
from app import store
from app.main import app, BoundedBody
from app.services import local_server, workspace_report, code_search, technical_debt, security

def archive(files=None):
    b=BytesIO()
    with ZipFile(b,"w") as z:
        for path,source in (files or {"app/core.py":"# TODO: cleanup\ndef val():\n    return 1\n",
                "app/service.py":"from .core import val\n","app/api.py":"from .service import val\n",
                "requirements.txt":"requests>=2\n"}).items():z.writestr(path,source)
    return b.getvalue()

class LocalRelease(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)
        self.db=patch.object(store,"DB_PATH",self.path/"test.db");self.db.start()
        self.env=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(self.path/"test.db")});self.env.start()
        self.dist=patch.object(local_server,"FRONTEND_DIST",self.path/"dist");self.dist.start()
        self.client=TestClient(app,base_url="http://127.0.0.1:8002");self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);self.dist.stop();self.env.stop();self.db.stop();self.tmp.cleanup()
    def upload(self,origin="http://127.0.0.1:8002"):
        r=self.client.post("/api/repositories/upload",files={"file":("integration-test.zip",archive(),"application/zip")},headers={"Origin":origin})
        self.assertEqual(r.status_code,201,r.text);return r.json()
    def create_dist(self):
        dist=self.path/"dist";(dist/"assets").mkdir(parents=True)
        (dist/"index.html").write_text('<html>RepoMind AI<script type="module" src="/assets/demo.js"></script></html>',encoding="utf-8")
        (dist/"assets"/"demo.js").write_text("console.log('test fixture')",encoding="utf-8")
        (dist/"config.txt").write_text("not public")
        return dist
    def test_production_root_and_asset(self):
        self.create_dist()
        r=self.client.get("/")
        self.assertEqual(r.status_code,200)
        self.assertIn("RepoMind AI",r.text)
        self.assertEqual(r.headers["cache-control"],"no-store")
        self.assertEqual(r.headers["x-content-type-options"],"nosniff")
        self.assertEqual(r.headers["x-frame-options"],"DENY")
        self.assertEqual(self.client.head("/").status_code,200)
        self.assertIn("test fixture",self.client.get("/assets/demo.js").text)
        self.assertEqual(self.client.get("/config.txt").status_code,404)
        self.assertEqual(self.client.get("/api/no-such-route").status_code,404)
    def test_missing_build_status(self):
        r=self.client.get("/")
        self.assertEqual(r.status_code,503)
        self.assertEqual(r.json()["frontend"],"not_built")
        status=self.client.get("/api/system/status").json()
        self.assertFalse(status["frontend_built"])
        self.assertTrue(status["ml_model_ready"])
        self.assertTrue(status["synthetic_report_current"])
        self.assertFalse(status["public_hosting_supported"])
    def test_asset_escape(self):
        dist=self.create_dist()
        self.assertEqual(self.client.get("/assets/%2e%2e/config.txt").status_code,404)
        self.assertEqual(self.client.get("/assets/%2e%2e%5cconfig.txt").status_code,404)
        self.assertEqual(self.client.get("/assets/missing.js").status_code,404)
        try:(dist/"assets"/"link.txt").symlink_to(self.path/"test.db")
        except OSError:return
        self.assertEqual(self.client.get("/assets/link.txt").status_code,404)
    def test_origin_and_host(self):
        self.upload("http://localhost:8002")
        self.upload("http://localhost:5173")
        self.assertEqual(self.client.post("/api/repositories/upload",headers={"Origin":"https://other.example"}).status_code,403)
        self.assertEqual(self.client.get("/api/health",headers={"Host":"other.example"}).status_code,400)
        self.assertEqual(self.client.get("/api/health").headers["cache-control"],"no-store")
    def test_body_limit(self):
        r=self.client.post("/api/repositories/upload",headers={"Content-Length":str(16*1024*1024+1)})
        self.assertEqual(r.status_code,413)
        self.assertEqual(self.client.post("/api/repositories/upload",headers={"Content-Length":"-1"}).status_code,400)
    def test_workspace_consistency(self):
        repo=self.upload()
        rid=repo["id"];base=f"/api/repositories/{rid}"
        a=self.client.get(base+"/architecture").json()
        d=self.client.get(base+"/technical-debt").json()
        s=self.client.get(base+"/security").json()
        before=self.client.get(base).json()
        result=self.client.get(base+"/workspace-report")
        self.assertEqual(result.status_code,200,result.text)
        report=result.json()
        self.assertEqual(report["repository"]["scanned_at"],repo["scanned_at"])
        self.assertEqual(report["architecture"]["metrics"],a["file_graph"]["metrics"])
        self.assertEqual(report["technical_debt"]["metrics"],d["metrics"])
        self.assertEqual(report["security"]["metrics"],s["metrics"])
        self.assertFalse(report["retrieval"]["ready"])
        self.assertEqual(self.client.get(base).json(),before)
        self.assertNotIn("return 1",result.text)
        self.assertNotIn("findings",report["security"])
        self.assertEqual(self.client.post(base+"/search-index",json={"with_embeddings":False}).status_code,200)
        ready=self.client.get(base+"/workspace-report").json()
        self.assertTrue(ready["retrieval"]["ready"])
        self.assertGreater(ready["retrieval"]["chunk_count"],0)
        self.assertEqual(self.client.get("/api/system/status").json()["indexed_repositories"],1)
    def test_workspace_missing_or_legacy(self):
        self.assertEqual(self.client.get("/api/repositories/999/workspace-report").status_code,404)
        with closing(store.connect()) as db,db:
            db.execute("INSERT INTO repositories VALUES(12,'legacy',1,2,'{}','2026-01-01')")
        self.assertEqual(self.client.get("/api/repositories/12/workspace-report").status_code,409)
    def test_report_snapshot_read_transaction(self):
        repo=self.upload();rid=repo["id"]
        original=technical_debt.analyze_rows
        def replace(rows,graph,profile):
            # Source changes after the report reads its snapshot. Every module still uses
            # the copied pre-replacement rows and the old scan revision.
            from app.services.scanner import scan_archive
            store.save_scan("new",scan_archive(archive({"new.py":"x=1"})),"zip",repo_id=rid)
            return original(rows,graph,profile)
        with patch.object(technical_debt,"analyze_rows",side_effect=replace):
            report=workspace_report.report(rid)
        self.assertEqual(report["repository"]["scanned_at"],repo["scanned_at"])
        self.assertEqual(report["repository"]["source_files"],3)
        self.assertEqual(report["architecture"]["metrics"]["edges"],2)
        self.assertNotEqual(store.get_repository(rid)["scanned_at"],repo["scanned_at"])

class StreamingLimit(unittest.TestCase):
    def test_actual_chunked_body_is_bounded(self):
        received=iter([{"type":"http.request","body":b"123","more_body":True},
                       {"type":"http.request","body":b"456","more_body":False}])
        messages=[]
        async def receive():return next(received)
        async def send(msg):messages.append(msg)
        async def unreachable(*args):self.fail("Oversized body reached app.")
        with patch("app.main.BODY_LIMIT",5):
            asyncio.run(BoundedBody(unreachable)({"type":"http","method":"POST","asgi":{"version":"3.0"}},receive,send))
        self.assertEqual(messages[0]["status"],413)


class BackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec=importlib.util.spec_from_file_location("backup_repomind",Path(__file__).resolve().parents[2]/"scripts/backup_repomind.py")
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);cls.backup=staticmethod(mod.backup)
    def test_backup_preserves_populated_db_and_refuses_overwrite(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source.db";dest=Path(tmp)/"dest.db"
            with closing(sqlite3.connect(source)) as db,db:
                db.executescript("CREATE TABLE repositories(id INTEGER); INSERT INTO repositories VALUES(1); CREATE TABLE research_records(id TEXT); INSERT INTO research_records VALUES('test');")
            self.assertEqual(self.backup(source,dest),{"repositories":1,"research_records":1})
            with closing(sqlite3.connect(dest)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            original=dest.read_bytes()
            with self.assertRaises(FileExistsError):self.backup(source,dest)
            self.assertEqual(dest.read_bytes(),original)
    def test_backup_rejects_wrong_db_and_removes_incomplete_output(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"other.db";dest=Path(tmp)/"bad-backup.db"
            with closing(sqlite3.connect(source)) as db,db:db.execute("CREATE TABLE other(id INTEGER)")
            with self.assertRaisesRegex(ValueError,"Not a RepoMind"):self.backup(source,dest)
            self.assertFalse(dest.exists())

if __name__=="__main__":unittest.main()

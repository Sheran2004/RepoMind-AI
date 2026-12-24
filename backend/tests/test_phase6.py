import os
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
from app import store
from app.main import app
from app.services.security import python_signals,js_signals,dependencies

def archive(files):
    buffer=BytesIO()
    with ZipFile(buffer,"w") as z:
        for path,source in files.items():z.writestr(path,source)
    return buffer.getvalue()

def collect(fn,source):
    result=[]
    fn(source,lambda r,l,d,m:result.append((r,l)))
    return result

class SecurityRules(unittest.TestCase):
    def test_python_alias_and_safe_alternative(self):
        src="import subprocess as sp\nfrom pickle import loads as restore\nimport yaml\nsp.run(['echo','test'])\nsp.run('sample', shell=True)\nrestore(b'fake')\nyaml.load('x',Loader=yaml.SafeLoader)\nyaml.load('x')\n"
        self.assertEqual(collect(python_signals,src),[("shell-execution",5),("pickle-load",6),("yaml-load",8)])
    def test_python_credential_candidates(self):
        src="api_key='synthetic-not-real-123'\nsecret='changeme'\npassword=os.getenv('PASSWORD')\nsettings={'client_secret':'a-fake-test-literal'}\nconnect(password='not-a-real-password')"
        self.assertEqual(collect(python_signals,src),[("literal-secret",1),("literal-secret",4),("literal-secret",5)])
    def test_python_transport_hash_sql(self):
        src="import requests as r\nfrom hashlib import sha1\nr.get('https://example.invalid', verify=False)\nsha1(b'example')\ncursor.execute(f'SELECT {column}')\ncursor.execute('SELECT ?', (value,))"
        self.assertEqual(collect(python_signals,src),[("tls-bypass",3),("weak-hash",4),("sql-format",5)])
    def test_comments_and_strings_not_calls(self):
        src="# eval(x)\nmessage='eval(x)'\n# API_KEY = 'not-real-123'\ndef normal(x): return x"
        self.assertEqual(collect(python_signals,src),[])
        js="// eval(x)\nconst note = 'eval(x)';\n// const apiKey = 'not-real-123';\nconst x = 1;"
        self.assertEqual(collect(js_signals,js),[])
    def test_js_findings(self):
        src="const apiKey = 'fictional-candidate-123';\nnode.innerHTML = value;\nconst opts = { rejectUnauthorized: false };\neval(value);"
        self.assertEqual(set(collect(js_signals,src)),{("literal-secret",1),("html-insertion",2),("tls-bypass",3),("dynamic-eval",4)})
    def test_declarations_redact_url(self):
        row={"path":"package.json","content":'{"dependencies":{"a":"1.2.3","b":"^1.2.3","c":"https://fake-secret@example.invalid/x","d":"fakeSecret123"}}'}
        items,omissions=dependencies(row)
        self.assertEqual(omissions,0)
        self.assertEqual([x["kind"] for x in items],["exact","range","other","other"])
        self.assertNotIn("fake-secret",str(items));self.assertNotIn("fakeSecret123",str(items))

class SecurityAPI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"security.db"
        self.db_patch=patch.object(store,"DB_PATH",self.db);self.db_patch.start()
        self.env=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(self.db)});self.env.start()
        self.client=TestClient(app,base_url="http://127.0.0.1");self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.db_patch.stop();self.tmp.cleanup()
    def upload(self,files):
        r=self.client.post("/api/repositories/upload",files={"file":("security.zip",archive(files),"application/zip")})
        self.assertEqual(r.status_code,201,r.text)
        return r.json()["id"]
    def report(self,rid):
        r=self.client.get(f"/api/repositories/{rid}/security");self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_counts_and_redaction(self):
        rid=self.upload({"app.py":"password='synthetic-test-value-should-not-leak'\neval(value)\n","web.ts":"node.innerHTML = value;\n","secret.py":"marker='-----BEGIN PRIVATE KEY-----'\n","requirements.txt":"demo-lib==1.2.3\n"})
        report=self.report(rid)
        self.assertEqual(report["metrics"]["finding_count"],4)
        self.assertEqual(report["metrics"]["secret_candidates"],2)
        self.assertEqual(report["metrics"]["high_count"],3)
        self.assertNotIn("synthetic-test-value-should-not-leak",str(report))
        self.assertNotIn("-----BEGIN PRIVATE KEY-----",str(report))
        self.assertEqual(report["advisory_status"],"not_checked")
    def test_manifest_inventory(self):
        rid=self.upload({"requirements.txt":"foo==1.2.3\nbar>=2.0\n-r other.txt\nbaz @ https://user:fakepass@example.invalid/abc\n","package.json":'{"dependencies":{"a":"1.2.3","b":"^2.0.0"},"devDependencies":{"c":"*"}}',"pyproject.toml":'[project]\nname="demo"\ndependencies=["qux==4.5.6"]\n[project.optional-dependencies]\ntest=["pytest>=8"]\n'})
        report=self.report(rid);m=report["metrics"]
        self.assertEqual(m["dependency_count"],8)
        self.assertEqual(m["exact_declarations"],3)
        self.assertEqual(m["manifest_scanned"],3)
        self.assertEqual(m["manifest_omissions"],1)
        self.assertNotIn("fakepass",str(report))
    def test_excluded_and_invalid_sources(self):
        rid=self.upload({".env":"API_KEY=hidden-fake-value","bad.py":"def broken(:","clean.py":"def hello():\n    return 1\n","Cargo.toml":"[package]\nname='demo'"})
        report=self.report(rid);m=report["metrics"]
        self.assertEqual(m["finding_count"],0)
        self.assertEqual(m["python_parsed"],1)
        self.assertEqual(m["python_skipped"],1)
        self.assertEqual(report["skipped"]["excluded"],1)
        self.assertNotIn("hidden-fake-value",str(report))
    def test_read_only(self):
        rid=self.upload({"sample.py":"def hi(): return 1","requirements.txt":"foo==2.0"})
        before=self.client.get(f"/api/repositories/{rid}").json()
        first=self.report(rid)
        self.assertEqual(first,self.report(rid))
        self.assertEqual(before,self.client.get(f"/api/repositories/{rid}").json())
        self.assertEqual(self.client.get("/api/health").json()["version"],"1.0.0")
    def test_missing_and_legacy(self):
        self.assertEqual(self.client.get("/api/repositories/999/security").status_code,404)
        with closing(store.connect()) as db, db:
            db.execute("INSERT INTO repositories VALUES(999,'legacy',1,1,'{}','2026-12-23 00:00:00')")
        self.assertEqual(self.client.get("/api/repositories/999/security").status_code,409)
    def test_malformed_manifest_no_crash(self):
        rid=self.upload({"package.json":"{ invalid json","pyproject.toml":"[invalid","no.js":"// eval(value)"})
        r=self.report(rid)
        self.assertEqual(r["metrics"]["manifest_omissions"],2)
        self.assertEqual(r["metrics"]["dependency_count"],0)

if __name__=="__main__":unittest.main()

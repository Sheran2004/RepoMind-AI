import ast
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
from app.services.technical_debt import function_metrics,unused_import_candidates,comment_markers

def archive(files):
    data=BytesIO()
    with ZipFile(data,"w") as z:
        for name,content in files.items():z.writestr(name,content)
    return data.getvalue()

class DebtAlgorithmTests(unittest.TestCase):
    def test_complexity_does_not_count_nested_functions(self):
        node=ast.parse("def outer(a,b):\n    if a and b:\n        for i in range(2):\n            if i: pass\n    def inner():\n        if True: pass\n    return 1").body[0]
        result=function_metrics(node)
        self.assertEqual(result["complexity"],5)
        self.assertEqual(result["nesting"],3)
        self.assertEqual(result["parameter_count"],2)
    def test_unused_import_exclusions(self):
        tree=ast.parse("import os\nimport math\nfrom typing import List\nfrom x import Y\n__all__=['Y']\ndef f(x:'List[int]'):\n    return math.pi")
        self.assertEqual(unused_import_candidates(tree,"sample.py"),[(1,"os","os")])
        self.assertEqual(unused_import_candidates(tree,"__init__.py"),[])
        self.assertEqual(unused_import_candidates(ast.parse("import os\nprint(globals())"),"sample.py"),[])
    def test_comments_only_python(self):
        self.assertEqual(comment_markers("x='TODO'\n# TODO: actual\nprint(x) # FIXME\n","Python"),[2,3])
        self.assertEqual(comment_markers("const msg='TODO';\n// FIXME: actual\n","TypeScript"),[2])

class DebtAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"debt.db"
        self.path_patch=patch.object(store,"DB_PATH",self.db);self.path_patch.start()
        self.env_patch=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(self.db)});self.env_patch.start()
        self.client=TestClient(app,base_url="http://127.0.0.1");self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env_patch.stop();self.path_patch.stop();self.tmp.cleanup()
    def upload(self,files):
        res=self.client.post("/api/repositories/upload",files={"file":("debt.zip",archive(files),"application/zip")})
        self.assertEqual(res.status_code,201,res.text);return res.json()["id"]
    def report(self,rid,profile="balanced"):
        res=self.client.get(f"/api/repositories/{rid}/technical-debt",params={"profile":profile})
        self.assertEqual(res.status_code,200,res.text);return res.json()
    def test_python_findings_and_function_metrics(self):
        source="import os\n# TODO: fix\ndef work(a,b,c,d,e,f):\n    if a:\n        if b:\n            if c:\n                if d:\n                    if e and f: return 1\n    try:\n        return 0\n    except:\n        return -1\n"
        rid=self.upload({"work.py":source})
        result=self.report(rid,"strict")
        rules={f["rule"] for f in result["findings"]}
        self.assertTrue({"complex-function","deep-nesting","many-parameters","unused-import","maintenance-marker","bare-except"}<=rules)
        self.assertEqual(result["metrics"]["python_functions_analyzed"],1)
        self.assertEqual(result["functions"][0]["parameter_count"],6)
        self.assertEqual(next(f for f in result["findings"] if f["rule"]=="unused-import")["line"],1)
    def test_clone_groups(self):
        body="(x):\n    y=x+1\n    z=y*2\n    n=z+3\n    return n\n"
        rid=self.upload({"a.py":"def first"+body,"b.py":"def second"+body})
        r=self.report(rid)
        self.assertEqual(r["metrics"]["duplicate_groups"],1)
        self.assertEqual(r["duplicate_groups"][0]["size"],2)
        dup=[f for f in r["findings"] if f["rule"]=="duplicate-function"]
        self.assertEqual(len(dup),2);self.assertEqual(dup[0]["related"][0]["path"],"b.py")
    def test_cycle_and_profile(self):
        rid=self.upload({"a.py":"import b\n"+"x=1\n"*260,"b.py":"import a\n"})
        balanced=self.report(rid);strict=self.report(rid,"strict")
        self.assertEqual(balanced["metrics"]["cycle_groups"],1)
        self.assertEqual(sum(f["rule"]=="cycle-member" for f in balanced["findings"]),2)
        self.assertFalse(any(f["rule"]=="large-file" for f in balanced["findings"]))
        self.assertTrue(any(f["rule"]=="large-file" for f in strict["findings"]))
    def test_js_does_not_claim_ast_analysis(self):
        rid=self.upload({"app.ts":"// TODO: review\nexport const x = 1;\n"+"//"+"a"*140+"\n","package.json":"{}"})
        r=self.report(rid)
        self.assertEqual(r["metrics"]["python_parsed_files"],0)
        self.assertEqual(r["metrics"]["python_functions_analyzed"],0)
        self.assertEqual(r["metrics"]["source_files"],1)
        self.assertEqual({f["rule"] for f in r["findings"]},{"maintenance-marker","long-lines"})
    def test_clean_and_syntax_error(self):
        rid=self.upload({"clean.py":"def hi():\n    return 1\n","broken.py":"def bad(:\n    pass"})
        r=self.report(rid)
        self.assertEqual(r["metrics"]["python_parsed_files"],1)
        self.assertEqual(r["metrics"]["python_skipped_files"],1)
        self.assertEqual(r["metrics"]["finding_count"],0)
        self.assertTrue(r["warnings"])
    def test_aggregate_and_read_only(self):
        rid=self.upload({"sample.py":"import os\n# TODO\n"})
        strict=self.report(rid,"strict")
        self.assertEqual(strict["metrics"]["finding_count"],2)
        self.assertEqual(strict["metrics"]["weighted_points"],3)
        self.assertEqual(strict["metrics"]["estimated_review_minutes"],10)
        before=self.client.get(f"/api/repositories/{rid}").json()
        self.report(rid)
        after=self.client.get(f"/api/repositories/{rid}").json()
        self.assertEqual(before,after)
        self.assertEqual(self.client.get("/api/health").json()["version"],"1.0.0")
    def test_missing_legacy_and_invalid_profile(self):
        self.assertEqual(self.client.get("/api/repositories/999/technical-debt").status_code,404)
        with closing(store.connect()) as db,db:
            db.execute("INSERT INTO repositories VALUES(888,'legacy',1,1,'{}','2026-12-23 00:00:00')")
        self.assertEqual(self.client.get("/api/repositories/888/technical-debt").status_code,409)
        self.assertEqual(self.client.get("/api/repositories/888/technical-debt?profile=bogus").status_code,422)

if __name__=="__main__":unittest.main()

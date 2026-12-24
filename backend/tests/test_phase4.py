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
from app.services.impact import simulate, is_test, normalized_stem


def archive(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return data.getvalue()


class ImpactTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "impact.db"
        self.path_patch = patch.object(store, "DB_PATH", self.db)
        self.path_patch.start()
        self.env_patch = patch.dict(os.environ, {"REPOMIND_DB_PATH": str(self.db)})
        self.env_patch.start()
        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env_patch.stop()
        self.path_patch.stop()
        self.tmp.cleanup()

    def upload(self, files):
        res = self.client.post("/api/repositories/upload", files={"file": ("impact.zip", archive(files), "application/zip")})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def run_sim(self, repo, paths, change="implementation", depth=None, **kwargs):
        payload = {"changed_paths":paths,"change_type":change,"max_depth":depth,**kwargs}
        res = self.client.post(f"/api/repositories/{repo['id']}/impact", json=payload)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def demo(self):
        return self.upload({
            "backend/models.py":"class Model: pass\n",
            "backend/services.py":"from .models import Model\n",
            "backend/main.py":"from .services import Model\n",
            "frontend/App.tsx":'import {api} from "./api";\n',
            "frontend/api.ts":"export const api = 1;\n",
            "frontend/package.json":'{"dependencies":{"react":"1"}}',
            "backend/requirements.txt":"fastapi\n",
        })

    def test_reverse_direct_transitive_and_evidence(self):
        repo = self.demo()
        result = self.run_sim(repo, ["backend/models.py"])
        self.assertEqual(result["metrics"]["affected_count"], 2)
        self.assertEqual(result["metrics"]["direct_count"], 1)
        self.assertEqual(result["metrics"]["transitive_count"], 1)
        items = {r["path"]:r for r in result["affected"]}
        self.assertEqual(items["backend/services.py"]["depth"],1)
        self.assertEqual(items["backend/main.py"]["depth"],2)
        self.assertEqual(items["backend/main.py"]["via_id"],"file:backend/services.py")
        self.assertEqual(items["backend/main.py"]["evidence"][0]["line"],1)
        self.assertEqual(items["backend/main.py"]["seed_id"],"file:backend/models.py")
        self.assertEqual(result["risk"]["score"],29.3)
        self.assertEqual(result["risk"]["level"],"Moderate")

    def test_no_forward_traversal(self):
        repo = self.demo()
        result = self.run_sim(repo, ["backend/main.py"])
        self.assertEqual(result["metrics"]["full_reachable_count"],0)
        self.assertEqual(result["risk"]["score"],7)

    def test_depth_cap_risk_still_full(self):
        repo = self.demo()
        full = self.run_sim(repo,["backend/models.py"])
        limited = self.run_sim(repo,["backend/models.py"],depth=1)
        self.assertEqual(limited["metrics"]["affected_count"],1)
        self.assertEqual(limited["metrics"]["beyond_depth_count"],1)
        self.assertEqual(limited["metrics"]["full_reachable_count"],2)
        self.assertEqual(limited["risk"],full["risk"])

    def test_multi_seed_dedup_and_shortest(self):
        repo = self.demo()
        result = self.run_sim(repo,["backend/models.py","backend/services.py","backend/models.py"])
        self.assertEqual(result["metrics"]["changed_count"],2)
        self.assertEqual(result["metrics"]["affected_count"],1)
        self.assertEqual(result["affected"][0]["path"],"backend/main.py")
        self.assertEqual(result["affected"][0]["seed_id"],"file:backend/services.py")
        self.assertEqual(result["affected"][0]["depth"],1)

    def test_circular_group_terminates(self):
        repo = self.upload({"a.py":"import b\n","b.py":"import a\n","consumer.py":"import a\n","isolated.py":"print(1)"})
        result = self.run_sim(repo,["a.py"])
        self.assertEqual(result["metrics"]["affected_count"],2)
        self.assertEqual(result["metrics"]["direct_count"],2)
        self.assertEqual(result["metrics"]["transitive_count"],0)
        self.assertEqual(result["risk"]["cyclic_groups"],[1])
        self.assertEqual(next(f["points"] for f in result["risk"]["factors"] if f["name"]=="Circular coupling"),15)

    def test_test_suggestions_distinguish_evidence(self):
        repo = self.upload({"models.py":"class Model: pass\n","service.py":"import models\n","tests/test_service.py":"import service\n","tests/test_models.py":"def test_dummy(): pass\n","tests/test_unknown.py":"def test_dummy(): pass\n"})
        result = self.run_sim(repo,["models.py"])
        suggestions={r["path"]:r for r in result["test_recommendations"]}
        self.assertEqual(suggestions["tests/test_service.py"]["kind"],"graph_reachable")
        self.assertEqual(suggestions["tests/test_service.py"]["depth"],2)
        self.assertEqual(suggestions["tests/test_models.py"]["kind"],"name_match")
        self.assertIn("models.py",suggestions["tests/test_models.py"]["matched_paths"])
        self.assertNotIn("tests/test_unknown.py",suggestions)
        self.assertTrue(is_test("src/user.spec.ts"))
        self.assertEqual(normalized_stem("tests/test_service.py"),"service")
        self.assertEqual(normalized_stem("latest.py"),"latest")

    def test_change_category_only_adjusts_points(self):
        repo=self.demo()
        impl=self.run_sim(repo,["backend/models.py"])
        delete=self.run_sim(repo,["backend/models.py"],change="deletion")
        self.assertEqual(impl["affected"],delete["affected"])
        self.assertEqual(round(delete["risk"]["score"]-impl["risk"]["score"],1),8.0)

    def test_stale_missing_invalid_legacy(self):
        repo=self.demo()
        url=f"/api/repositories/{repo['id']}/impact"
        self.assertEqual(self.client.post(url,json={"changed_paths":["missing.py"]}).status_code,400)
        self.assertEqual(self.client.post(url,json={"changed_paths":[]}).status_code,422)
        self.assertEqual(self.client.post(url,json={"changed_paths":["backend/models.py"],"max_depth":0}).status_code,422)
        self.assertEqual(self.client.post(url,json={"changed_paths":["backend/models.py"],"expected_scanned_at":"old"}).status_code,409)
        self.assertEqual(self.client.post("/api/repositories/999/impact",json={"changed_paths":["a.py"]}).status_code,404)
        with closing(store.connect()) as db,db:
            db.execute("INSERT INTO repositories VALUES(888,'legacy',1,1,'{}','2026-12-23 00:00:00')")
        self.assertEqual(self.client.post("/api/repositories/888/impact",json={"changed_paths":["a.py"]}).status_code,409)

    def test_read_only_simulation(self):
        repo=self.demo()
        before=self.client.get(f"/api/repositories/{repo['id']}").json()
        self.run_sim(repo,["backend/models.py"])
        after=self.client.get(f"/api/repositories/{repo['id']}").json()
        self.assertEqual(before,after)
        self.assertEqual(self.client.get("/api/health").json()["version"],"1.0.0")

    def test_large_chain_iterative_bounded(self):
        nodes=[]; edges=[]
        for i in range(2000):
            nodes.append({"id":str(i),"path":f"f{i}.py","cycle_group":None})
            if i: edges.append({"source":str(i),"target":str(i-1),"reference_count":1,"evidence":[]})
        result=simulate({"nodes":nodes,"edges":edges},["f0.py"],max_depth=5)
        self.assertEqual(result["metrics"]["full_reachable_count"],1999)
        self.assertEqual(result["metrics"]["affected_count"],5)
        self.assertEqual(result["metrics"]["max_reached_depth"],1999)

if __name__=="__main__":
    unittest.main()

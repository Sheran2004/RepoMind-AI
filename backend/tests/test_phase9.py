import json
import math
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
from app import store
from app.main import app
from app.services import ml_risk as ml

def archive(files):
    buff=BytesIO()
    with ZipFile(buff,"w") as z:
        for path,source in files.items():z.writestr(path,source)
    return buff.getvalue()

class ModelTests(unittest.TestCase):
    def test_metadata(self):
        model=ml.load_model()
        self.assertEqual(model["data_origin"],"synthetic_graph_simulation")
        self.assertEqual(model["feature_order"],list(ml.FEATURE_KEYS))
        self.assertEqual(model["training"]["train_rows"]+model["training"]["test_rows"],model["training"]["scenarios"])
        c=model["evaluation"]["model"]["confusion"]
        self.assertEqual(sum(c.values()),model["training"]["test_rows"])
        self.assertEqual(c["tp"]+c["fn"],model["training"]["test_positive"])
    def test_contributions_reconstruct_logit(self):
        model=ml.load_model()
        features={k:model["means"][i] for i,k in enumerate(ml.FEATURE_KEYS)}
        features["direct_count"]+=1
        pred=ml.score_model(features,model)
        self.assertAlmostEqual(pred["logit"],pred["intercept"]+sum(c["contribution"] for c in pred["contributions"]),places=5)
        self.assertAlmostEqual(pred["model_output"],ml.sigmoid(pred["logit"]),places=6)
        self.assertTrue(0<=pred["score"]<=100)
    def test_out_of_range(self):
        model=ml.load_model()
        features={k:model["means"][i] for i,k in enumerate(ml.FEATURE_KEYS)}
        features["reachable_count"]=1000000
        result=ml.score_model(features,model)
        self.assertIn("reachable_count",result["out_of_range_features"])
        self.assertTrue(math.isfinite(result["model_output"]))
    def test_no_heuristic_input(self):
        self.assertNotIn("heuristic_score",ml.FEATURE_KEYS)
        self.assertEqual(len(ml.FEATURE_KEYS),10)
    def test_bad_artifact(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"invalid.json"
            path.write_text('{"target":"wrong"}')
            with patch.object(ml,"MODEL_PATH",path),self.assertRaises(ml.RiskError) as cm:
                ml.load_model()
            self.assertEqual(cm.exception.status,503)

class RiskAPI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        path=Path(self.tmp.name)/"phase9.db"
        self.db=patch.object(store,"DB_PATH",path);self.db.start()
        self.env=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(path)});self.env.start()
        self.client=TestClient(app,base_url="http://127.0.0.1");self.client.__enter__()
        files={"demo/core.py":"def value():\n    return 1\n","demo/service.py":"from .core import value\n","demo/api.py":"from .service import value\n","demo/isolated.py":"x=1\n"}
        r=self.client.post("/api/repositories/upload",files={"file":("ml-demo.zip",archive(files),"application/zip")})
        self.assertEqual(r.status_code,201,r.text);self.repo=r.json()
        self.rid=self.repo["id"]
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.db.stop();self.tmp.cleanup()
    def predict(self,paths,**kw):
        return self.client.post(f"/api/repositories/{self.rid}/ml-risk/predict",json={"changed_paths":paths,**kw})
    def test_model_endpoint(self):
        r=self.client.get("/api/ml-risk/model")
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["method"],"ml-risk-v1")
        self.assertIn("synthetic",r.json()["evaluation"]["scope"].lower())
    def test_graph_features_and_baseline(self):
        r=self.predict(["demo/core.py"],change_type="interface",expected_scanned_at=self.repo["scanned_at"])
        self.assertEqual(r.status_code,200,r.text);data=r.json();f=data["features"]
        self.assertEqual(f["changed_count"],1)
        self.assertEqual(f["direct_count"],1)
        self.assertEqual(f["reachable_count"],2)
        self.assertEqual(f["max_depth"],2)
        self.assertEqual(f["interface"],1)
        self.assertEqual(f["implementation"],0)
        self.assertEqual(data["prediction"]["class"],int(data["prediction"]["model_output"]>=.5))
        self.assertEqual(data["scanned_at"],self.repo["scanned_at"])
        impact=self.client.post(f"/api/repositories/{self.rid}/impact",json={"changed_paths":["demo/core.py"],"change_type":"interface"}).json()
        self.assertEqual(data["baseline"]["score"],impact["risk"]["score"])
    def test_isolated_and_category(self):
        data=self.predict(["demo/isolated.py"],change_type="documentation").json()
        self.assertEqual(data["features"]["reachable_count"],0)
        self.assertEqual(data["features"]["direct_count"],0)
        self.assertEqual(data["features"]["documentation"],1)
        self.assertEqual(data["features"]["reach_share"],0)
    def test_input_and_stale(self):
        self.assertEqual(self.predict(["unknown.py"]).status_code,400)
        self.assertEqual(self.predict([]).status_code,422)
        self.assertEqual(self.predict(["demo/core.py"],change_type="invented").status_code,422)
        self.assertEqual(self.predict(["demo/core.py"],expected_scanned_at="stale").status_code,409)
        r=self.client.post("/api/repositories/999/ml-risk/predict",json={"changed_paths":["demo/core.py"]})
        self.assertEqual(r.status_code,404)
    def test_read_only_repo(self):
        before=self.client.get(f"/api/repositories/{self.rid}").json()
        self.assertEqual(self.predict(["demo/core.py"]).status_code,200)
        after=self.client.get(f"/api/repositories/{self.rid}").json()
        self.assertEqual(before,after)
    def test_deduplicate_paths(self):
        data=self.predict(["demo/core.py","demo/core.py"]).json()
        self.assertEqual(data["features"]["changed_count"],1)
    def test_missing_model(self):
        with patch.object(ml,"MODEL_PATH",Path(self.tmp.name)/"missing.json"):
            self.assertEqual(self.client.get("/api/ml-risk/model").status_code,503)
            self.assertEqual(self.predict(["demo/core.py"]).status_code,503)

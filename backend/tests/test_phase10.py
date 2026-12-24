import os
import importlib.util
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
from app import store
from app.main import app
from app.services import ml_risk as ml, research as r

def example_rows(group, start, positive=True):
    return [{"group":group,"captured_at":f"2026-01-{start:02d}T00:00:00+00:00",
             "observed_at":f"2026-01-{start+1:02d}T00:00:00+00:00",
             "learned":.3 if i%2 and positive else .1,"heuristic":60 if i%2 else 10,
             "label":i%2 if positive else 0} for i in range(5)]

class Evaluation(unittest.TestCase):
    def test_auc_with_ties(self):
        rows=[{"label":1},{"label":0},{"label":1},{"label":0}]
        m=r.metrics(rows,[1,1,1,0],[.8,.8,.9,.1])
        self.assertAlmostEqual(m["roc_auc"],.875)
        self.assertEqual(m["confusion"],{"tp":2,"fp":1,"tn":1,"fn":0})
    def test_validation_independent_selection(self):
        val=example_rows("a",1)+example_rows("b",4)
        test=example_rows("c",8)+example_rows("d",12)
        first=r.evaluate(val,test)
        changed=[{**x,"label":1-x["label"]} for x in test]
        second=r.evaluate(val,changed)
        self.assertEqual(first["selected_threshold"],second["selected_threshold"])
        self.assertNotEqual(first["test_methods"],second["test_methods"])
    def test_overlap_rejected(self):
        with self.assertRaises(ValueError):r.evaluate(example_rows("x",1),example_rows("x",7))
    def test_chronological_and_group_disjoint(self):
        rows=sum((example_rows(g,t) for g,t in zip("abcd",(1,4,8,12))),[])
        val,test=r.chronological_split(rows)
        self.assertEqual({x["group"] for x in val},{"a","b"})
        self.assertEqual({x["group"] for x in test},{"c","d"})
        self.assertLess(max(x["observed_at"] for x in val),min(x["captured_at"] for x in test))
    def test_overlapping_times(self):
        rows=sum((example_rows(g,1) for g in "abcd"),[])
        self.assertIsNone(r.chronological_split(rows))
    def test_missing_class(self):
        rows=example_rows("a",1,False)+example_rows("b",3,False)+example_rows("c",8)+example_rows("d",12)
        self.assertIsNone(r.chronological_split(rows))
    def test_report(self):
        report=r.load_report()
        self.assertEqual(report["model_fingerprint"],r.fingerprint(ml.load_model()))
        self.assertEqual(report["validation"]["rows"],450)
        self.assertEqual(report["test"]["rows"],450)
        self.assertEqual(report["selected_threshold"],.15)
        self.assertEqual(sum(report["test_methods"]["tuned_model"]["confusion"].values()),450)
        self.assertEqual(report["test_methods"]["tuned_model"]["confusion"]["fn"],5)
        self.assertEqual(report["test_methods"]["fixed_model"]["roc_auc"],report["test_methods"]["tuned_model"]["roc_auc"])
    def test_fingerprint_mismatch(self):
        with patch.object(r,"fingerprint",return_value="wrong"):
            with self.assertRaises(r.ResearchError) as cm:r.load_report()
            self.assertEqual(cm.exception.status,503)

def archive():
    b=BytesIO()
    with ZipFile(b,"w") as z:
        z.writestr("project/core.py","def val():\n    return 1\n")
        z.writestr("project/service.py","from .core import val\n")
    return b.getvalue()

class Registry(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        path=Path(self.tmp.name)/"research.db"
        self.db=patch.object(store,"DB_PATH",path);self.db.start()
        self.env=patch.dict(os.environ,{"REPOMIND_DB_PATH":str(path)});self.env.start()
        self.client=TestClient(app,base_url="http://127.0.0.1");self.client.__enter__()
        self.repo=self.upload("real-project-test.zip")
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.db.stop();self.tmp.cleanup()
    def upload(self,name):
        response=self.client.post("/api/repositories/upload",files={"file":(name,archive(),"application/zip")})
        self.assertEqual(response.status_code,201,response.text)
        return response.json()
    def capture(self,**kwargs):
        payload={"repository_id":self.repo["id"],"changed_paths":["project/core.py"],"expected_scanned_at":self.repo["scanned_at"],
                 "change_type":"interface","group":"TestOrg/Project","event_id":"pr-1","baseline_ref":"baseline-test",
                 "attested":True,**kwargs}
        return self.client.post("/api/research/observations",json=payload)
    def complete(self,record,**kwargs):
        body={"label":1,"observed_at":datetime.now(timezone.utc).isoformat(),"before_evidence":"test-before",
              "after_evidence":"test-after","verification_note":"Unit-test-only artificial evidence",
              "attested":True,**kwargs}
        return self.client.post(f"/api/research/observations/{record['id']}/outcome",json=body)
    def test_capture_label_and_reject_repeat(self):
        response=self.capture();self.assertEqual(response.status_code,201,response.text)
        record=response.json();self.assertIsNone(record["outcome"]);self.assertEqual(record["group"],"testorg/project")
        self.assertEqual(record["capture"]["features"]["reachable_count"],1)
        self.assertEqual(record["capture"]["model_fingerprint"],r.fingerprint(ml.load_model()))
        completed=self.complete(record)
        self.assertEqual(completed.status_code,200,completed.text)
        self.assertEqual(completed.json()["outcome"]["label"],1)
        self.assertEqual(self.complete(record).status_code,409)
    def test_observed_empty_and_pending(self):
        report=self.client.get("/api/research/observed").json()
        self.assertEqual(report["status"],"insufficient_data");self.assertEqual(report["eligible"],0)
        self.assertEqual(self.capture().status_code,201)
        report=self.client.get("/api/research/observed").json()
        self.assertEqual(report["pending"],1);self.assertNotIn("evaluation",report)
    def test_duplicate_and_stale(self):
        self.assertEqual(self.capture().status_code,201)
        self.assertEqual(self.capture(group="testorg/project").status_code,409)
        self.assertEqual(self.capture(event_id="other",expected_scanned_at="stale").status_code,409)
    def test_bad_attestation_or_nonempty(self):
        self.assertEqual(self.capture(attested=False).status_code,422)
        self.assertEqual(self.capture(group="  ").status_code,422)
        self.assertEqual(self.capture(changed_paths=[]).status_code,422)
    def test_refuse_demo(self):
        repo=self.upload("RepoMind-Phase9-ML-Demo.zip")
        response=self.capture(repository_id=repo["id"],expected_scanned_at=repo["scanned_at"])
        self.assertEqual(response.status_code,422,response.text)
    def test_outcome_time_and_evidence(self):
        record=self.capture().json()
        self.assertEqual(self.complete(record,observed_at=record["captured_at"]).status_code,422)
        self.assertEqual(self.complete(record,observed_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()).status_code,422)
        self.assertEqual(self.complete(record,observed_at="2026-01-01").status_code,422)
        self.assertEqual(self.complete(record,after_evidence="test-before").status_code,422)
        self.assertEqual(self.complete(record,label=2).status_code,422)
        self.assertEqual(self.complete(record,label="1").status_code,422)
        self.assertEqual(self.complete(record,attested=False).status_code,422)
    def test_records_retained_after_source_deleted(self):
        entry=self.capture().json()
        self.assertEqual(self.client.delete(f"/api/repositories/{self.repo['id']}").status_code,204)
        self.assertEqual(self.client.get("/api/research/observations").json()[0]["id"],entry["id"])
        self.assertEqual(self.client.delete(f"/api/research/observations/{entry['id']}").status_code,200)
        self.assertEqual(self.client.get("/api/research/observations").json(),[])
    def test_report_endpoint(self):
        self.assertEqual(self.client.get("/api/research/synthetic").status_code,200)
    def test_model_fingerprint_excludes_old_outcome(self):
        record=self.capture().json()
        self.assertEqual(self.complete(record).status_code,200)
        with patch.object(r,"fingerprint",return_value="different"):
            report=self.client.get("/api/research/observed").json()
        self.assertEqual(report["eligible"],0);self.assertEqual(report["outdated_model"],1)

class RAGReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec=importlib.util.spec_from_file_location("phase10_rag_review",Path(__file__).resolve().parents[2]/"scripts/phase10_rag_review.py")
        cls.mod=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
    def setUp(self):
        self.data={"model":"unit-test","mode":"lexical","scanned_at":"test","built_at":"test",
                   "all_expected_retrieved_rate":1,"all_expected_cited_rate":1,
                   "questions":[{"question":"test question","expected_answer_for_manual_review":"code answer","status":"answered",
                                 "source_map":[{"id":"S1","path":"test.py","start_line":1,"end_line":2,"truncated":False}],
                                 "claims":[{"text":"test claim","sources":["S1"]}]}]}
        self.template=self.mod.prepare(self.data,"hash")
    def test_incomplete_review_rejected(self):
        with self.assertRaises(ValueError):self.mod.score(self.data,"hash",self.template)
    def test_manual_rating_not_source_validity(self):
        self.template["reviewer"]="test reviewer"
        q=self.template["questions"][0];q["answer_rating"]="incorrect";q["answer_note"]="unit-test only"
        q["claims"][0]["rating"]="unsupported";q["claims"][0]["note"]="unit-test only"
        result=self.mod.score(self.data,"hash",self.template)
        self.assertEqual(result["complete_correct_rate"],0)
        self.assertEqual(result["supported_claim_rate"],0)
        self.assertEqual(result["expected_file_citation_rate"],1)
    def test_changed_claim_rejected(self):
        self.template["reviewer"]="test reviewer"
        q=self.template["questions"][0];q["answer_rating"]="complete_correct";q["answer_note"]="test"
        q["claims"][0]["rating"]="supported";q["claims"][0]["note"]="test";q["claims"][0]["text"]="changed"
        with self.assertRaises(ValueError):self.mod.score(self.data,"hash",self.template)

if __name__=="__main__":unittest.main()

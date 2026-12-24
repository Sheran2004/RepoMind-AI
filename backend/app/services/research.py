"""Phase 10 research protocol and prospective, user-labelled outcome registry."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from app import store
from app.services import ml_risk as ml

METHOD = "research-v1"
REPORT_PATH = Path(__file__).resolve().parents[1] / "ml_assets" / "phase10_report.json"
THRESHOLDS = tuple(i / 100 for i in range(5, 96, 5))
MIN_ROWS = 10
MIN_GROUPS = 2
MAX_RECORDS = 5000

class ResearchError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message

def fingerprint(model):
    # Hash inference parameters, not serialization whitespace/evaluation metadata.
    keys = ("version", "target", "data_origin", "feature_order", "threshold",
            "means", "scales", "weights", "intercept", "train_min", "train_max")
    return hashlib.sha256(json.dumps({k:model[k] for k in keys}, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()

def probability(features, model):
    return ml.sigmoid(model["intercept"] + sum(
        (features[k]-model["means"][i])/model["scales"][i]*model["weights"][i]
        for i,k in enumerate(ml.FEATURE_KEYS)))

def metrics(rows, classifications, scores=None):
    labels = [r["label"] for r in rows]
    tp = sum(a==1 and b==1 for a,b in zip(labels,classifications))
    tn = sum(a==0 and b==0 for a,b in zip(labels,classifications))
    fp = sum(a==0 and b==1 for a,b in zip(labels,classifications))
    fn = sum(a==1 and b==0 for a,b in zip(labels,classifications))
    precision = tp/(tp+fp) if tp+fp else 0
    recall = tp/(tp+fn) if tp+fn else 0
    specificity = tn/(tn+fp) if tn+fp else 0
    out = {"accuracy":(tp+tn)/len(labels), "precision":precision, "recall":recall,
           "specificity":specificity,"balanced_accuracy":(recall+specificity)/2,
           "f1":2*precision*recall/(precision+recall) if precision+recall else 0,
           "f2":5*precision*recall/(4*precision+recall) if 4*precision+recall else 0,
           "confusion":{"tp":tp,"fp":fp,"tn":tn,"fn":fn}}
    if scores is not None:
        # Average tied ranks; O(n log n).
        ranks = sorted(zip(scores,labels))
        pos = sum(labels); neg = len(labels)-pos; rank_sum = 0.0
        start=0
        while start<len(ranks):
            end=start+1
            while end<len(ranks) and ranks[end][0]==ranks[start][0]: end+=1
            rank_sum += (start+1+end)/2 * sum(a for _,a in ranks[start:end])
            start=end
        out["roc_auc"] = (rank_sum-pos*(pos+1)/2)/(pos*neg) if pos and neg else None
        out["brier"] = sum((p-y)**2 for p,y in zip(scores,labels))/len(labels)
    return {k:round(v,6) if isinstance(v,float) else v for k,v in out.items()}

def classify(rows, key, threshold):
    return [int(r[key]>=threshold) for r in rows]

def sweep(rows, key="learned"):
    return [{"threshold":t,**metrics(rows,classify(rows,key,t))} for t in THRESHOLDS]

def choose_threshold(rows, key="learned"):
    # F2 emphasizes recall; break ties by precision, then higher threshold.
    curve=sweep(rows,key)
    best=max(curve,key=lambda m:(m["f2"],m["precision"],m["threshold"]))
    return best["threshold"], curve

def evaluate(validation, test, comparison_keys=()):
    if not validation or not test or {r["group"] for r in validation}&{r["group"] for r in test}:
        raise ValueError("Validation and test must have nonempty disjoint groups.")
    if any({r["label"] for r in part}!={0,1} for part in (validation,test)):
        raise ValueError("Both splits need both outcome classes.")
    threshold, curve=choose_threshold(validation)
    scores=[r["learned"] for r in test]
    results={
        "fixed_model": {"threshold":.5, **metrics(test,classify(test,"learned",.5),scores)},
        "tuned_model": {"threshold":threshold, **metrics(test,classify(test,"learned",threshold),scores)},
        "heuristic": {"threshold":50, **metrics(test,classify(test,"heuristic",50))},
        "always_negative": {"threshold":None, **metrics(test,[0]*len(test))}
    }
    for key in comparison_keys:
        cutoff, _=choose_threshold(validation,key)
        results[key]={"threshold":cutoff,**metrics(test,classify(test,key,cutoff),[r[key] for r in test])}
    def summary(rows):
        return {"rows":len(rows),"groups":len({r["group"] for r in rows}),
                "positive":sum(r["label"] for r in rows),"negative":len(rows)-sum(r["label"] for r in rows)}
    return {"validation":summary(validation),"test":summary(test),
            "selected_threshold":threshold,"validation_curve":curve,"test_methods":results,
            "selection":"Maximize validation F2 on a fixed 0.05–0.95 grid; ties prefer precision then higher threshold. Test is not used to select thresholds."}

def load_report():
    try:
        report=json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        if report["method"]!=METHOD or report["model_fingerprint"]!=fingerprint(ml.load_model()):
            raise ValueError("model mismatch")
        if report["data_origin"]!="fresh_synthetic_graphs": raise ValueError("bad scope")
        return report
    except (OSError, ValueError, KeyError, TypeError, ml.RiskError):
        raise ResearchError(503,"Research report missing or stale. Run scripts/phase10_benchmark.py with the current Phase 9 model.") from None

def initialize():
    with closing(store.connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS research_records (
            id TEXT PRIMARY KEY, project_key TEXT NOT NULL, event_key TEXT NOT NULL,
            captured_at TEXT NOT NULL, capture_json TEXT NOT NULL,
            outcome_json TEXT, UNIQUE(project_key,event_key)
        )""")

def clean(value, field):
    value=value.strip()
    if not value or any(ord(c)<32 for c in value):
        raise ResearchError(422,f"{field} must be nonempty, single-line text.")
    return value

def timestamp(value, field):
    try:
        dt=datetime.fromisoformat(value.replace("Z","+00:00"))
        if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError()
        return dt.astimezone(timezone.utc)
    except (ValueError,TypeError,AttributeError,OverflowError):
        raise ResearchError(422,f"{field} must be an ISO timestamp with timezone.") from None

def decode(row):
    return {"id":row["id"],"group":row["project_key"],"event_id":row["event_key"],
            "captured_at":row["captured_at"],"capture":json.loads(row["capture_json"]),
            "outcome":json.loads(row["outcome_json"]) if row["outcome_json"] else None}

def records():
    with closing(store.connect()) as db:
        return [decode(r) for r in db.execute("SELECT * FROM research_records ORDER BY captured_at DESC,id DESC")]

def capture(body):
    group=clean(body["group"],"Project key").casefold()
    event=clean(body["event_id"],"Event ID")
    revision=clean(body["baseline_ref"],"Before-change revision")
    model=ml.load_model()
    pred=ml.predict(body["repository_id"],body["changed_paths"],body["change_type"],body["expected_scanned_at"])
    # Demonstration repositories are not observed data. Users must also attest non-demo provenance.
    if pred["repository_name"].lower().startswith("repomind-phase") and "demo" in pred["repository_name"].lower():
        raise ResearchError(422,"Built-in synthetic demos are not real observed change events.")
    if pred["repository_name"].lower().startswith("repomind-ai-sample"):
        raise ResearchError(422,"Sample repository cannot be used as observed evidence.")
    if fingerprint(model)!=fingerprint(ml.load_model()):
        raise ResearchError(409,"Model changed during capture. Retry.")
    saved={"repository_id":pred["repository_id"],"repository_name":pred["repository_name"],
           "scanned_at":pred["scanned_at"],"baseline_ref":revision,"changed_paths":pred["changed_paths"],
           "change_type":pred["change_type"],"features":pred["features"],"model_fingerprint":fingerprint(model),
           "learned":probability(pred["features"],model),"heuristic":pred["baseline"]["score"],
           "out_of_range":pred["prediction"]["out_of_range_features"],"source":"server_snapshot_user_attested"}
    record_id=uuid.uuid4().hex
    now=store.now()
    with closing(store.connect()) as db, db:
        # Serialize count and insert, so the cap is enforced for concurrent requests.
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT COUNT(*) FROM research_records").fetchone()[0]>=MAX_RECORDS:
            raise ResearchError(409,"Registry capacity reached. Export and remove old records.")
        try:
            db.execute("INSERT INTO research_records VALUES(?,?,?,?,?,NULL)",(record_id,group,event,now,store.encode(saved)))
        except sqlite3.IntegrityError:
            raise ResearchError(409,"Project key/event ID already recorded.") from None
        return decode(db.execute("SELECT * FROM research_records WHERE id=?",(record_id,)).fetchone())

def complete(record_id, body):
    before=clean(body["before_evidence"],"Passing baseline evidence")
    after=clean(body["after_evidence"],"After-change evidence")
    note=clean(body["verification_note"],"Outcome verification note")
    if before==after:
        raise ResearchError(422,"Before and after evidence must identify separate observations.")
    observed=timestamp(body["observed_at"],"Observation time")
    if observed>datetime.now(timezone.utc):
        raise ResearchError(422,"Observation time cannot be in the future.")
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM research_records WHERE id=?",(record_id,)).fetchone()
        if row is None: raise ResearchError(404,"Research record not found.")
        if row["outcome_json"]: raise ResearchError(409,"Outcome already recorded; immutable. Export and delete to remove.")
        if observed<=timestamp(row["captured_at"],"Capture time"):
            raise ResearchError(422,"Outcome must occur after prospective capture.")
        outcome={"label":body["label"],"observed_at":observed.isoformat(),"recorded_at":store.now(),
                 "before_evidence":before,"after_evidence":after,"verification_note":note,
                 "provenance":"user_attested_not_independently_verified"}
        db.execute("UPDATE research_records SET outcome_json=? WHERE id=?",(store.encode(outcome),record_id))
        return decode(db.execute("SELECT * FROM research_records WHERE id=?",(record_id,)).fetchone())

def delete(record_id):
    with closing(store.connect()) as db, db:
        if not db.execute("DELETE FROM research_records WHERE id=?",(record_id,)).rowcount:
            raise ResearchError(404,"Research record not found.")

def chronological_split(rows):
    """Latest validation outcome must precede earliest test capture; group-disjoint.
    Pick cut nearest 50/50 by row count using dates/counts only, not outcomes.
    If the resulting split lacks both classes, do not try alternate cuts.
    """
    groups={}
    for row in rows: groups.setdefault(row["group"],[]).append(row)
    ordered=sorted(groups,key=lambda g:(min(r["captured_at"] for r in groups[g]),g))
    candidates=[]
    for cut in range(MIN_GROUPS,len(ordered)-MIN_GROUPS+1):
        val=[r for g in ordered[:cut] for r in groups[g]]
        test=[r for g in ordered[cut:] for r in groups[g]]
        if len(val)<MIN_ROWS or len(test)<MIN_ROWS: continue
        if max(r["observed_at"] for r in val)>=min(r["captured_at"] for r in test): continue
        candidates.append((abs(len(val)-len(test)),cut,val,test))
    if not candidates: return None
    _,_,val,test=min(candidates,key=lambda x:(x[0],x[1]))
    if any({r["label"] for r in part}!={0,1} for part in (val,test)): return None
    return val,test

def observed_report():
    entries=records()
    active=fingerprint(ml.load_model())
    rows=[]; outdated=0
    for record in entries:
        if record["outcome"] is None: continue
        cap=record["capture"]; outcome=record["outcome"]
        if cap["model_fingerprint"]!=active:
            outdated+=1; continue
        rows.append({"group":record["group"],"record_id":record["id"],"label":outcome["label"],
                     "captured_at":record["captured_at"],"observed_at":outcome["observed_at"],
                     "learned":cap["learned"],"heuristic":cap["heuristic"]})
    result={"method":METHOD,"data_origin":"prospective_user_attested_outcomes",
            "model_fingerprint":active,"registered":len(entries),"pending":sum(r["outcome"] is None for r in entries),
            "eligible":len(rows),"outdated_model":outdated,"positive":sum(r["label"] for r in rows),
            "groups":len({r["group"] for r in rows}),"minimum_rows_per_split":MIN_ROWS,"minimum_groups_per_split":MIN_GROUPS,
            "scope":"User-attested before/after evidence. Not independently verified; selection and coverage bias remain. No real model training.",
            "split_policy":"Group-disjoint and forward in time: last validation outcome strictly precedes the first test capture. Closest balanced row cut chosen without labels; both classes required in each split."}
    split=chronological_split(rows)
    if split is None:
        return {**result,"status":"insufficient_data","reason":"Need at least 10 completed events and 2 distinct projects in each split, both classes in each, with all validation outcomes before any test capture. Unknown/inconclusive outcomes must stay pending."}
    val,test=split
    return {**result,"status":"exploratory","evaluation":evaluate(val,test),
            "validation_groups":sorted({r["group"] for r in val}),"test_groups":sorted({r["group"] for r in test}),
            "validation_record_ids":[r["record_id"] for r in val],"test_record_ids":[r["record_id"] for r in test],
            "warning":"Exploratory registry results evolve as events are added; freeze and preregister a final test cohort before claiming confirmatory results."}

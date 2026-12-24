"""Frozen phase 9 model and a shallow CART comparison on fresh synthetic graphs."""
import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.services import ml_risk as ml, research as research
from app.services.impact import simulate, CHANGE_WEIGHTS
from phase9_train import mock_graph, simulated_label, make_rows, split_rows, SCENARIOS

VALIDATION_SEED=100013
TEST_SEED=100039
NEW_GRAPHS=30
TREE_DEPTH=3
TREE_MIN_LEAF=20

def fresh_rows(seed,prefix):
    rng=random.Random(seed)
    for group in range(NEW_GRAPHS):
        graph,hidden=mock_graph(rng)
        ids=[n["id"] for n in graph["nodes"]]
        paths={n["id"]:n["path"] for n in graph["nodes"]}
        for scenario in range(SCENARIOS):
            selected=rng.sample(ids,rng.choices([1,2,3],[.68,.24,.08])[0])
            category=rng.choice(list(CHANGE_WEIGHTS))
            impact=simulate(graph,[paths[i] for i in selected],category)
            y,_=simulated_label(graph,selected,category,hidden,rng)
            yield {"group":f"{prefix}-{group:03d}","scenario":scenario,
                   **ml.extract_features(impact),"label":y,"heuristic":impact["risk"]["score"]}

def gini(positive,n):
    p=positive/n
    return 2*p*(1-p)

def fit_tree(rows, depth=0):
    n=len(rows); positive=sum(r["label"] for r in rows)
    leaf={"leaf":(positive+1)/(n+2),"rows":n}
    if depth>=TREE_DEPTH or n<2*TREE_MIN_LEAF or positive in (0,n): return leaf
    best=None
    initial=gini(positive,n)
    for k in ml.FEATURE_KEYS:
        ordered=sorted(rows,key=lambda r:r[k])
        left_pos=0
        for i in range(1,n):
            left_pos+=ordered[i-1]["label"]
            if i<TREE_MIN_LEAF or n-i<TREE_MIN_LEAF or ordered[i-1][k]==ordered[i][k]: continue
            cut=(ordered[i-1][k]+ordered[i][k])/2
            loss=(i*gini(left_pos,i)+(n-i)*gini(positive-left_pos,n-i))/n
            gain=initial-loss
            if gain>0 and (best is None or gain>best[0]+1e-12):
                best=(gain,k,cut)
    if best is None:return leaf
    _,key,cut=best
    return {"feature":key,"cut":cut,"left":fit_tree([r for r in rows if r[key]<=cut],depth+1),
            "right":fit_tree([r for r in rows if r[key]>cut],depth+1)}

def tree_score(row,tree):
    while "leaf" not in tree:
        tree=tree["left"] if row[tree["feature"]]<=tree["cut"] else tree["right"]
    return tree["leaf"]

def build():
    model=ml.load_model()
    train,_=split_rows(make_rows())
    tree=fit_tree(train)
    validation=list(fresh_rows(VALIDATION_SEED,"val"))
    test=list(fresh_rows(TEST_SEED,"test"))
    for part in (validation,test):
        for r in part:
            r["learned"]=research.probability(r,model)
            r["tree"]=tree_score(r,tree)
            r["outside_training_range"]=any(not lo<=r[k]<=hi for k,lo,hi in zip(ml.FEATURE_KEYS,model["train_min"],model["train_max"]))
    report={"method":research.METHOD,"data_origin":"fresh_synthetic_graphs",
            "model_fingerprint":research.fingerprint(model),
            "scope":"Fresh graph groups from the same toy simulator. No real defects, CI outcomes or generalization claim.",
            "protocol":{"validation_seed":VALIDATION_SEED,"test_seed":TEST_SEED,"graphs_per_split":NEW_GRAPHS,
                        "scenarios_per_graph":SCENARIOS,"phase9_model_frozen":True,
                        "tree_training_rows":len(train),"tree_training_groups":len({r["group"] for r in train}),
                        "tree_max_depth":TREE_DEPTH,"tree_min_leaf":TREE_MIN_LEAF,"tree_leaf_smoothing":"Laplace (positive+1)/(n+2)",
                        "tree_training_source":"Original Phase 9 synthetic training groups, excluding original holdout."},
            "outside_training_range":{"validation":sum(r["outside_training_range"] for r in validation),
                                      "test":sum(r["outside_training_range"] for r in test)},
            **research.evaluate(validation,test,("tree",)),
            "tree":tree}
    return report,validation,test

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-root",type=Path,default=ROOT)
    args=ap.parse_args()
    report,val,test=build()
    for dest in (args.output_root/"backend/app/ml_assets/phase10_report.json",args.output_root/"benchmarks/phase10_threshold_evaluation.json"):
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(report,indent=2),encoding="utf-8")
    path=args.output_root/"datasets/phase10_fresh_synthetic.csv";path.parent.mkdir(parents=True,exist_ok=True)
    rows=[{**r,"split":split} for split,part in (("validation",val),("test",test)) for r in part]
    with path.open("w",encoding="utf-8",newline="") as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print(json.dumps({k:v for k,v in report.items() if k not in ("tree","validation_curve")},indent=2))
if __name__=="__main__":main()

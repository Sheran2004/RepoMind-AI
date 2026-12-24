"""Reproducible synthetic-graph experiment; requires Python standard library and existing RepoMind.
No imported repository code is executed; generated labels are NOT real bugs.
"""
import argparse
import csv
import json
import math
import random
import sys
from collections import defaultdict,deque
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.services.architecture import analyze_graph
from app.services.impact import simulate, CHANGE_WEIGHTS
from app.services.ml_risk import FEATURE_KEYS, METHOD, TARGET, extract_features, sigmoid

SEED=29017
GROUPS=80
SCENARIOS=15
EPOCHS=450
LEARNING_RATE=0.14
L2=0.035

def mock_graph(rng):
    n=rng.randint(4,32)
    nodes=[{"id":str(i),"path":f"pkg/module_{i}.py","label":f"module_{i}.py","language":"Python",
            "file_id":i,"line_count":rng.randint(5,200),"findings":0} for i in range(n)]
    pairs=set()
    density=rng.uniform(.025,.16)
    for a in range(n):
        for b in range(n):
            if a!=b and rng.random()<density:
                pairs.add((a,b))
    edges=[{"source":str(a),"target":str(b),"reference_count":1,"evidence":[]} for a,b in sorted(pairs)]
    graph=analyze_graph(nodes,edges)
    # Hidden random interface sensitivity, not a feature. Different graph groups
    # have different hidden distributions; all remain synthetic.
    fragility=rng.uniform(.25,.85)
    sensitivity={(str(a),str(b)):rng.uniform(.1,1.0)*fragility for a,b in sorted(pairs)}
    return graph,sensitivity

def simulated_label(graph,seed_ids,category,sensitivity,rng):
    # A toy incompatibility process. An edge can independently transmit breakage.
    # The label is an outcome of that process, NOT the heuristic threshold.
    strength={"documentation":0.0,"implementation":.35,"interface":.75,"deletion":1.0}[category]
    reverse=defaultdict(list)
    for e in graph["edges"]:reverse[e["target"]].append(e["source"])
    seeds=set(seed_ids)
    broken=set(seeds)
    queue=deque(sorted(seeds))
    while queue:
        changed=queue.popleft()
        for dependent in sorted(reverse[changed]):
            if dependent in broken:continue
            if rng.random()<strength*sensitivity[(dependent,changed)]:
                broken.add(dependent);queue.append(dependent)
    return int(bool(broken-seeds)),len(broken-seeds)

def make_rows():
    rng=random.Random(SEED)
    rows=[]
    for g in range(GROUPS):
        graph,hidden=mock_graph(rng)
        node_ids=[n["id"] for n in graph["nodes"]]
        by_id={n["id"]:n["path"] for n in graph["nodes"]}
        for scenario in range(SCENARIOS):
            count=rng.choices([1,2,3],[.68,.24,.08])[0]
            seeds=rng.sample(node_ids,min(count,len(node_ids)))
            category=rng.choice(list(CHANGE_WEIGHTS))
            impact=simulate(graph,[by_id[k] for k in seeds],category)
            y,broken=simulated_label(graph,seeds,category,hidden,rng)
            rows.append({"group":f"synthetic-{g:03d}","scenario":scenario,
                         **extract_features(impact),"label":y,"simulated_broken_dependents":broken,
                         "heuristic_score":impact["risk"]["score"]})
    return rows

def split_rows(rows):
    groups=sorted({r["group"] for r in rows})
    random.Random(SEED+1).shuffle(groups)
    train_groups=set(groups[:int(len(groups)*.8)])
    return [r for r in rows if r["group"] in train_groups],[r for r in rows if r["group"] not in train_groups]

def fit(train):
    x=[[float(row[k]) for k in FEATURE_KEYS] for row in train]
    y=[r["label"] for r in train]
    n=len(x);p=len(FEATURE_KEYS)
    means=[sum(row[j] for row in x)/n for j in range(p)]
    scales=[math.sqrt(sum((row[j]-means[j])**2 for row in x)/n) or 1.0 for j in range(p)]
    z=[[(v-means[j])/scales[j] for j,v in enumerate(row)] for row in x]
    weights=[0.0]*p;intercept=0.0
    for _ in range(EPOCHS):
        grad=[0.0]*p;bias_grad=0.0
        for row,label in zip(z,y):
            diff=sigmoid(intercept+sum(a*b for a,b in zip(row,weights)))-label
            bias_grad+=diff
            for j,v in enumerate(row):grad[j]+=diff*v
        intercept-=LEARNING_RATE*bias_grad/n
        for j in range(p):weights[j]-=LEARNING_RATE*(grad[j]/n+L2*weights[j])
    return {"means":means,"scales":scales,"weights":weights,"intercept":intercept,
            "train_min":[min(row[j] for row in x) for j in range(p)],
            "train_max":[max(row[j] for row in x) for j in range(p)]}

def probability(row,params):
    return sigmoid(params["intercept"]+sum((row[k]-params["means"][j])/params["scales"][j]*params["weights"][j] for j,k in enumerate(FEATURE_KEYS)))

def metrics(y,classified,probs=None):
    tp=sum(a==1 and b==1 for a,b in zip(y,classified))
    tn=sum(a==0 and b==0 for a,b in zip(y,classified))
    fp=sum(a==0 and b==1 for a,b in zip(y,classified))
    fn=sum(a==1 and b==0 for a,b in zip(y,classified))
    prec=tp/(tp+fp) if tp+fp else 0.0
    rec=tp/(tp+fn) if tp+fn else 0.0
    report={"accuracy":round((tp+tn)/len(y),6),"precision":round(prec,6),"recall":round(rec,6),
            "f1":round(2*prec*rec/(prec+rec),6) if prec+rec else 0,
            "confusion":{"tp":tp,"fp":fp,"tn":tn,"fn":fn}}
    if probs is not None:
        pos=[p for a,p in zip(y,probs) if a==1]
        neg=[p for a,p in zip(y,probs) if a==0]
        report["roc_auc"]=round(sum((a>b)+.5*(a==b) for a in pos for b in neg)/(len(pos)*len(neg)),6) if pos and neg else None
        report["brier"]=round(sum((a-p)**2 for a,p in zip(y,probs))/len(y),6)
    return report

def train():
    rows=make_rows()
    train_rows,test_rows=split_rows(rows)
    params=fit(train_rows)
    y=[r["label"] for r in test_rows]
    p=[probability(r,params) for r in test_rows]
    majority=int(sum(r["label"] for r in train_rows)*2>=len(train_rows))
    model={"version":METHOD,"target":TARGET,"data_origin":"synthetic_graph_simulation",
           "feature_order":list(FEATURE_KEYS),"threshold":.5,**params,
           "training":{"seed":SEED,"graphs":GROUPS,"scenarios":len(rows),"train_rows":len(train_rows),
                       "test_rows":len(test_rows),"train_groups":len({r["group"] for r in train_rows}),"test_groups":len({r["group"] for r in test_rows}),
                       "train_positive":sum(r["label"] for r in train_rows),"test_positive":sum(y),
                       "epochs":EPOCHS,"learning_rate":LEARNING_RATE,"l2":L2,
                       "split":"80/20 by synthetic graph; standardization fit on training set only"},
           "evaluation":{"model":metrics(y,[int(v>=.5) for v in p],p),
                         "majority":metrics(y,[majority]*len(y)),
                         "heuristic_50":metrics(y,[int(r["heuristic_score"]>=50) for r in test_rows]),
                         "scope":"Synthetic held-out graphs only. Not real defect or failure accuracy."}}
    train_groups={r["group"] for r in train_rows}
    data=[{**row,"split":"train" if row["group"] in train_groups else "test"} for row in rows]
    return model,data

def write_outputs(root):
    model,rows=train()
    asset=root/"backend/app/ml_assets/phase9_model.json"
    dataset=root/"datasets/phase9_synthetic_graphs.csv"
    report=root/"benchmarks/phase9_synthetic_evaluation.json"
    for p in (asset,dataset,report):p.parent.mkdir(parents=True,exist_ok=True)
    asset.write_text(json.dumps(model,indent=2),encoding="utf-8")
    report.write_text(json.dumps({"target":TARGET,"data_origin":model["data_origin"],"training":model["training"],
                                "evaluation":model["evaluation"],"feature_order":model["feature_order"]},indent=2),encoding="utf-8")
    with dataset.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)
    return model

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-root",type=Path,default=ROOT)
    args=ap.parse_args()
    m=write_outputs(args.output_root)
    print(json.dumps({"training":m["training"],"evaluation":m["evaluation"]},indent=2))

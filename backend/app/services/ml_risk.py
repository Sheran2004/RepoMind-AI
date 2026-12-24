"""Read-only supervised logistic model over static change-impact features.
The bundled model is trained on simulated outcomes, not observed defects.
"""
from pathlib import Path
import json
import math
from app.services.impact import analyze_repository_change, CHANGE_WEIGHTS

MODEL_PATH=Path(__file__).resolve().parents[1]/"ml_assets"/"phase9_model.json"
METHOD="ml-risk-v1"
TARGET="at_least_one_simulated_dependent_break"
FEATURES=(
    ("changed_count","Changed files"),
    ("direct_count","Direct dependents"),
    ("reachable_count","Reachable dependents"),
    ("reach_share","Reachable share"),
    ("max_depth","Farthest import hop"),
    ("has_cycle","Changed/reachable cycle"),
    ("implementation","Implementation change"),
    ("interface","Interface change"),
    ("deletion","Removal / rename"),
    ("documentation","Documentation change"),
)
FEATURE_KEYS=tuple(k for k,_ in FEATURES)

class RiskError(Exception):
    def __init__(self,status,message):
        super().__init__(message);self.status=status;self.message=message

def extract_features(impact):
    m=impact["metrics"]
    category=impact["change_type"]
    return {"changed_count":m["changed_count"],"direct_count":m["full_direct_count"],
            "reachable_count":m["full_reachable_count"],"reach_share":m["reach_share"],
            "max_depth":m["max_reached_depth"],"has_cycle":int(bool(impact["risk"]["cyclic_groups"])),
            **{name:int(category==name) for name in CHANGE_WEIGHTS}}

def sigmoid(x):
    if x>=0:return 1.0/(1.0+math.exp(-min(x,700)))
    z=math.exp(max(x,-700));return z/(1.0+z)

def number(v):
    return type(v) in (float,int) and math.isfinite(v)

def load_model():
    try:
        with MODEL_PATH.open("r",encoding="utf-8") as f:model=json.load(f)
        if model["version"]!=METHOD or model["target"]!=TARGET or model["data_origin"]!="synthetic_graph_simulation":
            raise ValueError("model metadata")
        if model["feature_order"]!=list(FEATURE_KEYS) or model["threshold"]!=0.5:
            raise ValueError("feature order")
        n=len(FEATURE_KEYS)
        for name in ("means","scales","weights","train_min","train_max"):
            values=model[name]
            if not isinstance(values,list) or len(values)!=n or not all(number(v) for v in values):
                raise ValueError("model parameters")
        if not all(v>0 for v in model["scales"]) or not number(model["intercept"]):
            raise ValueError("invalid scales")
        if any(lo>hi for lo,hi in zip(model["train_min"],model["train_max"])):
            raise ValueError("invalid ranges")
        if not isinstance(model["evaluation"],dict) or not isinstance(model["training"],dict):
            raise ValueError("model metadata")
        return model
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        raise RiskError(503,"The bundled Phase 9 model is missing or invalid. Run the Phase 9 training script.") from None

def score_model(features,model):
    contributions=[]
    for i,(key,label) in enumerate(FEATURES):
        raw=features[key]
        scaled=(raw-model["means"][i])/model["scales"][i]
        term=scaled*model["weights"][i]
        contributions.append({"key":key,"label":label,"value":raw,"standardized":round(scaled,6),
             "weight":round(model["weights"][i],6),"contribution":round(term,6),
             "train_min":model["train_min"][i],"train_max":model["train_max"][i],
             "out_of_range":not model["train_min"][i]<=raw<=model["train_max"][i]})
    logit=model["intercept"]+sum((features[k]-model["means"][i])/model["scales"][i]*model["weights"][i] for i,k in enumerate(FEATURE_KEYS))
    score=sigmoid(logit)
    return {"score":round(score*100,2),"model_output":round(score,8),"class":int(score>=model["threshold"]),
            "label":"Higher simulated review priority" if score>=model["threshold"] else "Lower simulated review priority",
            "threshold_score":50,"logit":round(logit,6),"intercept":round(model["intercept"],6),
            "contributions":sorted(contributions,key=lambda x:(-abs(x["contribution"]),x["key"])),
            "out_of_range_features":[v["key"] for v in contributions if v["out_of_range"]]}

def model_info(model=None):
    model=model if model is not None else load_model()
    return {"method":METHOD,"algorithm":"L2-regularized logistic regression","target":TARGET,
            "data_origin":model["data_origin"],"features":[{"key":k,"label":l} for k,l in FEATURES],
            "training":model["training"],"evaluation":model["evaluation"],
            "threshold":model["threshold"],
            "limitations":[
                "The target is whether at least one non-selected dependent breaks in a synthetic propagation experiment, not actual software defects.",
                "The model score is learned from a toy simulation, not a calibrated real-world failure probability or validated change-risk estimate.",
                "Holdout graphs are independent of training graphs but are generated by the same simulation assumptions.",
                "Features cover resolved static local imports only; runtime, dynamic, unresolved dependencies and actual code diffs are not modeled.",
                "Change type is a user-selected assumption. No code is edited or executed.",
                "Feature contributions are additive in standardized logistic log-odds relative to the training mean; they are not causal or SHAP values.",
            ]}

def predict(repo_id,changed_paths,change_type,expected_scanned_at=None):
    model=load_model()
    try:impact=analyze_repository_change(repo_id,changed_paths,change_type,None,expected_scanned_at)
    except ValueError as exc:raise RiskError(400,str(exc)) from None
    if impact is None:raise RiskError(404,"Repository not found.")
    if not impact["indexed"]:raise RiskError(409,"Index the repository first.")
    if impact.get("stale"):raise RiskError(409,"Repository snapshot changed. Reload the file list.")
    features=extract_features(impact)
    prediction=score_model(features,model)
    return {"repository_id":repo_id,"repository_name":impact["repository_name"],"scanned_at":impact["scanned_at"],
            "method":METHOD,"data_origin":"synthetic_graph_simulation","change_type":change_type,
            "changed_paths":[n["path"] for n in impact["changed"]],
            "features":features,"prediction":prediction,
            "impact_summary":impact["metrics"],
            "baseline":{"score":impact["risk"]["score"],"level":impact["risk"]["level"],"method":impact["risk"]["method"]},
            "index_warnings":impact["index_warnings"],"skipped":impact["skipped"],
            "limitations":model_info(model)["limitations"]}

"""Prepare and aggregate human RAG answer review; no model or automatic correctness claims.
The input is a Phase 8 generation benchmark JSON with the Phase 10 source_map extension.
"""
import argparse
import hashlib
import json
from pathlib import Path

def load_benchmark(path):
    raw=path.read_bytes()
    data=json.loads(raw)
    if not data.get("model") or not data.get("questions"):
        raise ValueError("Use a generation benchmark, not evidence-only.")
    for row in data["questions"]:
        if "source_map" not in row:raise ValueError("Regenerate the benchmark with the Phase 10 script (source_map required).")
    return data,hashlib.sha256(raw).hexdigest()

def prepare(data,hash_value):
    return {"benchmark_sha256":hash_value,"reviewer":"","instructions":"Inspect cited path/line ranges in the identical indexed snapshot. Rate each entire claim supported, unsupported, or uncertain; rate question complete_correct, partial_correct, incorrect, or unanswered. Provide short notes. Do not promote valid source IDs to factual evidence without manual inspection.",
            "mode":data["mode"],"model":data["model"],"scanned_at":data["scanned_at"],"built_at":data["built_at"],
            "questions":[{"question":q["question"],"expected":q["expected_answer_for_manual_review"],"status":q["status"],
                          "source_map":q["source_map"],
                          "answer_rating":None,"answer_note":"",
                          "claims":[{**c,"rating":None,"note":""} for c in q["claims"]]} for q in data["questions"]]}

def score(data,hash_value,review):
    if review["benchmark_sha256"]!=hash_value:raise ValueError("Review does not match this benchmark.")
    if not isinstance(review.get("reviewer"),str) or not review["reviewer"].strip():raise ValueError("Reviewer is required.")
    template=prepare(data,hash_value)
    if len(review["questions"])!=len(template["questions"]):raise ValueError("Question list changed.")
    counts={k:0 for k in ("complete_correct","partial_correct","incorrect","unanswered")}
    claims={k:0 for k in ("supported","unsupported","uncertain")}
    for original,actual in zip(template["questions"],review["questions"]):
        if any(original[k]!=actual[k] for k in ("question","expected","status","source_map")):raise ValueError("Original question/source mapping changed.")
        if len(original["claims"])!=len(actual["claims"]):raise ValueError("Claim list changed.")
        rating=actual["answer_rating"]
        if rating not in counts or not isinstance(actual.get("answer_note"),str) or not actual["answer_note"].strip():raise ValueError("All answer ratings and notes required.")
        if not original["claims"] and rating!="unanswered":raise ValueError("No-claim response must be unanswered.")
        if original["claims"] and rating=="unanswered":raise ValueError("Nonempty claims must receive a content rating.")
        counts[rating]+=1
        for a,b in zip(original["claims"],actual["claims"]):
            if a["text"]!=b["text"] or a["sources"]!=b["sources"]:raise ValueError("Original claim changed.")
            if b["rating"] not in claims or not isinstance(b.get("note"),str) or not b["note"].strip():raise ValueError("All claim ratings and notes required.")
            if rating=="complete_correct" and b["rating"]!="supported":raise ValueError("Complete-correct answers cannot contain unsupported/uncertain claims.")
            claims[b["rating"]]+=1
    total=sum(counts.values());num_claims=sum(claims.values())
    return {"scope":"Manual review of this specific benchmark run only; no general answer accuracy claim.",
            "benchmark_sha256":hash_value,"reviewer":review["reviewer"],"mode":data["mode"],"model":data["model"],
            "questions":total,"answer_ratings":counts,"complete_correct_rate":counts["complete_correct"]/total,
            "claims":num_claims,"claim_ratings":claims,"supported_claim_rate":claims["supported"]/num_claims if num_claims else None,
            "expected_file_retrieval_rate":data["all_expected_retrieved_rate"],
            "expected_file_citation_rate":data["all_expected_cited_rate"]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["prepare","score"])
    p.add_argument("--benchmark",required=True,type=Path)
    p.add_argument("--review",type=Path)
    p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    try:
        data,h=load_benchmark(args.benchmark)
        if args.action=="prepare":result=prepare(data,h)
        else:
            if args.review is None:p.error("--review required for score")
            result=score(data,h,json.loads(args.review.read_text(encoding="utf-8-sig")))
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
        print(json.dumps(result,indent=2,ensure_ascii=False))
    except (ValueError,KeyError,TypeError,OSError) as e:p.error(str(e))
if __name__=="__main__":main()

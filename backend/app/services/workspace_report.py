"""Cross-module report for a single consistent indexed snapshot; read-only."""
from contextlib import closing
from app import store
from app.services import architecture, technical_debt, security, code_search
from app.services.ml_risk import METHOD as ML_METHOD
from app.services.research import METHOD as RESEARCH_METHOD

def report(repo_id):
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        header=db.execute(store.BASE+" WHERE r.id=?",(repo_id,)).fetchone()
        if header is None:return None
        repo=store.serialize(header)
        if not repo["indexed"]:return {"indexed":False}
        rows=db.execute("SELECT id,path,language,line_count,size_bytes,symbols,imports,content FROM source_files WHERE repository_id=? ORDER BY path",(repo_id,)).fetchall()
        finding_counts={r["path"]:r["n"] for r in db.execute("SELECT path,COUNT(*) AS n FROM findings WHERE repository_id=? GROUP BY path",(repo_id,))}
        search=code_search.state(db,repo_id,header)
    # Pure computations use only the copied snapshot, never re-read source rows.
    graph=architecture.build_file_graph(rows,finding_counts)
    debt=technical_debt.analyze_rows(rows,graph,"balanced")
    sec=security.analyze_rows(rows)
    nodes={n["id"]:n for n in graph["nodes"]}
    return {"method":"workspace-report-v1","indexed":True,"generated_at":store.now(),
            "repository":{"id":repo_id,"name":repo["name"],"scanned_at":repo["scanned_at"],
                          "source_type":repo["source_type"],"source_files":repo["file_count"],
                          "indexed_files":len(rows),"source_lines":repo["line_count"],
                          "language_counts":repo["language_counts"],"frameworks":repo.get("frameworks",[]),
                          "index_findings":repo["finding_count"],"skipped":repo.get("skipped",{}),
                          "warnings":repo.get("warnings",[]),"finding_limit_reached":repo.get("finding_limit_reached",False)},
            "architecture":{"metrics":graph["metrics"],"top_coupled_files":[
                {"path":nodes[n]["path"],"fan_in":nodes[n]["fan_in"],"fan_out":nodes[n]["fan_out"],"coupling":nodes[n]["coupling"]}
                for n in graph["hotspots"][:5]]},
            "technical_debt":{"method":debt["method_version"],"profile":debt["profile"],"metrics":debt["metrics"],
                              "severity_counts":debt["severity_counts"],"warnings":debt["warnings"],"warning_count":debt["warning_count"]},
            "security":{"method":sec["method_version"],"advisory_status":sec["advisory_status"],
                        "metrics":sec["metrics"],"severity_counts":sec["severity_counts"],
                        "warnings":sec["warnings"],"warning_count":sec["warning_count"]},
            "retrieval":{k:search[k] for k in ("ready","semantic_ready","built_at","chunk_count","files_covered","indexed_files","embedding_model","method") if k in search},
            "experiments":{"ml_method":ML_METHOD,"research_method":RESEARCH_METHOD,
                           "score_origin":"synthetic_graph_simulation","scenario_required":True},
            "limitations":[
                "Single indexed snapshot, not the current unindexed upstream source. Counts do not establish correctness or security.",
                "Graph covers resolved local static imports only; runtime and unresolved edges are omitted.",
                "Debt and security outputs are separate review signals. Do not sum them into a health or risk score; they may overlap.",
                "Security advisory/CVE and transitive dependency checks are not performed; secret values are not included in this report.",
                "Search readiness describes the captured index state, not current Ollama connectivity or answer correctness.",
                "Impact and ML scores need an explicit planned change; the ML model is trained on synthetic outcomes only.",
                "Export includes repository names, file paths and metadata. Keep it private when the underlying project is private."
            ]}

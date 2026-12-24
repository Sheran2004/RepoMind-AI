"""Deterministic, read-only change impact simulation over resolved file imports."""
from collections import deque, defaultdict
from pathlib import PurePosixPath
import re

from app.services.architecture import get_architecture

CHANGE_WEIGHTS = {
    "implementation": (7, "Implementation / behavior change"),
    "interface": (12, "Public interface / signature change"),
    "deletion": (15, "Removal / rename"),
    "documentation": (0, "Documentation-only change"),
}


def is_test(path):
    p = PurePosixPath(path.lower())
    if p.suffix.lower() not in {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".go", ".rs", ".php", ".cs"}:
        return False
    if any(part in {"test", "tests", "__tests__", "spec", "specs"} for part in p.parts[:-1]):
        return True
    name = p.name
    return bool(re.search(r"(^test_|_test\.(?:py|go|rs)$|\.(?:test|spec)\.(?:js|jsx|ts|tsx|mjs|cjs)$|(?:test|tests)\.(?:java|cs|php)$)", name))


def normalized_stem(path):
    stem = PurePosixPath(path.lower()).stem
    stem = re.sub(r"^(test_|spec_)", "", stem)
    stem = re.sub(r"[._-](?:test|tests|spec|specs)$", "", stem)
    if is_test(path) and PurePosixPath(path).suffix.lower() in {".java", ".cs", ".php"}:
        stem = re.sub(r"(?:tests?|specs?)$", "", stem)
    return re.sub(r"[^a-z0-9]", "", stem)


def risk_score(nodes_by_id, seed_ids, distances, change_type):
    affected = [node_id for node_id, depth in distances.items() if depth > 0]
    count = len(affected)
    direct = sum(distances[node_id] == 1 for node_id in affected)
    max_depth = max((distances[node_id] for node_id in affected), default=0)
    total_candidates = len(nodes_by_id) - len(seed_ids)
    fraction = count / total_candidates if total_candidates else 0
    groups = sorted({nodes_by_id[node_id]["cycle_group"] for node_id in distances if nodes_by_id[node_id]["cycle_group"] is not None})
    change_points, change_label = CHANGE_WEIGHTS[change_type]
    factors = [
        {"name":"Reachable share","points":round(40*fraction,2),"maximum":40,"detail":f"{count} of {total_candidates} non-selected indexed nodes are reachable"},
        {"name":"Direct dependents","points":min(20,5*direct),"maximum":20,"detail":f"{direct} direct dependents, 5 points each up to 20"},
        {"name":"Propagation depth","points":min(10,2*max_depth),"maximum":10,"detail":f"Farthest shortest path is {max_depth} import hops, 2 points per hop up to 10"},
        {"name":"Circular coupling","points":15 if groups else 0,"maximum":15,"detail":f"{len(groups)} cyclic group(s) contain a changed or reachable file"},
        {"name":"Change category","points":change_points,"maximum":15,"detail":change_label+" (user-selected assumption)"},
    ]
    score = round(sum(f["points"] for f in factors), 1)
    level = "Low" if score < 25 else "Moderate" if score < 50 else "High" if score < 75 else "Very high"
    return {"score":score,"level":level,"factors":factors,"cyclic_groups":groups,"method":"fixed heuristic v1; not a probability, learned model, or verified failure prediction"}


def recommend_tests(nodes_by_id, distances, seeds, limit=100):
    targets = defaultdict(list)
    for node_id in distances:
        path = nodes_by_id[node_id]["path"]
        if not is_test(path):
            stem = normalized_stem(path)
            if len(stem) >= 2:
                targets[stem].append(path)
    recommendations = []
    for node_id, node in nodes_by_id.items():
        path = node["path"]
        if not is_test(path):
            continue
        depth = distances.get(node_id)
        matches = targets.get(normalized_stem(path), [])
        if node_id in seeds:
            kind = "changed_test"
            reason = "Selected as a changed file and recognized as a likely test by path/name."
        elif depth is not None:
            kind = "graph_reachable"
            reason = f"Reachable through {depth} reverse import hop(s); inspect/run this likely test."
        elif matches:
            kind = "name_match"
            reason = "Conventional test filename matches a changed or reachable source file; coverage is unverified."
        else:
            continue
        recommendations.append({"path":path,"node_id":node_id,"kind":kind,"depth":depth,"reason":reason,"matched_paths":matches[:20],"matched_count":len(matches)})
    rank = {"changed_test":0,"graph_reachable":1,"name_match":2}
    recommendations.sort(key=lambda item:(rank[item["kind"]],item["depth"] if item["depth"] is not None else 10**6,item["path"]))
    return recommendations[:limit],len(recommendations)


def simulate(graph, changed_paths, change_type="implementation", max_depth=None):
    """Multi-source BFS on reverse imports. Each node gets one shortest witness."""
    nodes = graph["nodes"]
    by_id = {node["id"]: node for node in nodes}
    by_path = {node["path"]:node["id"] for node in nodes}
    unknown = sorted(set(changed_paths)-set(by_path))
    if unknown:
        raise ValueError("Unknown indexed path(s): " + ", ".join(unknown[:5]))
    if not changed_paths:
        raise ValueError("Select at least one indexed file.")
    seeds = sorted({by_path[path] for path in changed_paths})
    seed_set = set(seeds)
    reverse = defaultdict(list)
    for edge in graph["edges"]:
        reverse[edge["target"]].append(edge)
    for edges in reverse.values():
        edges.sort(key=lambda edge: edge["source"])

    # Multi-source BFS includes cycles safely because each file is visited once.
    queue = deque(seeds)
    distances = {node_id:0 for node_id in seeds}
    root_for = {node_id:node_id for node_id in seeds}
    witness = {}
    while queue:
        current = queue.popleft()
        for edge in reverse[current]:
            dependent = edge["source"]
            if dependent in distances:
                continue
            distances[dependent] = distances[current]+1
            root_for[dependent] = root_for[current]
            witness[dependent] = (current, edge)
            queue.append(dependent)

    impacted_ids = sorted(
        (node_id for node_id, depth in distances.items() if depth > 0 and (max_depth is None or depth <= max_depth)),
        key=lambda node_id:(distances[node_id],by_id[node_id]["path"])
    )
    changed = [{**by_id[node_id],"depth":0,"seed_id":node_id,"potential_test":is_test(by_id[node_id]["path"])} for node_id in seeds]
    affected = []
    for node_id in impacted_ids:
        closer, edge = witness[node_id]
        affected.append({
            **by_id[node_id], "depth":distances[node_id], "seed_id":root_for[node_id],
            "via_id":closer, "reference_count":edge["reference_count"],
            "evidence":edge["evidence"][:5], "potential_test":is_test(by_id[node_id]["path"]),
        })
    full_affected = len(distances)-len(seeds)
    full_direct = sum(depth==1 for depth in distances.values())
    max_reached = max(distances.values(),default=0)
    scope_direct = sum(item["depth"]==1 for item in affected)
    depth_counts = defaultdict(int)
    for item in affected:
        depth_counts[item["depth"]]+=1
    tests,test_total = recommend_tests(by_id, distances, seed_set)
    return {
        "change_type":change_type,"max_depth":max_depth,"changed":changed,"affected":affected,
        "metrics":{
            "indexed_nodes":len(nodes),"changed_count":len(seeds),"affected_count":len(affected),
            "direct_count":scope_direct,"transitive_count":len(affected)-scope_direct,
            "full_reachable_count":full_affected,"full_direct_count":full_direct,
            "beyond_depth_count":full_affected-len(affected),"max_reached_depth":max_reached,
            "out_of_reach_count":len(nodes)-len(distances),
            "reach_share":round(full_affected/(len(nodes)-len(seeds)),4) if len(nodes)>len(seeds) else 0,
            "test_recommendation_count":test_total,
        },
        "depth_distribution":[{"depth":depth,"count":count} for depth,count in sorted(depth_counts.items())],
        "risk":risk_score(by_id, seed_set, distances, change_type),
        "test_recommendations":tests,
        "limitations":[
            "A resolved edge is evidence of a local static import, not evidence that a change will cause failure.",
            "Traversal follows reverse imports: changed file → files that import it. Each reachable file appears once with one shortest witness; other paths may exist.",
            "External, dynamic, unresolved, runtime API and database dependencies are not modeled. A file outside the graph reach may still be affected.",
            "Change category changes only heuristic review points, not graph reach. No code is edited or executed.",
            "Test detection and filename matching are conventions, not code coverage or proof that a test exercises the change.",
            "Risk scoring uses full reachable scope even if the displayed result is depth-limited. Folder manifests and unsupported relationships can make the estimate incomplete.",
        ],
    }


def analyze_repository_change(repo_id, changed_paths, change_type, max_depth, expected_scanned_at=None):
    architecture = get_architecture(repo_id)
    if architecture is None:
        return None
    if not architecture["indexed"]:
        return {"indexed":False}
    if expected_scanned_at and expected_scanned_at != architecture["scanned_at"]:
        return {"indexed":True,"stale":True}
    result = simulate(architecture["file_graph"], changed_paths, change_type, max_depth)
    return {
        **result, "indexed":True,"repository_id":repo_id,
        "repository_name":architecture["repository_name"],"scanned_at":architecture["scanned_at"],
        "index_warnings":architecture["warnings"],"skipped":architecture["skipped"],
        "method_version":"impact-v1",
    }

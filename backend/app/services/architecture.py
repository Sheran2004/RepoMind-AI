"""Read-only directed architecture graphs over indexed repository imports."""
from collections import defaultdict
from contextlib import closing
import json
from pathlib import PurePosixPath

from app import store


def strongly_connected_components(nodes, adjacency, reverse):
    """Iterative Kosaraju, O(V+E), without Python recursion depth limits."""
    seen, order = set(), []
    for root in nodes:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(adjacency[root]))]
        while stack:
            node, iterator = stack[-1]
            neighbor = next(iterator, None)
            if neighbor is None:
                order.append(node)
                stack.pop()
            elif neighbor not in seen:
                seen.add(neighbor)
                stack.append((neighbor, iter(adjacency[neighbor])))
    seen, components = set(), []
    for root in reversed(order):
        if root in seen:
            continue
        group, stack = [], [root]
        seen.add(root)
        while stack:
            node = stack.pop()
            group.append(node)
            for neighbor in reverse[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        components.append(sorted(group))
    return sorted(components, key=lambda group: (group[0], len(group)))


def weak_component_count(nodes, adjacency, reverse):
    seen, count = set(), 0
    for root in nodes:
        if root in seen:
            continue
        count += 1
        stack = [root]
        seen.add(root)
        while stack:
            node = stack.pop()
            for neighbor in adjacency[node] | reverse[node]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
    return count


def analyze_graph(nodes, edges):
    """Mutates only the newly built graph objects, not database state."""
    by_id = {node["id"]: node for node in nodes}
    adjacency = {node["id"]: set() for node in nodes}
    reverse = {node["id"]: set() for node in nodes}
    for edge in edges:
        source, target = edge["source"], edge["target"]
        adjacency[source].add(target)
        reverse[target].add(source)

    cyclic_groups = [
        group for group in strongly_connected_components(by_id, adjacency, reverse)
        if len(group) > 1 or group[0] in adjacency[group[0]]
    ]
    group_map = {node_id: index + 1 for index, group in enumerate(cyclic_groups) for node_id in group}
    cycles = [
        {"id": index + 1, "members": group, "size": len(group)}
        for index, group in enumerate(cyclic_groups)
    ]
    for node in nodes:
        node_id = node["id"]
        fan_in, fan_out = len(reverse[node_id]), len(adjacency[node_id])
        node.update({
            "fan_in": fan_in,
            "fan_out": fan_out,
            "coupling": fan_in + fan_out,
            "instability": round(fan_out / (fan_in + fan_out), 3) if fan_in + fan_out else None,
            "cycle_group": group_map.get(node_id),
            "isolated": not (fan_in or fan_out),
        })
    for edge in edges:
        group = group_map.get(edge["source"])
        edge["cyclic"] = group is not None and group == group_map.get(edge["target"])
    hotspots = [
        node["id"] for node in sorted(
            (n for n in nodes if n["coupling"]),
            key=lambda n: (-n["coupling"], -n["fan_in"], n["path"])
        )[:10]
    ]
    n = len(nodes)
    metrics = {
        "nodes": n, "edges": len(edges),
        "references": sum(e["reference_count"] for e in edges),
        "cycle_groups": len(cycles), "cyclic_nodes": len(group_map),
        "isolated_nodes": sum(n["isolated"] for n in nodes),
        "weak_components": weak_component_count(by_id, adjacency, reverse),
        "average_out_degree": round(len(edges) / n, 3) if n else 0,
        "density": round(len(edges) / (n * (n - 1)), 6) if n > 1 else 0,
    }
    return {"nodes": nodes, "edges": edges, "cycles": cycles, "hotspots": hotspots, "metrics": metrics}


def build_file_graph(rows, finding_counts):
    nodes, grouped_edges = [], {}
    paths = {row["path"] for row in rows}
    for row in rows:
        path = row["path"]
        parent = str(PurePosixPath(path).parent)
        nodes.append({
            "id": "file:" + path, "file_id": row["id"],
            "path": path, "label": PurePosixPath(path).name,
            "folder": "" if parent == "." else parent,
            "language": row["language"], "line_count": row["line_count"],
            "size_bytes": row["size_bytes"],
            "symbol_count": len(json.loads(row["symbols"])),
            "findings": finding_counts.get(path, 0),
            "file_count": 1,
        })
        for imp in json.loads(row["imports"]):
            for target in imp["targets"]:
                if path == target or target not in paths:
                    continue
                key = (path, target)
                if key not in grouped_edges:
                    grouped_edges[key] = {
                        "source": "file:" + path, "target": "file:" + target,
                        "reference_count": 0, "evidence": [],
                    }
                edge = grouped_edges[key]
                edge["reference_count"] += 1
                if len(edge["evidence"]) < 25:
                    edge["evidence"].append({
                        "source_path": path, "target_path": target,
                        "line": imp["line"], "specifier": imp["specifier"],
                    })
    edges = list(grouped_edges.values())
    for i, edge in enumerate(edges):
        edge["id"] = f"edge:file:{i}"
    return analyze_graph(nodes, edges)


def build_folder_graph(file_graph):
    folders, node_folder, grouped_edges = {}, {}, {}
    for node in file_graph["nodes"]:
        folder = node["folder"]
        folder_id = "folder:" + folder
        node_folder[node["id"]] = folder_id
        if folder_id not in folders:
            folders[folder_id] = {
                "id": folder_id, "file_id": None, "path": folder or "(root)",
                "label": PurePosixPath(folder).name if folder else "(root)",
                "folder": folder, "language": "Folder", "line_count": 0,
                "size_bytes": 0, "symbol_count": 0, "findings": 0,
                "file_count": 0, "internal_links": 0,
            }
        entry = folders[folder_id]
        for key in ("line_count", "size_bytes", "findings", "symbol_count", "file_count"):
            entry[key] += node[key]
    for edge in file_graph["edges"]:
        source, target = node_folder[edge["source"]], node_folder[edge["target"]]
        if source == target:
            folders[source]["internal_links"] += 1
            continue
        key = (source, target)
        if key not in grouped_edges:
            grouped_edges[key] = {
                "source": source, "target": target, "reference_count": 0,
                "file_links": 0, "evidence": [],
            }
        grouped = grouped_edges[key]
        grouped["file_links"] += 1
        grouped["reference_count"] += edge["reference_count"]
        grouped["evidence"].extend(edge["evidence"][:25 - len(grouped["evidence"])])
    edges = list(grouped_edges.values())
    for i, edge in enumerate(edges):
        edge["id"] = f"edge:folder:{i}"
    return analyze_graph(list(folders.values()), edges)


def get_architecture(repo_id):
    # Single read transaction ensures files, findings, and revision come from
    # the same snapshot even when the repository is refreshed concurrently.
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        repo = db.execute(
            """SELECT r.id, r.name, s.scanned_at, s.summary
            FROM repositories r LEFT JOIN repo_snapshots s ON s.repository_id=r.id
            WHERE r.id=?""", (repo_id,)
        ).fetchone()
        if repo is None:
            return None
        if repo["scanned_at"] is None:
            return {"repository_id": repo_id, "indexed": False}
        rows = db.execute(
            """SELECT id,path,language,line_count,size_bytes,symbols,imports
            FROM source_files WHERE repository_id=? ORDER BY path""", (repo_id,)
        ).fetchall()
        findings = {
            row["path"]: row["count"] for row in db.execute(
                "SELECT path, COUNT(*) as count FROM findings WHERE repository_id=? GROUP BY path", (repo_id,)
            )
        }
        summary = json.loads(repo["summary"])
        file_graph = build_file_graph(rows, findings)
        folder_graph = build_folder_graph(file_graph)
    return {
        "repository_id": repo_id, "repository_name": repo["name"], "indexed": True,
        "scanned_at": repo["scanned_at"], "file_graph": file_graph, "folder_graph": folder_graph,
        "warnings": summary.get("warnings", []), "skipped": summary.get("skipped", {}),
        "interpretation": "Edges point from importing file to referenced local file. Distinct paths are deduplicated; external and unresolved imports are excluded. Cycles are strongly connected groups, not a count of all possible simple cycles.",
    }

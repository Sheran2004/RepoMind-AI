"""Bounded static maintainability review of the current indexed repository snapshot."""
import ast
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from io import StringIO
import json
from pathlib import PurePosixPath
import re
import tokenize

from app import store
from app.services.architecture import build_file_graph

MAX_PARSE_BYTES = 256 * 1024
MAX_FUNCTIONS = 5000
MAX_RETURNED_FINDINGS = 3000
MAX_FUNCTION_TABLE = 100
MAX_EVIDENCE_LINES = 20

PROFILES = {
    "balanced": {"complexity":10,"function_lines":50,"nesting":4,"parameters":5,"file_lines":500,"line_width":120,"fan_out":8,"coupling":12},
    "strict": {"complexity":6,"function_lines":25,"nesting":3,"parameters":4,"file_lines":250,"line_width":100,"fan_out":5,"coupling":8},
}
PRIORITY = {"info":0,"low":1,"medium":2,"high":3}
POINTS = {"info":1,"low":2,"medium":4,"high":8}
RULES = {
    "maintenance-marker": ("Maintenance marker","Maintainability","info",5,"Read the TODO/FIXME comment and record owner, expected behavior, or a follow-up issue."),
    "large-file": ("Large source file","Maintainability","medium",20,"Review module responsibilities; consider splitting independent components after tests are in place."),
    "long-lines": ("Long source lines","Maintainability","low",5,"Review readability and project formatting requirements; wrap lines where appropriate."),
    "complex-function": ("High branch complexity","Complexity","high",25,"Review branch behavior with targeted tests, then consider guard clauses or smaller functions."),
    "long-function": ("Long function","Complexity","medium",20,"Identify cohesive substeps and extract them only if doing so improves clarity and testability."),
    "deep-nesting": ("Deep control nesting","Complexity","medium",15,"Consider simplifying nested control flow or extracting distinct responsibilities."),
    "many-parameters": ("Many parameters","Complexity","medium",15,"Review the function's responsibilities and consider a meaningful parameter object where appropriate."),
    "unused-import": ("Possibly unused import","Maintainability","low",5,"Verify dynamic use, type annotations and exports before removing an import; run tests afterward."),
    "bare-except": ("Bare exception handler","Maintainability","medium",10,"Review expected exception types and ensure interruptions or unexpected failures are not swallowed."),
    "duplicate-function": ("Identical Python function bodies","Duplication","medium",20,"Compare both implementations and contracts; extract a shared helper only if they should evolve together."),
    "cycle-member": ("Circular import group member","Architecture","high",20,"Inspect the import cycle and consider extracting a shared abstraction or changing dependency direction."),
    "high-fan-out": ("High outgoing coupling","Architecture","medium",15,"Review whether the module depends on too many distinct local modules; separate responsibilities where justified."),
    "high-coupling": ("High total coupling","Architecture","medium",15,"Review incoming and outgoing relationships. Shared utilities can be legitimate hotspots; avoid blind refactoring."),
}
MARKER = re.compile(r"\b(?:TODO|FIXME)\b", re.I)
COMMENT_START = re.compile(r"^\s*(?://|/\*|\*|#|--)")


def make_finding(rule, row, line, detail, end_line=None, evidence_lines=None, related=None, symbol=None, group=None):
    title,category,severity,effort,recommendation = RULES[rule]
    identity = json.dumps([rule,row["path"],line,symbol,group],ensure_ascii=False)
    return {
        "id":sha256(identity.encode("utf-8")).hexdigest()[:20],
        "rule":rule,"title":title,"category":category,"severity":severity,"points":POINTS[severity],
        "review_minutes":effort,"file_id":row["id"],"path":row["path"],"language":row["language"],"line":line,
        "end_line":end_line or line,"detail":detail,"evidence_lines":(evidence_lines or [line])[:MAX_EVIDENCE_LINES],
        "related":(related or [])[:25],"symbol":symbol,"group":group,"recommendation":recommendation,
    }


def comment_markers(source, language):
    if language == "Python":
        lines = []
        try:
            for token in tokenize.generate_tokens(StringIO(source).readline):
                if token.type == tokenize.COMMENT and MARKER.search(token.string):
                    lines.append(token.start[0])
        except (tokenize.TokenError, IndentationError, SyntaxError):
            pass
        return lines
    # Conservative line-start comment heuristic; not a parser for other languages.
    return [i for i,line in enumerate(source.splitlines(),1) if COMMENT_START.match(line) and MARKER.search(line)]


def function_metrics(node):
    """Approximate cyclomatic complexity and statement nesting; exclude nested scopes."""
    complexity, nesting, statements = 1, 0, 0
    controls = (ast.If,ast.For,ast.AsyncFor,ast.While,ast.Try,ast.With,ast.AsyncWith,ast.ExceptHandler,ast.Match)
    scope_types = (ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)
    stack = [(child,0) for child in reversed(node.body)]
    while stack:
        child, depth = stack.pop()
        if isinstance(child,scope_types):
            continue
        if isinstance(child,ast.stmt):
            statements += 1
        if isinstance(child,(ast.If,ast.For,ast.AsyncFor,ast.While,ast.IfExp,ast.ExceptHandler)):
            complexity += 1
        elif isinstance(child,ast.BoolOp):
            complexity += max(0,len(child.values)-1)
        elif isinstance(child,ast.comprehension):
            complexity += 1+len(child.ifs)
        elif isinstance(child,ast.Match):
            complexity += max(0,len(child.cases)-1)
        next_depth = depth + int(isinstance(child,controls))
        nesting = max(nesting,next_depth)
        stack.extend((descendant,next_depth) for descendant in ast.iter_child_nodes(child))
    positional = node.args.posonlyargs+node.args.args
    parameter_count = len(positional)+len(node.args.kwonlyargs)+int(node.args.vararg is not None)+int(node.args.kwarg is not None)
    if positional and positional[0].arg in {"self","cls"}:
        parameter_count -= 1
    return {"complexity":complexity,"nesting":nesting,"parameter_count":parameter_count,
            "lines":max(1,(node.end_lineno or node.lineno)-node.lineno+1),"statements":statements}


def fingerprint(node, metrics):
    if metrics["statements"] < 4 or metrics["lines"] < 5:
        return None
    body = list(node.body)
    if body and isinstance(body[0],ast.Expr) and isinstance(body[0].value,ast.Constant) and isinstance(body[0].value.value,str):
        body=body[1:]
    if len(body)<2:
        return None
    try:
        parts = [ast.dump(node.args,include_attributes=False),*(ast.dump(statement,include_attributes=False) for statement in body)]
    except RecursionError:
        return None
    return sha256("\n".join(parts).encode("utf-8")).hexdigest()


def unused_import_candidates(tree, path):
    """Conservative top-level candidates, not proof of unused behavior."""
    if PurePosixPath(path).name == "__init__.py":
        return []
    # Dynamic name lookups or wildcard re-exports make a local AST insufficient.
    if any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in {"eval","exec","globals","locals","vars"} for n in ast.walk(tree)):
        return []
    used = {n.id for n in ast.walk(tree) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
    # Treat names inside literal strings (annotations, __all__, etc.) as possibly used.
    for n in ast.walk(tree):
        if isinstance(n,ast.Constant) and isinstance(n.value,str):
            used.update(re.findall(r"\b[A-Za-z_]\w*\b",n.value))
    candidates = []
    for node in tree.body:
        if isinstance(node,ast.Import):
            aliases = [(alias.asname or alias.name.split(".")[0],alias.name) for alias in node.names]
        elif isinstance(node,ast.ImportFrom):
            if node.module == "__future__" or any(a.name=="*" for a in node.names):
                continue
            aliases = [(alias.asname or alias.name,(node.module or "")+"."+alias.name) for alias in node.names]
        else:
            continue
        for bound, full in aliases:
            if bound not in used and not bound.startswith("_"):
                candidates.append((node.lineno,bound,full))
    return candidates


def analyze_rows(rows, graph, profile):
    thresholds = PROFILES[profile]
    findings, functions, warnings = [], [], []
    duplicates = defaultdict(list)
    function_cap_reached = False
    parsed = 0
    skipped_python = 0
    total_source_lines = 0
    source_files = 0
    graph_nodes = {n["path"]:n for n in graph["nodes"]}
    cycles = {g["id"]:g for g in graph["cycles"]}
    outgoing = defaultdict(list)
    incoming = defaultdict(list)
    for edge in graph["edges"]:
        outgoing[edge["source"]].append(edge)
        incoming[edge["target"]].append(edge)
    for row in rows:
        source = row["content"]
        language = row["language"]
        if language == "Manifest":
            continue
        source_files += 1
        lines = source.splitlines()
        total_source_lines += len(lines)
        if len(lines)>thresholds["file_lines"]:
            findings.append(make_finding("large-file",row,1,f"{len(lines)} source lines; profile threshold > {thresholds['file_lines']}.",end_line=len(lines)))
        long_lines=[i for i,line in enumerate(lines,1) if len(line.expandtabs(4))>thresholds["line_width"]]
        if long_lines:
            findings.append(make_finding("long-lines",row,long_lines[0],f"{len(long_lines)} line(s) exceed {thresholds['line_width']} characters; tabs count as four columns.",end_line=long_lines[-1],evidence_lines=long_lines))
        markers=comment_markers(source,language)
        if markers:
            findings.append(make_finding("maintenance-marker",row,markers[0],f"{len(markers)} comment line(s) contain TODO/FIXME review markers.",end_line=markers[-1],evidence_lines=markers))
        node=graph_nodes.get(row["path"])
        if node:
            node_id=node["id"]
            outgoing_edges=outgoing[node_id]
            import_lines=sorted({e["line"] for edge in outgoing_edges for e in edge["evidence"]})
            related_out=[{"path":edge["target"].removeprefix("file:")} for edge in outgoing_edges]
            related_in=[{"path":edge["source"].removeprefix("file:"),"line":edge["evidence"][0]["line"]} for edge in incoming[node_id] if edge["evidence"]]
            if node["fan_out"]>=thresholds["fan_out"]:
                findings.append(make_finding("high-fan-out",row,import_lines[0] if import_lines else 1,f"{node['fan_out']} distinct outgoing local import links; profile threshold ≥ {thresholds['fan_out']}.",evidence_lines=import_lines,related=related_out))
            if node["coupling"]>=thresholds["coupling"]:
                findings.append(make_finding("high-coupling",row,import_lines[0] if import_lines else 1,f"Total coupling {node['coupling']} = {node['fan_in']} incoming + {node['fan_out']} outgoing; profile threshold ≥ {thresholds['coupling']}. Related paths include incoming import locations where available.",evidence_lines=import_lines,related=related_in+related_out))
            group=node["cycle_group"]
            if group is not None:
                related=[{"path":member.removeprefix("file:")} for member in cycles[group]["members"] if member!=node_id]
                cyclic_lines=sorted({e["line"] for edge in outgoing_edges if edge["cyclic"] for e in edge["evidence"]})
                findings.append(make_finding("cycle-member",row,cyclic_lines[0] if cyclic_lines else 1,f"File belongs to strongly connected group {group} of {cycles[group]['size']} nodes. Evidence highlights an indexed import within this group.",evidence_lines=cyclic_lines,related=related,group=f"cycle-{group}"))
        if language!="Python":
            continue
        if row["size_bytes"]>MAX_PARSE_BYTES:
            skipped_python+=1;warnings.append(f"{row['path']}: Python AST skipped above 256 KiB.");continue
        try:
            tree=ast.parse(source)
        except (SyntaxError,ValueError,RecursionError,MemoryError):
            skipped_python+=1;warnings.append(f"{row['path']}: Python AST unavailable (syntax or analysis limit).");continue
        parsed+=1
        unused=unused_import_candidates(tree,row["path"])
        if unused:
            names=", ".join(bound for _,bound,_ in unused[:10])
            findings.append(make_finding("unused-import",row,unused[0][0],f"{len(unused)} top-level imported name(s) lack a detected AST reference: {names}"+(" …" if len(unused)>10 else ""),end_line=unused[-1][0],evidence_lines=[line for line,_,_ in unused]))
        bare=[node.lineno for node in ast.walk(tree) if isinstance(node,ast.ExceptHandler) and node.type is None]
        if bare:
            findings.append(make_finding("bare-except",row,bare[0],f"{len(bare)} bare except handler(s) found.",end_line=bare[-1],evidence_lines=bare))
        for func in ast.walk(tree):
            if not isinstance(func,(ast.FunctionDef,ast.AsyncFunctionDef)):
                continue
            if len(functions)>=MAX_FUNCTIONS:
                function_cap_reached=True
                break
            metric=function_metrics(func)
            metric.update({"file_id":row["id"],"path":row["path"],"symbol":func.name,"line":func.lineno,"end_line":func.end_lineno or func.lineno})
            functions.append(metric)
            checks=[
                ("complex-function",metric["complexity"]>=thresholds["complexity"],f"Approximate cyclomatic complexity {metric['complexity']}; profile threshold ≥ {thresholds['complexity']}."),
                ("long-function",metric["lines"]>thresholds["function_lines"],f"Function spans {metric['lines']} lines; profile threshold > {thresholds['function_lines']}."),
                ("deep-nesting",metric["nesting"]>=thresholds["nesting"],f"Maximum control nesting {metric['nesting']}; profile threshold ≥ {thresholds['nesting']}."),
                ("many-parameters",metric["parameter_count"]>thresholds["parameters"],f"{metric['parameter_count']} parameters (excluding leading self/cls); profile threshold > {thresholds['parameters']}."),
            ]
            for rule,condition,detail in checks:
                if condition:
                    findings.append(make_finding(rule,row,func.lineno,detail,end_line=metric["end_line"],symbol=func.name))
            digest=fingerprint(func,metric)
            if digest:
                duplicates[digest].append({"path":row["path"],"file_id":row["id"],"line":func.lineno,"end_line":metric["end_line"],"symbol":func.name,"language":language})
    groups=[]
    for digest, members in sorted(duplicates.items()):
        if len(members)<2:
            continue
        group_id=f"duplicate-{len(groups)+1}"
        groups.append({"id":group_id,"size":len(members),"members":members[:25]})
        for member in members:
            pseudo_row={"id":member["file_id"],"path":member["path"],"language":member["language"]}
            # Bounded sibling evidence avoids quadratic output for very large groups.
            related=[{"path":other["path"],"line":other["line"],"symbol":other["symbol"]} for other in members[:26] if other is not member][:25]
            findings.append(make_finding("duplicate-function",pseudo_row,member["line"],f"Identical Python body and parameter syntax to {len(members)-1} other function(s), ignoring locations, function name and leading docstring.",end_line=member["end_line"],related=related,symbol=member["symbol"],group=group_id))
    findings.sort(key=lambda item:(-PRIORITY[item["severity"]],item["path"],item["line"],item["rule"]))
    counts=Counter(f["severity"] for f in findings)
    categories=Counter(f["category"] for f in findings)
    rule_counts=Counter(f["rule"] for f in findings)
    weighted=sum(f["points"] for f in findings)
    review_minutes=sum(f["review_minutes"] for f in findings)
    hotspots=defaultdict(lambda:{"findings":0,"weighted_points":0,"high_priority":0,"review_minutes":0})
    for f in findings:
        item=hotspots[f["path"]]
        item["findings"]+=1;item["weighted_points"]+=f["points"];item["high_priority"]+=int(f["severity"]=="high");item["review_minutes"]+=f["review_minutes"]
    tops=sorted(({"path":path,**item} for path,item in hotspots.items()),key=lambda item:(-item["weighted_points"],-item["high_priority"],item["path"]))[:30]
    functions.sort(key=lambda item:(-item["complexity"],-item["nesting"],-item["lines"],item["path"],item["line"]))
    if function_cap_reached:
        warnings.append(f"Python function scan capped at {MAX_FUNCTIONS} functions; later functions may be missing.")
    if len(findings)>MAX_RETURNED_FINDINGS:
        warnings.append(f"Findings display/export capped at {MAX_RETURNED_FINDINGS}; aggregate metrics include all generated findings before this output cap.")
    return {
        "profile":profile,"thresholds":thresholds,
        "metrics":{"source_files":source_files,"source_lines":total_source_lines,"python_parsed_files":parsed,"python_skipped_files":skipped_python,
                   "python_functions_analyzed":len(functions),"python_functions_capped":function_cap_reached,
                   "finding_count":len(findings),"returned_findings":min(len(findings),MAX_RETURNED_FINDINGS),"high_priority":counts["high"],
                   "files_with_signals":len(hotspots),"weighted_points":weighted,"points_per_kloc":round(1000*weighted/total_source_lines,2) if total_source_lines else None,
                   "estimated_review_minutes":review_minutes,"duplicate_groups":len(groups),"cycle_groups":len(graph["cycles"])},
        "severity_counts":{key:counts[key] for key in ("high","medium","low","info")},
        "category_counts":[{"name":key,"count":count} for key,count in sorted(categories.items(),key=lambda pair:(-pair[1],pair[0]))],
        "rules":[{"id":key,"title":rule[0],"category":rule[1],"severity":rule[2],"review_minutes":rule[3],"count":rule_counts[key]} for key,rule in RULES.items()],
        "findings":findings[:MAX_RETURNED_FINDINGS],"hotspots":tops,"functions":functions[:MAX_FUNCTION_TABLE],
        "duplicate_groups":groups[:100],"warnings":warnings[:100],"warning_count":len(warnings),
        "method_version":"debt-v1",
        "limitations":[
            "Static review signals are not confirmed defects or actual maintenance cost. Priorities and fixed review-minute estimates are transparent project heuristics, not measured engineering time.",
            "Python uses AST analysis without running code. Complexity counts branches, loops, boolean operators, exception handlers, comprehensions and match alternatives; excludes nested function/class/lambda scopes.",
            "Unused imports are top-level candidates; literal-string uses, __init__.py and explicit dynamic name lookup files are conservatively excluded. Other indirect behavior can still be missed.",
            "Python duplicate groups compare exact AST body and parameter syntax, with locations, names and leading docstrings ignored. They are not semantic equivalence, and similar code may intentionally be separate.",
            "Other recognized languages receive basic file/readability and comment heuristics plus resolved-import graph findings. JS/TS complexity and unused-import parsing are not implemented.",
            "High coupling can be legitimate. Circular groups, graph links and architecture findings reflect the resolved indexed imports only; runtime, dynamic and unresolved relationships are excluded.",
            "Review points use info=1, low=2, medium=4, high=8. Points per KLOC are weighted points per 1,000 indexed source lines, not a standardized maintainability index.",
            "Report caps limit returned findings, function metrics, related evidence and duplicate group lists. Smaller profiles differ in thresholds; compare snapshots using the same profile.",
        ],
    }


def analyze_repository(repo_id, profile="balanced"):
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        header=db.execute("""SELECT r.id,r.name,s.scanned_at,s.summary FROM repositories r LEFT JOIN repo_snapshots s ON s.repository_id=r.id WHERE r.id=?""",(repo_id,)).fetchone()
        if header is None:return None
        if header["scanned_at"] is None:return {"indexed":False}
        rows=db.execute("SELECT id,path,language,line_count,size_bytes,symbols,imports,content FROM source_files WHERE repository_id=? ORDER BY path",(repo_id,)).fetchall()
        counts={row["path"]:row["n"] for row in db.execute("SELECT path,COUNT(*) AS n FROM findings WHERE repository_id=? GROUP BY path",(repo_id,))}
        summary=json.loads(header["summary"])
        graph=build_file_graph(rows,counts)
        result=analyze_rows(rows,graph,profile)
    return {**result,"indexed":True,"repository_id":repo_id,"repository_name":header["name"],"scanned_at":header["scanned_at"],"index_warnings":summary.get("warnings",[]),"skipped":summary.get("skipped",{})}

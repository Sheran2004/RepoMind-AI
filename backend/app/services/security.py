"""Offline, read-only source review. Findings are candidates, not verified exploits.
Never return source excerpts or detected credential values from this report.
"""
import ast
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
import tomllib

from app import store

MAX_PARSE_BYTES = 256 * 1024
MAX_FINDINGS = 3000
MAX_DEPENDENCIES = 3000
MAX_GENERATED_FINDINGS = 20000
MAX_GENERATED_DEPENDENCIES = 20000
MAX_MANIFEST_DECLARATIONS = 5000
PRIORITIES = {"high": 0, "medium": 1, "low": 2, "info": 3}
RULES = {
    "literal-secret": ("Hardcoded credential candidate", "Secrets", "high", "Review the literal privately. If it is a real credential, revoke or rotate it and move configuration into a secret manager or environment variable."),
    "private-key-marker": ("Private key material marker", "Secrets", "high", "Review securely. If real key material was exposed, replace the key and remove it from source history and shared copies."),
    "dynamic-eval": ("Dynamic code execution", "Code execution", "high", "Avoid interpreting untrusted strings as code. Use explicit parsing or an allowlisted operation dispatcher."),
    "shell-execution": ("Shell command execution", "Code execution", "high", "Prefer an explicit executable and argument list without a shell. Review input provenance and platform-specific behavior."),
    "pickle-load": ("Pickle deserialization", "Deserialization", "high", "Do not unpickle data from untrusted sources. Prefer a constrained data format and schema validation."),
    "yaml-load": ("YAML loader needs review", "Deserialization", "medium", "Use safe_load or an explicitly safe loader for untrusted YAML. Review custom constructors."),
    "tls-bypass": ("TLS certificate verification disabled", "Transport", "high", "Keep certificate verification enabled; configure trusted certificates for local development or private infrastructure."),
    "weak-hash": ("Legacy hash algorithm", "Cryptography", "medium", "Review whether this hash serves a security purpose. Use an appropriate modern algorithm; password storage needs a dedicated password hashing function."),
    "sql-format": ("Dynamically constructed SQL candidate", "Injection", "high", "Bind user-controlled values through query parameters; allowlist dynamic identifiers and inspect the database API."),
    "html-insertion": ("Raw HTML insertion", "Injection", "medium", "Prefer text rendering. If HTML is required, use a well-maintained sanitizer appropriate to the rendering context."),
    "js-exec": ("JavaScript command execution candidate", "Code execution", "medium", "Confirm which function is called; avoid shell interpretation of untrusted values and validate inputs."),
}
SECRET_NAME = re.compile(r"(?:^|_)(?:password|passwd|pwd|secret|secret_key|api_key|apikey|access_token|auth_token|refresh_token|client_secret|private_key|token)(?:$|_)", re.I)
PRIVATE_MARKER = re.compile(r"-----BEGIN (?:[A-Z0-9 ]{1,35} )?PRIVATE KEY-----")
NAME = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
NPM_NAME = re.compile(r"^(?:@[a-zA-Z0-9_.-]{1,100}/)?[a-zA-Z0-9_.-]{1,100}$")
VERSION = re.compile(r"^[\dA-Za-z.*^~<>=!+\- ,|]{1,100}$")
VERSION_START = re.compile(r"^(?:[~^<>=!]+\s*)?(?:v?\d|\*)")
PIN_PY = re.compile(r"^==\s*\d+(?:\.\d+)*(?:[A-Za-z0-9.\-+]+)?$")
PIN_NPM = re.compile(r"^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.\-]+)?$")
REQ = re.compile(r"^([A-Za-z0-9_.-]{1,100})(?:\[[A-Za-z0-9_,. -]+\])?\s*(.*)$")

def secret_name(name):
    normalized = re.sub(r"([a-z0-9])([A-Z])",r"\1_\2",name)
    return bool(SECRET_NAME.search(normalized))

def literal_candidate(value):
    if not isinstance(value,str) or not value.strip():
        return False
    v=value.strip().lower()
    return len(v)>=4 and v not in {"none","null","changeme","change-me","your_password","your_token","your_api_key","example","placeholder","redacted","password","secret","token"} and not v.startswith(("${","<","your-","your_","replace_me","replace-me"))

def finding(row, rule, line, detail, method):
    title,category,priority,recommendation=RULES[rule]
    return {"id":sha256(json.dumps([row["path"],rule,line]).encode()).hexdigest()[:20],
            "rule":rule,"title":title,"category":category,"severity":priority,"path":row["path"],
            "file_id":row["id"],"language":row["language"],"line":line,"method":method,"detail":detail,
            "recommendation":recommendation,"redacted":rule in {"literal-secret","private-key-marker"}}

def names(node):
    if isinstance(node,ast.Name):return [node.id]
    if isinstance(node,ast.Attribute):return [node.attr]
    if isinstance(node,ast.Subscript) and isinstance(node.slice,ast.Constant) and isinstance(node.slice.value,str):return [node.slice.value]
    return []

def dotted(node):
    if isinstance(node,ast.Name):return node.id
    if isinstance(node,ast.Attribute):
        parent=dotted(node.value)
        return parent+"."+node.attr if parent else ""
    return ""

def bool_false(node):
    return isinstance(node,ast.Constant) and node.value is False

def bool_true(node):
    return isinstance(node,ast.Constant) and node.value is True

def python_signals(source, emit):
    try:tree=ast.parse(source)
    except (SyntaxError,ValueError,RecursionError,MemoryError):return False
    # Resolve explicit imports, including aliases. This is not scope-aware call resolution.
    aliases={}
    for node in ast.walk(tree):
        if isinstance(node,ast.Import):
            for a in node.names:
                aliases[a.asname or a.name.split(".")[0]]=a.name if a.asname else a.name.split(".")[0]
        elif isinstance(node,ast.ImportFrom) and node.level==0 and node.module:
            for a in node.names:
                if a.name!="*":aliases[a.asname or a.name]=node.module+"."+a.name
    def resolve(node):
        name=dotted(node)
        first,_,tail=name.partition(".")
        return aliases.get(first,first)+("."+tail if tail else "")
    def literal(node):
        return isinstance(node,ast.Constant) and literal_candidate(node.value)
    for node in ast.walk(tree):
        line=getattr(node,"lineno",1)
        if isinstance(node,(ast.Assign,ast.AnnAssign,ast.NamedExpr)):
            targets=node.targets if isinstance(node,ast.Assign) else [node.target]
            if literal(node.value) and any(secret_name(n) for t in targets for n in names(t)):
                emit("literal-secret",line,"Credential-like name assigned a literal string. Value withheld.","python-ast")
        if isinstance(node,ast.Dict):
            if any(isinstance(k,ast.Constant) and isinstance(k.value,str) and secret_name(k.value) and literal(v) for k,v in zip(node.keys,node.values)):
                emit("literal-secret",line,"Credential-like mapping key has a literal string value. Value withheld.","python-ast")
        if not isinstance(node,ast.Call):continue
        call=resolve(node.func)
        kw={k.arg:k.value for k in node.keywords if k.arg}
        if call in {"eval","exec","builtins.eval","builtins.exec"}:
            emit("dynamic-eval",line,"Call to a dynamic Python code execution function.","python-ast")
        if call in {"os.system","os.popen"} or (call.startswith("subprocess.") and call.split(".")[-1] in {"run","Popen","call","check_call","check_output"} and bool_true(kw.get("shell"))):
            emit("shell-execution",line,"Detected a shell-capable function or an explicit shell=True argument.","python-ast")
        if call in {"pickle.load","pickle.loads","_pickle.load","_pickle.loads","dill.load","dill.loads"}:
            emit("pickle-load",line,"Detected a pickle-compatible deserialization call.","python-ast")
        if call in {"yaml.load","yaml.load_all","yaml.unsafe_load","yaml.unsafe_load_all","yaml.full_load","yaml.full_load_all"}:
            loader=kw.get("Loader",node.args[1] if len(node.args)>1 else None)
            if call not in {"yaml.load","yaml.load_all"} or resolve(loader) not in {"yaml.SafeLoader","yaml.CSafeLoader"}:
                emit("yaml-load",line,"YAML call uses a loader that is not explicitly recognized as safe.","python-ast")
        if ((call.startswith(("requests.","httpx.")) and bool_false(kw.get("verify"))) or call=="ssl._create_unverified_context"):
            emit("tls-bypass",line,"Explicit certificate verification bypass pattern.","python-ast")
        if call in {"hashlib.md5","hashlib.sha1"} or (call=="hashlib.new" and node.args and isinstance(node.args[0],ast.Constant) and isinstance(node.args[0].value,str) and node.args[0].value.lower() in {"md5","sha1"}):
            emit("weak-hash",line,"Legacy digest call. Intended use and security relevance require review.","python-ast")
        if isinstance(node.func,ast.Attribute) and node.func.attr in {"execute","executemany","executescript"} and node.args:
            arg=node.args[0]
            formatted=isinstance(arg,ast.JoinedStr) or isinstance(arg,ast.BinOp) and isinstance(arg.op,(ast.Add,ast.Mod)) or isinstance(arg,ast.Call) and isinstance(arg.func,ast.Attribute) and arg.func.attr=="format"
            if formatted:
                emit("sql-format",line,"Database-like execution method receives a constructed expression; inspect query and data origin.","python-ast")
        if any(secret_name(k) and literal(v) for k,v in kw.items()):
            emit("literal-secret",line,"Credential-like keyword argument contains a literal string. Value withheld.","python-ast")
    return True

# Lightweight JS/TS scan. Mask quoted strings/comments before matching calls;
# regex literals, templates and dynamic syntax are not fully parsed.
JS_TOKEN=re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|`(?:\\[\s\S]|[^`\\])*`""")
JS_ASSIGN=re.compile(r"""\b([A-Za-z_$][\w$]*)\s*(?:=|:)\s*(['"])([^'"\n]{4,250})\2""")
JS_RULES=[
    ("dynamic-eval",re.compile(r"(?<![\w$.])(?:eval\s*\(|new\s+Function\s*\()"),"Dynamic code execution syntax."),
    ("html-insertion",re.compile(r"\.\s*innerHTML\s*\+?=|\bdangerouslySetInnerHTML\s*=|\.\s*insertAdjacentHTML\s*\("),"Raw HTML rendering API or assignment."),
    ("js-exec",re.compile(r"\b(?:child_process|childProcess)\s*\.\s*exec(?:Sync)?\s*\("),"Shell execution-style member call."),
    ("tls-bypass",re.compile(r"\brejectUnauthorized\s*:\s*false\b"),"Explicit rejectUnauthorized:false setting."),
]
def blanks(s):return "".join("\n" if c=="\n" else " " for c in s)

def js_signals(source, emit):
    masked=JS_TOKEN.sub(lambda m:blanks(m.group()),source)
    comments=JS_TOKEN.sub(lambda m:blanks(m.group()) if m.group().startswith(("//","/*")) else m.group(),source)
    from bisect import bisect_right
    line_offsets=[m.start() for m in re.finditer("\n",source)]
    for rule,pattern,detail in JS_RULES:
        for m in pattern.finditer(masked):
            emit(rule,bisect_right(line_offsets,m.start())+1,detail,"js-ts-heuristic")
    for m in JS_ASSIGN.finditer(comments):
        if masked[m.start():m.start()+len(m.group(1))].strip() and secret_name(m.group(1)) and literal_candidate(m.group(3)):
            emit("literal-secret",bisect_right(line_offsets,m.start())+1,"Credential-like name assigned a literal string. Value withheld.","js-ts-heuristic")

def declaration(spec, ecosystem):
    # Never echo arbitrary URL, local path, registry token or long manifest string.
    if not isinstance(spec,str):return "withheld / unsupported","other"
    spec=spec.strip()
    if not spec:return "unspecified","unspecified"
    if not VERSION.fullmatch(spec) or not VERSION_START.match(spec):
        return "withheld / unsupported","other"
    if (PIN_PY if ecosystem=="PyPI" else PIN_NPM).fullmatch(spec):return spec,"exact"
    return spec,"range"

def dependencies(row):
    path=row["path"]
    base=PurePosixPath(path).name.lower()
    source=row["content"]
    result=[]
    def add(name,spec,eco,scope,line=None):
        nonlocal unsupported
        if len(result)>=MAX_MANIFEST_DECLARATIONS or not isinstance(name,str) or not (NAME if eco=="PyPI" else NPM_NAME).fullmatch(name):
            unsupported+=1;return
        version,kind=declaration(spec,eco)
        result.append({"name":name,"ecosystem":eco,"declaration":version,"kind":kind,"scope":scope,"path":path,"line":line})
    def add_req(req,scope,line=None):
        if not isinstance(req,str):return False
        q=req.split(";",1)[0].strip()
        match=REQ.fullmatch(q)
        if not match:return False
        add(match.group(1),match.group(2),"PyPI",scope,line)
        return True
    unsupported=0
    try:
        if base=="package.json":
            data=json.loads(source)
            if not isinstance(data,dict):raise ValueError()
            for scope in ("dependencies","devDependencies","peerDependencies","optionalDependencies"):
                entries=data.get(scope,{})
                if not isinstance(entries,dict):unsupported+=1;continue
                for name,spec in entries.items():add(name,spec,"npm",scope)
        elif base=="requirements.txt":
            for line,raw in enumerate(source.splitlines(),1):
                raw=raw.strip()
                if not raw or raw.startswith("#"):continue
                if raw.startswith(("-","http:","https:","git+","." ,"/")) or not add_req(raw.split(" #",1)[0],"requirements",line):unsupported+=1
        elif base=="pyproject.toml":
            data=tomllib.loads(source)
            project=data.get("project",{})
            if not isinstance(project,dict):raise ValueError()
            reqs=project.get("dependencies",[])
            if isinstance(reqs,list):
                for req in reqs:unsupported+=int(not add_req(req,"project"))
            else:unsupported+=1
            options=project.get("optional-dependencies",{})
            if isinstance(options,dict):
                for reqs in options.values():
                    if isinstance(reqs,list):
                        for req in reqs:unsupported+=int(not add_req(req,"optional"))
                    else:unsupported+=1
            if not project:unsupported+=1
        else:return None,0
    except (ValueError,TypeError,RecursionError,MemoryError):return [],1
    return result,unsupported

def analyze_rows(rows):
    findings=[]
    deps=[]
    seen=set()
    warnings=[]
    python_parsed=python_skipped=js_scanned=manifest_scanned=other_files=manifest_omissions=0
    finding_cap=False
    dependency_cap=False
    for row in rows:
        source=row["content"]
        def emit(rule,line,detail,method):
            nonlocal finding_cap
            if len(findings)>=MAX_GENERATED_FINDINGS:
                finding_cap=True;return
            key=(row["path"],rule,line)
            if key not in seen:
                seen.add(key)
                findings.append(finding(row,rule,line,detail,method))
        # Marker match on all indexed text, including manifests. No matched value returned.
        for line,text in enumerate(source.splitlines(),1):
            if PRIVATE_MARKER.search(text):emit("private-key-marker",line,"Private-key header marker detected. Entire evidence value withheld.","text-marker")
        if row["language"]=="Python":
            if row["size_bytes"]<=MAX_PARSE_BYTES and python_signals(source,emit):python_parsed+=1
            else:
                python_skipped+=1;warnings.append("Python syntax or 256 KiB AST limit: "+row["path"])
        elif row["language"] in {"JavaScript","TypeScript"}:
            if row["size_bytes"]<=MAX_PARSE_BYTES:js_signals(source,emit);js_scanned+=1
            else:warnings.append("JavaScript/TypeScript 256 KiB analysis limit: "+row["path"])
        elif row["language"]!="Manifest":other_files+=1
        if row["language"]=="Manifest":
            items,omitted=dependencies(row)
            if items is not None:
                manifest_scanned+=1
                remaining=MAX_GENERATED_DEPENDENCIES-len(deps)
                if len(items)>remaining:
                    dependency_cap=True
                    manifest_omissions+=len(items)-remaining
                deps.extend(items[:remaining])
                manifest_omissions+=omitted
    findings.sort(key=lambda f:(PRIORITIES[f["severity"]],f["path"],f["line"],f["rule"]))
    deps.sort(key=lambda d:(d["ecosystem"],d["name"].lower(),d["path"],d["scope"],d["declaration"]))
    counts=Counter(f["severity"] for f in findings);cats=Counter(f["category"] for f in findings);rules=Counter(f["rule"] for f in findings)
    hotspots=defaultdict(lambda:{"findings":0,"high":0})
    for f in findings:
        h=hotspots[f["path"]];h["findings"]+=1;h["high"]+=int(f["severity"]=="high")
    top=sorted(({"path":path,**h} for path,h in hotspots.items()),key=lambda h:(-h["high"],-h["findings"],h["path"]))[:30]
    kind_counts=Counter(d["kind"] for d in deps)
    if finding_cap:warnings.append("Candidate generation capped at 20,000. Further candidates and totals may be incomplete.")
    if dependency_cap:warnings.append("Dependency generation capped at 20,000 declarations. Further declarations may be missing.")
    if manifest_omissions:warnings.append("Some manifest declarations were malformed, unsupported, or omitted by limits.")
    if len(findings)>MAX_FINDINGS:warnings.append("Finding list capped at 3,000. Aggregate totals include all generated candidates.")
    if len(deps)>MAX_DEPENDENCIES:warnings.append("Dependency declaration list capped at 3,000.")
    return {"method_version":"security-v1","advisory_status":"not_checked","metrics":{
        "indexed_files":len(rows),"python_parsed":python_parsed,"python_skipped":python_skipped,"js_scanned":js_scanned,"other_source_files":other_files,
        "manifest_scanned":manifest_scanned,"manifest_omissions":manifest_omissions,
        "finding_count":len(findings),"returned_findings":min(len(findings),MAX_FINDINGS),"high_count":counts["high"],
        "secret_candidates":cats["Secrets"],"files_flagged":len(hotspots),"dependency_count":len(deps),"returned_dependencies":min(len(deps),MAX_DEPENDENCIES),
        "exact_declarations":kind_counts["exact"],"range_declarations":kind_counts["range"],"other_declarations":kind_counts["other"]+kind_counts["unspecified"]},
        "severity_counts":{k:counts[k] for k in PRIORITIES},"category_counts":[{"name":k,"count":v} for k,v in sorted(cats.items(),key=lambda p:(-p[1],p[0]))],
        "rules":[{"id":k,"title":r[0],"category":r[1],"severity":r[2],"count":rules[k]} for k,r in RULES.items()],
        "findings":findings[:MAX_FINDINGS],"hotspots":top,"dependencies":deps[:MAX_DEPENDENCIES],"warnings":warnings[:100],"warning_count":len(warnings),
        "limitations":[
            "Static candidates are not confirmed vulnerabilities. Priority is a fixed review triage label, not CVSS or an exploit probability.",
            "No source excerpt or matched secret value is returned by this report. Existing source indexing and repository browsing still store and display original source locally; do not import live secrets.",
            "Python uses AST with approximate explicit-import alias resolution, not scope-aware type resolution or interprocedural taint analysis. Dynamic calls, alternate APIs and indirect data flow may be missed.",
            "JS/TS uses lightweight text heuristics, not a complete parser; template interpolation, regex literals and aliasing can cause omissions or false positives. Other indexed languages have private-key marker checks only.",
            "Dependency inventory recognizes package.json, requirements.txt and PEP 621 pyproject.toml declarations. Exact declarations are not installed/resolved versions. No lockfile, transitive dependency, advisory/CVE or license verification is performed.",
            "Excluded files (.env, key files and similar), unindexed or oversized files, unrecognized manifests and Git history are outside this scan. A zero-result scan does not establish security.",
            "Generation caps: 20,000 review candidates, 20,000 dependency declarations and 5,000 declarations per manifest. Response lists cap at 3,000 each; warnings report omissions.",
            "No project code, dependency installer, network requests, credentials validation or exploitation is executed. Source and database are not modified by this endpoint.",
        ]}

def analyze_repository(repo_id):
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        header=db.execute("SELECT r.id,r.name,s.scanned_at,s.summary FROM repositories r LEFT JOIN repo_snapshots s ON s.repository_id=r.id WHERE r.id=?",(repo_id,)).fetchone()
        if header is None:return None
        if header["scanned_at"] is None:return {"indexed":False}
        rows=db.execute("SELECT id,path,language,size_bytes,content FROM source_files WHERE repository_id=? ORDER BY path",(repo_id,)).fetchall()
        summary=json.loads(header["summary"])
        report=analyze_rows(rows)
    return {**report,"indexed":True,"repository_id":repo_id,"repository_name":header["name"],"scanned_at":header["scanned_at"],"index_warnings":summary.get("warnings",[]),"skipped":summary.get("skipped",{})}

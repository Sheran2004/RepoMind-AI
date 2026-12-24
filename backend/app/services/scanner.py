"""Bounded, read-only repository indexer. No extraction or execution."""
import ast
from collections import Counter
from io import BytesIO
import json
import posixpath
from pathlib import PurePosixPath
import re
import stat
from zipfile import BadZipFile, ZipFile, LargeZipFile

MAX_ARCHIVE_BYTES = 15 * 1024 * 1024
MAX_FILES = 2000
MAX_TOTAL_UNCOMPRESSED = 30 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024
MAX_FINDINGS = 300
MAX_ITEMS_PER_FILE = 1000
MAX_INDEX_ITEMS = 15000
MAX_EDGES = 20000
MAX_PARSE_BYTES = 256 * 1024
EXTENSIONS = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java", ".go": "Go", ".rs": "Rust",
    ".php": "PHP", ".cs": "C#", ".c": "C", ".cpp": "C++", ".h": "C/C++",
    ".css": "CSS", ".html": "HTML", ".sql": "SQL",
}
MANIFESTS = {"package.json", "requirements.txt", "pyproject.toml", "pipfile", "go.mod", "cargo.toml", "pom.xml", "composer.json"}
IGNORE_PARTS = {"node_modules", "venv", ".venv", "dist", "build", ".git", "coverage", "__pycache__", ".next", ".idea", ".vscode"}
RULES = [(re.compile(r"\b(?:TODO|FIXME)\b", re.I), "info", "Maintenance marker (TODO/FIXME)"),
         (re.compile(r"\beval\s*\("), "warning", "Dynamic eval() call: review untrusted input")]
JS_EXTS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
JS_IMPORT = re.compile(r"""(?:\b(?:import|export)\s+[^;\n]*?\sfrom\s*|\bimport\s*|\b(?:require|import)\s*\(\s*)['"]([^'"\n]+)['"]""")
JS_SYMBOL = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:(class|function)\s+([\w$]+)|(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(?:function\b|(?:\([^\n]*?\)|[\w$]+)\s*=>))", re.M)


def sensitive(path):
    for part in PurePosixPath(path).parts:
        low = part.lower()
        if low in {".npmrc", ".pypirc", "credentials.json", "secrets.json", "id_rsa", "id_ed25519"} or low.startswith(".env") or low.endswith((".pem", ".key", ".p12", ".pfx")):
            return True
    return False


def parse_python(source):
    symbols, imports = [], []
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return symbols, imports, "Python syntax could not be parsed"
    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope = []
        def visit_ClassDef(self, node):
            if len(symbols) < MAX_ITEMS_PER_FILE:
                symbols.append({"name": ".".join([s[0] for s in self.scope] + [node.name]), "kind": "class", "line": node.lineno})
            self.scope.append((node.name, "class"))
            self.generic_visit(node)
            self.scope.pop()
        def visit_FunctionDef(self, node):
            kind = "method" if self.scope and self.scope[-1][1] == "class" else "function"
            if len(symbols) < MAX_ITEMS_PER_FILE:
                symbols.append({"name": ".".join([s[0] for s in self.scope] + [node.name]), "kind": kind, "line": node.lineno})
            self.scope.append((node.name, "function"))
            self.generic_visit(node)
            self.scope.pop()
        visit_AsyncFunctionDef = visit_FunctionDef
        def visit_Import(self, node):
            for alias in node.names:
                if len(imports) < MAX_ITEMS_PER_FILE:
                    imports.append({"specifier": alias.name, "module": alias.name, "level": 0, "names": [], "line": node.lineno})
        def visit_ImportFrom(self, node):
            if len(imports) < MAX_ITEMS_PER_FILE:
                imports.append({"specifier": "." * node.level + (node.module or ""), "module": node.module or "", "level": node.level, "names": [a.name for a in node.names][:100], "line": node.lineno})
    try:
        Visitor().visit(tree)
    except RecursionError:
        return [], [], "Python AST nesting exceeds analysis limit"
    return symbols, imports, None


def parse_js(source):
    # Preserve newlines for line evidence; deliberately heuristic, not a JS parser.
    cleaned = re.sub(r"/\*[\s\S]*?\*/", lambda m: "".join("\n" if c == "\n" else " " for c in m.group()), source)
    cleaned = re.sub(r"(?m)^\s*//[^\n]*", lambda m: "".join("\n" if c == "\n" else " " for c in m.group()), cleaned)
    from bisect import bisect_right
    newlines = [m.start() for m in re.finditer("\n", cleaned)]
    symbols, imports = [], []
    for m in JS_SYMBOL.finditer(cleaned):
        if len(symbols) >= MAX_ITEMS_PER_FILE: break
        at = m.start(1) if m.group(1) else m.start(3)
        symbols.append({"name": m.group(2) or m.group(3), "kind": "class" if m.group(1) == "class" else "function", "line": bisect_right(newlines, at)+1})
    for m in JS_IMPORT.finditer(cleaned):
        if len(imports) >= MAX_ITEMS_PER_FILE: break
        imports.append({"specifier": m.group(1), "line": bisect_right(newlines, m.start(1))+1})
    return symbols, imports, None


def python_target(file_path, imp, paths):
    folder = posixpath.dirname(file_path)
    module = imp["module"].replace(".", "/")
    def candidates(stem):
        return [stem + ".py", stem + "/__init__.py"] if stem else ["__init__.py"]
    roots = []
    if imp["level"]:
        root = folder
        for _ in range(imp["level"]-1):
            if not root: return []
            root = posixpath.dirname(root)
        roots = [posixpath.join(root, module).rstrip("/")]
    else:
        # Try source root, common src layout, and ancestor package folders.
        prefixes = ["", "src"]
        parent = folder
        while parent:
            prefixes.extend([parent, posixpath.join(parent, "src")])
            parent = posixpath.dirname(parent)
        roots = [posixpath.join(p, module) for p in dict.fromkeys(prefixes)]
    for root in roots:
        targets = []
        for name in imp["names"]:
            if name != "*":
                targets.extend(p for p in candidates(posixpath.join(root, name)) if p in paths)
        targets.extend(p for p in candidates(root) if p in paths)
        if targets: return list(dict.fromkeys(targets))
    return []


def js_target(file_path, spec, paths):
    if not spec.startswith(("./", "../")): return []
    base = posixpath.normpath(posixpath.join(posixpath.dirname(file_path), spec))
    if base == ".." or base.startswith("../"): return []
    choices = [base, *(base + ext for ext in JS_EXTS), *(posixpath.join(base, "index" + ext) for ext in JS_EXTS)]
    # TS projects often import .js paths that compile from .ts.
    if base.endswith((".js", ".jsx", ".mjs", ".cjs")): choices.extend([base.rsplit(".", 1)[0] + ext for ext in (".ts", ".tsx")])
    return [next(p for p in choices if p in paths)] if any(p in paths for p in choices) else []


def detect_frameworks(files):
    evidence = {}
    js = {"react":"React", "next":"Next.js", "express":"Express", "vue":"Vue", "vite":"Vite", "@angular/core":"Angular", "@nestjs/core":"NestJS", "svelte":"Svelte"}
    py = {"fastapi":"FastAPI", "flask":"Flask", "django":"Django", "streamlit":"Streamlit", "sqlalchemy":"SQLAlchemy"}
    for f in files:
        basename = PurePosixPath(f["path"]).name.lower()
        content = f["content"]
        if basename == "package.json":
            try:
                obj = json.loads(content)
                if not isinstance(obj, dict): continue
                deps = set()
                for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                    if isinstance(obj.get(key), dict): deps.update(obj[key])
                for pkg, label in js.items():
                    if pkg in deps: evidence.setdefault(label, f["path"])
            except (ValueError, RecursionError): pass
        if basename in {"requirements.txt", "pyproject.toml", "pipfile"}:
            for pkg, label in py.items():
                if re.search(r"(?i)(?<![\w.-])" + re.escape(pkg) + r"(?![\w.-])", content):
                    evidence.setdefault(label, f["path"])
        if f["language"] == "Python":
            for imp in f["imports"]:
                pkg = imp["module"].split(".")[0]
                if not imp["level"] and pkg in py: evidence.setdefault(py[pkg], f["path"])
    return [{"name": name, "evidence": evidence[name]} for name in sorted(evidence)]


def scan_archive(content: bytes, strip_root=False) -> dict:
    if len(content) > MAX_ARCHIVE_BYTES: raise ValueError("ZIP exceeds 15 MiB upload limit")
    try: archive = ZipFile(BytesIO(content))
    except (BadZipFile, LargeZipFile) as exc: raise ValueError("Uploaded file is not a valid ZIP archive") from exc
    languages, files, findings, warnings = Counter(), [], [], []
    seen = set()
    indexed_items = 0
    capped = False
    skipped = Counter()
    try:
        entries = archive.infolist()
        if len(entries) > MAX_FILES: raise ValueError("ZIP contains too many entries (max 2,000)")
        if sum(i.file_size for i in entries) > MAX_TOTAL_UNCOMPRESSED: raise ValueError("ZIP uncompressed size exceeds 30 MiB")
        for item in entries:
            if item.is_dir(): continue
            name = item.filename.replace("\\", "/")
            path = PurePosixPath(name)
            if name.startswith("/") or ".." in path.parts or ":" in name or not path.parts or "\x00" in name:
                raise ValueError("ZIP contains an unsafe file path")
            if item.flag_bits & 1: raise ValueError("Encrypted ZIP files are not supported")
            if stat.S_ISLNK(item.external_attr >> 16): skipped["symlink"] += 1; continue
            if strip_root and len(path.parts) > 1: path = PurePosixPath(*path.parts[1:])
            name = path.as_posix()
            if len(name) > 700: skipped["long path"] += 1; continue
            if name in seen: raise ValueError("ZIP contains duplicate file paths")
            seen.add(name)
            if any(p.lower() in IGNORE_PARTS for p in path.parts) or sensitive(name): skipped["excluded"] += 1; continue
            language = EXTENSIONS.get(path.suffix.lower())
            manifest = path.name.lower() in MANIFESTS
            if not language and not manifest: skipped["unsupported"] += 1; continue
            if item.file_size > MAX_FILE_BYTES: skipped["large file"] += 1; continue
            try:
                with archive.open(item) as stream: raw = stream.read(MAX_FILE_BYTES + 1)
                if len(raw) > MAX_FILE_BYTES or b"\x00" in raw: skipped["binary or large"] += 1; continue
                source = raw.decode("utf-8-sig")
            except UnicodeDecodeError: skipped["non UTF-8"] += 1; continue
            except (OSError, BadZipFile, RuntimeError, NotImplementedError) as exc: raise ValueError("ZIP contains an unreadable file") from exc
            lines = source.splitlines()
            symbols, imports, warning = ([], [], None)
            if language in {"Python", "JavaScript", "TypeScript"}:
                if len(raw) > MAX_PARSE_BYTES:
                    warning = "Source saved, structural parsing skipped above 256 KiB"
                elif indexed_items >= MAX_INDEX_ITEMS:
                    capped = True
                else:
                    if language == "Python": symbols, imports, warning = parse_python(source)
                    else: symbols, imports, warning = parse_js(source)
                    remaining = MAX_INDEX_ITEMS-indexed_items
                    capped = capped or len(symbols)+len(imports)>remaining
                    symbols = symbols[:remaining]
                    imports = imports[:remaining-len(symbols)]
                    indexed_items += len(symbols)+len(imports)
            if warning: warnings.append(f"{name}: {warning}")
            files.append({"path": name, "language": language or "Manifest", "line_count": len(lines), "size_bytes": len(raw), "content": source, "symbols": symbols, "imports": imports})
            if not language: continue
            languages[language] += 1
            if len(lines) > 500 and len(findings) < MAX_FINDINGS:
                findings.append({"path":name,"line":1,"severity":"warning","message":"Large source file (>500 lines): consider reviewing complexity"})
            for index, line in enumerate(lines, 1):
                if len(findings) >= MAX_FINDINGS: break
                for pattern, severity, message in RULES:
                    if pattern.search(line):
                        findings.append({"path":name,"line":index,"severity":severity,"message":message}); break
    finally: archive.close()
    paths = {f["path"] for f in files}
    dependencies = []
    for f in files:
        for imp in f["imports"]:
            targets = python_target(f["path"], imp, paths) if f["language"] == "Python" else js_target(f["path"], imp["specifier"], paths)
            targets = targets[:20]
            available = MAX_EDGES-len(dependencies)
            if len(targets) > available:
                capped = True
                targets = targets[:available]
            imp["targets"] = targets
            imp["status"] = "resolved" if targets else "unresolved/local" if imp["specifier"].startswith(".") else "external/unresolved"
            for t in targets:
                if f["path"] != t: dependencies.append({"source":f["path"], "target":t, "specifier":imp["specifier"],"line":imp["line"]})
    if capped: warnings.append("Structural index reached a safety limit; symbols/imports/dependencies may be incomplete")
    frameworks = detect_frameworks(files)
    return {"file_count": sum(languages.values()), "line_count": sum(f["line_count"] for f in files if f["language"] != "Manifest"),
            "language_counts":dict(languages), "findings":findings, "files":files, "frameworks":frameworks, "dependencies":dependencies,
            "symbol_count":sum(len(f["symbols"]) for f in files), "import_count":sum(len(f["imports"]) for f in files),
            "skipped":dict(skipped), "warnings":warnings[:100], "finding_limit_reached":len(findings)>=MAX_FINDINGS}

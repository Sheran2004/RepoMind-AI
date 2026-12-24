"""SQLite repository store; compatible with Phase 1 SQLAlchemy-created tables."""
from contextlib import closing
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("REPOMIND_DB_PATH", str(PROJECT_ROOT / "storage" / "repomind.db")))
LEGACY_PATH = PROJECT_ROOT.parent / "storage" / "repomind.db"
# Cloud requests set this explicitly. The local mode uses its original database.
SCOPED_DB: ContextVar[Path | None] = ContextVar("repomind_scoped_db", default=None)

SCHEMA = """
CREATE TABLE IF NOT EXISTS repositories (
    id INTEGER PRIMARY KEY, name VARCHAR(180) NOT NULL, file_count INTEGER NOT NULL,
    line_count INTEGER NOT NULL, language_counts JSON NOT NULL, created_at DATETIME NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY, repository_id INTEGER NOT NULL REFERENCES repositories(id),
    path VARCHAR(700) NOT NULL, line INTEGER NOT NULL, severity VARCHAR(20) NOT NULL, message VARCHAR(350) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_findings_repository_id ON findings(repository_id);
CREATE TABLE IF NOT EXISTS repo_snapshots (
    repository_id INTEGER PRIMARY KEY REFERENCES repositories(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL, source_url TEXT, scanned_at TEXT NOT NULL, summary TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_files (
    id INTEGER PRIMARY KEY, repository_id INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    path TEXT NOT NULL, language TEXT NOT NULL, line_count INTEGER NOT NULL, size_bytes INTEGER NOT NULL,
    content TEXT NOT NULL, symbols TEXT NOT NULL, imports TEXT NOT NULL,
    UNIQUE(repository_id, path)
);
CREATE INDEX IF NOT EXISTS ix_source_files_repo ON source_files(repository_id);
"""

def now():
    return datetime.now(timezone.utc).isoformat()

def initialize():
    scoped = SCOPED_DB.get()
    path = scoped if scoped is not None else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    # Phase 1's parents[3] pointed OUTSIDE the project. Preserve its original
    # data by copying it once, never editing/deleting that legacy file.
    if scoped is None and "REPOMIND_DB_PATH" not in os.environ and not DB_PATH.exists() and LEGACY_PATH.is_file():
        with closing(sqlite3.connect(f"{LEGACY_PATH.resolve().as_uri()}?mode=ro", uri=True)) as old:
            tables = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if {"repositories", "findings"} <= tables:
                with closing(sqlite3.connect(DB_PATH)) as new: old.backup(new)
    with closing(connect()) as db:
        db.executescript(SCHEMA)

def connect():
    scoped = SCOPED_DB.get()
    db = sqlite3.connect(scoped if scoped is not None else DB_PATH, timeout=20)
    if scoped is not None:
        # Bound growth per temporary cloud database (default page size 4096).
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={24 * 1024 * 1024 // page_size}")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def encode(data):
    return json.dumps(data, ensure_ascii=False)

def serialize(row):
    out = dict(row)
    out["language_counts"] = json.loads(out["language_counts"])
    out["indexed"] = out["source_type"] is not None
    out["source_type"] = out["source_type"] or "legacy"
    if out.get("created_at"):
        try:
            dt = datetime.fromisoformat(out["created_at"])
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            out["created_at"] = dt.isoformat()
        except ValueError: pass
    summary = json.loads(out.pop("summary") or "{}")
    out.update(summary)
    return out

BASE = """SELECT r.*, s.source_type, s.source_url, s.scanned_at, s.summary,
   (SELECT COUNT(*) FROM findings f WHERE f.repository_id=r.id) AS finding_count
   FROM repositories r LEFT JOIN repo_snapshots s ON s.repository_id=r.id"""

def list_repositories():
    with closing(connect()) as db:
        return [serialize(row) for row in db.execute(BASE + " ORDER BY r.id DESC")]

def get_repository(repo_id):
    with closing(connect()) as db:
        row = db.execute(BASE + " WHERE r.id=?", (repo_id,)).fetchone()
        if row is None: return None
        out = serialize(row)
        out["findings"] = [dict(r) for r in db.execute("SELECT id,path,line,severity,message FROM findings WHERE repository_id=? ORDER BY id", (repo_id,))]
        return out

def save_scan(name, data, source_type, source_url=None, repo_id=None):
    summary = {k: data[k] for k in ("frameworks", "symbol_count", "import_count", "skipped", "warnings", "finding_limit_reached")}
    summary["dependency_count"] = len(data["dependencies"])
    summary["indexed_file_count"] = len(data["files"])
    params = (name, data["file_count"], data["line_count"], encode(data["language_counts"]))
    with closing(connect()) as db, db:
        if repo_id is None:
            repo_id = db.execute("INSERT INTO repositories(name,file_count,line_count,language_counts,created_at) VALUES(?,?,?,?,?)", (*params, now())).lastrowid
        else:
            changed = db.execute("UPDATE repositories SET name=?,file_count=?,line_count=?,language_counts=? WHERE id=?", (*params, repo_id))
            if not changed.rowcount: raise KeyError(repo_id)
        db.execute("DELETE FROM findings WHERE repository_id=?", (repo_id,))
        db.execute("DELETE FROM source_files WHERE repository_id=?", (repo_id,))
        db.execute("DELETE FROM repo_snapshots WHERE repository_id=?", (repo_id,))
        db.execute("INSERT INTO repo_snapshots VALUES(?,?,?,?,?)", (repo_id,source_type,source_url,now(),encode(summary)))
        db.executemany("INSERT INTO findings(repository_id,path,line,severity,message) VALUES(?,?,?,?,?)",
                       [(repo_id, f["path"],f["line"],f["severity"],f["message"]) for f in data["findings"]])
        db.executemany("INSERT INTO source_files(repository_id,path,language,line_count,size_bytes,content,symbols,imports) VALUES(?,?,?,?,?,?,?,?)",
                       [(repo_id, f["path"],f["language"],f["line_count"],f["size_bytes"],f["content"],encode(f["symbols"]),encode(f["imports"])) for f in data["files"]])
    return get_repository(repo_id)

def get_files(repo_id):
    with closing(connect()) as db:
        return [dict(r) for r in db.execute("SELECT id,path,language,line_count,size_bytes FROM source_files WHERE repository_id=? ORDER BY path", (repo_id,))]

def get_file(repo_id, file_id):
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM source_files WHERE repository_id=? AND id=?", (repo_id,file_id)).fetchone()
        if row is None: return None
        out = dict(row)
        for key in ("symbols","imports"): out[key] = json.loads(out[key])
        return out

def get_dependencies(repo_id, offset, limit):
    result = []
    total = 0
    with closing(connect()) as db:
        for row in db.execute("SELECT path,imports FROM source_files WHERE repository_id=? ORDER BY path", (repo_id,)):
            for imp in json.loads(row["imports"]):
                for target in imp["targets"]:
                    if target == row["path"]: continue
                    if offset <= total < offset+limit:
                        result.append({"source":row["path"],"target":target,"line":imp["line"],"specifier":imp["specifier"]})
                    total += 1
    return {"items":result, "total":total, "offset":offset, "limit":limit}

def delete_repository(repo_id):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM findings WHERE repository_id=?", (repo_id,))
        return bool(db.execute("DELETE FROM repositories WHERE id=?", (repo_id,)).rowcount)

"""Create a private consistent SQLite backup without changing the live database."""
import argparse
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/"storage"/"repomind.db"

def backup(src,dest):
    src=src.expanduser().resolve()
    dest=dest.expanduser().resolve()
    if not src.is_file():raise ValueError("Source database does not exist. Launch RepoMind first.")
    if src==dest:raise ValueError("Backup destination must differ from database.")
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation prevents replacing an existing backup.
    fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True,timeout=30)) as source,closing(sqlite3.connect(dest,timeout=30)) as target:
            source.backup(target)
            check=target.execute("PRAGMA integrity_check").fetchone()[0]
            if check!="ok":raise ValueError("Backup integrity check failed.")
            tables={r[0] for r in target.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "repositories" not in tables:raise ValueError("Not a RepoMind database.")
            counts={"repositories":target.execute("SELECT COUNT(*) FROM repositories").fetchone()[0]}
            if "research_records" in tables:counts["research_records"]=target.execute("SELECT COUNT(*) FROM research_records").fetchone()[0]
        return counts
    except BaseException:
        dest.unlink(missing_ok=True)
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=Path(os.environ.get("REPOMIND_DB_PATH",str(DEFAULT))))
    p.add_argument("--output",type=Path,default=ROOT/"backups"/("repomind-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".db"))
    a=p.parse_args()
    try:
        counts=backup(a.source,a.output)
        print(f"Backup stored locally: {a.output.resolve()}")
        print("Integrity check: ok")
        for k,v in counts.items():print(f"{k}: {v}")
        print("Contains private indexed source and research records. Do not commit or share the database.")
    except (ValueError,OSError,sqlite3.Error) as e:p.error(str(e))
if __name__=="__main__":main()

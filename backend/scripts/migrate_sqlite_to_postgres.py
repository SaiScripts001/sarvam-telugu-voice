"""Copy existing SQLite data to PostgreSQL (DATABASE_URL). Idempotent: ON CONFLICT DO NOTHING.
Usage: DATABASE_URL=postgres://... python backend/scripts/migrate_sqlite_to_postgres.py [sqlite_path]
Media: upload ANVAYA_MEDIA_DIR files to S3 separately (aws s3 sync) — see docs/STORAGE.md.
"""
import os, sqlite3, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ANVAYA_DB_PATH", sys.argv[1] if len(sys.argv)>1 else "backend/data/anvaya.db")
from app.services import db, p0
src=sqlite3.connect(db.sqlite_path()); src.row_factory=sqlite3.Row
tables=[r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
dst=db.connect(); p0.init(dst)
# ensure ai/research tables exist by importing their init via connect side-effects is not guaranteed; create if present in src only after app init
for t in tables:
    cols=[r[1] for r in src.execute(f"PRAGMA table_info({t})")]
    rows=src.execute(f"SELECT * FROM {t}").fetchall(); n=0
    for row in rows:
        try:
            dst.execute(f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?'*len(cols))}) ON CONFLICT DO NOTHING" if db.backend_name()=="postgres" else f"INSERT OR IGNORE INTO {t} VALUES({','.join('?'*len(cols))})", tuple(row[c] for c in cols)); n+=1
        except Exception as e: print(t,"skip",e); dst.rollback()
    dst.commit(); print(t,n,"rows")
print("done ->",db.backend_name())

"""Database abstraction: PostgreSQL via DATABASE_URL, SQLite local fallback.
Existing code uses sqlite-style ? placeholders and dict rows; wrapper translates.
"""
import os, re, sqlite3
from pathlib import Path

def database_url(): return os.environ.get("DATABASE_URL","").strip()
def backend_name(): return "postgres" if database_url().startswith(("postgres://","postgresql://")) else "sqlite"
def sqlite_path():
    p=Path(os.environ.get("ANVAYA_DB_PATH") or Path(__file__).resolve().parents[2]/"data"/"anvaya.db")
    p.parent.mkdir(parents=True,exist_ok=True); return p

class Row(dict):
    __getattr__=dict.get
class Cursor:
    def __init__(self,cur,pg): self._c=cur; self._pg=pg
    @property
    def rowcount(self): return self._c.rowcount
    def fetchone(self):
        r=self._c.fetchone(); return Row(r) if r is not None else None
    def fetchall(self): return [Row(r) for r in self._c.fetchall()]
    def __iter__(self): return iter(self.fetchall())

def _translate(sql):
    sql=sql.replace("?","%s")
    sql=re.sub(r"INSERT OR IGNORE INTO (\w+)",r"INSERT INTO \1",sql,flags=re.I)
    if re.search(r"INSERT OR IGNORE",sql,re.I): pass
    # handled below via flag in execute
    sql=re.sub(r"INSERT OR REPLACE INTO memory_shares VALUES\(%s,%s,%s,%s,NULL\)",
      "INSERT INTO memory_shares VALUES(%s,%s,%s,%s,NULL) ON CONFLICT(memory_id,member_id) DO UPDATE SET granted_by=EXCLUDED.granted_by,created_at=EXCLUDED.created_at,revoked_at=NULL",sql,flags=re.I)
    return sql

class Conn:
    def __init__(self,raw,pg): self._raw=raw; self._pg=pg
    def execute(self,sql,params=()):
        if not self._pg: return Cursor(self._raw.execute(sql,params),False)
        ignore=bool(re.search(r"INSERT OR IGNORE",sql,re.I))
        s=_translate(sql)
        if ignore and "ON CONFLICT" not in s.upper(): s=s.rstrip().rstrip(";")+" ON CONFLICT DO NOTHING"
        cur=self._raw.cursor(); cur.execute(s,tuple(params)); return Cursor(cur,True)
    def executescript(self,script):
        for stmt in [x.strip() for x in script.split(";") if x.strip()]:
            self.execute(stmt)
    def commit(self): self._raw.commit()
    def rollback(self): self._raw.rollback()
    def close(self): self._raw.close()

def connect():
    if backend_name()=="postgres":
        try: import psycopg
        except ImportError as e: raise RuntimeError("DATABASE_URL set but psycopg not installed; pip install -r backend/requirements.txt") from e
        from psycopg.rows import dict_row
        raw=psycopg.connect(database_url(),row_factory=dict_row,connect_timeout=int(os.environ.get("ANVAYA_DB_CONNECT_TIMEOUT","10")))
        return Conn(raw,True)
    raw=sqlite3.connect(sqlite_path()); raw.row_factory=sqlite3.Row
    raw.execute("PRAGMA foreign_keys=ON"); raw.execute("PRAGMA journal_mode=WAL"); raw.execute("PRAGMA busy_timeout=5000")
    return Conn(raw,False)

def status():
    try:
        c=connect(); c.execute("SELECT 1").fetchone(); c.close(); ok=True
    except Exception: ok=False
    return {"database":backend_name(),"database_ok":ok}

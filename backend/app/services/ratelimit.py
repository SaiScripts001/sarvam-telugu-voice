"""DB-backed sliding-window rate limiting (multi-instance safe).

Buckets are SHA-256 hashes — raw IPs/tokens never stored. Works on
SQLite and PostgreSQL via the existing db wrapper. Falls back to a
bounded in-memory window only if the database is unavailable, so a
DB outage never disables protection entirely.
"""
import hashlib, threading, time
from collections import defaultdict, deque
from app.services import db as _db

_lock = threading.Lock()
_mem = defaultdict(deque)
_MAX_BUCKETS = 4096

def _bucket(key): return hashlib.sha256(str(key).encode()).hexdigest()

def _ensure(c):
    c.execute("CREATE TABLE IF NOT EXISTS rate_limit_hits(bucket TEXT NOT NULL,hit_at DOUBLE PRECISION NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_rate_bucket_time ON rate_limit_hits(bucket,hit_at)")

def check(key, limit, window=60, now=None):
    """Record one hit; return (allowed, retry_after_seconds, remaining)."""
    if limit <= 0: return True, 0, limit
    now = time.time() if now is None else now
    b = _bucket(key)
    try:
        c = _db.connect(); _ensure(c)
        c.execute("DELETE FROM rate_limit_hits WHERE bucket=? AND hit_at<=?", (b, now-window))
        row = c.execute("SELECT COUNT(*) AS n, MIN(hit_at) AS oldest FROM rate_limit_hits WHERE bucket=?", (b,)).fetchone()
        n = int(row["n"]) if row else 0
        if n >= limit:
            oldest = float(row["oldest"]) if row and row["oldest"] is not None else now
            c.commit(); c.close()
            return False, max(1, int(oldest+window-now)+1), 0
        c.execute("INSERT INTO rate_limit_hits VALUES(?,?)", (b, now)); c.commit(); c.close()
        return True, 0, max(0, limit-n-1)
    except Exception:
        with _lock:
            if len(_mem) > _MAX_BUCKETS: _mem.clear()
            q = _mem[b]
            while q and now-q[0] >= window: q.popleft()
            if len(q) >= limit:
                return False, max(1, int(q[0]+window-now)+1), 0
            q.append(now); return True, 0, max(0, limit-len(q))

def reset():
    with _lock: _mem.clear()
    try:
        c=_db.connect(); _ensure(c); c.execute("DELETE FROM rate_limit_hits"); c.commit(); c.close()
    except Exception: pass

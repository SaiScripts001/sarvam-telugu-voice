# Anvaya Persistent Storage
Local dev (default): SQLite `ANVAYA_DB_PATH`, media `ANVAYA_MEDIA_DIR`. No credentials needed.
Production: set `DATABASE_URL=postgresql://...` (Render Postgres/Supabase/Neon) and S3-compatible storage `ANVAYA_S3_BUCKET`, optional `ANVAYA_S3_ENDPOINT`/`ANVAYA_S3_REGION`/`ANVAYA_S3_PREFIX`; AWS keys via host env/IAM only.
Migration: backup SQLite file first; run app once against Postgres to create schema, then `DATABASE_URL=... python backend/scripts/migrate_sqlite_to_postgres.py backend/data/anvaya.db`; sync media `aws s3 sync backend/data/media s3://$ANVAYA_S3_BUCKET/anvaya/media/`; verify counts + login + voice playback; keep SQLite backup until verified.
Backup: Postgres provider PITR/pg_dump daily; S3 versioning on. Restore: pg_restore to new DB, point DATABASE_URL, media from versioned bucket.
Failure recovery: DB/storage errors surface as 5xx, messages not faked; rollback by restoring previous DATABASE_URL/env. Render free filesystem is ephemeral — never rely on it.
Hardening: global per-IP rate limit `ANVAYA_GLOBAL_RATE_LIMIT_PER_MINUTE` (default 240), `/health` reports storage backend (no secrets), structured request logs without bodies/keys.

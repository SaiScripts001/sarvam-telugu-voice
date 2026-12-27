# Anvaya Pre-Deployment Checklist (2026-12-27)
No push/deploy/prod change done. Source: RELEASE-READINESS.md (191 tests).

## Ready?
YES for hackathon deploy after Sai approval. NOT production for real families yet (live key/2-device/push/Postgres proof pending, Render free ephemeral).

## Manual config (Sai, dashboard only — never chat/commit)
Render env:
- SARVAM_API_KEY (optional; else visitor own-key)
- ANVAYA_CORS_ORIGINS=https://saiscripts001.github.io
- ANVAYA_DEV_TESTING=0, ANVAYA_TOKEN_DAYS=30
- DATABASE_URL=postgresql://… (blank=SQLite ephemeral on free)
- ANVAYA_S3_BUCKET/ENDPOINT/REGION/PREFIX + AWS keys (blank=local media ephemeral)
- ANVAYA_VAPID_PUBLIC_KEY/PRIVATE_KEY/SUBJECT (generate once; blank=push history only)
- ANVAYA_DB_PATH=/tmp/anvaya.db, ANVAYA_MEDIA_DIR=/tmp/media (free plan)
Render: build `pip install -r backend/requirements.txt`, start `python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`, health /health, root blank.
Frontend: https://saiscripts001.github.io/sarvam-telugu-voice/frontend/?api=https://sarvam-telugu-voice.onrender.com

## Verified
- .env.example placeholders only, secret scan clean
- Local build-day2 is NOT a git repo; push must use clean publish folder, exclude backend/data/*.db, media, .env (GitHub .gitignore ec241ba covers)
- Migrations additive; backup/migrate docs/STORAGE.md + migrate script
- Startup blockers: none in code; risks = missing env (graceful fallbacks), Render free sleep/ephemeral, SW scope on Pages subpath to verify, new deps pywebpush/psycopg/boto3 in requirements (build must succeed)

## After approval steps
1. Clean push (secret scan same push, rollback ec241ba)
2. Render env set, auto-deploy, verify /health /p0/status
3. Pages frontend ?api= test, SW scope
4. Tomorrow live key + 2-device + push test

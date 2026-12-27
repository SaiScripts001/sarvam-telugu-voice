# Anvaya — Final Security + E2E Release Readiness (2026-12-27)

Scope: local `build-day2` (Phase 0+1+2, Anvi lantern, Family Intelligence,
Research/Agent, Voice Profile, Push, Postgres/S3 storage, hardening).
**No push/deploy done. Live Sarvam/Postgres/S3/VAPID NOT verified — no
credentials used. Mocked-provider tests are labelled as such below.**

## Test results (run this session)
- Backend full suite: **191 passed** (pytest, fresh venv, requirements +
  pytest/httpx; 1 deprecation warning). Includes E2E-style flows with two
  members + outsider: create→invite→join, text, voice send/playback
  byte-identical, Anvi chat/history, mic→/anvi/voice (mocked
  Saaras/Mayura/Bulbul), family retrieval/relationships, memory
  create/collection/delete/revoke, draft→confirm→send, research
  citations/PDF/DOCX (mocked search+provider), digest preview→approve,
  push subscribe/dedupe/recipient-only (mocked delivery), SQLite
  persistence across connections + Postgres SQL translation.
- Frontend: `node --check` OK (anvi3d.js, sw.js). No frontend test suite
  exists; mobile/desktop/console feel unverified on Sai's devices.
- Secret scan: clean (no key/token/private-key patterns; `.env.example`
  placeholders only). Local `backend/data/anvaya.db` exists in build dir
  (not a git repo here; root `.gitignore` on GitHub covers `*.db`, media,
  `.env` — verify before any push, never commit DB/media).

## Security verification
| Area | Status |
|---|---|
| Auth | ✅ Bearer tokens `secrets.token_urlsafe(32)`, SHA-256 hashed at rest, expiry (`ANVAYA_TOKEN_DAYS=30`), revoke on logout; invitations hashed, single-use, expiring, revocable |
| Family isolation | ✅ Recipient/message/memory queries scoped by family + sender/recipient; cross-family = 404 (tested) |
| Media | ✅ Permission-checked playback, `Cache-Control: private, no-store`; storage keys are server-generated UUID names (no path traversal) |
| Voice consent | ✅ Own-profile only, explicit consent, impersonation 403, disable/revoke/delete; sample audio + credentials never stored |
| API keys | ✅ Own-key session (server memory, TTL) or host env only; masked last-4; never in DB/source/logs (test asserts absence) |
| CORS | ✅ Explicit origins only (localhost dev + `ANVAYA_CORS_ORIGINS`), never `*` |
| Rate limits | ✅ Global per-IP 240/min (429, `/health` exempt) + Sarvam per-IP/daily + Free Preview allowance. In-memory → single instance only |
| Uploads | ✅ Voice MIME allowlist + 25 MB cap (voice profile 50 MB), body text capped |
| Research SSRF | ✅ Server fetches only fixed `html.duckduckgo.com`; result URLs are cited, never fetched. Sarvam base fixed `https://api.sarvam.ai` |
| Push subscriptions | ⚠️ HTTPS endpoint + keys validated, auth required, dead subs auto-revoked — but endpoint host is user-supplied, so an authenticated user could point push POSTs at an internal HTTPS service (SSRF-lite). Mitigate before public launch: allowlist known push hosts (FCM/Mozilla/Apple/WNS) |
| Logs/errors | ✅ Request log = method/path/status/ms only; polished errors, no raw exception/key/body leakage found |
| Headers | ⚠️ `nosniff` + `Referrer-Policy` set; no HSTS/CSP (Pages/Render terminate TLS; add CSP when frontend is split) |
| Tokens in browser | ⚠️ Family token in localStorage (XSS would expose it); HttpOnly cookie is the production fix |

## Production env vars (host dashboard only, never commit)
- Sarvam: `SARVAM_API_KEY` (optional server key; else visitor own-key)
- DB: `DATABASE_URL=postgresql://…` (blank = local SQLite `ANVAYA_DB_PATH`)
- Media: `ANVAYA_S3_BUCKET`, `ANVAYA_S3_ENDPOINT`, `ANVAYA_S3_REGION`,
  `ANVAYA_S3_PREFIX`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
  (blank = local `ANVAYA_MEDIA_DIR`)
- Push: `ANVAYA_VAPID_PUBLIC_KEY`, `ANVAYA_VAPID_PRIVATE_KEY`,
  `ANVAYA_VAPID_SUBJECT=mailto:…`
- Security/CORS: `ANVAYA_CORS_ORIGINS=https://saiscripts001.github.io`,
  `ANVAYA_TOKEN_DAYS=30`, `ANVAYA_DEV_TESTING=0`,
  `ANVAYA_GLOBAL_RATE_LIMIT_PER_MINUTE=240`,
  `ANVAYA_RATE_LIMIT_PER_MINUTE=30`, `ANVAYA_DAILY_SARVAM_LIMIT=300`
- Frontend: open with `?api=https://sarvam-telugu-voice.onrender.com`
- Render: build `pip install -r backend/requirements.txt`, start
  `python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`,
  health `/health` (reports db/storage backend, no secrets).
  Migrations/backup/restore: `docs/STORAGE.md` +
  `backend/scripts/migrate_sqlite_to_postgres.py`.

## Critical blockers before real families (not hackathon demo)
1. Live proof pending: Sai's Sarvam key (AI/voice/cloning), 2-device
   family test, live push (VAPID + phone), live Postgres/S3.
2. Render free = ephemeral disk → data loss on restart/redeploy until
   Postgres+S3 (or paid disk) configured.
3. Push endpoint allowlist (SSRF-lite above) + HttpOnly cookie tokens.
4. Digest scheduler is run-due endpoint, not a real cron yet.

## Exact remaining manual steps (Sai)
1. Approve push of Phase 1+2+Anvi+notifications+storage to GitHub
   (secret scan + `.gitignore` re-check in same push; rollback `ec241ba`).
2. Render env: set vars above (key/VAPID/Postgres/S3 in dashboard only).
3. Run migration script + media sync if moving existing data.
4. Verify `/health`, `/p0/status`, Pages frontend `?api=…`, service
   worker scope on Pages subpath.
5. Tomorrow: manual voice + 2-device + push test with real key.

Verdict: **READY TO DEPLOY (hackathon) after Sai approval; NOT yet
production for real families** until blockers 1–3 are closed.

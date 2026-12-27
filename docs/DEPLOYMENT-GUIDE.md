# Anvaya Deployment Guide (P0 real family messages)

Inspected from actual code in `build-day2/` on 2026-12-27. No code was changed for this guide.

## Answers first

1. **Database:** SQLite file. Code: `backend/app/services/p0.py` (`sqlite3`, WAL mode).
2. **Family records/messages:** tables `families`, `members`, `tokens` (hashed), `invitations` (hashed), `messages` in the SQLite file at `ANVAYA_DB_PATH`, default `backend/data/anvaya.db`.
3. **Original voice recordings:** files on backend disk at `ANVAYA_MEDIA_DIR`, default `backend/data/media`. Served only to sender/recipient with a valid token.
4. **Survive restart/redeploy?** Restart: yes, if same disk. Redeploy: **only if the host gives a persistent disk/volume and `ANVAYA_DB_PATH` + `ANVAYA_MEDIA_DIR` point inside it.** On hosts with ephemeral filesystem (free tiers without disk), data is lost on redeploy/restart. This is the #1 deployment requirement.
5. **Compatible hosting:** any host running Python/FastAPI over HTTPS **with persistent disk**: Render (paid persistent disk), Railway (volume), Fly.io (volume), or a small VPS (Hetzner/DigitalOcean/etc.). GitHub Pages alone cannot run the backend — it can only host the frontend.
6. **Environment variables (exact names from code):**
   - `SARVAM_API_KEY` — optional server key (or visitor connects own key in app).
   - `ANVAYA_DB_PATH` — e.g. `/data/anvaya.db` on host.
   - `ANVAYA_MEDIA_DIR` — e.g. `/data/media`.
   - `ANVAYA_CORS_ORIGINS` — comma-separated frontend origins.
   - `ANVAYA_TOKEN_DAYS` — default `30`.
   - Optional: `ANVAYA_RATE_LIMIT_PER_MINUTE=30`, `ANVAYA_DAILY_SARVAM_LIMIT=300`, `ANVAYA_FREE_PREVIEW_LIMIT=20`, `ANVAYA_ACCESS_SESSION_TTL_SECONDS=7200`, `ANVAYA_DEV_TESTING=0` (keep 0 public).
7. **CORS exact:** origin only, no path, no trailing slash. Example: `ANVAYA_CORS_ORIGINS=https://saiscripts001.github.io`. Multiple: comma-separated. Localhost origins (3000/5173/5500/8000/8080) are already allowed in code.
8. **Frontend API URL exact:** open frontend with `?api=https://<your-backend-host>` — HTTPS required for non-localhost (code rejects plain http except 127.0.0.1/localhost). Example: `https://saiscripts001.github.io/sarvam-telugu-voice/?api=https://anvaya-api.example.com`. Note: current GitHub Pages page is the older demo build; the P0 panel is in the current main build frontend, so deploy current `frontend/` (or update Pages) before testing.
9. **Sarvam key secure:** set `SARVAM_API_KEY` only in host environment settings (or local `.env` in `build-day2/` root — code loads that file; never commit it, never paste in chat/frontend). Or skip server key and each visitor connects their own key in the app (session memory only). Warning: a server key means anyone using your backend can spend your quota — rate limits exist, but for public use prefer visitor keys.
10. **Two-device test:** steps below.

## Local test first (Windows, beginner)

Open PowerShell:

```powershell
cd anvaya\build-day2\backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..
$env:ANVAYA_CORS_ORIGINS="http://127.0.0.1:8080"
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Second PowerShell window:

```powershell
cd anvaya\build-day2\frontend
python -m http.server 8080
```

Open `http://127.0.0.1:8080` (local default API is `http://127.0.0.1:8000` automatically).
Health check: open `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/p0/status`.
Expected `/p0/status`: `{"real_family":true,"demo":false,"storage":"sqlite+local-media","sarvam_configured":true/false}`.

Optional local server key: copy `.env.example` to `.env` in `build-day2\` root and fill `SARVAM_API_KEY=` yourself. Never commit `.env`.

## Deploy backend (example pattern, any persistent-disk host)

- Root/working directory: `backend/` (contains `requirements.txt`, `app/main.py`).
- Build command: `pip install -r requirements.txt`
- Start command: `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  (Code does not read `PORT` itself; the shell/host must expand `$PORT`. On Windows/VPS use a fixed port, e.g. `--port 8000`, behind HTTPS reverse proxy.)
- Attach persistent disk mounted at e.g. `/data`.
- Environment variables:
  - `ANVAYA_DB_PATH=/data/anvaya.db`
  - `ANVAYA_MEDIA_DIR=/data/media`
  - `ANVAYA_CORS_ORIGINS=https://saiscripts001.github.io`
  - `ANVAYA_DEV_TESTING=0`
  - `SARVAM_API_KEY=` only if you accept quota spending; otherwise leave unset and use visitor keys.
- Do NOT use relative `backend/data/...` paths on the host unless you are sure of the working directory; absolute paths inside the persistent disk are safest.
- One instance only: SQLite + local media do not support multiple backend instances. Production scale later = Postgres + object storage (needs code change + your approval).

## Deploy frontend

- Static hosting (GitHub Pages / Netlify / Cloudflare Pages): publish current `frontend/` contents (`index.html` + `images/`).
- Open/share link with API parameter: `https://<frontend>/?api=https://<backend>`.
- Mic recording needs HTTPS page + HTTPS backend (secure context).

## Verification steps

1. `https://<backend>/health` loads.
2. `https://<backend>/p0/status` shows `real_family:true`.
3. Open frontend link with `?api=`; “Real family messages” panel must not say demo/offline.
4. Device A: Create family → Invite family → copy code (share privately; single-use, expires).
5. Device B (phone/other browser): open same frontend link → enter name + code → Join family.
6. Device A: select member, tick “This is my voice to share”, Record voice → Stop → Send voice.
7. Device B: Refresh inbox → Play original voice → Transcribe → Translate → Hear translation → reply text/voice.
8. Device A: Refresh inbox → reply visible. Restart backend → refresh again → history still there (proves persistent disk).

## Common errors

- **Panel says demo/offline:** missing/wrong `?api=`, backend down, or plain-http API URL. Use `?api=https://...`.
- **CORS error in browser console:** `ANVAYA_CORS_ORIGINS` must exactly match frontend origin (scheme + host, no path/trailing slash); restart backend after changing.
- **401 sign in again:** token expired/revoked or API origin changed (token is origin-bound). Join/create again.
- **Invitation not available:** code expired, already used (single-use), or revoked. Create a new invite.
- **Transcribe/Translate unavailable (503):** no Sarvam key configured/connected. Original message is safe; connect key in app or set server env.
- **Mic does nothing:** page not HTTPS, or permission denied. Use HTTPS frontend.
- **Data disappeared after redeploy:** disk was ephemeral or DB/media paths were outside persistent disk. Fix paths to `/data/...` and re-test restart.
- **Port error on host:** start command must use host-provided `$PORT`; code has no default port reading.
- **Voice upload rejected:** consent tick required; keep recordings short (size/mime validated).

## Manual configuration only Sai can do

Hosting account + persistent disk, domain/HTTPS, environment variables in host dashboard, Sarvam key entry there (never in chat), and the real two-device + real-key test.

# P0 — Real two-device family voice communication

## Architecture (confirmed for hackathon)
- Existing stack kept: vanilla frontend + FastAPI backend. No redesign.
- **Database: SQLite file** (`ANVAYA_DB_PATH`, default `backend/data/anvaya.db`) — persistent families, members, hashed auth tokens, hashed single-use invitations (expiry + revoke), messages, transcripts, translations.
- **Media: local disk** (`ANVAYA_MEDIA_DIR`, default `backend/data/media`) — original voice files, served only to sender/recipient with a valid token, `Cache-Control: private, no-store`.
- **Sarvam:** existing adapters — Saaras `saaras:v4` transcript, Mayura `mayura:v1` (Urdu: sarvam-translate) translation, Bulbul `bulbul:v4-flash` optional generated speech (no Urdu voice → browser fallback label). Key from visitor session (`/access/key`, server memory) or server env `SARVAM_API_KEY`. No key in frontend/DB/logs. Without a key, live steps return honest 503 — original message stays safe, nothing is faked.
- **Production later:** Postgres + object storage (e.g. Supabase) + HTTPS hosting with a persistent volume. That needs Sai's provider account/credentials and a host — not configured here, and SQLite/local-disk must not be treated as multi-instance production.

## Environment variables
See `.env.example`: `SARVAM_API_KEY` (optional server key), `ANVAYA_DB_PATH`, `ANVAYA_MEDIA_DIR`, `ANVAYA_TOKEN_DAYS`, `ANVAYA_CORS_ORIGINS` (deployed frontend origins, comma-separated).

## Run (two devices)
1. Backend on a machine both devices can reach:
   `cd backend && pip install -r requirements.txt && ANVAYA_CORS_ORIGINS=<frontend-origin> python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
   For phones/other laptops this must be HTTPS (microphone requires a secure context) — use a tunnel/host with TLS and a persistent disk for DB+media.
2. Frontend: serve `frontend/` over HTTPS; open with `?api=https://<backend-host>` (https API allowed; http only loopback).
3. Device A: Real family messages → Create family → Invite family → share code privately.
4. Device B: Join family with code + name. A sends voice (consent tick), B Refresh inbox → Play original → Transcribe → Translate → Hear translation → reply text/voice. History persists in DB.

## API (`/p0`)
`POST /families`, `POST /join`, `GET /me`, `POST /logout`, `POST /invitations`, `POST /invitations/{id}/revoke`, `GET /members`, `POST /messages` (multipart text/voice, reply_to), `GET /inbox`, `GET /conversations/{member_id}`, `GET /messages/{id}/audio`, `POST /messages/{id}/transcribe|translate|speak`. All except create/join/status require `Authorization: Bearer <token>`; membership + sender/recipient checks on every message/audio access; cross-family = identical 404.

## Known limits
- Auth token in browser localStorage (hashed server-side, expiry, logout revokes). HttpOnly cookie needs same-site hosting — do that in production.
- No push/realtime yet: recipient uses Refresh inbox (polling can be added). No OTP/magic-link; invitation code is the join secret — share privately.
- Live Sarvam success needs a real key test on Sai's devices; tests mock the adapter boundary.

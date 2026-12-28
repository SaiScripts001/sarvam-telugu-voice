# Anvaya Fast-Track Sprint Checklist (2026-12-28)
Live checked: Render /health ok, /p0/status real_family:true; sarvam_configured:false, database sqlite, object_storage local (EPHEMERAL on Render free — not production-safe). GitHub main last known 8a60916 (mobile fix); this batch local only, NOT pushed.

## Complete (code + tests)
- P0 mobile: bottom nav + More sheet, single-column ≤980px, fixed Anvi, edge notification bubble (badge, long-press drag up/down, position persists)
- P1 core: P0 family create/invite/join, text+voice messages, replies/history, authorized playback
- P2 Sarvam code: Saaras/Mayura/Bulbul/105B orchestrator, Anvi mic→/anvi/voice, honest 503/no-key errors (live key UNVERIFIED)
- P3 code: Postgres via DATABASE_URL + S3 abstraction + migration script/docs (live NOT configured)
- P4: notifications, memories/collections/delete/revoke, gallery/stories, existing experiences (One Question, Never Said, Time Machine, Same Moment, How Was Your Day, Missions, Generations, Traditions, Remember Us)
- Research/reports PDF/DOCX, agent approval tasks, consent voice profile, push notifications code

## Fixed this batch
- Eighth experience implemented: **🏠 Days to Home** — homecoming countdown + wishes, in mobile More sheet + desktop nav, localStorage, copy share preview, nothing auto-sent, honest local-only label. Files: frontend/index.html (SPRINT-EIGHTH-EXPERIENCE block), backend/tests/test_sprint_homecoming.py

## Incomplete / blockers
- Live Sarvam key test (Sai adds key in Render/in-app), 2-device proof, phone verdict on mobile fix
- Render free ephemeral storage; Postgres/S3/VAPID not configured (free-only constraint)
- Push endpoint allowlist, HttpOnly cookie tokens, digest cron, HSTS/CSP
- Days to Home family sync (currently device-local, labelled)

## Tests
- Full backend suite in fresh venv: **196 passed** (was 191 + 3 mobile + 2 homecoming)

## Next highest priority
1. Sai phone check mobile + Days to Home, then approve consolidated push
2. Add Sarvam key + 2-device live voice test

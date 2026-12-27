# Anvaya — The Living Family World

Home is not a place. It is the people, memories and moments that stay connected.
Even when far from home, home should never feel far.
Every bond matters. Every connection is yours.

## Two parts, one app
- **Family Door** — premium CSS-3D doorway, Welcome home, Create / Invitation / Return, Enter demo home + Skip always easy. Demo-labelled local session (no fake OTP/magic link; architecture ready for real verification). Invitations: WhatsApp link, copy link, short code, expiry, revoke; QR is an honestly labelled demo placeholder.
- **Family World** — left nav Family Home/Companion/Explore/Time Machine/Family Space, bottom profile/personalisation/notifications/privacy/devices/API key/classic/door, central workspace reusing existing views, collapsible right context panel, mobile bottom nav.

## Emotional layer
Belonging, Remembrance, Presence, Togetherness, Understanding throughout copy, empty/loading states, notifications (permission + quiet hours, never guilt), companion patient listener (never pretends to be family), memory opening (photo, original audio slot, transcript, story, date/contributors, related; nothing invented), long-distance togetherness, explicit personalisation only, trust/consent/original-vs-AI audio/no impersonation/no dependency.

## Backend
FastAPI `/world/*` (17 routes): families, invitations (WhatsApp/QR payload/code/revoke/expire), join, session, lock/signout, shared-device profiles (no private content), switch (demo verification labelled), preferences, permission-aware search (Telugu+English, filters), devices, privacy summary. Demo JSON mirror, session tokens hashed only. Existing family/story/access/Sarvam routes preserved.

## Sarvam (internal mapping; no model names in UI)
Speech-to-text, translation, text-to-speech, companion intelligence live with user's own key (page-memory direct HTTPS or backend session); document reading, long-story, own-voice consent flows integrated; guided calls upcoming-only. Free Preview labelled demo/browser fallback. Remove Key revokes instantly.

## Run
Backend: `cd backend && pip install -r requirements.txt && cd .. && python -m uvicorn app.main:app --app-dir backend --port 8000`
Frontend: `cd frontend && python -m http.server 8080` → http://127.0.0.1:8080
Hosted page: demo/free-preview, paste own key in Unlock AI for live.

## Tests
Backend pytest 150 passed. Frontend world 60/60, family 38/38. i18n world 141 strings x 9 languages 0 missing. Elder zero-animation, mobile overflow 0, page errors 0 in harness.
Known: test_features.py stale assertions pre-existing; real-key/mic/voices/avatar feel unverified on Sai's Windows Chrome; identity/search store demo (not production multi-user auth/DB); QR placeholder not scannable.

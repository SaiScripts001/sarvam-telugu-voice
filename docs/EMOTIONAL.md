# Anvaya Emotional Upgrade — Backend

Demo-labelled, in-memory emotional store (`backend/app/services/emotion.py`,
routes in `backend/app/main.py` under `/emotion`). A living connection to
home, not a chatbot or dashboard. Nothing is persisted, seeded people and
content are fictional examples, and no real family data or secrets are held.
Family members and circles are reused from `app.services.family`.

## Honesty and privacy rules (enforced in the service)

- **Original preserved.** Voice/text originals, transcripts and answers are
  stored exactly as given and never rewritten. Translations are appended to
  a translation history beside the original, each labelled `supplied`,
  `live`, or `demo_unavailable`.
- **No invented Sarvam.** Live translation happens only when the caller sends
  `request_translation: true` with `target_language_code` and a key is
  connected, and only through the existing Mayura adapter
  (`translate_with_mayura` in `app.services.sarvam`). Without a key, or on
  failure, the entry is labelled demo/unavailable with a safe category only —
  never raw provider errors, never a fabricated translation. Transcripts are
  caller-supplied and labelled as such; media is metadata only (`stored: false`).
- **Private = owner-only, identical 404.** A private or otherwise
  not-visible item returns exactly the same polished
  `{error: {title, message, retry}}` 404 as a missing item.
- **Sharing consent.** Every shared item carries `sharing`/`permission`:
  owner, approved recipients, scope (`private`/`members`/`circle`/`family`),
  circle, and purpose. The owner can revoke for everyone or one recipient,
  effective immediately.
- **No guilt, no ranking.** No scores, streaks, ranks, priorities or pressure
  language anywhere. Joining, answering and replying are always a free choice.
- **No fake live or receipts.** Same-moment activities are invitations
  (`is_live: false`); presence is self-written text, never an online signal;
  conversations are `demo_saved_not_delivered` with
  `receipts: "not_available_in_demo"` — no delivery/read receipts.
- **Never auto-send.** Things I Never Said drafts stay owner-only until the
  owner previews, chooses recipients and sends with `confirm: true`
  (demo send only; nothing is delivered anywhere).
- **No key storage/logging.** Bodies carrying key/password/token fields are
  refused; request text is never logged.

## Journeys 1–4

`GET /emotion/journeys` and `GET /emotion/journeys/{1-4}` describe each
journey, its steps, endpoints and fictional seed example.

1. **A Voice from Home** — `GET/POST /emotion/voice-from-home`,
   `GET/DELETE /emotion/voice-from-home/{id}`,
   `POST .../{id}/reply`, `POST .../{id}/translations`,
   collections via `GET/POST /emotion/collections`,
   `GET /emotion/collections/{id}`, `POST .../{id}/messages`.
2. **Remember Us?** — `GET /emotion/memories` (alias `/emotion/remember-us`,
   chronological), `POST /emotion/memories`, `GET /emotion/memories/{id}`,
   `GET .../{id}/questions` (deterministic demo contextual prompts from the
   memory's own people/places), `POST .../{id}/versions` (pending approval
   unless the owner writes it), `POST .../{id}/versions/{version_id}/approve|decline`.
3. **Things I Never Said** — `GET/POST /emotion/never-said`,
   `GET/PUT/DELETE /emotion/never-said/{id}`,
   `POST /emotion/never-said/{id}/send` (`confirm: true` required).
4. **One Question Between Generations** —
   `GET/POST /emotion/generation-questions`,
   `GET /emotion/generation-questions/{id}`,
   `POST .../{id}/answer` (only the person asked, own words),
   `POST .../{id}/approve-time-machine` (answerer approves; optional
   scope/recipients/circle/purpose, default family),
   `POST .../{id}/keep-between-us`, `GET /emotion/time-machine`.

## Also included

- **Our Little Traditions** — `GET/POST /emotion/traditions`,
  `GET /emotion/traditions/{id}`,
  `POST .../{id}/contributions` (pending approval),
  `POST .../{id}/contributions/{contribution_id}/approve`.
- **Same Moment Together** — `GET/POST /emotion/same-moment`,
  `GET /emotion/same-moment/{id}`, `POST .../{id}/respond`
  (`joined`/`declined`/`later`, changeable, each equally fine).
- **Voluntary missions** — `GET/POST /emotion/missions`,
  `GET /emotion/missions/{id}`, `POST .../{id}/join|leave|done`
  (own part only; nothing to win, nothing to keep up with).
- **Family conversations** — `GET/POST /emotion/conversations`
  (1-to-1 or group), `GET /emotion/conversations/{id}`,
  `POST .../{id}/messages` (text/voice/image metadata),
  `POST .../{id}/messages/{message_id}/translations`,
  `GET .../{id}/search?q=`, and `GET /emotion/search?viewer_id=&q=`
  (only what the viewer may already see).
- **Presence profiles & circles** — `GET /emotion/members`,
  `GET/PUT /emotion/members/{id}/presence` (self-written only),
  `GET /emotion/circles?viewer_id=` (family service, unchanged).
- **Personalisation per member** — `GET /emotion/members/{id}/personalization`,
  `POST .../personalization/preview` (saves nothing),
  `PUT .../personalization` (explicit apply; content choices only, never design).
- **Sharing consent** — `POST /emotion/sharing/{kind}/{id}/share` and
  `.../revoke`, where kind is `voice`, `collection`, `memory`, `tradition`,
  `activity`, or `mission`.
- **Overview** — `GET /emotion`.

## Identity in this demo

There is no real authentication here (same as the family/world demo stores):
callers pass explicit member ids (`viewer_id`, `owner_id`, `actor_id`, …)
from the fictional family directory. A real deployment would replace this
store with authenticated, persistent storage behind the same interface.

## Tests

`backend/tests/test_emotion.py` covers journeys 1–4 end to end, identical-404
privacy, version/contribution/time-machine approval, explicit-confirm draft
sending, original preservation across translation history, sharing consent
and revocation, circle sharing, demo-labelled vs live (monkeypatched adapter)
translation, polished provider-failure handling, secret-field refusal, and
no-ranking/no-guilt payload checks.

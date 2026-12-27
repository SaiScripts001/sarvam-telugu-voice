# Architecture

## Design principle

Anvaya keeps the emotional experience simple for families while keeping every Sarvam API call secure on the backend.

```text
Next.js experience
  ├─ family member + language selection
  ├─ question card
  ├─ consent + recording
  └─ shared storybook
          │
          ▼
FastAPI backend
  ├─ question service
  ├─ consent-first story service
  └─ Sarvam service
       ├─ Saaras: speech → text
       ├─ Sarvam LLM: transcript → structured memory + follow-up
       └─ Bulbul: story → speech
          │
          ▼
Private story storage
```

## Request lifecycle

1. The frontend requests a question for a family member and language.
2. The user confirms consent before recording or uploading audio.
3. FastAPI sends the audio to Saaras and returns the transcript.
4. The transcript is sent to Sarvam LLM for structured memory extraction.
5. The user reviews the story before saving it.
6. Bulbul can read the saved story aloud.
7. The generated follow-up becomes the starting point for the next call.

## Security boundaries

- `SARVAM_API_KEY` is read only from the backend environment.
- The browser never receives the Sarvam key.
- `.env` is ignored by Git.
- Consent is required in the story creation model.

## Together features (frontend demo modules)

Seven interactive demo features live in `frontend/features-src/`
(`features.html`, `features.css`, `features.js`, `new-strings.json`,
`i18n-new/*.json`) and are injected into `frontend/index.html` by
`frontend/features-src/inject.py` (idempotent; re-run after edits).
The existing FastAPI wiring and labelled demo fallback are unchanged.

- **Centralised demo data**: `window.ANVAYA_DEMO` (sample family,
  questions, activities, missions, sample memories, journey steps,
  Generations Connect sample sentence in all 10 languages).
- **Demo services / future backend interfaces**: `window.AnvayaServices`
  with `auth`, `family`, `voice`, `translation`, `tts`, `memories`,
  `activities`, `questions`, `checkins`, `missions`. Each is a demo
  implementation today; a real backend replaces the implementation,
  not the UI. No API keys or external calls in the frontend.
- **Local state**: `localStorage` key `anvaya-demo-v1` holds answers,
  private drafts, sent-demo messages, added memories, private journal,
  shared check-ins, joins and progress. No secrets. Private drafts and
  journal entries are never auto-shared; sending always previews first.
- **Honesty**: sample family/memories are labelled illustrated demo;
  simulated translation/refinement/voice is labelled demo; live Sarvam
  is not claimed on this page.
- **Languages**: every new UI string is in `new-strings.json` and
  translated in `i18n-new/` for all 9 non-English languages; inject.py
  merges them into `i18n-src/` and re-embeds the dictionaries.

### Unified zones + Companion (organisation layer)

The seven features are organised, not seven pages: **Heartbeat**
(One Question + Unspoken + How Was Your Day), **Time Capsule**
(existing Gallery/memory-maker/storybook + Family Time Machine),
**Together** (Same Moment + Family Missions), **Bridge**
(Generations Connect, all 10 languages, integrated into
communication). Nav: Home / Heartbeat / Time Capsule / Together /
Family / Companion. The **Anvaya Companion** card gives contextual
demo suggestions from local state (answer today, private draft
waiting, story behind an uploaded photo, private journal when
missing home, relevant memory, shared activity) — labelled demo,
not live AI, no background learning. Completing a mission/activity
preserves a shared memory in the Time Capsule timeline. Elder Mode
keeps full content with big zone labels in the jump nav.

## Emotional enhancement without redesign (2026-12-26, Sai correction)
Original clean Anvaya restored as foundation (header not fixed, original
nav/palette/proportions). The 7 features + Our Little Traditions open as
separate overlay views from compact home entries; homepage adds only one
compact "A little moment from home" strip. Separate optional Companion:
one question at a time, skip/edit, homepage PREVIEW, "Apply to Anvaya"
changes content relevance only (moment/starter/language/content type),
Cancel/Edit/Reset personalisation. Backups: workspace/anvaya/backup-unified-long/
(long unified version) and workspace/anvaya/backup-original-clean/ (reference).

## Unified Family Intelligence, Continuity & Personalisation (2026-12-26)
One shared Family Context (`window.AnvayaContext`, persisted locally as
`anvaya-context-v1`): members + relationships + languages + interests,
important dates, journey context (person/topic/language/memory),
conversation continuity (person/topic/stage/history), permissions
(suggestions on/off, use-talks opt-in), dismissed suggestions. It reads
the existing demo store + approved Companion preferences — one profile,
no duplicates; updates reflect in homepage connected line, journey
next-step offers, Generations language, message preparation and
suggestions immediately. The Companion converses like a family member
(warm continuity, one gentle follow-up, suggested replies, free text;
transparent demo rules, small AI/demo label, never impersonates family,
never re-asks answered personalisation questions). Connected journeys
A–D appear as contextual "gentle next step" offers inside views with
carried context, free navigation preserved. Private journal/drafts are
never used or shared without explicit approval. Future backend can
replace the local context storage behind the same API.

## Main build port (2026-12-26)

The proven demo was ported into this main build (backup:
`workspace/anvaya/backup-before-main-complete-20261226`). Original
clean design, short homepage, Elder Mode full content with zero
animations, 10 languages and heart cursor are preserved. Sample
family son is Sai (never Rohith); model names stay in code/docs only.

- **Floating companion avatar**: cute house-heart family member
  (same avatar in the floating button and panel header), blinking
  eyes whose pupils follow the pointer, little wave, bounce on open,
  tutorial pointing arm that aims at each highlighted element and
  rests after the tutorial/skip, listening (ears + waveform) /
  thinking (dots) / speaking (mouth + waveform) / happy states wired
  to companion activity. No breathing animation, no tilt.
  Transform/opacity only, passive pointer with rAF, effects pause
  while scrolling, mobile safe-area. Elder Mode, reduced-motion and
  touch: completely still, no tracking, no pointing.
- **Button mapping (audited)**: Speak/Record → speech-to-text,
  Hear/Listen/Play → text-to-speech, translation → translation,
  companion Send → 105B + voice reply (autoplay/replay/stop/toggle),
  memory → transcription + summary, suggestions/gentle refinement →
  105B. Urdu read-aloud and own-voice use the labelled browser
  fallback (no Urdu voice). No-key behaviour is labelled Free Preview.
- **Key modes**: direct browser mode holds the visitor's key only in
  page memory and calls api.sarvam.ai over HTTPS (fetch router maps
  backend-shaped calls onto Sarvam endpoints); local backend mode
  holds it only in server session memory. Unlock AI lives in header,
  hero and companion; Remove returns to Free Preview immediately and
  stops live calls.
- **More from home**: Vision letter/photo/PDF reading (async parse
  job), Dictate finished words (clip + long job; Odia stays or-IN),
  Batch long-story transcription (backend job flow; direct mode says
  honestly that it needs the local backend), Own Voice beta
  (consent + create + preview + delete; no Urdu; voices shared in
  the key owner's workspace). Voice Agents are setup-gated, so
  guided family calls stay upcoming-only in family language.

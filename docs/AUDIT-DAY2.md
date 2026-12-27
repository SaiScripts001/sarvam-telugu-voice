# Anvaya Day 2 audit — frontend ↔ backend local build (26 Dec 2026)

Local build only. Nothing pushed, nothing posted, no public link.
Live Sarvam is **not** tested yet (no key in this environment).

## Done before this build (verified in sources)

| Item | Evidence |
|---|---|
| Premium frontend v9 (design-locked) | `index.html` + 12 images, heart cursor, gallery, elder screen, Evening lamp, Elder Mode |
| FastAPI backend routes | `GET /health`, `/languages`, `/questions/next`; `POST /stories/transcribe`, `/stories/extract`, `/stories`, `/stories/read-aloud`; `GET /stories` |
| Sarvam service code | Saaras `saaras:v4`, `sarvam-105b-conversations`, Bulbul `bulbul:v3`, key only from backend env |
| Consent on transcribe + story save | form field check; `consent_confirmed: Literal[True]` on save |
| Five-language question bank | `data/questions.json` (te/hi/en/ta/kn) |
| Blueprint + Roadmap docs | `docs/BLUEPRINT.md`, `docs/ROADMAP.md` |

## Added in this build

| Item | Where |
|---|---|
| CORS for local frontend origins (127.0.0.1/localhost, common dev ports) | `backend/app/main.py` |
| `/health` reports `sarvam_configured` + `mode` (presence only, never the key) | `backend/app/main.py`, `services/sarvam.py` |
| Missing-key / Sarvam failure → clean JSON `{error, demo_fallback: true, message}` (503/502), never raw 500, never faked live | `backend/app/main.py` |
| Consent required on `/stories/extract` too (Blueprint: every write validates consent) | `backend/app/models.py` |
| Empty / oversized audio rejected (400 / 413) | `backend/app/main.py` |
| Premium page in repo layout | `frontend/index.html` + `frontend/images/` (design/copy/sections unchanged) |
| Backend client: `?api=` override, default `http://127.0.0.1:8000`, timeout | `frontend/index.html` |
| Honest status line (connected live / connected demo / demo) | hero, `#apiStatus` |
| Today's question from `GET /questions/next`, labelled demo fallback | hero, `#todayQuestion` |
| Memory-maker → `POST /stories/extract` → `POST /stories`, only with consent tick; demo fallback labelled, stays on device | maker section |
| Record flow: consent tick → MediaRecorder → `POST /stories/transcribe` → transcript into the box for review before any save; demo mode keeps recording on device + type manually | maker section |
| Hear-aloud → `POST /stories/read-aloud`, labelled "AI read-aloud"; fallback browser voice labelled demo | hear button + memory modal |
| Storybook loads `GET /stories` into gallery + "this week at home" digest when backend is up | gallery/digest |
| README team list includes Sai Gowtham (rocky) | `README.md` (local build only) |
| Backend API tests with mocked Sarvam | `backend/tests/test_api.py` |

## Later (not in this build — do not claim)

- Live Sarvam test with a real key (Saaras → 105B → Bulbul) — needs Sai's key on his laptop.
- Push to GitHub and public frontend link for the X post — Sai said later.
- Mayura translation endpoint and reminders endpoint — not in backend yet.
- Voice-message sending (the compose journey is still a labelled demo simulation; nothing actually sends).
- Story detail / delete endpoints (`GET /stories/{id}`, `DELETE`) from Blueprint §8 — not implemented.
- Original-voice storage/playback (Blueprint: "original voice is sacred") — recording is transcribed, audio itself is not saved yet.
- Question categories / repeat-avoidance, follow-up-driven next question selection.
- Supabase, Next.js migration, deployment (Vercel/Render), demo video.

## Conflicts found (named, not silently resolved)

1. **Endpoint names:** context prompt designs `/transcribe`, `/translate`, `/speak`, `/memory`, `/reminders`; the repo (and Blueprint §17) uses `/stories/*` + `/questions/next`. This build follows the repo — the context names do not exist.
2. **Mayura + reminders** are in the context vision but absent from backend and Blueprint MVP; Blueprint §5 even says don't add Mayura just for points. Marked later.
3. **Frontend stack:** Blueprint/Roadmap say Next.js + Tailwind; the premium page Sai approved is a single HTML file. This build wires the approved HTML; Next.js remains a later decision for Sai, not done silently.
4. **Team list:** repo README omitted Sai; context file wrongly paired "Rohith Yalla (rocky)". Rocky = Sai Gowtham. Fixed in this local build's README only.
5. **Extract response shape:** backend returns `{people, places, memories, emotion, follow_up_question}`; Blueprint §9 wants title/quote/summary/themes too. Frontend treats the response as partial (title falls back to first memory / local title). Aligning the prompt is Day 3 polish.
6. **Read-aloud route:** Blueprint §8 says `POST /stories/{id}/read-aloud`; repo implements `POST /stories/read-aloud` with text. Frontend uses the repo route.

## Day 2.1 — Elder simple home, cursor lag fix, 10 languages (26 Dec 2026)

Sai's ask implemented locally only. No GitHub push, no X post, no public
link, Space untouched by this build.

### Elder Mode
- Genuinely simple elder home in the same DOM/background: greeting, one
  family message, huge Listen (32px, 104px), huge Reply-with-consent,
  today's one line + hear button, big native-script language grid, clear
  Back to Normal Mode. All other sections hidden (`main>*:not(#elderHome)`),
  header nav/CTA/theme hidden, letter/modal/toTop hidden.
- Body 26px, headings clamp 40–58px, message 30px, consent 24px/38px box,
  language buttons 30px/84px, one action per row, high contrast.
- Zero animations: `animation:none!important; transition:none!important`
  on elder subtree, parallax scripts static-pose once and stop DOM writes,
  heart cursor/trail/fx hidden, native cursor restored.
- Toggle instant, same background layer, no image reload; normal scroll
  position saved and restored; elder choice persisted (`anvaya-elder`) so
  elders reopen simple. (Persistence was an implementation choice.)

### Cursor lag fix (Normal Mode)
- Root cause: rAF lerp 0.27 position following. Now position is set by
  direct `translate3d` on `pointermove`; frame loop only does tilt/bob
  decoration. Hover labels translated. Elder/touch/reduced-motion calm/native.

### Performance
- Hero images preloaded `fetchpriority=high`; 23 static images lazy +
  async decode with width/height (no layout shift); dynamic gallery/family
  images lazy. No reload on toggle/language switch (in-place translation).
- Page is now 912,734 bytes raw / 225,044 bytes gzip because the 9
  translation dictionaries (680KB raw) are embedded for instant switching.
  Measured sizes only; no timing claims made.

### 10 languages
- te-IN, hi-IN, en-IN, kn-IN, ta-IN, ml-IN, bn-IN, gu-IN, or-IN, ur-IN.
  Selector in header (native names), big grid in Elder, 10 chips in
  Languages section (click = set app language + speak greeting).
- Whole UI translated in place: dictionary keyed by exact English string,
  `T()` templates for dynamic text, TreeWalker + MutationObserver for
  static/dynamic nodes and placeholder/title/aria-label/alt. User-entered
  text and proper names untouched. `html lang` updates, Urdu `dir=rtl`
  (background/wall kept LTR for picture continuity), choice persisted
  (`anvaya-app-lang`), Noto fonts per script in one Google Fonts request.
- App language vs family-member language kept separate in code and UI copy;
  changing app language never changes the compose recipient language.
- Hear-aloud: compose uses recipient language; modal/elder/letter use app
  language; demo speechSynthesis exact-then-prefix voice match in all 10.
- Coverage: 462 UI strings × 9 non-English languages, 0 missing, 0 empty,
  0 placeholder mismatches (validated per file in `frontend/i18n-src/`),
  plus greet/reply/4 samples/5 questions per language. Urdu-mode DOM scan
  leftovers: only proper names (Nanna, Akka) and user-entered text.

### Backend
- `LanguageCode`/`LANGUAGES` extended to 10; `data/questions.json` now
  native-script 5 questions × 10 languages.
- Sarvam official docs checked 26 Dec 2026: Saaras STT supports all 10
  including Urdu; Bulbul TTS supports 9 of 10 — **Urdu not supported**, so
  Urdu read-aloud returns clean 503 demo fallback and the frontend speaks
  via browser voice, honestly labelled. Odia: app/browser `or-IN`, Sarvam
  speech APIs `od-IN`; backend maps at the boundary.
- Transcribe validates language code (422 unknown); extract follow-up asks
  same language/native script. Version `0.3.0-day2-1-local`.

### Tests run (code evidence only)
- Backend pytest: **22 passed** (was 17; +5: 10-language questions,
  extract/save all 10, Urdu TTS fallback, Odia mapping, unknown-language 422).
- Frontend: all **9 script blocks** pass `node --check`.
- jsdom E2E: elder shows only elder home (hero display none), computed
  animation `none` / transition `0s` in elder, native cursor, Listen
  32px/104px, no-consent reply refused in simple words, te/hi/ur/ml switch
  changes elder H1/Listen/message/nav + html lang/dir + localStorage,
  Malayalam hear-aloud `ml-IN`, Urdu compose hear-aloud `ur-IN` with Urdu
  sample text, English restore, cursor transform equals pointer position
  exactly (`translate3d(321px,222px,0)`), 0 JS errors.
- Live local servers: `/health` demo, `/languages` 10 codes,
  `/questions/next` native script for ur/or/ml/bn/gu, page 200,
  **12/12 images 200**. Servers stopped after.

### Still unverified (only Sai's laptop / a key can prove)
- Real cursor feel, elder readability, background continuity visually.
- TTS voices per language in Sai's Chrome (especially Urdu/Odia voices
  may not be installed; browser then uses a fallback voice).
- Live Sarvam: Saaras transcription, 105B extraction, Bulbul audio in
  any language (no key here). Urdu Bulbul absence is from docs, not a
  live test.
- Microphone recording in Sai's Chrome (elder reply + memory maker).

### Correction (Sai, 26 Dec): Elder = full content, simple presentation

Sai corrected the Day 2.1 interpretation: Elder Mode was made too simple.
Elders also want memories and to see everything; "valla emotions ki
respect ivvali and convenience ga undali" — respect elders' emotions and
keep it convenient. Hiding all sections was wrong. Now: elder home stays
on top (greeting, message, huge Listen/Reply with consent, today's line,
big jump navigation, big language grid, Back to Normal Mode), and ALL
sections remain below in Elder Mode — hero, remembers/memory-maker +
digest, Family Circle, send/compose, Important Days, Gallery/memories +
modal, elder receiver, Languages, FAQ, footer, header nav. Simple
presentation throughout: body 24px, headings 38–64px, buttons ≥24px /
≥68px tall (Listen/Reply 32px/104px), one-column grids, gallery 2-up
(1-up mobile) with 28px captions, modal nav 88px / close 76px, big
inputs and 38px consent ticks, zero animations/transitions/hover motion,
native cursor, instant toggle, same DOM/background (no reload/flicker).
Copy: "Everything, big and clear — at your pace." and "Your memories,
your family, your days — all of it is yours, here whenever you wish."
4 new strings translated in all 9 non-English languages (0 missing);
jump labels reuse existing translated strings. 10-language switching and
Urdu RTL verified in Elder Mode including restored sections.

Tests (code evidence only): backend pytest **22 passed**; 9 frontend
script blocks `node --check` pass; jsdom E2E **43 passed, 0 failed**
(elder home + all 8 sections + hero/footer/header visible in Elder,
animation none / transition 0s, native cursor, Listen 32/104, gallery
filter 24/68, jump 28/88, modal opens/closes in Elder with 88px nav /
76px close, te + ur switch elder heading/jump/gallery text + lang/dir,
back to Normal restores, 0 JS errors); local servers `/health` demo,
page 200, 12/12 images 200, servers stopped. Still only Sai's laptop can
prove: elder readability/comfort, background continuity visually,
per-language TTS voices, microphone, live Sarvam.

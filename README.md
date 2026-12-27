# Anvaya — Family Story Keeper

<p align="center">
  <img src="assets/team-anvaya-day1.png" alt="Team Anvaya — Family Story Keeper" width="100%" />
</p>

<p align="center">
  <strong>One family. Every voice. Forever.</strong><br />
  Built by <strong>Team Anvaya</strong> for the Sarvam AI Year-End Hackathon
  (Call Family More track).
</p>

<p align="center">
  <img alt="Track" src="https://img.shields.io/badge/Track-Call%20Family%20More-orange" />
  <img alt="Languages" src="https://img.shields.io/badge/Languages-10%20Indian%20languages-teal" />
  <img alt="Status" src="https://img.shields.io/badge/Status-Main%20build-blue" />
</p>

## The emotion

Families do not lose connection in one day. Calls become routine, stories
remain unasked, and the voices that raised us slowly become memories we wish
we had preserved.

**Anvaya** is a living connection to home: speak in your language, hear it
in theirs, keep every story safe for the next generation. It is not a
chatbot and never pretends to be your family.

> **Anvaya** is a Sanskrit word for lineage and the connection that
> continues from one generation to the next.

## What is in the main build

- Original clean premium home: short homepage, one little moment from
  home, family experiences opening as separate views, heart cursor.
- Floating Anvaya companion: a cute house-heart family member with
  blinking eyes that follow your cursor, a little wave, tutorial
  pointing, and listening / thinking / speaking / happy states.
  Guide + intro + tutorial, personalisation with preview + Apply,
  navigation help and gentle reminders.
- Elder Mode: **all** content, big and dignified, zero animations,
  native cursor. Whole app in 10 languages (Telugu, Hindi, English,
  Kannada, Tamil, Malayalam, Bengali, Gujarati, Odia, Urdu with RTL).
- Compose: speak and hear in all 10 languages, preview and approve
  before anything sends — nothing auto-sends, private drafts stay private.
- More from home: read a family letter/photo/PDF into words, turn a
  long story recording into finished words, and your own consented
  voice with preview and delete. Guided family calls are upcoming only.
- Honest modes: **Free Preview** (sample family, simulated help clearly
  labelled) and **Unlock AI** with your own Sarvam key. Remove the key
  any time and Anvaya returns to Free Preview immediately.

## Sarvam products used

| Product | Role in Anvaya |
|---|---|
| Saaras v4 | Speech-to-text, including long-story batch jobs |
| Sarvam 105B Conversations | Companion, memory summary, gentle refinement, suggestions |
| Mayura / Sarvam-Translate | Translation (Urdu pairs use Sarvam-Translate) |
| Bulbul v4 Flash | AI read-aloud voice (no Urdu voice — labelled browser fallback) |
| Sarvam Vision | Reading family letters, photos and PDFs |
| Sarvam Dictate | Finished words from short clips and long recordings |
| Own Voice cloning (beta) | Consented own voice: create, preview, delete; no Urdu |
| Voice Agents | Upcoming only — needs a pre-authored agent setup |

Model names live in code and docs only; the family-facing UI speaks
family language.

## Run it

Frontend only (Free Preview, or Unlock AI with your own key in the page):

```powershell
cd frontend
python -m http.server 8080
# open http://127.0.0.1:8080
```

With the local backend (session-key mode, long-story batch, storybook):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..
python -m uvicorn app.main:app --app-dir backend --port 8000
```

Then serve `frontend/` as above. See `README-LOCAL.md` for the full
local checklist.

## Key safety

- **Direct browser mode** (hosted page, no backend): your key is held
  only in page memory and sent over HTTPS to Sarvam AI. Never browser
  storage, never logged, never shown again. Remove clears it at once.
- **Local backend mode**: your key is held only in backend session
  memory (about 2 hours), selected by an opaque session id.
- Optional developer server key: copy `.env.example` to `.env` in this
  folder and set `SARVAM_API_KEY` locally. Never commit `.env`, never
  paste a key in chat, code or screenshots.
- Recording, letters and voice cloning are consent-first. Saved cloned
  voices are shared in the key owner's workspace and can be deleted
  any time from the app.

## Team Anvaya

- **Sai Gowtham (rocky)**
- **Rohith Yalla**
- **Yanamala Vishal**
- **Palla Vamsi Krishna**

## Hackathon track

**Main:** Call Family More

---

<p align="center"><strong>Anvaya — because a family's voice should never become a forgotten memory.</strong></p>

## Latest build (2026-12-27)

- Exactly three primary experiences: Landing → Welcome / Family Door
  (closed door, Enter Anvaya reveal, Enter Home) → Main Family World.
  Back returns to the exact previous page; no duplicate welcome pages.
- Main: left navigation, centre Family Home, right panel exclusively
  Notifications, Family Threads, gallery albums with story listening,
  floating companion avatar, Elder Mode, 10 languages.
- **P0 real two-device family messages:** persistent SQLite family
  identity, secure single-use invitations, join from another device,
  real voice upload/storage, recipient inbox, original playback,
  transcript, translation, optional generated speech, text/voice
  replies and persistent history. See `docs/P0-REAL-VOICE.md` and
  `docs/DEPLOYMENT-GUIDE.md` (Render backend + GitHub Pages frontend).
- Sarvam capabilities are shown through family journeys (Saaras,
  Mayura, Bulbul, Sarvam 105B). Free Preview is labelled demo;
  live calls need the visitor's own key or a configured server key.
  Never commit `.env` or a real key — `.env.example` has placeholders
  only.

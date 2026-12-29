# Anvaya

<p align="center">
  <img src="assets/team-anvaya-day1.png" alt="Team Anvaya" width="100%" />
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

## 60-second judge path (no key needed)
1. Open the live link → tap “▶ Try the 60-second demo” (one tap), or Enter Anvaya → Enter home through the Family Door.
2. Hear a voice from Amma, see transcript + translation, reply by text or voice.
3. Open Elder Mode: one big Play, one big Reply.
4. Family Circle shows Saaras/Mayura/Bulbul inside the message composer; Anvi replies in voice.
Free Preview is a labelled sample family; real AI/family needs Unlock AI with your own key or joining a real family.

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

- Original clean premium Family World: Landing → Family Door → Home,
  with family experiences, gallery, voices and Anvi inside Home; heart cursor.
- Floating Anvaya companion: a cute house-heart family member with
  blinking eyes that follow your cursor, a little wave, tutorial
  pointing, and listening / thinking / speaking / happy states.
  Guide + intro + tutorial, personalisation with preview + Apply,
  navigation help and gentle reminders.
- Elder Mode: a simple first screen (one big Play, one big Reply,
  own language) plus “See everything” for all content big and dignified,
  zero animations, native cursor. Message/voice in 10 languages
  (Telugu, Hindi, English, Kannada, Tamil, Malayalam, Bengali, Gujarati,
  Odia, Urdu with RTL; Urdu has no Sarvam voice — labelled browser voice);
  app text localises where translated, otherwise honest English fallback.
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

Sarvam product names appear where they work — inside the message
composer (voice-to-text, translate, send-as-voice) and one small
“Powered by Sarvam AI” line — so judges can verify each product in place.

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

## 🎬 Watch Anvaya in 80 seconds

[![Anvaya demo video](assets/anvaya-door.gif)](assets/anvaya-demo-80s.mp4)

**[▶ Play the full demo video](assets/anvaya-demo-80s.mp4)** · **[🏠 Open the live home](https://saiscripts001.github.io/sarvam-telugu-voice/frontend/)**

| Enter your Family Door | Voice, in Amma's language |
|---|---|
| ![Family Door](assets/anvaya-door.gif) | ![Voice messages](assets/anvaya-voice.gif) |
| Landing → Door → Family World. One home, three pages. | Text to voice (Bulbul), voice to text (Saaras), translate (Mayura) — inside the message itself. |

| Family Gallery | Meet Anvi, the little light |
|---|---|
| ![Family Gallery](assets/anvaya-gallery.gif) | ![Anvi](assets/anvaya-anvi.gif) |
| Albums that fan out, open, and tell their stories. | A family-member guide who speaks back in your language. |


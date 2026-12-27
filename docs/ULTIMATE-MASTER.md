# Anvaya — Ultimate Master

> Single source of truth for what Anvaya is, what it is built with, how the
> three journeys work in demo vs live, and what it honestly cannot do yet.
> Audited against the code in `build-day2/` on 2026-12-27 (IST).
> Companion doc: [`ORIGINAL-IMAGES.md`](./ORIGINAL-IMAGES.md).
> Hackathon: Sarvam AI Year-End Hackathon, Call Family More track,
> ends 12 AM IST 30 Dec 2026. Day 1 + Checkpoint 1 Blueprint already
> submitted — never resubmit.

## 1. What Anvaya is

A living connection to home — family presence, not a chatbot and not a
company dashboard. One family. Every voice. Forever. Speak in your
language, hear it back in theirs; stories, questions, traditions and
unsaid things kept thread by thread, with preview-and-approve before
anything is shared and nothing ever auto-sent.

Design lock (do not redesign unasked): peaceful premium, blended family
background, frosted-glass cards, 3D wobble buttons, animated heart cursor
(must never lag the native pointer), one neat gallery, short homepage
with features opening separately, Elder Mode with **all** content kept —
big, simple, dignified, zero animations, native cursor. A separate,
clearly-AI Companion may personalise homepage content only after
preview + explicit Apply (cancel/edit/reset; design never changes).

## 2. Stack audit — honest

### What actually runs today

| Layer | Reality in code |
|---|---|
| Frontend | **Vanilla HTML/CSS/JS, one file**: `frontend/index.html`, 2.4 MB, 13,326 lines. No framework, no bundler, no build step. Sources in `frontend/features-src/` (features/world/emotion/door3d `.html/.css/.js` + i18n JSON) are injected into `index.html` by `features-src/inject.py` (idempotent). |
| 3D | **Three.js r160, lazy-loaded from CDN** (jsDelivr, unpkg fallback) *only* when the Family Door is shown; procedural doorway, disposed after entry. CSS doorway fallback for offline/WebGL-failure/Elder/reduced-motion/low-power. |
| Motion | Hand-rolled: CSS transitions, `requestAnimationFrame` (15 sites), `IntersectionObserver` reveals, parallax via `data-parallax`, `prefers-reduced-motion` honoured (30 sites), `backdrop-filter` frosted glass (46 sites). |
| Fonts | Google Fonts: Fraunces (display serif), Plus Jakarta Sans (UI), Caveat (handwritten), Noto Sans × Telugu/Tamil/Kannada/Devanagari/Malayalam/Bengali/Gujarati/Oriya + Noto Nastaliq Urdu. |
| State (demo) | `localStorage` only: `anvaya-demo-v1`, `anvaya-companion-v1`, `anvaya-context-v1`, `anvaya-reminders-v1`, language + Elder flags. Nothing leaves the device. |
| Backend | FastAPI (`backend/app/main.py`, 1,786 lines) + services (emotion 2,336; world 1,436; family 966; sarvam 727; access 317). `requirements.txt`: fastapi, uvicorn, python-multipart, python-dotenv, `sarvamai>=0.1.52`. In-memory stores — no database. |
| Sarvam (live) | Saaras `saaras:v4` (STT, all 10 languages incl. Urdu), Sarvam `sarvam-105b-conversations` (extraction + Companion), Mayura `mayura:v1` (translation; `sarvam-translate:v1` for Urdu), Bulbul `bulbul:v4-flash` (TTS; **Urdu not supported** → labelled browser-voice fallback). Model names stay in code, never in UI. |
| Images | 12 original WebP illustrations, 1.21 MB total — see `ORIGINAL-IMAGES.md`. |
| Tests | Backend pytest suites + frontend `features-src/test_*.py` acceptance checks. Code evidence only — not proof on Sai's device. |

Note: `docs/ARCHITECTURE.md` still describes a "Next.js experience" —
that was the Day-1 blueprint aspiration, **not** the built stack.
This doc supersedes it on stack facts.

### Vanilla vs React Three Fiber / Framer Motion / Lenis

| Option | What it would give | What it would cost | Verdict |
|---|---|---|---|
| **Stay vanilla (current)** | Zero build, one file anyone can open/serve statically, door 3D already works, Elder/reduced-motion paths already correct, no dependency or version risk before 30 Dec. | 2.4 MB single file is hard to navigate; i18n for 10 languages inflates it; hand-rolled motion must be maintained by hand; no component reuse. | **Keep for the hackathon.** The risks are known and already mitigated (inject.py sources, tests). |
| React + React Three Fiber | Declarative 3D, component model, ecosystem (drei etc.). | Full rewrite of a design-locked, tested UI; bundler + node_modules; R3F only replaces the *door* scene (the one 3D surface, already lazy + disposed); every Elder/i18n/cursor behaviour must be re-proven. Days of work, deadline is 30 Dec. | **No.** Revisit only post-hackathon if Anvaya becomes a maintained product. |
| Framer Motion | Polished spring/layout animations. | React-only — same rewrite problem. Current CSS/rAF motion already covers wobble buttons, reveals, parallax, spatial modal entrances with one easing language `cubic-bezier(.22,.8,.3,1)`. | **No.** Nothing Framer does is missing enough to justify React. |
| Lenis (smooth scroll) | Buttery scroll feel; has a vanilla build, so technically addable. | Fights native scroll expectations, Elder Mode, reduced-motion, find-in-page, anchor jumps and low-end phones; Anvaya's homepage is deliberately short — there is little scroll to smooth. Risk of the "corporate long page" feel Sai already rejected. | **No.** Short page + native scroll is a feature here, especially for elders. |

Honest summary: the fashionable stack would mostly re-implement what
already works, at rewrite risk, for one 3D door. Vanilla + lazy Three.js
is the correct engineering choice for this deadline and this audience.

## 3. Palette & type

From the CSS variables in `index.html` (light / dark):

| Token | Light | Dark | Role |
|---|---|---|---|
| `--bg` | `#F8F4EC` | `#26201B` | Warm paper background |
| `--paper` | `#FFFDF8` | `#302821` | Card surface (under frosted glass) |
| `--ink` | `#3D3229` | `#F0E5D3` | Primary text |
| `--muted` | `#7E7160` | `#BCA98F` | Secondary text |
| `--faint` | `#A99A86` | `#8F7E67` | Tertiary / captions |
| `--line` / `--line2` | `#E8DECF` / `#DACDB6` | `#453829` / `#57452F` | Borders |
| `--honey` / `--honey-deep` | `#BE8438` / `#9E6C2A` | `#D3A35C` / `#E3B878` | Primary accent (marigold/honey) |
| `--honey-bg` | `#F5EAD6` | `#3D2F1E` | Accent wash |
| `--sage` / `--sage-bg` | `#7E9474` / `#EEF2E7` | — / `#2E372A` | Leaf-green secondary |
| `--rose` / `--rose-bg` | `#BE9382` / `#F6ECE5` | — / `#3B2E27` | Soft rose tertiary |
| `--dawn` / `--dawn-bg` | `#8FA9B4` / `#EBF1F2` | — | Dawn blue-grey, used sparingly |
| `--peach` | `#F3E5D2` | — | Warm highlight wash |
| `--shadow` | `0 20px 44px -26px rgba(96,70,38,.35)` | — | One soft warm shadow language |

Most-used literal hexes confirm the same family: `#8A5A12`, `#D9A441`,
`#4A3520`, `#FFF3D6`, `#F7E8C8`. The 12 images average `#635B3C`–`#BF9B5D`
— same honey/terracotta/leaf world, which is why photos and UI blend
without filters. **Do not introduce** cold blues, neon, pure black/white
surfaces, or a second accent system. Type: Fraunces for emotional
headlines, Plus Jakarta Sans for UI, Caveat only for handwritten
captions ("6 AM, filter coffee"), Noto families per script; Urdu is RTL.

## 4. The three journeys — demo vs live

"Demo" = Free Preview, no key, on-device only, honestly labelled.
"Live" = user's own Sarvam key via Unlock AI (held in page memory in
direct-browser mode, or in the local backend session; Remove key returns
to Free Preview immediately), or backend `SARVAM_API_KEY` for local runs.
**Demo intelligence is never presented as live Sarvam.**

### Journey A — The one who left home (young adult, away)

*Landing → door → Family Home → hear Amma → answer a question → send a voice note home.*

| Step | Demo | Live |
|---|---|---|
| Landing + door cinematic | Full experience, original images, Three.js door or CSS fallback | Same — entry never needs a key |
| A Voice from Home | Labelled sample voices/memories (illustrated demo) | Real family voice notes; Saaras transcribes, Mayura translates beside the untouched original |
| One Question Between Generations | Sample question, answer saved on-device | Answer transcribed (Saaras), structured by 105B, follow-up suggested; preview before save/share |
| Compose / reply | Labelled demo simulation, preview + approve, nothing delivered | Bulbul speaks the reply in the elder's language; still preview + approve, never auto-send |
| Companion personalisation | Demo-labelled suggestions, preview/Apply/Reset | 105B Companion; same preview/Apply gate, design never changes |

### Journey B — The elder at home (Elder Mode)

*Big simple home → tap a face → listen in my language → reply by voice.*

| Step | Demo | Live |
|---|---|---|
| Elder Mode shell | All content (memories, gallery, family, important days), big type, zero animation, native cursor | Same shell — live never makes it smaller or busier |
| Listen | Sample stories read by browser voice, labelled | Bulbul warm persona voice per language; Urdu = labelled browser-voice fallback (Bulbul has no Urdu) |
| Speak a memory / answer | Recording UI + on-device draft; transcript labelled demo/unavailable | Saaras STT in their language (all 10 incl. Urdu), original preserved exactly, translation appended — never rewritten |
| Sharing | Owner-only by default; recipients chosen explicitly | Same consent model; revoke works immediately; private = identical 404 to missing |

### Journey C — The family keeper (creates the home, invites everyone)

*Create Your Family Home → invite → traditions/questions accumulate → time machine grows.*

| Step | Demo | Live |
|---|---|---|
| Create / join / return | Demo session saved only on this device; invite UI + code shown | Backend `/world/*` + `/access/*` session; key connected per user, never logged, never exported |
| Invite family | WhatsApp share / copy-link UI (demo) | Same UI; real delivery depends on deployment — not claimed until proven |
| Traditions, missions, generations | Seeded fictional examples, labelled | Family's own entries; 105B extraction only with consent + key |
| Time Machine / Explore / threads | Sample timeline (img-02/05/10 anchors), on-device saves | Real shared timeline with per-item sharing scope (private/members/circle/family) |
| Vision: read a letter/photo | Says honestly it needs live/backend | `/vision/read` with consent confirmed; long-story batch transcription needs local backend and says so in direct mode |

Cross-journey rules (enforced in code, keep them): originals never
rewritten; translations labelled `supplied` / `live` / `demo_unavailable`;
no invented memories, no fake family voice, no guilt/ranking/streaks;
private drafts stay private; preview + approve before send; no delivery
or read receipts faked (`demo_saved_not_delivered`).

## 5. Languages

10 whole-app languages with speaking replies: Telugu, Hindi, English,
Kannada, Tamil, Malayalam, Bengali, Gujarati, Odia, Urdu (native script,
Urdu RTL). Odia code differs by API (`od-IN` for Sarvam). Saaras covers
all 10 for listening; Bulbul covers 9 for speaking — Urdu read-aloud is
a labelled browser-voice fallback, stated in UI, never hidden.

## 6. Limits — stated plainly

1. **Not live-tested end-to-end.** Backend Sarvam wiring (Saaras → 105B →
   Bulbul, Mayura, vision) exists and is unit-tested, but a real key
   round-trip on Sai's device is unverified. Mic, voices, load feel,
   header/colours/length and Companion Apply await Sai's verdict.
2. **No persistence.** Backend stores are in-memory; demo state is
   `localStorage`. Restart = seeded examples again. No database, no
   accounts, no real multi-device family sync yet.
3. **No real delivery.** Messages/voice notes are demo-saved, not
   delivered; invitations are UI + code, not a deployed invite service.
   Reminders and real voice-message sending are later work.
4. **Single-file weight.** `index.html` is 2.4 MB before images (1.21 MB)
   and fonts — mostly 10-language strings. First load on a slow phone
   network is the biggest performance risk; the door's Three.js is at
   least lazy and disposed. No service worker / offline mode.
5. **CDN dependence.** Three.js and Google Fonts need network; fallbacks
   exist for the door (CSS) and fonts (system serif/sans), but a fully
   offline first visit is not supported.
6. **Key handling scope.** Direct-browser mode holds the user's key in
   page memory only; backend mode holds it in the local session.
   Neither is a production secrets story — do not deploy publicly
   as-is, and never embed a shared key.
7. **Urdu TTS gap** (Bulbul) and **batch transcription** needing the
   local backend are real product limits, labelled in UI.
8. **Accessibility is partial.** Reduced-motion and Elder Mode are
   strong; full screen-reader audit, focus-order proof and contrast
   measurement across all 10 scripts have not been done.
9. **Repo/public link not final.** Canonical repo and X-post link are
   unconfirmed; order of work is frontend + backend connection first,
   push and post after. Nothing here authorises a push or a post.

## 7. Where things live

- `frontend/index.html` — the app (built file; edit sources, re-run inject)
- `frontend/features-src/` — features/world/emotion/door3d sources + i18n + tests
- `frontend/images/img-01…12.webp` — original illustrations (see companion doc)
- `backend/app/` — FastAPI app + services; `backend/tests/` — pytest suites
- `docs/` — this master, `ORIGINAL-IMAGES.md`, `PREMIUM-3D.md`,
  `EMOTIONAL.md`, `LIVING-FAMILY-WORLD.md`, `BLUEPRINT.md`,
  `AUDIT-DAY2.md`, `ROADMAP.md`, `X-PREVIEW.md`, `ARCHITECTURE.md`
  (stack section superseded by §2 above)

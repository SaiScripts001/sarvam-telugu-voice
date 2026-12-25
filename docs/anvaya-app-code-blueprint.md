# Anvaya — Family Story Keeper: Complete App & Code Blueprint

## 1. Product promise

**Don't just call family. Keep their stories alive, in their own language.**

Anvaya helps a young person call a parent or grandparent with one meaningful question, record the answer with consent, turn it into a beautiful story card, save it in a private family storybook, and receive the next question for the next call.

The product is not a generic transcription tool. The emotional loop is:

1. **Before the call:** "I don't know what to ask Amma/Thatha today" → Anvaya gives one warm question.
2. **During/after the call:** the family member speaks naturally in Telugu, Hindi, English, Tamil, or Kannada.
3. **The moment becomes a memory:** original voice + transcript + title + people + places + emotion.
4. **The family can revisit it:** storybook, search, read-aloud for children or elders.
5. **The next call has a reason:** a follow-up question grows from the previous story.

That loop is why it fits **Call Family More**: every saved story creates the next call.

## 2. Emotional design principles

- **Original voice is sacred.** Always keep and play the real recording first. Bulbul read-aloud is a helper for reading/listening access, clearly labelled "AI read-aloud"; never present it as the family member's voice.
- **Consent before memory.** Recording starts only after a clear consent checkbox/voice confirmation. Every story can be deleted.
- **Private by default.** Family stories are not public content. Sharing is explicit, per story.
- **No awkward silence.** One good question is better than a dashboard of features.
- **Language is home.** Preserve the original language and script; translation/summary supports understanding, it does not replace the original.
- **Small moments matter.** A recipe, a bus journey, a first salary, a childhood game — the app treats ordinary memories as heritage.
- **Elders are storytellers, not data sources.** Copy should honour them: "Thatha's story", "Amma remembers", never "user content".

## 3. MVP that must work for judges

One complete flow, polished:

1. Home screen with today's question and family member selector.
2. Language selector: Telugu, Hindi, English, Tamil, Kannada.
3. Consent checkbox.
4. Record in browser or upload audio.
5. Saaras transcription.
6. Sarvam 105B extraction into a story card.
7. Save to storybook.
8. Story detail page with original audio, transcript, summary, people, places, emotion, follow-up question.
9. Bulbul read-aloud button.
10. "Next call question" generated from the story.

If this flow works live in under two minutes, the demo is strong. Everything else is secondary.

## 4. Complete app structure

### Screens

| Screen | Purpose | Key elements |
|---|---|---|
| Home / Today | Start today's call | Greeting, today's question, family member, language, "Start story" |
| Question deck | Choose a better question | Categories: Childhood, Food, Home, Work, Love, Hardship, Pride, Advice |
| Record | Capture the answer | Consent, timer, waveform, record/stop, upload fallback, retake |
| Processing | Show Sarvam pipeline | Listening (Saaras) → Understanding (105B) → Preparing story |
| Story card | Emotional reveal | Title, quote, summary, people, places, emotion, original audio |
| Storybook | Family archive | Grid/list, search, filter by person/language/category |
| Story detail | Revisit and share | Transcript, translation/summary, Bulbul read-aloud, follow-up, delete/share |
| Family | People and languages | Add Amma, Nanna, Thatha, Ammamma; preferred language; story count |
| Next call | Close the loop | Follow-up question, gentle reminder copy, call checklist |
| Settings/Privacy | Trust | Consent explanation, data deletion, API/demo mode status |

### Navigation

Mobile-first bottom navigation: **Today · Storybook · Family · Next Call**. Recording is a focused full-screen flow, not a tab.

## 5. Recommended stack

- **Frontend:** Next.js + TypeScript + Tailwind CSS. Mobile-first, large tap targets, accessible contrast.
- **Backend:** Existing FastAPI app. Keep it; do not rewrite.
- **Sarvam:** `saaras:v4`, `sarvam-105b-conversations`, `bulbul:v3` through the official `sarvamai` SDK.
- **Storage for hackathon:** JSON file storage already in repo for stories; browser `localStorage` only for UI preferences, never API keys.
- **Storage if time permits:** Supabase Postgres + Storage for stories/audio, with private buckets.
- **Deployment:** Frontend on Vercel; backend on Render/Railway/Fly.io. Local demo + recorded demo video as backup.
- **Audio:** Browser `MediaRecorder` with upload fallback for unsupported browsers.

Do not add Mayura/Translate just for points: product points cap at three products. Add it only if translation quality needs it after the core demo works.

## 6. Repo structure

```text
sarvam-telugu-voice/
  README.md
  .env.example
  backend/
    requirements.txt
    app/
      main.py
      config.py
      models.py
      routes/
        health.py
        questions.py
        stories.py
        voice.py
      services/
        sarvam.py
        questions.py
        story_store.py
        prompts.py
      data/
        questions.json
        stories.json
    tests/
      test_questions.py
      test_consent.py
      test_story_extraction.py
  frontend/
    package.json
    app/
      page.tsx
      record/page.tsx
      storybook/page.tsx
      story/[id]/page.tsx
      family/page.tsx
      next-call/page.tsx
    components/
      QuestionCard.tsx
      LanguagePicker.tsx
      FamilyMemberPicker.tsx
      ConsentBox.tsx
      Recorder.tsx
      ProcessingSteps.tsx
      StoryCard.tsx
      AudioPlayer.tsx
      FollowUpCard.tsx
    lib/
      api.ts
      types.ts
      languages.ts
  docs/
    demo-script.md
    architecture.md
    language-test-results.md
  assets/
    screenshots/
    demo/
```

Keep the existing backend layout if it already works; this structure is the target shape, not a reason to refactor during the hackathon.

## 7. Data model

```json
{
  "id": "story_123",
  "family_member": {
    "id": "amma",
    "name": "Amma",
    "relation": "Mother",
    "preferred_language": "te-IN"
  },
  "language": "te-IN",
  "question": "What food reminds you of your childhood home?",
  "category": "Food",
  "consent_given": true,
  "original_audio_url": "/audio/story_123.webm",
  "transcript_original": "...",
  "summary": "...",
  "title": "The smell of rain and pesarattu",
  "quote": "That kitchen was where everyone became family.",
  "people": ["Ammamma", "Pedananna"],
  "places": ["Vijayawada"],
  "emotion": "warm nostalgia",
  "themes": ["food", "home", "childhood"],
  "follow_up_question": "Who taught Ammamma to make it?",
  "read_aloud_audio_url": null,
  "created_at": "2026-12-26T19:30:00+05:30",
  "visibility": "private"
}
```

## 8. API contract

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Backend and Sarvam configuration status, without exposing keys |
| `/languages` | GET | Supported demo languages |
| `/questions/next` | GET | Next question by family member, language, category |
| `/stories/transcribe` | POST | Consent + audio → Saaras transcript |
| `/stories/extract` | POST | Transcript + question → Sarvam 105B story JSON |
| `/stories` | POST | Save completed story |
| `/stories` | GET | List/search/filter storybook |
| `/stories/{id}` | GET | Story detail |
| `/stories/{id}` | DELETE | Delete story and audio |
| `/stories/{id}/read-aloud` | POST | Bulbul audio for summary/transcript |

Every write endpoint validates consent, language, file type, and file size. Errors return a human message the frontend can show: "We could not hear that clearly. Please try again closer to the phone."

## 9. Sarvam pipeline

### Saaras — listening

- Input: consented recording/upload, selected language.
- Output: transcript in the original language.
- UI copy: "Listening to Amma's story…"
- Fallback: upload audio, retake, shorter clip guidance.

### Sarvam 105B Conversations — understanding

Prompt goal: extract memory, do not invent facts.

Required JSON output:

```json
{
  "title": "",
  "quote": "",
  "summary": "",
  "people": [],
  "places": [],
  "emotion": "",
  "themes": [],
  "follow_up_question": "",
  "uncertain_details": []
}
```

Rules for the prompt:
- Use only details present in the transcript.
- Preserve names and places exactly as spoken where possible.
- Write the summary warmly, in the user's chosen reading language.
- The follow-up question must be specific to this story and easy to ask on the next call.
- If the transcript is unclear, say so in `uncertain_details` instead of guessing.

### Bulbul — read-aloud

- Input: story summary or transcript, language, speaker.
- Output: audio for children, elders, or family members who prefer listening.
- UI label: "AI read-aloud". Original recording remains the primary play button.

## 10. Question engine

Categories and example intent:

- **Childhood:** games, school, friends, first bicycle, village/town sounds.
- **Food:** a dish, who cooked it, festival food, hunger and sharing.
- **Home:** the house they grew up in, neighbours, monsoon, festivals.
- **Work:** first job, first salary, a person who helped them.
- **Love and family:** meeting a spouse, becoming a parent, sacrifices never spoken about.
- **Hardship:** a difficult year, what kept them going. Handle gently; allow skip.
- **Pride:** a moment they felt proud, advice they want grandchildren to hear.
- **Advice:** "What do you know now that you wish you knew at my age?"

Question selection avoids repeats for the same family member and prefers follow-ups from previous stories.

## 11. Frontend experience details

- Warm, calm visual design: deep ink text, soft cream background, one accent colour, generous spacing.
- Large question typography; the question is the hero, not charts.
- Recording screen: one big button, timer, consent state always visible.
- Processing screen names the Sarvam steps so judges see the products working.
- Story reveal: title first, then quote, then details. Let the emotion land before metadata.
- Storybook cards show person, language, date, emotion, and a play button for original voice.
- Empty states teach the loop: "No stories yet. Call Amma and ask today's question."
- Accessibility: minimum 44px tap targets, labels on icon buttons, captions/transcript for every audio.

## 12. Privacy and safety

- Consent checkbox text: "I have permission to record and save this story."
- No public stories by default; no social feed.
- Delete story removes transcript, metadata, and audio reference.
- API keys only in backend `.env`; never in frontend code or GitHub.
- Demo data uses team members' own consented voices.
- Sensitive categories (hardship, loss) always have "Skip this question".

## 13. Testing plan

- Backend unit tests: question selection, consent rejection, extraction JSON parsing with mocked Sarvam response.
- Live API smoke test: one short clip each for Saaras, 105B, Bulbul. Record date, language, result, latency, error.
- Language matrix: Telugu, Hindi, English, Tamil, Kannada sample story each; note transcript quality honestly.
- Browser tests: Chrome desktop, Android Chrome, microphone denied, upload fallback, slow network.
- Demo rehearsal: full flow three times without developer help.

## 14. Build order mapped to the 5 days

| Day | Code outcome | Points proof |
|---|---|---|
| 25 Dec | Live-test 3 Sarvam APIs, fix model/config errors, repo description, first frontend screen | Started update, Day 1 streak/post |
| 26 Dec | Complete record → transcript → story → save flow, demo clip | Building update, Day 2 streak/post |
| 27 Dec | Storybook, Bulbul playback, follow-up, 5-language tests | Day 3 streak/post, feedback |
| 28 Dec | Deploy live link, polish, demo video, submission draft | Day 4 streak/post |
| 29 Dec | Freeze, final README/screenshots, submit early | Shipped update, Day 5 streak/post |

## 15. Demo script (90 seconds)

1. "We call home, but we often don't know what to ask. Anvaya gives us one question."
2. Show today's question for Amma in Telugu.
3. Play/record a 20-second consented answer.
4. Show Saaras transcript appearing.
5. Show Sarvam 105B story card: title, quote, people, place, emotion.
6. Save to storybook; play original voice.
7. Tap Bulbul AI read-aloud.
8. End on the follow-up question: "This is why we will call again tomorrow."

## 16. Definition of done

- A judge can complete the full flow in under two minutes.
- Original voice, transcript, story card, storybook, read-aloud, and follow-up all work.
- Five demo languages are selectable and tested with honest results.
- Repo README explains problem, track fit, architecture, Sarvam products, setup, screenshots, and demo link.
- No secrets, private audio, or fake claims anywhere.
- Final submission is sent on 29 Dec afternoon, well before the 30 Dec 12:00 AM IST close.

## 17. Verified backend API (checked 25 Dec 2026)

The root README endpoint names are stale. Build the frontend against the actual FastAPI routes:

| Endpoint | Request | Response |
|---|---|---|
| `GET /health` | none | `{ status, product, team }` |
| `GET /languages` | none | `{ languages: { "te-IN": "Telugu", ... } }` |
| `GET /questions/next?language_code=te-IN&index=0` | query params | `{ language_code, question }` |
| `POST /stories/transcribe` | multipart: `audio` file, `language_code`, `consent_confirmed` | `{ transcript, language_code }` |
| `POST /stories/extract` | JSON: `transcript`, `language_code`, `family_member` | `{ people[], places[], memories[], emotion, follow_up_question }` (treat as partial) |
| `POST /stories` | JSON: `family_member`, `language_code`, `question`, `transcript`, `consent_confirmed: true`, optional extracted fields | `201 Story` with `id`, `created_at` |
| `GET /stories` | none | `{ stories: Story[] }` |
| `POST /stories/read-aloud` | JSON: `text`, `language_code` | raw `audio/wav` bytes; fetch as Blob |

Frontend flow: question → consent → record/upload → transcribe → extract → review story card → save → storybook → read-aloud → follow-up.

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

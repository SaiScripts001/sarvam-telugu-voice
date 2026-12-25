# Anvaya — Family Story Keeper

<p align="center">
  <img src="assets/team-anvaya-day1.png" alt="Team Anvaya — Family Story Keeper" width="100%" />
</p>

<p align="center">
  <strong>One family. Every voice. Forever.</strong><br />
  Built by <strong>Team Anvaya</strong> for the Sarvam AI Year-End Hackathon.
</p>

<p align="center">
  <img alt="Track" src="https://img.shields.io/badge/Track-Call%20Family%20More-orange" />
  <img alt="Languages" src="https://img.shields.io/badge/Languages-5%20Indian%20languages-teal" />
  <img alt="Status" src="https://img.shields.io/badge/Status-Day%201%20foundation-blue" />
</p>

## The emotion

Families do not lose connection in one day. Calls become routine, stories remain unasked, and the voices that raised us slowly become memories we wish we had preserved.

**Anvaya** turns a regular family call into a living family storybook. It suggests a meaningful question before the call, records the answer only with permission, transcribes it in the family's language, extracts the people, places and memories inside it, and reads the story back in a warm voice. Every answer creates a deeper follow-up question for the next call.

> **Anvaya** is a Sanskrit word for lineage and the connection that continues from one generation to the next.

## Product flow

```text
1. Choose a family member and language
                ↓
2. Receive one thoughtful question for the call
                ↓
3. Record the answer with explicit consent
                ↓
4. Saaras transcribes the family member's voice
                ↓
5. Sarvam LLM extracts people, places, memories and emotion
                ↓
6. The story is saved in the shared family storybook
                ↓
7. Bulbul reads the story back aloud
                ↓
8. A follow-up question makes the next call deeper
```

## Demo languages

| Language | Code |
|---|---|
| Telugu | `te-IN` |
| Hindi | `hi-IN` |
| English | `en-IN` |
| Tamil | `ta-IN` |
| Kannada | `kn-IN` |

## Sarvam products used

| Product | Role in Anvaya |
|---|---|
| **Saaras** | Speech-to-text with Indian-language understanding and automatic language detection |
| **Sarvam LLM** | Memory extraction, story structuring and follow-up question generation |
| **Bulbul** | Natural text-to-speech read-aloud for saved family stories |

## Repository structure

```text
anvaya-family-story-keeper/
├── assets/                 # Team and product visuals
├── backend/
│   ├── app/
│   │   ├── main.py         # FastAPI application and API routes
│   │   ├── models.py       # Request and response models
│   │   └── services/
│   │       ├── questions.py
│   │       ├── sarvam.py   # Saaras, Sarvam LLM and Bulbul integration
│   │       └── stories.py  # Consent-first story storage
│   ├── tests/
│   └── requirements.txt
├── data/
│   └── questions.json      # Multilingual family-question bank
├── docs/
│   ├── ARCHITECTURE.md
│   └── ROADMAP.md
├── frontend/               # Next.js experience layer
├── .env.example
├── CONTRIBUTING.md
└── README.md
```

## Run the backend

### 1. Install dependencies

```bash
cd backend
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS / Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure the Sarvam API key

Copy `.env.example` to `.env` in the repository root and add your own key locally:

```env
SARVAM_API_KEY=your_sarvam_api_key_here
```

Never commit `.env` or share the key in code, screenshots or chat.

### 3. Start the API

```bash
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000/docs` for interactive API documentation.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service health check |
| `GET` | `/languages` | Supported demo languages |
| `GET` | `/questions/next` | Get a family-call question |
| `POST` | `/stories/transcribe` | Transcribe a consented recording with Saaras |
| `POST` | `/stories/extract` | Extract memories and a follow-up with Sarvam LLM |
| `POST` | `/stories` | Save a story after explicit consent |
| `GET` | `/stories` | Read the family storybook |
| `POST` | `/stories/read-aloud` | Generate Bulbul speech for a story |

## Privacy promise

- Recording is **consent-first**.
- The Sarvam API key stays on the backend.
- Family stories are private by design.
- No story is saved without explicit permission.

## Team Anvaya

- **Rohith Yalla**
- **Yanamala Vishal**
- **Palla Vamsi Krishna**

## Hackathon track

**Main:** Call Family More  
**Backup:** Stop Procrastinating

---

<p align="center"><strong>Anvaya — because a family's voice should never become a forgotten memory.</strong></p>

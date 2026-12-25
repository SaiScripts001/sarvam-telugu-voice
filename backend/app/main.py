from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from app.models import ExtractRequest, LanguageCode, ReadAloudRequest, StoryCreate
from app.services.questions import next_question
from app.services.sarvam import (
    LANGUAGES,
    extract_memory_with_sarvam_llm,
    read_aloud_with_bulbul,
    transcribe_with_saaras,
)
from app.services.stories import list_stories, save_story

app = FastAPI(
    title="Anvaya — Family Story Keeper API",
    description="Consent-first family stories powered by Saaras, Sarvam LLM and Bulbul.",
    version="0.1.0",
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "product": "Anvaya", "team": "Team Anvaya"}


@app.get("/languages")
def languages() -> dict:
    return {"languages": LANGUAGES}


@app.get("/questions/next")
def get_next_question(language_code: LanguageCode = "te-IN", index: int = 0) -> dict:
    return {
        "language_code": language_code,
        "question": next_question(language_code, index),
    }


@app.post("/stories/transcribe")
async def transcribe_story(
    audio: UploadFile = File(...),
    language_code: str = Form("unknown"),
    consent_confirmed: bool = Form(...),
) -> dict:
    if not consent_confirmed:
        raise HTTPException(status_code=403, detail="Consent is required before transcription")
    return transcribe_with_saaras(await audio.read(), audio.filename or "story.wav", language_code)


@app.post("/stories/extract")
def extract_story(payload: ExtractRequest) -> dict:
    return extract_memory_with_sarvam_llm(
        payload.transcript,
        payload.language_code,
        payload.family_member,
    )


@app.post("/stories", status_code=201)
def create_story(payload: StoryCreate):
    return save_story(payload)


@app.get("/stories")
def get_stories():
    return {"stories": list_stories()}


@app.post("/stories/read-aloud")
def read_aloud(payload: ReadAloudRequest) -> Response:
    audio = read_aloud_with_bulbul(payload.text, payload.language_code)
    return Response(content=audio, media_type="audio/wav")

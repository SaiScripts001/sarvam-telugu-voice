"""Sarvam product integration for Anvaya.

Products used:
- Saaras for speech-to-text
- Sarvam LLM for memory extraction and follow-up questions
- Bulbul for text-to-speech read-aloud

The API key is read only from the backend environment.
"""

import base64
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

try:
    from dotenv import load_dotenv
except ImportError:  # Environment variables still work without python-dotenv.
    load_dotenv = None

if load_dotenv:
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")

LANGUAGES = {
    "te-IN": "Telugu",
    "hi-IN": "Hindi",
    "en-IN": "English",
    "ta-IN": "Tamil",
    "kn-IN": "Kannada",
}


def _client():
    from sarvamai import SarvamAI

    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured on the backend")
    return SarvamAI(api_subscription_key=api_key)


def transcribe_with_saaras(audio_bytes: bytes, filename: str, language_code: str = "unknown") -> dict:
    """Transcribe a consented family recording with Saaras."""
    suffix = Path(filename).suffix or ".wav"
    with NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_file.write(audio_bytes)
        temp_path = Path(temp_file.name)

    try:
        with temp_path.open("rb") as audio_file:
            response = _client().speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="transcribe",
                language_code=language_code,
            )
    finally:
        temp_path.unlink(missing_ok=True)

    return {
        "transcript": response.transcript,
        "language_code": getattr(response, "language_code", None),
    }


def extract_memory_with_sarvam_llm(transcript: str, language_code: str, family_member: str) -> dict:
    """Extract structured family memory and one follow-up question."""
    prompt = f"""
You are Anvaya, a family story keeper.
Family member: {family_member}
Language code: {language_code}
Transcript: {transcript}

Return only valid JSON with these keys:
- people: array of names mentioned
- places: array of places mentioned
- memories: array of short memory statements
- emotion: one short emotion label
- follow_up_question: one warm question for the next family call, in the same language as the transcript when possible
""".strip()

    response = _client().chat.completions_v2(
        model="sarvam-105b-conversations",
        messages=[
            {"role": "system", "content": "Return only valid JSON. Do not add markdown fences."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )
    content = response.choices[0].message.content
    return json.loads(content)


def read_aloud_with_bulbul(text: str, language_code: str) -> bytes:
    """Generate warm story read-aloud audio with Bulbul."""
    response = _client().text_to_speech.convert(
        text=text,
        language_code=language_code,
        model="bulbul:v3",
        speaker="shubh",
    )
    return base64.b64decode(response.audios[0])

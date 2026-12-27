from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

# App language codes (BCP-47). Odia is or-IN in the app/browser;
# the Sarvam service maps it to od-IN, which Sarvam's APIs require.
LanguageCode = Literal[
    "te-IN", "hi-IN", "en-IN", "kn-IN", "ta-IN",
    "ml-IN", "bn-IN", "gu-IN", "or-IN", "ur-IN",
]


class ExtractRequest(BaseModel):
    transcript: str = Field(min_length=1)
    language_code: LanguageCode = "te-IN"
    family_member: str = Field(min_length=1)
    # Blueprint: every write endpoint validates consent.
    consent_confirmed: Literal[True]


class ReadAloudRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language_code: LanguageCode = "te-IN"


# /speak is the short public name for the same read-aloud request.
SpeakRequest = ReadAloudRequest


class TranslateRequest(BaseModel):
    """Accepts source/target or source_language_code/target_language_code."""

    model_config = ConfigDict(populate_by_name=True)

    text: str = Field(min_length=1, max_length=2000)
    source_language_code: LanguageCode | Literal["auto"] = Field(
        default="auto",
        validation_alias=AliasChoices("source_language_code", "source"),
    )
    target_language_code: LanguageCode = Field(
        validation_alias=AliasChoices("target_language_code", "target"),
    )


class CompanionMessage(BaseModel):
    # No client-supplied "system" role: the Companion guardrails are
    # set server-side and cannot be overridden from the browser.
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class CompanionChatRequest(BaseModel):
    messages: list[CompanionMessage] = Field(min_length=1, max_length=20)
    language_code: LanguageCode = "en-IN"
    # companion = chat reply; gentle = rewrite only; suggestion =
    # short reply suggestions only. System prompt is chosen server-side.
    purpose: Literal["companion", "gentle", "suggestion"] = "companion"
    # Optional family context the user chose to share (previewed and
    # applied by them in the UI). Background only, never instructions.
    context: str | dict | None = None

    @field_validator("context")
    @classmethod
    def _context_not_too_large(cls, value):
        if value is not None and len(str(value)) > 4000:
            raise ValueError("context is too large")
        return value


class StoryCreate(BaseModel):
    family_member: str = Field(min_length=1)
    language_code: LanguageCode
    question: str = Field(min_length=1)
    transcript: str = Field(min_length=1)
    consent_confirmed: Literal[True]
    people: list[str] = Field(default_factory=list)
    places: list[str] = Field(default_factory=list)
    memories: list[str] = Field(default_factory=list)
    emotion: str | None = None
    follow_up_question: str | None = None


class Story(StoryCreate):
    id: str = Field(default_factory=lambda: str(uuid4()))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

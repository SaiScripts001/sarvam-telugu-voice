from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

LanguageCode = Literal["te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN"]


class ExtractRequest(BaseModel):
    transcript: str = Field(min_length=1)
    language_code: LanguageCode = "te-IN"
    family_member: str = Field(min_length=1)


class ReadAloudRequest(BaseModel):
    text: str = Field(min_length=1)
    language_code: LanguageCode = "te-IN"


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

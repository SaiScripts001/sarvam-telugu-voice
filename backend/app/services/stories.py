import json
from pathlib import Path

from app.models import Story, StoryCreate

STORY_FILE = Path(__file__).resolve().parents[3] / "data" / "stories.json"


def list_stories() -> list[Story]:
    if not STORY_FILE.exists():
        return []
    return [Story.model_validate(item) for item in json.loads(STORY_FILE.read_text(encoding="utf-8"))]


def save_story(payload: StoryCreate) -> Story:
    story = Story(**payload.model_dump())
    stories = list_stories()
    stories.append(story)
    STORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    STORY_FILE.write_text(
        json.dumps([item.model_dump(mode="json") for item in stories], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return story

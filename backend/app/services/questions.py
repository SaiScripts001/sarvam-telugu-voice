import json
from pathlib import Path

QUESTION_FILE = Path(__file__).resolve().parents[3] / "data" / "questions.json"


def load_questions() -> dict[str, list[str]]:
    return json.loads(QUESTION_FILE.read_text(encoding="utf-8"))


def next_question(language_code: str, index: int = 0) -> str:
    questions = load_questions().get(language_code) or load_questions()["en-IN"]
    return questions[index % len(questions)]

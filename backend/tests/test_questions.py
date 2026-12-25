from app.services.questions import load_questions, next_question
from app.services.sarvam import LANGUAGES


def test_five_demo_languages_are_present():
    assert list(LANGUAGES) == ["te-IN", "hi-IN", "en-IN", "ta-IN", "kn-IN"]


def test_every_demo_language_has_questions():
    questions = load_questions()
    assert all(questions[code] for code in LANGUAGES)


def test_question_rotation_is_stable():
    assert next_question("en-IN", 0) == next_question("en-IN", 5)

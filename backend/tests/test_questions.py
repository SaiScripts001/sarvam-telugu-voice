from app.services.questions import load_questions, next_question
from app.services.sarvam import LANGUAGES


def test_ten_app_languages_are_present():
    assert list(LANGUAGES) == [
        "te-IN", "hi-IN", "en-IN", "kn-IN", "ta-IN",
        "ml-IN", "bn-IN", "gu-IN", "or-IN", "ur-IN",
    ]


def test_every_app_language_has_five_questions():
    questions = load_questions()
    assert all(len(questions[code]) == 5 for code in LANGUAGES)
    assert all(all(q.strip() for q in questions[code]) for code in LANGUAGES)


def test_question_rotation_is_stable():
    assert next_question("en-IN", 0) == next_question("en-IN", 5)

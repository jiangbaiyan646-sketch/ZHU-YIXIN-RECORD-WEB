import pytest

from app import quiz_db, quiz_logic


@pytest.fixture
def quiz(tmp_path, monkeypatch):
    path = tmp_path / "quiz.sqlite"
    quiz_db.init_quiz_db(path)
    practice_id = quiz_db.save_practice(path, {"slug": "pig", "title": "猪国科举", "status": "published"})
    multi = quiz_db.save_question(path, practice_id, {"type": "multiple", "prompt": "选两项", "points": 4, "options": [{"text": "甲", "isCorrect": True}, {"text": "乙", "isCorrect": True}, {"text": "丙", "isCorrect": False}]})
    blank = quiz_db.save_question(path, practice_id, {"type": "blank", "prompt": "填空", "blankAnswer": "猪 国", "points": 3})
    monkeypatch.setenv("SESSION_SECRET", "test-only-long-secret")
    practice = quiz_db.get_practice(path, "pig", published_only=True, include_answers=True)
    return path, practice, multi, blank


def test_multiple_omission_half_wrong_selection_zero_and_blank_exact(quiz):
    _, practice, multi, blank = quiz
    question = practice["questions"][0]
    a, b, wrong = [option["id"] for option in question["options"]]
    assert quiz_logic.grade_answer(question, [a])["earnedPoints"] == 2
    assert quiz_logic.grade_answer(question, [a, b])["earnedPoints"] == 4
    assert quiz_logic.grade_answer(question, [a, wrong])["earnedPoints"] == 0
    blank_question = practice["questions"][1]
    assert quiz_logic.grade_answer(blank_question, "猪 国")["earnedPoints"] == 3
    assert quiz_logic.grade_answer(blank_question, "猪国")["earnedPoints"] == 0


def test_token_rejects_tampering_and_expiry(quiz):
    _, practice, _, _ = quiz
    token = quiz_logic.create_attempt_token(practice, now=1000)
    assert quiz_logic.verify_attempt_token(token, practice, now=1001)["nonce"]
    with pytest.raises(ValueError):
        quiz_logic.verify_attempt_token(token + "x", practice, now=1001)
    with pytest.raises(ValueError):
        quiz_logic.verify_attempt_token(token, practice, now=1000 + 86400)


def test_complete_requires_every_answer_and_saves_once_without_public_ip(quiz):
    path, practice, multi, blank = quiz
    a = practice["questions"][0]["options"][0]["id"]
    token = quiz_logic.create_attempt_token(practice, now=1000)
    with pytest.raises(ValueError):
        quiz_logic.complete_attempt(path, "pig", token, {multi: [a]}, "198.51.100.7", now=1010, lookup=lambda ip: ("中国", "北京", "北京"))
    assert quiz_db.list_attempts(path) == []
    public = quiz_logic.complete_attempt(path, "pig", token, {multi: [a], blank: "猪 国"}, "198.51.100.7", now=1060, lookup=lambda ip: ("中国", "北京", "北京"))
    assert public["score"] == 5
    assert public["partialCount"] == 1
    assert "ipAddress" not in public
    retried = quiz_logic.complete_attempt(path, "pig", token, {multi: [a], blank: "猪 国"}, "203.0.113.9", now=1061)
    assert retried == public
    assert len(quiz_db.list_attempts(path)) == 1
    assert quiz_db.list_attempts(path)[0]["ipAddress"] == "198.51.100.7"


def test_ip_source_only_trusts_explicit_proxy_config(monkeypatch):
    monkeypatch.delenv("TRUST_CLOUDFLARE_HEADERS", raising=False)
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    assert quiz_logic.client_ip({"cf-connecting-ip": "8.8.8.8", "x-forwarded-for": "9.9.9.9"}, "1.2.3.4") == "1.2.3.4"
    monkeypatch.setenv("TRUST_CLOUDFLARE_HEADERS", "1")
    assert quiz_logic.client_ip({"cf-connecting-ip": "8.8.8.8"}, "1.2.3.4") == "8.8.8.8"
    monkeypatch.delenv("TRUST_CLOUDFLARE_HEADERS")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "1")
    assert quiz_logic.client_ip({"x-forwarded-for": "9.9.9.9, 10.0.0.1"}, "1.2.3.4") == "9.9.9.9"

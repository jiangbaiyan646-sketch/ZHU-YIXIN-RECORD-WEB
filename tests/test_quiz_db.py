import json
import sqlite3

import pytest

from app import quiz_db


@pytest.fixture
def quiz_path(tmp_path):
    path = tmp_path / "quiz.sqlite"
    quiz_db.init_quiz_db(path)
    return path


def test_practice_and_question_round_trip_without_public_answer_leak(quiz_path):
    practice_id = quiz_db.save_practice(quiz_path, {"slug": "pig-exam", "title": "猪国科举考试", "description": "考一考", "status": "draft"})
    question_id = quiz_db.save_question(quiz_path, practice_id, {"type": "multiple", "prompt": "谁是猪？", "points": 4, "explanation": "见图", "options": [{"text": "甲", "isCorrect": True}, {"text": "乙", "isCorrect": False}]})
    assert quiz_db.get_practice(quiz_path, "pig-exam", published_only=True) is None
    quiz_db.save_practice(quiz_path, {"id": practice_id, "slug": "pig-exam", "title": "猪国科举考试", "description": "考一考", "status": "published"})
    public = quiz_db.get_practice(quiz_path, "pig-exam", published_only=True, include_answers=False)
    private = quiz_db.get_practice(quiz_path, "pig-exam", published_only=True, include_answers=True)
    assert public["questions"][0]["id"] == question_id
    assert "isCorrect" not in public["questions"][0]["options"][0]
    assert "explanation" not in public["questions"][0]
    assert private["questions"][0]["options"][0]["isCorrect"] is True
    assert private["questions"][0]["explanation"] == "见图"


def test_question_update_and_delete_preserve_positions(quiz_path):
    practice_id = quiz_db.save_practice(quiz_path, {"slug": "pig-exam", "title": "猪国科举考试"})
    first = quiz_db.save_question(quiz_path, practice_id, {"type": "blank", "prompt": "一", "blankAnswer": "甲", "points": 2})
    second = quiz_db.save_question(quiz_path, practice_id, {"type": "blank", "prompt": "二", "blankAnswer": "乙", "points": 3})
    quiz_db.save_question(quiz_path, practice_id, {"id": first, "type": "blank", "prompt": "一改", "blankAnswer": "甲 ", "points": 2})
    assert quiz_db.get_question(quiz_path, practice_id, first)["blankAnswer"] == "甲 "
    quiz_db.delete_question(quiz_path, practice_id, first)
    assert quiz_db.get_question(quiz_path, practice_id, second)["position"] == 1


def test_completed_attempt_is_atomic_idempotent_and_keeps_ip(quiz_path):
    practice_id = quiz_db.save_practice(quiz_path, {"slug": "pig-exam", "title": "猪国科举考试"})
    record = {"nonce": "once", "practiceId": practice_id, "slug": "pig-exam", "title": "猪国科举考试", "startedAt": "2026-12-02T01:00:00Z", "completedAt": "2026-12-02T01:01:00Z", "durationSeconds": 60, "score": 2, "maxScore": 4, "correctCount": 0, "partialCount": 1, "incorrectCount": 0, "questionCount": 1, "ipAddress": "203.0.113.4", "country": "中国", "region": "上海", "city": "上海", "geoStatus": "resolved", "answers": [{"questionId": "q1", "position": 1, "questionType": "multiple", "prompt": "题目", "options": [{"id": "a", "text": "甲", "isCorrect": True}], "submittedAnswer": ["a"], "correctAnswer": ["a", "b"], "earnedPoints": 2, "possiblePoints": 4, "isCorrect": False, "isPartial": True, "explanation": "解析", "explanationMedia": None}]}
    first = quiz_db.save_attempt(quiz_path, record)
    second = quiz_db.save_attempt(quiz_path, record)
    assert first["publicCode"] == "000001"
    assert second["id"] == first["id"]
    assert len(quiz_db.list_attempts(quiz_path)) == 1
    detail = quiz_db.get_attempt(quiz_path, first["id"])
    assert detail["ipAddress"] == "203.0.113.4"
    assert detail["answers"][0]["explanation"] == "解析"

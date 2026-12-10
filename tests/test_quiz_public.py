import pytest

from app import quiz_db


@pytest.fixture
def exam_client(client, tmp_path, monkeypatch):
    from app import routes_quiz
    path = tmp_path / "quiz.sqlite"
    quiz_db.init_quiz_db(path)
    monkeypatch.setattr(routes_quiz, "DB_PATH", path)
    monkeypatch.setenv("SESSION_SECRET", "test-secret")
    practice_id = quiz_db.save_practice(path, {"slug": "pigs", "title": "猪国科举考试", "status": "published"})
    question_id = quiz_db.save_question(path, practice_id, {"type": "single", "prompt": "谁是小猪？", "points": 4, "explanation": "请看图片", "options": [{"text": "甲", "isCorrect": True}, {"text": "乙", "isCorrect": False}]})
    return client, path, practice_id, question_id


def test_home_links_to_exam_and_public_practice_hides_answer(exam_client):
    client, path, practice_id, question_id = exam_client
    assert 'href="/exam"' in client.get("/").text
    assert "猪国科举考试" in client.get("/exam").text
    response = client.get("/api/exam/pigs")
    assert response.status_code == 200
    assert "isCorrect" not in response.text
    assert "请看图片" not in response.text
    assert client.get("/exam/pigs").status_code == 200
    quiz_db.save_practice(path, {"id": practice_id, "slug": "pigs", "title": "猪国科举考试", "status": "draft"})
    assert client.get("/api/exam/pigs").status_code == 404


def test_grade_and_completion_keep_ip_private(exam_client):
    client, path, _, question_id = exam_client
    practice = quiz_db.get_practice(path, "pigs", published_only=True)
    options = practice["questions"][0]["options"]
    start = client.post("/api/exam/pigs/start")
    assert start.status_code == 200
    token = start.json()["token"]
    wrong = client.post(f"/api/exam/pigs/questions/{question_id}/grade", json={"token": token, "answer": options[1]["id"]})
    assert wrong.status_code == 200
    assert wrong.json()["earnedPoints"] == 0
    assert wrong.json()["explanation"] == "请看图片"
    incomplete = client.post("/api/exam/pigs/complete", json={"token": token, "answers": {}})
    assert incomplete.status_code == 400
    assert quiz_db.list_attempts(path) == []
    completed = client.post("/api/exam/pigs/complete", json={"token": token, "answers": {question_id: options[1]["id"]}})
    assert completed.status_code == 200
    assert completed.json()["questionCount"] == 1
    assert "ipAddress" not in completed.text
    assert len(quiz_db.list_attempts(path)) == 1


def test_grade_rejects_invalid_options(exam_client):
    client, _, _, question_id = exam_client
    token = client.post("/api/exam/pigs/start").json()["token"]
    response = client.post(f"/api/exam/pigs/questions/{question_id}/grade", json={"token": token, "answer": "unknown"})
    assert response.status_code == 400

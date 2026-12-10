import io

import pytest

from app import quiz_db


@pytest.fixture
def admin_exam(client, tmp_path, monkeypatch):
    from app import routes_admin_quiz
    path = tmp_path / "quiz.sqlite"
    quiz_db.init_quiz_db(path)
    monkeypatch.setattr(routes_admin_quiz, "DB_PATH", path)
    monkeypatch.setattr(routes_admin_quiz, "MEDIA_ROOT", tmp_path / "media")
    return client, path


def test_admin_exam_and_ip_pages_require_existing_login(admin_exam):
    client, _ = admin_exam
    assert client.get("/admin/exams").status_code == 401
    assert client.get("/admin/exams/attempts").status_code == 401
    assert client.post("/admin/exams", json={"slug": "pigs", "title": "猪国科举"}).status_code == 401
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    assert 'href="/admin/exams"' in client.get("/admin").text
    assert client.get("/admin/exams").status_code == 200


def test_admin_can_create_edit_publish_question_and_upload_media(admin_exam):
    client, path = admin_exam
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    created = client.post("/admin/exams", json={"slug": "pigs", "title": "猪国科举"})
    assert created.status_code == 201
    practice_id = created.json()["id"]
    question = client.post(f"/admin/exams/{practice_id}/questions", json={"type": "single", "prompt": "谁是猪", "points": 4, "options": [{"text": "甲", "isCorrect": True}, {"text": "乙", "isCorrect": False}]})
    assert question.status_code == 201
    question_id = question.json()["id"]
    upload = client.post(f"/admin/exams/{practice_id}/questions/{question_id}/media", data={"placement": "prompt", "altText": "示意图"}, files={"file": ("photo.png", io.BytesIO(b"\x89PNG\r\n\x1a\nsmall"), "image/png")})
    assert upload.status_code == 201
    assert upload.json()["url"].startswith("/uploads/")
    saved = client.patch(f"/admin/exams/{practice_id}", json={"slug": "pigs", "title": "猪国科举考试", "status": "published", "tipTitle": "先读题"})
    assert saved.status_code == 200
    edited = client.patch(f"/admin/exams/{practice_id}/questions/{question_id}", json={"type": "blank", "prompt": "填空", "blankAnswer": "猪 国", "points": 4})
    assert edited.status_code == 200
    detail = client.get(f"/admin/exams/{practice_id}")
    assert detail.status_code == 200
    assert "猪国科举考试" in detail.text
    assert quiz_db.get_question(path, practice_id, question_id)["blankAnswer"] == "猪 国"
    assert client.delete(f"/admin/exams/{practice_id}/questions/{question_id}").status_code == 200


def test_admin_attempt_expansion_shows_ip_and_snapshot(admin_exam):
    client, path = admin_exam
    practice_id = quiz_db.save_practice(path, {"slug": "pigs", "title": "猪国科举考试", "status": "published"})
    quiz_db.save_attempt(path, {"nonce": "once", "practiceId": practice_id, "slug": "pigs", "title": "猪国科举考试", "startedAt": "2026-12-02T01:00:00Z", "completedAt": "2026-12-02T01:01:00Z", "durationSeconds": 60, "score": 0, "maxScore": 4, "correctCount": 0, "partialCount": 0, "incorrectCount": 1, "questionCount": 1, "ipAddress": "8.8.8.8", "country": "美国", "region": "加州", "city": "山景城", "geoStatus": "resolved", "answers": [{"questionId": "q1", "position": 1, "questionType": "single", "prompt": "谁是猪？", "options": [{"id": "a", "text": "甲", "isCorrect": True}, {"id": "b", "text": "乙", "isCorrect": False}], "submittedAnswer": "b", "correctAnswer": ["a"], "earnedPoints": 0, "possiblePoints": 4, "isCorrect": False, "isPartial": False, "explanation": "看图", "explanationMedia": None}]})
    assert client.get("/admin/exams/attempts").status_code == 401
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    page = client.get("/admin/exams/attempts")
    assert page.status_code == 200
    assert "8.8.8.8" in page.text
    assert "山景城" in page.text
    assert "000001" in page.text
    assert "正确答案" in page.text


def test_prompt_supports_audio_and_video_but_explanation_only_images(admin_exam):
    client, path = admin_exam
    client.post("/admin/login", data={"username": "admin", "password": "secret"})
    practice_id = quiz_db.save_practice(path, {"slug": "media", "title": "媒体试题"})
    question_id = quiz_db.save_question(path, practice_id, {"type": "blank", "prompt": "听后填空", "blankAnswer": "猪"})
    url = f"/admin/exams/{practice_id}/questions/{question_id}/media"
    audio = client.post(url, data={"placement": "prompt"}, files={"file": ("sound.ogg", io.BytesIO(b"OggSdata"), "audio/ogg")})
    assert audio.status_code == 201
    assert audio.json()["kind"] == "audio"
    video = client.post(url, data={"placement": "prompt"}, files={"file": ("movie.mp4", io.BytesIO(b"video"), "video/mp4")})
    assert video.status_code == 201
    assert video.json()["kind"] == "video"
    invalid = client.post(url, data={"placement": "explanation"}, files={"file": ("sound.ogg", io.BytesIO(b"OggSdata"), "audio/ogg")})
    assert invalid.status_code == 422
    image = client.post(url, data={"placement": "explanation"}, files={"file": ("picture.png", io.BytesIO(b"\x89PNG\r\n\x1a\nsmall"), "image/png")})
    assert image.status_code == 201
    assert quiz_db.get_question(path, practice_id, question_id)["explanationMedia"]["kind"] == "image"

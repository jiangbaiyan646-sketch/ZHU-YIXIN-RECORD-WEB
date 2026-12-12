"""SQLite storage for the pig exam, compatible with the original quiz database."""

from contextlib import contextmanager
from pathlib import Path
import json
import re
import sqlite3
import os
from uuid import uuid4


DEFAULT_COPY = {
    "eyebrowText": "一点专注，一点进步",
    "tipTitle": "作答前的小提示",
    "tipBody": "每次专注一道题，提交后立即查看答案与解析。多选题漏选得一半分，错选不得分；填空题须与标准答案完全一致。",
    "correctFeedbackText": "回答正确",
    "incorrectFeedbackText": "这道题还需巩固",
}


@contextmanager
def quiz_connection(path):
    if os.getenv("CLOUDBASE_ENV_ID"):
        from .cloudbase_pg import CloudBaseConnection
        connection = CloudBaseConnection()
    else:
        connection = sqlite3.connect(str(path), timeout=15)
        connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_quiz_db(path):
    if os.getenv("CLOUDBASE_ENV_ID"):
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with quiz_connection(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS practices (
          id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
          description TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'draft',
          eyebrow_text TEXT NOT NULL DEFAULT '一点专注，一点进步',
          tip_title TEXT NOT NULL DEFAULT '作答前的小提示',
          tip_body TEXT NOT NULL DEFAULT '',
          correct_feedback_text TEXT NOT NULL DEFAULT '回答正确',
          incorrect_feedback_text TEXT NOT NULL DEFAULT '这道题还需巩固',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS questions (
          id TEXT PRIMARY KEY, practice_id TEXT NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
          position INTEGER NOT NULL, type TEXT NOT NULL, prompt TEXT NOT NULL,
          explanation TEXT NOT NULL DEFAULT '', points INTEGER NOT NULL DEFAULT 10,
          blank_answer TEXT, UNIQUE(practice_id, position)
        );
        CREATE TABLE IF NOT EXISTS options (
          id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
          position INTEGER NOT NULL, text TEXT NOT NULL, is_correct INTEGER NOT NULL DEFAULT 0,
          UNIQUE(question_id, position)
        );
        CREATE TABLE IF NOT EXISTS media (
          id TEXT PRIMARY KEY, question_id TEXT NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
          kind TEXT NOT NULL, placement TEXT NOT NULL DEFAULT 'prompt',
          path TEXT NOT NULL, alt_text TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS practice_attempts (
          id INTEGER PRIMARY KEY AUTOINCREMENT, public_code TEXT NOT NULL UNIQUE,
          attempt_nonce TEXT NOT NULL UNIQUE, practice_id TEXT NOT NULL,
          practice_slug_snapshot TEXT NOT NULL, practice_title_snapshot TEXT NOT NULL,
          started_at TEXT NOT NULL, completed_at TEXT NOT NULL,
          duration_seconds INTEGER NOT NULL, score REAL NOT NULL, max_score REAL NOT NULL,
          correct_count INTEGER NOT NULL, incorrect_count INTEGER NOT NULL,
          partial_count INTEGER NOT NULL, question_count INTEGER NOT NULL,
          ip_address TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '',
          region TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '',
          geo_status TEXT NOT NULL DEFAULT 'unavailable',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS practice_attempt_answers (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          attempt_id INTEGER NOT NULL REFERENCES practice_attempts(id) ON DELETE CASCADE,
          question_id_snapshot TEXT NOT NULL, position INTEGER NOT NULL,
          question_type TEXT NOT NULL, prompt_snapshot TEXT NOT NULL,
          options_snapshot_json TEXT NOT NULL, submitted_answer_json TEXT NOT NULL,
          correct_answer_json TEXT NOT NULL, earned_points REAL NOT NULL,
          possible_points REAL NOT NULL, is_correct INTEGER NOT NULL,
          is_partial INTEGER NOT NULL, explanation_snapshot TEXT NOT NULL DEFAULT '',
          explanation_media_snapshot_json TEXT,
          UNIQUE(attempt_id, position)
        );
        CREATE INDEX IF NOT EXISTS practice_attempts_completed_idx
          ON practice_attempts(completed_at DESC, id DESC);
        """)


def _copy(row):
    return {
        "eyebrowText": row["eyebrow_text"], "tipTitle": row["tip_title"],
        "tipBody": row["tip_body"], "correctFeedbackText": row["correct_feedback_text"],
        "incorrectFeedbackText": row["incorrect_feedback_text"],
    }


def _media(db, question_id, placement):
    row = db.execute(
        "SELECT kind, path, alt_text FROM media WHERE question_id=? AND placement=? ORDER BY position LIMIT 1",
        (question_id, placement),
    ).fetchone()
    return {"kind": row["kind"], "url": row["path"], "altText": row["alt_text"]} if row else None


def _question(db, row, include_answers):
    options = db.execute("SELECT id,text,is_correct FROM options WHERE question_id=? ORDER BY position", (row["id"],)).fetchall()
    data = {
        "id": row["id"], "practiceId": row["practice_id"], "position": row["position"],
        "type": row["type"], "prompt": row["prompt"], "points": row["points"],
        "media": _media(db, row["id"], "prompt"),
        "options": [{"id": item["id"], "text": item["text"], **({"isCorrect": bool(item["is_correct"])} if include_answers else {})} for item in options],
    }
    if include_answers:
        data.update({"explanation": row["explanation"], "blankAnswer": row["blank_answer"], "explanationMedia": _media(db, row["id"], "explanation")})
    return data


def _practice(db, row, include_answers):
    questions = db.execute("SELECT * FROM questions WHERE practice_id=? ORDER BY position", (row["id"],)).fetchall()
    return {
        "id": row["id"], "slug": row["slug"], "title": row["title"],
        "description": row["description"], "status": row["status"],
        "copy": _copy(row), "questions": [_question(db, question, include_answers) for question in questions],
    }


def list_practices(path, published_only=False):
    with quiz_connection(path) as db:
        query = "SELECT p.*, COUNT(q.id) AS question_count FROM practices p LEFT JOIN questions q ON q.practice_id=p.id"
        if published_only:
            query += " WHERE p.status='published'"
        query += " GROUP BY p.id ORDER BY p.updated_at DESC, p.id"
        rows = db.execute(query).fetchall()
        return [{"id": row["id"], "slug": row["slug"], "title": row["title"], "description": row["description"], "status": row["status"], "questionCount": row["question_count"], "copy": _copy(row)} for row in rows]


def get_practice(path, slug, published_only=False, include_answers=False):
    with quiz_connection(path) as db:
        query = "SELECT * FROM practices WHERE slug=?" + (" AND status='published'" if published_only else "")
        row = db.execute(query, (slug,)).fetchone()
        return _practice(db, row, include_answers) if row else None


def get_practice_by_id(path, practice_id, include_answers=True):
    with quiz_connection(path) as db:
        row = db.execute("SELECT * FROM practices WHERE id=?", (practice_id,)).fetchone()
        return _practice(db, row, include_answers) if row else None


def get_question(path, practice_id, question_id, include_answers=True):
    with quiz_connection(path) as db:
        row = db.execute("SELECT * FROM questions WHERE id=? AND practice_id=?", (question_id, practice_id)).fetchone()
        return _question(db, row, include_answers) if row else None


def save_practice(path, data):
    title = str(data.get("title", "")).strip()
    slug = str(data.get("slug", "")).strip()
    status = data.get("status", "draft")
    if not title or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("请填写问卷名称；链接标识只能使用小写字母、数字和连字符")
    if status not in {"draft", "published"}:
        raise ValueError("问卷发布状态无效")
    practice_id = data.get("id") or str(uuid4())
    with quiz_connection(path) as db:
        existing = db.execute("SELECT * FROM practices WHERE id=?", (practice_id,)).fetchone()
        copy = {key: data.get(key, _copy(existing).get(key) if existing else default) for key, default in DEFAULT_COPY.items()}
        if any(not isinstance(copy[key], str) for key in copy):
            raise ValueError("界面文字格式不正确")
        if any(not copy[key].strip() for key in copy if key != "tipBody"):
            raise ValueError("除作答提示内容外，界面文案不能为空")
        values = (slug, title, str(data.get("description", existing["description"] if existing else "")).strip(), status,
                  copy["eyebrowText"].strip(), copy["tipTitle"].strip(), copy["tipBody"].strip(),
                  copy["correctFeedbackText"].strip(), copy["incorrectFeedbackText"].strip())
        if existing:
            db.execute("""UPDATE practices SET slug=?,title=?,description=?,status=?,eyebrow_text=?,tip_title=?,tip_body=?,
                correct_feedback_text=?,incorrect_feedback_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""", (*values, practice_id))
        elif data.get("id"):
            raise ValueError("问卷不存在")
        else:
            db.execute("""INSERT INTO practices (id,slug,title,description,status,eyebrow_text,tip_title,tip_body,
                correct_feedback_text,incorrect_feedback_text) VALUES (?,?,?,?,?,?,?,?,?,?)""", (practice_id, *values))
    return practice_id


def _validated_question(data):
    kind = data.get("type")
    prompt = str(data.get("prompt", "")).strip()
    explanation = str(data.get("explanation") or "").strip()
    points = data.get("points", 10)
    if kind not in {"single", "multiple", "blank"} or not prompt:
        raise ValueError("请选择题型并填写题目内容")
    if isinstance(points, bool) or not isinstance(points, (int, float)) or points <= 0 or points > 10000:
        raise ValueError("分值必须大于零")
    if kind == "blank":
        blank = data.get("blankAnswer")
        if not isinstance(blank, str) or not blank:
            raise ValueError("请填写填空题标准答案")
        return kind, prompt, explanation, points, blank, []
    options = data.get("options")
    if not isinstance(options, list) or len(options) < 2 or len(options) > 30:
        raise ValueError("选择题至少需要两个选项")
    cleaned = []
    for option in options:
        if not isinstance(option, dict) or not isinstance(option.get("text"), str) or not option["text"].strip():
            raise ValueError("选项文字不能为空")
        cleaned.append({"text": option["text"].strip(), "isCorrect": option.get("isCorrect") is True})
    correct = sum(option["isCorrect"] for option in cleaned)
    if correct != 1 and kind == "single" or correct < 1 and kind == "multiple":
        raise ValueError("请设置正确答案")
    return kind, prompt, explanation, points, None, cleaned


def save_question(path, practice_id, data):
    kind, prompt, explanation, points, blank, options = _validated_question(data)
    question_id = data.get("id") or str(uuid4())
    with quiz_connection(path) as db:
        if not db.execute("SELECT 1 FROM practices WHERE id=?", (practice_id,)).fetchone():
            raise ValueError("问卷不存在")
        existing = db.execute("SELECT position FROM questions WHERE id=? AND practice_id=?", (question_id, practice_id)).fetchone()
        if existing:
            db.execute("UPDATE questions SET type=?,prompt=?,explanation=?,points=?,blank_answer=? WHERE id=?", (kind, prompt, explanation, points, blank, question_id))
            db.execute("DELETE FROM options WHERE question_id=?", (question_id,))
        elif data.get("id"):
            raise ValueError("题目不存在")
        else:
            position = db.execute("SELECT COALESCE(MAX(position),0)+1 FROM questions WHERE practice_id=?", (practice_id,)).fetchone()[0]
            db.execute("INSERT INTO questions (id,practice_id,position,type,prompt,explanation,points,blank_answer) VALUES (?,?,?,?,?,?,?,?)",
                       (question_id, practice_id, position, kind, prompt, explanation, points, blank))
        for position, option in enumerate(options, 1):
            db.execute("INSERT INTO options (id,question_id,position,text,is_correct) VALUES (?,?,?,?,?)",
                       (str(uuid4()), question_id, position, option["text"], int(option["isCorrect"])))
        db.execute("UPDATE practices SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (practice_id,))
    return question_id


def delete_question(path, practice_id, question_id):
    with quiz_connection(path) as db:
        row = db.execute("SELECT position FROM questions WHERE id=? AND practice_id=?", (question_id, practice_id)).fetchone()
        if not row:
            raise ValueError("题目不存在")
        db.execute("DELETE FROM questions WHERE id=?", (question_id,))
        db.execute("UPDATE questions SET position=position-1 WHERE practice_id=? AND position>?", (practice_id, row["position"]))


def replace_media(path, practice_id, question_id, placement, kind, url, alt_text=""):
    if placement not in {"prompt", "explanation"}:
        raise ValueError("媒体位置无效")
    if placement == "explanation" and kind != "image":
        raise ValueError("解析只能上传图片")
    with quiz_connection(path) as db:
        if not db.execute("SELECT 1 FROM questions WHERE id=? AND practice_id=?", (question_id, practice_id)).fetchone():
            raise ValueError("题目不存在")
        old = db.execute("SELECT path FROM media WHERE question_id=? AND placement=?", (question_id, placement)).fetchone()
        db.execute("DELETE FROM media WHERE question_id=? AND placement=?", (question_id, placement))
        db.execute("INSERT INTO media (id,question_id,kind,placement,path,alt_text,position) VALUES (?,?,?,?,?,?,0)",
                   (str(uuid4()), question_id, kind, placement, url, alt_text.strip()))
        return old["path"] if old else None


def remove_media(path, practice_id, question_id, placement):
    with quiz_connection(path) as db:
        row = db.execute("""SELECT m.path FROM media m JOIN questions q ON q.id=m.question_id
            WHERE q.practice_id=? AND q.id=? AND m.placement=?""", (practice_id, question_id, placement)).fetchone()
        if row:
            db.execute("DELETE FROM media WHERE question_id=? AND placement=?", (question_id, placement))
        return row["path"] if row else None


def _attempt_summary(row):
    return {"id": row["id"], "publicCode": row["public_code"], "practiceId": row["practice_id"],
            "slug": row["practice_slug_snapshot"], "title": row["practice_title_snapshot"],
            "startedAt": row["started_at"], "completedAt": row["completed_at"],
            "durationSeconds": row["duration_seconds"], "score": row["score"], "maxScore": row["max_score"],
            "correctCount": row["correct_count"], "incorrectCount": row["incorrect_count"],
            "partialCount": row["partial_count"], "questionCount": row["question_count"],
            "ipAddress": row["ip_address"], "country": row["country"], "region": row["region"],
            "city": row["city"], "geoStatus": row["geo_status"]}


def save_attempt(path, attempt):
    if os.getenv("CLOUDBASE_ENV_ID"):
        from .cloudbase_pg import CloudBaseRow
        with quiz_connection(path) as db:
            saved = db.call_rpc("app_save_practice_attempt", {"payload": attempt})
            return _attempt_summary(CloudBaseRow(saved))
    with quiz_connection(path) as db:
        existing = db.execute("SELECT * FROM practice_attempts WHERE attempt_nonce=?", (attempt["nonce"],)).fetchone()
        if existing:
            return _attempt_summary(existing)
        try:
            db.execute("""INSERT INTO practice_attempts (public_code,attempt_nonce,practice_id,practice_slug_snapshot,
          practice_title_snapshot,started_at,completed_at,duration_seconds,score,max_score,correct_count,
          incorrect_count,partial_count,question_count,ip_address,country,region,city,geo_status)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   ("pending-" + attempt["nonce"], attempt["nonce"], attempt["practiceId"], attempt["slug"],
                    attempt["title"], attempt["startedAt"], attempt["completedAt"], attempt["durationSeconds"],
                    attempt["score"], attempt["maxScore"], attempt["correctCount"], attempt["incorrectCount"],
                    attempt["partialCount"], attempt["questionCount"], attempt["ipAddress"], attempt["country"],
                     attempt["region"], attempt["city"], attempt["geoStatus"]))
        except sqlite3.IntegrityError:
            # Concurrent submissions with the same nonce share one saved result.
            existing = db.execute("SELECT * FROM practice_attempts WHERE attempt_nonce=?", (attempt["nonce"],)).fetchone()
            if existing:
                return _attempt_summary(existing)
            raise
        attempt_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.execute("UPDATE practice_attempts SET public_code=? WHERE id=?", (str(attempt_id).zfill(6), attempt_id))
        for answer in attempt["answers"]:
            db.execute("""INSERT INTO practice_attempt_answers (attempt_id,question_id_snapshot,position,question_type,
              prompt_snapshot,options_snapshot_json,submitted_answer_json,correct_answer_json,earned_points,
              possible_points,is_correct,is_partial,explanation_snapshot,explanation_media_snapshot_json)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (attempt_id, answer["questionId"], answer["position"], answer["questionType"], answer["prompt"],
                        json.dumps(answer["options"], ensure_ascii=False), json.dumps(answer["submittedAnswer"], ensure_ascii=False),
                        json.dumps(answer["correctAnswer"], ensure_ascii=False), answer["earnedPoints"],
                        answer["possiblePoints"], int(answer["isCorrect"]), int(answer["isPartial"]),
                        answer["explanation"], json.dumps(answer["explanationMedia"], ensure_ascii=False) if answer["explanationMedia"] else None))
        return _attempt_summary(db.execute("SELECT * FROM practice_attempts WHERE id=?", (attempt_id,)).fetchone())


def get_attempt_by_nonce(path, nonce):
    with quiz_connection(path) as db:
        row = db.execute("SELECT * FROM practice_attempts WHERE attempt_nonce=?", (nonce,)).fetchone()
        return _attempt_summary(row) if row else None


def list_attempts(path, practice_id=None, limit=50, offset=0):
    with quiz_connection(path) as db:
        if practice_id:
            rows = db.execute("SELECT * FROM practice_attempts WHERE practice_id=? ORDER BY completed_at DESC,id DESC LIMIT ? OFFSET ?", (practice_id, min(100, max(1, limit)), max(0, offset))).fetchall()
        else:
            rows = db.execute("SELECT * FROM practice_attempts ORDER BY completed_at DESC,id DESC LIMIT ? OFFSET ?", (min(100, max(1, limit)), max(0, offset))).fetchall()
        return [_attempt_summary(row) for row in rows]


def get_attempt(path, attempt_id):
    with quiz_connection(path) as db:
        row = db.execute("SELECT * FROM practice_attempts WHERE id=?", (attempt_id,)).fetchone()
        if not row:
            return None
        answers = db.execute("SELECT * FROM practice_attempt_answers WHERE attempt_id=? ORDER BY position", (attempt_id,)).fetchall()
        return {**_attempt_summary(row), "answers": [{"questionId": answer["question_id_snapshot"],
            "position": answer["position"], "questionType": answer["question_type"], "prompt": answer["prompt_snapshot"],
            "options": json.loads(answer["options_snapshot_json"]), "submittedAnswer": json.loads(answer["submitted_answer_json"]),
            "correctAnswer": json.loads(answer["correct_answer_json"]), "earnedPoints": answer["earned_points"],
            "possiblePoints": answer["possible_points"], "isCorrect": bool(answer["is_correct"]),
            "isPartial": bool(answer["is_partial"]), "explanation": answer["explanation_snapshot"],
            "explanationMedia": json.loads(answer["explanation_media_snapshot_json"]) if answer["explanation_media_snapshot_json"] else None}
            for answer in answers]}


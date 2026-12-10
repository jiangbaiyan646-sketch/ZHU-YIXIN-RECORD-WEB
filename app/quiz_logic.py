"""Server-authoritative scoring, completion tokens and client IP handling."""

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import time
from urllib.request import Request as UrlRequest, urlopen

from . import quiz_db


_DEV_SECRET = secrets.token_urlsafe(32)
_TOKEN_LIFETIME = 24 * 60 * 60


def _secret():
    return (os.getenv("QUIZ_SIGNING_SECRET") or os.getenv("SESSION_SECRET") or _DEV_SECRET).encode()


def _digest(practice):
    ids = [question["id"] for question in practice["questions"]]
    return hashlib.sha256(json.dumps(ids, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_attempt_token(practice, now=None):
    started = int(time.time() if now is None else now)
    payload = {"v": 1, "practiceId": practice["id"], "slug": practice["slug"], "started": started,
               "expires": started + _TOKEN_LIFETIME, "nonce": secrets.token_urlsafe(24), "digest": _digest(practice)}
    encoded = _encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
    signature = _encode(hmac.new(_secret(), encoded.encode(), hashlib.sha256).digest())
    return encoded + "." + signature


def verify_attempt_token(token, practice, now=None):
    if not isinstance(token, str) or len(token) > 4096 or token.count(".") != 1:
        raise ValueError("答题凭证无效，请重新开始")
    encoded, signature = token.split(".", 1)
    expected = _encode(hmac.new(_secret(), encoded.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise ValueError("答题凭证无效，请重新开始")
    try:
        payload = json.loads(_decode(encoded))
    except (ValueError, UnicodeDecodeError, TypeError) as exc:
        raise ValueError("答题凭证无效，请重新开始") from exc
    current = int(time.time() if now is None else now)
    if (not isinstance(payload, dict) or payload.get("v") != 1 or
            payload.get("practiceId") != practice["id"] or payload.get("slug") != practice["slug"] or
            payload.get("digest") != _digest(practice) or
            not isinstance(payload.get("started"), int) or not isinstance(payload.get("expires"), int) or
            payload["expires"] - payload["started"] != _TOKEN_LIFETIME or
            not isinstance(payload.get("nonce"), str) or len(payload["nonce"]) > 128 or
            current < payload["started"] or current >= payload["expires"]):
        raise ValueError("题目或答题凭证已失效，请重新开始")
    return payload


def grade_answer(question, answer):
    correct_options = [{"id": item["id"], "text": item["text"]} for item in question["options"] if item["isCorrect"]]
    correct_ids = [item["id"] for item in correct_options]
    correct = False
    points = 0
    if question["type"] == "blank":
        correct = isinstance(answer, str) and answer == question["blankAnswer"]
    else:
        selected = [answer] if isinstance(answer, str) else answer if isinstance(answer, list) else []
        unique = set(selected) if all(isinstance(item, str) for item in selected) else set()
        has_wrong = any(item not in correct_ids for item in selected)
        correct = bool(unique) and not has_wrong and len(unique) == len(correct_ids)
        if question["type"] == "single":
            correct = correct and len(selected) == 1 and len(correct_ids) == 1
        elif unique and not has_wrong and not correct:
            points = question["points"] / 2
    if correct:
        points = question["points"]
    return {"questionId": question["id"], "earnedPoints": points, "possiblePoints": question["points"],
            "isCorrect": correct, "isPartial": not correct and points > 0,
            "correctAnswer": question["blankAnswer"] if question["type"] == "blank" else correct_ids,
            "correctOptions": correct_options, "explanation": "" if correct else question["explanation"],
            "explanationMedia": None if correct else question["explanationMedia"]}


def valid_answer(question, answer):
    if question["type"] == "blank":
        return isinstance(answer, str) and 0 < len(answer) <= 2000
    option_ids = {item["id"] for item in question["options"]}
    if question["type"] == "single":
        return isinstance(answer, str) and answer in option_ids
    return (isinstance(answer, list) and bool(answer) and all(isinstance(item, str) for item in answer)
            and len(answer) == len(set(answer)) and all(item in option_ids for item in answer))


def client_ip(headers, peer):
    def clean(value):
        try:
            return str(ipaddress.ip_address(str(value).strip()))
        except ValueError:
            return ""

    if os.getenv("TRUST_CLOUDFLARE_HEADERS") == "1":
        address = clean(headers.get("cf-connecting-ip", ""))
        if address:
            return address
    if os.getenv("TRUST_PROXY_HEADERS") == "1":
        for value in str(headers.get("x-forwarded-for", "")).split(","):
            address = clean(value)
            if address:
                return address
        address = clean(headers.get("x-real-ip", ""))
        if address:
            return address
    return clean(peer)


def lookup_ip_location(address):
    try:
        if not ipaddress.ip_address(address).is_global:
            return "", "", ""
        request = UrlRequest("https://ipwho.is/" + address, headers={"Accept": "application/json"})
        with urlopen(request, timeout=2) as response:
            payload = json.load(response)
        if payload.get("success") is not True:
            return "", "", ""
        values = tuple(str(payload.get(key) or "")[:200] for key in ("country", "region", "city"))
        return values
    except (OSError, ValueError, TypeError, KeyError):
        return "", "", ""


def public_attempt(summary):
    keys = ("publicCode", "startedAt", "completedAt", "durationSeconds", "score", "maxScore",
            "correctCount", "incorrectCount", "partialCount", "questionCount")
    return {key: summary[key] for key in keys}


def complete_attempt(path, slug, token, answers, ip_address, *, now=None, lookup=None):
    practice = quiz_db.get_practice(path, slug, published_only=True, include_answers=True)
    if not practice:
        raise ValueError("问卷不存在或尚未发布")
    payload = verify_attempt_token(token, practice, now=now)
    existing = quiz_db.get_attempt_by_nonce(path, payload["nonce"])
    if existing:
        return public_attempt(existing)
    questions = practice["questions"]
    if not isinstance(answers, dict) or set(answers) != {question["id"] for question in questions} or not questions:
        raise ValueError("请完成全部题目后再查看成绩")
    if any(not valid_answer(question, answers[question["id"]]) for question in questions):
        raise ValueError("作答内容不完整或包含无效选项")
    graded = [grade_answer(question, answers[question["id"]]) for question in questions]
    current = int(time.time() if now is None else now)
    started_at = datetime.fromtimestamp(payload["started"], timezone.utc).isoformat().replace("+00:00", "Z")
    completed_at = datetime.fromtimestamp(current, timezone.utc).isoformat().replace("+00:00", "Z")
    country = region = city = ""
    if ip_address:
        try:
            country, region, city = (lookup or lookup_ip_location)(ip_address)
        except (OSError, ValueError, TypeError):
            pass
    snapshots = []
    for question, grade in zip(questions, graded):
        snapshots.append({"questionId": question["id"], "position": question["position"],
            "questionType": question["type"], "prompt": question["prompt"], "options": question["options"],
            "submittedAnswer": answers[question["id"]], "correctAnswer": grade["correctAnswer"],
            "earnedPoints": grade["earnedPoints"], "possiblePoints": grade["possiblePoints"],
            "isCorrect": grade["isCorrect"], "isPartial": grade["isPartial"],
            "explanation": question["explanation"], "explanationMedia": question["explanationMedia"]})
    record = {"nonce": payload["nonce"], "practiceId": practice["id"], "slug": slug, "title": practice["title"],
              "startedAt": started_at, "completedAt": completed_at, "durationSeconds": current - payload["started"],
              "score": sum(item["earnedPoints"] for item in graded),
              "maxScore": sum(item["possiblePoints"] for item in graded),
              "correctCount": sum(item["isCorrect"] for item in graded),
              "partialCount": sum(item["isPartial"] for item in graded),
              "incorrectCount": sum(not item["isCorrect"] and not item["isPartial"] for item in graded),
              "questionCount": len(questions), "ipAddress": ip_address, "country": country, "region": region,
              "city": city, "geoStatus": "resolved" if country or region or city else "unavailable", "answers": snapshots}
    return public_attempt(quiz_db.save_attempt(path, record))

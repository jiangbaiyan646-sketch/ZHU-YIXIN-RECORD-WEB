import json
from datetime import date
from pathlib import Path

import pytest

from app.message_importer import ImportErrorItem, parse_message_line
from app.msg48_history import (
    ALL_MSG48_MESSAGE_TYPES,
    Msg48DataError,
    Msg48HttpClient,
    RoomCandidate,
    build_search_payload,
    discover_rooms,
    fetch_history,
    merge_jsonl_files,
    normalize_msg48_result,
)
import tools.fetch_msg48_history as fetch_cli
from tools.fetch_msg48_history import build_parser, make_progress_reporter, resolve_source_room_id


def msg48_result(message_id: str, message_type: str, content, **overrides):
    result = {
        "id": message_id,
        "content": content,
        "user_id": 530452,
        "nickname": "朱怡欣",
        "avatar": "/avatar/2022/0414/530452.jpg",
        "server_id": 1099633,
        "room_id": "67265514",
        "msg_time": "2022-07-18 19:38:04",
        "timestamp": 1658144284410,
        "channel_role": 2,
        "msg_type": message_type,
        "msgType": message_type,
    }
    result.update(overrides)
    return result


def test_normalize_msg48_result_preserves_text_reply_and_json_media():
    text = normalize_msg48_result(msg48_result("text", "TEXT", "早"), source_scope="large")
    image = normalize_msg48_result(
        msg48_result("image", "IMAGE", json.dumps({"url": "https://example.com/image.jpg", "w": 120, "h": 80})),
        source_scope="large",
    )
    reply = normalize_msg48_result(
        msg48_result(
            "reply",
            "REPLY",
            json.dumps({"replyInfo": {"text": "朱怡欣的回复", "replyText": "粉丝原话", "replyName": "粉丝A"}}),
        ),
        source_scope="large",
    )

    assert text["content"] == {"text": "早", "messageType": "TEXT"}
    assert text["sender"]["avatarUrl"] == "https://msg48.org/avatar/2022/0414/530452.jpg"
    assert image["content"]["url"] == "https://example.com/image.jpg"
    assert reply["content"]["replyInfo"]["replyText"] == "粉丝原话"
    assert text["source"] == {
        "provider": "msg48",
        "scope": "large",
        "sourceRoomId": "67265514",
        "sourceServerId": "1099633",
    }

    assert not isinstance(parse_message_line(json.dumps(image, ensure_ascii=False), 1), ImportErrorItem)
    assert not isinstance(parse_message_line(json.dumps(reply, ensure_ascii=False), 2), ImportErrorItem)


@pytest.mark.parametrize("field", ["id", "timestamp", "user_id", "nickname"])
def test_normalize_msg48_result_rejects_required_fields(field):
    result = msg48_result("broken", "TEXT", "消息")
    result.pop(field)

    with pytest.raises(Msg48DataError, match=field):
        normalize_msg48_result(result, source_scope="large")


def test_normalize_msg48_result_accepts_either_message_type_field():
    result = msg48_result("fallback-type", "TEXT", "消息")
    result.pop("msgType")

    assert normalize_msg48_result(result, source_scope="large")["messageType"] == "TEXT"

    result.pop("msg_type")
    with pytest.raises(Msg48DataError, match="msgType"):
        normalize_msg48_result(result, source_scope="large")


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.payloads = []

    def search(self, payload):
        self.payloads.append(payload)
        return self.response


def test_discover_rooms_requests_grouped_member_search_and_returns_candidates():
    client = FakeClient({"success": True, "groups": [{"serverId": 1099633, "roomName": "朱怡欣", "count": 42}]})

    rooms = discover_rooms(client, "530452")

    assert rooms == [RoomCandidate("1099633", "朱怡欣", 42)]
    assert client.payloads == [
        {
            "query": "",
            "search_type": "ik_max_phrase",
            "room_id": "",
            "idol_type": "",
            "team_filter": "",
            "msg_types": list(ALL_MSG48_MESSAGE_TYPES),
            "user_id": "530452",
            "nickname": "",
            "nickname_search_type": "ik_max_phrase",
            "start_date": "",
            "end_date": "",
            "limit": 1000,
            "offset": 0,
            "group_by": "room",
            "sort_order": "asc",
        }
    ]


def test_room_search_payload_requests_all_types_and_only_idol_authors():
    payload = build_search_payload(source_room_id="1099633", start_date="2022-07-18", end_date="2022-07-31", limit=1000, offset=2000)

    assert payload["room_id"] == "1099633"
    assert payload["idol_type"] == "idol"
    assert payload["user_id"] == ""
    assert payload["msg_types"] == list(ALL_MSG48_MESSAGE_TYPES)
    assert payload["sort_order"] == "asc"
    assert payload["offset"] == 2000


def test_http_client_posts_json_without_browser_state():
    seen = {}

    class Response:
        status = 200

        def read(self):
            return b'{"success": true, "results": []}'

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["body"] = json.loads(request.data.decode("utf-8"))
        seen["content_type"] = request.headers["Content-type"]
        seen["user_agent"] = request.get_header("User-agent")
        seen["origin"] = request.get_header("Origin")
        seen["referer"] = request.get_header("Referer")
        seen["timeout"] = timeout
        return Response()

    result = Msg48HttpClient(opener=opener, sleep=lambda _: None).search({"room_id": "1099633"})

    assert result == {"success": True, "results": []}
    assert seen == {
        "url": "https://msg48.org/api/search",
        "body": {"room_id": "1099633"},
        "content_type": "application/json",
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        "origin": "https://msg48.org",
        "referer": "https://msg48.org/",
        "timeout": 20.0,
    }


def test_http_client_retries_a_transient_5xx_response():
    attempts = []
    delays = []

    class Response:
        def __init__(self, status, body):
            self.status = status
            self._body = body

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def opener(_request, timeout):
        attempts.append(timeout)
        if len(attempts) == 1:
            return Response(503, b"temporary")
        return Response(200, b'{"success": true, "results": []}')

    result = Msg48HttpClient(opener=opener, sleep=delays.append).search({"room_id": "1099633"})

    assert result["success"] is True
    assert len(attempts) == 2
    assert delays == [1]


def read_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


class SplittingFakeClient:
    def __init__(self):
        self.payloads = []

    def search(self, payload):
        self.payloads.append(payload)
        start, end = payload["start_date"], payload["end_date"]
        if (start, end) == ("2022-07-18", "2022-07-31"):
            return {"success": True, "total_count": 10000, "results": []}
        if start == "2022-07-18":
            return {"success": True, "total_count": 1, "results": [msg48_result("a", "TEXT", "第一条")]}
        return {"success": True, "total_count": 1, "results": [msg48_result("b", "TEXT", "第二条", timestamp=1658750000000, msg_time="2022-07-25 12:00:00")]}


def test_fetch_history_splits_capped_window_and_resumes_without_more_requests(tmp_path):
    client = SplittingFakeClient()
    output_path = tmp_path / "large.jsonl"
    checkpoint_path = tmp_path / "large.checkpoint.json"

    report = fetch_history(
        client,
        scope="large",
        source_room_id="1099633",
        start_date=date(2022, 7, 18),
        end_date=date(2022, 7, 31),
        output_path=output_path,
        checkpoint_path=checkpoint_path,
        sleep=lambda _: None,
    )

    assert report.failed_windows == []
    assert [row["key"] for row in read_jsonl(output_path)] == ["a", "b"]
    assert len(client.payloads) == 3

    calls_before_resume = len(client.payloads)
    resumed = fetch_history(
        client,
        scope="large",
        source_room_id="1099633",
        start_date=date(2022, 7, 18),
        end_date=date(2022, 7, 31),
        output_path=output_path,
        checkpoint_path=checkpoint_path,
        sleep=lambda _: None,
    )
    assert resumed.windows_skipped == 1
    assert len(client.payloads) == calls_before_resume
    assert [row["key"] for row in read_jsonl(output_path)] == ["a", "b"]


def test_fetch_history_refuses_single_day_at_count_cap(tmp_path):
    class CappedDayClient:
        def search(self, _payload):
            return {"success": True, "total_count": 10000, "results": []}

    with pytest.raises(Msg48DataError, match="2022-07-18"):
        fetch_history(
            CappedDayClient(),
            scope="small",
            source_room_id="24515139",
            start_date=date(2022, 7, 18),
            end_date=date(2022, 7, 18),
            output_path=tmp_path / "small.jsonl",
            checkpoint_path=tmp_path / "small.checkpoint.json",
            sleep=lambda _: None,
        )


def test_fetch_refuses_incomplete_response_without_checkpointing_window(tmp_path):
    class IncompleteClient:
        def search(self, _payload):
            return {"success": True, "results": []}

    checkpoint_path = tmp_path / "large.checkpoint.json"
    with pytest.raises(Msg48DataError, match="total_count"):
        fetch_history(
            IncompleteClient(),
            scope="large",
            source_room_id="1099633",
            start_date=date(2022, 7, 18),
            end_date=date(2022, 7, 18),
            output_path=tmp_path / "large.jsonl",
            checkpoint_path=checkpoint_path,
            sleep=lambda _: None,
        )
    assert not checkpoint_path.exists()


def test_fetch_rejects_output_path_previously_bound_to_another_room(tmp_path):
    output_path = tmp_path / "shared.jsonl"
    fetch_history(
        SplittingFakeClient(),
        scope="large",
        source_room_id="1099633",
        start_date=date(2022, 7, 18),
        end_date=date(2022, 7, 18),
        output_path=output_path,
        checkpoint_path=tmp_path / "large.checkpoint.json",
        sleep=lambda _: None,
    )

    with pytest.raises(Msg48DataError, match="输出文件已绑定"):
        fetch_history(
            SplittingFakeClient(),
            scope="small",
            source_room_id="24515139",
            start_date=date(2022, 7, 18),
            end_date=date(2022, 7, 18),
            output_path=output_path,
            checkpoint_path=tmp_path / "small.checkpoint.json",
            sleep=lambda _: None,
        )


def test_fetch_rejects_a_page_shorter_than_the_reported_total(tmp_path):
    class ShortPageClient:
        def search(self, _payload):
            return {"success": True, "total_count": 2, "results": [msg48_result("only", "TEXT", "one")]}

    with pytest.raises(Msg48DataError, match="结果数量"):
        fetch_history(
            ShortPageClient(),
            scope="large",
            source_room_id="1099633",
            start_date=date(2022, 7, 18),
            end_date=date(2022, 7, 18),
            output_path=tmp_path / "large.jsonl",
            checkpoint_path=tmp_path / "large.checkpoint.json",
            sleep=lambda _: None,
        )


def test_fetch_waits_between_every_consecutive_request(tmp_path):
    class EmptyClient:
        def search(self, _payload):
            return {"success": True, "total_count": 0, "results": []}

    delays = []
    fetch_history(
        EmptyClient(),
        scope="large",
        source_room_id="1099633",
        start_date=date(2022, 7, 18),
        end_date=date(2022, 8, 1),
        output_path=tmp_path / "large.jsonl",
        checkpoint_path=tmp_path / "large.checkpoint.json",
        sleep=delays.append,
    )

    assert len(delays) == 1
    assert delays[0] == pytest.approx(0.8, abs=0.1)


def test_fetch_reports_start_and_window_progress(tmp_path):
    events = []

    fetch_history(
        SplittingFakeClient(),
        scope="large",
        source_room_id="1099633",
        start_date=date(2022, 7, 18),
        end_date=date(2022, 7, 18),
        output_path=tmp_path / "large.jsonl",
        checkpoint_path=tmp_path / "large.checkpoint.json",
        sleep=lambda _: None,
        progress=events.append,
    )

    assert events[0] == {
        "event": "start",
        "scope": "large",
        "start_date": "2022-07-18",
        "end_date": "2022-07-18",
        "total_days": 1,
        "initial_windows": 1,
    }
    assert events[1]["event"] == "window_start"
    assert events[1]["start_date"] == "2022-07-18"
    assert events[2] == {
        "event": "window_complete",
        "start_date": "2022-07-18",
        "end_date": "2022-07-18",
        "new_records": 1,
        "duplicate_records": 0,
        "archive_records": 1,
    }


def test_cli_progress_reporter_prints_start_and_completion_details():
    lines = []
    reporter = make_progress_reporter(lines.append)

    reporter({
        "event": "start", "scope": "large", "start_date": "2022-07-18", "end_date": "2025-12-31",
        "total_days": 1263, "initial_windows": 91,
    })
    reporter({
        "event": "window_complete", "start_date": "2022-07-18", "end_date": "2022-07-31",
        "new_records": 842, "duplicate_records": 3, "archive_records": 842,
    })

    assert lines == [
        "开始抓取：大房间｜2022-07-18 至 2025-12-31｜共 1263 天、91 个初始时间段",
        "完成：2022-07-18 至 2022-07-31｜本段新增 842 条、重复 3 条｜归档累计 842 条",
    ]


def test_cli_reports_keyboard_interrupt_without_traceback(tmp_path, monkeypatch, capsys):
    def interrupting_fetch(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(fetch_cli, "fetch_history", interrupting_fetch)

    result = fetch_cli.main(["fetch", "--scope", "large", "--output", str(tmp_path / "large.jsonl")])

    assert result == 130
    assert "已取消抓取" in capsys.readouterr().err


def test_merge_keeps_later_input_for_duplicate_key_and_sorts_by_time(tmp_path):
    history_path = tmp_path / "history.jsonl"
    yaya_path = tmp_path / "yaya.jsonl"
    combined_path = tmp_path / "combined.jsonl"
    history_path.write_text("\n".join([
        json.dumps({"key": "same", "sortTime": 20, "content": {"text": "历史版本"}}, ensure_ascii=False),
        json.dumps({"key": "old", "sortTime": 10, "content": {"text": "旧"}}, ensure_ascii=False),
    ]) + "\n", encoding="utf-8")
    yaya_path.write_text("\n".join([
        json.dumps({"key": "same", "sortTime": 20, "content": {"text": "牙牙优先"}}, ensure_ascii=False),
        json.dumps({"key": "new", "sortTime": 30, "content": {"text": "新"}}, ensure_ascii=False),
    ]) + "\n", encoding="utf-8")

    report = merge_jsonl_files([history_path, yaya_path], combined_path)

    assert report.input_records == 4
    assert report.output_records == 3
    assert report.duplicate_keys == 1
    assert [row["key"] for row in read_jsonl(combined_path)] == ["old", "same", "new"]
    assert {row["key"]: row for row in read_jsonl(combined_path)}["same"]["content"]["text"] == "牙牙优先"


def test_merge_rejects_bad_input_without_replacing_destination(tmp_path):
    good_path = tmp_path / "good.jsonl"
    broken_path = tmp_path / "broken.jsonl"
    output_path = tmp_path / "combined.jsonl"
    good_path.write_text(json.dumps({"key": "ok", "sortTime": 1}) + "\n", encoding="utf-8")
    broken_path.write_text("not json\n", encoding="utf-8")
    output_path.write_text("existing\n", encoding="utf-8")

    with pytest.raises(Msg48DataError, match="broken.jsonl 第 1 行"):
        merge_jsonl_files([good_path, broken_path], output_path)

    assert output_path.read_text(encoding="utf-8") == "existing\n"


def test_cli_fetch_uses_safe_large_room_defaults(tmp_path):
    parser = build_parser()

    args = parser.parse_args([
        "fetch",
        "--scope", "large",
        "--output", str(tmp_path / "large.jsonl"),
    ])

    assert resolve_source_room_id(args.scope, args.source_room_id) == "1099633"
    assert args.start == "2022-07-18"
    assert args.end is None
    assert args.page_size == 1000


def test_cli_requires_a_small_room_source_id(tmp_path):
    parser = build_parser()

    args = parser.parse_args([
        "fetch",
        "--scope", "small",
        "--output", str(tmp_path / "small.jsonl"),
    ])

    assert resolve_source_room_id(args.scope, args.source_room_id) is None


def test_cli_parser_leaves_end_empty_for_runtime_today(tmp_path):
    args = build_parser().parse_args(["fetch", "--scope", "large", "--output", str(tmp_path / "large.jsonl")])
    assert args.end is None

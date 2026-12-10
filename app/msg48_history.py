"""Convert public msg48 search records into the local archive JSONL shape."""

import json
import socket
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


MSG48_BASE_URL = "https://msg48.org/"
MSG48_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Origin": MSG48_BASE_URL.rstrip("/"),
    "Referer": MSG48_BASE_URL,
}
ALL_MSG48_MESSAGE_TYPES = (
    "TEXT",
    "REPLY",
    "GIFT_TEXT",
    "EXPRESSIMAGE",
    "IMAGE",
    "GIFTREPLY",
    "LIVEPUSH",
    "AUDIO",
    "AGENT_QCHAT_GIFT_REPLY",
    "FLIPCARD",
    "AGENT_QCHAT_TEXT",
    "VIDEO",
    "AGENT_QCHAT_TEXT_REPLY",
    "FLIPCARD_AUDIO",
    "RED_PACKET_2025",
    "RED_PACKET_2024",
    "SHARE_POSTS",
    "SHARE_LIVE",
    "RED_PACKET_2023",
    "SHARE_VIDEO",
    "FLIPCARD_VIDEO",
    "ACTIVITY_SHARE",
    "RED_PACKET_MID_AUTUMN",
    "unknown",
    "SHARE_WEB",
    "SHARE_MUSIC",
    "AUDIO_REPLY",
    "AUDIO_GIFT_REPLY",
)


class Msg48DataError(ValueError):
    """The public response cannot be converted without losing its identity."""


class _RetryableMsg48Error(Exception):
    """Internal marker for transient HTTP failures."""


@dataclass(frozen=True)
class RoomCandidate:
    source_room_id: str
    room_name: str
    count: int


@dataclass(frozen=True)
class FetchReport:
    records_written: int
    windows_completed: int
    windows_skipped: int
    duplicate_keys: int
    failed_windows: list[str]


@dataclass(frozen=True)
class MergeReport:
    input_records: int
    output_records: int
    duplicate_keys: int


class Msg48HttpClient:
    """Small authenticated-state-free client for the public search endpoint."""

    def __init__(self, timeout_seconds: float = 20.0, retries: int = 3, opener=urlopen, sleep=time.sleep):
        self.timeout_seconds = timeout_seconds
        self.retries = retries
        self._opener = opener
        self._sleep = sleep

    def search(self, payload: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.retries):
            request = Request(
                urljoin(MSG48_BASE_URL, "api/search"),
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", **MSG48_BROWSER_HEADERS},
                method="POST",
            )
            try:
                with self._opener(request, timeout=self.timeout_seconds) as response:
                    if getattr(response, "status", 200) >= 500:
                        raise _RetryableMsg48Error("msg48 服务暂时不可用")
                    result = json.loads(response.read().decode("utf-8"))
                if not isinstance(result, dict) or not result.get("success"):
                    raise Msg48DataError(f"msg48 搜索失败：{result.get('error', '未知错误') if isinstance(result, dict) else '响应格式错误'}")
                return result
            except Msg48DataError:
                raise
            except HTTPError as exc:
                if exc.code < 500:
                    raise Msg48DataError(f"msg48 请求失败：HTTP {exc.code}") from exc
                last_error = exc
            except (_RetryableMsg48Error, URLError, TimeoutError, socket.timeout, OSError) as exc:
                last_error = exc
            if attempt + 1 < self.retries:
                self._sleep(attempt + 1)
        raise Msg48DataError(f"msg48 请求失败：{last_error}") from last_error


def build_search_payload(
    *,
    source_room_id: str,
    start_date: str,
    end_date: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    return {
        "query": "",
        "search_type": "ik_max_phrase",
        "room_id": source_room_id,
        "idol_type": "idol",
        "team_filter": "",
        "msg_types": list(ALL_MSG48_MESSAGE_TYPES),
        "user_id": "",
        "nickname": "",
        "nickname_search_type": "ik_max_phrase",
        "start_date": start_date,
        "end_date": end_date,
        "limit": limit,
        "offset": offset,
        "group_by": "none",
        "sort_order": "asc",
    }


def discover_rooms(client, member_id: str) -> list[RoomCandidate]:
    payload = build_search_payload(source_room_id="", start_date="", end_date="", limit=1000, offset=0)
    payload.update({"idol_type": "", "user_id": str(member_id), "group_by": "room"})
    response = client.search(payload)
    groups = response.get("groups", [])
    if not isinstance(groups, list):
        raise Msg48DataError("msg48 房间分组格式错误")
    candidates = []
    for group in groups:
        if not isinstance(group, dict) or group.get("serverId") in (None, ""):
            continue
        candidates.append(
            RoomCandidate(
                str(group["serverId"]),
                str(group.get("roomName") or group.get("ownerName") or "未命名房间"),
                int(group.get("count") or 0),
            )
        )
    return candidates


def fetch_history(
    client,
    *,
    scope: str,
    source_room_id: str,
    start_date: date,
    end_date: date,
    output_path: Path,
    checkpoint_path: Path,
    page_size: int = 1000,
    sleep=time.sleep,
    clock=time.monotonic,
    progress: Callable[[dict[str, Any]], None] | None = None,
) -> FetchReport:
    if start_date > end_date:
        raise Msg48DataError("开始日期不能晚于结束日期")
    if page_size < 1:
        raise Msg48DataError("每页数量必须大于 0")

    output_path = Path(output_path)
    checkpoint_path = Path(checkpoint_path)
    identity = {"scope": scope, "source_room_id": str(source_room_id), "output_path": str(output_path.resolve())}
    state = _load_checkpoint(checkpoint_path, identity, output_path)
    _validate_or_bind_output_identity(output_path, identity)
    completed = set(state["completed"])
    known_keys = _existing_keys(output_path)
    counters = {"records": 0, "completed": 0, "skipped": 0, "duplicates": 0}
    last_request_at: float | None = None

    def emit(event: dict[str, Any]):
        if progress is not None:
            progress(event)

    emit({
        "event": "start",
        "scope": scope,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_days": (end_date - start_date).days + 1,
        "initial_windows": ((end_date - start_date).days // 14) + 1,
    })

    def search_with_throttle(payload: dict[str, Any]) -> dict[str, Any]:
        nonlocal last_request_at
        if last_request_at is not None:
            sleep(max(0.0, 0.8 - (clock() - last_request_at)))
        response = client.search(payload)
        last_request_at = clock()
        return response

    def persist():
        state["completed"] = sorted(completed)
        _write_checkpoint(checkpoint_path, state)

    def process_window(window_start: date, window_end: date):
        window_key = _window_key(window_start, window_end)
        if window_key in completed:
            counters["skipped"] += 1
            emit({"event": "window_skipped", "start_date": window_start.isoformat(), "end_date": window_end.isoformat()})
            return

        records_before = counters["records"]
        duplicates_before = counters["duplicates"]
        emit({"event": "window_start", "start_date": window_start.isoformat(), "end_date": window_end.isoformat()})

        response = search_with_throttle(
            build_search_payload(
                source_room_id=str(source_room_id),
                start_date=window_start.isoformat(),
                end_date=window_end.isoformat(),
                limit=page_size,
                offset=0,
            )
        )
        total_count = _response_count(response)
        if total_count >= 10000:
            if window_start == window_end:
                raise Msg48DataError(f"{window_start.isoformat()} 的结果达到 10000 条上限，无法安全导出")
            midpoint = window_start + timedelta(days=(window_end - window_start).days // 2)
            process_window(window_start, midpoint)
            process_window(midpoint + timedelta(days=1), window_end)
            completed.add(window_key)
            persist()
            emit({"event": "window_split", "start_date": window_start.isoformat(), "end_date": window_end.isoformat()})
            return

        results = _response_results(response)
        _validate_page_results(total_count, 0, page_size, results)
        _append_records(output_path, results, scope, known_keys, counters)
        offset = len(results)
        while offset < total_count:
            next_response = search_with_throttle(
                build_search_payload(
                    source_room_id=str(source_room_id),
                    start_date=window_start.isoformat(),
                    end_date=window_end.isoformat(),
                    limit=page_size,
                    offset=offset,
                )
            )
            next_total_count = _response_count(next_response)
            if next_total_count != total_count:
                raise Msg48DataError("msg48 分页 total_count 前后不一致")
            results = _response_results(next_response)
            _validate_page_results(total_count, offset, page_size, results)
            _append_records(output_path, results, scope, known_keys, counters)
            offset += len(results)

        completed.add(window_key)
        counters["completed"] += 1
        persist()
        emit({
            "event": "window_complete",
            "start_date": window_start.isoformat(),
            "end_date": window_end.isoformat(),
            "new_records": counters["records"] - records_before,
            "duplicate_records": counters["duplicates"] - duplicates_before,
            "archive_records": len(known_keys),
        })

    cursor = start_date
    while cursor <= end_date:
        window_end = min(cursor + timedelta(days=13), end_date)
        process_window(cursor, window_end)
        cursor = window_end + timedelta(days=1)

    return FetchReport(counters["records"], counters["completed"], counters["skipped"], counters["duplicates"], [])


def _response_count(response: dict[str, Any]) -> int:
    if "total_count" not in response:
        raise Msg48DataError("msg48 响应缺少 total_count")
    try:
        total_count = int(response["total_count"])
    except (TypeError, ValueError) as exc:
        raise Msg48DataError("msg48 total_count 格式错误") from exc
    if total_count < 0:
        raise Msg48DataError("msg48 total_count 不能为负数")
    return total_count


def _response_results(response: dict[str, Any]) -> list[dict[str, Any]]:
    if "results" not in response:
        raise Msg48DataError("msg48 响应缺少 results")
    results = response["results"]
    if not isinstance(results, list) or not all(isinstance(item, dict) for item in results):
        raise Msg48DataError("msg48 results 格式错误")
    return results


def _validate_page_results(total_count: int, offset: int, page_size: int, results: list[dict[str, Any]]):
    expected_count = min(page_size, total_count - offset)
    if len(results) != expected_count:
        raise Msg48DataError(
            f"msg48 结果数量与 total_count 不一致：offset={offset}，应为 {expected_count}，实际为 {len(results)}"
        )


def _append_records(output_path: Path, results: list[dict[str, Any]], scope: str, known_keys: set[str], counters: dict[str, int]):
    if not results:
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("a", encoding="utf-8", newline="\n") as output:
        for result in results:
            record = normalize_msg48_result(result, source_scope=scope)
            key = record["key"]
            if key in known_keys:
                counters["duplicates"] += 1
                continue
            output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            known_keys.add(key)
            counters["records"] += 1


def _existing_keys(output_path: Path) -> set[str]:
    if not output_path.exists():
        return set()
    keys = set()
    for line_number, line in enumerate(output_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise Msg48DataError(f"已有输出第 {line_number} 行不是 JSON") from exc
        if not isinstance(value, dict) or not value.get("key"):
            raise Msg48DataError(f"已有输出第 {line_number} 行缺少 key")
        keys.add(str(value["key"]))
    return keys


def _window_key(start: date, end: date) -> str:
    return f"{start.isoformat()}:{end.isoformat()}"


def _load_checkpoint(checkpoint_path: Path, identity: dict[str, str], output_path: Path) -> dict[str, Any]:
    if not checkpoint_path.exists():
        return {"identity": identity, "completed": []}
    try:
        state = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Msg48DataError("检查点文件不是有效 JSON") from exc
    if not isinstance(state, dict) or state.get("identity") != identity or not isinstance(state.get("completed"), list):
        raise Msg48DataError("检查点与本次抓取参数不匹配")
    if state["completed"] and not output_path.exists():
        raise Msg48DataError("检查点存在但输出文件缺失，无法安全续跑")
    return state


def _write_checkpoint(checkpoint_path: Path, state: dict[str, Any]):
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
    temporary_path.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    temporary_path.replace(checkpoint_path)


def _validate_or_bind_output_identity(output_path: Path, identity: dict[str, str]):
    identity_path = output_path.with_suffix(output_path.suffix + ".identity.json")
    if identity_path.exists():
        try:
            saved_identity = json.loads(identity_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise Msg48DataError("输出文件身份标记不是有效 JSON") from exc
        if saved_identity != identity:
            raise Msg48DataError("输出文件已绑定到另一个房间或范围，不能混用")
        return
    if output_path.exists():
        raise Msg48DataError("已有输出文件没有身份标记，不能安全追加；请使用新的输出路径")
    identity_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = identity_path.with_suffix(identity_path.suffix + ".tmp")
    temporary_path.write_text(json.dumps(identity, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    temporary_path.replace(identity_path)


def normalize_msg48_result(result: dict[str, Any], *, source_scope: str) -> dict[str, Any]:
    required_fields = ("id", "timestamp", "msg_time", "user_id", "nickname")
    for field in required_fields:
        if result.get(field) in (None, ""):
            raise Msg48DataError(f"msg48 记录缺少字段：{field}")

    message_type = result.get("msgType") or result.get("msg_type")
    if not message_type:
        raise Msg48DataError("msg48 记录缺少字段：msgType")

    content = _normalize_content(result.get("content"), str(message_type))
    avatar = result.get("avatar")
    avatar_url = urljoin(MSG48_BASE_URL, avatar) if isinstance(avatar, str) and avatar else None

    return {
        "schemaVersion": 1,
        "key": str(result["id"]),
        "sortTime": int(result["timestamp"]),
        "timeStr": str(result["msg_time"]),
        "messageType": str(message_type),
        "sender": {
            "name": str(result["nickname"]),
            "avatarUrl": avatar_url,
            "userId": str(result["user_id"]),
            "roleId": result.get("channel_role"),
        },
        "content": content,
        "source": {
            "provider": "msg48",
            "scope": source_scope,
            "sourceRoomId": str(result.get("room_id", "")),
            "sourceServerId": str(result.get("server_id", "")),
        },
    }


def _normalize_content(value: Any, message_type: str) -> dict[str, Any]:
    if isinstance(value, dict):
        content = dict(value)
    elif isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        content = dict(parsed) if isinstance(parsed, dict) else {"text": value}
    else:
        content = {"text": "" if value is None else str(value)}
    content.setdefault("messageType", message_type)
    return content


def merge_jsonl_files(input_paths: list[Path], output_path: Path) -> MergeReport:
    """Merge compatible JSONL exports, preserving the later file on key collisions."""
    records_by_key: dict[str, dict[str, Any]] = {}
    input_records = 0
    duplicate_keys = 0

    # Read and validate every source before touching the destination.
    for input_path in input_paths:
        for record in _read_compatible_jsonl(input_path):
            input_records += 1
            key = str(record["key"])
            if key in records_by_key:
                duplicate_keys += 1
            records_by_key[key] = record

    sorted_records = sorted(records_by_key.values(), key=_record_sort_key)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    try:
        with temporary_path.open("w", encoding="utf-8", newline="\n") as output:
            for record in sorted_records:
                output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        temporary_path.replace(output_path)
    except OSError:
        if temporary_path.exists():
            temporary_path.unlink()
        raise

    return MergeReport(
        input_records=input_records,
        output_records=len(sorted_records),
        duplicate_keys=duplicate_keys,
    )


def _read_compatible_jsonl(input_path: Path) -> list[dict[str, Any]]:
    if not input_path.exists():
        raise Msg48DataError(f"找不到输入文件：{input_path}")

    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(input_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise Msg48DataError(f"{input_path.name} 第 {line_number} 行不是 JSON") from exc
        if not isinstance(record, dict) or not record.get("key"):
            raise Msg48DataError(f"{input_path.name} 第 {line_number} 行缺少 key")
        _record_sort_key(record, input_path.name, line_number)
        records.append(record)
    return records


def _record_sort_key(record: dict[str, Any], file_name: str = "输出记录", line_number: int = 0) -> int:
    value = record.get("sortTime")
    if isinstance(value, bool):
        value = None
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            pass

    time_str = record.get("timeStr")
    if isinstance(time_str, str):
        try:
            return int(datetime.fromisoformat(time_str.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            pass
    location = f" 第 {line_number} 行" if line_number else ""
    raise Msg48DataError(f"{file_name}{location} 缺少可排序的 sortTime/timeStr")

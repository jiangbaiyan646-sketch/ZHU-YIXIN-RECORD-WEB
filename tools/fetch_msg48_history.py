"""Fetch public msg48 history into the archive's JSONL format."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.msg48_history import Msg48DataError, Msg48HttpClient, discover_rooms, fetch_history, merge_jsonl_files


DEFAULT_MEMBER_ID = "530452"
DEFAULT_LARGE_ROOM_SOURCE_ID = "1099633"
DEFAULT_START_DATE = "2022-07-18"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="从 msg48 公开检索接口抓取朱怡欣口袋历史消息；不会自动执行抓取。"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser("discover", help="列出该成员可用的来源房间，供人工确认")
    discover.add_argument("--member-id", default=DEFAULT_MEMBER_ID, help="小偶像用户 ID")

    fetch = subparsers.add_parser("fetch", help="抓取一个已确认的房间，支持安全续跑")
    fetch.add_argument("--scope", choices=("large", "small"), required=True, help="房间类型，输出和检查点必须分开")
    fetch.add_argument("--source-room-id", help="msg48 检索使用的来源房间 ID；大房间默认 1099633")
    fetch.add_argument("--start", default=DEFAULT_START_DATE, help="开始日期，YYYY-MM-DD")
    fetch.add_argument("--end", help="结束日期，YYYY-MM-DD；默认使用运行电脑当天日期")
    fetch.add_argument("--output", type=Path, required=True, help="输出 JSONL 文件")
    fetch.add_argument("--checkpoint", type=Path, help="续跑检查点文件；默认与输出同目录")
    fetch.add_argument("--page-size", type=int, default=1000, help="每次请求条数，最大 1000")

    merge = subparsers.add_parser("merge", help="合并历史抓取和牙牙 JSONL，后面的输入优先")
    merge.add_argument("--input", type=Path, action="append", required=True, help="输入 JSONL；可重复传入，后面优先")
    merge.add_argument("--output", type=Path, required=True, help="合并后的 JSONL 文件")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "discover":
            rooms = discover_rooms(Msg48HttpClient(), args.member_id)
            print(json.dumps([asdict(room) for room in rooms], ensure_ascii=False, indent=2))
            return 0

        if args.command == "fetch":
            source_room_id = resolve_source_room_id(args.scope, args.source_room_id)
            if not source_room_id:
                raise Msg48DataError("小房间必须先运行 discover 并手动填写 --source-room-id")
            if args.page_size < 1 or args.page_size > 1000:
                raise Msg48DataError("--page-size 必须在 1 到 1000 之间")
            start_date = _parse_date(args.start, "--start")
            end_date = _parse_date(args.end or date.today().isoformat(), "--end")
            checkpoint = args.checkpoint or args.output.with_suffix(args.output.suffix + f".{args.scope}.checkpoint.json")
            report = fetch_history(
                Msg48HttpClient(),
                scope=args.scope,
                source_room_id=source_room_id,
                start_date=start_date,
                end_date=end_date,
                output_path=args.output,
                checkpoint_path=checkpoint,
                page_size=args.page_size,
                progress=make_progress_reporter(lambda line: print(line, flush=True)),
            )
            print(
                f"抓取成功：本次新增 {report.records_written} 条｜跳过重复 {report.duplicate_keys} 条｜"
                f"完成 {report.windows_completed} 段、续跑跳过 {report.windows_skipped} 段",
                flush=True,
            )
            print(f"输出文件：{args.output}\n检查点：{checkpoint}", flush=True)
            return 0

        if args.command == "merge":
            report = merge_jsonl_files(args.input, args.output)
            print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
            return 0
    except Msg48DataError as exc:
        print(f"抓取失败：{exc}\n已保留现有输出和检查点；修复问题后运行同一命令即可续跑。", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已取消抓取：现有输出和检查点已保留；再次运行同一命令即可续跑。", file=sys.stderr)
        return 130
    return 1


def _parse_date(value: str, flag_name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise Msg48DataError(f"{flag_name} 必须是 YYYY-MM-DD，例如 2022-07-18") from exc


def resolve_source_room_id(scope: str, source_room_id: str | None) -> str | None:
    if source_room_id:
        return source_room_id
    if scope == "large":
        return DEFAULT_LARGE_ROOM_SOURCE_ID
    return None


def make_progress_reporter(printer):
    """Return a human-readable, line-buffered renderer for fetch progress events."""
    labels = {"large": "大房间", "small": "小房间"}

    def report(event):
        kind = event["event"]
        if kind == "start":
            printer(
                f"开始抓取：{labels.get(event['scope'], event['scope'])}｜"
                f"{event['start_date']} 至 {event['end_date']}｜共 {event['total_days']} 天、"
                f"{event['initial_windows']} 个初始时间段"
            )
        elif kind == "window_start":
            printer(f"正在抓取：{event['start_date']} 至 {event['end_date']}……")
        elif kind == "window_complete":
            printer(
                f"完成：{event['start_date']} 至 {event['end_date']}｜本段新增 {event['new_records']} 条、"
                f"重复 {event['duplicate_records']} 条｜归档累计 {event['archive_records']} 条"
            )
        elif kind == "window_skipped":
            printer(f"续跑跳过：{event['start_date']} 至 {event['end_date']}（已完成）")
        elif kind == "window_split":
            printer(f"已细分：{event['start_date']} 至 {event['end_date']}（结果接近上限）")

    return report


if __name__ == "__main__":
    raise SystemExit(main())

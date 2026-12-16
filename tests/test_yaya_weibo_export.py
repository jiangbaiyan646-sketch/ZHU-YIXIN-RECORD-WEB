from datetime import date

import pytest

from tools.export_yaya_weibo import collect_posts, export_posts, organize_posts, parse_post, run_range_export, validate_request


def test_parse_post_keeps_date_only_and_all_image_urls():
    raw = {
        "msgidClient": "msg-7",
        "msgTime": 1591444800000,  # 2020-06-06 20:00 in Shanghai
        "bodys": "fallback",
        "extInfo": '{"content":"正文","coverUrlList":["https://example.com/1.jpg","https://example.com/2.jpg"]}',
    }

    post = parse_post(raw)

    assert post["date"] == "2020-06-06"
    assert post["text"] == "正文"
    assert post["images"] == ["https://example.com/1.jpg", "https://example.com/2.jpg"]
    assert post["id"] == "msg-7"


def test_organize_posts_numbers_same_day_in_publication_order():
    posts = [
        {"id": "late", "date": "2020-06-06", "timestamp": 1591444800000},
        {"id": "early", "date": "2020-06-06", "timestamp": 1591430400000},
        {"id": "older", "date": "2020-06-05", "timestamp": 1591344000000},
    ]

    organized = organize_posts(posts)

    assert [(p["id"], p["folder"]) for p in organized] == [
        ("early", "2020-06-06_001"),
        ("late", "2020-06-06_002"),
        ("older", "2020-06-05_001"),
    ]


def test_validate_request_includes_dates_and_rejects_empty_selection():
    assert validate_request("2023-11-01", "2023-11-30", True, False) == (
        date(2023, 11, 1), date(2023, 11, 30)
    )
    with pytest.raises(ValueError, match="至少选择"):
        validate_request("2023-11-01", "2023-11-30", False, False)
    with pytest.raises(ValueError, match="结束日期"):
        validate_request("2023-12-01", "2023-11-30", True, True)
    with pytest.raises(ValueError, match="日期格式"):
        validate_request("2023/11/01", "2023-11-30", True, True)


def test_collect_posts_filters_inclusive_range_and_stops_after_start(monkeypatch):
    pages = [
        ([{"msgidClient": "new", "msgTime": 1701388800000, "extInfo": "{}"},
          {"msgidClient": "end", "msgTime": 1701302400000, "extInfo": "{}"}], 9),
        ([{"msgidClient": "end", "msgTime": 1701302400000, "extInfo": "{}"},
          {"msgidClient": "start", "msgTime": 1698768000000, "extInfo": "{}"},
          {"msgidClient": "old", "msgTime": 1698681600000, "extInfo": "{}"}], 8),
    ]
    cursors = []

    def fake_fetch(_settings, cursor, _owner_id):
        cursors.append(cursor)
        return pages[len(cursors) - 1]

    monkeypatch.setattr("tools.export_yaya_weibo.fetch_page", fake_fetch)
    events = []
    posts, errors = collect_posts({}, date(2023, 11, 1), date(2023, 11, 30), events.append)

    assert {post["id"] for post in posts} == {"start", "end"}
    assert errors == []
    assert cursors == [0, 9]
    assert [event["page"] for event in events if event["type"] == "scan"] == [1, 2]


def test_collect_posts_reports_page_failure_as_incomplete(monkeypatch):
    def fail(_settings, _cursor, _owner_id):
        raise TimeoutError("slow")

    monkeypatch.setattr("tools.export_yaya_weibo.fetch_page", fail)
    posts, errors = collect_posts({}, date(2023, 11, 1), date(2023, 11, 30))
    assert posts == []
    assert errors[0]["kind"] == "page"
    assert "slow" in errors[0]["reason"]


def test_page_failure_report_has_traceback_but_no_login_token(tmp_path, monkeypatch):
    token = "private-login-token-123"

    def fail(_settings, _cursor, _owner_id):
        raise FileNotFoundError(f"missing runtime file near {token}")

    monkeypatch.setattr("tools.export_yaya_weibo.fetch_page", fail)
    result = run_range_export({"p48Token": token}, "2023-11-01", "2023-11-30", True, False, tmp_path)
    report = (result["output"] / "失败清单.json").read_text(encoding="utf-8")
    diagnostic = (result["output"] / "诊断日志.txt").read_text(encoding="utf-8")

    assert "in fail" in report
    assert "FileNotFoundError" in report
    assert token not in report
    assert "in fail" in diagnostic
    assert token not in diagnostic


def test_collect_posts_reports_malformed_item_without_stopping_page(monkeypatch):
    good = {"msgidClient": "valid", "msgTime": 1701216000000, "extInfo": "{}"}
    monkeypatch.setattr("tools.export_yaya_weibo.fetch_page", lambda _settings, _cursor, _owner_id: ([None, good], 0))

    posts, errors = collect_posts({}, date(2023, 11, 1), date(2023, 11, 30))

    assert [post["id"] for post in posts] == ["valid"]
    assert errors[0]["kind"] == "post"


def test_export_posts_text_only_does_not_download_images(tmp_path, monkeypatch):
    def should_not_download(*_args):
        raise AssertionError("image download should not happen")

    monkeypatch.setattr("tools.export_yaya_weibo._download_image", should_not_download)
    post = {"id": "p1", "date": "2023-11-29", "timestamp": 1701216000000, "text": "你好", "images": ["https://example.com/1.jpg"]}
    events = []
    report = export_posts([post], tmp_path, save_text=True, save_images=False, emit=events.append)

    assert (tmp_path / "2023-11-29_001" / "微博.txt").read_text(encoding="utf-8") == "日期：2023-11-29\n\n你好\n"
    assert not list(tmp_path.rglob("图片_*"))
    assert report[0]["images"] == []
    assert events[-1]["completed"] == 1
    assert events[-1]["date"] == "2023-11-29"


def test_export_posts_images_only_records_image_failure_and_continues(tmp_path, monkeypatch):
    calls = []

    def download(url, destination):
        calls.append(url)
        if url.endswith("bad.jpg"):
            raise TimeoutError("slow")
        target = destination.with_suffix(".jpg")
        target.write_bytes(b"\xff\xd8\xff" + b"x" * 100)
        return target.name

    monkeypatch.setattr("tools.export_yaya_weibo._download_image", download)
    post = {"id": "p2", "date": "2023-11-27", "timestamp": 1701043200000, "text": "不要保存", "images": ["https://example.com/bad.jpg", "https://example.com/good.jpg"]}
    report = export_posts([post], tmp_path, save_text=False, save_images=True)

    assert not list(tmp_path.rglob("微博.txt"))
    assert len(report[0]["images"]) == 1
    assert report[0]["failed_images"] == [{"number": 1, "reason": "TimeoutError"}]
    assert calls == ["https://example.com/bad.jpg", "https://example.com/bad.jpg", "https://example.com/good.jpg"]


def test_run_range_export_creates_new_folder_and_writes_failure_summary(tmp_path, monkeypatch):
    def fake_collect(_settings, _start, _end, _emit, _owner_id):
        return [], [{"kind": "page", "date": "未知", "id": "", "reason": "第 2 页读取失败"}]

    monkeypatch.setattr("tools.export_yaya_weibo.collect_posts", fake_collect)
    first = run_range_export({}, "2023-11-01", "2023-11-30", True, False, tmp_path)
    second = run_range_export({}, "2023-11-01", "2023-11-30", True, False, tmp_path)

    assert first["output"] != second["output"]
    assert first["incomplete"] is True
    assert first["errors"][0]["kind"] == "page"
    assert (first["output"] / "失败清单.json").exists()


def test_selected_account_id_reaches_page_request_and_output_name(tmp_path, monkeypatch):
    owner_ids = []

    def fake_fetch(_settings, _cursor, owner_id):
        owner_ids.append(owner_id)
        return [], 0

    monkeypatch.setattr("tools.export_yaya_weibo.fetch_page", fake_fetch)
    result = run_range_export({}, "2023-11-01", "2023-11-30", True, False, tmp_path,
                              owner_name="柏欣妤", owner_id="614528")

    assert owner_ids == ["614528"]
    assert result["output"].name.startswith("柏欣妤微博_")

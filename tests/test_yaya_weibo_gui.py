import pytest

from tools.yaya_weibo_gui import (
    build_request,
    format_date_range,
    format_summary,
    load_output_directory,
    save_output_directory,
    resolve_yaya_settings,
    load_yaya_directory,
    save_yaya_directory,
)


def test_build_request_rejects_impossible_date_and_empty_content(tmp_path):
    with pytest.raises(ValueError, match="日期无效"):
        build_request((2023, 2, 30), (2023, 3, 1), True, True, str(tmp_path))
    with pytest.raises(ValueError, match="至少选择"):
        build_request((2023, 11, 1), (2023, 11, 30), False, False, str(tmp_path))


def test_build_request_returns_inclusive_iso_dates_and_output(tmp_path):
    result = build_request((2023, 11, 1), (2023, 11, 30), True, False, str(tmp_path))
    assert result == ("2023-11-01", "2023-11-30", True, False, tmp_path, "朱怡欣", "530452")


def test_build_request_selects_bai_xinyu_and_rejects_unknown_account(tmp_path):
    result = build_request((2023, 11, 1), (2023, 11, 30), True, True, str(tmp_path), "柏欣妤")
    assert result[-2:] == ("柏欣妤", "614528")
    with pytest.raises(ValueError, match="账号"):
        build_request((2023, 11, 1), (2023, 11, 30), True, True, str(tmp_path), "未知")


def test_format_summary_reports_partial_failure_and_incomplete_page(tmp_path):
    result = {
        "output": tmp_path,
        "posts": [{"id": "one"}, {"id": "two"}],
        "errors": [
            {"kind": "image", "date": "2023-11-29", "id": "two", "reason": "第 2 张图片失败"},
            {"kind": "page", "date": "未知", "id": "", "reason": "第 8 页读取失败"},
        ],
        "incomplete": True,
    }
    summary = format_summary(result)
    assert "已处理 2 条" in summary
    assert "1 条有失败项" in summary
    assert "不完整" in summary


def test_format_summary_repeats_actual_account_and_date_range(tmp_path):
    result = {
        "output": tmp_path,
        "posts": [{"id": "one"}],
        "errors": [],
        "incomplete": False,
        "account": "柏欣妤",
        "start": "2023-01-01",
        "end": "2023-11-30",
    }
    assert "柏欣妤 · 2023-01-01 至 2023-11-30" in format_summary(result)


def test_date_range_preview_makes_selected_month_unambiguous():
    assert format_date_range("柏欣妤", (2023, 1, 1), (2023, 11, 30)) == (
        "当前选择：柏欣妤 · 2023-01-01 至 2023-11-30（含起止日期）"
    )


def test_output_directory_is_restored_after_restart(tmp_path):
    config = tmp_path / "settings.json"
    chosen = tmp_path / "another-folder"
    save_output_directory(chosen, config)
    assert load_output_directory(config) == chosen


def test_output_directory_uses_default_for_missing_or_invalid_config(tmp_path):
    from tools.yaya_weibo_gui import DEFAULT_OUTPUT

    config = tmp_path / "settings.json"
    assert load_output_directory(config) == DEFAULT_OUTPUT
    config.write_text("not json", encoding="utf-8")
    assert load_output_directory(config) == DEFAULT_OUTPUT


def test_yaya_settings_are_found_in_current_users_roaming_folder(tmp_path):
    folder = tmp_path / "牙牙消息"
    folder.mkdir()
    (folder / "settings.json").write_text('{"p48Token":"own-login"}', encoding="utf-8")
    assert resolve_yaya_settings(None, tmp_path) == folder / "settings.json"


def test_manually_selected_yaya_folder_is_remembered_without_credentials(tmp_path):
    folder = tmp_path / "custom"
    folder.mkdir()
    (folder / "settings.json").write_text('{"p48Token":"secret"}', encoding="utf-8")
    config = tmp_path / "exporter.json"
    output = tmp_path / "saved-output"
    save_output_directory(output, config)
    save_yaya_directory(folder, config)
    assert load_yaya_directory(config) == folder
    assert load_output_directory(config) == output
    assert "secret" not in config.read_text(encoding="utf-8")
    assert resolve_yaya_settings(load_yaya_directory(config), tmp_path) == folder / "settings.json"


def test_missing_or_unlogged_yaya_folder_is_not_accepted(tmp_path):
    folder = tmp_path / "program-installation"
    folder.mkdir()
    assert resolve_yaya_settings(folder, tmp_path) is None
    (folder / "settings.json").write_text('{"p48Token":""}', encoding="utf-8")
    assert resolve_yaya_settings(folder, tmp_path) is None

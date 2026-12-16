from zipfile import ZipFile

import pytest

from tools.build_yaya_portable import check_tkinter_build_environment, create_portable_zip
from tools.yaya_weibo_gui import default_output_directory


def test_frozen_program_defaults_to_users_documents(tmp_path):
    assert default_output_directory(frozen=True, home=tmp_path) == tmp_path / "Documents" / "牙牙微博导出"


def test_portable_zip_contains_only_program_and_readme(tmp_path):
    program = tmp_path / "program"
    program.mkdir()
    (program / "牙牙微博抓取.exe").write_bytes(b"fake-executable")
    readme = tmp_path / "使用说明.txt"
    readme.write_text("请先登录牙牙消息", encoding="utf-8")
    archive = create_portable_zip(program, readme, tmp_path / "portable.zip")
    with ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {"牙牙微博抓取/牙牙微博抓取.exe", "使用说明.txt"}


def test_portable_zip_rejects_settings_and_exports(tmp_path):
    program = tmp_path / "program"
    program.mkdir()
    (program / "牙牙微博抓取.exe").write_bytes(b"fake-executable")
    (program / "settings.json").write_text('{"p48Token":"secret"}', encoding="utf-8")
    readme = tmp_path / "使用说明.txt"
    readme.write_text("说明", encoding="utf-8")
    with pytest.raises(ValueError, match="敏感"):
        create_portable_zip(program, readme, tmp_path / "portable.zip")


def test_build_rejects_python_without_working_tkinter(monkeypatch):
    class FailedProbe:
        returncode = 1
        stderr = "TclError: Can't find a usable init.tcl"

    monkeypatch.setattr("tools.build_yaya_portable.subprocess.run", lambda *args, **kwargs: FailedProbe())
    with pytest.raises(RuntimeError, match="tkinter"):
        check_tkinter_build_environment()

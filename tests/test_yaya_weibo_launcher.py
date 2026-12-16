from pathlib import Path


def test_windows_launcher_has_cmd_compatible_line_endings():
    launcher = Path(__file__).resolve().parents[1] / "启动牙牙微博抓取.cmd"
    data = launcher.read_bytes()

    assert b"\r\n" in data
    assert b"\n" not in data.replace(b"\r\n", b"")

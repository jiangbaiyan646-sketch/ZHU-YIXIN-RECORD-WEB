"""Build a Windows onedir ZIP for the 牙牙微博抓取 window."""

from datetime import datetime
from pathlib import Path
import ssl
import subprocess
import sys
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PROGRAM_NAME = "牙牙微博抓取"


def check_tkinter_build_environment():
    """Do not build a GUI bundle when PyInstaller cannot discover Tcl/Tk."""
    probe = subprocess.run(
        [sys.executable, "-c", "import tkinter; window = tkinter.Tk(); window.withdraw(); window.destroy()"],
        capture_output=True,
        text=True,
    )
    if probe.returncode:
        raise RuntimeError(
            "当前 Python 无法正常启动 tkinter，打包会生成无法运行的 EXE。"
            "请在带有完整 Tcl/Tk 的 Python 环境中重新运行打包脚本。\n"
            + probe.stderr.strip()
        )


def create_portable_zip(program_directory, readme_path, archive_path):
    program_directory = Path(program_directory)
    readme_path = Path(readme_path)
    archive_path = Path(archive_path)
    if not (program_directory / f"{PROGRAM_NAME}.exe").is_file():
        raise ValueError("未找到打包后的程序文件")
    files = [path for path in program_directory.rglob("*") if path.is_file()]
    for path in files:
        parts = {part.casefold() for part in path.relative_to(program_directory).parts}
        if parts & {"settings.json", "exports", "导出清单.json", "失败清单.json", "微博.txt"}:
            raise ValueError(f"敏感或导出文件不应进入压缩包：{path.name}")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_path.exists():
        raise FileExistsError(f"不覆盖已有压缩包：{archive_path}")
    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, f"{PROGRAM_NAME}/{path.relative_to(program_directory).as_posix()}")
        archive.write(readme_path, "使用说明.txt")
    return archive_path


def main():
    check_tkinter_build_environment()
    build_id = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:6]}"
    staging = ROOT / "build" / f"yaya-portable-{build_id}"
    archive = ROOT / "dist" / f"牙牙微博抓取-便携版-{build_id}.zip"
    command = [
        sys.executable, "-m", "PyInstaller", "--windowed", "--onedir",
        "--name", PROGRAM_NAME, "--paths", str(ROOT),
        "--distpath", str(staging / "dist"),
        "--workpath", str(staging / "work"),
        "--specpath", str(staging / "spec"),
    ]
    ssl_support_file = Path(ssl.__file__).with_name("codex-rejected-cas.pem")
    if ssl_support_file.is_file():
        command.extend(["--add-data", f"{ssl_support_file};."])
    command.append(str(ROOT / "tools" / "yaya_portable_entry.py"))
    subprocess.run(command, cwd=ROOT, check=True)
    result = create_portable_zip(staging / "dist" / PROGRAM_NAME, ROOT / "docs" / "yaya-weibo-portable-readme.txt", archive)
    print(result)


if __name__ == "__main__":
    main()

@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m tools.yaya_weibo_gui
) else (
    echo Python environment not found: .venv\Scripts\pythonw.exe
    echo Please install project dependencies first.
    pause
)

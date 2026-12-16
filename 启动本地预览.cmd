@echo off
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -u -m scripts.local_preview
if errorlevel 1 pause

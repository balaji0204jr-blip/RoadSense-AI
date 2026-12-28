@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install "ultralytics>=8.3,<9"
pause

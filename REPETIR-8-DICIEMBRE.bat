@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000/ & start http://127.0.0.1:8000/editor"
.venv\Scripts\python -m tramo.server --replay
pause

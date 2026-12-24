@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000/ & start http://127.0.0.1:8000/editor"
rem The bot lives on the internet: two at the same time would take the messages from each other
.venv\Scripts\python -m tramo.server --no-telegram
pause

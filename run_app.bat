@echo off
rem Starts the Streamlit UI with the project's venv (no activation needed).
rem Double-click this file; the browser opens at http://localhost:8501
rem Close this window (or press Ctrl+C) to stop the app.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The .venv folder is missing. See "Installation" in README.md.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run app.py
pause

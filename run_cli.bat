@echo off
rem Runs main.py with the project's venv and passes all arguments through.
rem Example:  run_cli.bat sample_materials --mode api
rem Relative folder paths are resolved from the folder you run this from.
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo The .venv folder is missing. See "Installation" in README.md.
    exit /b 1
)
if "%~1"=="" (
    echo Usage: run_cli.bat ^<materials_folder^> [--mode api^|adk^|both]
    echo Example: run_cli.bat sample_materials --mode api
    pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*

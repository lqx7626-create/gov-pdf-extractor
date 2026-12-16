@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.14 -m venv .venv
if not exist ".venv\Scripts\python.exe" exit /b 1
if exist "wheels\pymupdf-*.whl" (
  ".venv\Scripts\python.exe" -m pip install --no-index --find-links wheels -r backend\requirements.txt
) else (
  ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
)
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip check

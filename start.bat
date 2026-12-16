@echo off
cd /d "%~dp0"
if not exist ".venv\ready-word" (
  call install.bat
  if errorlevel 1 (
    echo Check Python 3.14 x64 and the network or offline wheels folder.
    pause
    exit /b 1
  )
  echo ok>.venv\ready-word
)
".venv\Scripts\python.exe" backend\launch.py
if errorlevel 1 pause

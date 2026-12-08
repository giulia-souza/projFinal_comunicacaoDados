@echo off
chcp 65001 >nul

if not exist ".venv" (
    python -m venv .venv
)

call .venv\Scripts\activate.bat

if exist "requirements.txt" (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

cmd /k
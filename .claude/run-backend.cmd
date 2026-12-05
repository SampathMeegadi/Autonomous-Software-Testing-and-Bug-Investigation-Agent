@echo off
cd /d "%~dp0..\backend"
venv\Scripts\python.exe -m uvicorn main:app --port 8000

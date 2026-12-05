@echo off
rem Backend with automatic failure investigation off (no AI provider calls on failures)
set AUTO_INVESTIGATE_FAILURES=false
cd /d "%~dp0..\backend"
venv\Scripts\python.exe -m uvicorn main:app --port 8000

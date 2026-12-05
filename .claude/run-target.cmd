@echo off
cd /d "%~dp0..\target_app"
..\backend\venv\Scripts\python.exe -m uvicorn app:app --port 8080

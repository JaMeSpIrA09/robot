@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Setting up Haro for the first time...
  py -3 -m venv .venv 2>NUL || python -m venv .venv
)
if not exist .venv\haro_ready.txt (
  .venv\Scripts\python -m pip install -r requirements.txt && echo ok> .venv\haro_ready.txt
)
.venv\Scripts\python haro.py %*
pause

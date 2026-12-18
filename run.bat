@echo off
REM Double-click me on Windows. First run sets everything up, then Swarify starts.
cd /d %~dp0
if not exist venv (
    echo Setting up Swarify for the first time...
    py -m venv venv || python -m venv venv
    venv\Scripts\pip install -r requirements.txt
)
venv\Scripts\python swarify.py %*
pause

@echo off
cd /d "%~dp0"
set "APP_PYTHON=%LocalAppData%\Programs\Python\Python312\python.exe"
if not exist "%APP_PYTHON%" set "APP_PYTHON=python"
"%APP_PYTHON%" -m pip install --upgrade pip
"%APP_PYTHON%" -m pip install -r requirements.txt
pause

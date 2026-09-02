@echo off
cd /d "%~dp0"
set TF_CPP_MIN_LOG_LEVEL=3
set GLOG_minloglevel=3
set "APP_PYTHON=%LocalAppData%\Programs\Python\Python312\python.exe"
if not exist "%APP_PYTHON%" set "APP_PYTHON=python"
"%APP_PYTHON%" app.py
if errorlevel 1 pause

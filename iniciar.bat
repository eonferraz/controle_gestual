@echo off
cd /d "%~dp0"
set TF_CPP_MIN_LOG_LEVEL=3
set GLOG_minloglevel=3
python app.py
if errorlevel 1 pause

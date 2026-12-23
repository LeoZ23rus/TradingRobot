@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 -m Python.alpha_paper.news_monitor --reserve
set "result=%errorlevel%"
pause
exit /b %result%

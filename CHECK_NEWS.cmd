@echo off
setlocal
cd /d "%~dp0"
python -m Python.alpha_paper.check_news
set result=%errorlevel%
pause
exit /b %result%

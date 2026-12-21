@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.10+ required & pause & exit /b 1)
python -I -X utf8 -B "%~dp0alpha_news_connection.py"
pause

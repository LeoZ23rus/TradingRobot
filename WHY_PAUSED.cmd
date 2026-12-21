@echo off
setlocal DisableDelayedExpansion
python -I -S -B -X utf8 "%~dp0Python\alpha_paper\market_reason.py" "%~1"
set "result=%errorlevel%"
pause
exit /b %result%

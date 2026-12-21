@echo off
setlocal
cd /d "%~dp0"
python -m Python.alpha_paper.check_news --report "TradingRobotData\paper_v0135\NEWS_REPORT.json"
set result=%errorlevel%
pause
exit /b %result%

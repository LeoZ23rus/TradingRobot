@echo off
setlocal
cd /d "%~dp0"
python -m Python.alpha_paper.check_news --interactive
pause

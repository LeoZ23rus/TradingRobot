@echo off
setlocal
cd /d "%~dp0"
python -m Python.alpha_paper.diagnose --samples 3 --reserve --report %*
pause

@echo off
setlocal
cd /d "%~dp0"
if not exist "START_RESERVE.cmd" (
  echo Extract the V0147 patch next to your existing START_RESERVE.cmd.
  pause
  exit /b 1
)
python -B -X utf8 -m Python.alpha_paper.carry_check
set "result=%errorlevel%"
pause
exit /b %result%

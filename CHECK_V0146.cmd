@echo off
setlocal
cd /d "%~dp0"
set "result=0"
echo PROJECT ALPHA V0146 - READ ONLY STUDIES - PAPER
echo [1/3] ISS review summary
python -B -X utf8 -m Python.alpha_paper.iss_review
if errorlevel 1 set "result=1"
echo [2/3] SBMM, TGLD, SBMX - CBR
if exist "TradingRobotData\paper_v0135\research_v0144_iss\iss_funds.csv" (
  python -B -X utf8 -m Python.alpha_paper.rate_lab --cached
) else (
  echo ISS cache missing. Loading the bundled historical sample.
  python -B -X utf8 -m Python.alpha_paper.rate_lab
)
if errorlevel 1 set "result=1"
echo [3/3] Recovery - D1
if exist "TradingRobotData\paper_v0135\reserve_v0136\sbmm_d1.csv" (
  python -B -X utf8 -m Python.alpha_paper.recovery_lab --source paper
) else (
  echo PAPER history missing. Loading the bundled historical sample.
  python -B -X utf8 -m Python.alpha_paper.recovery_lab
)
if errorlevel 1 set "result=1"
if "%result%"=="1" echo At least one study failed. Check each result above.
pause
exit /b %result%

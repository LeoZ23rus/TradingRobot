@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Install Python 3.10 or newer & pause & exit /b 1)
python -c "import numpy, pandas" || (echo Run python -m pip install numpy pandas & pause & exit /b 1)
set "OUT=TradingRobotData\replays\reserve_%RANDOM%_%RANDOM%"
set "FUND=ResearchInputs\sbmm.csv"
if not exist "%FUND%" (echo Missing ResearchInputs\sbmm.csv & pause & exit /b 1)
echo OFFLINE ONLY - synthetic book. Replaying two strategies.
call :trial relative || (pause & exit /b 1)
call :trial scaled_relative --scaled-fund || (pause & exit /b 1)
echo Saved to %OUT%
pause
exit /b 0

:trial
echo %1
python -m Python.alpha_paper.replay --fund "%FUND%" --output "%OUT%\%1" %2 || exit /b 1
python -m Python.alpha_paper.review "%OUT%\%1" || exit /b 1
python -m Python.alpha_paper.audit "%OUT%\%1" --fund "%FUND%" || exit /b 1
exit /b 0

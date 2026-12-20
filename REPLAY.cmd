@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Install Python 3.10 or newer & pause & exit /b 1)
python -c "import numpy, pandas" || (echo Run python -m pip install numpy pandas & pause & exit /b 1)
set "OUT=TradingRobotData\replays\trial_%RANDOM%_%RANDOM%"
echo OFFLINE SIMULATION ONLY - SYNTHETIC ORDER BOOK
python -m Python.alpha_paper.replay --output "%OUT%" || (pause & exit /b 1)
python -m Python.alpha_paper.review "%OUT%" || (pause & exit /b 1)
python -m Python.alpha_paper.audit "%OUT%" || (pause & exit /b 1)
echo Saved to %OUT%
pause

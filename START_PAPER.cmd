@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Install Python 3.10 or newer & pause & exit /b 1)
python -c "import numpy, pandas" || (echo Run python -m pip install numpy pandas & pause & exit /b 1)
if not exist "TradingRobotData\market_data_sources_v01\moex_iss_d1.csv" (echo Missing moex_iss_d1.csv & pause & exit /b 1)
python -m Python.alpha_paper %*
if errorlevel 1 pause

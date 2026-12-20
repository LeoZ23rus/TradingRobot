@echo off
setlocal
cd /d "%~dp0"
set "OUT=TradingRobotData\replays\adaptive_%RANDOM%_%RANDOM%"
echo OFFLINE PAPER ONLY
python -m Python.alpha_paper.adaptive_lab "%OUT%\core" || (pause & exit /b 1)
for %%m in (equal60 trend_band risk_band rolling_ridge) do (
    python -m Python.alpha_paper.replay --experiment %%m --scaled-fund --fund ResearchInputs\sbmm.csv --output "%OUT%\%%m" || (pause & exit /b 1)
)
echo Saved to %OUT%
pause

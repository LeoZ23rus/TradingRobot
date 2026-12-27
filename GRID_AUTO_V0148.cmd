@echo off
setlocal
cd /d "%~dp0"
set "OPENBLAS_NUM_THREADS=1"
set "MKL_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
echo PROJECT ALPHA V0148 - GRID - WATCH - RESEARCH ONLY
python -B -X utf8 -u -m Python.alpha_paper.grid_lab --mode watch
set "result=%errorlevel%"
pause
exit /b %result%

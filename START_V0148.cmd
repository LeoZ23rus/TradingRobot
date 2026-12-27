@echo off
setlocal
cd /d "%~dp0"
echo PROJECT ALPHA V0148 - PAPER ONLY - 1603 vs SBMM
call START_PAPER.cmd --reserve --challenger --grid148 %*

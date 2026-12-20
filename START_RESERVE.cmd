@echo off
setlocal
cd /d "%~dp0"
call START_PAPER.cmd --reserve --challenger %*

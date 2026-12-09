@echo off
rem Run one full check right now, outside the 7 and 16 o'clock schedule (same as the scheduled run)
rem Takes about 6 seconds per link. Log: auto_run_log.txt
cd /d "%~dp0"
git fetch -q origin main >nul 2>&1
git checkout origin/main -- auto_run.ps1 >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0auto_run.ps1" -Now

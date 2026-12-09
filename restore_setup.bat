@echo off
rem ============================================================
rem  New PC setup (or full reinstall) for competitor-stock-3
rem  1. Install Git for Windows first: https://git-scm.com
rem  2. Download only this file to the Desktop and double click
rem ============================================================
rem Use the folder where this file is (Desktop). Works even when the Desktop is moved to OneDrive
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 goto NOGIT
if exist "competitor-stock-3\.git" (
  echo [1/4] Folder already exists, getting latest from GitHub
  cd competitor-stock-3
  git pull origin main --no-rebase --no-edit
) else (
  echo [1/4] Downloading competitor-stock-3 from GitHub
  git clone https://github.com/yongki6696/competitor-stock-3.git
  if errorlevel 1 goto FAIL
  cd competitor-stock-3
)
echo [2/4] Registering hourly auto check
schtasks /create /tn "CompetitorStock3Hourly" /sc hourly /mo 1 /st 00:01 /tr "\"%cd%\auto_open.bat\"" /f
echo [3/4] 24-hour mode: no auto shutdown, no sleep
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
echo [4/4] Opening Tampermonkey script backup folder
explorer "%cd%\backup"
echo.
echo DONE. Next: open SETUP_GUIDE.txt in the folder (Tampermonkey part)
pause
exit /b
:NOGIT
echo ERROR: Git is not installed. Install from https://git-scm.com then run again.
start "" "https://git-scm.com/download/win"
pause
exit /b
:FAIL
echo ERROR: Download failed. Check internet and run again.
pause

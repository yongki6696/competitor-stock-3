@echo off
echo Removing hourly task: CompetitorStock3Hourly
schtasks /delete /tn "CompetitorStock3Hourly" /f
pause

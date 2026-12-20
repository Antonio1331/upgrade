@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py -3 start.py %*) || (where py >nul 2>nul || python start.py %*)
pause

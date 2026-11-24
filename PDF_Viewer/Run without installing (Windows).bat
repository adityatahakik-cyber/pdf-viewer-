@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py install.py --run) || (python install.py --run)
if errorlevel 1 pause

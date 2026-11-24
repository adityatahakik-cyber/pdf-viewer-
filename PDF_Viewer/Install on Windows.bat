@echo off
rem Double-click this to build PDF_Viewer on Windows.
cd /d "%~dp0"
where py >nul 2>nul && (py install.py) || (python install.py)
if errorlevel 1 pause

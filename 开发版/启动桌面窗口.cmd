@echo off
cd /d "%~dp0"
python launch.py --desktop
if errorlevel 1 pause

@echo off
cd /d "%~dp0"
python launch.py --web
if errorlevel 1 pause

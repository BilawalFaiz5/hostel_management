@echo off
cd /d "%~dp0"
python -m pip install -r requirements_desktop.txt
python desktop_app.py
pause

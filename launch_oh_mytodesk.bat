@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0dist\oh-mytodesk\oh-mytodesk.exe" (
    start "" "%~dp0dist\oh-mytodesk\oh-mytodesk.exe"
) else (
    "%~dp0.venv\Scripts\pythonw.exe" "%~dp0oh_mytodesk_entry.py" --mode desktop
)

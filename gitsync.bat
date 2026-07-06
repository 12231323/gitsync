@echo off
chcp 65001 >nul

REM Try py launcher first (most reliable on Windows)
where py >nul 2>&1
if %errorlevel% equ 0 (
    py -3 "%~dp0src\gitsync.py" %*
    exit /b %errorlevel%
)

REM Fallback to python
python "%~dp0src\gitsync.py" %*

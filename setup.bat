@echo off
chcp 65001 >nul

echo ========================================
echo   gitsync Setup
echo ========================================
echo.

REM Detect Python (try py launcher first, then python)
set "PYTHON_CMD="
where py >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=py -3"
    goto :python_found
)
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=python"
    goto :python_found
)

echo [ERROR] Python not found. Please install:
echo   https://www.python.org/downloads/
echo.
echo   IMPORTANT: During installation, check "Add Python to PATH"
pause
exit /b 1

:python_found
echo [OK] Python ready

REM Check Git
git --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Git not found. Please install:
    echo   https://git-scm.com/downloads
    pause
    exit /b 1
)
echo [OK] Git ready

REM Add current dir to PATH (use short path to avoid 1024-char truncation)
for %%I in ("%~dp0.") do set "SHORT_DIR=%%~sI"

echo.
echo Adding gitsync to PATH...
echo   Directory: %SHORT_DIR%

REM Check if already in PATH
echo %PATH% | findstr /i "%SHORT_DIR%" >nul
if %errorlevel% equ 0 (
    echo [OK] gitsync already in PATH
) else (
    setx PATH "%SHORT_DIR%;%PATH%" >nul 2>&1
    if %errorlevel% equ 0 (
        echo [OK] PATH updated
        echo     Restart terminal to take effect
    ) else (
        echo [WARN] Could not auto-add to PATH.
        echo   Please run this command as Administrator:
        echo     setx PATH "E:\AI_project\gitsync;%%PATH%%"
        echo.
        echo   Or just copy the launcher to C:\Windows\:
        echo     copy "E:\AI_project\gitsync\gitsync.bat" C:\Windows\
    )
)

echo.
echo ========================================
echo   Setup complete!
echo ========================================
echo.
echo Try these commands:
echo    gitsync --help         Show help
echo    gitsync init ./folder  Create a new repo and push to GitHub
echo    gitsync watch          Auto scan, commit and push
echo.
echo Before first use, set your GitHub Token:
echo    set GITHUB_TOKEN=your_token_here
echo.
pause

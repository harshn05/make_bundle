@echo off
setlocal EnableExtensions

cd /d "%~dp0"
if errorlevel 1 (
    echo ERROR: Could not enter the script directory.
    exit /b 1
)

set "VENV_DIR=%~dp0.venv-pyinstaller"
set "BUILD_PY=%VENV_DIR%\Scripts\python.exe"

echo.
echo ==========================================
echo Repository Bundle Generator - EXE Builder
echo ==========================================
echo.

if not exist "%BUILD_PY%" (
    echo Creating isolated build environment...

    where py >nul 2>nul
    if not errorlevel 1 (
        py -3 -m venv "%VENV_DIR%"
    ) else (
        where python >nul 2>nul
        if errorlevel 1 (
            echo ERROR: Python 3 was not found.
            echo Install Python 3.10 or later and try again.
            exit /b 1
        )
        python -m venv "%VENV_DIR%"
    )

    if errorlevel 1 (
        echo ERROR: Could not create the build environment.
        exit /b 1
    )
)

if not exist "%BUILD_PY%" (
    echo ERROR: Build environment Python was not created.
    exit /b 1
)

echo.
echo Installing or updating PyInstaller...
"%BUILD_PY%" -m pip install --upgrade pip
if errorlevel 1 (
    echo ERROR: pip upgrade failed.
    exit /b 1
)

"%BUILD_PY%" -m pip install --upgrade "pyinstaller>=6,<7"
if errorlevel 1 (
    echo ERROR: PyInstaller installation failed.
    exit /b 1
)

echo.
echo Building standalone executable...
"%BUILD_PY%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --console ^
    --name make_bundle ^
    --distpath "%~dp0dist" ^
    --workpath "%~dp0build\pyinstaller" ^
    --specpath "%~dp0build\pyinstaller" ^
    "%~dp0make_bundle.py"

if errorlevel 1 (
    echo.
    echo ERROR: PyInstaller build failed.
    exit /b 1
)

if not exist "%~dp0dist\make_bundle.exe" (
    echo ERROR: Build completed but executable was not found.
    exit /b 1
)

echo.
echo ==========================================
echo BUILD SUCCESSFUL
echo ==========================================
echo Executable:
echo %~dp0dist\make_bundle.exe
echo.
echo Copy this EXE into a target repository and run it.
echo Git must be installed for Git-aware collection.
echo ==========================================

exit /b 0

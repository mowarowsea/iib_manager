@echo off
setlocal
cd /d "%~dp0"

:: --- Configuration ---
:: Set the port you want to use (ensure it matches your .env if needed)
set PORT=8002

:: Optional: Path to the virtual environment (e.g. C:\path\to\venv)
:: If you use StabilityMatrix, this is usually Data\Packages\stable-diffusion-webui-forge\venv
set VENV_PATH=C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\venv
:: ---------------------

echo Starting IIB Image Manager on port %PORT%...

:: Activate venv if it exists
if exist "%VENV_PATH%\Scripts\activate.bat" (
    echo Activating venv from %VENV_PATH%...
    call "%VENV_PATH%\Scripts\activate.bat"
)

echo Opening browser to http://127.0.0.1:%PORT%
start "" "http://127.0.0.1:%PORT%"

:: Run the application with the specified port
python main.py --port %PORT%

if %ERRORLEVEL% neq 0 (
    echo.
    echo Application stopped with error code %ERRORLEVEL%.
    pause
)
endlocal

@echo off
rem Rise from the Roots - Asset Converter (Windows).
rem Without arguments the page opens in a window of its own. Usage: RfR_AssetConverter.bat [options], e.g. RfR_AssetConverter.bat --s2 "C:\Games\S2"
rem Requires Python 3.10+ with numpy and Pillow (py -m pip install numpy pillow). The converter starts ComfyUI from the
rem setup's environment on demand; set RFR_COMFY_URL to use an existing instance instead.
setlocal
set "HIER=%~dp0"
set "PYTHONUTF8=1"
if "%RFR_PYTHON%"=="" (set "PY=py -3") else (set "PY=%RFR_PYTHON%")
rem Windows release: prefer the bundled Python (ships numpy and Pillow). No parenthesized block, %HIER% may contain parentheses.
if "%RFR_PYTHON%"=="" if exist "%HIER%python\python.exe" set "PY="%HIER%python\python.exe""
%PY% -c "import numpy, PIL" 2>nul
if errorlevel 1 (
  echo Python with numpy and Pillow needed: py -m pip install numpy pillow
  pause
  exit /b 1
)
set "DB="
if exist "%HIER%promptdb\vorlagen.json" set "DB=--promptdb "%HIER%promptdb""
if not defined DB if exist "%HIER%deploy\promptdb\vorlagen.json" set "DB=--promptdb "%HIER%deploy\promptdb""
echo %* | findstr /C:"--promptdb" >nul && set "DB="
if "%~1"=="" set "DB=--browser %DB%"
cd /d "%HIER%"
%PY% -m kern_rfr.converter %* %DB%
endlocal & exit /b %errorlevel%

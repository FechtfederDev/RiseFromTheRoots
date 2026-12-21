@echo off
rem Rise from the Roots, start script for Windows (x64) with a console window.
rem The usual start is RiseFromTheRootsClient.exe; this script does the same and shows messages in the console.
rem Savegames, settings and logs stay in this folder under userdata\, nothing is written to the Windows profile.
rem Arguments are passed on to the game, e.g.: RiseFromTheRoots.bat userdata\SAVE\green-rivals.sav --autostart
rem All paths are relative to this folder, so spaces in the folder name need no quoting.
setlocal
cd /d "%~dp0"
set "RTTR_USERDATA_DIR=userdata"
if not exist "userdata\SAVE" mkdir "userdata\SAVE"
if not exist "userdata\LOGS" mkdir "userdata\LOGS"
set "SL=userdata\LOGS\startlog.txt"

if exist "s25client.exe" goto exefound
echo s25client.exe is missing in %CD%.
echo Please extract the whole zip first, do not start from inside the zip.
echo.
echo s25client.exe fehlt in %CD%.
echo Bitte zuerst das ganze Zip entpacken, nicht aus dem Zip heraus starten.
pause
exit /b 1
:exefound
rem DATA and GFX of The Settlers II belong directly into this folder. Common mistakes: the folder S2 was copied as a
rem whole, or the copy is incomplete.
if exist "S2\DATA\" goto toodeep
if not exist "DATA\" goto missing
if not exist "GFX\" goto missing
if not exist "DATA\IO\IO.DAT" goto incomplete
if not exist "GFX\PALETTE\PAL5.BBM" goto incomplete
goto ready
:missing
echo.
echo The folders DATA and GFX of The Settlers II are missing.
echo Please run the setup (RiseFromTheRootsSetup.exe), or copy the two folders DATA and GFX from your own
echo installation of The Settlers II Gold (e.g. GOG) into this folder, next to %~nx0:
echo   %CD%
echo Then start %~nx0 again. See README.txt for details.
echo.
echo Die Ordner DATA und GFX von Die Siedler 2 fehlen.
echo Bitte das Setup (RiseFromTheRootsSetup.exe) ausfuehren oder die beiden Ordner DATA und GFX aus der eigenen
echo Installation von Die Siedler 2 Gold (z. B. GOG) in diesen Ordner kopieren, direkt neben %~nx0.
echo Danach %~nx0 noch einmal starten. Genaueres steht in README.txt.
>> "%SL%" echo DATA or GFX missing in %CD%
pause
exit /b 1
:toodeep
echo.
echo The folders DATA and GFX are one level too deep, in the subfolder S2.
echo Please move DATA and GFX out of S2 directly into this folder, next to %~nx0:
echo   %CD%
echo.
echo Die Ordner DATA und GFX liegen eine Ebene zu tief, im Unterordner S2.
echo Bitte DATA und GFX aus S2 heraus direkt in diesen Ordner verschieben, neben %~nx0.
>> "%SL%" echo DATA and GFX are in S2\ instead of the game folder
pause
exit /b 1
:incomplete
echo.
echo The folders DATA and GFX are there, but incomplete (DATA\IO\IO.DAT or GFX\PALETTE\PAL5.BBM is missing).
echo Please copy DATA and GFX completely from your installation of The Settlers II again.
echo If DATA contains another folder DATA, it was one level too deep.
echo.
echo Die Ordner DATA und GFX sind da, aber unvollstaendig (es fehlt DATA\IO\IO.DAT oder GFX\PALETTE\PAL5.BBM).
echo Bitte DATA und GFX noch einmal vollstaendig aus der Siedler-2-Installation kopieren.
echo Liegt in DATA ein weiterer Ordner DATA, war es eine Ebene zu tief.
>> "%SL%" echo DATA or GFX incomplete in %CD%
pause
exit /b 1
:ready

rem Without a loadable graphics set in hd\ the game starts with the original graphics, without look and shaders.
rem --hd is always passed, so the main menu can name the folder in its hint.
set "ARGS= --look-needs-hd --hd hd"
set "HDOK=no"
set "LOOKOK=no"
set "FONTOK=no"
if exist "hd\hd.json" set "HDOK=yes"
for /d %%P in (hd\*) do if exist "%%P\hd.json" set "HDOK=yes"
if exist "look\look.json" (set "ARGS=%ARGS% --look look" & set "LOOKOK=yes")
if exist "overlayfont\overlay_font.txt" (set "ARGS=%ARGS% --overlay-font overlayfont" & set "FONTOK=yes")

rem Import savegames, replays, addon presets and maps from a regular Return to the Roots installation. RttR stores them
rem in Saved Games\Return To The Roots, otherwise in Documents\My Games or in the APPDATA folder. Only files that are
rem missing or older in userdata\ are copied (xcopy /D), the RttR folder is only read. xcopy is called with its full path
rem because PATH may be incomplete, and without quotes because the command in for /f must not start with a quote.
rem No parenthesised blocks here: a closing parenthesis in the path would end the block.
set "RTTRD="
set "NSAV=0"
if exist "%USERPROFILE%\Saved Games\Return To The Roots\" set "RTTRD=%USERPROFILE%\Saved Games\Return To The Roots"
if not defined RTTRD if exist "%USERPROFILE%\Documents\My Games\Return To The Roots\" set "RTTRD=%USERPROFILE%\Documents\My Games\Return To The Roots"
if not defined RTTRD if exist "%APPDATA%\Return To The Roots\" set "RTTRD=%APPDATA%\Return To The Roots"
if not defined RTTRD goto importdone
if not exist "userdata\CONFIG.INI" if exist "%RTTRD%\CONFIG.INI" copy /y "%RTTRD%\CONFIG.INI" "userdata\" >nul
if not exist "userdata\IngameOptions.ini" if exist "%RTTRD%\IngameOptions.ini" copy /y "%RTTRD%\IngameOptions.ini" "userdata\" >nul
rem Count the savegames: xcopy /L lists one file per line, followed by a summary line
set "NZ=0"
for /f "delims=" %%L in ('%SystemRoot%\System32\xcopy.exe "%RTTRD%\SAVE\*.sav" "userdata\SAVE\" /D /Y /I /L 2^>nul') do set /a NZ+=1
if %NZ% GTR 1 set /a NSAV=NZ-1
%SystemRoot%\System32\xcopy.exe "%RTTRD%\SAVE\*.sav" "userdata\SAVE\" /D /Y /I /Q >nul 2>&1
%SystemRoot%\System32\xcopy.exe "%RTTRD%\REPLAYS\*.rpl" "userdata\REPLAYS\" /D /Y /I /Q >nul 2>&1
%SystemRoot%\System32\xcopy.exe "%RTTRD%\PRESETS\*.ini" "userdata\PRESETS\" /D /Y /I /Q >nul 2>&1
for %%E in (swd wld lua) do %SystemRoot%\System32\xcopy.exe "%RTTRD%\MAPS\*.%%E" "userdata\MAPS\" /D /Y /I /Q >nul 2>&1
for %%E in (swd wld lua) do %SystemRoot%\System32\xcopy.exe "%RTTRD%\WORLDS\*.%%E" "userdata\WORLDS\" /D /Y /I /Q >nul 2>&1
:importdone

> "%SL%" echo Rise from the Roots start log %DATE% %TIME%
>> "%SL%" echo Folder: %CD%
>> "%SL%" echo Arguments: %ARGS% %*
>> "%SL%" echo RTTR_USERDATA_DIR=%RTTR_USERDATA_DIR%
>> "%SL%" echo s25client.exe: yes
>> "%SL%" echo DATA: yes
>> "%SL%" echo GFX: yes
>> "%SL%" echo HD packages hd\*\hd.json: %HDOK%
>> "%SL%" echo Look look\look.json: %LOOKOK%
>> "%SL%" echo Overlay font: %FONTOK%
>> "%SL%" echo Console output of the game: userdata\LOGS\console.txt
if defined RTTRD (>> "%SL%" echo RttR savegames: %NSAV% imported from "%RTTRD%") else (>> "%SL%" echo RttR savegames: 0 imported, no RttR installation found)

if "%HDOK%"=="no" echo Note: no graphics set in the folder hd, the game starts with the original graphics.
if "%HDOK%"=="no" echo Hinweis: kein Grafikset im Ordner hd, das Spiel startet mit der Originalgrafik.
echo Keys / Tasten: F5 new look on or off / neue Optik an oder aus, F6 console / Konsole. More / mehr: README.txt
echo Logs / Protokolle: userdata\LOGS\startlog.txt, userdata\LOGS\console.txt
s25client.exe%ARGS% %* >> "userdata\LOGS\console.txt" 2>&1
set "RC=%ERRORLEVEL%"
>> "%SL%" echo Game ended with code %RC%
if not "%RC%"=="0" (
    echo.
    echo The game ended with error %RC%. / Das Spiel wurde mit Fehler %RC% beendet.
    echo Logs / Protokolle: userdata\LOGS ^(startlog.txt, console.txt^)
    pause
)
endlocal

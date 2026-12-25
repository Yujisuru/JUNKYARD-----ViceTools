@echo off
rem =================================================================================================
rem  JUNKYARD - updater
rem
rem  Double-click this file to update JUNKYARD and ViceTools to the newest release on GitHub:
rem  https://github.com/Yujisuru/JUNKYARD-----ViceTools/releases
rem
rem  What it does, and nothing else:
rem   - asks GitHub for the newest release, shows it beside the version you have, and asks before changing anything;
rem   - downloads it over HTTPS with Windows' own curl.exe, and checks it against the SHA-256 that GitHub lists: a
rem     download that doesn't match isn't used;
rem   - if files of the app are missing here, it gets that version again and puts them back;
rem   - closes JUNKYARD and ViceTools, moves its old files to the JUNKYARD-backup folder here, puts the new ones in
rem     their place and starts it again. If something goes wrong, the old files go back.
rem  Your mods, collections, settings and pictures stay: they are in %LOCALAPPDATA%\JUNKYARD, not here
rem  (in %LOCALAPPDATA%\VRC2GTAVI if you had it under its first name).
rem  Other files you keep in this folder are not touched. It never puts an older version over a newer one.
rem
rem  Only when GitHub doesn't answer does it look for a JUNKYARD zip in this folder, the folder above it, Downloads
rem  and Desktop. You can also drag a zip onto this file. To keep it off the internet, write the word off in a file
rem  called update-from.txt here. Nothing about you or your PC is sent anywhere: it only downloads.
rem
rem  Options: /check  only say what would happen    /y  don't ask    /nopause  don't wait at the end
rem =================================================================================================
setlocal
title JUNKYARD updater
cd /d "%~dp0"
if exist "JUNKYARD-backup\unfinished.txt" call :back
if not exist "JUNKYARD.exe" if not exist "app\" (
  echo Unzip the whole JUNKYARD folder first, then open this from inside it.
  pause
  exit /b 1
)
set "NEW=%LOCALAPPDATA%\JUNKYARD\update\new"
if not exist "%LOCALAPPDATA%\JUNKYARD\" if exist "%LOCALAPPDATA%\VRC2GTAVI\" set "NEW=%LOCALAPPDATA%\VRC2GTAVI\update\new"
if defined VRC2GTAVI_DATA set "NEW=%VRC2GTAVI_DATA%\update\new"
if defined JUNKYARD_DATA set "NEW=%JUNKYARD_DATA%\update\new"
set "BAD="
set "WAIT=1"
set "MORE="
for %%A in ("%~1" "%~2" "%~3" "%~4") do if /i "%%~A"=="/nopause" set "WAIT="
if not defined WAIT set "MORE=/nostart"
rem Without these the updater itself can't run: then the .bat gets the whole version again on its own.
set "GONE="
for %%F in (app\update.py app\python\Lib\zipfile\__init__.py app\python\zlib.dll app\python\vcruntime140.dll app\python\python312.dll app\python\python.exe) do if not exist "%%F" set "GONE=%%F"
if defined GONE goto :again
rem This file is replaced too while it runs. Windows reads a block like this one whole before it starts it.
(
  "app\python\python.exe" -I -X utf8 "app\update.py" "%~1" "%~2" "%~3" "%~4"
  if errorlevel 10 if not errorlevel 11 "%NEW%\app\python\python.exe" -I -X utf8 "%NEW%\app\update.py" --finish "%~dp0." %MORE%
  if errorlevel 1 set "BAD=1"
  if exist "JUNKYARD-backup\unfinished.txt" call :back
  if exist "%NEW%\" rd /s /q "%NEW%" 2>nul
  if defined WAIT echo.
  if defined WAIT pause
  if defined BAD exit /b 1
  exit /b 0
)

rem ---- Files of the app are missing: the newest release (or the zip dragged here) is put in place whole ---
:again
echo.
echo   Some of JUNKYARD's own files are missing here, such as %GONE%.
echo   This gets all of them again. Your mods, settings and pictures stay.
echo.
set "ASK=1"
for %%A in ("%~1" "%~2" "%~3" "%~4") do if /i "%%~A"=="/y" set "ASK="
for %%A in ("%~1" "%~2" "%~3" "%~4") do if /i "%%~A"=="/check" exit /b 0
set "SAID=y"
if defined ASK set "SAID="
if defined ASK set /p "SAID=  Go on? Y = yes, N = no: "
if /i not "%SAID%"=="y" if /i not "%SAID%"=="yes" exit /b 2
set "GET=%NEW%-again"
if exist "%GET%\" rd /s /q "%GET%" 2>nul
md "%GET%" 2>nul
set "ZIP="
if /i "%~x1"==".zip" set "ZIP=%~f1"
if not defined ZIP call :fetch
if defined ZIP echo   Unpacking ...
if defined ZIP "%SystemRoot%\System32\tar.exe" -xf "%ZIP%" -C "%GET%"
set "NOW=%GET%\JUNKYARD\app"
if not exist "%NOW%\update.py" (
  echo   That didn't work. Download JUNKYARD-...-Windows.zip from this page and drag it onto this file:
  echo   https://github.com/Yujisuru/JUNKYARD-----ViceTools/releases/latest
  set "BAD=1"
) else if not exist "%NOW%\python\python312.dll" (
  echo   python312.dll was taken away as soon as it was unpacked. An antivirus program does that: look in its history,
  echo   in Windows Security under "Virus and threat protection", "Protection history". Allow it there if you trust
  echo   JUNKYARD, then run this again.
  set "BAD=1"
)
(
  if not defined BAD "%NOW%\python\python.exe" -I -X utf8 "%NOW%\update.py" --finish "%~dp0." %MORE%
  if errorlevel 1 set "BAD=1"
  if exist "JUNKYARD-backup\unfinished.txt" call :back
  if exist "%GET%\" rd /s /q "%GET%" 2>nul
  if defined WAIT echo.
  if defined WAIT pause
  if defined BAD exit /b 1
  exit /b 0
)

:fetch
set "PAGE=https://github.com/Yujisuru/JUNKYARD-----ViceTools/releases"
set CURL="%SystemRoot%\System32\curl.exe" -sS --proto =https --proto-redir =https --connect-timeout 20 --retry 2
echo   Asking GitHub for the newest release ...
%CURL% -L -o nul -w "%%{url_effective}" "%PAGE%/latest" > "%GET%\page.txt"
if errorlevel 35 if not errorlevel 36 set CURL=%CURL% --ssl-no-revoke
if errorlevel 35 if not errorlevel 36 %CURL% -L -o nul -w "%%{url_effective}" "%PAGE%/latest" > "%GET%\page.txt"
set "URL="
set /p URL=<"%GET%\page.txt"
if not defined URL exit /b 1
set "TAG="
for %%U in ("%URL%") do set "TAG=%%~nxU"
if not defined TAG exit /b 1
echo   Downloading %TAG:~1% ...
%CURL% -fL -o "%GET%\new.zip" "%PAGE%/download/%TAG%/JUNKYARD-%TAG:~1%-Windows.zip"
if errorlevel 1 exit /b 1
set "ZIP=%GET%\new.zip"
exit /b 0

rem ---- An update that was cut off while it swapped the files: the old version goes back ----------------
:back
set "OLD="
set /p OLD=<"JUNKYARD-backup\unfinished.txt"
if not defined OLD exit /b 1
if not exist "JUNKYARD-backup\%OLD%\" exit /b 1
echo   The update was cut off. Putting %OLD% back ...
for %%D in (docs app\licenses app\python app\junkyard app\vicetools) do if exist "JUNKYARD-backup\%OLD%\%%D\" if exist "%%D\" rd /s /q "%%D"
xcopy "JUNKYARD-backup\%OLD%" "." /e /i /y /q /h >nul
if errorlevel 1 echo   Not everything could be put back. Copy the files in JUNKYARD-backup\%OLD% into this folder yourself.
if errorlevel 1 exit /b 1
del "JUNKYARD-backup\unfinished.txt"
echo   %OLD% is back.
exit /b 0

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
if not exist "app\python\python.exe" (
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

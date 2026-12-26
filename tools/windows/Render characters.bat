@echo off
rem =================================================================================================
rem  JUNKYARD - every character of your game in 3D
rem
rem  Double-click this file. It reads packs.rpf in your own GTA VI folder with SixNG (a free tool that you
rem  download yourself: https://github.com/holdmysocks/SixNG/releases) and makes, for every story and
rem  street character: a small 3D model (.glb), a picture from head to feet and one of the face, and a list
rem  with names, model names, hashes and where they lie in packs.rpf.
rem
rem   1. It finds Mandy first and checks that she comes out right.
rem   2. It tests a few characters of other kinds and measures how long one takes.
rem   3. Then it does everyone, the story's characters first, in medium quality. It stops after 12 hours at
rem      the latest: when the rest wouldn't fit into that, it is made lighter.
rem
rem  Closing the window stops it. Start it again and it goes on where it was. Everything goes into the
rem  Renders folder here, and JUNKYARD and ViceTools 0.25 or newer show the pictures. Nothing is sent anywhere, and your
rem  game's files are only read.
rem
rem  Options, for example:  "Render characters.bat" --only mandy    --test (only the test runs)
rem                         --hours 6    --quality low, medium or high    --again (make them anew)
rem =================================================================================================
setlocal
title JUNKYARD: every character in 3D
cd /d "%~dp0"
if not exist "app\python\python.exe" (
  echo Unzip the whole JUNKYARD folder first, then open this from inside it.
  pause
  exit /b 1
)
"app\python\python.exe" -I -X utf8 "app\start.pyw" render characters --open %*
echo.
pause

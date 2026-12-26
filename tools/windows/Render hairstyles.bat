@echo off
rem =================================================================================================
rem  JUNKYARD - every hairstyle of the game's characters in 3D
rem
rem  Double-click this file. It reads packs.rpf in your own GTA VI folder with SixNG (a free tool that you
rem  download yourself: https://github.com/holdmysocks/SixNG/releases), finds every hairstyle that a
rem  character wears by its hash, and makes each of them once: a small 3D model (.glb), a picture from the
rem  front and one from the back, and a list with the hashes and who wears it.
rem
rem  In the game each hair is a strand of its own, tens of thousands for one style. Here the strands of a
rem  lock are merged into one flat card with a picture of hair on it (SixNG 0.55 or newer): a few hundred
rem  cards for a style. That keeps the files small and the pictures quick. Quality: medium. It stops after
rem  12 hours at the latest; start it again for the rest.
rem
rem  It begins with a few test runs. Closing the window stops it; start it again and it goes on. Everything
rem  goes into the Renders folder here. Nothing is sent anywhere, and your game's files are only read.
rem
rem  Options, for example:  "Render hairstyles.bat" --only braid    --test (only the test runs)
rem                         --hours 6    --quality low, medium or high    --again (make them anew)
rem =================================================================================================
setlocal
title JUNKYARD: every hairstyle in 3D
cd /d "%~dp0"
if not exist "app\python\python.exe" (
  echo Unzip the whole JUNKYARD folder first, then open this from inside it.
  pause
  exit /b 1
)
"app\python\python.exe" -I -X utf8 "app\start.pyw" render hairstyles --open %*
echo.
pause

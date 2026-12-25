@echo off
rem The same as ViceTools.exe, with a black window that shows what goes wrong.
cd /d "%~dp0"
if not exist "app\python\python.exe" (
  echo Unzip the whole JUNKYARD folder first, then open this from inside it.
  pause
  exit /b 1
)
"app\python\python.exe" -I -X utf8 "app\vicetools.pyw" %*
if errorlevel 1 pause

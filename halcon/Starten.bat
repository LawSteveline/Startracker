@echo off
setlocal
if not defined HALCONROOT (
  echo HALCONROOT ist nicht gesetzt. Bitte HALCON installieren oder Umgebung pruefen.
  pause
  exit /b 1
)
if not exist "%~dp0rein_hdevelop\sternkatalog_schnell.hdev" (
  echo Das reine HDevelop-Programm wurde nicht gefunden.
  pause
  exit /b 1
)
start "" "%HALCONROOT%\bin\x64-win64\hdevelop.exe" "%~dp0rein_hdevelop\sternkatalog_schnell.hdev"

@echo off
setlocal
for /f %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "ZEIT=%%t"
set "ZIEL=%~dp0..\data\pi-import-%ZEIT%"
set "SCHLUESSEL=%~dp0..\..\startracker_private_copy"
if exist "%ZIEL%" (
  echo Der Zielordner existiert bereits. Bitte erneut starten.
  pause
  exit /b 1
)
if not exist "%SCHLUESSEL%" (
  echo Der SSH-Schluessel wurde nicht gefunden: %SCHLUESSEL%
  pause
  exit /b 1
)
mkdir "%ZIEL%"
if errorlevel 1 (
  echo Der Zielordner konnte nicht erstellt werden.
  pause
  exit /b 1
)
echo Aufnahmegruppen werden kopiert. Bitte keine Aufnahme gleichzeitig starten.
scp -r -i "%SCHLUESSEL%" -o BatchMode=yes -o ConnectTimeout=8 david@192.168.2.237:startracker/kalibrierungen "%ZIEL%"
if errorlevel 1 (
  echo Kopieren fehlgeschlagen. Der Zielordner kann unvollstaendige Dateien enthalten: %ZIEL%
  pause
  exit /b 1
)
echo Fertig. Die Aufnahmegruppen liegen in: %ZIEL%\kalibrierungen
pause

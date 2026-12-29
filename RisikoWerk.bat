@echo off
chcp 65001 >nul
title RisikoWerk
cd /d "%~dp0"
echo.
echo   ==== RISIKOWERK ====
echo   1) Ergebnisse oeffnen sich im Browser (Investition, Lebensqualitaet, Zukunft)
echo   2) Analyse wird neu gerechnet
echo   3) Neue Ergebnisse oeffnen sich
echo   (freiwillig: Agenten-Zentrale = Live-Ansicht, kleiner Link oben auf der Seite)
echo.
start "RisikoWerk Live (Fenster offen lassen)" /min python live.py
set PYTHONIOENCODING=utf-8
python start.py
if errorlevel 1 (
  echo.
  echo   FEHLER bei der Analyse - siehe Meldungen oben.
  pause
  exit /b 1
)
if exist "ausgabe\start.html" (
  start "" "ausgabe\start.html"
) else (
  start "" "ausgabe\bericht.html"
)
echo.
echo   Fertig. Dieses Fenster kann geschlossen werden.
timeout /t 8 >nul

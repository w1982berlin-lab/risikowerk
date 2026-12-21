@echo off
chcp 65001 >nul
title RisikoWerk
cd /d "%~dp0"
echo.
echo   ==== RISIKOWERK ====
echo   1) Agenten-Zentrale startet im Browser
echo   2) Analyse wird gerechnet
echo   3) Dashboard oeffnet sich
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
start "" "ausgabe\bericht.html"
echo.
echo   Fertig. Dieses Fenster kann geschlossen werden.
timeout /t 8 >nul

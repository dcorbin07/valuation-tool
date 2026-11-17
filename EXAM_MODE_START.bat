@echo off
rem ============================================================
rem  EXAM MODE START - pauses every scheduled task that could pop up a window.
rem  Run this BEFORE an exam. It pauses every scheduled task outside Windows itself:
rem  the Valquo save/sync/backup tasks, On The Steps, the day-trade scanner, the
rem  options bot, and any app updaters. It ends with ALL CLEAR or NOT CLEAR.
rem  Windows asks for administrator permission - click Yes.
rem  Run EXAM_MODE_END.bat afterwards to turn exactly those tasks back on.
rem ============================================================
net session >nul 2>&1
if errorlevel 1 (
  echo Asking Windows for administrator permission - click Yes on the prompt.
  powershell -NoProfile -Command "try { Start-Process -FilePath '%~f0' -Verb RunAs -ErrorAction Stop } catch { Write-Host 'Permission was not granted, so nothing was changed.'; Read-Host 'Press Enter to close' }"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0exam_mode.ps1" -Mode Pause
if errorlevel 1 pause

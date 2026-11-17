@echo off
rem ============================================================
rem  EXAM MODE CHECK - read-only. Lists every scheduled task and says whether
rem  any of them can still run. Changes nothing. Use it any time you want to be sure.
rem  Windows asks for administrator permission so it can see every task - click Yes.
rem ============================================================
net session >nul 2>&1
if errorlevel 1 (
  echo Asking Windows for administrator permission - click Yes on the prompt.
  powershell -NoProfile -Command "try { Start-Process -FilePath '%~f0' -Verb RunAs -ErrorAction Stop } catch { Write-Host 'Permission was not granted, so nothing was changed.'; Read-Host 'Press Enter to close' }"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0exam_mode.ps1" -Mode Check
if errorlevel 1 pause

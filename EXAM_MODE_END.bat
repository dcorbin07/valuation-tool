@echo off
rem ============================================================
rem  EXAM MODE END - turns back on exactly the tasks EXAM_MODE_START paused.
rem  Run this AFTER the exam. Tasks you had already turned off yourself stay off.
rem  Windows asks for administrator permission - click Yes.
rem ============================================================
net session >nul 2>&1
if errorlevel 1 (
  echo Asking Windows for administrator permission - click Yes on the prompt.
  powershell -NoProfile -Command "try { Start-Process -FilePath '%~f0' -Verb RunAs -ErrorAction Stop } catch { Write-Host 'Permission was not granted, so nothing was changed.'; Read-Host 'Press Enter to close' }"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0exam_mode.ps1" -Mode Resume
if errorlevel 1 pause

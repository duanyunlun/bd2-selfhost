@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
set "NO_PAUSE="
set "PS_ARGS="
for %%A in (%*) do (
  if /I "%%~A"=="--no-pause" (
    set "NO_PAUSE=1"
  ) else (
    set "PS_ARGS=!PS_ARGS! %%A"
  )
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_release.ps1"%PS_ARGS%
set "RC=%ERRORLEVEL%"
if not defined NO_PAUSE (
  echo.
  pause
)
exit /b %RC%

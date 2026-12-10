@echo off
rem ---------------------------------------------------------------
rem GitHub setup over SSH (wrapper).
rem
rem   double-click        -> detect identity + configure remote
rem   with -Push          -> detect + configure + push
rem       scripts\github-connect.cmd -Push
rem
rem Prerequisite: the public key is registered at
rem   https://github.com/settings/ssh/new
rem ---------------------------------------------------------------
chcp 65001 >nul
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0github-connect.ps1" %*
set "rc=%ERRORLEVEL%"
echo.
pause
endlocal & exit /b %rc%

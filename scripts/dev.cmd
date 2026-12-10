@echo off
rem ---------------------------------------------------------------
rem Open a ready-to-use PowerShell for the agent project.
rem Double-click this file, or run it from cmd.
rem
rem Why a .cmd wrapper: this machine blocks unsigned .ps1 files,
rem but passing -ExecutionPolicy Bypass explicitly works.
rem (Comments are ASCII-only on purpose: cmd.exe mangles UTF-8
rem  comments written without a codepage switch.)
rem ---------------------------------------------------------------
chcp 65001 >nul
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -NoExit -Command ". '%~dp0dev.ps1'"
endlocal

@echo off
setlocal
cd /d "%~dp0.."
if not exist node_modules\vite\package.json call npm ci
if errorlevel 1 goto failed
python ios\live.py %*
if not errorlevel 1 exit /b 0
:failed
pause

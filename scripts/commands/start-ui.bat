@echo off
cd /d "%~dp0..\..\src\pathyderm\ui"
if not exist node_modules (
    call npm ci --legacy-peer-deps
    if errorlevel 1 exit /b 1
)
if not defined REACT_APP_API_URL if defined API_PORT set "REACT_APP_API_URL=http://localhost:%API_PORT%"
call npm start

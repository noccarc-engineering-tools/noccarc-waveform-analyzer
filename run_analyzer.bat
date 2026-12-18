@echo off
cd /d "%~dp0"
where pythonw >nul 2>&1
if %errorlevel%==0 (
  start "" pythonw "%~dp0launch_analyzer.pyw"
) else (
  start "" pyw -3 "%~dp0launch_analyzer.pyw"
)

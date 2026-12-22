@echo off
rem Launch the monitoring report generator (detection report app)
cd /d "%~dp0"
set "PYW=C:\Users\LIUZIJIE\anaconda3\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw"
start "" "%PYW%" "app.py"

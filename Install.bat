@echo off
where py >nul 2>nul || (echo This needs Python 3: https://www.python.org/downloads/ & pause & exit /b 1)
py -B "%~dp0install.py" %*
set result=%errorlevel%
echo.
pause
exit /b %result%

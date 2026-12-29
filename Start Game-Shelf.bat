@echo off
where pyw >nul 2>nul || (echo Game-Shelf needs Python 3: https://www.python.org/downloads/ & pause & exit /b 1)
start "" pyw "%~dp0app.py"

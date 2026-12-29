@echo off
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort 47821 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if (-not $c) { 'Game-Shelf is not running.'; exit }; $p = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $c.OwningProcess); if ($p.CommandLine -notlike '*app.py*') { 'Another program is using the Game-Shelf port, so nothing was stopped.'; exit }; Stop-Process -Id $p.ProcessId; 'Game-Shelf has stopped.'"
"%SystemRoot%\System32\timeout.exe" /t 3 >nul

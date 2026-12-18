@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
where uv >nul 2>nul
if not errorlevel 1 (
  uv run --no-project --python 3.12 python connect.py
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 connect.py
  ) else (
    python connect.py
  )
)
if errorlevel 1 echo Setup did not finish. Check Python 3.10+, uv, and your network.
pause

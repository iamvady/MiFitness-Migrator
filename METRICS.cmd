@echo off
setlocal
cd /d "%~dp0"
py -3 -I -S -c "import sys;sys.exit(sys.version_info < (3,10))" >nul 2>nul
if not errorlevel 1 (
    py -3 -I -S -B -X utf8 run.py metrics
    goto finish
)
python -I -S -B -X utf8 run.py metrics
:finish
pause

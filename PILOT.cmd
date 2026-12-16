@echo off
setlocal
cd /d "%~dp0"
py -3 -I -S -c "import sys;sys.exit(sys.version_info < (3,10))" >nul 2>nul
if not errorlevel 1 (
    py -3 -I -S -B -X utf8 run.py pilot
    goto finish
)
python -I -S -c "import sys;sys.exit(sys.version_info < (3,10))" >nul 2>nul
if not errorlevel 1 (
    python -I -S -B -X utf8 run.py pilot
    goto finish
)
echo Python 3.10 or later is required. Python 3.12 or later is recommended.
:finish
pause

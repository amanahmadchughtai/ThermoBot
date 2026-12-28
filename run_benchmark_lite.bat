@echo off
cd /d "%~dp0"
py -3.12 daa_benchmark.py --quick
pause

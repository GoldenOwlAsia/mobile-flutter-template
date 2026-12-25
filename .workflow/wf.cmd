@echo off
rem wf launcher for Windows - needs Python 3.8+ (py launcher or python on PATH)
setlocal
set "WFDIR=%~dp0"
set "PYTHONPATH=%WFDIR%lib;%PYTHONPATH%"
set "PYTHONDONTWRITEBYTECODE=1"
where py >nul 2>nul
if not errorlevel 1 goto :py
where python >nul 2>nul
if not errorlevel 1 goto :python
echo wf: can Python 3.8+ - Python 3.8+ is required. 1>&2
echo   winget install Python.Python.3.12  (tick "Add to PATH"), roi mo lai terminal. 1>&2
exit /b 127
:py
py -3 -m wfkit %*
exit /b %ERRORLEVEL%
:python
python -m wfkit %*
exit /b %ERRORLEVEL%

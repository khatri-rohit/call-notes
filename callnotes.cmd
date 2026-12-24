@echo off
setlocal
set "VENV=%~dp0..\call-notes-data\venv"

if exist "%VENV%\ready" goto run
echo First run: setting up Python packages on this drive...
py -3.11 -m venv "%VENV%" || exit /b 1
"%VENV%\Scripts\python.exe" -m pip install --quiet --no-cache-dir --disable-pip-version-check -r "%~dp0requirements.txt" || exit /b 1
type nul > "%VENV%\ready"

:run
"%VENV%\Scripts\python.exe" "%~dp0callnotes.py" %*
exit /b %errorlevel%

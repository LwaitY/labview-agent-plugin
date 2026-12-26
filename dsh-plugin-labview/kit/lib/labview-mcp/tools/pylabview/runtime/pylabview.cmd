@echo off
rem Shim for the vendored Zuehlke/labview-mcp AIXML composer.
rem The upstream source checkout expects its own bundled python + pylabview
rem under tools\pylabview\runtime.  This repo already ships pylabview in
rem lib\pylabview, so point the launcher there instead of duplicating ~41 MB
rem of a second Python runtime.
setlocal
for %%i in ("%~dp0..\..\..\..\..") do set "ROOT=%%~fi"
set "PYTHONPATH=%ROOT%\lib\pylabview;%PYTHONPATH%"
set "PY=python"
if defined PYLABVIEW_PYTHON set "PY=%PYLABVIEW_PYTHON%"
"%PY%" -X utf8 "%ROOT%\lib\pylabview\pylabview\readRSRC.py" %*
exit /b %errorlevel%

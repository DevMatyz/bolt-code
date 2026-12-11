@echo off
rem Windows launcher for bolt: runs bin\bolt with Python 3.
setlocal
set "BOLT_PY=python"
where python >nul 2>nul || set "BOLT_PY=py -3"
%BOLT_PY% "%~dp0bolt" %*
exit /b %ERRORLEVEL%

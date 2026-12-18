@echo off
rem Ordenes del sistema. Ejemplo: estudio.cmd detener
"%~dp0python\python.exe" "%~dp0app\manage.py" %*

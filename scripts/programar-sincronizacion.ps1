# Sincroniza con Google Calendar cada pocos minutos mediante el Programador de tareas.
# Las variables LEX_* deben estar definidas como variables de entorno del usuario o del sistema.
# La tarea corre con el usuario actual y solo mientras tenga la sesion iniciada.
param([int]$Minutos = 5)

$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
# pythonw no abre una ventana cada vez. Los errores se ven en la pantalla de Google del sistema.
$python = Join-Path $raiz ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $python)) { throw "No se encontro $python" }

$accion = New-ScheduledTaskAction -Execute $python -Argument "manage.py sincronizar_google" -WorkingDirectory $raiz
$disparador = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes $Minutos)
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "Estudio - Google Calendar" -Action $accion -Trigger $disparador -Settings $opciones -Force

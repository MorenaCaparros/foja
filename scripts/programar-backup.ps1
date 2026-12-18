# Programa el backup diario en el Programador de tareas de Windows.
# Las variables LEX_* deben estar definidas como variables de entorno del usuario o del sistema.
# La tarea corre con el usuario actual y solo mientras tenga la sesion iniciada.
param([string]$Hora = "13:00")

$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
$python = Join-Path $raiz ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No se encontro $python" }

$accion = New-ScheduledTaskAction -Execute $python -Argument "manage.py backup" -WorkingDirectory $raiz
$disparador = New-ScheduledTaskTrigger -Daily -At $Hora
# Si la PC estaba apagada a esa hora, corre al encenderse.
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable
Register-ScheduledTask -TaskName "Estudio - backup diario" -Action $accion -Trigger $disparador -Settings $opciones -Force

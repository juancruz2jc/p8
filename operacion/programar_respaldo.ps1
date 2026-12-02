<#
  GUIA DE MANTENIMIENTO - operacion/programar_respaldo.ps1
  ----------------------------------------------------------------------
  Registra la tarea diaria de respaldo en Windows (una sola vez).
#>
# Crea o reemplaza la tarea diaria de respaldo en el Programador de tareas de Windows.
# Uso: powershell -ExecutionPolicy Bypass -File operacion\programar_respaldo.ps1 [-Hora 02:00]
# Corre con la sesion del usuario iniciada, sin pedir ni guardar su contrasena.

param([string]$Hora = '02:00')

$Nombre = 'p8 Respaldo diario'
$Script = Join-Path $PSScriptRoot 'respaldo_diario.ps1'

$accion = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Script`""
$disparador = New-ScheduledTaskTrigger -Daily -At $Hora
# StartWhenAvailable: si el equipo estaba apagado a esa hora, corre al volver a estar disponible.
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)
$usuario = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $Nombre -Action $accion -Trigger $disparador -Settings $ajustes -Principal $usuario -Force | Out-Null
Write-Host "Tarea '$Nombre' programada todos los dias a las $Hora."
Write-Host "Probarla ahora:  Start-ScheduledTask -TaskName '$Nombre'"
Write-Host "Ver resultado:   Get-Content logs_produccion\respaldo.log -Tail 10"

<#
  GUIA DE MANTENIMIENTO - operacion/postgres/programar_respaldo_postgres.ps1  (N53, D9)
  ----------------------------------------------------------------------
  Registra (o reemplaza) la tarea "p8 Respaldo PostgreSQL" en el Programador
  de tareas: todos los dias a la hora dada corre respaldo_postgres.ps1 con la
  sesion del usuario (no pide ni guarda su contrasena de Windows). Si el equipo
  estaba apagado a esa hora, corre al volver a estar disponible.
  Uso (desde la carpeta Web_p8):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\programar_respaldo_postgres.ps1 [-Hora 02:30]
  Antes: configurar_pgpass.ps1 (la tarea no puede pedir claves).
  Es aparte de "p8 Respaldo diario" (operacion\programar_respaldo.ps1, la base
  SQLite de produccion): en el corte (Fase 3) se decide si se unen.
#>
param([string]$Hora = '02:30')

$Nombre = 'p8 Respaldo PostgreSQL'
$Script = Join-Path $PSScriptRoot 'respaldo_postgres.ps1'

$accion = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Script`""
$disparador = New-ScheduledTaskTrigger -Daily -At $Hora
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$usuario = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $Nombre -Action $accion -Trigger $disparador -Settings $ajustes -Principal $usuario `
    -Description 'p8: pg_dump diario de las bases PostgreSQL (N53). Registro en logs_produccion\respaldo_postgres.log' `
    -Force | Out-Null
Write-Host "Tarea '$Nombre' programada todos los dias a las $Hora."
Write-Host "Probarla ahora:  Start-ScheduledTask -TaskName '$Nombre'"
Write-Host "Ver resultado:   Get-Content logs_produccion\respaldo_postgres.log -Tail 15"
Write-Host "                 (Get-ScheduledTaskInfo -TaskName '$Nombre').LastTaskResult   (0 = bien)"

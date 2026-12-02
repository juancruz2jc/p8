<#
  GUIA DE MANTENIMIENTO - operacion/respaldo_diario.ps1
  ----------------------------------------------------------------------
  Respaldo diario (lo corre la tarea programada). Log en logs_produccion.
#>
# Respaldo de la base y de media/. Lo ejecuta la tarea programada; tambien se puede correr a mano.

. "$PSScriptRoot\_entorno.ps1"

$Log = Join-Path $DirLogs 'respaldo.log'
Add-Content -Path $Log -Value "--- $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -Encoding UTF8

# El mensaje de error de un comando nativo no debe abortar el script antes de registrar el codigo de salida.
$ErrorActionPreference = 'Continue'
& cmd.exe /c "`"$Python`" manage.py respaldar_bd --incluir-media >> `"$Log`" 2>&1"
$codigo = $LASTEXITCODE
Add-Content -Path $Log -Value "Codigo de salida: $codigo" -Encoding UTF8
exit $codigo

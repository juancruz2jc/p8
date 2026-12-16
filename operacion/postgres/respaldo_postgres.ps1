<#
  GUIA DE MANTENIMIENTO - operacion/postgres/respaldo_postgres.ps1  (N53, D9)
  ----------------------------------------------------------------------
  Respaldo diario de las bases PostgreSQL (lo corre la tarea programada
  "p8 Respaldo PostgreSQL"; tambien se puede correr a mano). Todo el trabajo
  lo hace operacion\postgres\respaldo_pg.py: pg_dump de cada base con el rol
  p8_respaldo (clave en pgpass.conf), verificacion, retencion 14 diarios +
  6 mensuales y copia externa si RESPALDO_DESTINO_EXTERNO tiene valor.
  No carga .env.produccion (no necesita sus claves): de ahi solo se lee
  RESPALDO_DESTINO_EXTERNO.
  Registro: logs_produccion\respaldo_postgres.log
  Prueba de restauracion (a mano):  ... -Restaurar   (base temporal p8_restauracion_prueba)
    ... -Restaurar -Base p8_produccion          solo esa base
    ... -Restaurar -Desde E:\p8_respaldos        desde la copia externa (Fase 3)
#>
param([switch]$Restaurar, [string]$Base = '', [string]$Desde = '')
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$Ayudante = Join-Path $PSScriptRoot 'respaldo_pg.py'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
$env:PYTHONIOENCODING = 'utf-8'
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
# El mensaje de error de un programa no debe cortar el script antes de devolver su codigo.
$ErrorActionPreference = 'Continue'
if ($Desde) {
    if (-not $Restaurar) { throw '-Desde solo se usa con -Restaurar.' }
    if (-not (Test-Path $Desde)) { throw "No existe la carpeta $Desde" }
    $env:RESPALDO_PG_DIR = $Desde
}
if ($Restaurar) {
    $opciones = @()
    if ($Base) { $opciones = @('--base', $Base) }
    & $Python $Ayudante restaurar @opciones
} else { & $Python $Ayudante respaldar }
exit $LASTEXITCODE

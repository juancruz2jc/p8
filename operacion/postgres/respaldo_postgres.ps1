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
#>
param([switch]$Restaurar)
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$Ayudante = Join-Path $PSScriptRoot 'respaldo_pg.py'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
$env:PYTHONIOENCODING = 'utf-8'
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
# El mensaje de error de un programa no debe cortar el script antes de devolver su codigo.
$ErrorActionPreference = 'Continue'
if ($Restaurar) { & $Python $Ayudante restaurar } else { & $Python $Ayudante respaldar }
exit $LASTEXITCODE

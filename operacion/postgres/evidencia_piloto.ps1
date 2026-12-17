<#
  GUIA DE MANTENIMIENTO - operacion/postgres/evidencia_piloto.ps1  (N56)
  ----------------------------------------------------------------------
  Corre `manage.py evidencia_piloto` (limpieza de los ids aprobados e
  importacion de las conversaciones del piloto; ver apps/core/evidencia_piloto.py).
    - Destino: p8_produccion_ensayo (ajustes ensayo_produccion, sin correos,
      media en ..\respaldos\migracion_postgres\media_ensayo) o p8_produccion
      (ajustes de produccion, .env.produccion).
    - Escribe el rol p8_app_prod: su clave se pide con Read-Host -AsSecureString,
      vive solo en este proceso y se borra al salir. Con -Modo simular no se
      pide clave: lee con p8_respaldo (pgpass) en solo lectura.
    - El origen (p8_pruebas_usuarios_2026_12) se lee SIEMPRE con p8_respaldo
      (pgpass), en una conexion aparte de solo lectura. p8_respaldo no escribe.
    - Ventana del capitulo 3: 2026-12-10 a 2026-12-12 (hora de Bogota), que
      debe dar 49/1308/27/22; si no cuadra, el comando para sin cambiar nada.
  Uso (desde la carpeta Web_p8, en una ventana propia porque pide la clave):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\evidencia_piloto.ps1 -Base p8_produccion_ensayo -Modo simular
    powershell -ExecutionPolicy Bypass -File operacion\postgres\evidencia_piloto.ps1 -Base p8_produccion_ensayo -Modo aplicar
  En produccion: primero detener, respaldo_postgres.ps1 y migrar_esquema.ps1
  (docs/despliegue_checklist.md, "Evidencia del piloto").
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('p8_produccion_ensayo', 'p8_produccion')][string]$Base,
    [Parameter(Mandatory = $true)][ValidateSet('simular', 'aplicar')][string]$Modo,
    [string]$Lista = '',
    [string]$Desde = '2026-12-10',
    [string]$Hasta = '2026-12-12',
    [string]$Esperado = '49/1308/27/22',
    [string]$Servidor = '127.0.0.1',
    [int]$Puerto = 5432
)
. (Join-Path (Split-Path -Parent $PSScriptRoot) '_entorno.ps1')
$Respaldos = Join-Path (Split-Path -Parent $Proyecto) 'respaldos\n56'
if (-not $Lista) {
    $Lista = Join-Path $Respaldos ($(if ($Base -eq 'p8_produccion') { 'limpiar_ids_produccion.json' } else { 'limpiar_ids_ensayo.json' }))
}
if (-not (Test-Path $Lista)) { throw "No existe la lista de ids: $Lista" }

if ($Base -eq 'p8_produccion_ensayo') {
    $env:DJANGO_SETTINGS_MODULE = 'config.settings.ensayo_produccion'
    $env:P8_MEDIA_ENSAYO = Join-Path (Split-Path -Parent $Proyecto) 'respaldos\migracion_postgres\media_ensayo'
} else {
    if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
        if ($Modo -eq 'aplicar') { throw 'Produccion esta corriendo (puerto 8765): detengala antes de aplicar.' }
    }
}
$env:LLM_PROVEEDOR = 'ninguno'
$env:CHATBOT_PRECARGAR = '0'
$env:DB_MOTOR = 'postgres'
$env:DB_NOMBRE = $Base
$env:DB_HOST = $Servidor
$env:DB_PUERTO = "$Puerto"
$env:PYTHONIOENCODING = 'utf-8'
$codigo = 1
try {
    if ($Modo -eq 'aplicar') {
        $env:DB_USUARIO = 'p8_app_prod'
        Remove-Item Env:DB_USAR_PGPASS -ErrorAction SilentlyContinue
        $env:DB_CLAVE = Leer-Clave "Clave de p8_app_prod (base $Base)"
        if (-not $env:DB_CLAVE) { throw 'La clave esta vacia.' }
        & $Python manage.py migrate --check --noinput | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Faltan migraciones en ${Base}: corra antes operacion\postgres\migrar_esquema.ps1 -Base $Base" }
    } else {
        $env:DB_USUARIO = 'p8_respaldo'
        $env:DB_USAR_PGPASS = '1'
        Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue
    }
    & $Python manage.py evidencia_piloto --base $Base --origen-bd p8_pruebas_usuarios_2026_12 `
        --desde $Desde --hasta $Hasta --limpiar-ids $Lista --esperado $Esperado "--$Modo"
    $codigo = $LASTEXITCODE
    if ($codigo -eq 0) { Write-Host "OK ($Modo en $Base). Reportes en $Respaldos" -ForegroundColor Green }
    else { Write-Host 'El comando paro: no se cambio nada en la base (ver el mensaje de arriba).' -ForegroundColor Red }
}
finally {
    Remove-Item Env:DB_CLAVE, Env:P8_MEDIA_ENSAYO, Env:DB_USAR_PGPASS -ErrorAction SilentlyContinue
}
exit $codigo

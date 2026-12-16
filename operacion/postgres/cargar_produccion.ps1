<#
  GUIA DE MANTENIMIENTO - operacion/postgres/cargar_produccion.ps1  (N53, Fase 3)
  ----------------------------------------------------------------------
  Copia la base de produccion, db.sqlite3 (abierta en solo lectura; nunca se
  escribe), a PostgreSQL y la verifica tabla por tabla. Mismo script para el
  ensayo y para el corte, asi el corte repite un camino ya probado:
    ... -Base p8_produccion_ensayo    ensayo (Fase 3); admite -Reemplazar para repetirlo
    ... -Base p8_produccion           corte (seccion 17 de docs/migracion_postgres.md)
  PRODUCCION DEBE ESTAR DETENIDA: el script se niega si algo escucha en el
  puerto de produccion (8765) o si db.sqlite3-wal tiene datos.
  Uso (desde la carpeta Web_p8, en una ventana propia porque pide claves):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\cargar_produccion.ps1 -Base p8_produccion_ensayo
    ... -Seco    plan de migraciones y copia de prueba (si ya hay esquema); no deja nada
  Pasos: 1) esquema con p8_propietario (plan + confirmacion); 2) copia de
  prueba (--seco: copia, verifica y deshace); 3) copia real (confirmacion);
  4) con p8_app_prod (el rol con el que arranca produccion): migrate --check.
  db.sqlite3 tiene migraciones pendientes: migrar_desde_sqlite las aplica en
  una copia temporal (..\respaldos\migracion_postgres\tmp) que borra al final.
  Ajustes: los de produccion (.env.produccion via _entorno.ps1); en el ensayo,
  config.settings.ensayo_produccion (sin correos, media/ aparte).
  Claves con Read-Host -AsSecureString; solo en este proceso, se borran al salir.
  Reportes (solo cifras y hashes): ..\respaldos\migracion_postgres
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('p8_produccion_ensayo', 'p8_produccion')]
    [string]$Base,
    [switch]$Seco,
    [switch]$Reemplazar,
    [int]$PuertoProduccion = 8765,
    [string]$Servidor = '127.0.0.1',
    [int]$Puerto = 5432
)
if ($Reemplazar -and $Base -eq 'p8_produccion') { throw '-Reemplazar solo se usa con el ensayo.' }

. (Join-Path (Split-Path -Parent $PSScriptRoot) '_entorno.ps1')
$Origen = Join-Path $Proyecto 'db.sqlite3'
if (-not (Test-Path $Origen)) { throw "No existe el origen: $Origen" }

# Produccion detenida: nada escuchando en su puerto y el -wal vacio.
$escuchando = Get-NetTCPConnection -LocalPort $PuertoProduccion -State Listen -ErrorAction SilentlyContinue
if ($escuchando) { throw "Algo escucha en el puerto $PuertoProduccion (produccion sigue corriendo). Detengala con Ctrl+C en su ventana." }
$wal = "$Origen-wal"
if ((Test-Path $wal) -and (Get-Item $wal).Length -gt 0) {
    throw "$wal tiene datos (produccion no cerro limpio). Arranque y detenga produccion con Ctrl+C, o avise antes de seguir."
}

function Confirmar([string]$texto) { return (Read-Host "$texto (s/N)") -match '^\s*(s|si)\s*$' }

if ($Base -eq 'p8_produccion_ensayo') { $env:DJANGO_SETTINGS_MODULE = 'config.settings.ensayo_produccion' }
$env:LLM_PROVEEDOR = 'ninguno'
$env:DB_MOTOR = 'postgres'
$env:DB_NOMBRE = $Base
$env:DB_USUARIO = 'p8_propietario'
$env:DB_HOST = $Servidor
$env:DB_PUERTO = "$Puerto"
$sha = (Get-FileHash $Origen -Algorithm SHA256).Hash.ToLower()
Write-Host "Origen: $Origen (solo lectura), SHA-256 $sha"
try {
    $env:DB_CLAVE = Leer-Clave "Clave de p8_propietario (base $Base)"
    if (-not $env:DB_CLAVE) { throw 'La clave esta vacia.' }

    Write-Host "== 1. Esquema de $Base"
    & $Python manage.py migrate --plan
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo leer el plan (revise la clave y que la base exista).' }
    & $Python manage.py migrate --check --noinput | Out-Null
    if ($LASTEXITCODE -ne 0) {
        if ($Seco) { Write-Host 'MODO SECO: el esquema no existe todavia; sin esquema no hay copia de prueba.' -ForegroundColor Yellow; return }
        if (-not (Confirmar "Aplicar esas migraciones en $Base?")) { Write-Host 'Cancelado.'; return }
        & $Python manage.py migrate --noinput
        if ($LASTEXITCODE -ne 0) { throw 'Fallo migrate.' }
        & $Python manage.py migrate --check --noinput | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Quedaron migraciones pendientes.' }
    }
    Write-Host 'OK: esquema completo.' -ForegroundColor Green

    $opciones = @()
    if ($Reemplazar) { $opciones = @('--reemplazar') }
    Write-Host '== 2. Copia de prueba (se verifica y se deshace)'
    & $Python manage.py migrar_desde_sqlite --origen $Origen --destino default --seco @opciones
    if ($LASTEXITCODE -ne 0) { throw 'La copia de prueba fallo: no se cargo nada.' }
    if ($Seco) { Write-Host 'MODO SECO: no se cargo nada.' -ForegroundColor Yellow; return }

    if (-not (Confirmar "== 3. Copiar de verdad db.sqlite3 a $Base?")) { Write-Host 'Cancelado.'; return }
    & $Python manage.py migrar_desde_sqlite --origen $Origen --destino default @opciones
    if ($LASTEXITCODE -ne 0) { throw 'La copia fallo: se deshizo todo.' }

    Write-Host '== 4. Revision con el rol de produccion (p8_app_prod)'
    $env:DB_USUARIO = 'p8_app_prod'
    $env:DB_CLAVE = Leer-Clave 'Clave de p8_app_prod'
    if (-not $env:DB_CLAVE) { throw 'La clave de p8_app_prod esta vacia.' }
    & $Python manage.py migrate --check --noinput
    if ($LASTEXITCODE -ne 0) { throw 'migrate --check con p8_app_prod fallo (pendientes o sin conexion).' }
    $despues = (Get-FileHash $Origen -Algorithm SHA256).Hash.ToLower()
    if ($despues -ne $sha) { throw 'db.sqlite3 cambio durante la copia (no deberia pasar nunca): avise antes de seguir.' }
    Write-Host "OK: $Base cargada y verificada; db.sqlite3 sin cambios (SHA-256 $despues)." -ForegroundColor Green
    if ($Base -eq 'p8_produccion_ensayo') { Write-Host 'Siguiente: operacion\postgres\humo_ensayo.ps1' }
}
finally {
    Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue
}

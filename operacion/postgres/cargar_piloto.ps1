<#
  GUIA DE MANTENIMIENTO - operacion/postgres/cargar_piloto.ps1  (N53, Fase 2)
  ----------------------------------------------------------------------
  Copia el piloto actual, db.piloto.sqlite3 (abierto en solo lectura, sin
  limpiar nada), a la base PostgreSQL p8_piloto y lo verifica tabla por tabla.
  EL PILOTO DEBE ESTAR DETENIDO: el script se niega si algo escucha en el
  puerto del piloto (8766) o si db.piloto.sqlite3-wal tiene datos.
  Uso (desde la carpeta Web_p8, en una ventana propia porque pide claves):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\cargar_piloto.ps1
    ... -Seco          plan de migraciones y copia de prueba (si ya hay esquema); no deja nada
    ... -Reemplazar    si p8_piloto ya tiene datos: los borra antes (pide escribir el nombre)
  Pasos: 1) esquema con p8_propietario (plan + confirmacion); 2) copia de
  prueba (--seco: copia, verifica y deshace); 3) copia real (confirmacion);
  4) con p8_app_piloto (el rol con el que arranca el piloto): migraciones
  exigidas, migrate --check y lo que se limpiaria (solo lectura).
  Despues: start_piloto.ps1 -Motor postgres. Claves con Read-Host
  -AsSecureString; solo en este proceso, se borran al salir.
  Reportes (solo cifras y hashes): ..\respaldos\migracion_postgres
#>
param(
    [switch]$Seco,
    [switch]$Reemplazar,
    [int]$PuertoPiloto = 8766,
    [string]$Servidor = '127.0.0.1',
    [int]$Puerto = 5432
)
$Base = 'p8_piloto'
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$Origen = Join-Path $Proyecto 'db.piloto.sqlite3'
$Ayudante = Join-Path $Proyecto 'operacion\preparar_piloto.py'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
if (-not (Test-Path $Origen)) { throw "No existe el origen: $Origen" }

# El piloto detenido: nada escuchando en su puerto y el -wal vacio.
$escuchando = Get-NetTCPConnection -LocalPort $PuertoPiloto -State Listen -ErrorAction SilentlyContinue
if ($escuchando) { throw "Algo escucha en el puerto $PuertoPiloto (el piloto sigue corriendo). Detengalo con Ctrl+C en su ventana." }
$wal = "$Origen-wal"
if ((Test-Path $wal) -and (Get-Item $wal).Length -gt 0) {
    throw "$wal tiene datos (el piloto no cerro limpio). Arranque y detenga el piloto con Ctrl+C, o avise antes de seguir."
}

function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}
function Confirmar([string]$texto) { return (Read-Host "$texto (s/N)") -match '^\s*(s|si)\s*$' }

Set-Location $Proyecto
$env:DJANGO_SETTINGS_MODULE = 'config.settings.development'
$env:CHATBOT_PRECARGAR = '0'
$env:PYTHONIOENCODING = 'utf-8'
$env:LLM_PROVEEDOR = 'ninguno'
$env:DB_MOTOR = 'postgres'
$env:DB_NOMBRE = $Base
$env:DB_USUARIO = 'p8_propietario'
$env:DB_HOST = $Servidor
$env:DB_PUERTO = "$Puerto"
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

    if (-not (Confirmar "== 3. Copiar de verdad db.piloto.sqlite3 a $Base?")) { Write-Host 'Cancelado.'; return }
    & $Python manage.py migrar_desde_sqlite --origen $Origen --destino default @opciones
    if ($LASTEXITCODE -ne 0) { throw 'La copia fallo: se deshizo todo.' }

    Write-Host '== 4. Revision con el rol del piloto (p8_app_piloto, solo lectura)'
    $env:DB_USUARIO = 'p8_app_piloto'
    $env:DB_CLAVE = Leer-Clave 'Clave de p8_app_piloto'
    if (-not $env:DB_CLAVE) { throw 'La clave de p8_app_piloto esta vacia.' }
    & $Python $Ayudante migraciones-pg
    if ($LASTEXITCODE -ne 0) { throw 'Faltan migraciones exigidas por el piloto.' }
    & $Python manage.py migrate --check --noinput | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'migrate --check con p8_app_piloto encontro pendientes.' }
    Write-Host 'Datos de pruebas en p8_piloto (no se limpia nada aqui; start_piloto.ps1 -Motor postgres pregunta):'
    & $Python $Ayudante contar-pg
    if ($LASTEXITCODE -ne 0) { throw 'p8_app_piloto no pudo leer p8_piloto.' }
    Write-Host "OK: $Base cargado y verificado. Arranque: start_piloto.ps1 -Motor postgres" -ForegroundColor Green
}
finally {
    Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue
}

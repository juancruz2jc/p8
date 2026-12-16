<#
  GUIA DE MANTENIMIENTO - operacion/postgres/cargar_archivo_pruebas.ps1  (N53, Fase 2, D5-D7)
  ----------------------------------------------------------------------
  Carga UNA VEZ el archivo de las pruebas con usuarios: db.piloto.corrida1.sqlite3
  (completo, abierto en solo lectura) -> p8_pruebas_usuarios_2026_12, y lo verifica.
  Uso (desde la carpeta Web_p8, en una ventana propia porque pide claves):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\cargar_archivo_pruebas.ps1
    ... -Seco      plan de migraciones y copia de prueba (si ya hay esquema); no deja nada
  Pasos:
    1. Esquema: migrate con p8_propietario (muestra el plan y pide confirmacion).
    2. Copia de prueba (--seco: copia, verifica tabla por tabla y deshace).
    3. Copia real (pide confirmacion), verificada tabla por tabla.
    4. verificar_archivo_pruebas: cifras D6 (ventana 10-13 dic y total) en las
       dos bases, CSV de encuestas a ..\respaldos\pruebas_usuarios (D7) comparado
       con el SQLite, y el rol p8_lectura (lee; no escribe ni crea tablas).
  Claves: p8_propietario y p8_lectura con Read-Host -AsSecureString; solo en
  este proceso, se borran al salir. P8_ESQUEMA_ARCHIVO=1 es la unica llave que
  deja escribir en el archivo (config/settings/proteccion_bd.py) y vive solo
  aqui. Con datos ya cargados la copia se niega: no hay --reemplazar.
  Reportes (solo cifras y hashes): ..\respaldos\migracion_postgres
  Documentacion: docs/migracion_postgres.md
#>
param(
    [switch]$Seco,
    [string]$Servidor = '127.0.0.1',
    [int]$Puerto = 5432
)
$Base = 'p8_pruebas_usuarios_2026_12'
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$Origen = Join-Path $Proyecto 'db.piloto.corrida1.sqlite3'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
if (-not (Test-Path $Origen)) { throw "No existe el origen: $Origen" }
$wal = "$Origen-wal"
if ((Test-Path $wal) -and (Get-Item $wal).Length -gt 0) { throw "$wal tiene datos: no se puede leer el origen en solo lectura." }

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
$env:P8_ESQUEMA_ARCHIVO = '1'
try {
    $env:DB_CLAVE = Leer-Clave "Clave de p8_propietario (base $Base)"
    if (-not $env:DB_CLAVE) { throw 'La clave esta vacia.' }

    Write-Host "== 1. Esquema de $Base"
    & $Python manage.py migrate --plan
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo leer el plan (revise la clave y que la base exista).' }
    & $Python manage.py migrate --check --noinput | Out-Null
    $pendientes = $LASTEXITCODE -ne 0
    if ($pendientes) {
        if ($Seco) { Write-Host 'MODO SECO: el esquema no existe todavia; sin esquema no hay copia de prueba.' -ForegroundColor Yellow; return }
        if (-not (Confirmar "Aplicar esas migraciones en $Base?")) { Write-Host 'Cancelado.'; return }
        & $Python manage.py migrate --noinput
        if ($LASTEXITCODE -ne 0) { throw 'Fallo migrate.' }
        & $Python manage.py migrate --check --noinput | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Quedaron migraciones pendientes.' }
    }
    Write-Host 'OK: esquema completo.' -ForegroundColor Green

    Write-Host '== 2. Copia de prueba (se verifica y se deshace)'
    & $Python manage.py migrar_desde_sqlite --origen $Origen --destino default --seco
    if ($LASTEXITCODE -ne 0) { throw 'La copia de prueba fallo: no se cargo nada.' }
    if ($Seco) { Write-Host 'MODO SECO: no se cargo nada.' -ForegroundColor Yellow; return }

    if (-not (Confirmar "== 3. Copiar de verdad db.piloto.corrida1.sqlite3 a $Base?")) { Write-Host 'Cancelado.'; return }
    & $Python manage.py migrar_desde_sqlite --origen $Origen --destino default
    if ($LASTEXITCODE -ne 0) { throw 'La copia fallo: se deshizo todo.' }

    Write-Host '== 4. Verificacion del archivo (D6, D7 y rol de solo lectura)'
    $env:P8_CLAVE_LECTURA = Leer-Clave 'Clave de p8_lectura'
    if (-not $env:P8_CLAVE_LECTURA) { throw 'La clave de p8_lectura esta vacia.' }
    & $Python manage.py verificar_archivo_pruebas --origen $Origen --probar-lectura
    if ($LASTEXITCODE -ne 0) { throw 'La verificacion encontro diferencias (ver el reporte).' }
    Write-Host "OK: $Base cargado y verificado." -ForegroundColor Green
}
finally {
    Remove-Item Env:DB_CLAVE, Env:P8_CLAVE_LECTURA, Env:P8_ESQUEMA_ARCHIVO -ErrorAction SilentlyContinue
}

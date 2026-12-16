<#
  GUIA DE MANTENIMIENTO - operacion/postgres/migrar_esquema.ps1  (N53, D8)
  ----------------------------------------------------------------------
  Aplica las migraciones de Django en una base PostgreSQL con el rol
  PROPIETARIO (p8_propietario), el unico que puede cambiar el esquema. Los
  roles de aplicacion (p8_app_*) solo leen y escriben datos: por eso el
  arranque de produccion ya no migra solo (solo revisa con migrate --check).
  Uso (desde la carpeta Web_p8, en una ventana propia porque pide la clave):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\migrar_esquema.ps1 -Base p8_desarrollo
    ... -Seco      solo muestra el plan (migrate --plan), sin cambiar nada
  Bases: p8_desarrollo y p8_piloto con la configuracion de desarrollo;
  p8_produccion y p8_produccion_ensayo con la de produccion (.env.produccion,
  via operacion\_entorno.ps1). La clave de p8_propietario se pide con
  Read-Host -AsSecureString, vive solo en este proceso y se borra al salir.
  Documentacion: docs/migracion_postgres.md
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('p8_desarrollo', 'p8_piloto', 'p8_produccion_ensayo', 'p8_produccion', 'p8_pruebas_usuarios_2026_12')]
    [string]$Base,
    [switch]$Seco,
    [string]$Servidor = '127.0.0.1',
    [int]$Puerto = 5432
)
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }

function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}

if ($Base -like 'p8_produccion*') {
    # Configuracion de produccion (SECRET_KEY, etc.) desde .env.produccion.
    . (Join-Path $Proyecto 'operacion\_entorno.ps1')
} else {
    Set-Location $Proyecto
    $env:DJANGO_SETTINGS_MODULE = 'config.settings.development'
    $env:CHATBOT_PRECARGAR = '0'
    $env:PYTHONIOENCODING = 'utf-8'
}
if ($Base -eq 'p8_pruebas_usuarios_2026_12') {
    # El archivo de la tesis: solo para crear su esquema una vez (Fase 2), antes de copiar los datos.
    $env:P8_ESQUEMA_ARCHIVO = '1'
}
$env:DB_MOTOR = 'postgres'
$env:DB_NOMBRE = $Base
$env:DB_USUARIO = 'p8_propietario'
$env:DB_HOST = $Servidor
$env:DB_PUERTO = "$Puerto"
$env:LLM_PROVEEDOR = 'ninguno'
try {
    $env:DB_CLAVE = Leer-Clave "Clave de p8_propietario (base $Base)"
    if (-not $env:DB_CLAVE) { throw 'La clave esta vacia.' }
    Write-Host "== Plan de migraciones en $Base"
    & $Python manage.py migrate --plan
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo leer el plan (revise la clave y que la base exista).' }
    if ($Seco) { Write-Host 'MODO SECO: no se aplico nada.' -ForegroundColor Yellow; return }
    $resp = Read-Host "Aplicar esas migraciones en $Base? (s/N)"
    if ($resp -notmatch '^\s*(s|si)\s*$') { Write-Host 'Cancelado.'; return }
    & $Python manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) { throw 'Fallo migrate.' }
    & $Python manage.py migrate --check --noinput | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Quedaron migraciones pendientes.' }
    Write-Host "OK: $Base tiene todas las migraciones." -ForegroundColor Green
}
finally {
    Remove-Item Env:DB_CLAVE, Env:P8_ESQUEMA_ARCHIVO -ErrorAction SilentlyContinue
}

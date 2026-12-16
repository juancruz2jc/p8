<#
  GUIA DE MANTENIMIENTO - operacion/_entorno.ps1
  ----------------------------------------------------------------------
  Variables comunes de los scripts de operacion (rutas, .env.produccion).
  Si mueves el proyecto o el venv, ajusta las rutas aqui.
  N53 (Fase 3): el motor de la base sale SOLO de .env.produccion (DB_MOTOR=
  sqlite|postgres; sin la linea, sqlite como siempre). Las variables DB_* que
  traiga la terminal se descartan antes de leer el archivo, para que una
  terminal de desarrollo no cambie la base de produccion. La clave de
  PostgreSQL (DB_CLAVE) no va en ningun archivo del repositorio: la pide
  start_produccion.ps1 con Leer-Clave (abajo) o, si el dueno lo decide, una
  linea DB_CLAVE en .env.produccion (ignorado por git).
#>
# Entorno comun de los scripts de operacion. Se carga con: . "$PSScriptRoot\_entorno.ps1"
# Las variables se definen solo para este proceso: el desarrollo sigue usando .env.
# load_dotenv no sobrescribe variables ya definidas.

$Proyecto = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$ArchivoEnv = Join-Path $Proyecto '.env.produccion'
$DirLogs = Join-Path $Proyecto 'logs_produccion'

if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
if (-not (Test-Path $ArchivoEnv)) { throw "Falta $ArchivoEnv. Copia .env.example y completalo." }

# N53: solo .env.produccion decide la base (ver la guia de arriba).
foreach ($nombre in 'DB_MOTOR', 'DB_NOMBRE', 'DB_USUARIO', 'DB_CLAVE', 'DB_HOST', 'DB_PUERTO',
                    'DB_CONN_MAX_AGE', 'DB_CONNECT_TIMEOUT', 'DJANGO_SQLITE_PATH') {
    Remove-Item "Env:$nombre" -ErrorAction SilentlyContinue
}

foreach ($linea in Get-Content $ArchivoEnv -Encoding UTF8) {
    $linea = $linea.Trim()
    if ($linea -eq '' -or $linea.StartsWith('#') -or -not $linea.Contains('=')) { continue }
    $partes = $linea.Split('=', 2)
    [Environment]::SetEnvironmentVariable($partes[0].Trim(), $partes[1].Trim(), 'Process')
}

# N53: motor de la base. Sin DB_MOTOR en .env.produccion: sqlite (db.sqlite3), como antes.
$env:DB_MOTOR = "$env:DB_MOTOR".Trim().ToLower()
if (-not $env:DB_MOTOR) { $env:DB_MOTOR = 'sqlite' }
if ($env:DB_MOTOR -notin @('sqlite', 'postgres')) { throw "DB_MOTOR='$($env:DB_MOTOR)' no es valido en .env.produccion: use sqlite o postgres." }
if ($env:DB_MOTOR -eq 'postgres' -and (-not $env:DB_NOMBRE -or -not $env:DB_USUARIO)) {
    throw 'Con DB_MOTOR=postgres, .env.produccion debe tener DB_NOMBRE y DB_USUARIO.'
}

# Pide una clave sin mostrarla; queda solo en la variable que la reciba.
function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}

$env:VIRTUAL_ENV = Join-Path $Proyecto 'venv'
$env:Path = (Join-Path $Proyecto 'venv\Scripts') + ';' + $env:Path
$env:DJANGO_SETTINGS_MODULE = 'config.settings.production'
$env:PYTHONIOENCODING = 'utf-8'
$env:CHATBOT_PRECARGAR = '0'

New-Item -ItemType Directory -Force -Path $DirLogs | Out-Null
Set-Location $Proyecto

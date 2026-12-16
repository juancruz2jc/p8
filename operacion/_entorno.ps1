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
  N54: con LLM_PROVEEDOR=nube en .env.produccion, este archivo deja el
  proceso en LLM_PROVEEDOR=ninguno (los comandos auxiliares no tienen las
  claves) y guarda el del archivo en $ProveedorChatArchivo; solo
  start_produccion.ps1 lo repone, con las claves, antes de Waitress.
  N55: DOMINIO_PUBLICO, URL_PUBLICA, PERMITIR_TRYCLOUDFLARE y TUNEL_MODO
  salen solo de .env.produccion (las de la terminal se descartan).
#>
# Entorno comun de los scripts de operacion. Se carga con: . "$PSScriptRoot\_entorno.ps1"
# Las variables se definen solo para este proceso: el desarrollo sigue usando .env.
# load_dotenv no sobrescribe variables ya definidas.

$Proyecto = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$ArchivoEnv = Join-Path $Proyecto '.env.produccion'
# N54: start_produccion.ps1 -Seco -EnvPrueba <archivo> (solo modo seco, pruebas).
if ($ArchivoEnvSeco) { $ArchivoEnv = $ArchivoEnvSeco }
$DirLogs = Join-Path $Proyecto 'logs_produccion'

if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
if (-not (Test-Path $ArchivoEnv)) { throw "Falta $ArchivoEnv. Copia .env.example y completalo." }

# N53: solo .env.produccion decide la base (ver la guia de arriba).
foreach ($nombre in 'DB_MOTOR', 'DB_NOMBRE', 'DB_USUARIO', 'DB_CLAVE', 'DB_HOST', 'DB_PUERTO',
                    'DB_CONN_MAX_AGE', 'DB_CONNECT_TIMEOUT', 'DJANGO_SQLITE_PATH') {
    Remove-Item "Env:$nombre" -ErrorAction SilentlyContinue
}
# N54: igual con la configuracion del chat: solo la del archivo (una terminal
# de desarrollo o de pruebas no cambia como responde produccion).
Get-ChildItem Env: | Where-Object { $_.Name -match '^(LLM_|CONDUCTOR_|SEGURIDAD_|ENTENDIMIENTO_|PRECIOS_EN_VINETAS$)' } |
    ForEach-Object { Remove-Item -Path ("Env:" + $_.Name) -ErrorAction SilentlyContinue }
# N55: igual con el dominio y el tunel (DOMINIO_PUBLICO, URL_PUBLICA,
# PERMITIR_TRYCLOUDFLARE, TUNEL_MODO): solo los de .env.produccion.
foreach ($nombre in 'DOMINIO_PUBLICO', 'URL_PUBLICA', 'PERMITIR_TRYCLOUDFLARE', 'TUNEL_MODO') {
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

# N54: con LLM_PROVEEDOR=nube (sin claves, que solo pide start_produccion.ps1)
# Django no arranca: los comandos auxiliares (migrate, collectstatic,
# respaldos) corren sin modelo. El proveedor del archivo queda en
# $ProveedorChatArchivo; start_produccion.ps1 lo repone justo antes de Waitress.
$ProveedorChatArchivo = "$env:LLM_PROVEEDOR".Trim().ToLower()
if (-not $ProveedorChatArchivo) { $ProveedorChatArchivo = 'local' }
if ($ProveedorChatArchivo -eq 'nube') { $env:LLM_PROVEEDOR = 'ninguno' }

# Pide una clave sin mostrarla; queda solo en la variable que la reciba.
function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}

# N54: produccion (8765) y piloto (8766) usan las mismas claves de Groq, pero
# cada base lleva su propio contador diario (ConsumoNubeDia): juntos pueden
# pasar el limite diario del proveedor. Solo mira si el puerto escucha.
function Test-PuertoEscuchando([int]$puerto) {
    try { return [bool](Get-NetTCPConnection -State Listen -LocalPort $puerto -ErrorAction Stop) }
    catch { return $false }
}

$env:VIRTUAL_ENV = Join-Path $Proyecto 'venv'
$env:Path = (Join-Path $Proyecto 'venv\Scripts') + ';' + $env:Path
$env:DJANGO_SETTINGS_MODULE = 'config.settings.production'
$env:PYTHONIOENCODING = 'utf-8'
$env:CHATBOT_PRECARGAR = '0'

New-Item -ItemType Directory -Force -Path $DirLogs | Out-Null
Set-Location $Proyecto

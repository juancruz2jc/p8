<#
  GUIA DE MANTENIMIENTO - operacion/_entorno.ps1
  ----------------------------------------------------------------------
  Variables comunes de los scripts de operacion (rutas, .env.produccion).
  Si mueves el proyecto o el venv, ajusta las rutas aqui.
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

foreach ($linea in Get-Content $ArchivoEnv -Encoding UTF8) {
    $linea = $linea.Trim()
    if ($linea -eq '' -or $linea.StartsWith('#') -or -not $linea.Contains('=')) { continue }
    $partes = $linea.Split('=', 2)
    [Environment]::SetEnvironmentVariable($partes[0].Trim(), $partes[1].Trim(), 'Process')
}

$env:VIRTUAL_ENV = Join-Path $Proyecto 'venv'
$env:Path = (Join-Path $Proyecto 'venv\Scripts') + ';' + $env:Path
$env:DJANGO_SETTINGS_MODULE = 'config.settings.production'
$env:PYTHONIOENCODING = 'utf-8'
$env:CHATBOT_PRECARGAR = '0'

New-Item -ItemType Directory -Force -Path $DirLogs | Out-Null
Set-Location $Proyecto

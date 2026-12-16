<#
  GUIA DE MANTENIMIENTO - operacion/postgres/configurar_pgpass.ps1  (N53, D12)
  ----------------------------------------------------------------------
  Guarda la clave del rol p8_respaldo en %APPDATA%\postgresql\pgpass.conf (el
  archivo que leen pg_dump y psycopg) para que la tarea programada respalde sin
  pedir nada. Solo la linea de p8_respaldo; permisos: sin herencia y control
  total solo para el usuario de Windows actual. Muestra los permisos al final.
  Uso (desde la carpeta Web_p8):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\configurar_pgpass.ps1
    ... -SoloRevisar   no pide clave: solo revisa y muestra los permisos
  La clave se pide con Read-Host -AsSecureString y solo pasa al ayudante por el
  entorno de este proceso; nunca se muestra ni queda en el repositorio.
  Cambiar la clave de p8_respaldo: crear_bases.ps1 -CambiarClave y luego este script.
#>
param([switch]$SoloRevisar)
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$Ayudante = Join-Path $PSScriptRoot 'respaldo_pg.py'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }

function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}

try {
    if ($SoloRevisar) {
        & $Python $Ayudante permisos
    } else {
        $env:P8_CLAVE_RESPALDO = Leer-Clave 'Clave de p8_respaldo'
        if (-not $env:P8_CLAVE_RESPALDO) { throw 'La clave esta vacia.' }
        & $Python $Ayudante pgpass
    }
    exit $LASTEXITCODE
}
finally {
    Remove-Item Env:P8_CLAVE_RESPALDO -ErrorAction SilentlyContinue
}

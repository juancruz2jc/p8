<#
  GUIA DE MANTENIMIENTO - operacion/postgres/crear_bases.ps1  (N53)
  ----------------------------------------------------------------------
  Crea (o revisa, si ya existen) los roles y las bases PostgreSQL de p8 con
  sus permisos. Idempotente: se puede correr cuantas veces haga falta.
  La logica esta en postgres_admin.py (mismo folder).
  Uso (desde la carpeta Web_p8, en una ventana de PowerShell propia porque
  pide claves):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\crear_bases.ps1 -Bases p8_desarrollo -GuardarEnEnv
    ... -Seco                 muestra lo que haria, sin crear ni cambiar nada
    ... -Bases p8_piloto,p8_pruebas_usuarios_2026_12    (Fase 2)
    ... -Bases p8_produccion_ensayo,p8_produccion       (Fase 3)
    ... -CambiarClave p8_app_dev                        (cambia la clave de un rol)
  Claves:
    - superusuario (postgres): se pide con Read-Host -AsSecureString.
    - roles nuevos: se piden igual (dos veces), salvo p8_app_dev y p8_pruebas
      con -GuardarEnEnv: esas se generan al azar y se guardan en .env
      (ignorado por git). DB_MOTOR no se toca: el desarrollo sigue en sqlite
      hasta que se elija postgres a mano.
    - viven solo en variables de este proceso y se borran al terminar.
    - al servidor llega el verificador SCRAM, nunca la clave.
  Requisitos: PostgreSQL 18 en 127.0.0.1:5432 con ICU (es-CO). No toca los
  servidores 13 (5433) ni 16 (5434).
  Documentacion: docs/migracion_postgres.md (seccion 6.3 y Fase 1).
#>
param(
    [string[]]$Bases = @('p8_desarrollo'),
    [switch]$Seco,
    [switch]$GuardarEnEnv,
    [string[]]$CambiarClave = @(),
    [string]$Servidor = '127.0.0.1',
    [int]$Puerto = 5432,
    [string]$Superusuario = 'postgres'
)
$Proyecto = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
$Ayudante = Join-Path $PSScriptRoot 'postgres_admin.py'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
Set-Location $Proyecto
$env:PYTHONIOENCODING = 'utf-8'
# Las listas pueden llegar como "a,b" (un solo texto) o como a,b.
$Bases = @($Bases | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$CambiarClave = @($CambiarClave | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}

$comunes = @('--bases') + $Bases + @('--servidor', $Servidor, '--puerto', "$Puerto", '--superusuario', $Superusuario)
if ($GuardarEnEnv) { $comunes += '--guardar-env' }
if ($CambiarClave.Count) { $comunes += @('--cambiar-clave') + $CambiarClave }
$variables = @('P8_PG_ADMIN_CLAVE')
try {
    Write-Host "== PostgreSQL en ${Servidor}:$Puerto  bases: $($Bases -join ', ')"
    $texto = "Clave del superusuario '$Superusuario'"
    if ($Seco) { $texto += ' (Enter para ver el plan sin conectarse)' }
    $env:P8_PG_ADMIN_CLAVE = Leer-Clave $texto
    if (-not $env:P8_PG_ADMIN_CLAVE -and -not $Seco) { throw 'La clave del superusuario esta vacia.' }
    if (-not $Seco) {
        $faltan = @(& $Python $Ayudante faltan @comunes)
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo revisar el servidor (ver el error arriba).' }
        foreach ($rol in $faltan | Where-Object { $_ }) {
            $rol = $rol.Trim()
            $primera = Leer-Clave "Clave nueva para el rol $rol (12+ caracteres, sin espacios ni tildes)"
            $segunda = Leer-Clave "Repita la clave de $rol"
            if ($primera -ne $segunda) { throw "Las dos claves de $rol no coinciden. No se creo nada." }
            $nombre = 'P8_CLAVE_' + $rol.ToUpper()
            Set-Item -Path "Env:$nombre" -Value $primera
            $variables += $nombre
            $primera = $null; $segunda = $null
        }
    }
    $argumentos = @('aplicar') + $comunes
    if ($Seco) { $argumentos += '--seco' }
    & $Python $Ayudante @argumentos
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la creacion de roles y bases (ver el error arriba). Se puede volver a correr.' }
    if ($Seco) { Write-Host 'MODO SECO: no se creo ni cambio nada.' -ForegroundColor Yellow }
    else { Write-Host 'Listo.' -ForegroundColor Green }
}
finally {
    foreach ($v in $variables) { Remove-Item -Path "Env:$v" -ErrorAction SilentlyContinue }
}

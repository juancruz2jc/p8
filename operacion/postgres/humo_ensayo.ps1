<#
  GUIA DE MANTENIMIENTO - operacion/postgres/humo_ensayo.ps1  (N53, Fase 3)
  ----------------------------------------------------------------------
  Prueba de humo del ensayo de produccion, sin tocar produccion:
    - ajustes config.settings.ensayo_produccion (los de produccion, sin
      correos y con media/ en ..\respaldos\migracion_postgres\media_ensayo);
    - base p8_produccion_ensayo con el rol p8_app_prod (pide su clave);
    - migrate --check (como start_produccion.ps1 con postgres, D8) y check --deploy;
    - collectstatic (igual que start_produccion.ps1) y Waitress con los mismos
      parametros que produccion, pero en 127.0.0.1:8767 y sin tunel;
    - operacion\postgres\humo_ensayo.py (HTTP real) y reporte JSON en
      ..\respaldos\migracion_postgres.
  Al terminar detiene Waitress y borra la carpeta media_ensayo (solo tenia
  el PDF ficticio de la prueba). Nunca usa los puertos 8765 ni 8766.
  Uso (desde la carpeta Web_p8, despues de cargar_produccion.ps1 -Base p8_produccion_ensayo):
    powershell -ExecutionPolicy Bypass -File operacion\postgres\humo_ensayo.ps1
#>
param([int]$PuertoEnsayo = 8767, [int]$Hilos = 8, [string]$Servidor = '127.0.0.1', [int]$Puerto = 5432)
if ($PuertoEnsayo -in @(8765, 8766)) { throw 'El ensayo no usa los puertos 8765 ni 8766.' }

. (Join-Path (Split-Path -Parent $PSScriptRoot) '_entorno.ps1')
if (Get-NetTCPConnection -LocalPort $PuertoEnsayo -State Listen -ErrorAction SilentlyContinue) {
    throw "El puerto $PuertoEnsayo esta ocupado: elija otro con -PuertoEnsayo."
}
$env:DJANGO_SETTINGS_MODULE = 'config.settings.ensayo_produccion'
$env:LLM_PROVEEDOR = 'ninguno'
$env:CHATBOT_PRECARGAR = '0'
$env:DB_MOTOR = 'postgres'
$env:DB_NOMBRE = 'p8_produccion_ensayo'
$env:DB_USUARIO = 'p8_app_prod'
$env:DB_HOST = $Servidor
$env:DB_PUERTO = "$Puerto"
$env:P8_MEDIA_ENSAYO = Join-Path (Split-Path -Parent $Proyecto) 'respaldos\migracion_postgres\media_ensayo'
$Sello = Get-Date -Format 'yyyyMMdd-HHmmss'
$Waitress = $null
$codigo = 1
try {
    $env:DB_CLAVE = Leer-Clave 'Clave de p8_app_prod'
    if (-not $env:DB_CLAVE) { throw 'La clave esta vacia.' }

    Write-Host '== Esquema (migrate --check con p8_app_prod)'
    & $Python manage.py migrate --check --noinput
    if ($LASTEXITCODE -ne 0) { throw 'Hay migraciones pendientes o no hubo conexion.' }
    Write-Host '== check --deploy'
    & $Python manage.py check --deploy
    if ($LASTEXITCODE -ne 0) { throw 'check --deploy encontro errores.' }
    Write-Host '== Archivos estaticos'
    & $Python manage.py collectstatic --noinput | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Fallo collectstatic.' }

    Write-Host "== Waitress en 127.0.0.1:$PuertoEnsayo (ensayo, sin tunel)"
    $Waitress = Start-Process -FilePath (Join-Path $Proyecto 'venv\Scripts\waitress-serve.exe') -ArgumentList @(
        "--listen=127.0.0.1:$PuertoEnsayo", "--threads=$Hilos",
        '--trusted-proxy=127.0.0.1', '--trusted-proxy-headers="x-forwarded-proto x-forwarded-for"',
        '--clear-untrusted-proxy-headers', 'config.wsgi:application'
    ) -WorkingDirectory $Proyecto -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $DirLogs "ensayo-waitress-$Sello.out.log") `
      -RedirectStandardError (Join-Path $DirLogs "ensayo-waitress-$Sello.err.log")
    $listo = $false
    foreach ($intento in 1..30) {
        Start-Sleep -Seconds 2
        if ($Waitress.HasExited) { throw 'Waitress termino al arrancar. Revise logs_produccion\ensayo-waitress-*.err.log' }
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:$PuertoEnsayo/politica-privacidad/" -UseBasicParsing `
                -Headers @{ 'X-Forwarded-Proto' = 'https' } -MaximumRedirection 0 -TimeoutSec 5
            if ($r.StatusCode -eq 200) { $listo = $true; break }
        } catch { }
    }
    if (-not $listo) { throw 'Waitress no respondio 200 en /politica-privacidad/.' }
    Write-Host 'OK: Waitress responde 200'

    Write-Host '== Prueba de humo'
    & $Python (Join-Path $PSScriptRoot 'humo_ensayo.py') --url "http://127.0.0.1:$PuertoEnsayo"
    $codigo = $LASTEXITCODE
    if ($codigo -eq 0) { Write-Host 'OK: prueba de humo del ensayo sin fallas.' -ForegroundColor Green }
    else { Write-Host 'La prueba de humo tuvo fallas (ver arriba y el reporte).' -ForegroundColor Red }
}
finally {
    if ($Waitress -and -not $Waitress.HasExited) { & taskkill.exe /PID $Waitress.Id /T /F | Out-Null }
    Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue
    if (Test-Path $env:P8_MEDIA_ENSAYO) { Remove-Item -Recurse -Force $env:P8_MEDIA_ENSAYO }
}
exit $codigo

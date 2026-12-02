<#
  GUIA DE MANTENIMIENTO - operacion/start_produccion.ps1
  ----------------------------------------------------------------------
  Arranca PRODUCCION (Waitress + tunel de Cloudflare). Puerto e hilos por
  parametro. La URL publica queda en logs_produccion/url_publica.txt.
#>
# Arranca produccion: Waitress + tunel rapido de Cloudflare. Ctrl+C detiene ambos.
# Uso: powershell -ExecutionPolicy Bypass -File operacion\start_produccion.ps1

param([int]$Puerto = 8765, [int]$Hilos = 8)

. "$PSScriptRoot\_entorno.ps1"

$Modelo = 'qwen2.5:7b'
$Sello = Get-Date -Format 'yyyyMMdd-HHmmss'
$Servidor = $null
$Tunel = $null

function Detener($proceso) {
    # /T: waitress-serve.exe lanza un python hijo que tambien hay que cerrar.
    if ($proceso -and -not $proceso.HasExited) { & taskkill.exe /PID $proceso.Id /T /F | Out-Null }
}

Write-Host '== Ollama'
try {
    $modelos = (Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5).models.name
    if ($modelos -contains $Modelo) { Write-Host "OK: Ollama responde y tiene $Modelo" }
    else { Write-Warning "Ollama responde, pero falta el modelo $Modelo. El asesor remitira a WhatsApp." }
} catch {
    Write-Warning 'Ollama no responde. El arbol de botones funciona; el asesor remitira a WhatsApp.'
}

Write-Host '== Migraciones'
& $Python manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { throw 'Fallo migrate.' }

Write-Host '== Archivos estaticos'
& $Python manage.py collectstatic --noinput
if ($LASTEXITCODE -ne 0) { throw 'Fallo collectstatic.' }

try {
    Write-Host "== Waitress en 127.0.0.1:$Puerto con $Hilos hilos"
    # Solo escucha en local y confia en cloudflared. Sin estos encabezados de
    # confianza, Django no ve HTTPS y la redireccion entra en bucle.
    $env:CHATBOT_PRECARGAR = '1'
    $Servidor = Start-Process -FilePath (Join-Path $Proyecto 'venv\Scripts\waitress-serve.exe') -ArgumentList @(
        "--listen=127.0.0.1:$Puerto", "--threads=$Hilos",
        '--trusted-proxy=127.0.0.1', '--trusted-proxy-headers="x-forwarded-proto x-forwarded-for"',
        '--clear-untrusted-proxy-headers', 'config.wsgi:application'
    ) -WorkingDirectory $Proyecto -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $DirLogs "waitress-$Sello.out.log") `
      -RedirectStandardError (Join-Path $DirLogs "waitress-$Sello.err.log")

    $listo = $false
    foreach ($intento in 1..30) {
        Start-Sleep -Seconds 2
        if ($Servidor.HasExited) { throw 'Waitress termino al arrancar. Revisa logs_produccion.' }
        try {
            $respuesta = Invoke-WebRequest -Uri "http://127.0.0.1:$Puerto/politica-privacidad/" -UseBasicParsing `
                -Headers @{ 'X-Forwarded-Proto' = 'https' } -MaximumRedirection 0 -TimeoutSec 5
            if ($respuesta.StatusCode -eq 200) { $listo = $true; break }
        } catch { }
    }
    if (-not $listo) { throw 'Waitress no respondio 200 en /politica-privacidad/.' }
    Write-Host 'OK: Waitress responde 200'

    Write-Host '== Tunel de Cloudflare'
    $LogTunel = Join-Path $DirLogs "cloudflared-$Sello.err.log"
    $Tunel = Start-Process -FilePath 'cloudflared' -ArgumentList @(
        'tunnel', '--url', "http://127.0.0.1:$Puerto", '--no-autoupdate'
    ) -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $DirLogs "cloudflared-$Sello.out.log") -RedirectStandardError $LogTunel

    $url = $null
    foreach ($intento in 1..30) {
        Start-Sleep -Seconds 2
        if ($Tunel.HasExited) { throw 'cloudflared termino al arrancar. Revisa logs_produccion.' }
        $coincidencia = Select-String -Path $LogTunel -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($coincidencia) { $url = $coincidencia.Matches[0].Value; break }
    }
    if (-not $url) { throw 'No se obtuvo la URL del tunel. Revisa logs_produccion.' }

    Set-Content -Path (Join-Path $DirLogs 'url_publica.txt') -Value $url -Encoding ASCII
    Write-Host ''
    Write-Host "URL publica: $url" -ForegroundColor Green
    Write-Host "Panel:       $url/admin-p8/" -ForegroundColor Green
    Write-Host 'La URL cambia si se reinicia el tunel. Ctrl+C para detener.'

    while ($true) {
        Start-Sleep -Seconds 5
        if ($Servidor.HasExited) { throw 'Waitress se detuvo.' }
        if ($Tunel.HasExited) { throw 'cloudflared se detuvo.' }
    }
}
finally {
    Detener $Tunel
    Detener $Servidor
    Write-Host 'Produccion detenida.'
}

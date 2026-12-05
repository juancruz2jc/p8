<#
  GUIA DE MANTENIMIENTO - operacion/probar.ps1  (G27, B9)
  ----------------------------------------------------------------------
  Arranca el servidor de DESARROLLO para probar el chat a mano con un
  proveedor de modelo elegido, siempre sobre db.mejoras.sqlite3 (nunca
  db.sqlite3 ni produccion).

  Uso (desde la carpeta Web_p8):
    .\operacion\probar.ps1 -Modo ninguno      # solo reglas, sin modelo
    .\operacion\probar.ps1 -Modo local        # Ollama en esta maquina
    .\operacion\probar.ps1 -Modo nube -UrlBase https://... -Modelos modelo1,modelo2

  Que hace:
    1. Variables de desarrollo: config.settings.development y
       DJANGO_SQLITE_PATH = db.mejoras.sqlite3.
    2. Borra del proceso TODAS las LLM_* anteriores (nada heredado de otra
       prueba) y pone las del modo elegido. Los valores por defecto son los
       de .env.example (TPM 6500, esfuerzo low, plazos 8 s / 12 s).
    3. Modo nube: pide la clave con Read-Host -AsSecureString. La clave vive
       SOLO en las variables de este proceso: no se escribe en ningun
       archivo, no se muestra y se borra al terminar.
    4. Muestra un aviso con el proveedor EFECTIVO.
    5. Corre manage.py check y:
         nube  -> manage.py diagnostico_nube --llamar (una llamada real por modelo)
         local -> revisa que Ollama responda y lo precalienta
    6. Arranca runserver (Ctrl+C para terminar).

  Cuidado: los modos nube y local SI llaman al proveedor real. Las pruebas
  automaticas nunca usan este script (usan proveedores falsos).
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('nube', 'local', 'ninguno')]
    [string]$Modo,
    [string]$UrlBase = '',
    [string]$Modelos = '',
    [string]$Puerto = '8000'
)

$ErrorActionPreference = 'Stop'
$Proyecto = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Proyecto 'venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw "No existe el entorno virtual: $Python" }
Set-Location $Proyecto

# 1. Desarrollo sobre la base de mejoras.
$env:DJANGO_SETTINGS_MODULE = 'config.settings.development'
$env:DJANGO_SQLITE_PATH = Join-Path $Proyecto 'db.mejoras.sqlite3'
$env:PYTHONIOENCODING = 'utf-8'

# 2. Nada heredado: se borran las LLM_* del proceso.
Get-ChildItem Env: | Where-Object { $_.Name -like 'LLM_*' } | ForEach-Object {
    Remove-Item -Path ("Env:" + $_.Name) -ErrorAction SilentlyContinue
}

# Valores de .env.example (los mismos para los tres modos).
$env:LLM_TIMEOUT_NUBE_S = '8'
$env:LLM_LOCAL_TIMEOUT = '12'
$env:LLM_LOCAL_TIMEOUT_FRIO = '40'
$env:LLM_NUBE_TPM_MAX = '6500'
$env:LLM_NUBE_TPD_MAX = '180000'
$env:LLM_NUBE_RPM_MAX = '25'
$env:LLM_NUBE_RPD_MAX = '950'
$env:LLM_NUBE_ESFUERZO = 'low'
$env:LLM_NUBE_MAX_TOKENS = '600'
$env:LLM_NUBE_OCULTAR_RAZONAMIENTO = 'include_reasoning'
$env:LLM_LOCAL_MODELO = 'qwen2.5:7b'
$env:LLM_MAX_CONCURRENTES_LOCAL = '2'
$env:LLM_MAX_CONCURRENTES_NUBE = '6'
$env:LLM_PROVEEDOR = $Modo

$ClaveFijada = $false
try {
    if ($Modo -eq 'nube') {
        if (-not $UrlBase) { $UrlBase = Read-Host 'URL base de la nube (API compatible con OpenAI)' }
        if (-not $Modelos) { $Modelos = Read-Host 'Modelos de la nube, separados por comas (el primero es el principal)' }
        if (-not $UrlBase -or -not $Modelos) { throw 'Modo nube: faltan la URL base o los modelos.' }
        $lista = @($Modelos.Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        $env:LLM_NUBE_URL_BASE = $UrlBase.Trim()
        $env:LLM_NUBE_MODELOS = ($lista -join ',')
        $env:LLM_NUBE_MODELO = $lista[0]
        if ($lista.Count -gt 1) { $env:LLM_NUBE_MODELO_RESPALDO = $lista[1] }

        # 3. La clave: solo en memoria de este proceso.
        $segura = Read-Host 'Clave de la nube (no se muestra)' -AsSecureString
        $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
        try {
            $env:LLM_NUBE_CLAVE = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero)
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero)
        }
        if (-not $env:LLM_NUBE_CLAVE) { throw 'Modo nube: la clave esta vacia.' }
        $ClaveFijada = $true
    }

    # 4. Aviso con el proveedor efectivo (sin la clave).
    Write-Host ''
    Write-Host '==============================================================' -ForegroundColor Cyan
    Write-Host ("  PROVEEDOR EFECTIVO: {0}" -f $env:LLM_PROVEEDOR.ToUpper()) -ForegroundColor Cyan
    Write-Host ("  Base de datos:      {0}" -f $env:DJANGO_SQLITE_PATH)
    if ($Modo -eq 'nube') {
        Write-Host ("  URL base:           {0}" -f $env:LLM_NUBE_URL_BASE)
        Write-Host ("  Modelos:            {0}" -f $env:LLM_NUBE_MODELOS)
        Write-Host  '  Clave:              (en memoria de este proceso, no se muestra)'
    } elseif ($Modo -eq 'local') {
        Write-Host ("  Modelo local:       {0}  (plazo por turno {1} s)" -f $env:LLM_LOCAL_MODELO, $env:LLM_LOCAL_TIMEOUT)
    } else {
        Write-Host  '  Sin modelo: responden las reglas y el respaldo.'
    }
    Write-Host '==============================================================' -ForegroundColor Cyan
    Write-Host ''

    # 5. Chequeos.
    & $Python manage.py check
    if ($LASTEXITCODE -ne 0) { throw 'manage.py check fallo: revisa los avisos de arriba.' }

    if ($Modo -eq 'nube') {
        & $Python manage.py diagnostico_nube --llamar
        if ($LASTEXITCODE -ne 0) { Write-Warning 'diagnostico_nube --llamar reporto problemas (revisa arriba).' }
    } elseif ($Modo -eq 'local') {
        $ollama = if ($env:OLLAMA_BASE_URL) { $env:OLLAMA_BASE_URL } else { 'http://localhost:11434' }
        try {
            Invoke-RestMethod -Uri "$ollama/api/tags" -TimeoutSec 5 | Out-Null
            Write-Host "Ollama responde en $ollama. Precalentando $($env:LLM_LOCAL_MODELO)..."
            $cuerpo = @{ model = $env:LLM_LOCAL_MODELO; prompt = 'ok'; stream = $false; keep_alive = '30m' } | ConvertTo-Json
            Invoke-RestMethod -Uri "$ollama/api/generate" -Method Post -Body $cuerpo -ContentType 'application/json' -TimeoutSec 120 | Out-Null
            Write-Host 'Modelo local precalentado.' -ForegroundColor Green
        } catch {
            Write-Warning "Ollama no responde en $ollama ($($_.Exception.Message)). El chat usara el respaldo. Inicia 'ollama serve'."
        }
    }

    # 6. Servidor de desarrollo.
    Write-Host ''
    Write-Host "Abre http://127.0.0.1:$Puerto  (Ctrl+C para terminar)"
    & $Python manage.py runserver "127.0.0.1:$Puerto"
} finally {
    if ($ClaveFijada) { Remove-Item Env:LLM_NUBE_CLAVE -ErrorAction SilentlyContinue }
}

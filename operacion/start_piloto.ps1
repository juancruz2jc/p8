<#
  GUIA DE MANTENIMIENTO - operacion/start_piloto.ps1  (N42)
  ----------------------------------------------------------------------
  Arranca el PILOTO (5 personas externas desde el celular) con Waitress y un
  tunel rapido de Cloudflare, sobre db.piloto.sqlite3. Nunca usa db.sqlite3.
  Mismo patron que start_produccion.ps1 (no lo modifica): carga _entorno.ps1
  y usa config.settings.piloto (los de produccion: DEBUG apagado, HTTPS,
  cookies seguras; pero el correo va a archivos en logs_piloto/correos) y
  pisa, SOLO en este proceso, la base, el modo y las variables LLM_*.

  Uso (desde la carpeta Web_p8):
    powershell -ExecutionPolicy Bypass -File operacion\start_piloto.ps1
    ... -Seco          muestra lo que haria, sin copiar, limpiar ni arrancar nada
    ... -SinGemini     no pregunta por Gemini (queda apagado)
    ... -Puerto 8766 -Hilos 8
    ... -Motor postgres  N53: usa la base PostgreSQL p8_piloto con el rol
                       p8_app_piloto (pide su clave). Por defecto: sqlite.

  Que hace:
    1. db.piloto.sqlite3: si no existe, copia db.mejoras.sqlite3 y limpia en
       la COPIA los datos de pruebas (operacion/preparar_piloto.py). Si ya
       existe, pregunta antes de sobrescribirla (por defecto la conserva).
       Comprueba las migraciones exigidas y las pendientes.
    2. Variables del piloto (proveedores, topes) y las claves de Groq y de
       Gemini (Read-Host -AsSecureString; solo en memoria, se borran al salir).
    3. Waitress en 127.0.0.1 + cloudflared; verifica la portada, HTTPS y el
       CSRF por la URL publica antes de darla por lista.
    4. Banner: proveedores, topes, base, URLs, correo, Gemini, como apagar.
    5. Ctrl+C: detiene Waitress y el tunel. Cerrar la ventana con la X NO
       ejecuta la limpieza (quedan waitress-serve y cloudflared corriendo).
  Con -Motor postgres (N53) el paso 1 cambia: no se copia nada; se usa
  p8_piloto (cargada con operacion\postgres\cargar_piloto.ps1), se puede
  limpiar con preparar_piloto.py limpiar-pg (pregunta, por defecto no) y,
  si faltan migraciones, NO arranca: se aplican con
  operacion\postgres\migrar_esquema.ps1 -Base p8_piloto (rol propietario).
  N54: el banner avisa si produccion (8765) esta corriendo: comparten las
  claves de Groq y cada base lleva su propio contador diario. La misma
  configuracion del chat, para produccion: operacion/env_produccion_chatbot.txt
  (si cambias una variable LLM_*, CONDUCTOR_* o SEGURIDAD_* aqui, cambiala
  alli; tests/diagnostico/test_config_chatbot.py lo revisa).
  Logs: logs_piloto/ (sin claves). Datos y limpieza: docs/despliegue_checklist.md
  ("Piloto por tunel").
#>
param([int]$Puerto = 8766, [int]$Hilos = 8, [switch]$Seco, [switch]$SinGemini,
      [ValidateSet('sqlite', 'postgres')][string]$Motor = 'sqlite')

# Sin 'Stop': en PowerShell 5.1 la salida de Python por stderr se volveria un
# error. Como en start_produccion.ps1, se mira $LASTEXITCODE.
. "$PSScriptRoot\_entorno.ps1"

# --- Base del piloto (antes de cualquier llamada a Python) -------------------
$Origen = Join-Path $Proyecto 'db.mejoras.sqlite3'
$BasePiloto = Join-Path $Proyecto 'db.piloto.sqlite3'
$env:DJANGO_SQLITE_PATH = $BasePiloto
# N53: el motor lo decide este script, nunca .env.produccion (que en el corte
# apuntara a p8_produccion): sqlite -> db.piloto.sqlite3; postgres -> p8_piloto.
$env:DB_MOTOR = $Motor
Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue
$EsPostgres = $Motor -eq 'postgres'
if ($EsPostgres) {
    $env:DB_NOMBRE = 'p8_piloto'
    $env:DB_USUARIO = 'p8_app_piloto'
    if (-not $env:DB_HOST) { $env:DB_HOST = '127.0.0.1' }
    if (-not $env:DB_PUERTO) { $env:DB_PUERTO = '5432' }
    $BaseTexto = "PostgreSQL p8_piloto en $($env:DB_HOST):$($env:DB_PUERTO) (rol p8_app_piloto)"
} else {
    $BaseTexto = $BasePiloto
}
# N42b: los ajustes de produccion sin envio de correo (solo en este proceso).
$env:DJANGO_SETTINGS_MODULE = 'config.settings.piloto'
$Ayudante = Join-Path $PSScriptRoot 'preparar_piloto.py'
$DirLogs = Join-Path $Proyecto 'logs_piloto'
New-Item -ItemType Directory -Force -Path $DirLogs | Out-Null
$Sello = Get-Date -Format 'yyyyMMdd-HHmmss'
$Servidor = $null
$Tunel = $null

function Detener($proceso) {
    # /T: waitress-serve.exe lanza un python hijo que tambien hay que cerrar.
    if ($proceso -and -not $proceso.HasExited) { & taskkill.exe /PID $proceso.Id /T /F | Out-Null }
}

function Leer-Clave([string]$texto) {
    $segura = Read-Host $texto -AsSecureString
    $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero) }
}

function Ocultar-Correo([string]$correo) {
    if (-not $correo -or -not $correo.Contains('@')) { return '(sin definir)' }
    $partes = $correo.Split('@', 2)
    return $partes[0].Substring(0, [Math]::Min(2, $partes[0].Length)) + '***@' + $partes[1]
}

# --- Variables del piloto (solo este proceso) --------------------------------
# Nada heredado de .env.produccion: se borran las LLM_* y se ponen las del piloto.
Get-ChildItem Env: | Where-Object { $_.Name -like 'LLM_*' } | ForEach-Object {
    Remove-Item -Path ("Env:" + $_.Name) -ErrorAction SilentlyContinue
}
$env:LLM_MODO = 'conductor'
# Mientras se prepara (sin claves todavia), Django arranca sin proveedor:
# con 'nube' y sin clave, apps/chatbot/apps.py se niega a arrancar. Pasa a
# 'nube' justo antes de Waitress.
$env:LLM_PROVEEDOR = 'ninguno'
$env:LLM_NUBE_URL_BASE = 'https://api.groq.com/openai/v1'
$env:LLM_NUBE_MODELOS = 'openai/gpt-oss-20b,qwen/qwen3.8-27b,openai/gpt-oss-120b'
$env:LLM_NUBE_MODELO = 'openai/gpt-oss-20b'
$env:LLM_NUBE_AJUSTES_POR_MODELO = '{"qwen/qwen3.8-27b":{"esfuerzo":"none","ocultar":"reasoning_format"}}'
$env:LLM_RESPALDO_LOCAL = '0'
$env:LLM_NUBE_TPM_MAX = '6500'
$env:LLM_NUBE_TPD_MAX = '180000'
$env:LLM_NUBE_RPM_MAX = '25'
$env:LLM_NUBE_RPD_MAX = '950'
$env:CHATBOT_PRECARGAR = '0'
# N47: estimados encendidos (base.py los deja en False). Sin ellos toda
# pregunta de precio terminaba en «El valor depende de las medidas…».
$env:CONDUCTOR_ESTIMADO_ACTIVO = 'True'
$env:CONDUCTOR_ESTIMADO_TOTAL_ACTIVO = 'True'
# N52: medidas de seguridad del chat (encendidas; 0 apaga una sin tocar
# código si da falsos positivos). Ver docs/seguridad_chatbot.md.
$env:SEGURIDAD_FILTRO_INYECCION = '1'
$env:SEGURIDAD_LIMITES = '1'
$env:SEGURIDAD_ENLACES = '1'
$env:SEGURIDAD_ENCABEZADOS = '1'
# Piloto: 5-30 personas salen por la misma red (misma IP). El tope de
# solicitudes por IP sube a 40 para no bloquear a los participantes; el de
# celular/correo (3 por dia) queda igual.
$env:SEGURIDAD_SOLICITUDES_IP_DIA = '40'
$Gemini = $false


try {
    Write-Host '== cloudflared'
    $cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
    if (-not $cloudflared) {
        Write-Warning 'cloudflared no esta instalado. Instalalo con:  winget install --id Cloudflare.cloudflared'
        Write-Warning '(o descarga cloudflared-windows-amd64.msi de github.com/cloudflare/cloudflared/releases). No se instala nada solo.'
        if (-not $Seco) { throw 'Falta cloudflared.' }
    } else { Write-Host "OK: $($cloudflared.Source)" }

    Write-Host '== Base del piloto'
    if ($EsPostgres) {
        if ($Seco) {
            Write-Host "Se usaria $BaseTexto; se pediria su clave y se preguntaria si limpiar los datos de pruebas."
        } else {
            $env:DB_CLAVE = Leer-Clave 'Clave de p8_app_piloto'
            if (-not $env:DB_CLAVE) { throw 'La clave de p8_app_piloto esta vacia.' }
            & $Python $Ayudante contar-pg
            if ($LASTEXITCODE -ne 0) { throw 'No se pudo leer p8_piloto (revise la clave y cargar_piloto.ps1).' }
            if ((Read-Host 'Limpiar esos datos de pruebas en p8_piloto? (s/N)') -match '^\s*(s|si)\s*$') {
                & $Python $Ayudante limpiar-pg
                if ($LASTEXITCODE -ne 0) { throw 'Fallo la limpieza de p8_piloto (no se borro nada).' }
            } else {
                Write-Host 'Se usa p8_piloto tal como esta, sin limpiar.'
            }
        }
    }
    if (-not $EsPostgres -and -not (Test-Path $Origen)) { throw "No existe $Origen" }
    $copiar = (-not $EsPostgres) -and -not (Test-Path $BasePiloto)
    if ($EsPostgres) {
        # nada que copiar
    } elseif (-not $copiar) {
        if ($Seco) {
            Write-Host "Ya existe $BasePiloto : se preguntaria si sobrescribirla (por defecto se conserva)."
        } else {
            $resp = Read-Host "Ya existe db.piloto.sqlite3. Sobrescribirla con una copia limpia de db.mejoras? (s/N)"
            $copiar = $resp -match '^\s*(s|si)\s*$'
        }
    }
    if ($copiar -and $Seco) {
        Write-Host "Se copiaria $Origen -> $BasePiloto y se limpiaria en la copia:"
        & $Python $Ayudante contar $Origen
    } elseif ($copiar) {
        if (Test-Path $BasePiloto) { Remove-Item $BasePiloto, "$BasePiloto-wal", "$BasePiloto-shm" -ErrorAction SilentlyContinue }
        & $Python $Ayudante copiar $Origen $BasePiloto
        if ($LASTEXITCODE -ne 0) { throw 'Fallo la copia de la base.' }
        Write-Host 'Limpieza de datos de pruebas en la copia:'
        & $Python $Ayudante limpiar $BasePiloto
        if ($LASTEXITCODE -ne 0) { throw 'Fallo la limpieza de la copia.' }
    } elseif (-not $EsPostgres) {
        Write-Host "Se usa la base existente, sin limpiar: $BasePiloto"
    }

    Write-Host '== Migraciones'
    if ($EsPostgres) {
        if ($Seco) {
            Write-Host 'Se revisarian las migraciones de p8_piloto (sin aplicarlas: migrar_esquema.ps1 -Base p8_piloto).'
        } else {
            & $Python $Ayudante migraciones-pg
            $faltanPg = $LASTEXITCODE -ne 0
            & $Python manage.py migrate --check --noinput | Out-Null
            if ($faltanPg -or $LASTEXITCODE -ne 0) {
                throw 'p8_piloto tiene migraciones pendientes: no se arranca. Apliquelas con operacion\postgres\migrar_esquema.ps1 -Base p8_piloto'
            }
            Write-Host 'OK: p8_piloto tiene todas las migraciones.'
        }
    }
    $revisar = if (Test-Path $BasePiloto) { $BasePiloto } else { $Origen }
    $faltanExigidas = $false
    if (-not $EsPostgres) {
        & $Python $Ayudante migraciones $revisar
        $faltanExigidas = $LASTEXITCODE -ne 0
    }
    $pendientes = $false
    if (-not $EsPostgres -and (Test-Path $BasePiloto)) {
        & $Python manage.py migrate --check --noinput | Out-Null
        $pendientes = $LASTEXITCODE -ne 0
        if ($pendientes) { Write-Warning 'Hay migraciones sin aplicar en db.piloto.sqlite3.' }
    }
    if (($faltanExigidas -or $pendientes) -and -not $Seco) {
        $resp = Read-Host 'Aplicar las migraciones pendientes en db.piloto.sqlite3? (s/N)'
        if ($resp -notmatch '^\s*(s|si)\s*$') { throw 'Migraciones pendientes: no se arranca.' }
        & $Python manage.py migrate --noinput
        if ($LASTEXITCODE -ne 0) { throw 'Fallo migrate.' }
    }

    Write-Host '== Correo'
    # Modo seco sin base del piloto: los ajustes se leen apuntando al origen
    # (solo lectura de settings), para no crear un db.piloto.sqlite3 vacio.
    if (-not $EsPostgres -and -not (Test-Path $BasePiloto)) { $env:DJANGO_SQLITE_PATH = $Origen }
    $correo = & $Python manage.py shell -c "from django.conf import settings as s; print(s.EMAIL_BACKEND); print(s.EMAIL_HOST); print('si' if s.EMAIL_HOST_USER and s.EMAIL_HOST_PASSWORD else 'no'); print(s.NOTIFICACIONES_ADMIN_EMAIL or '')" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $correo) { $correo = @('(no se pudo leer)', '', 'no', '') }
    $env:DJANGO_SQLITE_PATH = $BasePiloto
    $correo = @($correo | Select-Object -Last 4)
    $SmtpReal = $correo[0] -like '*smtp*' -and $correo[2] -eq 'si'
    $CorreoArchivo = $correo[0] -like '*filebased*'

    if (-not $Seco) {
        Write-Host '== Claves (no se muestran ni se guardan)'
        $env:LLM_NUBE_CLAVE = Leer-Clave 'Clave de Groq'

        if (-not $env:LLM_NUBE_CLAVE) { throw 'La clave de Groq esta vacia.' }
        if (-not $SinGemini) {
            $resp = Read-Host 'Agregar Gemini como segundo proveedor? (s/N)'
            if ($resp -match '^\s*(s|si)\s*$') {
                $env:LLM_NUBE2_CLAVE = Leer-Clave 'Clave de Gemini'
                if ($env:LLM_NUBE2_CLAVE) { $Gemini = $true } else { Write-Warning 'Clave de Gemini vacia: queda apagado.' }
            }
        }
    }
    if ($Gemini) {
        $env:LLM_NUBE2_MODELOS = 'gemini-3.5-flash-lite'
        $env:LLM_NUBE2_URL_BASE = 'https://generativelanguage.googleapis.com/v1beta/openai/'
        $env:LLM_NUBE2_ESFUERZO = 'low'
        $env:LLM_NUBE2_JSON_MODO = 'prompt'
    }

    function Mostrar-Banner([string]$urlPublica, [string]$estado) {
        Write-Host ''
        Write-Host '==============================================================' -ForegroundColor Cyan
        Write-Host ("  PILOTO {0}" -f $estado) -ForegroundColor Cyan
        Write-Host ("  Modo:            {0}   proveedor nube (Groq)" -f $env:LLM_MODO)
        Write-Host ("  Groq:            {0}" -f $env:LLM_NUBE_MODELOS)
        Write-Host ("  Topes por modelo: TPM {0}  TPD {1}  RPM {2}  RPD {3}" -f $env:LLM_NUBE_TPM_MAX, $env:LLM_NUBE_TPD_MAX, $env:LLM_NUBE_RPM_MAX, $env:LLM_NUBE_RPD_MAX)
        if ($Gemini) {
            Write-Host ("  Gemini:          ACTIVO  {0} (esfuerzo {1}, JSON {2}; topes locales RPM 60, TPD 1.500.000)" -f $env:LLM_NUBE2_MODELOS, $env:LLM_NUBE2_ESFUERZO, $env:LLM_NUBE2_JSON_MODO)
        } else {
            Write-Host  '  Gemini:          APAGADO: si Groq se queda sin cupo, responden las reglas.' -ForegroundColor Yellow
        }
        Write-Host  '  Respaldo local:  no (sin Ollama)'
        Write-Host ("  Estimados:       rango {0}, total {1}" -f $env:CONDUCTOR_ESTIMADO_ACTIVO, $env:CONDUCTOR_ESTIMADO_TOTAL_ACTIVO)
        Write-Host ("  Seguridad:       inyeccion {0}, limites {1}, enlaces {2}, encabezados {3} (solicitudes por IP/dia: {4})" -f $env:SEGURIDAD_FILTRO_INYECCION, $env:SEGURIDAD_LIMITES, $env:SEGURIDAD_ENLACES, $env:SEGURIDAD_ENCABEZADOS, $env:SEGURIDAD_SOLICITUDES_IP_DIA)
        Write-Host ("  Base de datos:   {0}   (el piloto NO usa db.sqlite3 ni p8_produccion)" -f $BaseTexto)
        Write-Host ("  URL local:       http://127.0.0.1:{0}/" -f $Puerto)
        Write-Host ("  URL publica:     {0}" -f $urlPublica)
        if ($urlPublica -like 'https://*') { Write-Host ("  Panel:           {0}/admin-p8/  (login obligatorio; 5 intentos fallidos = 15 min de bloqueo)" -f $urlPublica) }
        if ($CorreoArchivo) {
            Write-Host  '  Correo:          archivo (no se envía nada)  -> logs_piloto\correos' -ForegroundColor Green
        } elseif ($SmtpReal) {
            Write-Host ("  CORREO:          SMTP REAL ({0}). Los avisos automaticos llegan a {1}." -f $correo[1], (Ocultar-Correo $correo[3])) -ForegroundColor Red
            Write-Host  '                   A los participantes solo si alguien los envia desde el panel.' -ForegroundColor Red
        } else {
            Write-Host ("  Correo:          {0} (no sale correo real)" -f $correo[0])
        }
        Write-Host  '  Contrasenas:     si las de los administradores de la base del piloto no son fuertes, cambialas' -ForegroundColor Yellow
        Write-Host  '                   antes de compartir la URL: manage.py changepassword (docs/despliegue_checklist.md, 3c).'
        if (Test-PuertoEscuchando 8765) {
            # N54: mismas claves de Groq, contadores diarios separados por base.
            Write-Host  '  AVISO:           PRODUCCION esta corriendo (8765). Si usa la nube con las mismas claves de Groq,' -ForegroundColor Red
            Write-Host  '                   cada base cuenta su propio consumo: juntos pueden pasar el limite diario.' -ForegroundColor Red
        }
        Write-Host  '  Apagar:          Ctrl+C en esta ventana (detiene Waitress y el tunel).' -ForegroundColor Yellow
        Write-Host  '                   Si se cierra la ventana con la X quedan corriendo: ver docs/despliegue_checklist.md (3c).'
        Write-Host '==============================================================' -ForegroundColor Cyan
        Write-Host ''
    }

    if ($Seco) {
        Mostrar-Banner '(se obtendria al arrancar el tunel)' '- MODO SECO (no se arranco nada)'
        Write-Host 'Modo seco: no se pidieron claves, no se copio ni limpio la base, no se arranco Waitress ni el tunel.'
        Write-Host "Gemini: se preguntaria al arrancar$(if ($SinGemini) { ' (no: -SinGemini)' })."
        return
    }

    $env:LLM_PROVEEDOR = 'nube'
    Write-Host '== Archivos estaticos'
    & $Python manage.py collectstatic --noinput | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Fallo collectstatic.' }

    Write-Host "== Waitress en 127.0.0.1:$Puerto con $Hilos hilos"
    # Solo escucha en local y confia en cloudflared (X-Forwarded-Proto: https).
    $Servidor = Start-Process -ErrorAction Stop -FilePath (Join-Path $Proyecto 'venv\Scripts\waitress-serve.exe') -ArgumentList @(
        "--listen=127.0.0.1:$Puerto", "--threads=$Hilos",
        '--trusted-proxy=127.0.0.1', '--trusted-proxy-headers="x-forwarded-proto x-forwarded-for"',
        '--clear-untrusted-proxy-headers', 'config.wsgi:application'
    ) -WorkingDirectory $Proyecto -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $DirLogs "waitress-$Sello.out.log") `
      -RedirectStandardError (Join-Path $DirLogs "waitress-$Sello.err.log")

    $listo = $false
    foreach ($intento in 1..30) {
        Start-Sleep -Seconds 2
        if ($Servidor.HasExited) { throw 'Waitress termino al arrancar. Revisa logs_piloto.' }
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Puerto/" -UseBasicParsing `
                -Headers @{ 'X-Forwarded-Proto' = 'https' } -MaximumRedirection 0 -TimeoutSec 5
            if ($r.StatusCode -eq 200) { $listo = $true; break }
        } catch { }
    }
    if (-not $listo) { throw 'Waitress no respondio 200 en la portada.' }
    Write-Host 'OK: Waitress responde 200 en la portada'

    Write-Host '== Tunel de Cloudflare'
    $LogTunel = Join-Path $DirLogs "cloudflared-$Sello.err.log"
    $Tunel = Start-Process -ErrorAction Stop -FilePath $cloudflared.Source -ArgumentList @(
        'tunnel', '--url', "http://127.0.0.1:$Puerto", '--no-autoupdate'
    ) -WindowStyle Hidden -PassThru `
      -RedirectStandardOutput (Join-Path $DirLogs "cloudflared-$Sello.out.log") -RedirectStandardError $LogTunel
    $url = $null
    foreach ($intento in 1..30) {
        Start-Sleep -Seconds 2
        if ($Tunel.HasExited) { throw 'cloudflared termino al arrancar. Revisa logs_piloto.' }
        $hallada = Select-String -Path $LogTunel -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hallada) { $url = $hallada.Matches[0].Value; break }
    }
    if (-not $url) { throw 'No se obtuvo la URL del tunel. Revisa logs_piloto.' }

    # Por la URL publica: portada (host aceptado + HTTPS), cookie CSRF segura y
    # un POST con el token (login vacio: no autentica ni cuenta como intento).
    Write-Host "== Verificando $url"
    $verificado = $false
    $detalle = ''
    foreach ($intento in 1..20) {
        Start-Sleep -Seconds 3
        try {
            $portada = Invoke-WebRequest -Uri "$url/" -UseBasicParsing -TimeoutSec 15
            $login = Invoke-WebRequest -Uri "$url/admin-p8/login/" -UseBasicParsing -TimeoutSec 15 -SessionVariable web
            $galleta = $web.Cookies.GetCookies($url) | Where-Object { $_.Name -eq 'csrftoken' } | Select-Object -First 1
            $token = [regex]::Match($login.Content, 'name="csrfmiddlewaretoken" value="([^"]+)"').Groups[1].Value
            $post = Invoke-WebRequest -Uri "$url/admin-p8/login/" -Method Post -UseBasicParsing -TimeoutSec 15 `
                -WebSession $web -Headers @{ 'Referer' = "$url/admin-p8/login/" } `
                -Body @{ csrfmiddlewaretoken = $token; username = ''; password = '' }
            if ($portada.StatusCode -eq 200 -and $galleta -and $galleta.Secure -and $post.StatusCode -eq 200) {
                $verificado = $true; break
            }
            $detalle = "portada $($portada.StatusCode), cookie segura $([bool]($galleta -and $galleta.Secure)), POST $($post.StatusCode)"
        } catch { $detalle = $_.Exception.Message }
    }
    if (-not $verificado) {
        Write-Warning "La URL publica no paso la verificacion ($detalle). No la compartas todavia; revisa logs_piloto."
    } else {
        Write-Host 'OK: portada por HTTPS, cookie CSRF segura y POST con token aceptado'
    }
    Set-Content -Path (Join-Path $DirLogs 'url_publica.txt') -Value $url -Encoding ASCII
    Mostrar-Banner $url $(if ($verificado) { 'LISTO' } else { 'ARRANCADO SIN VERIFICAR' })
    Write-Host 'El mapa pide la ubicacion solo por HTTPS: usa siempre la URL publica en los celulares.'

    while ($true) {
        Start-Sleep -Seconds 5
        if ($Servidor.HasExited) { throw 'Waitress se detuvo.' }
        if ($Tunel.HasExited) { throw 'cloudflared se detuvo.' }
    }
}
finally {
    Detener $Tunel
    Detener $Servidor
    Remove-Item Env:LLM_NUBE_CLAVE, Env:LLM_NUBE2_CLAVE, Env:DB_CLAVE -ErrorAction SilentlyContinue
    if (-not $Seco) { Write-Host 'Piloto detenido (Waitress y tunel cerrados).' }
}

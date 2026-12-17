<#
  GUIA DE MANTENIMIENTO - operacion/start_produccion.ps1
  ----------------------------------------------------------------------
  Arranca PRODUCCION (Waitress + tunel de Cloudflare). Puerto e hilos por
  parametro. La URL publica queda en logs_produccion/url_publica.txt.
  N53 (Fase 3): la base la decide DB_MOTOR en .env.produccion (_entorno.ps1).
    sqlite   (o sin la linea): como siempre, migrate --noinput sobre db.sqlite3.
    postgres: solo p8_produccion; pide la clave de DB_USUARIO (p8_app_prod)
             si .env.produccion no trae DB_CLAVE; corre migrate --check y, si
             hay pendientes, NO arranca (D8: migrar_esquema.ps1 -Base p8_produccion).
             La clave vive solo en este proceso y en Waitress; se borra al salir.
  Guia de corte y vuelta atras: docs/migracion_postgres.md (seccion 17).
  N54: el chat lo decide el bloque "Modelo de lenguaje" de .env.produccion
  (plantilla: operacion/env_produccion_chatbot.txt, igual que el piloto).
    LLM_PROVEEDOR=nube: pide la clave de Groq y, si se quiere, la de Gemini
             (Read-Host -AsSecureString; solo en memoria, se borran al salir).
             Sin clave de Groq NO arranca. Ollama solo se revisa con
             LLM_RESPALDO_LOCAL=1.
    local    (o sin la linea): como antes (revisa Ollama y qwen2.5:7b).
  Banner con la configuracion efectiva (manage.py config_chatbot, sin claves)
  y aviso si el piloto (8766) esta corriendo: comparten las claves de Groq.
  Detalle: docs/despliegue_checklist.md, "Configuracion del chatbot en produccion".
  N55: tunel segun TUNEL_MODO en .env.produccion (sin la linea: rapido).
    servicio: dominio propio (DOMINIO_PUBLICO, URL_PUBLICA) por el tunel con
             nombre que corre como servicio de Windows "cloudflared". No lanza
             el tunel rapido; si el servicio no esta en ejecucion NO arranca
             (explica como iniciarlo; nunca lo inicia ni lo detiene). Tras
             Waitress comprueba que URL_PUBLICA responde 200 y lo muestra.
             Ctrl+C detiene solo Waitress.
    rapido:  como antes (*.trycloudflare.com, URL nueva en cada arranque);
             acepta esos hosts solo en este proceso (PERMITIR_TRYCLOUDFLARE=1)
             y los enlaces de los correos usan el host de la peticion.
  Detalle: docs/despliegue_checklist.md, "Dominio y tunel con nombre".
  N57B: correo segun CORREO_ACTIVO en .env.produccion (config/settings/correo.py).
    1: pide la contrasena de aplicacion de Gmail (Read-Host -AsSecureString,
       solo en la memoria de este proceso y de Waitress: CORREO_CLAVE_APP; se
       borra al salir), hace un login SMTP de prueba SIN enviar
       (manage.py probar_correo --solo-login) y el banner dice
       "Correo: Gmail activo (<cuenta>)". Si el login falla, muestra el motivo
       y pregunta si seguir con el correo en archivo.
    0 (o sin la linea): correo en archivo (logs_produccion\correos).
    EMAIL_HOST_PASSWORD en .env.produccion se ignora y se avisa: la
    contrasena no va en archivos.
  Detalle: docs/despliegue_checklist.md, "Correo".
#>
# Arranca produccion: Waitress + tunel de Cloudflare (servicio con nombre o tunel
# rapido, segun TUNEL_MODO). Ctrl+C detiene Waitress (y el tunel rapido, si lo lanzo).
# Uso: powershell -ExecutionPolicy Bypass -File operacion\start_produccion.ps1
#   ... -Seco           muestra el banner con la configuracion, sin pedir claves,
#                       sin revisar Ollama ni la base y sin arrancar nada
#   ... -SinGemini      no pregunta por Gemini (queda apagado)
#   ... -VerificarNube  con LLM_PROVEEDOR=nube, una llamada corta de prueba por
#                       modelo de Groq antes de abrir el tunel (consume cupo)
#   ... -Seco -EnvPrueba <archivo>  el banner con otro archivo en lugar de
#                       .env.produccion (solo con -Seco; lo usan las pruebas)

param([int]$Puerto = 8765, [int]$Hilos = 8, [switch]$Seco, [switch]$SinGemini, [switch]$VerificarNube,
      [string]$EnvPrueba)

if ($EnvPrueba) {
    if (-not $Seco) { throw '-EnvPrueba solo se acepta con -Seco.' }
    $ArchivoEnvSeco = (Resolve-Path $EnvPrueba).Path
}
. "$PSScriptRoot\_entorno.ps1"

$Modelo = 'qwen2.5:7b'
$Sello = Get-Date -Format 'yyyyMMdd-HHmmss'
$Servidor = $null
$Tunel = $null
# N54: proveedor del chat segun .env.produccion (_entorno.ps1 deja el proceso en
# 'ninguno' hasta tener las claves). Claves heredadas de la terminal: fuera.
$Nube = $ProveedorChatArchivo -eq 'nube'
$Gemini = $false
Remove-Item Env:LLM_NUBE_CLAVE, Env:LLM_NUBE2_CLAVE -ErrorAction SilentlyContinue
# N57B: correo. La contrasena de aplicacion solo la pide este script; una
# heredada de la terminal o escrita en .env.produccion no se usa.
Remove-Item Env:CORREO_CLAVE_APP -ErrorAction SilentlyContinue
$ClaveCorreoEnArchivo = [bool]$env:EMAIL_HOST_PASSWORD
Remove-Item Env:EMAIL_HOST_PASSWORD -ErrorAction SilentlyContinue
$env:CORREO_ACTIVO = "$env:CORREO_ACTIVO".Trim()
$CorreoPedido = $env:CORREO_ACTIVO -eq '1'
$CorreoFallo = $null

# N55: modo del tunel (ver la guia de arriba).
$ServicioTunel = 'cloudflared'
$TunelModo = "$env:TUNEL_MODO".Trim().ToLower()
if (-not $TunelModo) { $TunelModo = 'rapido' }
if ($TunelModo -notin @('servicio', 'rapido')) { throw "TUNEL_MODO='$TunelModo' no es valido en .env.produccion: use servicio o rapido." }
$UrlFija = $null
$Comprobacion = $null
if ($TunelModo -eq 'servicio') {
    $UrlFija = "$env:URL_PUBLICA".Trim().TrimEnd('/')
    if (-not $env:DOMINIO_PUBLICO -or -not $UrlFija.StartsWith('https://')) {
        throw 'Con TUNEL_MODO=servicio, .env.produccion debe tener DOMINIO_PUBLICO y URL_PUBLICA=https://... (ver docs/despliegue_checklist.md, "Dominio y tunel con nombre").'
    }
    # PERMITIR_TRYCLOUDFLARE: solo el de .env.produccion (emergencias; apagado sin la linea).
} else {
    # Tunel rapido: sus hosts solo se aceptan en este proceso, y los enlaces
    # absolutos usan el host de la peticion (el dominio no llegaria aqui).
    $env:PERMITIR_TRYCLOUDFLARE = '1'
    Remove-Item Env:URL_PUBLICA -ErrorAction SilentlyContinue
}

function Estado-ServicioTunel {
    # Solo lee el estado; este script nunca inicia ni detiene el servicio.
    $s = Get-Service -Name $ServicioTunel -ErrorAction SilentlyContinue
    if (-not $s) { return 'no instalado' }
    return "$($s.Status)"
}

function Probar-UrlPublica([string]$url, [int]$segundos = 45) {
    # GET a la portada por el dominio publico, con tiempo limite. Devuelve '200 OK' o el motivo.
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $limite = (Get-Date).AddSeconds($segundos)
    $motivo = 'sin respuesta'
    do {
        try {
            $r = Invoke-WebRequest -Uri "$url/" -UseBasicParsing -MaximumRedirection 0 -TimeoutSec 10
            if ($r.StatusCode -eq 200) { return '200 OK' }
            $motivo = "HTTP $($r.StatusCode)"
        } catch {
            $resp = $_.Exception.Response
            if ($resp) { $motivo = "HTTP $([int]$resp.StatusCode)" }
            else { $motivo = "$($_.Exception.Message)"; if ($motivo.Length -gt 120) { $motivo = $motivo.Substring(0, 120) } }
        }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $limite)
    return $motivo
}

function Detener($proceso) {
    # /T: waitress-serve.exe lanza un python hijo que tambien hay que cerrar.
    if ($proceso -and -not $proceso.HasExited) { & taskkill.exe /PID $proceso.Id /T /F | Out-Null }
}

function Leer-ConfigChat {
    # Configuracion efectiva con el proveedor del archivo (sin claves en la salida).
    $actual = $env:LLM_PROVEEDOR
    $env:LLM_PROVEEDOR = $ProveedorChatArchivo
    try {
        $json = & $Python manage.py config_chatbot --json 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $json) { return $null }
        return (($json | Select-Object -Last 1) | ConvertFrom-Json)
    } finally { $env:LLM_PROVEEDOR = $actual }
}

function Si-No($valor) { if ($valor) { 'si' } else { 'no' } }

function Mostrar-Banner($cfg, [string]$urlPublica, [string]$estado) {
    $c = $cfg.chatbot
    Write-Host ''
    Write-Host '==============================================================' -ForegroundColor Cyan
    Write-Host ("  PRODUCCION {0}" -f $estado) -ForegroundColor Cyan
    if ($env:DB_MOTOR -eq 'postgres') {
        Write-Host ("  Base de datos:   PostgreSQL {0} en {1}:{2} (rol {3})" -f $env:DB_NOMBRE, $env:DB_HOST, $env:DB_PUERTO, $env:DB_USUARIO)
    } else {
        Write-Host ("  Base de datos:   SQLite {0}" -f $(if ($env:DJANGO_SQLITE_PATH) { $env:DJANGO_SQLITE_PATH } else { 'db.sqlite3' }))
    }
    Write-Host ("  Chat:            modo {0}, proveedor {1}" -f $c.LLM_MODO, $ProveedorChatArchivo)
    if ($Nube) {
        Write-Host ("  Groq:            {0}" -f ($c.modelos_nube -join ', '))
        Write-Host ("  Topes por modelo: TPM {0}  TPD {1}  RPM {2}  RPD {3}  (reserva de salida {4})" -f $c.LLM_NUBE_TPM_MAX, $c.LLM_NUBE_TPD_MAX, $c.LLM_NUBE_RPM_MAX, $c.LLM_NUBE_RPD_MAX, $c.LLM_NUBE_RESERVA_SALIDA)
        if ($c.nube2_activa) {
            Write-Host ("  Gemini:          ACTIVO  {0} (esfuerzo {1}, JSON {2}; topes locales RPM {3}, TPD {4})" -f ($c.LLM_NUBE2_MODELOS -join ', '), $c.LLM_NUBE2_ESFUERZO, $c.LLM_NUBE2_JSON_MODO, $c.LLM_NUBE2_RPM_MAX, $c.LLM_NUBE2_TPD_MAX)
        } elseif ($Seco) {
            Write-Host ("  Gemini:          se preguntaria al arrancar ({0}){1}" -f ($c.LLM_NUBE2_MODELOS -join ', '), $(if ($SinGemini) { ' -> no: -SinGemini' }))
        } else {
            Write-Host  '  Gemini:          APAGADO: si Groq se queda sin cupo, responden las reglas.' -ForegroundColor Yellow
        }
        Write-Host ("  Respaldo local:  {0}" -f $(if ($c.LLM_RESPALDO_LOCAL -eq '1') { "si (Ollama $($c.LLM_LOCAL_MODELO))" } else { 'no (sin Ollama)' }))
    } else {
        Write-Host ("  Modelo local:    {0} (Ollama)" -f $c.LLM_LOCAL_MODELO)
    }
    Write-Host ("  Estimados:       rango {0}, total {1}" -f (Si-No $c.CONDUCTOR_ESTIMADO_ACTIVO), (Si-No $c.CONDUCTOR_ESTIMADO_TOTAL_ACTIVO))
    Write-Host ("  Seguridad:       inyeccion {0}, limites {1}, enlaces {2}, encabezados {3}" -f (Si-No $c.SEGURIDAD_FILTRO_INYECCION), (Si-No $c.SEGURIDAD_LIMITES), (Si-No $c.SEGURIDAD_ENLACES), (Si-No $c.SEGURIDAD_ENCABEZADOS))
    Write-Host ("                   solicitudes por IP/dia {0}, por contacto/dia {1}; mensaje max {2}, mensajes por conversacion {3}" -f $c.SEGURIDAD_SOLICITUDES_IP_DIA, $c.SEGURIDAD_SOLICITUDES_CONTACTO_DIA, $c.SEGURIDAD_MENSAJE_MAX, $c.SEGURIDAD_MENSAJES_MAX_SESION)
    $m = $cfg.correo
    if ($m.activo -and $m.smtp_real) {
        Write-Host ("  Correo:          Gmail activo ({0}); avisos al equipo a {1}" -f $m.cuenta, $m.avisos_a) -ForegroundColor Green
    } elseif ($m.activo -and $Seco) {
        Write-Host ("  Correo:          Gmail ({0}): al arrancar se pide la contrasena de aplicacion y se prueba el login" -f $m.cuenta)
    } elseif ($CorreoFallo) {
        Write-Host  "  Correo:          EN ARCHIVO (logs_produccion\correos): no sale correo real." -ForegroundColor Red
        Write-Host ("                   Gmail fallo: {0}" -f $CorreoFallo) -ForegroundColor Red
    } else {
        Write-Host  "  Correo:          en archivo (logs_produccion\correos): no sale correo real (CORREO_ACTIVO no es 1)" -ForegroundColor Yellow
    }
    if ($ClaveCorreoEnArchivo) {
        Write-Host  '  AVISO:           .env.produccion trae EMAIL_HOST_PASSWORD: se ignoro. Borre esa linea.' -ForegroundColor Red
    }
    Write-Host ("  URL local:       http://127.0.0.1:{0}/" -f $Puerto)
    if ($TunelModo -eq 'servicio') {
        $estadoServicio = Estado-ServicioTunel
        $colorServicio = if ($estadoServicio -eq 'Running') { 'Gray' } else { 'Red' }
        Write-Host ("  Tunel:           servicio de Windows '{0}' (tunel con nombre): {1}" -f $ServicioTunel, $estadoServicio) -ForegroundColor $colorServicio
    } else {
        Write-Host  '  Tunel:           rapido (*.trycloudflare.com; la URL cambia en cada arranque)'
    }
    Write-Host ("  URL publica:     {0}" -f $urlPublica)
    if ($urlPublica -like 'https://*') { Write-Host ("  Panel:           {0}/admin-p8/" -f $urlPublica) }
    if ($TunelModo -eq 'servicio') {
        if ($Seco) {
            Write-Host ("  Comprobacion:    {0}/ se probaria tras arrancar Waitress (modo seco: sin llamada)" -f $urlPublica)
        } elseif ($Comprobacion -eq '200 OK') {
            Write-Host ("  Comprobacion:    {0}/ -> 200 OK" -f $urlPublica) -ForegroundColor Green
        } elseif ($Comprobacion) {
            Write-Host ("  Comprobacion:    {0}/ NO RESPONDIO 200 ({1})." -f $urlPublica, $Comprobacion) -ForegroundColor Red
            Write-Host  '                   Waitress sigue en local: revise el servicio cloudflared y el tunel en Cloudflare.' -ForegroundColor Red
        }
    }
    if ($Nube -and (Test-PuertoEscuchando 8766)) {
        Write-Host  '  AVISO:           el PILOTO esta corriendo (8766) con las mismas claves de Groq. Cada base' -ForegroundColor Red
        Write-Host  '                   cuenta su propio consumo: juntos pueden pasar el limite diario. Detenga uno.' -ForegroundColor Red
    }
    if ($TunelModo -eq 'servicio') {
        Write-Host  "  Apagar:          Ctrl+C en esta ventana (detiene Waitress; el servicio $ServicioTunel sigue corriendo)." -ForegroundColor Yellow
    } else {
        Write-Host  '  Apagar:          Ctrl+C en esta ventana (detiene Waitress y el tunel).' -ForegroundColor Yellow
    }
    Write-Host '==============================================================' -ForegroundColor Cyan
    Write-Host ''
}

try {
    Write-Host '== Ollama'
    if ($Nube -and $env:LLM_RESPALDO_LOCAL -ne '1') {
        Write-Host 'No se revisa: el chat usa la nube y LLM_RESPALDO_LOCAL no es 1.'
    } elseif ($Seco) {
        Write-Host "Se revisaria que Ollama responda y tenga $Modelo (modo seco: sin llamada)."
    } else {
        try {
            $modelos = (Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5).models.name
            if ($modelos -contains $Modelo) { Write-Host "OK: Ollama responde y tiene $Modelo" }
            else { Write-Warning "Ollama responde, pero falta el modelo $Modelo. El asesor remitira a WhatsApp." }
        } catch {
            Write-Warning 'Ollama no responde. El arbol de botones funciona; el asesor remitira a WhatsApp.'
        }
    }

    if ($TunelModo -eq 'servicio') {
        Write-Host "== Tunel: servicio de Windows '$ServicioTunel'"
        $estadoServicio = Estado-ServicioTunel
        if ($estadoServicio -eq 'Running') {
            Write-Host 'OK: el servicio esta en ejecucion.'
        } elseif ($Seco) {
            Write-Warning "El servicio '$ServicioTunel' no esta en ejecucion (estado: $estadoServicio). Sin el, produccion no arrancaria."
        } else {
            throw ("El servicio de Windows '$ServicioTunel' no esta en ejecucion (estado: $estadoServicio). " +
                   "Inicielo en una terminal de administrador con: Start-Service $ServicioTunel  (o desde services.msc) " +
                   "y vuelva a arrancar. Para salir del paso con el tunel rapido: TUNEL_MODO=rapido en .env.produccion.")
        }
    }

    if ($env:DB_MOTOR -eq 'postgres') {
        # N53 (D8): el rol de la aplicacion (p8_app_prod) no cambia el esquema. Solo
        # se revisa; si faltan migraciones no arranca: se aplican a mano con
        # operacion\postgres\migrar_esquema.ps1 -Base p8_produccion (rol dueno).
        if ($env:DB_NOMBRE -ne 'p8_produccion') { throw "DB_NOMBRE='$($env:DB_NOMBRE)': produccion solo arranca con p8_produccion." }
        Write-Host "== Base: PostgreSQL $($env:DB_NOMBRE) en $($env:DB_HOST):$($env:DB_PUERTO) (rol $($env:DB_USUARIO))"
        if ($Seco) {
            Write-Host 'Modo seco: no se pide la clave ni se revisan las migraciones.'
        } else {
            if (-not $env:DB_CLAVE) { $env:DB_CLAVE = Leer-Clave "Clave de $($env:DB_USUARIO)" }
            if (-not $env:DB_CLAVE) { throw 'La clave esta vacia.' }
            & $Python manage.py migrate --check --noinput
            if ($LASTEXITCODE -ne 0) {
                Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue
                throw 'Hay migraciones pendientes o no hubo conexion (ver arriba). Aplicarlas con operacion\postgres\migrar_esquema.ps1 -Base p8_produccion y volver a arrancar.'
            }
            Write-Host 'OK: esquema al dia.'
        }
    } elseif ($Seco) {
        Write-Host '== Migraciones (SQLite): modo seco, no se aplican.'
    } else {
        Write-Host '== Migraciones (SQLite)'
        & $Python manage.py migrate --noinput
        if ($LASTEXITCODE -ne 0) { throw 'Fallo migrate.' }
    }

    if ($Nube -and -not $Seco) {
        Write-Host '== Claves del chat (no se muestran ni se guardan)'
        $env:LLM_NUBE_CLAVE = Leer-Clave 'Clave de Groq'
        if (-not $env:LLM_NUBE_CLAVE) {
            throw 'La clave de Groq esta vacia: con LLM_PROVEEDOR=nube produccion no arranca. Vuelva a arrancar con la clave o, para volver al modelo local, deje LLM_PROVEEDOR=local en .env.produccion.'
        }
        if (-not $SinGemini) {
            $resp = Read-Host 'Agregar Gemini como segundo proveedor? (s/N)'
            if ($resp -match '^\s*(s|si)\s*$') {
                $env:LLM_NUBE2_CLAVE = Leer-Clave 'Clave de Gemini'
                if ($env:LLM_NUBE2_CLAVE) { $Gemini = $true } else { Write-Warning 'Clave de Gemini vacia: queda apagado.' }
            }
        }
        if (-not $Gemini) { Remove-Item Env:LLM_NUBE2_CLAVE -ErrorAction SilentlyContinue }
        if ($VerificarNube) {
            Write-Host '== Verificacion de Groq (una llamada corta por modelo)'
            $env:LLM_PROVEEDOR = 'nube'
            $salida = @(& $Python manage.py diagnostico_nube --llamar 2>&1 | ForEach-Object { "$_" })
            $env:LLM_PROVEEDOR = 'ninguno'
            $salida | Where-Object { $_ -match '^(OK|FALLA|ERROR) ' } | ForEach-Object { Write-Host "  $_" }
            $bien = @($salida | Where-Object { $_ -match '^OK ' }).Count
            $mal = @($salida | Where-Object { $_ -match '^(FALLA|ERROR) ' }).Count
            if ($bien -eq 0) {
                Write-Host 'GROQ NO RESPONDIO a ninguna llamada de prueba (clave o servicio). El chat responderia con Gemini o las reglas.' -ForegroundColor Red
                if ((Read-Host 'Arrancar de todos modos? (s/N)') -notmatch '^\s*(s|si)\s*$') { throw 'Arranque cancelado: Groq no respondio.' }
            } elseif ($mal -gt 0) {
                Write-Warning "Groq: $bien modelo(s) respondieron y $mal fallaron (ver arriba)."
            } else {
                Write-Host "OK: Groq respondio con los $bien modelos."
            }
        }
    }

    if ($CorreoPedido -and -not $Seco) {
        Write-Host '== Correo: Gmail (la contrasena no se muestra ni se guarda)'
        if (-not $env:EMAIL_HOST_USER) { throw 'Con CORREO_ACTIVO=1, .env.produccion debe tener EMAIL_HOST_USER (la cuenta de Gmail).' }
        # Gmail la muestra en grupos de 4 con espacios: se quitan.
        $env:CORREO_CLAVE_APP = (Leer-Clave "Contrasena de aplicacion de Gmail ($($env:EMAIL_HOST_USER))") -replace '\s', ''
        $salida = @(& $Python manage.py probar_correo --solo-login 2>&1 | ForEach-Object { "$_" })
        $okLogin = $LASTEXITCODE -eq 0
        $linea = ($salida | Where-Object { $_ -match '^(OK|CommandError|ERROR)' } | Select-Object -Last 1)
        if ($okLogin) {
            Write-Host $linea -ForegroundColor Green
        } else {
            $CorreoFallo = if ($linea) { ($linea -replace '^CommandError:\s*', '') } else { 'sin detalle (ver arriba)' }
            Write-Host "GMAIL NO ACEPTO EL LOGIN: $CorreoFallo" -ForegroundColor Red
            if ((Read-Host 'Seguir con el correo en archivo (no sale correo real)? (s/N)') -notmatch '^\s*(s|si)\s*$') {
                throw 'Arranque cancelado: el login de Gmail fallo.'
            }
            $env:CORREO_ACTIVO = '0'
            Remove-Item Env:CORREO_CLAVE_APP -ErrorAction SilentlyContinue
        }
    }

    $Config = Leer-ConfigChat
    if (-not $Config) { throw 'No se pudo leer la configuracion del chat (manage.py config_chatbot).' }

    if ($Seco) {
        $urlSeco = if ($TunelModo -eq 'servicio') { $UrlFija } else { '(se obtendria al arrancar el tunel)' }
        Mostrar-Banner $Config $urlSeco '- MODO SECO (no se arranco nada)'
        Write-Host 'Modo seco: no se pidieron claves, no se reviso Ollama ni la base, no se arranco Waitress ni el tunel.'
        return
    }

    Write-Host '== Archivos estaticos'
    & $Python manage.py collectstatic --noinput
    if ($LASTEXITCODE -ne 0) { throw 'Fallo collectstatic.' }

    Write-Host "== Waitress en 127.0.0.1:$Puerto con $Hilos hilos"
    # Solo escucha en local y confia en cloudflared. Sin estos encabezados de
    # confianza, Django no ve HTTPS y la redireccion entra en bucle.
    $env:CHATBOT_PRECARGAR = '1'
    $env:LLM_PROVEEDOR = $ProveedorChatArchivo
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

    if ($TunelModo -eq 'servicio') {
        Write-Host "== Dominio publico: $UrlFija/ (hasta 45 s)"
        $Comprobacion = Probar-UrlPublica $UrlFija
        if ($Comprobacion -eq '200 OK') { Write-Host 'OK: el dominio responde 200' }
        else { Write-Warning "El dominio no respondio 200: $Comprobacion" }
        Set-Content -Path (Join-Path $DirLogs 'url_publica.txt') -Value $UrlFija -Encoding ASCII
        Mostrar-Banner $Config $UrlFija 'LISTO'
        Write-Host "Ctrl+C detiene Waitress; el servicio $ServicioTunel no se toca."
        $avisado = $false
        $vuelta = 0
        while ($true) {
            Start-Sleep -Seconds 5
            if ($Servidor.HasExited) { throw 'Waitress se detuvo.' }
            $vuelta++
            if ($vuelta % 12 -eq 0) {
                $estadoServicio = Estado-ServicioTunel
                if ($estadoServicio -ne 'Running' -and -not $avisado) {
                    Write-Warning "El servicio '$ServicioTunel' dejo de correr (estado: $estadoServicio): el dominio no llega. Inicielo con Start-Service $ServicioTunel (administrador)."
                    $avisado = $true
                } elseif ($estadoServicio -eq 'Running') { $avisado = $false }
            }
        }
    }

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
    Mostrar-Banner $Config $url 'LISTO'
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
    Remove-Item Env:DB_CLAVE, Env:LLM_NUBE_CLAVE, Env:LLM_NUBE2_CLAVE, Env:CORREO_CLAVE_APP -ErrorAction SilentlyContinue
    if (-not $Seco) { Write-Host 'Produccion detenida.' }
}

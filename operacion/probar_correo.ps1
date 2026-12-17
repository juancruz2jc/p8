<#
  GUIA DE MANTENIMIENTO - operacion/probar_correo.ps1  (N57B)
  ----------------------------------------------------------------------
  Envia UN correo de prueba con los ajustes de PRODUCCION (Gmail SMTP si
  CORREO_ACTIVO=1 en .env.produccion) y reporta OK o el motivo. Se puede
  correr mientras start_produccion.ps1 esta en otra ventana: no arranca
  servidores ni usa puertos (ni 8765 ni 8766), solo manage.py probar_correo.
  - Claves con Read-Host -AsSecureString (Leer-Clave): la contrasena de
    aplicacion de Gmail y, si .env.produccion no trae DB_CLAVE, la de
    DB_USUARIO (p8_app_prod), porque el intento queda en auditoria
    (EnvioCorreo). Solo en la memoria de este proceso; se borran al salir.
  - Solo con DB_MOTOR=postgres y DB_NOMBRE=p8_produccion: nunca toca
    db.sqlite3.
  Uso: powershell -ExecutionPolicy Bypass -File operacion\probar_correo.ps1 -Destino <correo>
  Detalle: docs/despliegue_checklist.md, seccion 12 "Correo".
#>
param([Parameter(Mandatory = $true)][string]$Destino)

. "$PSScriptRoot\_entorno.ps1"

# La contrasena solo se pide aqui; la de la terminal o la del archivo no se usan.
Remove-Item Env:CORREO_CLAVE_APP, Env:EMAIL_HOST_PASSWORD -ErrorAction SilentlyContinue
$ClaveBdPedida = $false
try {
    if ($env:DB_MOTOR -ne 'postgres' -or $env:DB_NOMBRE -ne 'p8_produccion') {
        throw "Este script solo corre con DB_MOTOR=postgres y DB_NOMBRE=p8_produccion (ahora: '$($env:DB_MOTOR)' / '$($env:DB_NOMBRE)'). No se usa SQLite."
    }
    if ("$env:CORREO_ACTIVO".Trim() -ne '1') {
        throw 'CORREO_ACTIVO no es 1 en .env.produccion: el correo iria a archivo, no a Gmail.'
    }
    if (-not $env:EMAIL_HOST_USER) { throw 'Falta EMAIL_HOST_USER (la cuenta de Gmail) en .env.produccion.' }

    Write-Host "== Prueba de correo (produccion) desde $($env:EMAIL_HOST_USER)"
    if (-not $env:DB_CLAVE) {
        $env:DB_CLAVE = Leer-Clave "Clave de $($env:DB_USUARIO) (base $($env:DB_NOMBRE))"
        $ClaveBdPedida = $true
        if (-not $env:DB_CLAVE) { throw 'La clave de la base esta vacia.' }
    }
    # Gmail la muestra en grupos de 4 con espacios: se quitan.
    $env:CORREO_CLAVE_APP = (Leer-Clave "Contrasena de aplicacion de Gmail ($($env:EMAIL_HOST_USER))") -replace '\s', ''
    if (-not $env:CORREO_CLAVE_APP) { throw 'La contrasena de aplicacion esta vacia.' }

    & $Python manage.py probar_correo $Destino
    if ($LASTEXITCODE -ne 0) { throw 'El correo de prueba no salio (motivo arriba).' }
    Write-Host 'Revise la bandeja de entrada (y la carpeta de spam) del destino.' -ForegroundColor Green
}
finally {
    Remove-Item Env:CORREO_CLAVE_APP -ErrorAction SilentlyContinue
    if ($ClaveBdPedida) { Remove-Item Env:DB_CLAVE -ErrorAction SilentlyContinue }
}

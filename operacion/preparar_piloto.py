# =============================================================================
# GUÍA DE MANTENIMIENTO — operacion/preparar_piloto.py  (N42)
# -----------------------------------------------------------------------------
# Ayudante de operacion/start_piloto.ps1. Trabaja con sqlite3 directo (sin
# Django ni señales) y SOLO sobre un archivo llamado db.piloto.sqlite3: con
# cualquier otro nombre se niega (nunca toca db.sqlite3 ni db.mejoras.sqlite3).
#
#   python operacion/preparar_piloto.py contar <base>       # qué se limpiaría (solo lectura)
#   python operacion/preparar_piloto.py limpiar <db.piloto>  # limpia la copia
#   python operacion/preparar_piloto.py migraciones <base>  # las migraciones exigidas
#   python operacion/preparar_piloto.py copiar <origen> <db.piloto>  # copia consistente
#
# Se limpia (datos de pruebas y de probar_caminos): TABLAS_A_LIMPIAR, en ese
# orden (hijas antes que padres). Se conserva: catálogo, APU (su vínculo a la
# solicitud de prueba queda en NULL, como hace on_delete=SET_NULL), usuarios,
# grupos y permisos, configuración, galería y artículos, el contador de
# cotizaciones y ConsumoNubeDia (el uso real del día en el proveedor: borrarlo
# haría creer que hay cupo que ya se gastó).
# Tabla nueva con datos de conversaciones o solicitudes: agrégala aquí.
# Pruebas: tests/diagnostico/test_preparar_piloto.py
# =============================================================================
import os
import sqlite3
import sys

NOMBRE_PILOTO = "db.piloto.sqlite3"

# (tabla, qué es) — en orden de borrado.
TABLAS_A_LIMPIAR = [
    ("chatbot_eventoalerta", "eventos de alertas"),
    ("chatbot_alertaconversacion", "alertas de conversación"),
    ("chatbot_sugerenciasemanal", "sugerencias semanales"),
    ("requests_mgmt_eventosolicitud", "eventos de solicitudes"),
    ("requests_mgmt_cambiosolicitud", "cambios pedidos por el cliente"),
    ("agenda_appointment", "citas"),
    ("quotations_quotation", "cotizaciones"),
    ("portal_projectinquiry", "solicitudes"),
    ("chatbot_chatmessage", "mensajes"),
    ("chatbot_chatsession", "conversaciones"),
    ("auditoria_registroacceso", "registro de accesos (auditoría)"),
    ("django_session", "sesiones abiertas"),
]
# Vínculos de tablas que se CONSERVAN hacia tablas que se limpian.
DESVINCULAR = [("apu_apu", "proyecto_inquiry_id")]

# N42: las migraciones que el piloto necesita (app, migración).
MIGRACIONES_EXIGIDAS = [("portal", "0018_projectinquiry_con_cambios_cliente"),
                        ("requests_mgmt", "0005_alter_eventosolicitud_tipo_cambiosolicitud")] + [
    ("chatbot", n) for n in ("0008", "0009", "0010", "0011", "0012", "0013", "0014")]


def _existentes(conexion: sqlite3.Connection) -> set:
    return {r[0] for r in conexion.execute("select name from sqlite_master where type='table'")}


def _es_piloto(ruta: str) -> None:
    if os.path.basename(ruta).lower() != NOMBRE_PILOTO:
        raise ValueError(f"Solo se escribe en {NOMBRE_PILOTO}, no en {os.path.basename(ruta)}.")


def copiar(origen: str, destino: str) -> None:
    """Copia consistente (API de respaldo de sqlite, aunque el origen esté
    abierto). El origen se abre en solo lectura."""
    _es_piloto(destino)
    fuente = sqlite3.connect(f"file:{origen}?mode=ro", uri=True)
    copia = sqlite3.connect(destino)
    try:
        fuente.backup(copia)
    finally:
        copia.close()
        fuente.close()


def contar(ruta: str) -> list:
    """[(tabla, qué es, registros)] de lo que se limpiaría. Solo lectura."""
    conexion = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    try:
        existentes = _existentes(conexion)
        return [(t, d, conexion.execute(f'select count(*) from "{t}"').fetchone()[0])
                for t, d in TABLAS_A_LIMPIAR if t in existentes]
    finally:
        conexion.close()


def limpiar(ruta: str) -> list:
    """Limpia la copia del piloto. [(tabla, qué es, registros borrados)]."""
    _es_piloto(ruta)
    conexion = sqlite3.connect(ruta)
    try:
        existentes = _existentes(conexion)
        salida = []
        with conexion:
            for tabla, columna in DESVINCULAR:
                if tabla in existentes:
                    conexion.execute(f'update "{tabla}" set "{columna}" = null')
            for tabla, descripcion in TABLAS_A_LIMPIAR:
                if tabla in existentes:
                    salida.append((tabla, descripcion, conexion.execute(f'delete from "{tabla}"').rowcount))
        conexion.execute("vacuum")
        return salida
    finally:
        conexion.close()


def migraciones_faltantes(ruta: str) -> list:
    """Las de MIGRACIONES_EXIGIDAS que no están aplicadas («app nombre»)."""
    conexion = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    try:
        if "django_migrations" not in _existentes(conexion):
            return [f"{a} {n}" for a, n in MIGRACIONES_EXIGIDAS]
        aplicadas = conexion.execute("select app, name from django_migrations").fetchall()
    finally:
        conexion.close()
    return [f"{app} {nombre}" for app, nombre in MIGRACIONES_EXIGIDAS
            if not any(a == app and n.startswith(nombre) for a, n in aplicadas)]


def main(argv: list) -> int:
    if len(argv) == 4 and argv[1] == "copiar":
        copiar(argv[2], argv[3])
        print(f"Copia creada: {argv[3]}")
        return 0
    if len(argv) != 3 or argv[1] not in ("contar", "limpiar", "migraciones"):
        print("uso: preparar_piloto.py contar|limpiar|migraciones <base> | copiar <origen> <db.piloto>")
        return 2
    orden, ruta = argv[1], argv[2]
    if not os.path.exists(ruta):
        print(f"No existe {ruta}")
        return 2
    if orden == "migraciones":
        faltan = migraciones_faltantes(ruta)
        print("OK: migraciones exigidas aplicadas" if not faltan else "FALTAN: " + ", ".join(faltan))
        return 1 if faltan else 0
    filas = contar(ruta) if orden == "contar" else limpiar(ruta)
    verbo = "se limpiarían" if orden == "contar" else "borrados"
    for tabla, descripcion, n in filas:
        print(f"  {tabla:<34} {n:>6} {verbo}  ({descripcion})")
    print(f"  {'TOTAL':<34} {sum(n for *_, n in filas):>6}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

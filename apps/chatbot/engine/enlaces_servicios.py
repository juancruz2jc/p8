# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/enlaces_servicios.py  (N49)
# -----------------------------------------------------------------------------
# Respuestas cortas de servicios y enlaces a su sección del sitio.
# - SECCIONES: entrada «srv_…» de la base de conocimiento -> (nombre de URL
#   del portal, ancla). Anclas que existen (templates/portal/):
#     servicios/remodelacion/: #pisos, #paredes, #pintura, #cielos-rasos
#     servicios/construccion/: #terreno, #cimentacion, #estructura,
#                              #instalaciones
#   Un servicio sin sección propia va a la página de su categoría
#   (remodelación o construcción); sin categoría, a /servicios/. Si se agrega
#   un ancla al portal, ponerla aquí.
# - boton(id): {"label": "Ver el servicio", "value": href, "href": href};
#   chat.js lo pinta como enlace en la misma pestaña (como «Ver nuestros
#   proyectos», N46): la conversación se conserva.
# - servicio_en_texto(respuesta): la entrada cuyo texto aprobado está en la
#   respuesta (lo usa conductor.despues para poner el botón).
# - detalle_corto(entrada): «qué incluye» en 3 puntos cortos como máximo,
#   con una entrada corta (nunca el bloque completo del 06/07).
# - MAX_CARACTERES: tope de una respuesta de reglas sobre un servicio, sin
#   contar los precios (tests/guiones/test_n49.py).
# =============================================================================
"""N49: respuestas cortas de servicios y su enlace a la página."""

import re
from contextvars import ContextVar
from typing import Optional

ETIQUETA = "Ver el servicio"
MAX_CARACTERES = 350
MAX_PUNTOS = 3
MAX_PUNTO = 60  # caracteres por punto
REMODELACION, CONSTRUCCION, SERVICIOS = "services_remodeling", "services_construction", "services"
_RUTAS = {REMODELACION: "/servicios/remodelacion/", CONSTRUCCION: "/servicios/construccion/",
          SERVICIOS: "/servicios/"}
SECCIONES = {
    # Remodelación
    "srv_pisos_ceramica": (REMODELACION, "pisos"), "srv_enchape_paredes": (REMODELACION, "pisos"),
    "srv_pisos_especiales": (REMODELACION, "pisos"),
    "srv_demolicion": (REMODELACION, "paredes"), "srv_repello_estuco": (REMODELACION, "paredes"),
    "srv_panete_yeso": (REMODELACION, "paredes"),
    "srv_pintura_interior": (REMODELACION, "pintura"),
    "srv_cielos_rasos": (REMODELACION, "cielos-rasos"),
    "srv_pintura_exterior": (REMODELACION, ""), "srv_fachadas": (REMODELACION, ""),
    "srv_plomeria": (REMODELACION, ""), "srv_aparatos_sanitarios": (REMODELACION, ""),
    "srv_bano": (REMODELACION, ""), "srv_cocina": (REMODELACION, ""), "srv_mesones": (REMODELACION, ""),
    "srv_puertas": (REMODELACION, ""), "srv_ventanas": (REMODELACION, ""), "srv_closets": (REMODELACION, ""),
    "srv_rampas": (REMODELACION, ""), "srv_canales_bajantes": (REMODELACION, ""),
    "srv_goteras_impermeabilizacion": (REMODELACION, ""), "srv_cubierta_teja": (REMODELACION, ""),
    "srv_electricas_remodelacion": (REMODELACION, ""), "srv_rejas_portones": (REMODELACION, ""),
    "srv_garajes": (REMODELACION, ""), "srv_terrazas": (REMODELACION, ""),
    # Construcción
    "srv_terreno": (CONSTRUCCION, "terreno"), "srv_cimentacion": (CONSTRUCCION, "cimentacion"),
    "srv_estructura_muros": (CONSTRUCCION, "estructura"), "srv_construccion_liviana": (CONSTRUCCION, "estructura"),
    "srv_drywall_superboard": (CONSTRUCCION, "estructura"),
    "srv_redes_hidrosanitarias_obra": (CONSTRUCCION, "instalaciones"),
    "srv_entrepisos": (CONSTRUCCION, ""), "srv_estructura_cubierta": (CONSTRUCCION, ""),
    "srv_electricas_obra": (CONSTRUCCION, ""), "srv_contrapisos": (CONSTRUCCION, ""),
    "srv_muros_contencion": (CONSTRUCCION, ""), "srv_cerramiento": (CONSTRUCCION, ""),
    "srv_obra_gris": (CONSTRUCCION, ""),
}


def href(ident: str) -> str:
    """La ruta de la sección del servicio (o de su categoría, o /servicios/)."""
    nombre, ancla = SECCIONES.get(ident, (SERVICIOS, ""))
    try:
        from django.urls import reverse
        ruta = reverse(nombre)
    except Exception:  # noqa: BLE001 — sin URLconf (pruebas aisladas)
        ruta = _RUTAS[nombre]
    return f"{ruta}#{ancla}" if ancla else ruta


def destino_de(ident: str) -> str:
    """El servicio (srv_…) o el id del catálogo/detector -> la clave de
    SECCIONES o una categoría: «construccion_nueva:4» -> construcción;
    «familia:pisos», «pisos_paredes_pintura:14» -> remodelación."""
    if ident in SECCIONES:
        return ident
    if str(ident).startswith("construccion_nueva"):
        return "_construccion"
    return "_remodelacion" if ident else ""


SECCIONES.update({"_construccion": (CONSTRUCCION, ""), "_remodelacion": (REMODELACION, "")})

# El servicio que explicó respuesta_servicios en este turno y el texto que
# escribió (lo lee conductor.despues: botón solo si el texto quedó).
_marcado: ContextVar = ContextVar("enlaces_servicios_marcado", default=None)


def marcar(ident: str, texto: str) -> None:
    if ident and texto and _marcado.get() is None:
        _marcado.set((destino_de(ident), texto[:60]))


def tomar_marcado() -> Optional[tuple]:
    marcado = _marcado.get()
    _marcado.set(None)
    return marcado


def boton(ident: str) -> dict:
    destino = href(ident)
    return {"label": ETIQUETA, "value": destino, "href": destino}


def _intro(texto: str) -> str:
    """La primera parte del texto aprobado, sin la lista ni la visita técnica:
    «Sí hacemos closets y muebles a medida en madera o melamínico»."""
    corte = re.split(r"[:;]", texto, maxsplit=1)[0].strip().rstrip(".")
    return corte + "."


def _punto(texto: str) -> str:
    texto = re.sub(r"\s*\([^)]*\)", "", texto).strip().rstrip(".")
    texto = re.sub(r"^(?:según [^:]*:|incluye)\s*", "", texto, flags=re.IGNORECASE).strip()
    if len(texto) > MAX_PUNTO:
        for sep in (", ", " con ", " según ", " para ", " y "):
            if sep in texto[:MAX_PUNTO]:
                texto = texto[:texto.rfind(sep, 0, MAX_PUNTO)]
                break
        else:
            texto = texto[:MAX_PUNTO].rsplit(" ", 1)[0]
    return texto[:1].lower() + texto[1:]


def puntos(incluye: str, n: int = MAX_PUNTOS) -> list:
    """Hasta n puntos cortos del «qué incluye» (sin repetir)."""
    salida = []
    for parte in re.split(r";\s*|\.\s+|:\s+", incluye or ""):
        p = _punto(parte)
        if len(p) >= 5 and p not in salida:
            salida.append(p)
        if len(salida) == n:
            break
    return salida


def detalle_corto(entrada: dict, texto_base: str) -> str:
    """«Sí hacemos X. Incluye, en resumen: a; b; c. El alcance exacto se
    define en la visita técnica.» (sin «que_incluye», el texto base)."""
    lista = puntos(str(entrada.get("que_incluye") or ""))
    if not lista:
        return texto_base
    return (f"{_intro(texto_base)} Incluye, en resumen: {'; '.join(lista)}. "
            f"El alcance exacto se define en la visita técnica.")


def servicio_en_texto(respuesta: str) -> Optional[str]:
    """La entrada «srv_…» cuyo texto aprobado (o su entrada corta) está en la
    respuesta; la primera que aparece. None si ninguna."""
    from . import conocimiento
    if not respuesta:
        return None
    hallados = []
    for entrada in conocimiento.entradas():
        ident = str(entrada.get("id") or "")
        if not ident.startswith("srv_") or entrada.get("estado") != conocimiento.APROBADO:
            continue
        base = conocimiento.texto_aprobado(entrada)
        if len(base) < 70:
            continue  # «Sí lo hacemos; …»: genérico, no identifica el servicio
        for marca in (base[:60], _intro(base)[:60]):
            pos = respuesta.find(marca)
            if pos >= 0:
                hallados.append((pos, ident))
                break
    return min(hallados)[1] if hallados else None


def sin_precios(texto: str) -> str:
    """El texto sin las cifras de precio (para el tope de largo)."""
    return re.sub(r"\$\s?[\d.]+(?:\s*(?:–|-|a|y)\s*\$?\s?[\d.]+)?", "", texto or "")

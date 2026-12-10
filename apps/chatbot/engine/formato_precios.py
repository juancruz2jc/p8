# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/formato_precios.py  (N51-A)
# -----------------------------------------------------------------------------
# El ÚNICO formato de las respuestas con precios (exploración, toma de datos,
# resumen, tras enviar, abandono, respaldo): conductor._texto_precio y
# precio_servicio.texto lo llaman; nadie más arma bloques de precio.
#
#   Pintura exterior · 49 m²
#   • Con materiales: $686.000 – $1.078.000
#   • Solo mano de obra: $392.000
#   • Si hay que reparar y estucar: $1.960.000 – $3.430.000
#
#   Valor final en la visita técnica gratuita.
#   ¿Seguimos con la cotización?
#
# - Variantes (2 a 4): una viñeta por variante con su rango con materiales y
#   la última «Solo mano de obra: …» del servicio. Más de 4: «Con materiales»
#   de punta a punta.
# - Sin medida: «Pintura interior · por m²» (por unidad, por paquete…).
# - Solo mano de obra (modalidad elegida o el cliente pone los materiales, o
#   el servicio se cobra así): solo esa viñeta.
# - Lo pedido: «solo la pintura», «solo pintarla» -> solo ese servicio;
#   «sin estuco» o «solo pintar» quitan la viñeta de reparar y estucar; las
#   variantes de enchape solo si el cliente dijo «enchape». Nunca el mismo
#   servicio dos veces (por clave y por título).
# - Versión corta (pide_corto: «el total», «dame solo el precio final»,
#   «mucho texto», «en un listado más bonito»… o 3 servicios o más): una
#   línea por servicio con su rango y «Total aproximado: $X – $Y»; «Sin medida
#   aún: …» y «Sin precio de referencia: …» aparte.
#
# Saltos de línea: muchas funciones colapsan los espacios (re.sub(r"\s+")),
# así que el texto lleva SALTO (un carácter de uso privado que no es espacio)
# y guarda_final.asegurar lo convierte en «\n» con a_lineas(). En el widget,
# marked (breaks: true) muestra cada «\n» como salto y «\n\n» como párrafo.
# El mensaje del turno (para «solo la pintura» o «el total») lo fija la
# vista del chat con fijar_mensaje().
# Interruptor: PRECIOS_EN_VINETAS=1 en el entorno (ver activo()). Apagado por
# defecto: falta pasar ~76 pruebas de texto exacto a «por contenido» (read2 5.75).
# Probar: python manage.py test tests.guiones.test_n51a --parallel 1
# =============================================================================
import contextvars
import os
import re
from typing import Optional

SALTO = ""
CIERRE = "Valor final en la visita técnica gratuita."
MAX_VARIANTES = 4
MIN_SERVICIOS_CORTO = 3
LARGO_MAXIMO = 450  # prueba de largo (sin contar la versión corta de 3 o más)

_mensaje: contextvars.ContextVar = contextvars.ContextVar("formato_precios_mensaje", default="")

PIDE_CORTO = re.compile(
    r"\b(?:solo el (?:precio|valor) (?:final|total)|(?:precio|valor) (?:final|total)|el total|en total|"
    r"cuanto (?:es|seria|saldria|sale|me sale|me saldria|me salia|vale|costaria) (?:todo|en total|el total)|"
    r"cuanto (?:es|seria) todo|todo (?:en total|junto)|mucho texto|muy largo|demasiado (?:largo|texto)|"
    r"mas corto|mas resumido|resumen|resumido|en un listado|mas bonito|en lista)\b")
_QUEJA_DE_LARGO = re.compile(r"\b(?:mucho texto|muy largo|demasiado (?:largo|texto)|mas corto|mas resumido|"
                             r"resumen|resumido|en un listado|mas bonito|en lista)\b")
_SOLO = re.compile(r"\bsolo\s+(?:(?:el|la|los|las|de|del|lo de|en)\s+)*([a-zñ]{4,}(?:\s+[a-zñ]{4,})?)")
_SIN_REPARAR = re.compile(r"\bsin (?:estuco|estucar|reparar|resanar|reparacion)\b|\bsolo (?:pint\w*|la pintura)\b")
_ARTICULO = re.compile(r"^(?:el|la|los|las|un|una)\s+", re.I)


def activo() -> bool:
    """Interruptor PRECIOS_EN_VINETAS (variable de entorno; apagado por
    defecto hasta pasar a «por contenido» las pruebas que comparan el texto
    viejo de precios). Apagado, texto() devuelve "" y todo sale como antes."""
    return os.getenv("PRECIOS_EN_VINETAS", "0").strip().lower() in ("1", "si", "true", "on")


def fijar_mensaje(texto: str) -> None:
    """El mensaje del cliente en este turno (lo llama la vista del chat)."""
    _mensaje.set(texto or "")


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()


def pide_corto(texto: Optional[str] = None) -> bool:
    return bool(PIDE_CORTO.search(_norm(_mensaje.get() if texto is None else texto)))


def _pesos(valor) -> str:
    from .rules import regex_validators as rv
    return rv.formatear_cop(int(valor))


def rango(minimo, maximo) -> str:
    """«$686.000 – $1.078.000» o «$392.000» si es un solo valor."""
    if minimo is None:
        return ""
    if maximo is None or int(minimo) == int(maximo):
        return _pesos(minimo)
    return f"{_pesos(minimo)} – {_pesos(maximo)}"


def _titulo(nombre: str) -> str:
    nombre = _ARTICULO.sub("", (nombre or "").strip())
    return nombre[:1].upper() + nombre[1:]


def _por(valor, cantidad):
    from . import estimado_referencial as er
    if valor is None:
        return None
    return er.redondear_millar(valor * cantidad) if cantidad else valor


class _Fila:
    """Lo que el formato necesita de un servicio de la ficha."""

    def __init__(self, servicio_: dict):
        from . import estimado_referencial as er
        self.servicio = servicio_
        self.clave = servicio_.get("clave")
        self.calculo = er._calcular_ficha(servicio_)
        self.cantidad, self.medida = er._cuanto(servicio_, self.calculo)
        self.nombre = _titulo(er._nombre_ficha(servicio_) or (self.calculo or {}).get("nombre") or "")
        self.dicho = _norm(f"{(servicio_.get('tipo') or {}).get('evidencia') or ''} {_mensaje.get()}")

    @property
    def con_precio(self) -> bool:
        return self.calculo is not None

    @property
    def con_materiales(self) -> bool:
        from . import estimado_referencial as er
        return bool(self.calculo) and self.calculo["tipo"] == er.CON_MATERIALES

    def unidad(self) -> str:
        return (self.calculo or {}).get("unidad_texto") or "m²"

    def titulo(self) -> str:
        if self.cantidad:
            return f"{self.nombre} · {self.medida}"
        return f"{self.nombre} · por {self.unidad()}"

    def total(self) -> tuple:
        """(mín, máx) del servicio: con materiales, o la mano de obra si se cobra así."""
        c = self.calculo
        if self.con_materiales:
            return _por(c["min"], self.cantidad), _por(c["max"], self.cantidad)
        return _por(c["mo_min"], self.cantidad), _por(c["mo_max"], self.cantidad)

    def _fachada(self) -> tuple:
        """N51-A2: la fachada con variantes (remodelación, pintura exterior,
        enchape): (pintura exterior, remodelación) si están las dos; si no, (None, None)."""
        detalle = [d for d in (self.calculo or {}).get("detalle") or [] if d.get("cm_min") is not None]
        pintura = next((d for d in detalle if "pintura" in _norm(d["etiqueta"])), None)
        remodelacion = next((d for d in detalle if "remodelacion" in _norm(d["etiqueta"])), None)
        if pintura and remodelacion and "fachada" in _norm(f"{self.nombre} {self.clave or ''} {remodelacion['etiqueta']}"):
            return pintura, remodelacion
        return None, None

    def nota(self) -> str:
        """La nota del 04 (tamaño estándar del paquete), si la hay."""
        from . import estimado_referencial as er
        notas = er.configuracion()["notas"]
        return " ".join(notas[c] for c in (self.calculo or {}).get("claves") or [] if notas.get(c))

    def _variantes(self) -> list:
        c = self.calculo
        detalle = [d for d in c.get("detalle") or [] if d.get("cm_min") is not None]
        if "enchap" not in self.dicho:
            sin_enchape = [d for d in detalle if "enchap" not in _norm(d["etiqueta"])]
            detalle = sin_enchape or detalle
        return detalle if c.get("variantes") and 2 <= len(detalle) <= MAX_VARIANTES else []

    def vinetas(self) -> list:
        c = self.calculo
        mo = rango(_por(c["mo_min"], self.cantidad), _por(c["mo_max"], self.cantidad))
        if not self.con_materiales:
            nota = ""
            if c.get("instalacion"):
                nota = " (el aparato va aparte)"
            elif c.get("material_aparte"):
                nota = " (el material va aparte)"
            return [f"• Solo mano de obra: {mo}{nota}"]
        pintura, remodelacion = self._fachada()
        if pintura and "enchap" not in self.dicho:
            # Fachada: la pintura exterior es lo principal; reparar y estucar, opcional.
            salida = [f"• Con materiales: {rango(_por(pintura['cm_min'], self.cantidad), _por(pintura['cm_max'], self.cantidad))}",
                      f"• Solo mano de obra: {mo}"]
            if not _SIN_REPARAR.search(_norm(_mensaje.get())):
                salida.append(f"• Si hay que reparar y estucar: {rango(_por(remodelacion['cm_min'], self.cantidad), _por(remodelacion['cm_max'], self.cantidad))}")
            return salida
        salida = [f"• {_titulo(d['etiqueta'])}: {rango(_por(d['cm_min'], self.cantidad), _por(d['cm_max'], self.cantidad))}"
                  for d in self._variantes()]
        if not salida:
            salida = [f"• Con materiales: {rango(*self.total())}"]
        salida.append(f"• Solo mano de obra: {mo}")
        alt = c.get("alternativa")
        if alt and not _SIN_REPARAR.search(_norm(_mensaje.get())):
            salida.append(f"• Si hay que reparar y estucar: {rango(_por(alt['cm_min'], self.cantidad), _por(alt['cm_max'], self.cantidad))}")
        return salida


def _lista_y(nombres: list) -> str:
    nombres = [n for n in nombres if n]
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _filas(servicios: list) -> list:
    filas, claves, titulos = [], set(), set()
    for s in servicios:
        if not s:
            continue
        fila = _Fila(s)
        llave = fila.nombre.lower()
        if (fila.clave and fila.clave in claves) or llave in titulos:
            continue  # nunca el mismo servicio dos veces
        claves.add(fila.clave)
        titulos.add(llave)
        filas.append(fila)
    return _solo_lo_pedido(filas)


def _solo_lo_pedido(filas: list) -> list:
    """«solo la pintura», «solo pintarla»: solo los servicios nombrados."""
    from . import precio_servicio as ps
    m = _SOLO.search(_norm(_mensaje.get()))
    if not m or len(filas) < 2:
        return filas
    elegidas = [f for f in filas if ps.mismo_trabajo(m.group(1), f"{f.nombre} {f.clave or ''}")]
    return elegidas or filas


def texto(servicios: list, *, corto: Optional[bool] = None, cierre: bool = True) -> str:
    """El texto de precios de estos servicios ("" si ninguno tiene precio o
    el interruptor está apagado)."""
    if not activo():
        return ""
    filas = _filas(servicios)
    if not any(f.con_precio for f in filas):
        return ""
    if any(f.con_precio and (f.calculo.get("sin_total") or "mo_min" not in f.calculo) for f in filas):
        return ""  # construcción por etapas: su texto propio (sin totales de obra)
    if corto is None:
        # N51-A2: «el total» / «cuánto sale todo» con UN servicio: su bloque
        # (con la mano de obra); las quejas de largo siempre van cortas.
        corto = (pide_corto() and (len(filas) >= 2 or _QUEJA_DE_LARGO.search(_norm(_mensaje.get())))) \
            or len(filas) >= MIN_SERVICIOS_CORTO
    if corto and any(f.con_precio and f.cantidad for f in filas):
        lineas = _corto(filas)
    else:
        lineas = _largo(filas)
    if cierre:
        lineas += ["", CIERRE]
    # N51-A2: un espacio antes de cada SALTO: las funciones que cortan oraciones
    # por «. » (quitar_pregunta_final, sin_preguntas) ven cada línea aparte y no
    # borran el bloque entero creyéndolo una sola oración con «?».
    sep = " " + SALTO
    return sep + sep.join(lineas) + sep


def _largo(filas: list) -> list:
    lineas = []
    for f in filas:
        if not f.con_precio:
            continue
        if lineas:
            lineas.append("")
        lineas += [f.titulo()] + f.vinetas()
        if f.nota():
            lineas.append(f.nota())  # N51-A2: «El paquete es para una cocina estándar de 8 a 12 m².»
    sin_precio = [f.nombre.lower() for f in filas if not f.con_precio]
    if sin_precio:
        lineas += ["", f"Sin precio de referencia: {_lista_y(sin_precio)}."]
    return lineas


def _corto(filas: list) -> list:
    lineas, suma_min, suma_max = [], 0, 0
    for f in filas:
        if not (f.con_precio and f.cantidad):
            continue
        minimo, maximo = f.total()
        suma_min += minimo or 0
        suma_max += maximo or minimo or 0
        extra = "" if f.con_materiales else " (solo mano de obra)"
        lineas.append(f"• {f.nombre} ({f.medida}): {rango(minimo, maximo)}{extra}")
    lineas.append(f"Total aproximado: {rango(suma_min, suma_max)}")
    sin_medida = [f.nombre.lower() for f in filas if f.con_precio and not f.cantidad]
    sin_precio = [f.nombre.lower() for f in filas if not f.con_precio]
    if sin_medida:
        lineas.append(f"Sin medida aún: {_lista_y(sin_medida)}")
    if sin_precio:
        lineas.append(f"Sin precio de referencia: {_lista_y(sin_precio)}")
    return lineas


# ---------------------------------------------------------------------------
# Entrega (guarda_final)
# ---------------------------------------------------------------------------
_CIERRES_VIEJOS = re.compile(r"\s*(?:El valor final (?:se confirma|lo confirmamos) en la visita técnica, que es "
                             r"gratuita\.|Valor final en la visita técnica gratuita\.)")
# La pregunta final, con la frase corta que la acompaña («¿Más o menos cuánto mide? Si no lo sabes, …»).
_PREGUNTA_FINAL = re.compile(r"\s*(¿[^¿\ue000]*\?(?:\s+[^¿?\ue000]{0,80}\.)?)\s*$")


def a_lineas(texto: str) -> str:
    """El texto con SALTO convertido en «\n»: un solo cierre, la pregunta final
    en su línea y sin líneas vacías de más."""
    if SALTO not in (texto or ""):
        return texto
    cierres = len(_CIERRES_VIEJOS.findall(texto))
    if cierres:
        texto = _CIERRES_VIEJOS.sub(" ", texto)
        texto = re.sub(r"[ \t]*" + SALTO + r"[ \t]*" + SALTO + r"\s*$", "", texto.rstrip())
        pregunta = _PREGUNTA_FINAL.search(texto)
        cuerpo = texto[:pregunta.start()] if pregunta else texto
        texto = cuerpo.rstrip() + SALTO + SALTO + CIERRE + (SALTO + pregunta.group(1) if pregunta else "")
    else:
        pregunta = _PREGUNTA_FINAL.search(texto)
        if pregunta and SALTO not in texto[pregunta.start():]:
            texto = texto[:pregunta.start()].rstrip() + SALTO + pregunta.group(1)
    texto = re.sub(r"[ \t]*" + SALTO + r"[ \t]*", SALTO, texto)
    texto = re.sub(SALTO + "{3,}", SALTO * 2, texto).strip(SALTO + " ")
    return texto.replace(SALTO, "\n")

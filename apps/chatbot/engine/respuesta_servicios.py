# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/respuesta_servicios.py
# -----------------------------------------------------------------------------
# N36 (Parte 6): una PREGUNTA sobre servicios («¿lo hacen?», «¿qué incluye?»,
# «¿qué tipos de enchape tienen?», «¿cómo funciona eso?») nunca es relleno:
# la responden las reglas con la base de conocimiento, servicio por servicio.
# - pregunta_de_servicios(texto, estado): los servicios por los que pregunta
#   (lista de Mencion) o [] si no es una pregunta de servicios. No toma el
#   precio («¿cuánto?» lo responden las reglas de precio), ni las preguntas
#   de concepto («¿qué es…?», «¿por qué…?», «¿cuál es mejor?»: el modelo con
#   DATOS_EMPRESA y el validador de anclaje), ni mensajes sin servicio.
# - Servicios mencionados: los que detecta servicios_reglas (sin exigir
#   pedido), los de la ficha cuyo nombre aparece en el mensaje («¿qué tipos de
#   enchape…?» con el enchape ya anotado) y las entradas de servicio de la base
#   cuya palabra clave está en el mensaje («rejas»).
# - texto_respuesta(menciones, texto): la respuesta corta APROBADA de cada
#   servicio (con «Qué incluye» si pregunta tipos, alcance o cómo funciona);
#   sin entrada en la base, SIN_ENTRADA (no inventa tipos, marcas ni plazos).
#   Con varios servicios, cada uno con su nombre delante.
# - La pregunta siguiente la ponen quien llama (conductor): la del dato que
#   falta, «¿Seguimos…?», la del paso de datos o el cierre tras el envío.
# - Para que un servicio tenga respuesta propia, se agrega su entrada en
#   data/conocimiento_p8.json (docs/base_conocimiento.md) o su id en
#   ENTRADA_DEL_DETECTOR.
# N37: servicios_mencionados (sin exigir pregunta) lo usan también el precio
# por servicio y el alta de libres; es_y_el («¿y las rejas?»);
# _palabra_del_cliente ignora la puntuación. N39: y conserva la tilde
# («portón»: la del cliente o, si no la puso, la de la palabra clave).
# =============================================================================
import re
from dataclasses import dataclass
from typing import Optional

from . import conocimiento as kb

# Preguntas sobre un servicio (sin el precio).
_PREGUNTA_SERVICIO = re.compile(
    r"\b(?:(?:lo|la|los|las|eso|esto) (?:hacen|trabajan|manejan|instalan|ponen)|hacen|trabajan|manejan|"
    r"instalan|ofrecen|que incluye\w*|incluye|que (?:tipos?|clases?|opciones|materiales|modelos)|"
    r"cuales (?:tipos?|clases?|opciones|materiales|modelos)|como (?:funciona|es el proceso|lo hacen|trabajan)|"
    r"en que consiste)\b")
_PIDE_TIPOS = re.compile(r"\b(?:tipos?|clases?|opciones|materiales|modelos|como funciona|en que consiste|"
                         r"que incluye\w*|incluye|como es el proceso|como lo hacen|como trabajan)\b")
_CONCEPTO = re.compile(r"\b(?:que es|que son|por que|porque|cual es mejor|cual es la diferencia|diferencia entre)\b")

# Ids del detector de servicios_reglas con su entrada de la base (la de mejor
# puntaje no siempre es la correcta: «enchape» empata piso y pared).
ENTRADA_DEL_DETECTOR = {
    "pintura": "srv_pintura_interior",
    "pintura_interior": "srv_pintura_interior",
    "pintura_exterior": "srv_pintura_exterior",
    "familia:mesones": "srv_mesones",
}
SIN_ENTRADA = "Sí, hacemos {nombre}; el tipo de material, el alcance y el valor se definen en la visita técnica."
SIN_ENTRADA_TIPOS = ("Hacemos {nombre}; los tipos y el material los eliges con el equipo en la visita técnica, "
                     "según el espacio y tu presupuesto.")


# N37: «¿y las rejas?», «y el mesón?»: la pregunta corta por otro servicio.
_Y_EL = re.compile(r"^\W*y (?:que (?:hay )?(?:de|del|con) |(?:de|con) )?(?:el|la|los|las|del|de la|de los|de las|"
                   r"un|una|unos|unas)?\s*\w+(?: \w+){0,2}\W*$")


@dataclass
class Mencion:
    nombre: str                 # «el enchape de cerámica», «rejas y portones»
    entrada: Optional[dict]     # entrada aprobada de la base, o None
    clave_ficha: Optional[str]  # clave del servicio en la ficha, si ya está
    del_detector: bool          # lo detectó servicios_reglas (se puede agregar a la ficha)
    det: Optional[dict] = None  # N37: lo que devolvió el detector (para el precio)
    palabra: str = ""           # N37: la palabra del cliente («rejas»), para nombrarlo así


def es_y_el(texto: str) -> bool:
    """N37: «¿y las rejas?»: una pregunta corta que solo nombra algo."""
    from .rules import regex_validators as rv
    return bool(_Y_EL.match(rv.normalizar(texto or ""))) and "?" in (texto or "")


def es_pregunta_de_servicio(texto: str) -> bool:
    from . import conductor_datos as cd
    from .rules import regex_validators as rv
    norm = rv.normalizar(texto or "")
    return bool(norm) and cd.es_pregunta(texto) and (bool(_PREGUNTA_SERVICIO.search(norm)) or es_y_el(texto)) \
        and not _CONCEPTO.search(norm)


def _entrada(ident: str) -> Optional[dict]:
    return next((e for e in kb.entradas() if e.get("id") == ident and e.get("estado") == kb.APROBADO), None)


def _entradas_en_texto(texto: str) -> list:
    """Entradas de servicio aprobadas con alguna PALABRA CLAVE en el mensaje
    (no basta un sinónimo), de mayor a menor puntaje."""
    palabras = kb._palabras(texto)
    salida = []
    for e in kb.entradas():
        if e.get("tema") != kb.TEMA_SERVICIO or e.get("estado") != kb.APROBADO or kb.excluida(e, palabras):
            continue
        pesos = [p for p in (kb._frase_en(f, palabras) for f in e.get("palabras_clave") or []) if p]
        if pesos:
            salida.append((max(pesos), e))
    salida.sort(key=lambda x: -x[0])
    return [e for _, e in salida]


def _nombre_ficha(servicio_: dict) -> str:
    return str((servicio_.get("tipo") or {}).get("valor") or "")  # sin la medida


def pregunta_de_servicios(texto: str, estado: Optional[dict] = None) -> list:
    """Los servicios por los que pregunta el mensaje, o [] (ver la guía)."""
    from . import conductor
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    if not es_pregunta_de_servicio(texto) or conductor.pide_precio(rv.normalizar(texto)):
        return []
    return servicios_mencionados(texto, estado)


def _palabra_del_cliente(entrada: dict, texto: str) -> str:
    """La palabra clave de la entrada tal como aparece en el mensaje («rejas»).
    N39: con las tildes que escribió el cliente («portón», no «porton»); si él
    no la tildó, la de la palabra clave de la base."""
    from .rules import regex_validators as rv
    originales = re.findall(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", texto or "")
    normales = [rv.normalizar(p) for p in originales]
    claves = sorted(entrada.get("palabras_clave") or [], key=lambda k: len(rv.normalizar(k)), reverse=True)
    for clave in claves:
        partes = re.findall(r"[a-z0-9ñ]+", rv.normalizar(clave))
        if not partes:
            continue
        for i in range(len(normales) - len(partes) + 1):
            if normales[i:i + len(partes)] == partes:
                dicha = " ".join(originales[i:i + len(partes)]).lower()
                propia = clave.strip().lower()
                # La forma con tilde: la del cliente si la tiene; si no, la de la base.
                if dicha != rv.normalizar(dicha) or rv.normalizar(propia) != rv.normalizar(dicha):
                    return dicha
                return propia
    return ""


def servicios_mencionados(texto: str, estado: Optional[dict] = None) -> list:
    """N37: los servicios que NOMBRA el mensaje (sin exigir que sea una
    pregunta): los del detector, los de la ficha por su nombre y las entradas
    de servicio de la base («rejas»). Lo usan las preguntas de servicios, el
    precio por servicio nombrado y el alta de servicios libres."""
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    menciones, usadas = [], set()
    ficha = list((estado or {}).get("servicios") or [])
    en_texto = _entradas_en_texto(texto)
    for det in sr.detectar(texto, exigir_pedido=False):
        nombre = det.get("nombre") or det["id"]
        ident = ENTRADA_DEL_DETECTOR.get(det["id"])
        entrada = _entrada(ident) if ident else None
        parientes = [e for e in en_texto if _misma_familia(nombre, e.get("nombre") or "")]
        if entrada is None and len(parientes) == 1:
            entrada = parientes[0]  # «demolición» → srv_demolicion; dos (piso o pared): sin entrada
        usadas.update(e["id"] for e in parientes)
        presente = sr.presente(estado, det["id"]) if estado else None
        menciones.append(Mencion(nombre, entrada, presente["clave"] if presente else None, True, det=det))
        if entrada:
            usadas.add(entrada["id"])
    norm = rv.normalizar(texto)
    for s in ficha:
        nombre = _nombre_ficha(s)
        # N40: un libre con id canónico de la base («srv_rejas_portones»): lo
        # nombra cualquier palabra de esa entrada («portón» tras «rejas»).
        canonica = next((e for e in en_texto if s.get("canonico_base") and e["id"] == s["canonico_base"]), None)
        if canonica is not None and not any(m.clave_ficha == s["clave"] for m in menciones):
            usadas.add(canonica["id"])
            menciones.append(Mencion(nombre, canonica, s["clave"], False,
                                     palabra=_palabra_del_cliente(canonica, texto)))
            continue
        palabras = [p for p in rv.normalizar(nombre).split() if len(p) >= 5]
        if any(re.search(rf"\b{re.escape(p[:5])}\w*", norm) for p in palabras[:1]) \
                and not any(m.clave_ficha == s["clave"] or _misma_familia(m.nombre, nombre) for m in menciones):
            parientes = [e for e in en_texto if _misma_familia(nombre, e.get("nombre") or "")]
            entrada = parientes[0] if len(parientes) == 1 else None
            usadas.update(e["id"] for e in parientes)
            menciones.append(Mencion(nombre, entrada, s["clave"], False,
                                     palabra=_palabra_del_cliente(entrada, texto) if entrada else ""))
    for e in en_texto:
        if e["id"] in usadas or any(_misma_familia(m.nombre, e.get("nombre") or "") for m in menciones):
            continue  # «enchapar» ya está como el enchape de cerámica
        menciones.append(Mencion((e.get("nombre") or "").lower(), e, None, False,
                                 palabra=_palabra_del_cliente(e, texto)))
        usadas.add(e["id"])
    return menciones


def _misma_familia(a: str, b: str) -> bool:
    """¿Los dos nombres hablan del mismo trabajo? (comparten la raíz de una
    palabra de 5 letras o más: «enchape de cerámica» y «enchape de paredes»)."""
    from .rules import regex_validators as rv
    raices = lambda t: {p[:5] for p in rv.normalizar(t).split() if len(p) >= 5}  # noqa: E731
    return bool(raices(a) & raices(b))


def _con_articulo(nombre: str) -> str:
    from . import estimado_referencial as er
    return er._nombre_con_articulo(nombre)


def texto_respuesta(menciones: list, texto: str) -> str:
    """La respuesta de las reglas, servicio por servicio (ver la guía)."""
    from .rules import regex_validators as rv
    tipos = bool(_PIDE_TIPOS.search(rv.normalizar(texto)))
    partes = []
    for m in menciones:
        if m.entrada:
            base = kb.texto_aprobado(m.entrada)
            detalle = ""
            if tipos:
                incluye = kb._sin_lo_ya_dicho(str(m.entrada.get("que_incluye") or "").strip(), base)
                detalle = kb.PREFIJO_DETALLE + incluye if incluye else (
                    "" if "alcance" in rv.normalizar(base) else kb.SIN_DETALLE)
            else:
                detalle = kb.detalle_para(m.entrada, texto)
            if detalle.startswith(kb.PREFIJO_DETALLE):
                from . import enlaces_servicios
                parte = enlaces_servicios.detalle_corto(m.entrada, base)  # N49 (2): 3 puntos cortos
            else:
                parte = f"{base} {detalle}".strip()
        else:
            plantilla = SIN_ENTRADA_TIPOS if tipos else SIN_ENTRADA
            parte = plantilla.format(nombre=_con_articulo(rv.normalizar(m.nombre) and m.nombre.lower()))
        if len(menciones) > 1:
            parte = f"{m.nombre[:1].upper()}{m.nombre[1:]}: {parte[:1].lower()}{parte[1:]}"
        from . import enlaces_servicios
        ident = (m.entrada or {}).get("id") or (m.det or {}).get("id") or m.clave_ficha or ""
        enlaces_servicios.marcar(str(ident), parte)  # N49 (2): el botón «Ver el servicio»
        partes.append(parte)
    return " ".join(partes)

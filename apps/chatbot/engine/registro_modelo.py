# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/registro_modelo.py
# -----------------------------------------------------------------------------
# N37: dos revisiones del texto libre del modelo (las usa conductor_validador).
# - es_vacia(respuesta, mensaje) (Parte 4): la respuesta solo repite lo que
#   dijo el cliente o es relleno («Entiendo que buscas información sobre las
#   rejas.», «Te entiendo.»): sin pregunta, sin cifras y sin ninguna palabra
#   de contenido nueva. Se descarta (RESPUESTA_VACIA) y responden las reglas
#   (conductor.respuesta_por_reglas). Palabras de relleno nuevas: RELLENO.
# - a_tuteo(respuesta) (Parte 5): el chat tutea. «necesita», «puede»,
#   «quiere», «usted», «le ayudo», «su casa» dirigidos al cliente pasan a
#   «necesitas», «puedes», «tú», «te ayudo», «tu casa». Dentro de una
#   pregunta («¿Cuántos metros necesita…?») el verbo va siempre al cliente;
#   fuera, solo tras «qué», «si», «lo», «usted»… (no «el equipo puede»).
#   Verbos nuevos: VERBOS_USTED; sustantivos de «su X»: _SU_COSAS.
# Probar: python manage.py test tests.guiones.test_n37 --parallel 1
# =============================================================================
import re

RELLENO = frozenset("""
entiendo entendido entiende claro perfecto comprendo comprendido buscas busca quieres quiere necesitas
necesita deseas desea informacion info saber sobre pregunta preguntas preguntando consulta consultas
interesa interesado interesada gracias listo vale bien cuentas mencionas dices comentas refieres tema
respecto gusto ayudarte ayudar excelente genial buena bueno entonces vamos para esta esto este estas estos
como pero todo toda todos todas algo mucho muy tienes tiene puedo puedes hacer sera seria cual cuales
donde cuando aqui ahi alli asi tambien ademas veo noto acerca relacion relacionado relacionada dato
datos detalle detalles mas menos hola claro perfecto okey
""".split())

VERBOS_USTED = {"necesita": "necesitas", "puede": "puedes", "quiere": "quieres", "desea": "deseas",
                "tiene": "tienes", "prefiere": "prefieres", "sabe": "sabes", "busca": "buscas",
                "gustaria": "gustaría", "piensa": "piensas", "planea": "planeas", "cuenta": "cuentas"}
_VERBO = re.compile(r"\b(necesita|puede|quiere|desea|tiene|prefiere|sabe|busca|piensa|planea)\b", re.IGNORECASE)
_TRAS = re.compile(r"(\b(?:que|qué|si|lo|la|los|las|usted|me|nos|ya|cuánto|cuántos|cuántas|cuánta|cómo|"
                   r"dónde|cuál|cuáles|cuando|cuándo)\s+)(necesita|puede|quiere|desea|tiene|prefiere|sabe|busca|"
                   r"piensa|planea)\b", re.IGNORECASE)
_TERCERA = re.compile(r"(?:\bse|\bequipo|\bp8|\bmaestro|\bnadie|\balguien|\bquien|\bquién|\bpersona|\bél|\bella|"
                      r"\bnuestro|\bnuestra|\bel valor|\bel precio)\s+$", re.IGNORECASE)
# «¿Cuánto puede costar?»: el sujeto es la obra, no el cliente.
_NO_CLIENTE = re.compile(r"\s+(?:costar|tardar|demorar|salir|ser|haber|variar|durar|quedar|incluir|cambiar)\b",
                         re.IGNORECASE)
_INFINITIVO = re.compile(r"\s+(?:que\s+)?[a-zñáéíóú]+(?:ar|er|ir)\b", re.IGNORECASE)
_LE = re.compile(r"\b([Ll])e (podemos|puedo|ayudo|ayudamos|cuento|recomiendo|recomendamos|enviamos|envío|"
                 r"confirmo|confirmamos|gustaría|interesa|parece|sirve|queda|informo|explico|pido|pedimos|"
                 r"agradezco|agradecemos|escribimos|llamamos|contactamos|preguntamos)\b")
_SU_COSAS = (r"casa|obra|solicitud|proyecto|cotización|cotizacion|correo|celular|nombre|número|numero|vivienda|"
             r"apartamento|baño|bano|cocina|visita|presupuesto|medida|medidas|dirección|direccion|local|negocio|"
             r"terreno|lote|fachada|sala|habitación|piso|pisos|paredes|pared|idea|pregunta|ubicación|zona|"
             r"espacio|techo|datos|consulta")
_SU = re.compile(r"\b([Ss])(u|us) (" + _SU_COSAS + r")\b")
_USTED = ((re.compile(r"\bpara usted\b", re.I), "para ti"), (re.compile(r"\ba usted\b", re.I), "a ti"),
          (re.compile(r"\bcon usted\b", re.I), "contigo"), (re.compile(r"\busted(es)?\s+(?=\w)", re.I), ""),
          (re.compile(r"\busted\b", re.I), "tú"))


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def es_vacia(respuesta: str, mensaje: str) -> bool:
    """¿La respuesta no trae nada: ni pregunta, ni cifra, ni una palabra de
    contenido que el cliente no haya dicho? (ver la guía)."""
    if not respuesta or "?" in respuesta or re.search(r"\d", respuesta):
        return False
    dichas = {p[:5] for p in re.findall(r"[a-zñ]+", _norm(mensaje))}
    nuevas = [p for p in re.findall(r"[a-zñ]+", _norm(respuesta))
              if len(p) >= 4 and p not in RELLENO and p[:5] not in dichas]
    return not nuevas


def _tu(verbo: str) -> str:
    nuevo = VERBOS_USTED[verbo.lower()]
    return nuevo[:1].upper() + nuevo[1:] if verbo[:1].isupper() else nuevo


def _en_preguntas(texto: str) -> str:
    def pregunta(m):
        segmento = m.group(0)

        def verbo(v):
            if _TERCERA.search(segmento[:v.start()]) or _NO_CLIENTE.match(segmento[v.end():]):
                return v.group(0)
            if v.group(1).lower() == "tiene" and not _INFINITIVO.match(segmento[v.end():]):
                return v.group(0)  # «¿Cuántos m² tiene la sala?»: la sala tiene (lo cambia _TRAS si va al cliente)
            return _tu(v.group(1))
        return _VERBO.sub(verbo, segmento)
    return re.sub(r"¿[^?]*\?", pregunta, texto)


def a_tuteo(texto: str) -> str:
    """El texto con tuteo (ver la guía). Sin cambios si ya tutea."""
    if not texto:
        return texto
    original = texto
    salida = _en_preguntas(texto)
    salida = _TRAS.sub(lambda m: m.group(1) + _tu(m.group(2)), salida)
    salida = _LE.sub(lambda m: ("T" if m.group(1) == "L" else "t") + "e " + m.group(2), salida)
    salida = _SU.sub(lambda m: ("T" if m.group(1) == "S" else "t") + m.group(2) + " " + m.group(3), salida)
    for patron, cambio in _USTED:
        salida = patron.sub(cambio, salida)
    if salida == original:
        return original
    salida = re.sub(r"(^|¿)([a-zñáéíóú])", lambda m: m.group(1) + m.group(2).upper(), salida)
    return re.sub(r"\s{2,}", " ", salida).strip()

# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/contacto_persona.py
# -----------------------------------------------------------------------------
# CONTACTO CON UNA PERSONA SIN COTIZACIÓN (flujo 6C). Se abre ante un
# RECLAMO A LA EMPRESA (engine/quejas.py o la intención "reclamo" del modelo)
# o cuando el cliente PIDE UNA PERSONA en cualquier paso (nivel 1,
# engine/meta_intencion.py; iniciar_persona: sin el paso "ofrecer"):
#   1. ofrecer      reconoce el problema en una frase y ofrece que una
#                   persona lo contacte (botones Sí / No).
#   2. autorizacion autorización de datos corta (Ley 1581) si aún no la dio.
#   3. nombre       nombre y apellido (validador local).
#   4. celular      celular (validador local).
#   5. listo        confirma; capa["contacto_persona"]["registrado"] = True.
# ESCALERA DE CONTACTO cuando el cliente pide una persona (docs/escalera_contacto.md):
#   N29: pregunta_pendiente(capa): la pregunta de la autorización, el nombre
#   o el celular, que conductor.decidir repite tras una acción lateral.
#   N26: una pregunta fuera de alcance (oferta, nombre, celular) recibe el texto
#   de fuera de alcance y se retoma el paso; «me llamo X» en el celular corrige
#   el nombre y vuelve a pedir el celular.
#   E1 conversa   primera petición: «Cuéntame en una frase qué necesitas…» con
#                 «Que me contacten» / «Prefiero contarte aquí». Si cuenta su
#                 necesidad, el flujo se cierra, sigue el camino normal y la
#                 frase queda en capa["escalera"]["motivo"].
#   E2            insiste o toca «Que me contacten»: autorización, nombre, celular.
#   E3            rechaza dar datos: «Sin problema, no guardo nada…» (sin WhatsApp).
#   E4            «ahora mismo / en vivo / aquí mismo / ya»: CONTACTO_EN_VIVO
#                 (False): respuesta honesta + «Que me contacten».
#   WhatsApp      último recurso, una vez por sesión, solo con un número
#                 válido (whatsapp_valido): si rechazó los datos y vuelve a
#                 pedir una persona, o si pide WhatsApp u otro canal.
# NUNCA pide datos de cotización (servicio, medidas, dirección, plazo). El
# estado vive en capa["contacto_persona"]; capa_intencion.atender le pasa
# cada turno mientras está activo. Si en "ofrecer" el cliente escribe otra
# cosa, el flujo se cierra y el turno sigue normal.
# - Después del turno, apps/chatbot/alertas.py ve "registrado": la sesión
#   queda como "Terminó en contacto", la alerta de reclamo registra los
#   datos y se avisa al administrador por correo.
# - capa["contacto_persona"]["motivo"]: "reclamo" o "persona" (la alerta que
#   se crea al terminar: reclamo_empresa o pidio_persona).
# - Si había una cotización a medias, al terminar (o si no autoriza) se
#   ofrece el botón «Seguir con mi cotización» (mensaje aparte: nunca se
#   mezclan los dos flujos).
# - Plazo de contacto: settings.CONTACTO_PERSONA_TIEMPO (vacío por defecto:
#   no se promete un tiempo hasta que el dueño lo defina).
# - Textos: RECONOCIMIENTOS, OFRECER, PIDE_*, LISTO*, ETIQUETA_*.
# Probar: python manage.py test apps.chatbot.test_alertas apps.chatbot.test_meta_intencion
# N45 (10): vuelve_al_proyecto («por error», «me equivoqué», «volver», «quiero
# seguir con la cotización», «no quería hablar con una persona») cierra el
# contacto y retoma el proyecto con la ficha; una medida o un trabajo nuevo
# lo cierra y el turno sigue normal.
# N46 (5c): whatsapp_legible() -> «+57 312 319 8088» (None si el número es
# de relleno); WHATSAPP_TEXTO: «Puedes escribirnos por WhatsApp o llamarnos al …».
# =============================================================================
"""Flujo 6C: contacto con una persona, sin cotización, ante un reclamo."""

import re
from typing import Callable, Optional

from django.conf import settings
from django.utils import timezone

from . import quejas, traza_turno
from .rules import regex_validators as rv

CLAVE = "contacto_persona"
SI = "__contacto_si__"
NO = "__contacto_no__"
ACEPTO = "__contacto_acepto__"
NO_ACEPTO = "__contacto_no_acepto__"
ETIQUETA_SI = "Sí, que me contacten"
ETIQUETA_NO = "No, gracias"
ETIQUETA_ACEPTO = "Acepto"
ETIQUETA_NO_ACEPTO = "No acepto"
CONTACTEN = "__contacto_contacten__"
CONTAR = "__contacto_contar__"
ETIQUETA_CONTACTEN = "Que me contacten"
ETIQUETA_CONTAR = "Prefiero contarte aquí"
ACTIVOS = ("ofrecer", "conversa", "autorizacion", "nombre", "celular")
CLAVE_ESCALERA = "escalera"

RECONOCIMIENTOS = (
    "Lamento mucho lo que pasó, tienes toda la razón en reclamarnos.",
    "Siento mucho esa mala experiencia; tu reclamo es importante para nosotros.",
)
OFRECER = ("¿Quieres que una persona del equipo de p8 te contacte para revisar tu caso? "
           "No necesitas pedir una cotización.")
PIDE_AUTORIZACION = ("Para que te contacten necesito tu nombre y tu celular. Los usamos solo para atender tu "
                     "caso, según nuestra [Política de privacidad]({url}) (Ley 1581 de 2012). "
                     "¿Autorizas el tratamiento de esos datos?")
PIDE_NOMBRE = "Gracias. ¿Cuál es tu nombre y apellido?"
NOMBRE_INVALIDO = "No me quedó claro tu nombre. Escríbeme tu nombre y apellido, por ejemplo: Ana Gómez."
PIDE_CELULAR = "Gracias, {nombre}. ¿A qué número de celular te pueden llamar?"
CELULAR_INVALIDO = "Ese número no parece un celular. Escríbelo con sus 10 dígitos, por ejemplo: 3001234567."
LISTO = ("Listo, {nombre}. Una persona del equipo de p8 te va a contactar al {celular} para atender tu "
         "reclamo.{tiempo}")
LISTO_PERSONA = "Listo, {nombre}. Una persona del equipo de p8 te va a contactar al {celular}.{tiempo}"
# Pedir una persona (parte 2a): corto, sin cotización, sin precios.
PIDE_AUTORIZACION_PERSONA = ("Claro, con gusto. Para que una persona del equipo te contacte necesito tu permiso "
                             "para guardar tus datos, tu nombre y tu celular ([Política de privacidad]({url})). "
                             "¿Me autorizas?")
# Recordatorio (parte 6b): una línea.
RECUERDA_AUTORIZACION = "¿Autorizas el tratamiento de tus datos? ([Política de privacidad]({url}))"
EXPLICA_DATO = "Perdona, te explico: lo necesito solo para que una persona del equipo te contacte."
PIDE_NOMBRE_PERSONA = "Claro, con gusto. ¿Cuál es tu nombre y apellido?"
PIDE_CELULAR_PERSONA = "Claro, con gusto, {nombre}. ¿A qué número de celular te pueden llamar?"
ETIQUETA_SEGUIR_COTIZACION = "Seguir con mi cotización"
ETIQUETA_YA_NO = "Ya no, gracias"
EN_ESO_ESTAMOS = "Claro, en eso estamos."
EN_ESO_ESTAMOS_VARIANTES = ("Claro, en eso estamos.", "Sí, ya casi: solo me falta tu permiso.",
                            "Entendido, te estoy ayudando con eso.")
NO_QUIERE = "Entendido. Si cambias de opinión, escríbeme «quiero que me contacten». ¿Te ayudo con algo más?"
# E1: conversa primero (máx. 45 palabras); una variante por repetición.
E1_TEXTOS = (
    "Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te "
    "contacten.",
    "Con gusto. Si me cuentas en una frase qué necesitas, lo dejo anotado para el equipo; o, si prefieres, "
    "que te contacten.",
)
E1_EXPLICA = (
    "Te explico: puedo anotar lo que necesitas para el equipo, o pedirte nombre y celular para que te llamen. "
    "¿Qué prefieres?",
    "Perdona. Tienes dos caminos: me cuentas aquí qué necesitas, o dejas tus datos y el equipo te contacta. "
    "¿Qué prefieres?",  # N36 (Parte 5): toda variante conserva la pregunta
)
CONTAR_TEXTO = "Dale, cuéntame en una frase qué necesitas y lo vemos juntos."
# N26: pregunta fuera de alcance o corrección del nombre en la toma de datos.
RETOMA_NOMBRE = "¿Cuál es tu nombre y apellido?"
RETOMA_CELULAR = "¿A qué número de celular te pueden llamar?"
RETOMA_CONVERSA = "Si quieres, cuéntame en una frase qué necesitas o dime si prefieres que te contacten."
# N29: la pregunta pendiente del flujo tras una acción lateral (agregar un
# servicio, preguntar un precio) en la autorización, el nombre o el celular.
PASOS_DE_DATOS = ("autorizacion", "nombre", "celular")
RETOMA_AUTORIZACION = ("Para que una persona del equipo te contacte, ¿me autorizas a guardar tu nombre y tu "
                       "celular? ([Política de privacidad]({url}))")
RETOMA_NOMBRE_PERSONA = "Para que una persona del equipo te contacte, ¿cuál es tu nombre y apellido?"
NO_OFRECE = "Listo, seguimos por aquí. ¿En qué te ayudo?"
# E3: rechaza dar datos. Sin WhatsApp.
E3_TEXTO = "Sin problema, no guardo nada. Seguimos por aquí: ¿en qué te ayudo?"
# E4: pide contacto inmediato y no hay atención en vivo (CONTACTO_EN_VIVO=False).
E4_TEXTOS = (
    "Por este chat no puedo pasarte con alguien en vivo, pero apenas dejes tu nombre y celular el equipo te "
    "contacta por llamada o WhatsApp. Mientras tanto, yo te ayudo aquí.",
    "Te entiendo. En vivo por aquí no es posible; si dejas tus datos, el equipo te llama o te escribe "
    "apenas pueda, y mientras tanto sigo contigo.",
)
POSTERGA_COTIZACION = ("Listo, lo dejamos para otro día. No guardé tus datos personales; cuando quieras, "
                       "retomamos tu cotización aquí mismo.")
POSTERGA = "Listo, lo dejamos para otro día. No guardé ningún dato; aquí estaré cuando quieras retomarlo."
# Reformulación de la autorización (una por vez; la primera es la de siempre).
REFORMULAS_AUTORIZACION = (
    "Necesito tu permiso solo para guardar tus datos y que el equipo te contacte.",
    "Es solo para poder guardar tu nombre y celular y que el equipo te llame.",
    "Sin tu permiso no puedo guardar tus datos; con él, el equipo te contacta.",
)
# Último recurso (una vez por sesión, una frase).
WHATSAPP_TEXTO = "Puedes escribirnos por WhatsApp o llamarnos al {whatsapp}."  # N46 (5c): decisión del dueño del 8-dic
SIN_WHATSAPP = ("Cuando quieras, toca «Que me contacten» y dejo tus datos para el equipo; mientras tanto, "
                "sigo aquí contigo.")
INMEDIATO_REGEX = re.compile(
    r"\b(ahora mismo|ahorita|ya mismo|en vivo|aqui mismo|en este momento|de inmediato|inmediatamente|"
    r"ya ya|urgente|ahora ya|tener ese contacto aqui|contacto aqui|hablar aqui)\b|^(ya|ahora)$")
CANAL_REGEX = re.compile(
    r"\b(whatsapp|whatsap|wasap|wasa|wpp|wsp|guasap|numero de (contacto|telefono|ustedes|whatsapp)|"
    r"otro (canal|medio)|linea telefonica|telefono de ustedes)\b|"
    # N44 (2): «¿a qué número los llamo?», «pásame el teléfono».
    r"\ba (que|cual) numero (los|les|las|lo|le)? ?(llamo|escribo|marco|contacto)\b|"
    r"\b(pasame|pasa|dame|deme|me da|me das|me pasa|me pasas|regalame|me regala|me regalas|cual es) "
    r"(?:(el|su|tu) (telefono|numero|celular|contacto)|un (telefono|celular|contacto))\b(?! (es|de mi|mio))")
POSTERGA_REGEX = re.compile(
    r"\b(otro dia|mas tarde|despues|luego|manana|en otro momento|otra ocasion|ahora no)\b")
CANCELA = "Listo, lo dejamos así. Si necesitas que te contactemos, escríbeme cuando quieras."


def estado(capa: dict) -> dict:
    return dict((capa or {}).get(CLAVE) or {})


def activo(capa: dict) -> bool:
    return estado(capa).get("paso") in ACTIVOS


def paso_de_datos(capa: dict) -> Optional[str]:
    """N29: el paso del flujo si espera la autorización, el nombre o el celular."""
    paso = estado(capa).get("paso")
    return paso if paso in PASOS_DE_DATOS else None


def pregunta_pendiente(capa: dict) -> Optional[tuple]:
    """N29: (texto, botones) de la pregunta pendiente del flujo, o None."""
    paso = paso_de_datos(capa)
    if paso == "autorizacion":
        return RETOMA_AUTORIZACION.format(url=_url_politica()), _botones_autorizacion()
    if paso == "nombre":
        return RETOMA_NOMBRE_PERSONA, _boton_ya_no()
    if paso == "celular":
        return RETOMA_CELULAR, _boton_ya_no()
    return None


def registrado(capa: dict) -> bool:
    return bool(estado(capa).get("registrado"))


def _guardar(sesion, capa: dict, datos: dict) -> None:
    capa[CLAVE] = datos
    sesion.capa = capa


def _resp(texto: str, opciones: Optional[list] = None) -> dict:
    from . import capa_intencion as ci
    return ci._resp(texto, opciones, estado="ai")


def _botones_si_no() -> list:
    return [{"label": ETIQUETA_SI, "value": SI}, {"label": ETIQUETA_NO, "value": NO}]


def _botones_autorizacion() -> list:
    return [{"label": ETIQUETA_ACEPTO, "value": ACEPTO}, {"label": ETIQUETA_NO_ACEPTO, "value": NO_ACEPTO}]


def _autorizo(sesion) -> bool:
    return bool((sesion.datos or {}).get("autorizacion_datos_fecha"))


def iniciar(sesion, capa: dict, origen: str = "palabras") -> Callable:
    """Manejador del turno en que se reconoce el reclamo."""
    previos = int(estado(capa).get("veces") or 0)
    _guardar(sesion, capa, {"paso": "ofrecer", "veces": previos + 1, "origen": origen, "motivo": "reclamo"})
    traza_turno.marcar_queja(quejas.RECLAMO_EMPRESA, es_queja=True, fuente=origen)
    frase = RECONOCIMIENTOS[previos % len(RECONOCIMIENTOS)]
    return lambda: _resp(f"{frase} {OFRECER}", _botones_si_no())


def iniciar_persona(sesion, capa: dict, origen: str = "palabras", texto: str = "") -> Callable:
    """Pidió hablar con una persona (en cualquier paso): la escalera de
    contacto (E1 conversa, E2 datos, E4 en vivo, último recurso). Nunca pasa
    por la cotización."""
    return escalar(sesion, capa, texto, origen)


def _texto_listo(datos: dict, nombre: str, celular: str) -> str:
    tiempo = str(getattr(settings, "CONTACTO_PERSONA_TIEMPO", "") or "").strip()
    plantilla = LISTO if datos.get("motivo") == "reclamo" else LISTO_PERSONA
    return plantilla.format(nombre=nombre, celular=celular, tiempo=f" {tiempo}" if tiempo else "")


def _cotizacion_a_medias(sesion) -> bool:
    return bool((sesion.en_arbol or sesion.en_contacto or sesion.servicios_acumulados) and not sesion.finalizada)


def _botones_seguir(sesion) -> Optional[list]:
    """«Seguir con mi cotización» si había una solicitud a medias (2e)."""
    if not _cotizacion_a_medias(sesion):
        return None
    from .capa_intencion import SENTINEL_CAPA_SEGUIR
    return [{"label": ETIQUETA_SEGUIR_COTIZACION, "value": SENTINEL_CAPA_SEGUIR}]


def whatsapp_relleno(numero: str) -> bool:
    """¿Vacío o con cara de número de relleno? (3001112233, 3000000000,
    1234567, dígitos repetidos)."""
    digitos = re.sub(r"\D", "", numero or "")
    if len(digitos) < 10:
        return True
    nucleo = digitos[-10:]
    cola = nucleo[3:]
    return (len(set(cola)) <= 3 or "1234567" in digitos or "7654321" in digitos or "0123456" in digitos
            or nucleo in ("3001112233", "3000000000", "3001234567", "3111111111", "3101234567")
            or re.search(r"(\d)\1{5,}", digitos) is not None)


def whatsapp_valido() -> Optional[str]:
    """El número de WhatsApp si es mostrable; None si falta o parece de
    relleno (entonces el chat nunca lo muestra)."""
    numero = str(getattr(settings, "WHATSAPP_NUMBER", "") or "").strip()
    return None if whatsapp_relleno(numero) else numero


def whatsapp_legible() -> Optional[str]:
    """N46 (5c): el número de la configuración como se lee y se marca
    («+57 312 319 8088»); None si no es mostrable."""
    numero = whatsapp_valido()
    if not numero:
        return None
    digitos = re.sub(r"\D", "", numero)
    if len(digitos) == 12 and digitos.startswith("57"):
        return f"+57 {digitos[2:5]} {digitos[5:8]} {digitos[8:]}"
    return numero


def es_numero_empresa(texto: str) -> bool:
    """N51 (B1): ¿el número escrito es el WhatsApp de la empresa? (dato
    público: no se enmascara como si fuera del cliente)."""
    numero = whatsapp_valido()
    if not numero:
        return False
    propios = re.sub(r"\D", "", numero)[-10:]
    digitos = re.sub(r"\D", "", texto or "")
    return len(propios) >= 7 and digitos[-10:] == propios


def _whatsapp() -> str:
    return whatsapp_legible() or "el número de nuestra página"


# ---------------------------------------------------------------------------
# Escalera de contacto (estado en capa["escalera"])
# ---------------------------------------------------------------------------
def escalera(capa: dict) -> dict:
    return dict((capa or {}).get(CLAVE_ESCALERA) or {})


def _guardar_escalera(sesion, capa: dict, esc: dict) -> None:
    capa[CLAVE_ESCALERA] = esc
    sesion.capa = capa


def _variante(textos: tuple, esc: dict, clave: str) -> str:
    n = int((esc.get("variantes") or {}).get(clave) or 0)
    esc.setdefault("variantes", {})[clave] = n + 1
    return textos[n % len(textos)]


def _botones_e1() -> list:
    return [{"label": ETIQUETA_CONTACTEN, "value": CONTACTEN}, {"label": ETIQUETA_CONTAR, "value": CONTAR}]


def _boton_contacten() -> list:
    return [{"label": ETIQUETA_CONTACTEN, "value": CONTACTEN}]


def pide_inmediato(texto: str) -> bool:
    return bool(INMEDIATO_REGEX.search(rv.normalizar(texto or "")))


def pide_canal(texto: str) -> bool:
    """Pide expresamente WhatsApp u otro canal («¿tienen WhatsApp?»). «Mi
    WhatsApp es 310…» es un dato, no una petición."""
    norm = rv.normalizar(texto or "")
    if re.search(r"\d{5,}|\bmi (whatsapp|numero|celular)\b", norm):
        return False
    return bool(CANAL_REGEX.search(norm))


def posterga(texto: str) -> bool:
    return bool(POSTERGA_REGEX.search(rv.normalizar(texto or "")))


def posterga_respuesta(texto: str) -> bool:
    """«No, mejor otro día», «mejor después», «ahora no, luego»: deja la
    autorización para después (no es un «no acepto» ni un dato)."""
    norm = " ".join(re.sub(r"[^\w\s]", " ", rv.normalizar(texto or "")).split())
    return (0 < len(norm.split()) <= 8 and norm.split()[0] in ("no", "mejor", "ahora", "despues", "luego")
            and bool(POSTERGA_REGEX.search(norm)))


def despedida_cotizacion(sesion) -> dict:
    """Postergó la autorización de la cotización: despedida amable, sin
    guardar datos personales; la cotización sigue en la sesión."""
    return _resp(POSTERGA_COTIZACION, _botones_seguir(sesion))


def _en_vivo() -> bool:
    return bool(getattr(settings, "CONTACTO_EN_VIVO", False))


def _ultimo_recurso(sesion, capa: dict, esc: dict) -> Optional[Callable]:
    """WhatsApp una sola vez por sesión, en una frase, si el número es válido."""
    numero = whatsapp_valido()
    if not numero or esc.get("whatsapp"):
        return None
    esc["whatsapp"] = True
    _guardar_escalera(sesion, capa, esc)
    texto = WHATSAPP_TEXTO.format(whatsapp=whatsapp_legible() or numero)
    return lambda: _resp(texto, _boton_contacten())


def _e4(sesion, capa: dict, esc: dict, botones: Optional[list] = None) -> Callable:
    texto = _variante(E4_TEXTOS, esc, "e4")
    _guardar_escalera(sesion, capa, esc)
    return lambda: _resp(texto, botones or _boton_contacten())


def escalar(sesion, capa: dict, texto: str = "", origen: str = "palabras") -> Callable:
    """Una petición de persona (nivel 1, botón o modelo): el escalón que toca."""
    esc = escalera(capa)
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    seguidas = int(esc.get("seguidas") or 0) + 1 if esc.get("turno") in (turno - 1, turno) else 1
    esc.update({"peticiones": int(esc.get("peticiones") or 0) + 1, "seguidas": seguidas, "turno": turno})
    capa["pidio_persona"] = True
    previo = estado(capa)
    en_datos = previo.get("paso") in ("autorizacion", "nombre", "celular")
    if pide_canal(texto):
        recurso = _ultimo_recurso(sesion, capa, esc)
        if recurso is not None:
            return recurso
    if esc.get("rechazo_datos"):
        # Ya rechazó dar datos y vuelve a pedir una persona: último recurso.
        recurso = _ultimo_recurso(sesion, capa, esc)
        if recurso is not None:
            return recurso
        texto_sin = _variante((SIN_WHATSAPP, "Te entiendo. Si cambias de idea, toca «Que me contacten» y lo "
                                             "dejamos listo; si no, sigo contigo por aquí."), esc, "sin_wa")
        _guardar_escalera(sesion, capa, esc)
        return lambda: _resp(texto_sin, _boton_contacten())
    if pide_inmediato(texto) and not _en_vivo() and not en_datos:
        _guardar(sesion, capa, {**_datos_nuevos(previo, origen), "paso": "conversa"})
        return _e4(sesion, capa, esc, _botones_e1())
    if en_datos:
        _guardar_escalera(sesion, capa, esc)
        return _repetir_paso_datos(sesion, capa, previo, esc)
    if origen != "boton" and not esc.get("e1") and seguidas == 1:
        esc["e1"] = True
        _guardar_escalera(sesion, capa, esc)
        _guardar(sesion, capa, {**_datos_nuevos(previo, origen), "paso": "conversa"})
        texto_e1 = _variante(E1_TEXTOS, esc, "e1")
        _guardar_escalera(sesion, capa, esc)
        return lambda: _resp(texto_e1, _botones_e1())
    # Insiste (o tercera petición seguida): los datos.
    _guardar_escalera(sesion, capa, esc)
    return _aceptar_contacto(sesion, capa, {**_datos_nuevos(previo, origen)}, persona=True)


def _datos_nuevos(previo: dict, origen: str) -> dict:
    if previo.get("paso") in ACTIVOS:
        return {k: v for k, v in previo.items() if k != "paso"}
    return {"veces": int(previo.get("veces") or 0) + 1, "origen": origen,
            "motivo": previo.get("motivo") if previo.get("registrado") else "persona",
            "autorizacion_vista": bool(previo.get("autorizacion_vista"))}


def _repetir_paso_datos(sesion, capa: dict, datos: dict, esc: dict) -> Callable:
    """Pide una persona estando ya en los datos: lo reconoce (con otra
    palabra cada vez) y repite el paso en corto."""
    frase = _variante(EN_ESO_ESTAMOS_VARIANTES, esc, "en_eso")
    _guardar_escalera(sesion, capa, esc)
    paso = datos.get("paso")
    if paso == "autorizacion":
        url = _url_politica()
        return lambda: _resp(f"{frase} {RECUERDA_AUTORIZACION.format(url=url)}", _botones_autorizacion())
    pregunta = "¿Cuál es tu nombre y apellido?" if paso == "nombre" else "¿A qué número de celular te pueden llamar?"
    frase = frase.replace(" solo me falta tu permiso.", "")
    return lambda: _resp(f"{frase} {pregunta}", _boton_ya_no())


def atender(sesion, capa: dict, texto: str) -> Optional[Callable]:
    """Manejador del turno si el flujo está activo y lo atiende; None si el
    flujo se cierra y el turno sigue por el camino normal."""
    datos = estado(capa)
    paso = datos.get("paso")
    valor = (texto or "").strip()
    if paso not in ACTIVOS:
        # Un botón de la escalera que quedó atrás («Que me contacten»).
        if valor == CONTACTEN:
            return _aceptar_contacto(sesion, capa, _datos_nuevos(datos, "boton"), persona=True)
        if valor == CONTAR:
            return lambda: _resp(CONTAR_TEXTO)
        return None
    norm = rv.normalizar(valor)
    from . import meta_intencion
    if not valor.startswith("__") and vuelve_al_proyecto(valor):
        # N45 (10): «por error», «me equivoqué», «quiero seguir con la
        # cotización», «volver», «no quería hablar con una persona»: el
        # contacto se cierra y sigue el proyecto, con la ficha intacta.
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        from . import conductor_memoria
        respuesta = conductor_memoria.retomar_proyecto(sesion, capa)
        return lambda: _resp(respuesta["respuesta"], respuesta["options"])
    # En «conversa» («Prefiero contarte aquí») contar el trabajo es lo pedido: no cierra.
    if not valor.startswith("__") and paso in ("autorizacion", "nombre", "celular") and _medida_o_trabajo(valor):
        # N45 (10): una medida o un trabajo nuevo: vuelve al proyecto y el
        # turno sigue normal (las reglas anotan la medida o el trabajo).
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return None
    if meta_intencion.rechaza_persona(valor):
        # «No quiero que me llamen»: se cancela sin pedir más datos; responde
        # el nivel 1 («Listo, seguimos por aquí.» + la pregunta del paso).
        _guardar(sesion, capa, {**datos, "paso": "rechazado"})
        return None
    if paso == "ofrecer":
        if valor == SI or (valor != NO and (rv.si_corto(valor) or norm in ("si que me contacten",)
                                            or quejas.pide_persona(valor))):
            return _aceptar_contacto(sesion, capa, datos)
        if valor == NO or rv.no_corto(valor):
            _guardar(sesion, capa, {**datos, "paso": "rechazado"})
            return lambda: _resp(NO_QUIERE)
        # Escribió otra cosa: el flujo se cierra y el turno sigue normal.
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return None
    from . import ayuda_turno
    if not valor.startswith("__") and ayuda_turno.es_despedida(valor):
        # «Chao» en medio del contacto: despedida amable, sin guardar nada más.
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return lambda: _resp(POSTERGA if paso in ("conversa", "autorizacion") else CANCELA)
    if paso == "conversa":
        return _atender_conversa(sesion, capa, datos, valor)
    if paso == "autorizacion" and valor not in (ACEPTO, NO_ACEPTO) and pide_inmediato(valor) and not _en_vivo():
        # «No, ahora mismo quiero tener ese contacto aquí»: no es un «no
        # acepto» (S2). Respuesta honesta (E4) y la autorización sigue abierta.
        esc = escalera(capa)
        url = _url_politica()
        texto_e4 = f"{_variante(E4_TEXTOS, esc, 'e4')} {RECUERDA_AUTORIZACION.format(url=url)}"
        _guardar_escalera(sesion, capa, esc)
        return lambda: _resp(texto_e4, _botones_autorizacion())
    if paso == "autorizacion" and valor not in (ACEPTO, NO_ACEPTO) and posterga_respuesta(valor):
        # «No, mejor otro día»: no se guarda nada; despedida amable.
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return lambda: _resp(POSTERGA)
    meta = None if valor in (ACEPTO, NO_ACEPTO) or valor.startswith("__") else meta_intencion.detectar(valor)
    confuso = meta is not None and meta[0] in (meta_intencion.QUEJA, meta_intencion.NO_ENTIENDO)
    if meta is None and not valor.startswith("__") and meta_intencion.cambia_a_cotizar(valor):
        # Cambió de idea («quiero cotizar», cuenta un trabajo): el contacto
        # se cierra y el turno sigue por la cotización (nunca se mezclan).
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return None
    if confuso and paso in ("nombre", "celular"):
        # «No entiendo» / queja al pedir el nombre o el celular: no es un
        # nombre inválido; se reconoce y se repite la pregunta en corto.
        pregunta = ("¿Cuál es tu nombre y apellido?" if paso == "nombre"
                    else "¿A qué número de celular te pueden llamar?")
        return lambda: _resp(f"{EXPLICA_DATO} {pregunta}", _boton_ya_no())
    if paso == "autorizacion":
        if confuso:
            # «No entiendo» empieza con «no», pero no es un «no acepto».
            url = _url_politica()
            esc = escalera(capa)
            reforma = _variante(REFORMULAS_AUTORIZACION, esc, "reformula")
            _guardar_escalera(sesion, capa, esc)
            return lambda: _resp(f"{reforma} {RECUERDA_AUTORIZACION.format(url=url)}", _botones_autorizacion())
        if valor not in (ACEPTO, NO_ACEPTO) and meta_intencion.pide_persona(valor):
            # «No, quiero hablar con el asesor»: no es un «no acepto».
            return escalar(sesion, capa, valor)
        # Respuesta limpia estricta: el botón o «sí/acepto/ok/dale…» (hasta 3
        # palabras). «No, ahora mismo…» o «no, mejor…» no son un «no acepto».
        if valor == ACEPTO or (valor != NO_ACEPTO and (rv.si_corto(valor) or norm == "de acuerdo")):
            sesion.datos = {**(sesion.datos or {}), "autorizacion_datos_fecha": timezone.now().isoformat()}
            return _pedir_siguiente(sesion, capa, datos)
        if valor == NO_ACEPTO or rv.no_corto(valor):
            # E3: no guarda nada y la conversación sigue. Sin WhatsApp.
            _guardar(sesion, capa, {**datos, "paso": "rechazado"})
            esc = escalera(capa)
            esc["rechazo_datos"] = True
            _guardar_escalera(sesion, capa, esc)
            return lambda: _resp(E3_TEXTO, _botones_seguir(sesion))
        # Otra cosa (una pregunta, un texto que no es sí ni no): una línea,
        # con otras palabras cada vez (nunca el mismo texto dos veces).
        url = _url_politica()
        esc = escalera(capa)
        reforma = _variante(REFORMULAS_AUTORIZACION, esc, "reformula")
        _guardar_escalera(sesion, capa, esc)
        return lambda: _resp(f"{reforma} {RECUERDA_AUTORIZACION.format(url=url)}", _botones_autorizacion())
    if valor == NO or _cancela(norm):
        _guardar(sesion, capa, {**datos, "paso": "rechazado"})
        return lambda: _resp(CANCELA, _botones_seguir(sesion))
    from . import conductor, conductor_datos
    if paso in ("nombre", "celular") and conductor.es_fuera_de_alcance(valor):
        # N26: el texto de fuera de alcance (no el de precios) y se retoma el paso.
        retoma = RETOMA_NOMBRE if paso == "nombre" else RETOMA_CELULAR
        return lambda: _resp(f"{conductor.cfg.FUERA_DE_ALCANCE_CORTO} {retoma}", _boton_ya_no())
    if paso == "celular":
        corregido = conductor_datos.nombre_corregido(valor)
        if corregido:
            # N26: «me llamo X» al pedir el celular: se corrige, se confirma y se vuelve a pedir.
            sesion.datos = {**(sesion.datos or {}), "nombre": corregido}
            _guardar(sesion, capa, {**datos, "nombre": corregido})
            texto_corr = f"{conductor_datos.NOMBRE_CORREGIDO.format(nombre=corregido)} {RETOMA_CELULAR}"
            return lambda: _resp(texto_corr, _boton_ya_no())
    if paso == "nombre":
        nombre = valor
        for prefijo in ("me llamo ", "mi nombre es ", "soy "):
            if norm.startswith(prefijo):
                nombre = valor[len(prefijo):]
        nombre = nombre.strip(" .,")
        if not rv.validar_nombre(nombre):
            return lambda: _resp(NOMBRE_INVALIDO, _boton_ya_no())
        nombre = rv.normalizar_nombre(nombre)
        sesion.datos = {**(sesion.datos or {}), "nombre": nombre}
        _guardar(sesion, capa, {**datos, "paso": "celular", "nombre": nombre})
        return lambda: _resp(PIDE_CELULAR.format(nombre=nombre.split()[0]), _boton_ya_no())
    if paso == "celular":
        celular = rv.extraer_celular(valor) or _celular_en_frase(valor)
        if not celular:
            return lambda: _resp(CELULAR_INVALIDO, _boton_ya_no())
        sesion.datos = {**(sesion.datos or {}), "celular": celular}
        return _terminar(sesion, capa, {**datos, "celular": celular})
    return None


def _atender_conversa(sesion, capa: dict, datos: dict, valor: str) -> Optional[Callable]:
    """E1 abierto: «Que me contacten», «Prefiero contarte aquí», contacto
    inmediato (E4), o el cliente cuenta su necesidad (sigue el camino normal)."""
    from . import meta_intencion
    if valor == CONTACTEN:
        return _aceptar_contacto(sesion, capa, datos, persona=True)
    if valor == CONTAR:
        # Sigue en «conversa»: lo próximo que escriba es el motivo y pasa por
        # el camino normal. La oferta de contacto no se repite por aquí.
        _guardar(sesion, capa, {**datos, "paso": "conversa", "contar": True})
        return lambda: _resp(CONTAR_TEXTO)
    if valor.startswith("__"):
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return None
    if pide_inmediato(valor) and not _en_vivo():
        return _e4(sesion, capa, escalera(capa), _botones_e1())
    if meta_intencion.pide_persona(valor) or pide_canal(valor):
        return escalar(sesion, capa, valor)
    if datos.get("contar"):
        # Eligió contarlo aquí: su frase es el motivo y sigue el camino normal.
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        esc = escalera(capa)
        esc["motivo"] = valor[:300]
        _guardar_escalera(sesion, capa, esc)
        return None
    if rv.no_corto(valor):
        _guardar(sesion, capa, {**datos, "paso": "cerrado"})
        return lambda: _resp(NO_OFRECE)
    from . import conductor
    if conductor.es_fuera_de_alcance(valor):
        # N26: «¿cuánto cuesta un computador?» tras pedir una persona: fuera de
        # alcance (no el texto de precios); la oferta sigue abierta.
        return lambda: _resp(f"{conductor.cfg.FUERA_DE_ALCANCE_CORTO} {RETOMA_CONVERSA}", _botones_e1())
    meta = meta_intencion.detectar(valor)
    if meta is not None and meta[0] in (meta_intencion.QUEJA, meta_intencion.NO_ENTIENDO):
        # «No entiendo» ante E1: se explica en una frase con los mismos botones.
        esc = escalera(capa)
        texto_e1 = _variante(E1_EXPLICA, esc, "e1_explica")
        _guardar_escalera(sesion, capa, esc)
        return lambda: _resp(texto_e1, _botones_e1())
    if rv.si_corto(valor):
        return _aceptar_contacto(sesion, capa, datos, persona=True)
    # Contó su necesidad (u otra cosa): el contacto se cierra, el turno sigue
    # por el camino normal (nivel 2 o 3) y la frase queda como motivo.
    _guardar(sesion, capa, {**datos, "paso": "cerrado"})
    if not meta_intencion.detectar(valor):
        esc = escalera(capa)
        esc["motivo"] = valor[:300]
        _guardar_escalera(sesion, capa, esc)
    return None


def cede_al_modelo(sesion, capa: dict, valor: str) -> bool:
    """Modo conductor (docs/modo_conductor.md): tras «Prefiero contarte aquí»,
    la frase con su necesidad la entiende el modelo. El contacto se cierra y
    la frase queda como motivo (igual que en el camino normal)."""
    from . import meta_intencion
    datos = estado(capa)
    valor = (valor or "").strip()
    if datos.get("paso") != "conversa" or not datos.get("contar") or not valor or valor.startswith("__"):
        return False
    if pide_inmediato(valor) or meta_intencion.pide_persona(valor) or pide_canal(valor):
        return False
    _guardar(sesion, capa, {**datos, "paso": "cerrado"})
    esc = escalera(capa)
    esc["motivo"] = valor[:300]
    _guardar_escalera(sesion, capa, esc)
    return True


def _celular_en_frase(texto: str) -> Optional[str]:
    """«Mi número es 310 555 1234 y gracias»: el celular dentro de una frase
    (un solo número; con dos o más no se adivina)."""
    hallados = re.findall(r"(?<!\d)(?:\+?57[\s.-]?)?(3\d{2}[ .-]?\d{3}[ .-]?\d{4})(?!\d)", texto or "")
    if len(hallados) != 1:
        return None
    return rv.extraer_celular(re.sub(r"\D", "", hallados[0]))


def _terminar(sesion, capa: dict, datos: dict) -> Callable:
    nombre = (datos.get("nombre") or (sesion.datos or {}).get("nombre") or "").strip()
    celular = datos.get("celular") or (sesion.datos or {}).get("celular")
    _guardar(sesion, capa, {**datos, "paso": "listo", "nombre": nombre, "celular": celular, "registrado": True})
    texto = _texto_listo(datos, nombre.split()[0] if nombre else "", celular)
    botones = _botones_seguir(sesion)
    return lambda: _resp(texto, botones)


def _pedir_siguiente(sesion, capa: dict, datos: dict, persona: bool = False) -> Callable:
    """Ya autorizó: lo que falte (nombre, celular) o el cierre."""
    nombre = (sesion.datos or {}).get("nombre")
    celular = (sesion.datos or {}).get("celular")
    if nombre and celular:
        return _terminar(sesion, capa, {**datos, "nombre": nombre, "celular": celular})
    if nombre:
        _guardar(sesion, capa, {**datos, "paso": "celular", "nombre": nombre})
        texto = (PIDE_CELULAR_PERSONA if persona else PIDE_CELULAR).format(nombre=nombre.split()[0])
        return lambda: _resp(texto, _boton_ya_no())
    _guardar(sesion, capa, {**datos, "paso": "nombre"})
    return lambda: _resp(PIDE_NOMBRE_PERSONA if persona else PIDE_NOMBRE, _boton_ya_no())


def _boton_ya_no() -> list:
    """Salida mientras pide el nombre o el celular."""
    return [{"label": ETIQUETA_YA_NO, "value": NO}]


def _aceptar_contacto(sesion, capa: dict, datos: dict, persona: bool = False) -> Callable:
    if _autorizo(sesion):
        return _pedir_siguiente(sesion, capa, datos, persona)
    _guardar(sesion, capa, {**datos, "paso": "autorizacion"})
    url = _url_politica()
    if persona and (capa.get("legal_visto") or datos.get("autorizacion_vista")):
        # Ya leyó el texto de autorización en esta sesión: la versión corta.
        texto = f"Claro. {RECUERDA_AUTORIZACION.format(url=url)}"
    else:
        texto = (PIDE_AUTORIZACION_PERSONA if persona else PIDE_AUTORIZACION).format(url=url)
    capa[CLAVE] = {**capa[CLAVE], "autorizacion_vista": True}
    return lambda: _resp(texto, _botones_autorizacion())


# N45 (10): frases para volver al proyecto desde el contacto con una persona.
_VUELVE = re.compile(r"\b(?:por error|me equivoque|me confundi|fue sin querer|sin querer|no queria (?:hablar|que me|eso)|"
                     r"(?:quiero |prefiero |mejor )?(?:seguir|continuar|volver)(?: con)? (?:con )?(?:la |mi )?"
                     r"(?:cotizacion|solicitud|proyecto)|^volver$|^regresar$|^atras$|^devolverme$|"
                     r"(?:mejor )?sigamos con (?:la|mi) (?:cotizacion|solicitud)|no era eso|me equivoque de boton)\b")


def vuelve_al_proyecto(texto: str) -> bool:
    return bool(_VUELVE.search(rv.normalizar(texto or "").strip()))


def _medida_o_trabajo(texto: str) -> bool:
    from . import medidas_cliente, meta_intencion
    lectura = medidas_cliente.leer(texto)
    if lectura is not None and (lectura.m2 or lectura.ml or lectura.largo):
        return True
    return meta_intencion.cambia_a_cotizar(texto)


def _cancela(norm: str) -> bool:
    return norm in ("cancelar", "cancela", "ya no", "no quiero", "dejalo asi", "deja asi", "olvidalo", "salir")


def _url_politica() -> str:
    from . import capa_intencion as ci
    try:
        return ci._manager().url_politica
    except Exception:
        return "/politica-privacidad/"

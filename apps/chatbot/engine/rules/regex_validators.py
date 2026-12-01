# -*- coding: utf-8 -*-
"""
regex_validators.py
====================
Capa de validación/extracción de datos por expresiones regulares, usada
por la entrevista guiada del motor de reglas (`conversation_manager.py`)
para levantar el perfil de un proyecto y los datos de contacto del
cliente antes de, si hace falta, escalar a la IA (ver `router.py`).

Cada validador expone:
    - Un patrón compilado (re.Pattern) reutilizable.
    - Una función `validar_x(texto) -> bool`
    - Cuando aplica, una función `extraer_x(texto) -> dict | None`
      que además NORMALIZA el valor (ej. celular sin espacios,
      presupuesto como entero, área como float).
"""

import re
import unicodedata
from dataclasses import dataclass

from . import municipios
from decimal import Decimal
from typing import Optional


def normalizar(texto: str) -> str:
    """minusculas + sin tildes + sin espacios extra, para comparar de forma
    robusta. Única fuente de verdad de la normalización de texto de usuario:
    toda comparación de intención (saludo, despedida, cancelar, iniciar
    entrevista, handoff a IA) debe pasar por aquí antes de matchear contra
    literales, en vez de duplicar el manejo de tildes con character classes
    en cada regex por separado."""
    texto = (texto or "").strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto


# ---------------------------------------------------------------------------
# 1. DATOS DE CONTACTO
# ---------------------------------------------------------------------------

# Nombre completo: al menos dos palabras, letras (incl. tildes/ñ), guiones
# y apóstrofes permitidos (ej. "María José Peña", "Juan D'León").
# Mayúscula/minúscula inicial son indistintas a propósito (bug reportado por
# el dueño de p8: un nombre válido en minúscula como "juan perez" se
# rechazaba) — la capitalización para guardar la ocurre en
# `normalizar_nombre`, no aquí.
NOMBRE_COMPLETO_REGEX = re.compile(
    r"^[A-Za-zÁÉÍÓÚÑáéíóúñ][a-zA-ZÁÉÍÓÚÑáéíóúñ'\-]+"
    r"(?:\s+[A-Za-zÁÉÍÓÚÑáéíóúñ][a-zA-ZÁÉÍÓÚÑáéíóúñ'\-]+){1,4}$"
)

# Celular colombiano: 10 dígitos que empiezan por 3, con o sin +57,
# admite espacios, puntos o guiones como separadores visuales.
CELULAR_CO_REGEX = re.compile(
    r"^(?:\+?57\s?)?3\d{2}[\s.\-]?\d{3}[\s.\-]?\d{4}$"
)

# Correo electrónico: validación práctica RFC-5322-lite.
EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9._%+\-]*[A-Za-z0-9])?"
    r"@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)+$"
)


def validar_nombre(texto: str) -> bool:
    """Exige nombre y apellido como mínimo (mayúsculas/minúsculas indistintas)."""
    return bool(NOMBRE_COMPLETO_REGEX.match(texto.strip()))


_PARTICULAS_NOMBRE = {"de", "del", "la", "las", "los", "y"}


def normalizar_nombre(texto: str) -> str:
    """Capitaliza cada palabra del nombre para guardarlo de forma
    consistente sin importar cómo lo haya escrito el usuario (todo
    minúsculas, todo mayúsculas, mixto). Partículas comunes (de, del, la...)
    se guardan en minúscula salvo que abran el nombre."""
    palabras = texto.strip().split()
    resultado = []
    for i, palabra in enumerate(palabras):
        minuscula = palabra.lower()
        if i > 0 and minuscula in _PARTICULAS_NOMBRE:
            resultado.append(minuscula)
        else:
            resultado.append(minuscula[:1].upper() + minuscula[1:])
    return " ".join(resultado)


def validar_celular(texto: str) -> bool:
    """Valida formato de celular colombiano (líneas 3xx)."""
    return bool(CELULAR_CO_REGEX.match(texto.strip()))


def extraer_celular(texto: str) -> Optional[str]:
    """Normaliza a formato +57XXXXXXXXXX si es válido, si no None."""
    limpio = texto.strip()
    if not validar_celular(limpio):
        return None
    solo_digitos = re.sub(r"\D", "", limpio)
    if solo_digitos.startswith("57") and len(solo_digitos) == 12:
        numero = solo_digitos[2:]
    else:
        numero = solo_digitos
    return f"+57{numero}"


def validar_email(texto: str) -> bool:
    """Valida formato de correo electrónico (incluye límite de 254
    caracteres de RFC 5321)."""
    texto = texto.strip()
    if len(texto) > 254:
        return False
    return bool(EMAIL_REGEX.match(texto))


# ---------------------------------------------------------------------------
# 2. TIPO DE PROYECTO
# ---------------------------------------------------------------------------

OBRA_NUEVA_REGEX = re.compile(
    r"\b(obra\s*nueva|construcci[oó]n\s*(nueva|desde\s*cero)|"
    r"constru\w*\s*(una\s*)?(casa\s*)?desde\s*cero|"
    r"construir\s*(una\s*)?casa|edificar|levantar\s*(una\s*)?(casa|edificio))\b",
    re.IGNORECASE,
)

REMODELACION_REGEX = re.compile(
    r"\b(remodelaci[oó]n|remodelar|renovar|renovaci[oó]n|"
    r"arreglar|adecuaci[oó]n|reforma|reformar|mejorar\s*(mi\s*)?(casa|apto|apartamento))\b",
    re.IGNORECASE,
)


def extraer_tipo_proyecto(texto: str) -> Optional[str]:
    """
    Devuelve 'obra_nueva', 'remodelacion' u 'otro' según coincidencias.
    Si hay ambigüedad (coinciden ambos patrones) se retorna 'otro' para
    que el chatbot pida aclaración explícita.
    """
    tiene_nueva = bool(OBRA_NUEVA_REGEX.search(texto))
    tiene_remod = bool(REMODELACION_REGEX.search(texto))
    if tiene_nueva and not tiene_remod:
        return "obra_nueva"
    if tiene_remod and not tiene_nueva:
        return "remodelacion"
    if tiene_nueva and tiene_remod:
        return "otro"
    return None


# ---------------------------------------------------------------------------
# 3. ÁREA EN METROS CUADRADOS
# ---------------------------------------------------------------------------

AREA_M2_REGEX = re.compile(
    r"(\d{1,5}(?:[.,]\d{1,2})?)\s*"
    r"(?:m2|m²|mts2|mts²|metros?\s*cuadrados?)",
    re.IGNORECASE,
)


def extraer_area_m2(texto: str) -> Optional[float]:
    """Extrae y normaliza el área en m² como float (usa '.' decimal)."""
    match = AREA_M2_REGEX.search(texto)
    if not match:
        return None
    valor = match.group(1).replace(".", "").replace(",", ".") \
        if "," in match.group(1) and "." in match.group(1) \
        else match.group(1).replace(",", ".")
    try:
        return float(valor)
    except ValueError:
        return None


# Cualquier primer número en el texto, sin exigir sufijo de unidad — usado
# como fallback de `extraer_cantidad` cuando la respuesta no trae "m2"/"ml"
# explícito (ej. el usuario responde solo "30" a una pregunta que ya deja
# claro la unidad esperada).
_PRIMER_NUMERO_REGEX = re.compile(r"(\d{1,6}(?:[.,]\d{1,2})?)")


def extraer_cantidad(texto: str) -> Optional[float]:
    """Extrae una cantidad numérica (área en m² o longitud en ml, según el
    contexto de la pregunta que la pidió — ver
    `conversation_manager._avanzar_arbol_area`) de una respuesta corta como
    '30', '30 m2', '30 metros cuadrados' o '15 ml'. Reutiliza
    `extraer_area_m2` cuando el texto trae el sufijo explícito de m²; si no
    lo trae (ej. la unidad esperada es ml, o el usuario solo tipeó el
    número), cae a la primera cifra del texto."""
    valor = extraer_area_m2(texto)
    if valor is not None:
        return valor
    match = _PRIMER_NUMERO_REGEX.search(texto)
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", "."))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 4. PRESUPUESTO / MONTOS EN PESOS COLOMBIANOS
# ---------------------------------------------------------------------------

# Soporta: "$50.000.000", "50000000", "50 millones", "3.5 millones",
# "800 mil", "medio millón" (aproximado por "millon" con qualifier "medio").
MONTO_REGEX = re.compile(
    r"\$?\s*(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,](\d+))?\s*"
    r"(mill(?:o|ó)n(?:es)?|mill|mil|k)?",
    re.IGNORECASE,
)

# Addendum: el texto COMPLETO (sin nada más) es solo un monto con formato
# numérico normal — dígitos puros ("2000000") o con separador de miles
# estilo colombiano, punto o coma, en grupos de exactamente 3 ("2.000.000",
# "2,000,000"), con o sin símbolo de moneda ("$2.000.000", "$2000000").
# Mismo criterio de formato que `PRECIO_REGEX` en
# `chatbot_p8/src/rag_pipeline.py` (puntos como separador de miles cuando
# hay grupos de 3 dígitos, no decimal): por eso NO puede confundirse con
# "2.5 millones" del formato en palabras de abajo — ese nunca trae grupos
# de exactamente 3 dígitos tras el punto, y siempre trae la palabra de
# unidad, que acá no se permite (el string tiene que ser SOLO el número).
# No exige palabra de contexto ("presupuesto", "$", etc.) a diferencia del
# formato en palabras: un mensaje que es únicamente un número de al menos
# 4 dígitos, sin nada más, ya es inequívoco como respuesta a "¿cuál es tu
# presupuesto?" — el umbral de 4 dígitos es lo que evita que un "3" o un
# "15" sueltos (demasiado ambiguos, ver `test_presupuesto_numero_corto_
# sin_contexto_no_se_confunde` en tests.py) se traten como pesos.
MONTO_NUMERICO_DIRECTO_REGEX = re.compile(
    r"^\$?\s*(\d{1,3}(?:[.,]\d{3})+|\d{4,})\s*$"
)


def extraer_presupuesto(texto: str) -> Optional[int]:
    """
    Busca la primera mención de un monto en pesos colombianos dentro del
    texto y lo normaliza a un entero (COP). Retorna None si no encuentra
    nada que luzca como un monto (evita falsos positivos con números
    sueltos como "3 habitaciones").
    """
    texto_limpio = texto.strip()

    match_directo = MONTO_NUMERICO_DIRECTO_REGEX.match(texto_limpio)
    if match_directo:
        numero_limpio = re.sub(r"[.,]", "", match_directo.group(1))
        try:
            return int(numero_limpio)
        except ValueError:
            return None

    texto_norm = texto.lower()

    # Requiere contexto de dinero o símbolo $ para evitar falsos positivos.
    tiene_contexto = bool(
        re.search(r"\$|presupuesto|precio|costo|cuesta|vale|pagar|millon|mill\b|mil\b", texto_norm)
    )
    if not tiene_contexto:
        return None

    match = MONTO_REGEX.search(texto_norm)
    if not match:
        return None

    numero_str = match.group(1)
    decimal_str = match.group(2)
    unidad = (match.group(3) or "").lower()

    # Limpia separadores de miles; asume '.' o ',' como separador de miles
    # cuando hay grupos de 3 dígitos repetidos.
    numero_limpio = re.sub(r"[.,]", "", numero_str)
    try:
        base = int(numero_limpio)
    except ValueError:
        return None

    factor = 1_000_000 if unidad.startswith("mill") else 1_000 if unidad in ("mil", "k") else None
    if factor is None:
        return base
    if decimal_str:
        # Ej. "2.5 millones" -> 2.5 * 1.000.000. Solo se llega acá cuando
        # SÍ hay palabra de unidad (millones/mil/k) — nunca se confunde con
        # el separador de miles del formato numérico puro de arriba, que ya
        # se resolvió antes sin pasar por esta rama.
        return int(Decimal(f"{numero_limpio}.{decimal_str}") * factor)
    return base * factor


def formatear_cop(valor: int, con_simbolo: bool = True) -> str:
    """Formatea un entero de pesos colombianos con puntos como separador
    de miles (ej. 15000000 -> "$15.000.000")."""
    formateado = f"{int(valor):,}".replace(",", ".")
    return f"${formateado}" if con_simbolo else formateado


def formatear_rango_cop(rango: dict) -> str:
    """{"min": 55000, "max": 80000} -> "$55.000 – $80.000". Si min y max
    son iguales (el catálogo guarda así los precios de un solo valor, ej.
    la tarifa de solo mano de obra) -> "$70.000", sin repetir la cifra."""
    if rango["min"] == rango["max"]:
        return formatear_cop(rango["min"])
    return f"{formatear_cop(rango['min'])} – {formatear_cop(rango['max'])}"


# ---------------------------------------------------------------------------
# 5. UBICACIÓN: MUNICIPIO Y ZONA
# ---------------------------------------------------------------------------

ZONA_URBANA_REGEX = re.compile(r"\b(urbano|urbana|ciudad|casco\s*urbano)\b", re.IGNORECASE)
ZONA_RURAL_REGEX = re.compile(r"\b(rural|vereda|campo|finca|zona\s*rural)\b", re.IGNORECASE)


def extraer_zona(texto: str) -> Optional[str]:
    if ZONA_RURAL_REGEX.search(texto):
        return "rural"
    if ZONA_URBANA_REGEX.search(texto):
        return "urbana"
    return None


def extraer_municipio(texto: str) -> Optional[str]:
    """Nombre del municipio si el texto identifica UNO solo del catálogo
    DIVIPOLA (ver `municipios.resolver`); None si es ambiguo, parecido o no
    existe. Ya no hay respaldo que acepte texto arbitrario."""
    resultado = municipios.resolver(texto)
    if resultado.estado == "exacto":
        return municipios.nombre(resultado.codigos[0])
    return None


def es_popayan(municipio_codigo: Optional[str]) -> bool:
    """True solo para el código DANE de Popayán (19001). Usado por la
    política de viáticos (ver `conversation_manager._requiere_aviso_viaticos`):
    fuera de Popayán no hay tarifa fija de visita. Se compara el código, no
    el nombre: "Popatrust" o cualquier texto parecido nunca cuentan."""
    return municipio_codigo == municipios.CODIGO_POPAYAN


# ---------------------------------------------------------------------------
# 6. PLAZO ESPERADO
# ---------------------------------------------------------------------------

PLAZO_REGEX = re.compile(
    r"(\d{1,3})\s*(d[ií]as?|semanas?|mes(?:es)?|a[ñn]os?)",
    re.IGNORECASE,
)

_FACTOR_A_DIAS = {
    "dia": 1, "días": 1, "dias": 1, "día": 1,
    "semana": 7, "semanas": 7,
    "mes": 30, "meses": 30,
    "año": 365, "años": 365, "ano": 365, "anos": 365,
}


def extraer_plazo_dias(texto: str) -> Optional[int]:
    """Normaliza cualquier expresión de plazo a un número de días."""
    match = PLAZO_REGEX.search(texto.lower())
    if not match:
        return None
    cantidad = int(match.group(1))
    unidad = match.group(2)
    for clave, factor in _FACTOR_A_DIAS.items():
        if unidad.startswith(clave[:3]):
            return cantidad * factor
    return None


# ---------------------------------------------------------------------------
# 7. UTILIDADES DE DETECCIÓN GENERAL (apoyo al NLP engine)
# ---------------------------------------------------------------------------

# Literales SIEMPRE sin tilde: se matchean contra `normalizar(texto)`, que ya
# le quitó los diacríticos al texto del usuario. No dupliques el manejo de
# tildes aquí con character classes tipo [ií] — esa fue justamente la
# inconsistencia (una regla de acentos en normalizar(), otra distinta en la
# regex) que causaba que el router escalara a IA mensajes bien escritos.
SALUDO_REGEX = re.compile(
    r"^\s*(hola|buenas|buenos\s*dias|buenas\s*tardes|buenas\s*noches|"
    r"que\s*tal|hey|saludos)\b"
)

DESPEDIDA_REGEX = re.compile(
    r"\b(gracias|chao|chau|adios|hasta\s*luego|nos\s*vemos|bye)\b"
)

AFIRMACION_REGEX = re.compile(r"^\s*(si|claro|correcto|exacto|asi\s*es|de\s*una|dale|ok|vale)\b")
NEGACION_REGEX = re.compile(r"^\s*(no|nel|para\s*nada|negativo)\b")


def es_saludo(texto: str) -> bool:
    return bool(SALUDO_REGEX.search(normalizar(texto)))


def es_despedida(texto: str) -> bool:
    return bool(DESPEDIDA_REGEX.search(normalizar(texto)))


def es_afirmacion(texto: str) -> bool:
    return bool(AFIRMACION_REGEX.match(normalizar(texto)))


def es_negacion(texto: str) -> bool:
    return bool(NEGACION_REGEX.match(normalizar(texto)))


# Las direcciones colombianas no siguen un formato único (urbana: "Cra 9 #
# 4-35"; rural: "Vereda La Playa, finca El Roble"), así que no se exige un
# patrón exacto. Se acepta si trae una pista clara de dirección (tipo de
# vía, barrio/vereda, "#", "4-35"), o si es una referencia de 3+ palabras
# que no sea un plazo ("2 meses" no es una dirección). Lo dudoso se repregunta
# y, tras 2 intentos, se salta con gracia como cualquier campo de Fase 3.
LONGITUD_MAXIMA_DIRECCION = 255  # = ProjectInquiry.direccion
SIN_DIRECCION_REGEX = re.compile(
    r"^\s*(ni idea|nose|no se|no sabria|no recuerdo|no tengo|despues|luego|mas tarde|"
    r"ninguna?|nada|prefiero no)\b"
)
PISTA_DIRECCION_REGEX = re.compile(
    r"#|\d+\s*[-–]\s*\d+|\b(calle|cl|cll|carrera|cra|kra|kr|cr|diagonal|dg|transversal|tv|"
    r"avenida|av|autopista|via|manzana|mz|casa|lote|barrio|br|vereda|vda|finca|"
    r"corregimiento|km|kilometro|sector|conjunto|edificio|torre|apto|apartamento|"
    r"urbanizacion|urb|bloque|piso|local|frente|al lado|cerca|esquina|parque|iglesia)\b"
)
PLAZO_EN_VEZ_DE_DIRECCION_REGEX = re.compile(r"\b(dia|dias|semana|semanas|mes|meses|ano|anos)\b")


def extraer_direccion(texto: str) -> Optional[str]:
    texto = re.sub(r"\s+", " ", (texto or "").strip())
    normalizado = normalizar(texto)
    if (
        len(texto) < 6
        or es_negacion(texto)
        or SIN_DIRECCION_REGEX.match(normalizado)
        or not re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", texto)
    ):
        return None
    if PISTA_DIRECCION_REGEX.search(normalizado):
        return texto[:LONGITUD_MAXIMA_DIRECCION]
    if len(texto.split()) >= 3 and not PLAZO_EN_VEZ_DE_DIRECCION_REGEX.search(normalizado):
        return texto[:LONGITUD_MAXIMA_DIRECCION]
    return None


# ---------------------------------------------------------------------------
# 8. DETECCIÓN DE URGENCIA (bandera interna, no cambia el flujo del cliente)
# ---------------------------------------------------------------------------

URGENCIA_CRITICA = "CRÍTICA"
URGENCIA_NORMAL = "NORMAL"

# Comparados contra `normalizar(texto)` (sin tildes/mayúsculas), por eso las
# entradas van sin tilde ("dano" en vez de "daño"). Lista determinística
# (ni LLM ni RAG): solo sirve para que el equipo de p8 priorice al revisar
# `ProjectInquiry` (ver `conversation_manager._avanzar_contacto`, campo
# "observaciones"). Se dejaron fuera términos demasiado genéricos que
# generarían falsos positivos obvios en un chat de remodelación normal
# (ej. "riesgo" o "humedad" solos aparecen en descripciones rutinarias, no
# solo en emergencias) — si aparecen nuevos falsos positivos en producción,
# ajustar aquí.
URGENCIA_PALABRAS_CLAVE = [
    "gotea", "goteando", "gotera",
    "fuga", "fuga de agua",
    "grieta", "rajadura", "fisura",
    "roto", "rota", "quebrado", "quebrada",
    "mojado", "mojada",
    "peligro", "peligroso",
    "no funciona", "no sirve",
    "dano", "danado", "danada",
    "accidente", "emergencia", "urgente", "urgencia",
]

URGENCIA_REGEX = re.compile(
    r"\b(" + "|".join(re.escape(p) for p in URGENCIA_PALABRAS_CLAVE) + r")\b"
)


def detectar_urgencia(texto: str) -> str:
    """Escanea `texto` (típicamente el campo "observaciones") en busca de
    palabras clave de urgencia crítica. Devuelve únicamente `URGENCIA_CRITICA`
    o `URGENCIA_NORMAL` — sin niveles intermedios, no hace falta más
    granularidad para que el equipo priorice al revisar solicitudes."""
    if URGENCIA_REGEX.search(normalizar(texto)):
        return URGENCIA_CRITICA
    return URGENCIA_NORMAL


# ---------------------------------------------------------------------------
# 8b. CORRECCIÓN DE UN DATO YA DADO (Fase 3)
# ---------------------------------------------------------------------------
# Literales sin tilde: se comparan contra `normalizar(texto)`. "cambiar",
# "no existe" o "está mal" SOLOS no son corrección ("quiero cambiar el piso"
# es una observación válida): hace falta una frase de error explícita o
# "cambiar/corregir el|mi <campo>" con un campo real.
PREFIJO_CORREGIR = "__corregir__"

# Palabra con la que el cliente nombra un campo -> nombre interno del campo.
PALABRAS_CAMPO = {
    "municipio": "ubicacion_municipio", "ciudad": "ubicacion_municipio", "pueblo": "ubicacion_municipio",
    "zona": "ubicacion_zona", "perfil": "perfil",
    "direccion": "direccion", "ubicacion": "ubicacion", "punto": "ubicacion",
    "referencia": "referencia",
    "area": "area_m2", "metros": "area_m2", "medidas": "area_m2", "medida": "area_m2",
    "plazo": "plazo_dias", "tiempo": "plazo_dias",
    "observacion": "observaciones", "observaciones": "observaciones", "detalle": "observaciones",
    "detalles": "observaciones",
    "nombre": "nombre",
    "celular": "celular", "telefono": "celular", "numero": "celular",
    "correo": "email", "email": "email", "mail": "email",
}

FRASE_CORRECCION_REGEX = re.compile(
    r"\b(me equivoque|me equivoco|me confundi|escribi mal|lo escribi mal|lo puse mal|puse mal|"
    r"quiero corregir|necesito corregir|deseo corregir|ese no es|esa no es|eso no es)\b"
)
# "cambiar el municipio", "corregir mi correo", "modificar la dirección"...
CORREGIR_CAMPO_REGEX = re.compile(
    r"\b(?:cambiar|cambiarle|corregir|modificar|editar)\s+(?:el|la|los|las|mi|mis)\s+(\w+)"
)
# "me equivoqué en el municipio", "escribí mal el correo"...
ERROR_EN_CAMPO_REGEX = re.compile(
    r"\b(?:me equivoque|me confundi|escribi mal|puse mal|quiero corregir|necesito corregir)"
    r"\s+(?:en|de|con)?\s*(?:el|la|los|las|mi|mis)?\s*(\w+)"
)


PERFILES = ("propietario", "profesional", "empresa", "explorando")
_PERFIL_REGEX = (
    ("explorando", re.compile(r"\b(explorando|solo (estoy )?(mirando|averiguando|curioseando)|curiosidad)\b")),
    ("empresa", re.compile(r"\b(empresa|entidad|institucion|colegio|conjunto|alcaldia|negocio|compania)\b")),
    ("profesional", re.compile(r"\b(maestro|profesional|ingeniero|ingeniera|arquitecto|arquitecta|"
                               r"contratista|constructor|constructora)\b")),
    ("propietario", re.compile(r"\b(propietari[oa]|duen[oa]|mi casa|mi apartamento|mi local|mi finca)\b")),
)


def extraer_perfil(texto: str) -> Optional[str]:
    """Valor del botón o una forma escrita reconocible del perfil."""
    normalizado = normalizar(texto)
    if normalizado in PERFILES:
        return normalizado
    for perfil, regex in _PERFIL_REGEX:
        if regex.search(normalizado):
            return perfil
    return None


def detectar_correccion(texto: str) -> Optional[str]:
    """None si el mensaje NO pide corregir un dato. Si lo pide, devuelve el
    nombre interno del campo cuando lo nombra ("cambiar mi correo" ->
    "email"), o "" cuando no dice cuál ("me equivoqué")."""
    valor = (texto or "").strip()
    if valor.startswith(PREFIJO_CORREGIR):
        return valor[len(PREFIJO_CORREGIR):]
    normalizado = normalizar(valor)
    for regex in (CORREGIR_CAMPO_REGEX, ERROR_EN_CAMPO_REGEX):
        match = regex.search(normalizado)
        if match and match.group(1) in PALABRAS_CAMPO:
            return PALABRAS_CAMPO[match.group(1)]
    if FRASE_CORRECCION_REGEX.search(normalizado):
        return ""
    return None


def es_frase_correccion(texto: str) -> bool:
    return detectar_correccion(texto) is not None


# ---------------------------------------------------------------------------
# 9. Contenedor de resultado de validación (usado por conversation_manager)
# ---------------------------------------------------------------------------

@dataclass
class ResultadoValidacion:
    valido: bool
    valor_normalizado: Optional[object] = None
    mensaje_error: Optional[str] = None


def validar_y_normalizar(campo: str, texto: str) -> ResultadoValidacion:
    """
    Punto de entrada único usado por el motor de conversación para
    validar cualquier campo de la entrevista sin que éste conozca los
    detalles de cada regex.
    """
    texto = (texto or "").strip()

    # Una frase de corrección ("me equivoqué", "ese no es") nunca es el
    # valor de un campo de texto libre (ver `detectar_correccion`).
    if campo in ("ubicacion_municipio", "direccion", "observaciones", "referencia") and es_frase_correccion(texto):
        return ResultadoValidacion(False, mensaje_error="¿Qué dato quieres corregir?")

    if campo == "nombre":
        if validar_nombre(texto):
            return ResultadoValidacion(True, normalizar_nombre(texto))
        return ResultadoValidacion(
            False,
            mensaje_error="¿Me regalas tu nombre completo? Con nombre y apellido me "
                          "sirve, por ejemplo: Juan Pérez.",
        )

    if campo == "celular":
        valor = extraer_celular(texto)
        if valor:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="Creo que ese número no me cuadra como celular. ¿Me lo "
                          "confirmas? Por ejemplo: 3001234567 o +57 300 123 4567.",
        )

    if campo == "email":
        if validar_email(texto):
            return ResultadoValidacion(True, texto.lower())
        return ResultadoValidacion(
            False,
            mensaje_error="Ese correo no me está cargando bien, ¿me confirmas cómo "
                          "se escribe? Por ejemplo: nombre@correo.com.",
        )

    if campo == "tipo_proyecto":
        valor = extraer_tipo_proyecto(texto)
        if valor and valor != "otro":
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="¿Tu proyecto es una obra nueva (construcción desde cero) "
                          "o una remodelación de algo existente?",
        )

    if campo == "area_m2":
        valor = extraer_area_m2(texto)
        if valor is not None:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="¿Me confirmas las medidas aproximadas del espacio? "
                          "Puede ser algo como '45 m²' o un estimado.",
        )

    if campo == "presupuesto":
        valor = extraer_presupuesto(texto)
        if valor is not None:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="¿Cuál es tu presupuesto estimado? Puedes responder "
                          "por ejemplo '15 millones' o '$15.000.000'.",
        )

    # Perfil del cliente: se elige con botones; también se reconoce escrito.
    if campo == "perfil":
        valor = extraer_perfil(texto)
        if valor:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="Elige la opción que mejor te describa en los botones de abajo.",
        )

    if campo == "plazo_dias":
        valor = extraer_plazo_dias(texto)
        if valor is not None:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="¿En cuánto tiempo esperas tener listo el proyecto? "
                          "Ej: '2 meses', '15 días'.",
        )

    # "observaciones" es la última pregunta de cierre del árbol ("¿algo más
    # que debamos saber?"): un "no"/"ninguna" es una respuesta completa y
    # válida, no debe rechazarse pidiendo que "cuente más".
    if campo == "observaciones":
        if not texto or es_negacion(texto):
            return ResultadoValidacion(True, "")
        if len(texto) >= 3:
            return ResultadoValidacion(True, texto)
        return ResultadoValidacion(
            False,
            mensaje_error="Cuéntame un poco más — con un par de palabras me hago una "
                          "idea mejor.",
        )

    # "referencia" (para llegar): texto libre como "observaciones"; "no" es
    # una respuesta válida. Máximo = ProjectInquiry.referencia.
    if campo == "referencia":
        if not texto or es_negacion(texto):
            return ResultadoValidacion(True, "")
        if len(texto) >= 3:
            return ResultadoValidacion(True, texto[:255])
        return ResultadoValidacion(
            False,
            mensaje_error="¿Me das una referencia un poco más completa? Por ejemplo: "
                          "'frente a la tienda La Esquina'. Si no hace falta, escribe 'no'.",
        )

    # Solo un municipio ÚNICO del catálogo DIVIPOLA es válido; el valor es
    # el dict {ubicacion_municipio, municipio_codigo, departamento}. Los
    # casos ambiguo/parecido/inexistente (botones, "¿Quisiste decir...?",
    # selector) los maneja `conversation_manager` con `municipios.resolver`.
    if campo == "ubicacion_municipio":
        resultado = municipios.resolver(texto)
        if resultado.estado == "exacto":
            return ResultadoValidacion(True, municipios.datos_para_ficha(resultado.codigos[0]))
        return ResultadoValidacion(
            False,
            mensaje_error="¿En qué ciudad o municipio se realizaría el proyecto?",
        )

    if campo == "direccion":
        valor = extraer_direccion(texto)
        if valor:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="Necesito la dirección completa para que el equipo pueda llegar a "
                          "la visita. Por ejemplo: 'Carrera 9 # 4-35, barrio Valencia' o, en "
                          "zona rural, 'Vereda La Playa, finca El Roble'.",
        )

    if campo == "ubicacion_zona":
        valor = extraer_zona(texto)
        if valor:
            return ResultadoValidacion(True, valor)
        return ResultadoValidacion(
            False,
            mensaje_error="¿Me confirmas si esa zona es urbana o rural?",
        )

    return ResultadoValidacion(False, mensaje_error="Campo desconocido.")

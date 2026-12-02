# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/calificacion.py
# -----------------------------------------------------------------------------
# PRIORIDAD interna de una solicitud (puntaje 1-100 y nivel). Función pura.
# - Pesos: PESOS (la suma de máximos debe dar 100; lo prueba test_calificacion).
# - Niveles: NIVELES. Textos del panel: ETIQUETAS_CATEGORIA / motivos.
# El cliente NUNCA ve el puntaje. Probar: python manage.py test apps.chatbot.test_calificacion
# =============================================================================
"""
calificacion.py
===============
Perfilamiento medible de una solicitud: prioridad INTERNA de atención para
el equipo de p8. Función pura y determinística (sin LLM, sin red, sin
Django): mismas entradas -> mismo puntaje, y cada punto queda explicado en
el desglose para poder contarle al cliente cómo se calculó su prioridad.

El cliente nunca ve el puntaje. No usa municipio, zona, distancia ni
presupuesto: la prioridad no depende de dónde vive ni de cuánto puede pagar.
"""

from typing import Optional

# Única fuente de los pesos. La suma de los máximos es 100.
PESOS = {
    "intencion": {  # máx. 25: cuenta solo el paso más avanzado
        "eligio_servicio": 10,
        "llego_a_contacto": 15,
        "eligio_franja": 25,
    },
    "definicion": {  # máx. 20: se suman
        "servicio": 8,
        "area": 5,
        "plazo": 3,
        "detalles": 4,
    },
    "urgencia": {  # máx. 15: urgente o plazo en días
        "urgente_o_hasta_30_dias": 15,
        "de_31_a_90_dias": 10,
        "de_91_a_180_dias": 5,
    },
    "datos": {  # máx. 15: se suman
        "punto_en_mapa": 8,
        "celular": 4,
        "correo": 3,
    },
    "perfil": {  # máx. 15. INFERIDO de la conversación (ya no se pregunta)
        "profesional": 15,
        "empresa": 15,
        "propietario": 10,
        # Llegó a dejar sus datos sin dar señales de perfil: valor neutro,
        # igual que "propietario" (la respuesta típica cuando se preguntaba).
        "sin_senales": 10,
        "explorando": 0,
    },
    "relacion": {  # máx. 10: por celular o correo, sin contar la solicitud actual
        "cotizacion_aprobada": 10,
        "solicitud_anterior": 5,
    },
}

MAXIMOS = {categoria: max(pesos.values()) if categoria in ("intencion", "urgencia", "perfil", "relacion")
           else sum(pesos.values()) for categoria, pesos in PESOS.items()}

# (puntaje mínimo, nivel), de mayor a menor.
NIVELES = ((76, "Prioritario"), (51, "Calificado"), (26, "Explorador"), (1, "Curioso"))

ETIQUETAS_CATEGORIA = {
    "intencion": "Intención", "definicion": "Definición del proyecto", "urgencia": "Urgencia",
    "datos": "Datos de contacto y ubicación", "perfil": "Perfil", "relacion": "Relación con p8",
}


def nivel_de(puntaje: int) -> str:
    for minimo, nivel in NIVELES:
        if puntaje >= minimo:
            return nivel
    return "Curioso"


def _urgencia(urgente: bool, plazo_dias: Optional[int]) -> tuple[int, str]:
    pesos = PESOS["urgencia"]
    if urgente:
        return pesos["urgente_o_hasta_30_dias"], "describió una situación urgente"
    if plazo_dias is None:
        return 0, "sin plazo indicado"
    if plazo_dias <= 30:
        return pesos["urgente_o_hasta_30_dias"], f"plazo de {plazo_dias} días (hasta 30)"
    if plazo_dias <= 90:
        return pesos["de_31_a_90_dias"], f"plazo de {plazo_dias} días (31 a 90)"
    if plazo_dias <= 180:
        return pesos["de_91_a_180_dias"], f"plazo de {plazo_dias} días (91 a 180)"
    return 0, f"plazo de {plazo_dias} días (más de 180)"


def calificar(datos: dict) -> tuple[int, str, dict]:
    """`datos` (todas las claves son opcionales):
        eligio_servicio, llego_a_contacto, eligio_franja (bool)
        area (bool), plazo_dias (int | None), detalles (bool), urgente (bool)
        punto_en_mapa, celular, correo (bool)
        perfil ("propietario" | "profesional" | "empresa" | "explorando" | None)
        relacion ("cotizacion_aprobada" | "solicitud_anterior" | None)
    Devuelve (puntaje 1-100, nivel, desglose). El desglose tiene, por
    categoría: puntos, máximo y los motivos en texto legible."""
    desglose = {}

    def anotar(categoria: str, puntos: int, motivos: list) -> None:
        desglose[categoria] = {"puntos": puntos, "maximo": MAXIMOS[categoria], "motivos": motivos}

    p = PESOS["intencion"]
    if datos.get("eligio_franja"):
        anotar("intencion", p["eligio_franja"], ["eligió una franja para la visita técnica"])
    elif datos.get("llego_a_contacto"):
        anotar("intencion", p["llego_a_contacto"], ["llegó a dejar sus datos para la visita"])
    elif datos.get("eligio_servicio"):
        anotar("intencion", p["eligio_servicio"], ["eligió un servicio"])
    else:
        anotar("intencion", 0, ["todavía no eligió un servicio"])

    p = PESOS["definicion"]
    puntos, motivos = 0, []
    for clave, motivo in (("servicio", "servicio definido"), ("area", "área o medidas indicadas"),
                          ("plazo", "plazo indicado"), ("detalles", "detalles u observaciones")):
        presente = datos.get("eligio_servicio") if clave == "servicio" else (
            datos.get("plazo_dias") is not None if clave == "plazo" else datos.get(clave))
        if presente:
            puntos += p[clave]
            motivos.append(motivo)
    anotar("definicion", puntos, motivos or ["sin datos del proyecto todavía"])

    puntos, motivo = _urgencia(bool(datos.get("urgente")), datos.get("plazo_dias"))
    anotar("urgencia", puntos, [motivo])

    p = PESOS["datos"]
    puntos, motivos = 0, []
    for clave, motivo in (("punto_en_mapa", "marcó el punto en el mapa"), ("celular", "dejó su celular"),
                          ("correo", "dejó su correo")):
        if datos.get(clave):
            puntos += p[clave]
            motivos.append(motivo)
    anotar("datos", puntos, motivos or ["sin datos de contacto todavía"])

    perfil = datos.get("perfil")
    etiquetas_perfil = {"propietario": "propietario", "profesional": "maestro de obra o profesional",
                        "empresa": "empresa o entidad", "explorando": "solo está explorando",
                        "sin_senales": "sin señales de perfil en la conversación (valor neutro)"}
    anotar("perfil", PESOS["perfil"].get(perfil, 0),
           [etiquetas_perfil.get(perfil, "perfil no indicado")])

    relacion = datos.get("relacion")
    motivos_relacion = {"cotizacion_aprobada": "tiene una cotización aprobada anterior",
                        "solicitud_anterior": "tiene una solicitud anterior"}
    anotar("relacion", PESOS["relacion"].get(relacion, 0),
           [motivos_relacion.get(relacion, "sin solicitudes anteriores")])

    total = sum(c["puntos"] for c in desglose.values())
    puntaje = max(1, min(100, total))
    return puntaje, nivel_de(puntaje), desglose


def explicar(desglose: dict) -> list:
    """Líneas legibles para el panel (y para explicarle al cliente):
    [{"categoria", "puntos", "maximo", "motivos"}] en el orden de PESOS."""
    return [
        {"categoria": ETIQUETAS_CATEGORIA.get(clave, clave), **desglose[clave]}
        for clave in PESOS if clave in (desglose or {})
    ]

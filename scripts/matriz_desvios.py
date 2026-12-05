# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/matriz_desvios.py
# -----------------------------------------------------------------------------
# Matriz de desvíos: en cada paso de la toma de datos, el cliente se sale del
# guion (pregunta por la empresa, pregunta para qué es el dato, pregunta el
# precio, se queja, dice "ya te dije", dice "no sé", corrige un dato o cambia
# de tema). Frases PROPIAS (no copiadas de las conversaciones de evidencia),
# con errores de tipeo; 3 o más por celda.
# - RUTAS: mensajes (clics y datos) para llegar a cada paso.
# - MATRIZ[paso][tipo]: las variantes.
# - ESPERADO[(paso, tipo)]: "mismo_paso", "avanza" o "corrige".
# - salida_simulada(paso, tipo): lo que respondería un modelo que entendió
#   bien (para las pruebas: el control lo hace el código).
# La usan apps/chatbot/test_matriz_desvios.py (modelo simulado) y
# scripts/evaluar_modelo.py (modelo real, lo ejecuta el dueño del proyecto).
# =============================================================================
"""Matriz de desvíos por paso para probar el entendimiento por modelo."""

import json

DIRECCION = "Carrera 9 # 4-35, barrio Valencia"
# Entra a la cotización por una ruta real (pedir un asesor ya no abre la
# cotización: abre el contacto con una persona, docs/orden_decision_turno.md).
_BASE = ["quiero cotizar", "plomeria_electricidad", "13a", "__seguimos__", "__ir_cotizacion__"]
RUTAS = {
    "autorizacion": _BASE,
    "ubicacion": _BASE + ["__acepto_datos__"],
    "zona": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán"],
    "referencia": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION],
    "area": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no"],
    "plazo": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "20 m2"],
    "nombre": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "20 m2",
                       "2 meses", "no"],
    "celular": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "20 m2",
                        "2 meses", "no", "Ana Torres"],
    "correo": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "20 m2",
                       "2 meses", "no", "Ana Torres", "3109876543"],
    "resumen": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "20 m2",
                        "2 meses", "no", "Ana Torres", "3109876543", "ana.torres@correo.com",
                        "__perfil__propietario_vivienda"],
    "agenda": _BASE + ["__acepto_datos__", "__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "20 m2",
                       "2 meses", "no", "Ana Torres", "3109876543", "ana.torres@correo.com",
                       "__perfil__propietario_vivienda", "__confirmar_resumen__"],
}
PASOS = list(RUTAS)
TIPOS = ["pregunta_empresa", "por_que_dato", "precio", "queja", "ya_te_dije", "no_se", "correccion",
         "cambio_de_tema"]

# Cómo nombra el cliente el dato de cada paso (para las variantes).
_DATO = {
    "autorizacion": ("lo de los datos", "esa autorizasion", "eso de aceptar"),
    "ubicacion": ("el mapa", "la ubicasion", "el punto ese"),
    "zona": ("la zona", "lo de urbana o rural", "eso de la zona"),
    "referencia": ("la referensia", "una referencia", "como llegar"),
    "area": ("las medidas", "los metros", "el tamaño"),
    "plazo": ("el tiempo", "para cuando", "el plazo"),
    "nombre": ("mi nombre", "mi nombre completo", "el apellido"),
    "celular": ("mi celular", "el numero", "mi telefono"),
    "correo": ("el correo", "mi email", "un correo"),
    "resumen": ("esos datos", "todo eso", "el resumen"),
    "agenda": ("la cita", "el dia de la visita", "la hora"),
}
_EMPRESA = (
    "y ustedes hace cuanto trabajan en esto", "ustedes tambien van a otros municipios?",
    "q empresa es esta, son de aqui de popayan?", "ustedes hacen obras grandes o solo arreglos?",
    "tienen maestros propios o subcontratan", "de donde son ustedes",
)
_PRECIO = (
    "cuanto me va a costar mas o menos", "y eso q precio tiene?", "me dices el valor aprox antes de seguir",
    "cuanto cobran por eso", "es muy caro?", "dame un precio aunque sea por enzima",
)
_QUEJA = (
    "esto es muy enredado", "que fastidio tanta preguntadera", "no me gusta este chat, es lentisimo",
    "uff cuanta vuelta para algo tan simple", "me estoy aburriendo con tanta cosa", "esto no me sirve pa nada",
)
_YA = (
    "ya te lo avia dicho", "eso ya lo escribi arriva", "otra ves lo mismo? ya conteste",
    "te lo dije hace rato", "ya respondi eso", "cuantas veces te lo tengo que decir",
)
_TEMA = (
    ("y tambien quiero pintar la fachada", "pintar la fachada"),
    ("otra cosa, tambien necesito arreglar una gotera", "arreglar una gotera"),
    ("aprovecho y pregunto por cambiar el piso de la cosina", "cambiar el piso de la cocina"),
    ("ah y tambien tengo un problema de umedad en el patio", "solucionar la humedad del patio"),
    ("de paso quiero arreglar las canaletas", "arreglar las canaletas"),
    ("tambien me interesa poner un lavadero nuevo", "instalar un lavadero nuevo"),
)
# Qué dato se corrige en cada paso (uno que ya se dio antes de ese paso).
_CORRIGE = {
    "autorizacion": (None, ("me equivoque, no era eso", "espera borra lo anterior", "no no, corrijo")),
    "ubicacion": (None, ("me equivoque en algo de antes", "espera q corrijo", "eso q te dije antes estaba mal")),
    "zona": ("ubicacion_municipio", ("me equivoque de municipio", "el municipio no es ese, lo escribi mal",
                                     "corrijo la ciudad, era otra")),
    "referencia": ("direccion", ("la direccion la escribi mal", "me equivoque en la direcion",
                                 "espera, la direccion no era esa")),
    "area": ("direccion", ("corrijo la direccion porfa", "puse mal la direcion", "la direccion esta mal escrita")),
    "plazo": ("area_m2", ("me equivoque en las medidas", "los metros no eran esos", "corrijo el area, era mas")),
    "nombre": ("plazo_dias", ("el tiempo q te di estaba mal", "me equivoque en el plazo", "corrijo el plazo")),
    "celular": ("nombre", ("escribi mal mi nombre", "mi apellido quedo mal", "corrijo el nombre porfa")),
    "correo": ("celular", ("di mal mi numero", "el celular quedo mal escrito", "me equivoque en el telefono")),
    "resumen": ("email", ("el correo esta mal", "me equivoque en el email", "corrijo mi correo")),
    "agenda": ("celular", ("antes de agendar, corrijo el celular", "el numero quedo mal", "puse mal el cel")),
}


def _rotar(pool: tuple, i: int, n: int = 3) -> list:
    return [pool[(i + k) % len(pool)] for k in range(n)]


def _construir() -> dict:
    matriz = {}
    for i, paso in enumerate(PASOS):
        d = _DATO[paso]
        matriz[paso] = {
            "pregunta_empresa": _rotar(_EMPRESA, i),
            "por_que_dato": [f"pa q necesitan {d[0]}", f"y {d[1]} para que lo quieren?", f"porq me piden {d[2]}"],
            "precio": _rotar(_PRECIO, i),
            "queja": _rotar(_QUEJA, i),
            "ya_te_dije": _rotar(_YA, i),
            "no_se": [f"no se {d[0]}", f"ni idea de {d[1]}", f"no tengo claro {d[2]} la verdad"],
            "correccion": list(_CORRIGE[paso][1]),
            "cambio_de_tema": [t for t, _ in _rotar(_TEMA, i)],
        }
    return matriz


MATRIZ = _construir()
_TRABAJO = dict(_TEMA)

# Lo que debe pasar (decide el código, no el modelo).
ESPERADO = {}
for _paso in PASOS:
    for _tipo in TIPOS:
        ESPERADO[(_paso, _tipo)] = "mismo_paso"
    if _paso in ("referencia", "area", "plazo"):
        ESPERADO[(_paso, "no_se")] = "avanza"
        ESPERADO[(_paso, "ya_te_dije")] = "avanza"
    if _CORRIGE[_paso][0]:
        ESPERADO[(_paso, "correccion")] = "corrige"

_INTENCION = {
    "pregunta_empresa": "pregunta_empresa", "por_que_dato": "por_que_dato", "precio": "pregunta_precio",
    "queja": "queja", "ya_te_dije": "ya_lo_dije", "no_se": "no_se", "correccion": "corregir_dato",
    "cambio_de_tema": "cambiar_tema",
}
_FRASE = {
    "pregunta_empresa": "Somos una empresa de construcción y remodelación de Popayán.",
    "por_que_dato": "Ese dato nos sirve para preparar tu solicitud y la visita.",
    "precio": "El precio sale de tu cotización, según tus medidas y materiales.",
    "queja": "Tienes razón, vamos más directo.",
    "ya_te_dije": "Cierto, ya me lo habías dicho.",
    "no_se": "Tranquilo, eso se revisa en la visita.",
    "correccion": "Claro, lo corregimos.",
    "cambio_de_tema": "Listo, lo anoto en tu solicitud.",
}


def salida_simulada(paso: str, tipo: str, texto: str = "") -> str:
    """El JSON de un modelo que entendió bien el desvío."""
    accion = {"no_se": "marcar_pendiente", "ya_te_dije": "responder_y_retomar", "correccion": "corregir_campo",
              "cambio_de_tema": "aceptar_y_avanzar"}.get(tipo, "responder_y_retomar")
    campos = []
    if tipo == "no_se":
        campos = [{"area": "area_m2", "plazo": "plazo_dias"}.get(paso)] if paso in ("area", "plazo") else []
    return json.dumps({
        "intencion": _INTENCION[tipo],
        "trabajo": _TRABAJO.get(texto) if tipo == "cambio_de_tema" else None,
        "campo_corregido": _CORRIGE[paso][0] if tipo == "correccion" else None,
        "campos_desconocidos": campos,
        "respuesta": _FRASE[tipo],
        "accion": accion,
    }, ensure_ascii=False)


def celdas():
    """(paso, tipo, variante) de toda la matriz."""
    for paso in PASOS:
        for tipo in TIPOS:
            for variante in MATRIZ[paso][tipo]:
                yield paso, tipo, variante

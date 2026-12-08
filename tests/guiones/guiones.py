# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/guiones.py
# -----------------------------------------------------------------------------
# Los GUIONES DE ACEPTACIÓN del chat (docs/guiones_aceptacion.md): cada uno
# es una conversación de varios turnos con lo que se espera en CADA turno.
# Los corre tests/guiones/test_guiones.py con dos proveedores: la nube falsa
# (tests/guiones/motor.ModeloFalso) y LLM_PROVEEDOR=ninguno.
#
# Claves de un turno (todas opcionales salvo "di"):
#   di             lo que escribe el cliente (si es igual a la etiqueta de un
#                  botón del turno anterior, va como clic).
#   max_palabras   tope de palabras de la respuesta (por defecto 45 en los
#                  mensajes escritos; None = sin tope, p. ej. un paso del flujo).
#   contiene       textos que deben estar en la respuesta.
#   prohibido      textos que NO pueden estar (se suman a PROHIBIDOS_SIEMPRE).
#   botones        etiquetas exactas, en orden.
#   con_boton / sin_boton   etiquetas que deben estar / no estar.
#   origen         "reglas" (respondieron las reglas; con la nube falsa se
#                  espera "llamadas" consultas al modelo, 0 por defecto)
#                  o "nivel3" (con la nube falsa: se enrutó al modelo y se usó
#                  su frase; con «ninguno»: respuesta honesta de respaldo).
#   verificar      función (test, cliente) con aserciones de estado.
# Agregar un guion: un diccionario más en GUIONES; correr
#   python manage.py test tests.guiones
# =============================================================================
from apps.chatbot.engine import contacto_persona as cp, meta_intencion as mi
from apps.chatbot.models import AlertaConversacion, ChatSession
from apps.portal.models import ProjectInquiry

PROHIBIDOS_SIEMPRE = (
    "Te voy a conectar con nuestro asistente",  # S1: transición visible de motor
    "+573001112233",                            # número de relleno
    "Servicio por definir",
    "[ERROR",
    "Ese dato no lo tengo a la mano",           # respaldo antiguo (Parte 6)
)
E1 = cp.E1_TEXTOS[0]
CONTACTEN, CONTAR = cp.ETIQUETA_CONTACTEN, cp.ETIQUETA_CONTAR
WHATSAPP_REAL = "+573123198088"


def _estado(cliente) -> dict:
    return ChatSession.objects.get(session_id=cliente.session_id).intake_state or {}


def _capa(cliente) -> dict:
    return _estado(cliente).get("capa") or {}


def _sin_autorizacion(test, cliente):
    test.assertFalse((_estado(cliente).get("datos") or {}).get("autorizacion_datos_fecha"),
                     "no debe quedar autorización de datos")


def _contacto_abierto(test, cliente):
    paso = (_capa(cliente).get("contacto_persona") or {}).get("paso")
    test.assertNotIn(paso, ("rechazado", "cerrado"), "la conversación sigue: no es un «no acepto»")
    _sin_autorizacion(test, cliente)


def _termino_en_contacto(motivo_alerta):
    def verificar(test, cliente):
        sesion = ChatSession.objects.get(session_id=cliente.session_id)
        test.assertEqual(sesion.resultado, ChatSession.Resultado.CONTACTO, "Terminó en contacto")
        test.assertTrue(AlertaConversacion.objects.filter(sesion=sesion, tipo=motivo_alerta).exists(),
                        f"alerta {motivo_alerta}")
        test.assertFalse(ProjectInquiry.objects.filter(session=sesion).exists(), "sin solicitud de cotización")
    return verificar


def _motivo_guardado(texto):
    def verificar(test, cliente):
        test.assertEqual((_capa(cliente).get("escalera") or {}).get("motivo"), texto)
    return verificar


def _whatsapp_una_vez(test, cliente):
    veces = sum(t["reply"].count("312 319 8088") for t in cliente.turnos)
    test.assertEqual(veces, 1, "el WhatsApp sale una sola vez en la sesión")


def _respuestas_distintas(test, cliente):
    respuestas = [t["reply"] for t in cliente.turnos]
    test.assertEqual(len(respuestas), len(set(respuestas)), "cada repetición cambia la respuesta")


def _medidas_pendientes(test, cliente):
    test.assertIn("area_m2", _capa(cliente).get("pendientes") or [])


def _sin_datos_ni_rechazo(test, cliente):
    _sin_autorizacion(test, cliente)
    test.assertNotIn("respetamos tu decisión", cliente.turnos[-1]["reply"])


RUTA_AUTORIZACION_COTIZACION = [
    {"di": "quiero cotizar", "max_palabras": None, "origen": None},
    {"di": "plomeria_electricidad", "max_palabras": None, "origen": None},
    {"di": "13a", "max_palabras": None, "origen": None},
    {"di": "__seguimos__", "max_palabras": None, "origen": None},
    {"di": "__ir_cotizacion__", "max_palabras": None, "origen": None, "con_boton": ["Acepto", "No acepto"]},
]

GUIONES = [
    {
        "id": "G1", "titulo": "Persona y luego «No, ahora mismo quiero tener ese contacto aquí» (S1/S2)",
        "turnos": [
            {"di": "Quiero hablar con un asesor", "contiene": [E1], "botones": [CONTACTEN, CONTAR],
             "origen": "reglas"},
            {"di": "No, ahora mismo quiero tener ese contacto aquí",
             "contiene": ["no puedo pasarte con alguien en vivo"], "prohibido": ["WhatsApp al", "+57"],
             "con_boton": [CONTACTEN], "sin_boton": ["No acepto"], "origen": "reglas",
             "verificar": _contacto_abierto},
            {"di": "¿y ustedes trabajan los fines de semana?", "origen": "nivel3", "prohibido": ["WhatsApp al"]},
        ],
    },
    {
        "id": "G2", "titulo": "Persona → «Que me contacten» → «Acepto» → nombre → celular",
        "turnos": [
            {"di": "Quiero hablar con un asesor", "contiene": [E1], "origen": "reglas"},
            {"di": CONTACTEN, "contiene": ["¿Me autorizas?"], "botones": ["Acepto", "No acepto"], "origen": "reglas"},
            {"di": "Acepto", "contiene": ["nombre y apellido"], "origen": "reglas"},
            {"di": "Ana Gómez", "contiene": ["celular"], "origen": "reglas"},
            {"di": "3105551234", "contiene": ["te va a contactar al +573105551234"], "prohibido": ["WhatsApp"],
             "origen": "reglas", "verificar": _termino_en_contacto("pidio_persona")},
        ],
    },
    {
        "id": "G3", "titulo": "Persona → «Prefiero contarte aquí» → «quiero remodelar mi cocina»",
        "turnos": [
            {"di": "Quiero hablar con un asesor", "contiene": [E1], "origen": "reglas"},
            {"di": CONTAR, "contiene": [cp.CONTAR_TEXTO], "origen": "reglas"},
            {"di": "quiero remodelar mi cocina", "contiene": ["cocina"], "sin_boton": [CONTACTEN, CONTAR],
             "prohibido": [E1], "origen": "reglas", "verificar": _motivo_guardado("quiero remodelar mi cocina")},
            {"di": "Sí, es eso", "max_palabras": None, "sin_boton": [CONTACTEN, CONTAR], "prohibido": [E1],
             "origen": "reglas"},
        ],
    },
    {
        "id": "G4", "titulo": "Persona → «No acepto» → «entonces quiero hablar con alguien»",
        "turnos": [
            {"di": "Quiero hablar con un asesor", "contiene": [E1], "origen": "reglas"},
            {"di": CONTACTEN, "contiene": ["¿Me autorizas?"], "origen": "reglas"},
            {"di": "No acepto", "contiene": [cp.E3_TEXTO], "prohibido": ["WhatsApp"], "origen": "reglas",
             "verificar": lambda test, c: _sin_autorizacion(test, c)},
            {"di": "entonces quiero hablar con alguien", "contiene": ["por WhatsApp o llamarnos al +57 312 319 8088"],
             "con_boton": [CONTACTEN], "origen": "reglas"},
            {"di": "quiero hablar con una persona", "prohibido": ["WhatsApp"], "con_boton": [CONTACTEN],
             "origen": "reglas", "verificar": _whatsapp_una_vez},
        ],
    },
    {
        "id": "G5", "titulo": "Pide una persona tres veces seguidas",
        "turnos": [
            {"di": "quiero hablar con un asesor", "contiene": [E1], "origen": "reglas"},
            {"di": "quiero hablar con un asesor", "contiene": ["¿Me autorizas?"], "origen": "reglas"},
            {"di": "quiero hablar con un asesor", "contiene": ["¿Autorizas el tratamiento de tus datos?"],
             "botones": ["Acepto", "No acepto"], "prohibido": ["WhatsApp"], "origen": "reglas",
             "verificar": _respuestas_distintas},
        ],
    },
    {
        "id": "G6", "titulo": "Autorización de la cotización: «no, mejor otro día»",
        "turnos": RUTA_AUTORIZACION_COTIZACION + [
            {"di": "no, mejor otro día", "contiene": ["lo dejamos para otro día"], "sin_boton": ["Acepto"],
             "prohibido": ["WhatsApp"], "origen": "reglas", "verificar": _sin_datos_ni_rechazo},
        ],
    },
    {
        "id": "G7", "titulo": "Autorización: «no sé qué es eso de los datos»",
        "turnos": [
            {"di": "Quiero hablar con un asesor", "origen": "reglas"},
            {"di": CONTACTEN, "contiene": ["¿Me autorizas?"], "origen": "reglas"},
            {"di": "no sé qué es eso de los datos", "contiene": [mi.REFORMULA_AUTORIZACION],
             "prohibido": ["Ley 1581", "te pediré datos personales"], "botones": ["Acepto", "No acepto"],
             "origen": "reglas", "verificar": _contacto_abierto},
        ],
    },
    {
        "id": "G8", "titulo": "Idea «quiero remodelar mi casa» → «No, mejor la cocina»",
        "turnos": [
            {"di": "quiero remodelar mi casa", "origen": "respaldo", "llamadas": 2},
            # Empieza por «no» pero trae contenido: no es una respuesta limpia;
            # se consulta el modelo (nivel 3) y, como no ayuda, corrige el léxico.
            {"di": "No, mejor la cocina", "contiene": ["cocina"], "prohibido": ["respetamos tu decisión"],
             "con_boton": ["Mesón"], "origen": "respaldo", "llamadas": 2},
        ],
    },
    {
        "id": "G9", "titulo": "Celular dentro de una frase: «mi número es 3105551234 y gracias»",
        "turnos": [
            {"di": "Quiero hablar con un asesor", "origen": "reglas"},
            {"di": CONTACTEN, "origen": "reglas"},
            {"di": "Acepto", "origen": "reglas"},
            {"di": "Ana Gómez", "origen": "reglas"},
            {"di": "mi número es 3105551234 y gracias", "contiene": ["+573105551234"],
             "prohibido": ["no parece un celular"], "origen": "reglas",
             "verificar": _termino_en_contacto("pidio_persona")},
        ],
    },
    {
        "id": "G10", "titulo": "Reclamo a la empresa → contacto sin cotización",
        "turnos": [
            {"di": "hola", "origen": "reglas"},
            {"di": "me cobraron de más y nadie me responde", "contiene": ["Lamento"],
             "botones": [cp.ETIQUETA_SI, cp.ETIQUETA_NO], "origen": "reglas"},
            {"di": cp.ETIQUETA_SI, "contiene": ["¿Autorizas"], "origen": "reglas"},
            {"di": "Acepto", "origen": "reglas"},
            {"di": "Ana Gómez", "origen": "reglas"},
            {"di": "3105551234", "contiene": ["para atender tu reclamo"], "prohibido": ["Resumen de tu solicitud"],
             "origen": "reglas", "verificar": _termino_en_contacto("reclamo_empresa")},
        ],
    },
    {
        "id": "G11", "titulo": "«No me entiendes» dos veces",
        "turnos": [
            {"di": "quiero cotizar", "origen": None},
            {"di": "No me entiendes", "con_boton": [mi.ETIQUETA_PREFIERO_PERSONA], "prohibido": [mi.OFRECE_PERSONA_QUEJA],
             "origen": "reglas"},
            {"di": "No me entiendes", "contiene": [mi.OFRECE_PERSONA_QUEJA], "con_boton": [mi.ETIQUETA_PREFIERO_PERSONA],
             "origen": "reglas", "verificar": _respuestas_distintas},
        ],
    },
    {
        "id": "G12", "titulo": "«Cuánto cuesta una cocina» → «no sé las medidas»",
        "turnos": [
            {"di": "Cuánto cuesta una cocina", "contiene": ["cocina"], "max_palabras": 50, "origen": "respaldo",
             "llamadas": 2},
            {"di": "no sé las medidas", "contiene": [mi.NO_SE_MEDIDAS_TEXTO, "cocina"], "con_boton": ["Mesón"],
             "origen": "reglas", "verificar": _medidas_pendientes},
        ],
    },
]


# =============================================================================
# GUIONES DE CONOCIMIENTO (diciembre de 2026): preguntas sobre la empresa con
# errores de tipeo, datos aprobados y por confirmar (data/conocimiento_p8.json).
# Claves propias de cada turno (además de las de arriba):
#   dato   id de la entrada de conocimiento que corresponde (aprobada: su
#          texto debe llegar al modelo en DATOS_EMPRESA o, sin modelo, salir
#          en la respuesta; por confirmar: respaldo cálido y queda anotada).
#   via    "modelo": con modelo disponible debe ir al modelo (nivel 3);
#          "reglas": entrada limpia, sin llamar al modelo; None: no se revisa.
# Corren con nube falsa, local falso, ninguno, nube caída y local caído
# (tests/guiones/test_conocimiento.py).
# =============================================================================
from apps.chatbot.engine import idea_primero as ip  # noqa: E402

CONVERSACION_PROBLEMA = [
    {"di": "Quiero hablar con un asesor", "via": "reglas"},
    {"di": "Prefiero contarte aquí", "via": "reglas"},
    {"di": "Es que tengo una idea de obra, aún cruda y quisiera ver si ustedes me pueden prestar ese servicio",
     "via": "modelo", "idea_sin_detalle": True, "prohibido": ["pisos, paredes, pintura"]},
    {"di": "Solo prestan sus servicios en Popaán?", "via": "modelo", "dato": "cobertura_popayan"},
]

GUIONES_CONOCIMIENTO = [
    {"id": "G13", "titulo": "Cobertura con errores de tipeo (Popaán, Timbío)",
     "turnos": [
         {"di": "hola", "via": "reglas"},
         {"di": "Solo prestan sus servicios en Popaán?", "via": "modelo", "dato": "cobertura_popayan"},
         {"di": "y en Timbío tambien?", "via": "modelo", "dato": "cobertura_popayan"},
     ]},
    {"id": "G14", "titulo": "Horario de atención (por confirmar) y días de visita (aprobado)",
     "turnos": [
         {"di": "¿qué día hacen las visitas?", "via": "reglas", "dato": "horario_visita"},
         {"di": "¿hasta qué hora atienden?", "via": "modelo", "dato": "horario_atencion"},
     ]},
    {"id": "G15", "titulo": "Garantía en una frase larga",
     "turnos": [
         {"di": "y si algo sale mal despues de que terminen la obra, ustedes responden?", "via": "modelo",
          "dato": "garantia"},
     ]},
    {"id": "G16", "titulo": "Plazos de obra (por confirmar)",
     "turnos": [
         {"di": "¿cuánto se demoran normalmente?", "via": "modelo", "dato": "duracion_obra"},
     ]},
    {"id": "G17", "titulo": "Formas de pago (por confirmar)",
     "turnos": [
         {"di": "q formas de pago manejan? piden anticipo?", "via": "modelo", "dato": "formas_pago"},
     ]},
    {"id": "G18", "titulo": "Experiencia y galería",
     "turnos": [
         {"di": "¿puedo ver trabajos anteriores?", "via": "reglas", "dato": "experiencia"},
         {"di": "y han trabajado con colegios o empresas grandes de por aqui?", "via": "modelo",
          "dato": "experiencia"},
     ]},
    {"id": "G19", "titulo": "«¿Son una empresa seria?»",
     "turnos": [
         {"di": "¿son una empresa seria?", "via": "modelo", "dato": "seriedad_empresa"},
     ]},
    {"id": "G20", "titulo": "«Tengo una idea cruda…» sin catálogo",
     "turnos": [
         {"di": "Es que tengo una idea de obra, aún cruda", "via": "modelo", "idea_sin_detalle": True,
          "prohibido": ["pisos, paredes, pintura"]},
     ]},
    {"id": "G21", "titulo": "Conversación del problema completa (asesor → contarte aquí → idea → Popaán)",
     "turnos": CONVERSACION_PROBLEMA},
    {"id": "G22", "titulo": "Costo de la visita con abreviatura («x una visita»)",
     "turnos": [
         {"di": "cuanto cobran x una visita?", "via": "reglas", "dato": "visita_costo"},
     ]},
    {"id": "G23", "titulo": "Trabajo en el campo y viáticos",
     "turnos": [
         {"di": "trabajan en el campo?", "via": "modelo", "dato": "cobertura_popayan"},
         {"di": "y me cobran el transporte si es en una vereda lejos de la ciudad?", "via": "modelo",
          "dato": ("cobertura_viaticos", "cobertura_popayan", "zona_rural")},
     ]},
]
IDEA_SIN_DETALLE = ip.IDEA_SIN_DETALLE

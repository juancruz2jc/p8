# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: motor de reglas: validadores, intención, árbol y medidas.
# Correr: python manage.py test apps.chatbot.tests
# (las marcadas pytest: python -m pytest apps/chatbot/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
Pruebas del motor de reglas (regex_validators, nlp_engine,
conversation_manager) que arranca la conversación antes de escalar a la
IA. No requieren base de datos: son lógica pura de Python.
"""

import unittest
from unittest.mock import patch

from apps.chatbot.agenda_falsa import PRIMERA_FRANJA, SEGUNDA_FRANJA, AgendaFalsa
from apps.chatbot.engine import glosario
from apps.chatbot.engine.rules import regex_validators as rv
from apps.chatbot.engine.rules import servicios_catalogo as catalogo
from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion
from apps.chatbot.engine.rules.conversation_manager import (
    CAMPOS_CONTACTO, PREFIJO_AREA_EJEMPLO, SENTINEL_ACEPTO_DATOS, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS,
    ConversationManager, SesionChat,
)


# Respuesta al paso "direccion" de Fase 3.
DIRECCION = "Carrera 9 # 4-35, barrio Valencia"


def _ir_a_cotizacion(cm: ConversationManager, sesion: SesionChat) -> dict:
    """Addendum (selección de múltiples servicios): tras resolver un
    servicio, el árbol ya no pasa directo a Fase 3 — pregunta "¿más
    información o seguimos?" y luego "¿agregar otro servicio o ir a la
    cotización?". Este helper avanza esas dos preguntas con la ruta más
    corta (Seguimos -> Ir a la cotización), para los tests que solo les
    interesa un único servicio y llegar a Fase 3 como antes. Acepta la
    autorización de datos (Ley 1581), que va justo antes de Fase 3, y
    toca "No puedo usar el mapa" (camino escrito: municipio + dirección)."""
    cm.procesar_mensaje(sesion, SENTINEL_SEGUIMOS)
    cm.procesar_mensaje(sesion, SENTINEL_IR_COTIZACION)
    cm.procesar_mensaje(sesion, SENTINEL_ACEPTO_DATOS)
    # (el perfil ya no se pregunta: se infiere de la conversación)
    return cm.procesar_mensaje(sesion, "__sin_mapa__")


class TestRegexValidators(unittest.TestCase):

    def test_email_valido(self):
        self.assertTrue(rv.validar_email("juan.perez@gmail.com"))
        self.assertTrue(rv.validar_email("maria+p8@empresa.com.co"))

    def test_email_invalido(self):
        self.assertFalse(rv.validar_email("no-es-correo"))
        self.assertFalse(rv.validar_email("falta@arroba"))
        self.assertFalse(rv.validar_email("@sinusuario.com"))

    def test_celular_valido(self):
        self.assertEqual(rv.extraer_celular("3001234567"), "+573001234567")
        self.assertEqual(rv.extraer_celular("+57 300 123 4567"), "+573001234567")
        self.assertEqual(rv.extraer_celular("300-123-4567"), "+573001234567")

    def test_celular_invalido(self):
        self.assertIsNone(rv.extraer_celular("12345"))
        self.assertIsNone(rv.extraer_celular("6011234567"))  # fijo, no celular

    def test_nombre_completo(self):
        self.assertTrue(rv.validar_nombre("Juan Pérez"))
        self.assertTrue(rv.validar_nombre("María José Gómez López"))
        self.assertFalse(rv.validar_nombre("juan"))  # falta apellido
        self.assertFalse(rv.validar_nombre("Juan123"))

    def test_nombre_en_minuscula_es_valido_y_se_normaliza(self):
        # Bug reportado por el dueño de p8: un nombre válido en minúscula
        # se rechazaba solo por no empezar en mayúscula.
        self.assertTrue(rv.validar_nombre("juan perez"))
        self.assertEqual(rv.normalizar_nombre("juan perez"), "Juan Perez")
        self.assertEqual(rv.normalizar_nombre("MARIA JOSE GOMEZ"), "Maria Jose Gomez")
        self.assertEqual(rv.normalizar_nombre("juan de la torre"), "Juan de la Torre")

    def test_observaciones_acepta_negacion_corta(self):
        resultado = rv.validar_y_normalizar("observaciones", "no")
        self.assertTrue(resultado.valido)
        self.assertEqual(resultado.valor_normalizado, "")

    def test_area_m2(self):
        self.assertEqual(rv.extraer_area_m2("tengo 45 m2"), 45.0)
        self.assertEqual(rv.extraer_area_m2("son 80 metros cuadrados"), 80.0)
        self.assertEqual(rv.extraer_area_m2("32.5m2"), 32.5)
        self.assertIsNone(rv.extraer_area_m2("no tengo idea"))

    def test_presupuesto(self):
        self.assertEqual(rv.extraer_presupuesto("mi presupuesto es 15 millones"), 15_000_000)
        self.assertEqual(rv.extraer_presupuesto("tengo $50.000.000"), 50_000_000)
        self.assertEqual(rv.extraer_presupuesto("unos 800 mil pesos"), 800_000)
        self.assertIsNone(rv.extraer_presupuesto("somos 3 personas en la casa"))

    def test_presupuesto_formato_numerico_normal(self):
        # Addendum: formato que cualquier persona real escribiría al
        # responder "¿cuál es tu presupuesto?" sin usar la palabra
        # "millones" — antes solo se reconocía el formato en palabras.
        self.assertEqual(rv.extraer_presupuesto("2000000"), 2_000_000)
        self.assertEqual(rv.extraer_presupuesto("2.000.000"), 2_000_000)
        self.assertEqual(rv.extraer_presupuesto("2,000,000"), 2_000_000)
        self.assertEqual(rv.extraer_presupuesto("$2.000.000"), 2_000_000)
        self.assertEqual(rv.extraer_presupuesto("$2000000"), 2_000_000)
        self.assertEqual(rv.extraer_presupuesto("2 millones"), 2_000_000)

    def test_presupuesto_decimal_en_formato_de_palabras_no_se_trunca(self):
        # Regresión: antes se descartaba silenciosamente el decimal
        # ("2.5 millones" daba 2.000.000 en vez de 2.500.000) porque el
        # grupo de la fracción se capturaba pero nunca se usaba.
        self.assertEqual(rv.extraer_presupuesto("2.5 millones"), 2_500_000)

    def test_presupuesto_numero_corto_sin_contexto_no_se_confunde(self):
        # El umbral de 4 dígitos del formato numérico directo evita que un
        # número corto y ambiguo ("3", "15") se trate como pesos solo por
        # aparecer solo en el mensaje.
        self.assertIsNone(rv.extraer_presupuesto("15"))
        self.assertIsNone(rv.extraer_presupuesto("3"))

    def test_tipo_proyecto(self):
        self.assertEqual(rv.extraer_tipo_proyecto("quiero remodelar mi baño"), "remodelacion")
        self.assertEqual(rv.extraer_tipo_proyecto("quiero construir desde cero"), "obra_nueva")
        self.assertIsNone(rv.extraer_tipo_proyecto("hola buenas tardes"))

    def test_plazo_dias(self):
        self.assertEqual(rv.extraer_plazo_dias("en 2 meses"), 60)
        self.assertEqual(rv.extraer_plazo_dias("unos 15 dias"), 15)
        self.assertEqual(rv.extraer_plazo_dias("en 3 semanas"), 21)

    def test_zona_y_municipio(self):
        self.assertEqual(rv.extraer_zona("es zona rural"), "rural")
        self.assertEqual(rv.extraer_zona("vivo en el casco urbano"), "urbana")
        self.assertEqual(rv.extraer_municipio("el proyecto es en Cali"), "Cali")

    def test_email_longitud_maxima(self):
        correo_largo = "a" * 250 + "@x.com"  # > 254 caracteres
        self.assertFalse(rv.validar_email(correo_largo))

    def test_formatear_cop(self):
        self.assertEqual(rv.formatear_cop(15000000), "$15.000.000")
        self.assertEqual(rv.formatear_cop(800000, con_simbolo=False), "800.000")

    def test_detectar_urgencia_critica(self):
        self.assertEqual(rv.detectar_urgencia("el techo gotea desde ayer"), rv.URGENCIA_CRITICA)
        self.assertEqual(rv.detectar_urgencia("hay una fuga de agua en la cocina"), rv.URGENCIA_CRITICA)
        self.assertEqual(rv.detectar_urgencia("se ve una grieta grande en la pared"), rv.URGENCIA_CRITICA)
        self.assertEqual(rv.detectar_urgencia("el tomacorriente no funciona y da miedo"), rv.URGENCIA_CRITICA)
        self.assertEqual(rv.detectar_urgencia("Tengo un DAÑO en el techo, es peligroso"), rv.URGENCIA_CRITICA)

    def test_detectar_urgencia_normal(self):
        self.assertEqual(
            rv.detectar_urgencia("quisiera cambiar el color de la sala, sin afán"),
            rv.URGENCIA_NORMAL,
        )
        self.assertEqual(rv.detectar_urgencia(""), rv.URGENCIA_NORMAL)
        self.assertEqual(rv.detectar_urgencia("no"), rv.URGENCIA_NORMAL)


class TestNlpEngine(unittest.TestCase):

    def test_saludo(self):
        self.assertEqual(clasificar_intencion("Hola, buenas tardes").nombre, "saludo")

    def test_iniciar_entrevista(self):
        self.assertEqual(
            clasificar_intencion("quiero cotizar una remodelacion").nombre,
            "iniciar_entrevista",
        )

    def test_frases_de_intencion_de_proyecto_entran_directo_al_arbol(self):
        # Addendum: causa raíz de "quiero hacer una remodelación" escalando
        # al RAG sin necesidad — verbo de intención + categoría real del
        # árbol (mismas palabras clave de HINT_BUSQUEDA_RAG, no una lista
        # nueva) ahora arranca la entrevista directamente.
        frases = [
            "quiero hacer una remodelacion",
            "necesito una construccion",
            "quiero arreglar mi baño",
            "necesito hacer una remodelacion en mi cocina",
            "deseo una construccion nueva",
            "me gustaria hacer una remodelacion de mi casa",
        ]
        for frase in frases:
            with self.subTest(frase=frase):
                self.assertEqual(clasificar_intencion(frase).nombre, "iniciar_entrevista")

    def test_pregunta_de_precio_sigue_escalando_pese_a_mencionar_categoria(self):
        # No sobre-ajustar: mencionar una categoría SIN el verbo de
        # intención/necesidad no debe arrancar la entrevista — sigue
        # siendo "desconocido" (el RAG la responde con el precio real),
        # exactamente igual que antes de este addendum.
        intent = clasificar_intencion("cuánto cuesta cambiar la cerámica de un baño")
        self.assertEqual(intent.nombre, "desconocido")

    def test_faq_garantia(self):
        intent = clasificar_intencion("¿cuánto dura la garantía?")
        self.assertEqual(intent.nombre, "faq")
        self.assertEqual(intent.faq_id, "garantia")

    def test_pregunta_de_precio_no_matchea_faq(self):
        # Las preguntas de precio deliberadamente no tienen match en la
        # FAQ del motor de reglas: el router las escala a la IA, que
        # consulta la lista de precios completa por RAG.
        intent = clasificar_intencion("cuánto cuesta cambiar la cerámica de un baño")
        self.assertEqual(intent.nombre, "desconocido")

    def test_modo_estructurado_no_intercepta_respuesta_normal(self):
        # Esta frase, en medio de la entrevista, debe tratarse como una
        # respuesta de campo (descripción), no como pregunta sobre pisos.
        intent = clasificar_intencion(
            "quiero cambiar el piso de la cocina", modo_estructurado=True
        )
        self.assertEqual(intent.nombre, "respuesta_campo")

    def test_intencion_de_agendar_entra_al_arbol(self):
        # Incidente reportado por Juanito: "quisiera agendar una visita"
        # debe arrancar la entrevista (mismo camino que "quiero cotizar"),
        # nunca escalar al RAG — ver `_es_intencion_agendar`. Cubre formas
        # conjugadas/con pronombre clítico y "cita" como sinónimo de
        # "visita", que la versión anterior del patrón dejaba fuera.
        frases = [
            "quisiera agendar una visita",
            "quiero agendar una visita",
            "agendar cita",
            "quisiera programar una visita tecnica",
            "podrian agendarme una visita",
            "quiero que me agenden una visita",
            "agendame una visita",
            "quisiera agendarla",
            "quiero agendar eso",
            "programar una cita",
            "necesito coordinar una visita",
        ]
        for frase in frases:
            with self.subTest(frase=frase):
                self.assertEqual(clasificar_intencion(frase).nombre, "iniciar_entrevista")

    def test_verbos_ambiguos_sin_objeto_de_visita_no_disparan_agendar(self):
        # "programar"/"coordinar" son más ambiguos en español general que
        # "agendar" (programar un pago, coordinar con alguien) — solo deben
        # disparar la entrevista si aparecen cerca de un sustantivo de
        # visita/cita (o una referencia vaga a ella). Sin este límite,
        # cualquier mención de "programar" escalaría al árbol sin sentido.
        frases = [
            "cuanto cuesta programar el software de la casa inteligente",
            "quisiera coordinar con mi jefe antes de decidir",
        ]
        for frase in frases:
            with self.subTest(frase=frase):
                self.assertNotEqual(clasificar_intencion(frase).nombre, "iniciar_entrevista")


class TestDetectarCategoriaEnTexto(unittest.TestCase):
    """`servicios_catalogo.detectar_categoria_en_texto` — el detector
    compartido entre nlp_engine.py (ampliación de iniciar_entrevista) y
    router.py (sugerencia de "Quiero cotizar" desde el RAG)."""

    def test_detecta_categoria_por_palabra_clave_real(self):
        self.assertEqual(catalogo.detectar_categoria_en_texto("quiero arreglar mi baño"), "bano_cocina_integral")
        self.assertEqual(
            catalogo.detectar_categoria_en_texto("necesito cambiar la tubería de agua potable"),
            "plomeria_electricidad",
        )
        self.assertIsNone(catalogo.detectar_categoria_en_texto("quiero conocer más sobre la empresa"))

    def test_palabras_funcionales_del_hint_no_disparan_falso_positivo(self):
        # "de"/"o"/"la"... aparecen dentro de las frases de HINT_BUSQUEDA_RAG
        # (ej. "remodelación integral DE baño O cocina...") pero nunca deben
        # matchear solas — si esto fallara, prácticamente cualquier oración
        # en español "detectaría" una categoría.
        self.assertIsNone(catalogo.detectar_categoria_en_texto("de la o el para con en un una"))

    def test_pregunta_generica_sin_categoria_no_detecta_nada(self):
        self.assertIsNone(catalogo.detectar_categoria_en_texto("aceptan pagos con tarjeta de crédito"))
        self.assertIsNone(catalogo.detectar_categoria_en_texto("hacen descuentos"))

    def test_texto_vacio_no_falla(self):
        self.assertIsNone(catalogo.detectar_categoria_en_texto(""))


class TestArbolServicios(unittest.TestCase):
    """Árbol de servicios (Fase 1/2/3) — sucesor de la vieja entrevista de
    8 preguntas en texto libre (retirada en el Paso 3 del rediseño)."""

    def test_flujo_completo_con_precio_genera_ficha(self):
        # Categoría "plomería o electricidad" -> sin submenú (6 servicios)
        # -> servicio con dos niveles de precio (13a, instalación de
        # sanitario, cobro "por unidad" -> SÍ pregunta area_m2 en Fase 3,
        # ver test_area_m2_no_se_repregunta_si_ya_se_conoce_por_arbol para
        # el caso contrario) -> Fase 3 (ubicación/área/plazo/
        # observaciones/nombre/celular/correo).
        cm = ConversationManager()
        sesion = SesionChat()

        r = cm.procesar_mensaje(sesion, "quiero cotizar")
        self.assertEqual(r["estado"], "arbol")
        categoria_valores = {o["value"] for o in r["options"]}
        self.assertIn("plomeria_electricidad", categoria_valores)

        r = cm.procesar_mensaje(sesion, "plomeria_electricidad")
        self.assertEqual(r["estado"], "arbol")
        servicio_valores = {o["value"] for o in r["options"]}
        self.assertIn("13a", servicio_valores)

        r = cm.procesar_mensaje(sesion, "13a")
        self.assertEqual(r["estado"], "arbol")
        self.assertIn("60.000", r["respuesta"])  # precio_solo_mano_obra de 13a
        self.assertIn("más información", r["respuesta"].lower())

        r = _ir_a_cotizacion(cm, sesion)
        self.assertEqual(r["estado"], "contacto")

        # Popayán + urbana: caso "sin aviso" de la política de viáticos.
        pasos = [
            "Popayán", "urbana", DIRECCION, "no", "80 m2", "2 meses",
            "no",
            "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__",
        ]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)
            self.assertNotIn("tarifa fija de visita", resultado["respuesta"])

        self.assertTrue(sesion.finalizada)
        ficha = resultado["ficha_proyecto"]
        self.assertEqual(ficha["cliente_nombre"], "Ana Torres")
        self.assertEqual(ficha["cliente_email"], "ana@correo.com")
        self.assertEqual(ficha["servicio_ids"], ["13a"])
        self.assertEqual(ficha["categoria_servicio"], "plomeria_electricidad")
        self.assertTrue(ficha["roles_identificados"])  # Fase 2: interno, no se le pregunta al cliente
        self.assertFalse(ficha["cotizacion_tras_visita"])
        self.assertEqual(ficha["ubicacion_municipio"], "Popayán")
        self.assertEqual(ficha["ubicacion_zona"], "urbana")
        self.assertFalse(ficha["aplica_viaticos"])
        self.assertEqual(ficha["area_m2"], 80.0)
        self.assertNotIn("presupuesto_cliente", ficha)  # ya no se pregunta
        self.assertEqual(ficha["plazo_dias"], 60)

    def test_area_m2_no_se_repregunta_si_ya_se_conoce_por_arbol(self):
        # Servicio 3 (Reposición de repello + cerámica, cobro por m²): al
        # resolverlo, Fase 1/2 ya le preguntó el área al cliente
        # (`arbol_resultado['area_o_longitud']`) para calcular el total —
        # Fase 3 debe reutilizar ese mismo valor en vez de volver a
        # preguntarlo (a diferencia de 13a, cobro "por unidad", ver
        # test_flujo_completo_con_precio_genera_ficha).
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")  # grupo "Pisos"
        cm.procesar_mensaje(sesion, "3")  # pide área
        cm.procesar_mensaje(sesion, "30 m2")
        cm.procesar_mensaje(sesion, "con_materiales")  # resuelve el servicio
        r = _ir_a_cotizacion(cm, sesion)  # cierra Fase 1/2, entra a Fase 3
        self.assertEqual(r["estado"], "contacto")
        # La primera pregunta de Fase 3 debe ser ubicación, NO área — el
        # dato ya se tiene.
        self.assertIn("ciudad o municipio", r["respuesta"])
        self.assertEqual(sesion.datos.get("area_m2"), 30.0)

        pasos = ["Popayán", "urbana", DIRECCION, "no", "20 millones", "2 meses", "no",
                 "Martes en la tarde", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)
            self.assertNotIn("¿Cuál es el área aproximada", resultado["respuesta"])

        ficha = resultado["ficha_proyecto"]
        self.assertEqual(ficha["area_m2"], 30.0)

    def test_aviso_viaticos_otra_ciudad(self):
        # Cali + urbana: municipio distinto de Popayán -> aplica el aviso
        # de viáticos aunque la zona sea urbana.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")
        _ir_a_cotizacion(cm, sesion)

        r = cm.procesar_mensaje(sesion, "Cali")  # ubicacion_municipio
        r = cm.procesar_mensaje(sesion, "urbana")  # ubicacion_zona -> dispara el aviso
        self.assertIn("no cobramos una tarifa fija de visita", r["respuesta"])
        self.assertIn("caso a caso", r["respuesta"])

        pasos = [DIRECCION, "no", "80 m2", "20 millones", "2 meses", "no", "Cualquier día en la tarde",
                 "Carlos Ruiz", "3201234567", "carlos@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)

        ficha = resultado["ficha_proyecto"]
        self.assertEqual(ficha["ubicacion_municipio"], "Cali")
        self.assertEqual(ficha["ubicacion_zona"], "urbana")
        self.assertTrue(ficha["aplica_viaticos"])

    def test_aviso_viaticos_popayan_zona_rural(self):
        # Popayán + rural: la regla es "otra ciudad O zona rural", no solo
        # "otra ciudad" -> también debe aparecer el aviso.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")
        _ir_a_cotizacion(cm, sesion)

        cm.procesar_mensaje(sesion, "Popayán")  # ubicacion_municipio
        r = cm.procesar_mensaje(sesion, "rural")  # ubicacion_zona -> dispara el aviso
        self.assertIn("no cobramos una tarifa fija de visita", r["respuesta"])

        pasos = [DIRECCION, "no", "80 m2", "20 millones", "2 meses", "no", "Cualquier día en la tarde",
                 "Laura Gil", "3157654321", "laura@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)

        ficha = resultado["ficha_proyecto"]
        self.assertEqual(ficha["ubicacion_municipio"], "Popayán")
        self.assertEqual(ficha["ubicacion_zona"], "rural")
        self.assertTrue(ficha["aplica_viaticos"])

    def test_servicio_sin_precio_cae_en_fallback_visita_tecnica(self):
        # construccion_nueva -> grupo "estructura" -> servicio 9
        # (construcción mixta): precio null en el dato -> fallback honesto,
        # nunca un rango inventado.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "construccion_nueva")
        cm.procesar_mensaje(sesion, "estructura")
        r = cm.procesar_mensaje(sesion, "9")
        self.assertEqual(r["estado"], "arbol")
        self.assertIn("visita técnica", r["respuesta"])
        self.assertNotIn("$", r["respuesta"])

        # El resumen se muestra en el paso de autorización de datos.
        cm.procesar_mensaje(sesion, SENTINEL_SEGUIMOS)
        r = cm.procesar_mensaje(sesion, SENTINEL_IR_COTIZACION)
        self.assertIn("se cotiza en la visita técnica", r["respuesta"])
        r = cm.procesar_mensaje(sesion, SENTINEL_ACEPTO_DATOS)
        self.assertEqual(r["estado"], "contacto")

    def test_incluido_sin_costo_no_se_confunde_con_sin_dato(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "construccion_nueva")
        cm.procesar_mensaje(sesion, "cierre")
        r = cm.procesar_mensaje(sesion, "20")
        self.assertIn("no tiene costo adicional", r["respuesta"])

    def test_desambiguacion_fase2_por_texto_libre_ambiguo(self):
        # Dentro de "Pisos" (categoría pisos_paredes_pintura, grupo "1"),
        # escribir "repello" en vez de tocar un botón calza con dos
        # servicios reales (id 2 y 3) -> excepción de desambiguación.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        r = cm.procesar_mensaje(sesion, "1")  # grupo "Pisos"
        self.assertEqual(r["estado"], "arbol")

        r = cm.procesar_mensaje(sesion, "repello")
        self.assertEqual(sesion.arbol_paso, "desambiguacion")
        candidatos = {o["value"] for o in r["options"]}
        self.assertEqual({"2", "3"}, candidatos & {"2", "3"})

        r = cm.procesar_mensaje(sesion, "3")
        # Servicio 3 se cobra por m² -> pide área antes de dar precio
        # (addendum del Paso 3: cotización TOTAL, no solo tarifa unitaria).
        self.assertEqual(r["estado"], "arbol")
        self.assertEqual(sesion.arbol_paso, "area")

        r = cm.procesar_mensaje(sesion, "30")
        # Servicio 3 tiene ambos niveles de precio -> pregunta preferencia
        # antes de cerrar (addendum de preferencia de precio).
        self.assertEqual(r["estado"], "arbol")
        self.assertEqual(sesion.arbol_paso, "preferencia_precio")

        cm.procesar_mensaje(sesion, "con_materiales")
        r = _ir_a_cotizacion(cm, sesion)
        self.assertEqual(r["estado"], "contacto")

    def test_boton_ir_a_rag_preserva_punto_del_arbol_para_reanudar(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "carpinteria")

        r = cm.procesar_mensaje(sesion, "__ir_a_rag__")
        self.assertEqual(r["estado"], "ai_handoff")
        self.assertFalse(sesion.en_arbol)
        self.assertEqual(sesion.arbol_categoria, "carpinteria")  # no se perdió

        r = cm.procesar_mensaje(sesion, "quiero cotizar")
        self.assertEqual(r["estado"], "arbol")
        self.assertTrue(sesion.en_arbol)
        servicio_valores = {o["value"] for o in r["options"]}
        self.assertIn("27", servicio_valores)  # sigue en el menú de servicios de carpintería

    def test_cotizacion_total_por_area_servicio_m2_con_dos_niveles(self):
        # Addendum del Paso 3: servicios por m²/ml con precio real piden el
        # área antes de cerrar, y el total = tarifa unitaria × área.
        # Servicio 3 (Reposición de repello + cerámica): MO 45.000-60.000,
        # con materiales 80.000-110.000, por m². Área de prueba: 30 m².
        # Como tiene ambos niveles, pregunta preferencia de precio antes de
        # mostrar el total (addendum de preferencia de precio) — ver
        # `test_preferencia_precio_solo_mano_obra_muestra_solo_ese_total` y
        # `test_preferencia_precio_con_materiales_muestra_solo_ese_total`
        # para la verificación matemática de cada elección.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")  # grupo "Pisos"
        r = cm.procesar_mensaje(sesion, "3")
        self.assertEqual(sesion.arbol_paso, "area")
        self.assertIn("m²", r["respuesta"])

        r = cm.procesar_mensaje(sesion, "30 m2")
        self.assertEqual(r["estado"], "arbol")
        self.assertEqual(sesion.arbol_paso, "preferencia_precio")
        opciones = {o["value"] for o in r["options"]}
        self.assertEqual(opciones, {"solo_mano_obra", "con_materiales", "__volver__"})

        # Ambos totales quedan calculados internamente (uso interno del
        # equipo vía la ficha), independientemente de cuál elija el cliente.
        resultado = sesion.arbol_resultado
        self.assertEqual(resultado["area_o_longitud"], 30.0)
        self.assertEqual(resultado["precio_total_solo_mano_obra"], {"min": 1050000, "max": 1050000})
        self.assertEqual(resultado["precio_total_con_materiales"], {"min": 2400000, "max": 3300000})

    def test_preferencia_precio_solo_mano_obra_muestra_solo_ese_total(self):
        # Addendum de preferencia de precio: si el cliente elige "solo mano
        # de obra", el mensaje final solo debe traer ESE total, no el de
        # "con materiales" (aunque ya esté calculado internamente).
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")
        cm.procesar_mensaje(sesion, "3")
        cm.procesar_mensaje(sesion, "30 m2")

        r = cm.procesar_mensaje(sesion, "solo_mano_obra")
        self.assertEqual(r["estado"], "arbol")
        # 35.000 x 30 = 1.050.000 (tarifa de un solo valor)
        self.assertIn("1.050.000", r["respuesta"])
        self.assertNotIn("2.400.000", r["respuesta"])
        self.assertNotIn("3.300.000", r["respuesta"])

    def test_preferencia_precio_con_materiales_muestra_solo_ese_total(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")
        cm.procesar_mensaje(sesion, "3")
        cm.procesar_mensaje(sesion, "30 m2")

        r = cm.procesar_mensaje(sesion, "con_materiales")
        self.assertEqual(r["estado"], "arbol")
        # 80.000 x 30 = 2.400.000 | 110.000 x 30 = 3.300.000
        self.assertIn("2.400.000", r["respuesta"])
        self.assertIn("3.300.000", r["respuesta"])
        self.assertNotIn("1.050.000", r["respuesta"])

    def test_preferencia_precio_opcion_invalida_repregunta(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")
        cm.procesar_mensaje(sesion, "3")
        cm.procesar_mensaje(sesion, "30 m2")

        r = cm.procesar_mensaje(sesion, "no se")
        self.assertEqual(sesion.arbol_paso, "preferencia_precio")
        self.assertIn("No reconocí", r["respuesta"])

    def test_servicio_un_solo_nivel_de_precio_no_pregunta_preferencia(self):
        # 13a (instalación de sanitario) solo tiene "solo mano de obra" ->
        # nunca debe preguntar preferencia, da el único total directo, tal
        # como funcionaba antes de este addendum.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        r = cm.procesar_mensaje(sesion, "13a")
        self.assertEqual(r["estado"], "arbol")
        self.assertNotEqual(sesion.arbol_paso, "preferencia_precio")
        self.assertIn("60.000", r["respuesta"])

    def test_aviso_solo_mano_obra_aparece_en_servicios_confirmados(self):
        # Addendum: los 9 servicios confirmados contra arbol_servicios.json
        # (precio_con_materiales null porque la fuente dice "N/A") muestran
        # un aviso explicando por qué no hay segundo nivel de precio. Se
        # prueban 3 rutas distintas: con pregunta de área (m²), sin ella
        # (unidad), y desde una categoría distinta (construccion_nueva).
        aviso = "no maneja un segundo nivel de precio con materiales"

        # "1" — Levantamiento de cerámica (pisos_paredes_pintura, grupo "1", m²).
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")
        r = cm.procesar_mensaje(sesion, "1")
        self.assertEqual(sesion.arbol_paso, "area")
        r = cm.procesar_mensaje(sesion, "20 m2")
        self.assertEqual(r["estado"], "arbol")
        self.assertIn(aviso, r["respuesta"])

        # "13b" — Instalación de lavamanos (plomeria_electricidad, sin grupo, unidad).
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        r = cm.procesar_mensaje(sesion, "13b")
        self.assertEqual(r["estado"], "arbol")
        self.assertIn(aviso, r["respuesta"])

        # "2" — Descapote y limpieza del terreno (construccion_nueva, grupo "terreno", m²).
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "construccion_nueva")
        cm.procesar_mensaje(sesion, "terreno")
        r = cm.procesar_mensaje(sesion, "2")
        self.assertEqual(sesion.arbol_paso, "area")
        r = cm.procesar_mensaje(sesion, "50 m2")
        self.assertEqual(r["estado"], "arbol")
        self.assertIn(aviso, r["respuesta"])

    def test_aviso_solo_mano_obra_no_aparece_en_servicio_con_ambos_niveles(self):
        # El aviso es exclusivo de los 9 servicios confirmados: un servicio
        # con ambos niveles de precio (ej. servicio "3") nunca debe traerlo,
        # sin importar qué preferencia elija el cliente.
        aviso = "no maneja un segundo nivel de precio con materiales"
        for preferencia in ("solo_mano_obra", "con_materiales"):
            cm = ConversationManager()
            sesion = SesionChat()
            cm.procesar_mensaje(sesion, "quiero cotizar")
            cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
            cm.procesar_mensaje(sesion, "1")
            cm.procesar_mensaje(sesion, "3")
            cm.procesar_mensaje(sesion, "30 m2")
            r = cm.procesar_mensaje(sesion, preferencia)
            self.assertEqual(r["estado"], "arbol")
            self.assertNotIn(aviso, r["respuesta"])

    def test_aviso_solo_mano_obra_no_aparece_en_7c_ambiguo(self):
        # "7c" (estuco acrílico) también tiene precio_con_materiales null,
        # pero su dato es AMBIGUO (advertencia en el JSON: el parser lo
        # asignó a precio_solo_mano_obra por convención, sin distinguir
        # mano de obra vs. total) y sigue pendiente de revisión manual —
        # no debe llevar el aviso todavía.
        aviso = "no maneja un segundo nivel de precio con materiales"
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "2")  # grupo "Paredes — repello y estuco"
        cm.procesar_mensaje(sesion, "acabado_estuco")  # subgrupo "Estuco (acabado final)"
        r = cm.procesar_mensaje(sesion, "7c")
        self.assertEqual(r["estado"], "arbol")
        self.assertNotIn(aviso, r["respuesta"])

    def test_cotizacion_total_por_longitud_servicio_ml(self):
        # Servicio 11 (Cambio de tubería de agua potable): MO 18.000-28.000,
        # con materiales 35.000-55.000, por ml. Longitud de prueba: 20 ml.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        r = cm.procesar_mensaje(sesion, "11")
        self.assertEqual(sesion.arbol_paso, "area")
        self.assertIn("ml", r["respuesta"])

        r = cm.procesar_mensaje(sesion, "20")
        # Servicio 11 también tiene ambos niveles -> pregunta preferencia.
        self.assertEqual(r["estado"], "arbol")
        self.assertEqual(sesion.arbol_paso, "preferencia_precio")

        r = cm.procesar_mensaje(sesion, "solo_mano_obra")
        self.assertEqual(r["estado"], "arbol")
        # 28.000 x 20 = 560.000 (tarifa de un solo valor)
        self.assertIn("560.000", r["respuesta"])
        # 35.000 x 20 = 700.000 | 55.000 x 20 = 1.100.000 -> NO se muestran,
        # el cliente eligió solo mano de obra.
        self.assertNotIn("700.000", r["respuesta"])
        self.assertNotIn("1.100.000", r["respuesta"])

    def test_area_no_aplica_a_servicios_por_unidad_o_paquete(self):
        # 13a se cobra "por unidad" -> no debe pedir área, precio directo.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        r = cm.procesar_mensaje(sesion, "13a")
        self.assertEqual(r["estado"], "arbol")
        self.assertNotEqual(sesion.arbol_paso, "area")

    def test_cancelar_arbol(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        resultado = cm.procesar_mensaje(sesion, "cancelar")
        self.assertFalse(sesion.en_arbol)
        self.assertIn("cancel", resultado["respuesta"].lower())

    def test_observaciones_urgentes_marca_ficha_como_critica(self):
        # Addendum: "observaciones" con una palabra clave de urgencia deja
        # `urgencia_detectada = "CRÍTICA"` en la ficha final, y el bot da un
        # reconocimiento breve de tono sin cambiar el flujo del árbol.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")
        _ir_a_cotizacion(cm, sesion)
        cm.procesar_mensaje(sesion, "Popayán")
        cm.procesar_mensaje(sesion, "urbana")
        cm.procesar_mensaje(sesion, DIRECCION)
        cm.procesar_mensaje(sesion, "no")  # referencia
        cm.procesar_mensaje(sesion, "80 m2")
        cm.procesar_mensaje(sesion, "20 millones")
        cm.procesar_mensaje(sesion, "2 meses")

        r = cm.procesar_mensaje(sesion, "se rompió un tubo y hay una fuga de agua")
        self.assertIn("urgente", r["respuesta"].lower())

        pasos = ["Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)

        self.assertEqual(resultado["ficha_proyecto"]["urgencia_detectada"], rv.URGENCIA_CRITICA)

    def test_observaciones_sin_palabras_clave_marca_ficha_como_normal(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")
        _ir_a_cotizacion(cm, sesion)
        cm.procesar_mensaje(sesion, "Popayán")
        cm.procesar_mensaje(sesion, "urbana")
        cm.procesar_mensaje(sesion, DIRECCION)
        cm.procesar_mensaje(sesion, "no")  # referencia
        cm.procesar_mensaje(sesion, "80 m2")
        cm.procesar_mensaje(sesion, "20 millones")
        cm.procesar_mensaje(sesion, "2 meses")

        r = cm.procesar_mensaje(sesion, "no, nada más")
        self.assertNotIn("urgente", r["respuesta"].lower())

        pasos = ["Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)

        self.assertEqual(resultado["ficha_proyecto"]["urgencia_detectada"], rv.URGENCIA_NORMAL)

    def test_fase3_no_pide_informacion_fuera_de_alcance(self):
        # Addendum: cédula del ejecutor/contratista, certificados de
        # alturas, afiliación a ARL y términos de pago están explícitamente
        # fuera de alcance en esta etapa (ver TEMPLATE_SISTEMA en
        # chatbot_p8/src/prompts.py) — esta prueba congela que ningún campo
        # de Fase 3 los pida, para detectar una futura ampliación accidental.
        terminos_prohibidos = ["cedula", "cédula", "arl", "certificado", "pago"]
        for campo, pregunta in CAMPOS_CONTACTO:
            texto = rv.normalizar(f"{campo} {pregunta}")
            for termino in terminos_prohibidos:
                self.assertNotIn(rv.normalizar(termino), texto)

    def test_horario_de_visita_es_el_ultimo_campo(self):
        # Elegir la franja y crear la cita deben ocurrir en el mismo
        # request (así otra conversación no alcanza a tomar ese horario
        # entre medio) — ver el comentario junto a CAMPOS_CONTACTO.
        nombres_campos = [c[0] for c in CAMPOS_CONTACTO]
        self.assertEqual(nombres_campos[-1], "horario_visita")
        self.assertNotIn("preferencia_horario", nombres_campos)

    def test_sin_agenda_conectada_el_paso_de_horario_se_omite(self):
        cm = ConversationManager()
        sesion = SesionChat()
        nombres = [c[0] for c in cm._campos_contacto_efectivos(sesion)]
        self.assertNotIn("horario_visita", nombres)
        # Tras el correo va la pregunta del perfil del cliente (solo si no se
        # detectó en la conversación; ver perfiles.py).
        self.assertEqual(nombres[-2:], ["email", "perfil_cliente"])


class TestSeleccionMultipleServicios(unittest.TestCase):
    """Selección de múltiples servicios (addendum): "¿más información o
    seguimos?" y "¿agregar otro servicio o ir a la cotización?" tras
    resolver cada servicio, acumulando varios en una sola solicitud con
    Fase 3 una sola vez al final."""

    def test_tres_servicios_de_categorias_distintas_resumen_y_total(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")

        # Servicio A: "1" (pisos_paredes_pintura, grupo "1", m²), solo mano
        # de obra 20.000/m², área 10 -> total 200.000.
        cm.procesar_mensaje(sesion, "pisos_paredes_pintura")
        cm.procesar_mensaje(sesion, "1")
        cm.procesar_mensaje(sesion, "1")
        r = cm.procesar_mensaje(sesion, "10 m2")
        self.assertEqual(r["estado"], "arbol")
        self.assertEqual(sesion.arbol_paso, "mas_info")
        self.assertEqual(len(sesion.servicios_acumulados), 1)

        r = cm.procesar_mensaje(sesion, "xq")  # ni botón ni frase: "No reconocí"
        self.assertIn("No reconocí", r["respuesta"])
        # Dic-2026: escribir "seguimos" equivale a tocar el botón.
        r = cm.procesar_mensaje(sesion, "seguimos")
        self.assertEqual(sesion.arbol_paso, "agregar_servicio")
        self.assertIn("1 servicio", r["respuesta"])

        r = cm.procesar_mensaje(sesion, "__agregar_servicio__")
        self.assertEqual(r["estado"], "arbol")
        self.assertEqual(sesion.arbol_paso, "categoria")
        self.assertEqual(len(sesion.servicios_acumulados), 1)  # sigue acumulado

        # Servicio B: "13a" (plomeria_electricidad), sin grupo, por unidad,
        # solo mano de obra 60.000 (ya es el total, sin área).
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        r = cm.procesar_mensaje(sesion, "13a")
        self.assertEqual(sesion.arbol_paso, "mas_info")
        self.assertEqual(len(sesion.servicios_acumulados), 2)
        r = cm.procesar_mensaje(sesion, "__seguimos__")
        self.assertIn("2 servicios", r["respuesta"])
        cm.procesar_mensaje(sesion, "__agregar_servicio__")

        # Servicio C: "27" (carpinteria), sin grupo, m², dos niveles ->
        # pregunta preferencia; "con_materiales" 500.000-950.000/m², área 2
        # -> total 1.000.000-1.900.000.
        cm.procesar_mensaje(sesion, "carpinteria")
        r = cm.procesar_mensaje(sesion, "27")
        self.assertEqual(sesion.arbol_paso, "area")
        cm.procesar_mensaje(sesion, "2 m2")
        self.assertEqual(sesion.arbol_paso, "preferencia_precio")
        r = cm.procesar_mensaje(sesion, "con_materiales")
        self.assertEqual(sesion.arbol_paso, "mas_info")
        self.assertEqual(len(sesion.servicios_acumulados), 3)

        cm.procesar_mensaje(sesion, "__seguimos__")
        r = cm.procesar_mensaje(sesion, "__ir_cotizacion__")
        # El resumen va en el paso de autorización de datos (antes de Fase 3).
        self.assertEqual(sesion.arbol_paso, "autorizacion_datos")

        respuesta = r["respuesta"]
        self.assertIn("Resumen de tu solicitud", respuesta)
        self.assertIn("Levantamiento de cerámica", respuesta)
        self.assertIn("200.000", respuesta)
        self.assertIn("Instalación de sanitario", respuesta)
        self.assertIn("60.000", respuesta)
        self.assertIn("Closets y muebles a medida", respuesta)
        self.assertIn("1.000.000", respuesta)
        self.assertIn("1.900.000", respuesta)
        # Total: (200.000+60.000+1.000.000) - (200.000+60.000+1.900.000)
        self.assertIn("1.260.000", respuesta)
        self.assertIn("2.160.000", respuesta)
        self.assertEqual(cm.procesar_mensaje(sesion, SENTINEL_ACEPTO_DATOS)["estado"], "contacto")

        pasos = ["__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "50 m2", "2 meses", "no",
                 "Marcela Ríos", "3111234567", "marcela@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)

        ficha = resultado["ficha_proyecto"]
        self.assertEqual(ficha["servicio_ids"], ["1", "13a", "27"])
        self.assertEqual(
            ficha["categoria_servicio"],
            "pisos_paredes_pintura, plomeria_electricidad, carpinteria",
        )
        self.assertEqual(len(ficha["servicios_detalle"]), 3)
        # precio_total_solo_mano_obra suma la mano de obra de LOS 3
        # servicios, sin importar la preferencia elegida para "27" (ese
        # campo siempre guarda ambos totales por separado, uso interno):
        # A 200.000 + B 60.000 + C(mo) 240.000-400.000.
        self.assertEqual(ficha["precio_total_solo_mano_obra"], {"min": 500000, "max": 660000})
        # precio_total_con_materiales: solo "27" tiene ese campo -> 1.000.000-1.900.000.
        self.assertEqual(ficha["precio_total_con_materiales"], {"min": 1000000, "max": 1900000})
        self.assertFalse(ficha["cotizacion_tras_visita"])
        # area_m2 SÍ se pregunta (2+ servicios: no se adivina cuál área
        # "representa" el proyecto completo).
        self.assertIn("area_m2", ficha)

    def test_un_servicio_sin_precio_en_el_resumen_y_aclaracion_al_pie(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")

        # Servicio con precio: "13a".
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")
        cm.procesar_mensaje(sesion, "__seguimos__")
        cm.procesar_mensaje(sesion, "__agregar_servicio__")

        # Servicio sin precio: "9" (construcción mixta) -> fallback honesto.
        cm.procesar_mensaje(sesion, "construccion_nueva")
        cm.procesar_mensaje(sesion, "estructura")
        r = cm.procesar_mensaje(sesion, "9")
        self.assertIn("visita técnica", r["respuesta"])
        cm.procesar_mensaje(sesion, "__seguimos__")
        r = cm.procesar_mensaje(sesion, "__ir_cotizacion__")

        respuesta = r["respuesta"]
        self.assertIn("Instalación de sanitario", respuesta)
        self.assertIn("60.000", respuesta)
        self.assertIn("Construcción mixta", respuesta)
        self.assertIn("se cotiza en la visita técnica", respuesta)
        # Aclaración UNA sola vez, al pie del resumen (no por línea).
        self.assertEqual(respuesta.count("se cotizan directamente en"), 1)
        # El total solo suma el servicio CON precio.
        self.assertIn("Total estimado: $60.000", respuesta)
        cm.procesar_mensaje(sesion, SENTINEL_ACEPTO_DATOS)

        pasos = ["__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "80 m2", "2 meses", "no", "Martes en la tarde",
                 "Juan Diaz", "3007654321", "juan@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)
        ficha = resultado["ficha_proyecto"]
        self.assertTrue(ficha["cotizacion_tras_visita"])  # al menos uno sin precio
        self.assertEqual(ficha["precio_total_solo_mano_obra"], {"min": 60000, "max": 60000})

    def test_mas_informacion_es_senal_para_el_router_y_no_altera_el_estado(self):
        # A nivel de conversation_manager (sin RAG real): pedir "más
        # información" devuelve la señal "mas_info_rag" para que router.py
        # la resuelva — no cambia paso ni duplica el servicio acumulado.
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")

        r = cm.procesar_mensaje(sesion, "__mas_info__")
        self.assertEqual(r["estado"], "mas_info_rag")
        self.assertIsNone(r["respuesta"])
        self.assertEqual(r["mas_info_categoria"], "plomeria_electricidad")
        self.assertIn("sanitario", r["mas_info_nombre"].lower())
        self.assertEqual(sesion.arbol_paso, "mas_info")
        self.assertEqual(len(sesion.servicios_acumulados), 1)

        continuacion = cm.continuar_tras_mas_info(sesion)
        self.assertIn("¿Seguimos con tu solicitud?", continuacion["respuesta"])
        self.assertNotIn("__mas_info__", [o["value"] for o in continuacion["options"]])
        self.assertEqual(sesion.arbol_paso, "mas_info")

        # Pedirla otra vez ya no va al RAG (era un ciclo con la misma respuesta).
        r = cm.procesar_mensaje(sesion, "__mas_info__")
        self.assertEqual(r["estado"], "arbol")
        self.assertIn("Ya te compartí", r["respuesta"])
        self.assertEqual(len(sesion.servicios_acumulados), 1)

        # Una solicitud nueva desde cero la vuelve a ofrecer.
        cm.procesar_mensaje(sesion, "cancelar")
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        r = cm.procesar_mensaje(sesion, "13a")
        self.assertIn("__mas_info__", [o["value"] for o in r["options"]])


class TestGlosarioEducativo(unittest.TestCase):
    """`glosario.resaltar_terminos` (Fase 2 del glosario educativo): la
    tabla `ArticuloEducativo` se mockea (8 filas reales, tabla de consulta
    directa) — la verificación contra la BD real y contra respuestas
    reales del asesor RAG/FAQ es manual (ver resumen de la tarea), no
    entra en esta suite sin BD (ver docstring del archivo)."""

    ARTICULOS_MOCK = {
        "que-es-enchapar": {"resumen_corto": "Enchapar es instalar cerámica o porcelanato."},
        "que-es-el-estuco-y-sus-acabados": {"resumen_corto": "El estuco es la capa final antes de pintar."},
        "repello-que-es-y-por-que-es-necesario": {"resumen_corto": "El repello nivela la pared antes del estuco."},
        "drywall-vs-construccion-tradicional": {"resumen_corto": "Dos formas de levantar una pared."},
        "que-son-los-viaticos-y-quien-los-paga": {"resumen_corto": "La visita es gratis dentro de Popayán."},
    }

    def _resaltar(self, texto, articulos=None):
        mock_articulos = self.ARTICULOS_MOCK if articulos is None else articulos
        with patch.object(glosario, "_articulos_publicados", return_value=mock_articulos):
            return glosario.resaltar_terminos(texto)

    def test_resalta_termino_simple_con_link_y_tooltip(self):
        html_out = self._resaltar("Te recomiendo el enchape en la cocina.")
        self.assertIn('<a href="/aprende/que-es-enchapar/"', html_out)
        self.assertIn('class="chat-glosario-term"', html_out)
        self.assertIn('title="Enchapar es instalar cerámica o porcelanato."', html_out)
        self.assertIn(">enchape</a>", html_out)

    def test_texto_sin_terminos_queda_igual_solo_escapado(self):
        texto = "Nuestra cobertura es nacional y el proceso incluye una visita técnica."
        html_out = self._resaltar(texto)
        self.assertEqual(html_out, texto)  # sin caracteres especiales que escapar
        self.assertNotIn("<a ", html_out)

    def test_case_insensitive_y_con_o_sin_tilde(self):
        html_out = self._resaltar("Los VIATICOS aplican si sales de Popayán.")
        self.assertIn('<a href="/aprende/que-son-los-viaticos-y-quien-los-paga/"', html_out)
        self.assertIn(">VIATICOS</a>", html_out)  # conserva el texto/mayúsculas originales

    def test_primera_aparicion_unicamente(self):
        html_out = self._resaltar("El estuco va después del repello; aplicar bien el estuco es clave.")
        self.assertEqual(html_out.count("<a "), 2)  # una vez "estuco", una vez "repello"
        self.assertEqual(html_out.count(">estuco</a>"), 1)
        self.assertIn("aplicar bien el estuco es clave", html_out)  # 2ª mención, sin envolver

    def test_no_duplica_el_mismo_articulo_por_dos_sinonimos(self):
        html_out = self._resaltar("El enchape y el proceso de enchapar van juntos.")
        self.assertEqual(html_out.count("<a "), 1)
        self.assertIn(">enchape</a>", html_out)
        self.assertIn("el proceso de enchapar", html_out)  # sinónimo, sin envolver

    def test_termino_mas_largo_gana_sobre_uno_corto_solapado(self):
        # Escenario sintético (la lista real de 8 términos no tiene
        # solapes hoy) para probar el mecanismo en sí: "instalar un piso"
        # (slug B) debe ganarle a "piso" (slug A) cuando ambos calzan en
        # el mismo tramo de texto.
        terminos_sinteticos = [
            (glosario._normalizar_termino("instalar un piso"), "slug-b"),
            (glosario._normalizar_termino("piso"), "slug-a"),
        ]
        articulos = {
            "slug-a": {"resumen_corto": "resumen A"},
            "slug-b": {"resumen_corto": "resumen B"},
        }
        with patch.object(glosario, "_TERMINOS_ORDENADOS", terminos_sinteticos), \
             patch.object(glosario, "_articulos_publicados", return_value=articulos):
            html_out = glosario.resaltar_terminos("Vamos a instalar un piso nuevo en la sala.")
        self.assertEqual(html_out.count("<a "), 1)
        self.assertIn("/aprende/slug-b/", html_out)
        self.assertNotIn("/aprende/slug-a/", html_out)
        self.assertIn(">instalar un piso</a>", html_out)

    def test_escapa_html_peligroso_del_texto_no_confiable(self):
        texto = 'Precio < 500.000 & <script>alert(1)</script> "importante" con estuco.'
        html_out = self._resaltar(texto)
        self.assertNotIn("<script>", html_out)
        self.assertIn("&lt;script&gt;", html_out)
        self.assertIn("&amp;", html_out)
        self.assertIn("&lt; 500.000", html_out)
        # El propio término sigue resaltándose con normalidad en medio del texto peligroso.
        self.assertIn('<a href="/aprende/que-es-el-estuco-y-sus-acabados/"', html_out)
        self.assertIn(">estuco</a>", html_out)

    def test_sin_articulos_publicados_no_rompe_y_no_envuelve_nada(self):
        html_out = self._resaltar("Hablemos de estuco y repello.", articulos={})
        self.assertNotIn("<a ", html_out)
        self.assertIn("estuco", html_out)
        self.assertIn("repello", html_out)

    def test_termino_de_articulo_no_publicado_no_se_resalta(self):
        # "estuco" está en TERMINOS_GLOSARIO pero su artículo no aparece en
        # el mock de publicados (simula `publicado=False` en el admin).
        html_out = self._resaltar(
            "Hablemos de estuco y de enchape.",
            articulos={"que-es-enchapar": self.ARTICULOS_MOCK["que-es-enchapar"]},
        )
        self.assertEqual(html_out.count("<a "), 1)
        self.assertIn(">enchape</a>", html_out)
        self.assertNotIn("/aprende/que-es-el-estuco-y-sus-acabados/", html_out)

    def test_texto_vacio_o_none_no_rompe(self):
        self.assertEqual(self._resaltar(""), "")
        self.assertEqual(self._resaltar(None), "")


class TestAreaConMedidasDeEjemplo(unittest.TestCase):
    """Paso "area" del árbol: quien no sabe la medida no queda atascado —
    se le ofrecen 3 medidas de ejemplo como botones (el cálculo del total
    sí necesita una cantidad)."""

    def _hasta_area(self):
        self.cm = ConversationManager()
        self.sesion = SesionChat()
        self.cm.procesar_mensaje(self.sesion, "quiero cotizar")
        self.cm.procesar_mensaje(self.sesion, "carpinteria")
        return self.cm.procesar_mensaje(self.sesion, "27")  # Closets: se cobra por m²

    def _ejemplos(self, r):
        return [o for o in r["options"] if o["value"].startswith(PREFIJO_AREA_EJEMPLO)]

    def test_la_pregunta_de_area_ya_trae_tres_medidas_de_ejemplo(self):
        r = self._hasta_area()
        self.assertEqual(self.sesion.arbol_paso, "area")
        self.assertEqual(len(self._ejemplos(r)), 3)
        self.assertIn(catalogo.SENTINEL_VOLVER, [o["value"] for o in r["options"]])

    def test_texto_sin_numero_no_bloquea_y_ofrece_las_medidas(self):
        self._hasta_area()
        for texto in ("mmm", "es grandecito", "como el de la sala"):
            r = self.cm.procesar_mensaje(self.sesion, texto)
            self.assertEqual(self.sesion.arbol_paso, "area")
            self.assertIn("aproximada", r["respuesta"])
            self.assertEqual(len(self._ejemplos(r)), 3)

    def test_no_se_deja_las_medidas_pendientes_para_la_visita(self):
        # Dic-2026: "no sé" ya no repite los ejemplos sin fin: las medidas
        # quedan para la visita y se sigue con la tarifa (sin total).
        for texto in ("No sé", "ni idea", "no tengo la medida"):
            self._hasta_area()
            r = self.cm.procesar_mensaje(self.sesion, texto)
            self.assertNotEqual(self.sesion.arbol_paso, "area", texto)
            self.assertTrue(self.sesion.arbol_resultado["area_pendiente"], texto)
            self.assertIn("las medidas quedan pendientes", r["respuesta"])

    def test_elegir_una_medida_de_ejemplo_calcula_el_total(self):
        r = self._hasta_area()
        ejemplo = self._ejemplos(r)[1]  # ≈ 5 m² · closet de 2 m de ancho
        self.assertIn("closet", ejemplo["label"])
        self.cm.procesar_mensaje(self.sesion, ejemplo["value"])
        self.assertEqual(self.sesion.arbol_resultado["area_o_longitud"], 5.0)
        self.assertIsNotNone(self.sesion.arbol_resultado["precio_total_solo_mano_obra"])

    def test_escribir_un_numero_propio_sigue_funcionando(self):
        self._hasta_area()
        self.cm.procesar_mensaje(self.sesion, "12 m2")
        self.assertEqual(self.sesion.arbol_resultado["area_o_longitud"], 12.0)

    def _ejemplos_de(self, categoria, *ruta):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, categoria)
        r = None
        for paso in ruta:
            r = cm.procesar_mensaje(sesion, paso)
        self.assertEqual(sesion.arbol_paso, "area")
        return r, self._ejemplos(r)

    def test_tuberia_usa_metros_lineales_y_ejemplos_de_tuberia(self):
        r, ejemplos = self._ejemplos_de("plomeria_electricidad", "11")  # agua potable, ml
        etiquetas = " ".join(e["label"] for e in ejemplos)
        self.assertIn("ml", etiquetas)
        self.assertNotIn("fachada", etiquetas)
        self.assertNotIn("m²", etiquetas)
        self.assertIn("metros lineales", r["respuesta"])
        self.assertIn("recorrido de la tubería", r["respuesta"])

    def test_pintura_de_paredes_no_usa_el_area_del_piso(self):
        _, paredes = self._ejemplos_de("pisos_paredes_pintura", "3", "8a")
        _, piso = self._ejemplos_de("pisos_paredes_pintura", "6", "14")
        self.assertIn("paredes", " ".join(e["label"] for e in paredes))
        self.assertNotEqual([e["value"] for e in paredes], [e["value"] for e in piso])

    def test_meson_usa_medidas_de_meson(self):
        # N24: los mesones se cobran por m² (sexta ronda del dueño): largo × fondo, con ejemplos en m².
        r, ejemplos = self._ejemplos_de("bano_cocina_integral", "24a")
        self.assertTrue(all("mesón" in e["label"].lower() for e in ejemplos))
        self.assertTrue(all("m²" in e["label"] for e in ejemplos))
        self.assertIn("¿cuántos m² tiene el mesón, aproximadamente?", r["respuesta"])
        self.assertIn("largo × fondo", r["respuesta"])


class TestPerfilesDeMedidas(unittest.TestCase):
    """Cobertura de `medidas_ejemplo.py` contra el catálogo real: cada
    servicio cobrado por m²/ml con precio tiene un perfil propio, en su
    misma unidad — un servicio nuevo sin perfil hace fallar este test."""

    def _servicios_por_area(self):
        cm = ConversationManager()
        for categoria in catalogo.listar_categorias():
            cid = categoria["id"]
            if cid == catalogo.ID_NO_SEGURO:
                continue
            for servicio in catalogo.servicios_de_categoria(cid).values():
                if cm._requiere_area(servicio) and cm._tiene_precio_real(servicio):
                    yield cid, servicio

    def test_todo_servicio_por_area_tiene_perfil_en_su_unidad(self):
        from apps.chatbot.engine.rules import medidas_ejemplo as medidas
        revisados = 0
        for cid, servicio in self._servicios_por_area():
            clave = medidas.PERFIL_POR_SERVICIO.get((cid, servicio["id"]))
            self.assertIsNotNone(clave, f"sin perfil de medidas: {cid} {servicio['id']} {servicio['nombre']}")
            es_ml = servicio["unidad_cobro"].startswith("ml")
            self.assertEqual(clave in medidas.PERFILES_ML, es_ml,
                             f"unidad del perfil {clave} no coincide con {servicio['unidad_cobro']}")
            ejemplos = medidas.PERFILES[clave]["ejemplos"]
            self.assertEqual(len(ejemplos), 3)
            cantidades = [c for c, _ in ejemplos]
            self.assertEqual(cantidades, sorted(set(cantidades)), "pequeño < mediano < grande")
            revisados += 1
        self.assertGreater(revisados, 50)

    def test_no_sobran_perfiles_de_servicios_inexistentes(self):
        from apps.chatbot.engine.rules import medidas_ejemplo as medidas
        existentes = {(cid, s["id"]) for cid, s in self._servicios_por_area()}
        self.assertEqual(set(medidas.PERFIL_POR_SERVICIO) - existentes, set())


class TestDireccion(unittest.TestCase):

    def test_direcciones_validas(self):
        for texto in ("Carrera 9 # 4-35, barrio Valencia", "Cll 5 #10-20 apto 302",
                      "Vereda La Playa, finca El Roble", "Barrio Bolívar, frente al parque",
                      "Kr 11 4-56", "Conjunto Los Pinos casa 12", "La casa azul de la tienda de doña Rosa"):
            self.assertEqual(rv.validar_y_normalizar("direccion", texto).valor_normalizado, texto)

    def test_respuestas_que_no_son_direccion(self):
        for texto in ("no sé", "ni idea", "después", "x", "12345", "Popayán", "no tengo",
                      "2 meses", "en 15 días", "Ana Torres"):
            self.assertFalse(rv.validar_y_normalizar("direccion", texto).valido, texto)

    def test_la_direccion_llega_a_la_ficha_y_se_pide_tras_la_zona(self):
        cm = ConversationManager()
        sesion = SesionChat()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a"):
            cm.procesar_mensaje(sesion, paso)
        _ir_a_cotizacion(cm, sesion)
        cm.procesar_mensaje(sesion, "Cali")
        r = cm.procesar_mensaje(sesion, "urbana")
        # El aviso de viáticos va pegado a la pregunta de dirección.
        self.assertIn("tarifa fija de visita", r["respuesta"])
        self.assertIn("dirección exacta", r["respuesta"])
        r = None
        for paso in (DIRECCION, "no", "80 m2", "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"):
            r = cm.procesar_mensaje(sesion, paso)
        self.assertEqual(r["ficha_proyecto"]["direccion"], DIRECCION)


class TestAcortarRespuestaRAG(unittest.TestCase):

    def _acortar(self, texto, **kw):
        from apps.chatbot.engine.respuesta_rag import acortar_respuesta
        return acortar_respuesta(texto, **kw)

    def test_respuesta_corta_no_cambia(self):
        texto = "El estuco doble mano cuesta $12.000 – $17.000 por m², solo mano de obra."
        self.assertEqual(self._acortar(texto), texto)

    def test_respuesta_larga_se_corta_en_una_oracion_completa(self):
        oracion = "Esta es una oración de relleno con exactamente doce palabras para la prueba."
        texto = " ".join([oracion] * 12)
        corta = self._acortar(texto)
        self.assertLessEqual(len(corta.split()), 75)
        self.assertTrue(corta.endswith("prueba."))

    def test_no_corta_en_abreviaturas_ni_cifras(self):
        texto = ("Las visitas son los lunes de 8 a. m. a 7 p. m. y el precio es $55.000 por m². "
                 + "Otra oración más de relleno para pasar el límite de palabras. " * 10)
        corta = self._acortar(texto)
        self.assertTrue(corta.startswith("Las visitas son los lunes de 8 a. m. a 7 p. m. y el precio es $55.000 por m²."))

    def test_lista_larga_queda_en_cuatro_vinetas_sin_encabezado_suelto(self):
        texto = "Incluye:\n" + "\n".join(f"- Punto número {i}" for i in range(1, 10))
        corta = self._acortar(texto)
        self.assertEqual(corta.count("\n- "), 4)
        self.assertTrue(corta.startswith("Incluye:"))

    def test_fragmento_final_incompleto_se_descarta(self):
        texto = "Primera oración completa. Segunda oración que quedó corta por el lími"
        self.assertEqual(self._acortar(texto), "Primera oración completa.")

    def test_si_pide_detalle_se_permite_mas(self):
        from apps.chatbot.engine.respuesta_rag import pide_detalle
        oracion = "Esta es una oración de relleno con exactamente doce palabras para la prueba."
        texto = " ".join([oracion] * 12)
        self.assertTrue(pide_detalle("cuéntame más sobre el estuco"))
        self.assertGreater(len(self._acortar(texto, detallada=True).split()), 75)


class TestHorarioVisita(unittest.TestCase):
    """Paso final de Fase 3: el cliente elige una franja de lunes del menú
    desplegable (`selector`), validada contra la agenda en ese instante —
    ver ConversationManager._avanzar_horario_visita. Usa `AgendaFalsa`
    (sin BD); la integración con la agenda real está en
    test_appointment_integration.py."""

    def _hasta_horario(self, agenda=None):
        self.agenda = agenda or AgendaFalsa()
        self.cm = ConversationManager(agenda=self.agenda)
        self.sesion = SesionChat()
        self.cm.procesar_mensaje(self.sesion, "quiero cotizar")
        self.cm.procesar_mensaje(self.sesion, "plomeria_electricidad")
        self.cm.procesar_mensaje(self.sesion, "13a")
        _ir_a_cotizacion(self.cm, self.sesion)
        r = None
        for paso in ["Popayán", "urbana", DIRECCION, "no", "80 m2", "2 meses", "no",
                     "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"]:
            r = self.cm.procesar_mensaje(self.sesion, paso)
        return r

    def test_tras_el_correo_se_muestra_el_selector_de_franjas(self):
        r = self._hasta_horario()
        self.assertEqual(r["estado"], "contacto")
        self.assertIn("lunes", r["respuesta"].lower())
        valores = [o["value"] for g in r["selector"]["groups"] for o in g["options"]]
        self.assertEqual(valores, [PRIMERA_FRANJA, SEGUNDA_FRANJA])
        # "← Volver" sigue disponible como botón aparte.
        self.assertIn(catalogo.SENTINEL_VOLVER, [o["value"] for o in r["options"]])

    def test_elegir_franja_libre_cierra_la_solicitud_con_el_horario(self):
        self._hasta_horario()
        r = self.cm.procesar_mensaje(self.sesion, PRIMERA_FRANJA)
        self.assertTrue(self.sesion.finalizada)
        self.assertEqual(r["ficha_proyecto"]["horario_visita"], PRIMERA_FRANJA)
        self.assertIn("separé tu visita técnica para el lunes 7 de enero", r["respuesta"])
        self.assertIsNone(r.get("selector"))

    def test_franja_ocupada_entre_medio_no_cuenta_como_reintento(self):
        self._hasta_horario()
        self.agenda.ocupar(PRIMERA_FRANJA)
        for _ in range(3):
            r = self.cm.procesar_mensaje(self.sesion, PRIMERA_FRANJA)
            self.assertFalse(self.sesion.finalizada)
            self.assertIn("se acaba de ocupar", r["respuesta"])
            valores = [o["value"] for g in r["selector"]["groups"] for o in g["options"]]
            self.assertEqual(valores, [SEGUNDA_FRANJA])
        r = self.cm.procesar_mensaje(self.sesion, SEGUNDA_FRANJA)
        self.assertEqual(r["ficha_proyecto"]["horario_visita"], SEGUNDA_FRANJA)

    def test_texto_escrito_a_mano_pide_usar_el_menu_y_luego_se_salta(self):
        self._hasta_horario()
        r1 = self.cm.procesar_mensaje(self.sesion, "el martes a las 3pm")
        self.assertFalse(self.sesion.finalizada)
        self.assertIn("menú", r1["respuesta"])
        self.assertIsNotNone(r1["selector"])
        r2 = self.cm.procesar_mensaje(self.sesion, "mejor el miércoles")
        self.assertTrue(self.sesion.finalizada)
        self.assertIsNone(r2["ficha_proyecto"]["horario_visita"])
        self.assertIn("acordar el día y la hora", r2["respuesta"])

    def test_sin_franjas_libres_se_cierra_sin_dejar_un_menu_vacio(self):
        r = self._hasta_horario(AgendaFalsa(libres=[]))
        self.assertTrue(self.sesion.finalizada)
        self.assertIsNone(r["ficha_proyecto"]["horario_visita"])
        self.assertIn("no nos quedan horarios libres", r["respuesta"])

    def test_volver_desde_el_horario_regresa_a_la_pregunta_anterior(self):
        # La pregunta anterior al horario es la del perfil del cliente (antes
        # era el correo): volver la descarta y se puede responder de nuevo.
        self._hasta_horario()
        r = self.cm.procesar_mensaje(self.sesion, catalogo.SENTINEL_VOLVER)
        self.assertIn("en tu casa, en un negocio", r["respuesta"])
        self.assertIsNone(r["selector"])
        self.assertIsNone(self.sesion.perfil_cliente)
        self.cm.procesar_mensaje(self.sesion, "__perfil__empresa_privada")
        self.assertEqual(self.sesion.perfil_cliente["valor"], "empresa_privada")
        r = self.cm.procesar_mensaje(self.sesion, "__confirmar_resumen__")
        self.assertIsNotNone(r["selector"])

    def test_estado_reconstruido_al_reabrir_incluye_el_selector(self):
        self._hasta_horario()
        selector = self.cm.selector_estado_actual(self.sesion)
        self.assertEqual(selector["groups"][0]["options"][0]["value"], PRIMERA_FRANJA)
        self.cm.procesar_mensaje(self.sesion, PRIMERA_FRANJA)
        self.assertIsNone(self.cm.selector_estado_actual(self.sesion))


class TestServiciosListaPreciosDueno(unittest.TestCase):
    """Servicios incorporados desde la lista de precios de la cotización del
    dueño de P8 (julio de 2026): precio y unidad tal como están en la lista,
    solo mano de obra, y alcanzables desde el menú."""

    ESPERADOS = {
        ("pisos_paredes_pintura", "31"): ("Enchape faltante", 39000, "m²"),
        ("pisos_paredes_pintura", "32"): ("Enchape de lineales y guardaescoba", 20000, "m²"),
        ("pisos_paredes_pintura", "33"): ("Cambio de carteras de enchape", 22000, "m²"),
        ("pisos_paredes_pintura", "34"): ("Lineales: estuco", 6000, "m²"),
        ("pisos_paredes_pintura", "35"): ("Lineales: relleno", 6000, "m²"),
        ("pisos_paredes_pintura", "36"): ("Lineales: pintura", 4000, "m²"),
        ("pisos_paredes_pintura", "37"): ("Empaste y pintura de muros", 14000, "m²"),
        ("pisos_paredes_pintura", "38"): ("Pintura y masilla de cielos", 22000, "m²"),
        ("pisos_paredes_pintura", "39"): ("Panel de cielos faltantes", 42000, "m²"),
        ("plomeria_electricidad", "40"): ("Instalación de aparatos de baño", 142605, "baño"),
    }

    def test_precio_y_unidad_de_la_lista(self):
        for (cat, sid), (nombre, precio, unidad) in self.ESPERADOS.items():
            s = catalogo.obtener_servicio(cat, sid)
            self.assertIsNotNone(s, f"{cat} {sid}")
            self.assertEqual(s["nombre"], nombre)
            self.assertEqual(s["unidad_cobro"], unidad)
            self.assertEqual(s["precio_solo_mano_obra"], {"min": precio, "max": precio})
            self.assertIsNone(s["precio_con_materiales"])

    def test_alcanzables_desde_el_menu(self):
        visibles = set()
        for cat in ("pisos_paredes_pintura", "plomeria_electricidad"):
            grupos = catalogo.grupos_de_categoria(cat)
            if not grupos:
                visibles |= {(cat, sid) for sid in catalogo.servicios_de_categoria(cat)}
                continue
            for gid, grupo in grupos.items():
                sub = catalogo.subgrupos_de_grupo(cat, gid)
                listas = [s["servicios"] for s in sub.values()] if sub else [grupo["servicios"]]
                for servicios in listas:
                    visibles |= {(cat, s["id"]) for s in servicios}
        for clave in self.ESPERADOS:
            self.assertIn(clave, visibles)

    def test_pregunta_de_precio_de_enchape_no_cae_en_faq_sin_cifras(self):
        # Antes, la palabra clave suelta "enchape" de la FAQ `pisos_opciones`
        # interceptaba estas preguntas y respondía un texto sin precio.
        for texto in ("¿Cuál es el precio de Enchape faltante?",
                      "¿Cuál es el precio de Cambio de carteras de enchape?",
                      "cuánto cuesta el enchape de lineales y guardaescoba"):
            self.assertNotEqual(clasificar_intencion(texto).faq_id, "pisos_opciones", texto)

    def test_faq_pisos_opciones_sigue_respondiendo_su_pregunta(self):
        # Sin "quiero": "quiero ... piso" arranca el árbol (intención de cotizar).
        self.assertEqual(clasificar_intencion("¿cuál es la opción económica para cambiar el piso?").faq_id,
                         "pisos_opciones")


if __name__ == "__main__":
    unittest.main(verbosity=2)

# -*- coding: utf-8 -*-
"""
test_reintentos.py
===================
Regresión para la política de reintentos de la captura de contacto (Fase 3
del árbol de servicios — ver Paso 3 del rediseño): MAX_REINTENTOS bajó de
3 a 2, y los mensajes de reintento se rediseñaron para sonar a
conversación (repregunta cálida en el primer fallo, mensaje de salto
amable en el segundo) en vez de validación de formulario repetida.

Cubre los 3 criterios pedidos:
    (a) el salto de campo ocurre exactamente al segundo intento fallido,
        no al tercero.
    (b) los datos ya capturados antes del campo fallido no se pierden.
    (c) los mensajes de primer y segundo intento son distintos entre sí.

Nota histórica: hasta el Paso 3 esto también cubría la vieja entrevista de
8 preguntas en texto libre (`CAMPOS_ENTREVISTA`), retirada en favor del
árbol de botones — la política de reintentos es la misma, solo cambió
dónde se ejerce (ahora únicamente en Fase 3, ya que la navegación de
Fase 1/2 es por botones, no por reintentos de validación de texto).

No requiere Django ni base de datos: ConversationManager/SesionChat son
lógica pura de Python (igual que tests.py y test_routing_normalizacion.py).
"""

from apps.chatbot.engine.rules.conversation_manager import (
    MAX_REINTENTOS,
    CAMPOS_CONTACTO,
    SENTINEL_IR_COTIZACION,
    SENTINEL_SEGUIMOS,
    ConversationManager,
    SesionChat,
)


def test_max_reintentos_es_2():
    assert MAX_REINTENTOS == 2


class TestReintentosContacto:

    def _avanzar_hasta_contacto(self, cm: ConversationManager, sesion: SesionChat) -> None:
        """Navega el árbol por botones (categoría -> servicio directo, sin
        submenú: `plomeria_electricidad` tiene 6 servicios) hasta dejar la
        sesión parada en Fase 3, campo "ubicacion_municipio" (índice 0). Se
        usa 13a (cobro "por unidad") a propósito para no mezclar esta
        regresión de reintentos con el paso de área/cotización total
        (servicios por m²/ml) que se prueba aparte en tests.py."""
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")  # Instalación de sanitario (inodoro)
        # Addendum (selección de múltiples servicios): tras resolver el
        # servicio, el árbol pregunta "más información/seguimos" y "agregar
        # otro/ir a la cotización" antes de Fase 3 — se toma la ruta más
        # corta (Seguimos -> Ir a la cotización) para llegar a Fase 3.
        cm.procesar_mensaje(sesion, SENTINEL_SEGUIMOS)
        cm.procesar_mensaje(sesion, SENTINEL_IR_COTIZACION)
        assert sesion.en_contacto is True
        assert sesion.indice_contacto == 0
        assert CAMPOS_CONTACTO[0][0] == "ubicacion_municipio"

    def _avanzar_hasta_observaciones(self, cm: ConversationManager, sesion: SesionChat) -> None:
        """Continúa desde `_avanzar_hasta_contacto` resolviendo ubicación
        (Popayán/urbana: caso sin aviso de viáticos, para no mezclar esa
        regla con la de reintentos) y los 2 campos nuevos de proyecto
        (área/plazo — 13a es "por unidad", así que SÍ se
        pregunta el área, ver conversation_manager._campos_contacto_efectivos),
        dejando la sesión parada en "observaciones" (índice 4)."""
        self._avanzar_hasta_contacto(cm, sesion)
        cm.procesar_mensaje(sesion, "Popayán")  # ubicacion_municipio
        cm.procesar_mensaje(sesion, "urbana")  # ubicacion_zona (botón)
        cm.procesar_mensaje(sesion, "80 m2")  # area_m2
        cm.procesar_mensaje(sesion, "2 meses")  # plazo_dias
        assert sesion.indice_contacto == 4
        assert CAMPOS_CONTACTO[4][0] == "observaciones"

    def test_salto_de_contacto_ocurre_en_el_segundo_intento(self):
        # Addendum (preferencias de horario): reutiliza este mismo
        # escenario para el campo nuevo — "no sé" no es una respuesta útil
        # (es una negación, y a diferencia de "observaciones" acá no hay
        # noción de "sin preferencia"), así que dispara la misma política
        # de reintentos con gracia que cualquier otro campo de Fase 3.
        cm = ConversationManager()
        sesion = SesionChat()
        self._avanzar_hasta_observaciones(cm, sesion)
        cm.procesar_mensaje(sesion, "no")  # observaciones: válido, avanza a "preferencia_horario"
        assert sesion.indice_contacto == 5
        assert CAMPOS_CONTACTO[5][0] == "preferencia_horario"

        r1 = cm.procesar_mensaje(sesion, "no sé")  # no es una respuesta útil (negación)
        assert sesion.indice_contacto == 5, "no debe saltar en el primer fallo"

        r2 = cm.procesar_mensaje(sesion, "no tengo idea")  # 2do fallo -> salta
        assert sesion.indice_contacto == 6, "debe saltar exactamente en el 2do fallo"
        assert CAMPOS_CONTACTO[6][0] == "nombre"
        assert sesion.datos.get("preferencia_horario") is None

        assert r1["respuesta"] != r2["respuesta"]
        # Regresión: antes el aviso de salto se calculaba pero nunca se
        # devolvía al usuario (quedaba en una variable sin usar) — ahora
        # debe verse antepuesto a la siguiente pregunta de contacto.
        assert "seguimos con el resto" in r2["respuesta"]
        assert CAMPOS_CONTACTO[6][1] in r2["respuesta"]

    def test_datos_previos_no_se_pierden_al_saltar_un_campo(self):
        cm = ConversationManager()
        sesion = SesionChat()
        self._avanzar_hasta_observaciones(cm, sesion)
        cm.procesar_mensaje(sesion, "quiero closets en la habitación principal")
        cm.procesar_mensaje(sesion, "Lunes en la mañana")  # preferencia_horario: válido, avanza a "nombre"

        cm.procesar_mensaje(sesion, "123")
        cm.procesar_mensaje(sesion, "456")  # dispara el salto de "nombre"

        assert sesion.datos["observaciones"] == "quiero closets en la habitación principal"
        assert sesion.datos["preferencia_horario"] == "Lunes en la mañana"
        assert sesion.datos["nombre"] is None

        # La captura debe seguir avanzando con normalidad desde "celular".
        r = cm.procesar_mensaje(sesion, "3001234567")
        assert sesion.datos["celular"] == "+573001234567"
        assert "correo" in r["respuesta"].lower()

    def test_area_y_plazo_tambien_admiten_salto_con_gracia(self):
        """Los 2 campos nuevos (área/plazo) siguen la misma
        política de reintentos que el resto de Fase 3 — 2 fallos y se
        salta con gracia, sin bloquear al cliente."""
        cm = ConversationManager()
        sesion = SesionChat()
        self._avanzar_hasta_contacto(cm, sesion)
        cm.procesar_mensaje(sesion, "Popayán")
        cm.procesar_mensaje(sesion, "urbana")
        assert sesion.indice_contacto == 2
        assert CAMPOS_CONTACTO[2][0] == "area_m2"

        cm.procesar_mensaje(sesion, "no tengo idea")  # 1er fallo (sin número)
        assert sesion.indice_contacto == 2, "no debe saltar en el primer fallo"
        r2 = cm.procesar_mensaje(sesion, "ni idea tampoco")  # 2do fallo -> salta
        assert sesion.indice_contacto == 3
        assert CAMPOS_CONTACTO[3][0] == "plazo_dias"
        assert sesion.datos.get("area_m2") is None
        assert "seguimos con el resto" in r2["respuesta"]

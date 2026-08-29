# -*- coding: utf-8 -*-
"""
test_reintentos.py
===================
Regresión para la política de reintentos de la entrevista/captura de
contacto: MAX_REINTENTOS bajó de 3 a 2, y los mensajes de reintento se
rediseñaron para sonar a conversación (repregunta cálida en el primer
fallo, mensaje de salto amable en el segundo) en vez de validación de
formulario repetida.

Cubre los 3 criterios pedidos:
    (a) el salto de campo ocurre exactamente al segundo intento fallido,
        no al tercero.
    (b) los datos ya capturados antes del campo fallido no se pierden.
    (c) los mensajes de primer y segundo intento son distintos entre sí.

No requiere Django ni base de datos: ConversationManager/SesionChat son
lógica pura de Python (igual que tests.py y test_routing_normalizacion.py).
"""

from apps.chatbot.engine.rules.conversation_manager import (
    MAX_REINTENTOS,
    CAMPOS_CONTACTO,
    CAMPOS_ENTREVISTA,
    ConversationManager,
    SesionChat,
)


def _avanzar_hasta_area(cm: ConversationManager, sesion: SesionChat) -> None:
    """Arranca la entrevista y responde válidamente tipo_proyecto y
    descripcion, dejando la sesión parada justo en area_m2 (índice 2)."""
    cm.procesar_mensaje(sesion, "quiero cotizar")
    cm.procesar_mensaje(sesion, "remodelación de mi apartamento")
    cm.procesar_mensaje(sesion, "quiero cambiar pisos y pintar la sala")
    assert sesion.indice_campo == 2
    assert CAMPOS_ENTREVISTA[sesion.indice_campo][0] == "area_m2"


def test_max_reintentos_es_2():
    assert MAX_REINTENTOS == 2


class TestReintentosEntrevista:

    def test_salto_ocurre_en_el_segundo_intento_no_en_el_tercero(self):
        cm = ConversationManager()
        sesion = SesionChat()
        _avanzar_hasta_area(cm, sesion)

        # 1er intento fallido: sigue en el mismo campo, NO se salta todavía.
        r1 = cm.procesar_mensaje(sesion, "no tengo ni idea")
        assert sesion.en_entrevista is True
        assert sesion.indice_campo == 2, "no debe saltar de campo en el primer fallo"
        assert CAMPOS_ENTREVISTA[sesion.indice_campo][0] == "area_m2"

        # 2do intento fallido: con MAX_REINTENTOS=2 debe saltar YA, sin
        # necesitar un tercer intento.
        r2 = cm.procesar_mensaje(sesion, "pues no sabría decirte")
        assert sesion.indice_campo == 3, "debe saltar exactamente en el 2do fallo"
        assert CAMPOS_ENTREVISTA[3][0] == "ubicacion_municipio"
        # El campo saltado queda registrado como None, no se bloquea la FSM.
        assert sesion.datos.get("area_m2") is None
        assert r1 is not None and r2 is not None

    def test_datos_previos_no_se_pierden_al_saltar_un_campo(self):
        cm = ConversationManager()
        sesion = SesionChat()
        _avanzar_hasta_area(cm, sesion)

        cm.procesar_mensaje(sesion, "no tengo ni idea")
        cm.procesar_mensaje(sesion, "pues no sabría decirte")  # dispara el salto

        # Los campos capturados ANTES del que falló deben seguir intactos.
        assert sesion.datos["tipo_proyecto"] == "remodelacion"
        assert sesion.datos["descripcion"] == "quiero cambiar pisos y pintar la sala"
        assert sesion.datos["area_m2"] is None

        # Y la entrevista debe poder seguir avanzando con normalidad desde
        # el siguiente campo (ubicacion_municipio), sin pedir de nuevo nada
        # de lo ya respondido.
        r = cm.procesar_mensaje(sesion, "Cali")
        assert sesion.datos["ubicacion_municipio"] == "Cali"
        assert "obra nueva" not in r["respuesta"].lower()  # no repite tipo_proyecto

    def test_mensajes_de_primer_y_segundo_intento_son_distintos(self):
        cm = ConversationManager()
        sesion = SesionChat()
        _avanzar_hasta_area(cm, sesion)

        r1 = cm.procesar_mensaje(sesion, "no tengo ni idea")
        r2 = cm.procesar_mensaje(sesion, "pues no sabría decirte")

        assert r1["respuesta"] != r2["respuesta"]
        # El primer mensaje es la repregunta específica del campo (definida
        # en regex_validators.validar_y_normalizar), el segundo es el aviso
        # genérico de que se sigue adelante.
        assert "seguimos con el resto" in r2["respuesta"]
        assert "seguimos con el resto" not in r1["respuesta"]


class TestReintentosContacto:

    def _avanzar_hasta_contacto(self, cm: ConversationManager, sesion: SesionChat) -> None:
        pasos = [
            "quiero cotizar",
            "remodelación de mi apartamento",
            "quiero cambiar pisos y pintar la sala",
            "35 m2",
            "Popayán",
            "urbana",
            "10 millones",
            "1 mes",
            "sin observaciones",
        ]
        for paso in pasos:
            cm.procesar_mensaje(sesion, paso)
        assert sesion.en_contacto is True
        assert sesion.indice_contacto == 0
        assert CAMPOS_CONTACTO[0][0] == "nombre"

    def test_salto_de_contacto_ocurre_en_el_segundo_intento(self):
        cm = ConversationManager()
        sesion = SesionChat()
        self._avanzar_hasta_contacto(cm, sesion)

        r1 = cm.procesar_mensaje(sesion, "123")  # nombre inválido
        assert sesion.indice_contacto == 0, "no debe saltar en el primer fallo"

        r2 = cm.procesar_mensaje(sesion, "456")  # 2do fallo -> salta
        assert sesion.indice_contacto == 1, "debe saltar exactamente en el 2do fallo"
        assert CAMPOS_CONTACTO[1][0] == "celular"
        assert sesion.datos.get("nombre") is None

        assert r1["respuesta"] != r2["respuesta"]
        # Regresión: antes el aviso de salto se calculaba pero nunca se
        # devolvía al usuario (quedaba en una variable sin usar) — ahora
        # debe verse antepuesto a la siguiente pregunta de contacto.
        assert "seguimos con el resto" in r2["respuesta"]
        assert CAMPOS_CONTACTO[1][1] in r2["respuesta"]

# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_volver_arbol.py
# -----------------------------------------------------------------------------
# PRUEBAS de: botón Volver en árbol y Fase 3 (pytest).
# Correr: python manage.py test apps.chatbot.test_volver_arbol
# (las marcadas pytest: python -m pytest apps/chatbot/test_volver_arbol.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_volver_arbol.py
=====================
Botón "← Volver" del árbol de servicios y de la captura de Fase 3.

Todos los turnos pasan por `router.handle_message` con un `FakeSession`
cuyo `intake_state` se serializa/deserializa como JSON en cada turno, igual
que lo haría el `JSONField` de `ChatSession` entre requests — así los tests
prueban también que el historial de navegación sobrevive a la persistencia
(el mismo mecanismo que reconstruye el menú al reabrir el widget), no solo
que la lógica en memoria funciona.
"""

import json
from datetime import datetime
from unittest.mock import patch

import pytest

from apps.chatbot.agenda_falsa import PRIMERA_FRANJA, AgendaFalsa
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules.conversation_manager import (
    SENTINEL_ACEPTO_DATOS, SENTINEL_IR_COTIZACION, SENTINEL_NO_ACEPTO_DATOS, SENTINEL_SEGUIMOS,
    _es_peticion_volver,
)

VOLVER = "__volver__"
# Ajuste (mejoras 6A, E2/E3): "quiero cotizar" abre la pregunta abierta y la
# lista llega con "Ver lista de servicios"; el menú de categorías se muestra
# en pantallas de máximo 6 (4 categorías + "Ver más" + "Otra cosa"; "No estoy
# seguro" y "Contar mi idea" los reemplaza "Otra cosa").
LISTA = "__ip_lista__"
MENU_CATEGORIAS = 6


class FakeSession:
    def __init__(self):
        self.mode = "intake"
        self.intake_state = {}


class Chat:
    """Conducción de una sesión turno a turno, con round-trip JSON del estado."""

    def __init__(self):
        self.session = FakeSession()
        self.ultimo = None
        self.ficha = None
        # Agenda sin BD para el paso final "horario_visita".
        self.agenda = AgendaFalsa()

    def di(self, mensaje: str) -> dict:
        self.session.intake_state = json.loads(json.dumps(self.session.intake_state))
        with patch.object(chatbot_router.adapter, "get_response",
                          side_effect=AssertionError("no debía escalar a la IA")),                 patch.object(chatbot_router._manager, "agenda", self.agenda):
            self.ultimo = chatbot_router.handle_message(self.session, mensaje)
        self.ficha = self.ultimo.get("ficha_proyecto") or self.ficha
        return self.ultimo

    def varios(self, *mensajes: str) -> dict:
        for m in mensajes:
            self.di(m)
        return self.ultimo

    @property
    def st(self) -> dict:
        return self.session.intake_state

    def valores(self) -> list:
        return [o["value"] for o in (self.ultimo.get("options") or [])]


def _ir_a_cotizacion(chat: Chat) -> dict:
    """Addendum (selección de múltiples servicios): tras resolver un
    servicio, el árbol pregunta "¿más información o seguimos?" y luego
    "¿agregar otro servicio o ir a la cotización?" antes de Fase 3 — ver
    conversation_manager.py. Ruta más corta para los tests de Volver que
    solo les interesa un único servicio. Acepta la autorización de datos
    (Ley 1581), que va justo antes de Fase 3."""
    chat.di(SENTINEL_SEGUIMOS)
    chat.di(SENTINEL_IR_COTIZACION)
    return chat.di(SENTINEL_ACEPTO_DATOS)


# Respuesta al paso "direccion" de Fase 3.
DIRECCION = "Carrera 9 # 4-35, barrio Valencia"


def _completar_fase3(chat: Chat, *, con_area: bool = False) -> None:
    respuestas = ["__sin_mapa__", "Popayán", "urbana", DIRECCION, "no"]
    if not con_area:
        respuestas.append("40 m2")
    respuestas += ["2 meses", "no", "Juan Perez", "3001234567", "juan@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__", PRIMERA_FRANJA]
    chat.varios(*respuestas)


# ---------------------------------------------------------------------------
# Presencia del botón
# ---------------------------------------------------------------------------

class TestPresenciaDelBoton:

    def test_primer_nivel_no_tiene_volver(self):
        c = Chat()
        c.varios("quiero cotizar", LISTA)
        assert VOLVER not in c.valores()
        assert len(c.valores()) == MENU_CATEGORIAS and "__ip_ver_mas__" in c.valores()

    @pytest.mark.parametrize("ruta, paso_esperado", [
        (["pisos_paredes_pintura"], "grupo"),
        (["pisos_paredes_pintura", "1"], "servicio"),
        (["pisos_paredes_pintura", "2"], "subgrupo"),
        (["pisos_paredes_pintura", "2", "preparacion"], "servicio"),
        (["carpinteria"], "servicio"),
        (["construccion_nueva", "estructura"], "servicio"),
    ])
    def test_menus_de_grupo_y_servicio_tienen_volver_al_final(self, ruta, paso_esperado):
        c = Chat()
        c.di("quiero cotizar")
        c.varios(*ruta)
        assert c.st["arbol_paso"] == paso_esperado
        assert c.valores()[-1] == VOLVER

    def test_desambiguacion_tiene_volver(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "2", "preparacion", "repello")
        assert c.st["arbol_paso"] == "desambiguacion"
        assert VOLVER in c.valores()

    def test_area_y_preferencia_tienen_volver(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3")
        assert c.st["arbol_paso"] == "area"
        # 3 medidas de ejemplo de PISO (servicio 3: cerámica) + "No sé las
        # medidas" (queda pendiente para la visita) + Volver al final.
        assert c.valores() == ["__area__4", "__area__12", "__area__50", "__area_no_se__", VOLVER]
        c.di("30 m2")
        assert c.st["arbol_paso"] == "preferencia_precio"
        assert c.valores() == ["solo_mano_obra", "con_materiales", VOLVER]

    def test_cada_paso_de_fase3_tiene_volver(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        assert c.st["en_contacto"] is True
        assert VOLVER in c.valores()          # ubicación (mapa)
        c.varios("__sin_mapa__", "Popayán")
        assert c.valores() == ["urbana", "rural", VOLVER]  # zona, con sus propios botones


# ---------------------------------------------------------------------------
# Validación 1: vuelve al menú correcto (no al inicio)
# ---------------------------------------------------------------------------

class TestRetrocesoNivelPorNivel:

    def test_de_grupo_a_categorias(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", VOLVER)
        assert c.st["arbol_paso"] == "categoria"
        assert c.st["arbol_categoria"] is None
        assert len(c.valores()) == MENU_CATEGORIAS and VOLVER not in c.valores()

    def test_de_servicio_con_grupo_al_menu_de_grupos_de_la_misma_categoria(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "2", VOLVER)
        assert c.st["arbol_paso"] == "grupo"
        assert c.st["arbol_categoria"] == "pisos_paredes_pintura"  # NO reinició
        assert c.st["arbol_grupo"] is None
        assert "1" in c.valores() and "2" in c.valores()

    def test_de_servicio_sin_grupos_a_categorias(self):
        c = Chat()
        c.varios("quiero cotizar", "carpinteria", VOLVER)
        assert c.st["arbol_paso"] == "categoria"

    def test_de_servicio_con_subgrupo_al_subgrupo_al_grupo_a_categorias(self):
        # Cadena completa de "Volver" a través del nivel de subgrupo
        # (adición de la Ley de Miller para "Paredes, repello y estuco",
        # grupo "2" de pisos_paredes_pintura): servicio -> subgrupo ->
        # grupo -> categorías.
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "2", "preparacion")
        assert c.st["arbol_paso"] == "servicio"
        assert c.st["arbol_subgrupo"] == "preparacion"

        c.di(VOLVER)
        assert c.st["arbol_paso"] == "subgrupo"
        assert c.st["arbol_grupo"] == "2"
        assert c.st["arbol_subgrupo"] is None
        assert "preparacion" in c.valores() and "acabado_estuco" in c.valores()

        c.di(VOLVER)
        assert c.st["arbol_paso"] == "grupo"
        assert c.st["arbol_grupo"] is None
        assert "1" in c.valores() and "2" in c.valores()

        c.di(VOLVER)
        assert c.st["arbol_paso"] == "categoria"
        assert c.st["arbol_categoria"] is None

    def test_de_desambiguacion_al_menu_de_servicios_del_mismo_subgrupo(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "2", "preparacion", "repello")
        assert c.st["arbol_paso"] == "desambiguacion"
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "servicio"
        assert c.st["arbol_categoria"] == "pisos_paredes_pintura"
        assert c.st["arbol_grupo"] == "2"
        assert c.st["arbol_subgrupo"] == "preparacion"
        assert c.st["arbol_candidatos"] == []
        assert len(c.valores()) == 5 + 2  # 5 servicios del subgrupo (incl. 35) + asesor + volver

    def test_del_area_al_menu_de_servicio_descarta_el_servicio_resuelto(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3")
        assert c.st["arbol_resultado"]["servicio_id"] == "3"
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "servicio"
        assert c.st["arbol_grupo"] == "1"
        assert c.st["arbol_resultado"] is None
        assert c.st["en_arbol"] is True

    def test_de_preferencia_vuelve_al_area_con_totales_limpios(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", "30 m2")
        assert c.st["arbol_resultado"]["area_o_longitud"] == 30
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "area"
        res = c.st["arbol_resultado"]
        assert res["servicio_id"] == "3"
        assert res["area_o_longitud"] is None
        assert res["precio_total_solo_mano_obra"] is None
        assert res["precio_total_con_materiales"] is None

    def test_de_preferencia_sin_area_vuelve_al_menu_de_servicio(self):
        c = Chat()
        c.varios("quiero cotizar", "bano_cocina_integral", "22")  # paquete con dos niveles
        # Dic-2026: un paquete primero pregunta si es completo o una parte.
        assert c.st["idea"]["etapa"] == "paquete"
        c.di("__paquete_completo__")
        assert c.st["arbol_paso"] == "preferencia_precio"
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "servicio"
        assert c.st["arbol_resultado"] is None

    def test_volver_dos_veces_desde_area_llega_a_categorias(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", VOLVER, VOLVER)
        assert c.st["arbol_paso"] == "grupo"
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "categoria"

    def test_area_invalida_no_apila_estado_extra(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", "mmm", "tampoco")
        assert c.st["arbol_paso"] == "area"
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "servicio"  # un solo paso, no se quedó "en area"

    def test_texto_libre_atras_equivale_al_boton(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", "atrás")
        assert c.st["arbol_paso"] == "servicio"

    def test_primer_nivel_no_rompe_ni_reinicia(self):
        c = Chat()
        c.varios("quiero cotizar", LISTA, VOLVER)
        assert c.st["arbol_paso"] == "categoria"
        assert "menú principal" in c.ultimo["reply"]
        assert len(c.valores()) == MENU_CATEGORIAS

    def test_frase_que_solo_contiene_volver_no_se_intercepta(self):
        assert _es_peticion_volver("volver")
        assert _es_peticion_volver("¡Atrás!")
        assert not _es_peticion_volver("quiero volver a pintar el techo")
        assert not _es_peticion_volver("Popayán")


# ---------------------------------------------------------------------------
# Fase 3 y coherencia de la ficha final (Validación 2)
# ---------------------------------------------------------------------------

class TestFase3YFicha:

    def test_desde_primera_pregunta_de_fase3_vuelve_al_ultimo_paso_del_arbol(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a", VOLVER)
        assert c.st["en_contacto"] is False
        assert c.st["en_arbol"] is True
        assert c.st["arbol_paso"] == "servicio"
        assert c.st["arbol_resultado"] is None
        assert c.st["datos"] == {}

    def test_desde_fase3_vuelve_a_agregar_servicio_y_encadenando_llega_a_preferencia(self):
        # Addendum (selección de múltiples servicios): Volver desde la
        # primera pregunta de Fase 3 ya NO salta directo a "preferencia_precio"
        # — primero pasa por "agregar_servicio" y "mas_info" (el servicio
        # recién resuelto SIGUE acumulado en esos dos pasos, ver
        # investigación del addendum); solo un Volver adicional desde
        # "mas_info" descarta el servicio, igual que la semántica que ya
        # existía para área/preferencia.
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", "30 m2", "con_materiales")
        _ir_a_cotizacion(c)
        assert c.st["en_contacto"] is True
        assert c.st["datos"]["area_m2"] == 30

        c.di(VOLVER)  # 1: primera pregunta de Fase 3 -> autorización de datos
        assert c.st["arbol_paso"] == "autorizacion_datos"
        assert c.st["en_contacto"] is False
        assert c.st["datos"] == {}  # incluida la fecha de autorización: se vuelve a pedir

        c.di(VOLVER)  # "agregar servicio?"
        assert c.st["arbol_paso"] == "agregar_servicio"
        assert len(c.st["servicios_acumulados"]) == 1  # sigue acumulado, no se descartó

        c.di(VOLVER)  # 2: "más información/seguimos" del servicio recién resuelto
        assert c.st["arbol_paso"] == "mas_info"
        assert len(c.st["servicios_acumulados"]) == 1

        c.di(VOLVER)  # 3: recién ahora se descarta el servicio, vuelve a preferencia
        assert c.st["arbol_paso"] == "preferencia_precio"
        assert c.st["servicios_acumulados"] == []
        assert c.st["arbol_resultado"]["preferencia_precio"] is None
        assert c.st["arbol_resultado"]["area_o_longitud"] == 30  # el área del árbol se conserva

    def test_dentro_de_fase3_descarta_solo_la_respuesta_a_la_que_se_vuelve(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        c.varios("__sin_mapa__", "Cali", "rural")
        assert c.st["datos"]["aplica_viaticos"] is True
        assert c.st["indice_contacto"] == 3        # ubicación, municipio, zona (el perfil ya no se pregunta)
        c.di(VOLVER)                               # vuelve a la zona
        assert c.st["indice_contacto"] == 2
        assert "ubicacion_zona" not in c.st["datos"]
        assert "aplica_viaticos" not in c.st["datos"]
        assert c.st["datos"]["ubicacion_municipio"] == "Cali"
        assert c.valores() == ["urbana", "rural", VOLVER]
        c.di("urbana")                             # se puede responder de nuevo, recalcula
        assert c.st["datos"]["aplica_viaticos"] is True   # Cali != Popayán

    def test_volver_desde_observaciones_descarta_urgencia(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        c.varios("__sin_mapa__", "Popayán", "urbana", DIRECCION, "no", "40 m2", "2 meses", "es urgente, hay una fuga")
        assert c.st["datos"]["urgencia_detectada"] != "normal"
        c.di(VOLVER)  # vuelve a observaciones
        assert "observaciones" not in c.st["datos"]
        assert "urgencia_detectada" not in c.st["datos"]

    def test_cambiar_de_servicio_tras_retroceder_desde_fase3_no_deja_datos_huerfanos(self):
        c = Chat()
        # Servicio A: por m² con área, preferencia y varias respuestas de Fase 3.
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", "30 m2", "con_materiales")
        _ir_a_cotizacion(c)
        c.varios("__sin_mapa__", "Cali", "rural", DIRECCION, "no", "2 meses")
        assert c.st["datos"]["plazo_dias"] is not None
        # Retrocede toda la Fase 3 hasta salir de ella:
        # observaciones→plazo→referencia→dirección→zona→municipio→ubicación→sale.
        for _ in range(7):
            c.di(VOLVER)
        assert c.st["en_contacto"] is False
        assert c.st["arbol_paso"] == "autorizacion_datos"
        c.di(VOLVER)  # autorización de datos -> agregar_servicio
        # Addendum: salir de Fase 3 ahora aterriza en "agregar_servicio" (el
        # servicio recién resuelto sigue acumulado), no directo en
        # "preferencia_precio" — hacen falta 2 Volver más para descartarlo.
        assert c.st["arbol_paso"] == "agregar_servicio"
        assert len(c.st["servicios_acumulados"]) == 1
        c.di(VOLVER)  # agregar_servicio -> mas_info
        assert c.st["arbol_paso"] == "mas_info"
        c.di(VOLVER)  # mas_info -> preferencia_precio (recién ahora se descarta)
        assert c.st["arbol_paso"] == "preferencia_precio"
        assert c.st["servicios_acumulados"] == []

        c.varios(VOLVER, VOLVER, VOLVER, VOLVER)  # pref→area→... hasta categorías
        assert c.st["arbol_paso"] == "categoria"
        assert c.st["arbol_resultado"] is None and c.st["datos"] == {}

        # Servicio B, otra categoría, por unidad y sin área en el árbol.
        c.varios("plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        assert c.st["en_contacto"] is True
        _completar_fase3(c, con_area=False)

        ficha = c.ficha
        assert ficha is not None
        assert ficha["servicio_ids"] == ["13a"]
        assert ficha["categoria_servicio"] == "plomeria_electricidad"
        # Nada del servicio A: ni área del árbol, ni preferencia.
        assert ficha["area_o_longitud"] is None
        # Addendum (selección de múltiples servicios): el total sumado ahora
        # SÍ se llena para un servicio por unidad sin área — para ese caso
        # la tarifa base YA ES el total (no hay cantidad que multiplicar),
        # así que la suma de "totales" lo incluye tal cual (antes del
        # addendum este campo se dejaba en None salvo que hubiera pasado
        # por el paso de área — ver `_monto_mo`/`_monto_cm`).
        assert ficha["precio_total_solo_mano_obra"] == {"min": 60000, "max": 60000}
        assert ficha["precio_total_con_materiales"] is None
        assert ficha["precio_con_materiales"] is None  # 13a solo tiene mano de obra
        # Los datos de Fase 3 son los de la SEGUNDA vuelta (área preguntada en Fase 3 = 40).
        assert ficha["area_m2"] == 40
        assert ficha["ubicacion_municipio"] == "Popayán"
        assert ficha["ubicacion_zona"] == "urbana"
        assert ficha["aplica_viaticos"] is False   # el "Cali/rural" de la primera vuelta no se filtró

    def test_cambiar_de_servicio_dentro_de_la_misma_categoria(self):
        c = Chat()
        # Servicio "3" (dos niveles de precio): área 30 → preferencia → Fase 3.
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3", "30 m2", "solo_mano_obra")
        _ir_a_cotizacion(c)
        assert c.st["datos"]["area_m2"] == 30
        # Fase 3 → autorización → agregar_servicio → mas_info → preferencia → área
        # → menú de servicios.
        c.varios(VOLVER, VOLVER, VOLVER, VOLVER, VOLVER, VOLVER)
        assert c.st["arbol_paso"] == "servicio" and c.st["arbol_grupo"] == "1"
        # Servicio "1" (solo mano de obra): sin pregunta de preferencia.
        c.varios("1", "10 m2")
        _ir_a_cotizacion(c)
        assert c.st["en_contacto"] is True and c.st["datos"]["area_m2"] == 10
        _completar_fase3(c, con_area=True)
        ficha = c.ficha
        assert ficha["servicio_ids"] == ["1"]
        assert ficha["area_o_longitud"] == 10 and ficha["area_m2"] == 10
        assert ficha["precio_total_solo_mano_obra"] == {"min": 200000, "max": 200000}
        assert ficha["precio_total_con_materiales"] is None
        assert ficha["precio_con_materiales"] is None


# ---------------------------------------------------------------------------
# Autorización de tratamiento de datos (Ley 1581 de 2012), antes de Fase 3
# ---------------------------------------------------------------------------

def _hasta_autorizacion(chat: Chat) -> dict:
    chat.varios("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS)
    return chat.di(SENTINEL_IR_COTIZACION)


class TestAutorizacionDatos:

    def test_se_pide_antes_del_primer_dato_con_enlace_a_la_politica(self):
        c = Chat()
        r = _hasta_autorizacion(c)
        assert c.st["arbol_paso"] == "autorizacion_datos"
        assert c.st["en_contacto"] is False and c.st["datos"] == {}
        assert "Resumen de tu solicitud" in r["reply"]
        assert "(/politica-privacidad/)" in r["reply"]
        assert "Ley 1581" in r["reply"]
        assert c.valores() == [SENTINEL_ACEPTO_DATOS, SENTINEL_NO_ACEPTO_DATOS, VOLVER]

    def test_acepto_registra_la_fecha_y_sigue_con_fase3(self):
        c = Chat()
        _hasta_autorizacion(c)
        r = c.di(SENTINEL_ACEPTO_DATOS)
        assert c.st["en_contacto"] is True and c.st["indice_contacto"] == 0
        assert "Marca en el mapa" in r["reply"] or "marca en el mapa" in r["reply"]  # 1er paso: ubicación
        assert "te describe mejor" not in r["reply"]  # el perfil ya no se pregunta
        assert datetime.fromisoformat(c.st["datos"]["autorizacion_datos_fecha"]).tzinfo is not None
        _completar_fase3(c)
        assert c.ficha["autorizacion_datos_fecha"] == c.st["datos"]["autorizacion_datos_fecha"]

    def test_no_acepto_no_guarda_datos_y_ofrece_whatsapp_y_asesor(self):
        c = Chat()
        _hasta_autorizacion(c)
        r = c.di(SENTINEL_NO_ACEPTO_DATOS)
        assert r["mode"] == "ai"
        assert r["ficha_proyecto"] is None
        assert "https://wa.me/" in r["reply"]
        assert c.st["en_arbol"] is False and c.st["en_contacto"] is False
        assert c.st["datos"] == {}
        assert c.valores() == ["Quiero cotizar"]

    def test_tras_no_acepto_quiero_cotizar_vuelve_a_pedir_la_autorizacion(self):
        c = Chat()
        _hasta_autorizacion(c)
        c.di(SENTINEL_NO_ACEPTO_DATOS)
        r = c.di("Quiero cotizar")
        assert c.st["arbol_paso"] == "autorizacion_datos" and c.st["en_arbol"] is True
        assert "Política de privacidad" in r["reply"]
        c.di(SENTINEL_ACEPTO_DATOS)
        assert c.st["en_contacto"] is True

    @pytest.mark.parametrize("texto, en_contacto", [("Acepto", True), ("sí, acepto", True), ("No acepto", False)])
    def test_respuesta_escrita_equivale_al_boton(self, texto, en_contacto):
        c = Chat()
        _hasta_autorizacion(c)
        c.di(texto)
        assert c.st["en_contacto"] is en_contacto

    def test_volver_desde_la_autorizacion_regresa_a_agregar_servicio(self):
        c = Chat()
        _hasta_autorizacion(c)
        c.di(VOLVER)
        assert c.st["arbol_paso"] == "agregar_servicio"
        assert len(c.st["servicios_acumulados"]) == 1

    def test_volver_desde_la_primera_pregunta_de_fase3_vuelve_a_pedirla(self):
        c = Chat()
        _hasta_autorizacion(c)
        c.di(SENTINEL_ACEPTO_DATOS)
        r = c.di(VOLVER)
        assert c.st["arbol_paso"] == "autorizacion_datos"
        assert "autorizacion_datos_fecha" not in c.st["datos"]
        assert c.valores() == [SENTINEL_ACEPTO_DATOS, SENTINEL_NO_ACEPTO_DATOS, VOLVER]
        # Parte 6b (diciembre de 2026): el texto legal completo va una vez por
        # sesión; al volver, el recordatorio de una línea con la política.
        assert "¿Autorizas el tratamiento de tus datos?" in r["reply"]
        assert "Política de privacidad" in r["reply"]


# ---------------------------------------------------------------------------
# Validación de persistencia: mismo mecanismo que reabrir el widget
# ---------------------------------------------------------------------------

class TestPersistencia:

    def test_historial_sobrevive_al_roundtrip_json(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "1", "3")
        assert len(c.st["arbol_historial"]) == 3
        json.dumps(c.st)  # serializable

    def test_estado_reconstruido_muestra_los_botones_del_menu_tras_volver(self):
        c = Chat()
        c.varios("quiero cotizar", "pisos_paredes_pintura", "2", VOLVER)
        estado = chatbot_router.obtener_estado_actual(c.session)
        assert [o["value"] for o in estado["options"]] == c.valores()
        assert "2" in c.valores() and VOLVER in c.valores()

    def test_estado_reconstruido_en_fase3_incluye_volver_y_botones_del_campo(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        c.varios("__sin_mapa__", "Popayán")
        estado = chatbot_router.obtener_estado_actual(c.session)
        assert [o["value"] for o in estado["options"]] == ["urbana", "rural", VOLVER]

    def test_estado_reconstruido_no_muestra_botones_tras_finalizar(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        _completar_fase3(c)
        assert c.st["finalizada"] is True
        # Tras registrar la solicitud se ofrecen las dudas finales (ya no se
        # corta la conversación); "Eso es todo" las cierra.
        assert [o["value"] for o in chatbot_router.obtener_estado_actual(c.session)["options"]] == [
            "__costo_total__", "__fin_conversacion__"]
        c.di("__fin_conversacion__")
        assert chatbot_router.obtener_estado_actual(c.session)["options"] is None

    def test_sesion_perdida_con_click_en_volver_no_escala_a_la_ia(self):
        c = Chat()  # sesión en blanco, como si session_id no hubiera resuelto
        c.di(VOLVER)
        assert c.ultimo["mode"] == "intake"
        assert c.st["arbol_paso"] == "categoria"

    def test_sesion_previa_sin_historial_en_fase3_vuelve_al_menu_inicial(self):
        c = Chat()
        c.varios("quiero cotizar", "plomeria_electricidad", "13a")
        _ir_a_cotizacion(c)
        c.st["arbol_historial"] = []               # simula una sesión creada antes de esta función
        c.di(VOLVER)
        assert c.st["en_arbol"] is True and c.st["arbol_paso"] == "categoria"
        assert c.st["datos"] == {} and c.st["arbol_resultado"] is None

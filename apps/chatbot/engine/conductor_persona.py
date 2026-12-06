# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_persona.py
# -----------------------------------------------------------------------------
# «HABLAR CON UNA PERSONA» DESDE LA PREGUNTA DE PRECIO (modo conductor, N14,
# punto 3; docs/modo_conductor.md, «Precio sin medidas»). Lo conducen las
# reglas, en estado["persona"] del conductor:
#   consentimiento  texto corto (ConversationManager.texto_autorizacion_persona)
#   nombre          el nombre (conductor_datos.valor_del_paso)
#   telefono        un celular, o «no tengo»
#   correo          un correo, o «no tengo»; basta uno de los dos: si no hay
#                   ninguno, se explica que sin él no se puede contactar y se
#                   pide uno (el que prefiera)
#   sugerir         queda registrado (alerta «pidió persona», como el flujo
#                   6C) y se sugiere seguir con la cotización: «Sí» abre la
#                   toma de datos saltando lo ya guardado; «No» -> «El equipo
#                   se pondrá en contacto contigo» y el cierre (una pregunta:
#                   «¿Tienes alguna otra pregunta o ya finalizamos?»).
# Los datos van a sesion.datos (con la fecha de la autorización), así la toma
# de datos no los vuelve a pedir.
# Probar: python manage.py test apps.chatbot.test_conductor tests.guiones.test_conductor_guiones
# =============================================================================
"""Contacto con una persona (camino del precio) en modo conductor."""

import re
from typing import Optional

from django.utils import timezone

from . import conductor_config as cfg
from . import conductor_datos as cd

CLAVE = "persona"
ACTIVOS = ("consentimiento", "nombre", "telefono", "correo", "sugerir")
_NO_TENGO = re.compile(r"\b(?:no tengo|no uso|no manejo|sin (?:correo|celular|telefono|email)|no hay|ninguno)\b")


def estado_de(estado: dict) -> dict:
    return dict(estado.get(CLAVE) or {})


def activo(estado: dict) -> bool:
    return estado_de(estado).get("paso") in ACTIVOS


def no_tiene(texto: str) -> bool:
    from .rules import regex_validators as rv
    return bool(_NO_TENGO.search(rv.normalizar(texto or "")))


def _resp(texto: str, opciones=None) -> dict:
    return {"respuesta": texto, "options": opciones, "selector": None}


def _primer_nombre(sesion) -> str:
    nombre = ((sesion.datos or {}).get("nombre") or "").strip()
    return nombre.split()[0] if nombre else ""


def iniciar(sesion, capa: dict, estado: dict) -> dict:
    """«Hablar con una persona»: el consentimiento corto (si falta) y lo que falte."""
    from . import router
    if (sesion.datos or {}).get("autorizacion_datos_fecha"):
        return _siguiente(sesion, capa, estado)
    estado[CLAVE] = {"paso": "consentimiento"}
    botones = [{"label": "Acepto", "value": cfg.SENT_PERSONA_ACEPTO},
               {"label": "No acepto", "value": cfg.SENT_PERSONA_NO_ACEPTO}]
    return _resp(router._manager.texto_autorizacion_persona(), botones)


def _siguiente(sesion, capa: dict, estado: dict, prefijo: str = "") -> dict:
    datos = sesion.datos
    if not datos.get("nombre"):
        estado[CLAVE] = {"paso": "nombre"}
        return _resp(prefijo + cfg.PERSONA_PIDE_NOMBRE)
    if not datos.get("celular") and not datos.get("celular_no_tiene"):
        estado[CLAVE] = {"paso": "telefono"}
        return _resp(prefijo + cfg.PERSONA_PIDE_TELEFONO.format(nombre=_primer_nombre(sesion)))
    if not datos.get("email") and not datos.get("email_no_tiene"):
        estado[CLAVE] = {"paso": "correo"}
        return _resp(prefijo + cfg.PERSONA_PIDE_CORREO)
    if not datos.get("celular") and not datos.get("email"):
        estado[CLAVE] = {"paso": "correo", "sin_contacto": True}
        return _resp(prefijo + cfg.PERSONA_PIDE_UNO)
    return _registrar(sesion, capa, estado, prefijo)


def _registrar(sesion, capa: dict, estado: dict, prefijo: str) -> dict:
    """Queda la petición para el equipo (la alerta la crea alertas.py) y se
    sugiere seguir con la cotización."""
    from . import contacto_persona
    datos = sesion.datos
    capa[contacto_persona.CLAVE] = {
        "paso": "listo", "motivo": "persona", "origen": "precio", "registrado": True,
        "nombre": datos.get("nombre") or "", "celular": datos.get("celular") or datos.get("email") or "",
    }
    sesion.capa = capa
    estado[CLAVE] = {"paso": "sugerir"}
    texto = prefijo + cfg.PERSONA_LISTO.format(nombre=_primer_nombre(sesion))
    return _resp(texto, [dict(b) for b in cfg.BOTONES_PERSONA_SEGUIR])


def atender(sesion, capa: dict, estado: dict, texto: str) -> Optional[dict]:
    """El turno dentro del camino; None si el texto no es de este paso (el
    camino se suelta y el turno sigue normal)."""
    paso = estado_de(estado).get("paso")
    crudo = (texto or "").strip()
    if paso == "consentimiento":
        if crudo == cfg.SENT_PERSONA_ACEPTO or crudo.lower() == "acepto":
            sesion.datos["autorizacion_datos_fecha"] = timezone.now().isoformat()
            cd.al_aceptar(sesion)
            return _siguiente(sesion, capa, estado)
        if crudo == cfg.SENT_PERSONA_NO_ACEPTO or crudo.lower() == "no acepto":
            cd.descartar()
            estado[CLAVE] = {"paso": "no_acepto"}
            return _resp(cfg.PERSONA_NO_ACEPTA)
        return None
    if paso == "nombre":
        valor = cd.valor_del_paso(sesion, "nombre", crudo)
        if valor is None:
            return _resp(cfg.PERSONA_PIDE_NOMBRE)
        sesion.datos["nombre"] = valor
        return _siguiente(sesion, capa, estado)
    if paso in ("telefono", "correo"):
        celular = cd.celular_en(crudo)
        correo = cd.valor_del_paso(sesion, "correo", crudo)
        if celular:
            sesion.datos["celular"] = celular
            sesion.datos.pop("celular_no_tiene", None)
        if correo:
            sesion.datos["email"] = correo
            sesion.datos.pop("email_no_tiene", None)
        if not (celular or correo):
            if not no_tiene(crudo):
                return _resp(cfg.PERSONA_PIDE_TELEFONO.format(nombre=_primer_nombre(sesion)) if paso == "telefono"
                             else cfg.PERSONA_PIDE_CORREO)
            sesion.datos["celular_no_tiene" if paso == "telefono" else "email_no_tiene"] = True
        return _siguiente(sesion, capa, estado)
    if paso == "sugerir":
        if crudo == cfg.SENT_PERSONA_NO_SEGUIR:
            estado[CLAVE] = {"paso": "hecho"}
            estado["cierre"] = "pendiente"
            return _resp(cfg.PERSONA_SIN_SEGUIR)
        return None  # «Sí, sigamos» lo atiende decidir (SENT_SEGUIR_SI)
    return None

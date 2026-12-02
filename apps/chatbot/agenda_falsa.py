# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/agenda_falsa.py
# -----------------------------------------------------------------------------
# Agenda de mentira para PRUEBAS del motor (no la usa producción). Si cambias
# la interfaz de apps/agenda/disponibilidad.AgendaChatbot, cámbiala aquí igual.
# =============================================================================
"""Doble de prueba de `apps.agenda.disponibilidad.AgendaChatbot` para los
tests del motor de reglas y del router: misma interfaz, sin base de datos
ni reloj real. No lo usa el código de producción."""

PRIMERA_FRANJA = "__franja__2030-01-07T08:00"
SEGUNDA_FRANJA = "__franja__2030-01-07T10:00"


class AgendaFalsa:

    def __init__(self, libres=None):
        self.libres = list(libres if libres is not None else [PRIMERA_FRANJA, SEGUNDA_FRANJA])

    def _etiqueta(self, valor: str) -> str:
        return f"Lunes 7 de enero, {valor[-5:]}"

    def selector(self):
        if not self.libres:
            return None
        return {
            "placeholder": "Elige día y hora de la visita",
            "groups": [{
                "label": "Lunes 7 de enero",
                "options": [
                    {"label": v[-5:], "value": v, "display": self._etiqueta(v)} for v in self.libres
                ],
            }],
        }

    def es_valor_de_franja(self, valor: str) -> bool:
        return (valor or "").strip().startswith("__franja__")

    def reservable(self, valor: str):
        valor = (valor or "").strip()
        if valor not in self.libres:
            return None
        return {"valor": valor, "etiqueta": self._etiqueta(valor)}

    def ocupar(self, valor: str) -> None:
        self.libres.remove(valor)

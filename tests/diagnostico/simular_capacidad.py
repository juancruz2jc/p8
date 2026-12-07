# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/simular_capacidad.py
# -----------------------------------------------------------------------------
# N41: simulación SIN red de la capacidad del piloto. Usa los cupos reales
# (presupuesto_nube: reservar / registrar / soltar_tokens / marcar_limite,
# con su reloj simulado y la base de pruebas para el cupo diario) y repite el
# orden de la cadena del conductor (conductor_modelo.llamar): Groq (hasta 2
# intentos; el modelo sin cupo se salta sin contar), luego Gemini, luego las
# reglas (respaldo). El proveedor es simulado: corta con 429 si sus tokens
# reales del último minuto pasarían su límite (PROVEEDOR_TPM); un 429 del
# conductor abre el interruptor de Groq 60 s (PAUSA_429_MINUTO_S).
#
# Carga: SESIONES sesiones, MENSAJES_POR_MIN mensajes por minuto cada una,
# durante MINUTOS minutos (escalonadas). Cada turno es del conductor, salvo
# una fracción P_ENTENDIMIENTO que usa el entendimiento (rotación de Groq con
# su plazo); P_REINTENTO de los turnos del conductor necesitan la corrección
# (segunda llamada). Todo con semilla fija: el resultado es reproducible.
#
# SUPUESTOS (cámbialos aquí si hay datos medidos):
# - PROMPT_CONDUCTOR = 1.550 tokens (medido con la conversación de N40:
#   3.523 caracteres de instrucciones + 900–2.400 del turno, a 3,5 por token).
# - PROMPT_ENTENDIMIENTO = 1.500, SALIDA_REAL = 180 tokens, sin caché.
# - Límites REALES de Groq por modelo (consola, dato del dueño): 30 RPM,
#   1.000 RPD, 8.000 TPM, 200.000 TPD. Gemini: sin límite del proveedor;
#   solo los topes locales de N41.
# - P_ENTENDIMIENTO = 0,3 y P_REINTENTO = 0,15 (estimados, no medidos).
# Uso: python manage.py test tests.diagnostico.test_simular_capacidad --parallel 1
# =============================================================================
import random
from collections import deque
from dataclasses import dataclass, field

from django.test import override_settings

from apps.chatbot.engine import presupuesto_nube as pn

SESIONES = 5
MENSAJES_POR_MIN = 2
MINUTOS = 5
PROMPT_CONDUCTOR = 1550
PROMPT_ENTENDIMIENTO = 1500
SALIDA_REAL = 180
MAX_TOKENS = 600
# Límites reales de Groq por modelo (consola, 7-dic-2026), iguales para
# openai/gpt-oss-20b, qwen/qwen3.8-27b y openai/gpt-oss-120b.
PROVEEDOR_TPM = 8000
PROVEEDOR_RPM = 30
PROVEEDOR_RPD = 1000
PROVEEDOR_TPD = 200000
P_ENTENDIMIENTO = 0.3
P_REINTENTO = 0.15
PAUSA_429_S = 60.0
SEMILLA = 41

GROQ_3 = ["openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"]
GEMINI = "nube2:gemini-3.5-flash-lite"


@dataclass
class Config:
    nombre: str
    groq: list
    gemini: bool
    reserva_salida: int        # antes de N41: MAX_TOKENS (600); N41: 250
    conductor_cuenta: bool     # N41: la llamada del conductor pasa por el cupo local
    rotar_todos: bool          # N41: el conductor rota todos los modelos de Groq (antes, los 2 primeros)


CONFIGS = [
    Config("(a) actual: 2 Groq, sin Gemini (antes de N41)", GROQ_3[:2], False, MAX_TOKENS, False, False),
    Config("(b) 2 Groq + Gemini (N41)", GROQ_3[:2], True, 250, True, True),
    Config("(c) 3 Groq + Gemini (N41)", GROQ_3, True, 250, True, True),
]


@dataclass
class _Proveedor:
    """Groq simulado con sus límites reales por modelo (consola de Groq, 7-dic-2026):
    llamadas y tokens por minuto y por día. Una llamada rechazada (429) no cuenta."""
    reloj: list
    usos: dict = field(default_factory=dict)
    dia: dict = field(default_factory=dict)

    def acepta(self, modelo: str, tokens: int) -> bool:
        if modelo.startswith(pn.PREFIJO_NUBE2):
            return True
        ventana = self.usos.setdefault(modelo, deque())
        while ventana and ventana[0][0] <= self.reloj[0] - 60:
            ventana.popleft()
        llamadas_dia, tokens_dia = self.dia.get(modelo, (0, 0))
        if (len(ventana) + 1 > PROVEEDOR_RPM or sum(t for _, t in ventana) + tokens > PROVEEDOR_TPM
                or llamadas_dia + 1 > PROVEEDOR_RPD or tokens_dia + tokens > PROVEEDOR_TPD):
            return False
        ventana.append((self.reloj[0], tokens))
        self.dia[modelo] = (llamadas_dia + 1, tokens_dia + tokens)
        return True


class Simulador:
    def __init__(self, config: Config):
        self.config = config
        self.reloj = [0.0]
        self.proveedor = _Proveedor(self.reloj)
        self.interruptor_groq_hasta = 0.0
        self.azar = random.Random(SEMILLA)
        self.conteo = {"groq": 0, "gemini": 0, "respaldo": 0}

    # -- una llamada a un modelo, con el cupo local si corresponde ------------
    def _llamar(self, modelo: str, prompt: int, cuenta: bool) -> str:
        """«ok», «cupo» (sin llamar) o «429»."""
        reserva = None
        if cuenta:
            reserva, _ = pn.reservar(modelo, pn.estimar_contados(modelo, prompt, self.config.reserva_salida))
            if reserva is None:
                return "cupo"
        if not self.proveedor.acepta(modelo, prompt + SALIDA_REAL):
            pn.soltar_tokens(reserva)
            return "429"
        if reserva is not None:
            pn.registrar(reserva, pn.Uso(entrada=prompt, salida=SALIDA_REAL))
        return "ok"

    def _groq_del_conductor(self) -> list:
        lista = self.config.groq if self.config.rotar_todos else self.config.groq[:2]
        return lista if len(lista) > 1 else (lista * 2)[:2]

    def _conductor(self, intentos: int) -> str:
        """La cadena del conductor: «groq», «gemini» o «respaldo»."""
        if self.reloj[0] >= self.interruptor_groq_hasta:
            hechos, hubo_429 = 0, False
            for modelo in self._groq_del_conductor():
                if hechos >= intentos:
                    break
                resultado = self._llamar(modelo, PROMPT_CONDUCTOR, self.config.conductor_cuenta)
                if resultado == "cupo":
                    continue
                hechos += 1
                if resultado == "ok":
                    return "groq"
                hubo_429 = True
            if hubo_429:
                self.interruptor_groq_hasta = self.reloj[0] + PAUSA_429_S
        if self.config.gemini and self._llamar(GEMINI, PROMPT_CONDUCTOR, True) == "ok":
            return "gemini"
        return "respaldo"

    def _entendimiento(self) -> str:
        """La rotación del entendimiento (siempre con cupo local)."""
        for modelo in self.config.groq:
            resultado = self._llamar(modelo, PROMPT_ENTENDIMIENTO, True)
            if resultado == "ok":
                return "groq"
            if resultado == "429":
                pn.marcar_limite(modelo, diario=False)
        return "respaldo"

    def _turno(self) -> str:
        if self.azar.random() < P_ENTENDIMIENTO:
            return self._entendimiento()
        primero = self._conductor(2)
        if primero != "respaldo" and self.azar.random() < P_REINTENTO:
            return self._conductor(1)  # la corrección: un intento más
        return primero

    def correr(self) -> dict:
        separacion = 60.0 / MENSAJES_POR_MIN
        momentos = sorted((s * separacion / SESIONES + k * separacion, s)
                          for s in range(SESIONES) for k in range(MENSAJES_POR_MIN * MINUTOS))
        modelos = ",".join(m for m in self.config.groq)
        with override_settings(LLM_NUBE_MODELOS=modelos, LLM_NUBE_TPM_MAX=6500, LLM_NUBE_TPD_MAX=180000,
                               LLM_NUBE_RPM_MAX=25, LLM_NUBE_RPD_MAX=950, LLM_NUBE_LIMITES_POR_MODELO="",
                               LLM_NUBE2_RPM_MAX=60, LLM_NUBE2_TPD_MAX=1500000):
            pn.fijar_reloj(lambda: self.reloj[0])
            try:
                for momento, _sesion in momentos:
                    self.reloj[0] = momento
                    self.conteo[self._turno()] += 1
            finally:
                pn.fijar_reloj(None)
        return dict(self.conteo, turnos=len(momentos))


def tabla(resultados: list) -> str:
    filas = ["| Configuración | Turnos | Groq | Gemini | Respaldo (reglas) |", "|---|---|---|---|---|"]
    for nombre, r in resultados:
        pct = {k: f"{r[k]} ({100 * r[k] / r['turnos']:.0f} %)" for k in ("groq", "gemini", "respaldo")}
        filas.append(f"| {nombre} | {r['turnos']} | {pct['groq']} | {pct['gemini']} | {pct['respaldo']} |")
    return "\n".join(filas)


def simular_todo() -> list:
    resultados = []
    for config in CONFIGS:
        pn.reiniciar()
        resultados.append((config.nombre, Simulador(config).correr()))
    pn.reiniciar()
    return resultados
